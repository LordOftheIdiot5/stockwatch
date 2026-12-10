"""Disposable review-only ledger model; separate protected anchor required. No effect executor."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass

HEX = re.compile(r'[a-f0-9]{64}\Z')


@dataclass(frozen=True)
class Pins:
    store: str
    anchor: str
    store_id: tuple
    anchor_id: tuple
    epoch: str


def identity(path):
    p = Path(path)
    if not p.is_absolute() or p.resolve(strict=True) != p or not p.is_file():
        raise ValueError('untrusted_path')
    s = p.stat()
    if s.st_nlink != 1:
        raise ValueError('shared_inode')
    return s.st_dev, s.st_ino


def connect(path):
    db = sqlite3.connect(Path(path).as_uri()+'?mode=rw', uri=True, isolation_level=None, timeout=3)
    db.execute('PRAGMA synchronous=FULL')
    return db


def checkpoint(db):
    # Entire bounded research state, including sequence and schema, not just a counter.
    rows = [db.execute(q).fetchall() for q in (
        'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name',
        'SELECT epoch,seq FROM meta', 'SELECT * FROM runs ORDER BY run',
        'SELECT * FROM effects ORDER BY effect')]
    return hashlib.sha256(json.dumps(rows, separators=(',', ':')).encode()).hexdigest()


def initialize(store, anchor, epoch):
    """Explicit disposable setup only; never auto-recover or reset on runtime errors."""
    if not HEX.fullmatch(epoch) or store == anchor:
        raise ValueError('invalid_setup')
    for p in (store, anchor):
        with open(p, 'xb'):
            pass
    with closing(connect(store)) as db:
        db.executescript('''BEGIN IMMEDIATE;
          CREATE TABLE meta(epoch TEXT NOT NULL, seq INTEGER NOT NULL);
          CREATE TABLE runs(run INTEGER PRIMARY KEY, attempt INTEGER NOT NULL, receipt TEXT NOT NULL, poisoned INTEGER NOT NULL);
          CREATE TABLE effects(effect TEXT PRIMARY KEY, run INTEGER NOT NULL, attempt INTEGER NOT NULL, receipt TEXT NOT NULL, fence INTEGER NOT NULL UNIQUE, state TEXT NOT NULL);
          COMMIT;''')
        db.execute('INSERT INTO meta VALUES (?,0)', (epoch,))
        digest = checkpoint(db)
    with closing(connect(anchor)) as db:
        db.execute('CREATE TABLE pin(epoch TEXT NOT NULL, seq INTEGER NOT NULL, digest TEXT NOT NULL)')
        db.execute('INSERT INTO pin VALUES (?,0,?)', (epoch,digest))
    return Pins(store,anchor,identity(store),identity(anchor),epoch)


def _after_store_commit():
    """Test seam: a process may die between store commit and external anchor advance."""


def review(pins, op, *, run, attempt, receipt, effect=None, fence=None, outcome=None):
    """Authenticated observations and effect identities are caller assumptions, not established here."""
    def result(decision, **extra):
        return dict(decision=decision, authorizesExecution=False, **extra)
    try:
        if (op not in ('observe','claim','begin','settle') or
                any(type(n) is not int or not 0<n<2**53 for n in (run,attempt)) or
                not isinstance(receipt,str) or not HEX.fullmatch(receipt) or
                (op!='observe' and (not isinstance(effect,str) or not HEX.fullmatch(effect))) or
                (op in ('begin','settle') and (type(fence) is not int or fence<=0)) or
                (op=='settle' and outcome not in ('verified','unknown'))):
            return result('invalid_request_hold')
        if identity(pins.store)!=pins.store_id or identity(pins.anchor)!=pins.anchor_id or pins.store_id==pins.anchor_id:
            return result('store_identity_hold')
        # All clients must serialize through this independent protected anchor.
        with closing(connect(pins.anchor)) as a, closing(connect(pins.store)) as db:
            a.execute('BEGIN IMMEDIATE')
            db.execute('BEGIN IMMEDIATE')
            meta=db.execute('SELECT epoch,seq FROM meta').fetchall()
            anchor=a.execute('SELECT epoch,seq,digest FROM pin').fetchall()
            if len(meta)!=1 or len(anchor)!=1 or meta[0][0]!=pins.epoch or anchor[0]!=(*meta[0],checkpoint(db)):
                return result('checkpoint_mismatch_hold')
            seq=meta[0][1]+1
            current=db.execute('SELECT attempt,receipt,poisoned FROM runs WHERE run=?',(run,)).fetchone()
            prev=db.execute('SELECT run,attempt,receipt,fence,state FROM effects WHERE effect=?',(effect,)).fetchone()
            changed=False
            if op=='observe':
                if current and attempt<current[0]:
                    return result('stale_attempt_hold')
                if current and attempt==current[0]:
                    if current[1]==receipt and not current[2]:
                        return result('duplicate_observation')
                    db.execute('UPDATE runs SET poisoned=1 WHERE run=?',(run,))
                    decision='conflicting_receipt_hold'
                else:
                    db.execute('INSERT INTO runs VALUES (?,?,?,0) ON CONFLICT(run) DO UPDATE SET attempt=excluded.attempt,receipt=excluded.receipt,poisoned=0',(run,attempt,receipt))
                    decision='observed_review'
                # A conflict/supersession revokes pending intent; an in-flight effect is uncertain.
                db.execute("UPDATE effects SET state=CASE WHEN state='pending' THEN 'revoked' ELSE 'unknown' END WHERE run=? AND state IN ('pending','executing')",(run,))
                changed=True
            elif op=='settle':
                # Simulated independently verified outcome only. No automatic retry or release.
                if not prev or prev[:4]!=(run,attempt,receipt,fence) or prev[4] not in ('executing','unknown'):
                    return result('invalid_reconciliation_hold')
                db.execute('UPDATE effects SET state=? WHERE effect=?',(outcome,effect))
                decision='reconciled_'+outcome
                changed=True
            elif current!=(attempt,receipt,0):
                return result('stale_or_conflicting_attempt_hold')
            elif op=='claim':
                if prev:
                    return result('logical_effect_already_recorded_hold',state=prev[4])
                db.execute('INSERT INTO effects VALUES (?,?,?,?,?,?)',(effect,run,attempt,receipt,seq,'pending'))
                decision='claimed_review'
                fence=seq
                changed=True
            elif op=='begin':
                if prev!=(run,attempt,receipt,fence,'pending'):
                    return result('stale_or_consumed_fence_hold')
                db.execute("UPDATE effects SET state='executing' WHERE effect=?",(effect,))
                decision='simulated_intent_recorded'
                changed=True
            if not changed:
                return result('unhandled_hold')
            db.execute('UPDATE meta SET seq=?',(seq,))
            digest=checkpoint(db)
            db.execute('COMMIT')
            _after_store_commit()
            a.execute('UPDATE pin SET seq=?,digest=?',(seq,digest))
            a.execute('COMMIT')
            return result(decision,fence=fence,sequence=seq)
    except (sqlite3.Error,OSError,ValueError,TypeError,AttributeError):
        return result('store_unavailable_or_unknown_hold')
