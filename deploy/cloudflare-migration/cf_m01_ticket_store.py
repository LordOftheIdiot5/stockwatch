"""Research-only atomic consumption of a previously verified review ticket."""
import json
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


def connect(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=rw',
                           uri=True, timeout=2, isolation_level=None)


def initialize_ticket_store(path):
    """Explicit offline schema extension of the existing trusted claim ledger."""
    with closing(connect(path)) as db:
        db.execute('PRAGMA synchronous=FULL')
        db.execute('BEGIN IMMEDIATE')
        db.execute('SELECT repo,consumer,run,workflow,attempt,head,evidence FROM review_claims LIMIT 0')
        db.execute('''CREATE TABLE consumed_review_tickets (
            repo INTEGER NOT NULL, consumer TEXT NOT NULL, run INTEGER NOT NULL,
            digest TEXT NOT NULL UNIQUE,
            PRIMARY KEY(repo,consumer,run))''')
        db.execute('COMMIT')


def consume(path, request):
    """Trusted local caller only; does not authenticate signatures or execute effects."""
    def result(decision):
        return {'decision': decision, 'authorizesExecution': False}

    def positive(n):
        return type(n) is int and 0 < n <= 2**53 - 1

    try:
        if (type(request) is not dict or set(request) != {'repo','consumer','run','workflow','attempt','head','digest'}
                or request['repo'] != 1345480681 or request['consumer'] != 'production-health'
                or request['workflow'] != 341638522
                or not all(positive(request[k]) for k in ('repo','run','workflow','attempt'))
                or not all(isinstance(request[k], str) and re.fullmatch('[a-f0-9]{%d}' % n, request[k])
                           and request[k] != '0'*n for k,n in (('head',40),('digest',64)))):
            return result('invalid_request_hold')
        key = tuple(request[k] for k in ('repo','consumer','run'))
        identity = tuple(request[k] for k in ('workflow','attempt','head','digest'))
        with closing(connect(path)) as db:
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT digest FROM consumed_review_tickets WHERE repo=? AND consumer=? AND run=?', key).fetchone()
            claim = db.execute('SELECT workflow,attempt,head,evidence FROM review_claims WHERE repo=? AND consumer=? AND run=?', key).fetchone()
            if claim != identity:
                decision = 'missing_or_conflicting_claim_hold'
            elif existing is not None:
                decision = 'duplicate_ticket_hold' if existing[0] == request['digest'] else 'conflicting_ticket_hold'
            elif db.execute('SELECT 1 FROM consumed_review_tickets WHERE digest=?', (request['digest'],)).fetchone():
                decision = 'conflicting_ticket_hold'
            else:
                db.execute('INSERT INTO consumed_review_tickets VALUES (?,?,?,?)', key + (request['digest'],))
                decision = 'consumed_review_ticket'
            db.execute('COMMIT')
            return result(decision)
    except (sqlite3.Error, OSError, TypeError, ValueError, KeyError):
        return result('ticket_store_unavailable_hold')


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise ValueError('path required')
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            raise ValueError('oversize')
        print(json.dumps(consume(sys.argv[1], json.loads(raw))))
    except (ValueError, OSError):
        print(json.dumps({'decision':'invalid_request_hold','authorizesExecution':False}))
