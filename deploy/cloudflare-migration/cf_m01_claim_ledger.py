"""Research-only durable claim ledger. Not an execution authorization boundary."""
import re
import sqlite3
from contextlib import closing
from pathlib import Path

REPO_ID = 1345480681
POLICIES = {"production-health": 341638522, "esef-bulk": 341635782,
            "esef-public": 437051527, "d1-archive-health": 421820942}


def initialize_review_ledger(path):
    """Explicit one-time offline setup; never invoked by a claim or recovery."""
    p = Path(path)
    # Exclusive creation prevents accidental reset of an existing ledger.
    with p.open("xb"):
        pass
    with closing(sqlite3.connect(p, isolation_level=None)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE review_claims (
            repo INTEGER NOT NULL, consumer TEXT NOT NULL, run INTEGER NOT NULL,
            workflow INTEGER NOT NULL, attempt INTEGER NOT NULL,
            head TEXT NOT NULL, evidence TEXT NOT NULL,
            PRIMARY KEY(repo, consumer, run))""")
        db.execute("COMMIT")


def review_claim(path, *, repository_id, workflow_id, run_id, attempt,
                 consumer, head_sha, evidence_sha256):
    """Persist one review claim per consumer/run; never retry or grant authority.

    Inputs must come from protected authenticated controller, not candidate code.
    The file and its directory must be private and trusted. No effect is executed.
    """
    def result(decision):
        return {"decision": decision, "authorizesExecution": False}

    def positive(value):
        return type(value) is int and 0 < value <= 2**53 - 1

    if (not all(positive(v) for v in (repository_id, workflow_id, run_id, attempt))
            or repository_id != REPO_ID or not isinstance(consumer, str)
            or POLICIES.get(consumer) != workflow_id
            or not isinstance(head_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", head_sha)
            or head_sha == "0" * 40 or not isinstance(evidence_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", evidence_sha256)
            or evidence_sha256 == "0" * 64):
        return result("invalid_identity")
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=rw", uri=True, timeout=2, isolation_level=None)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            key = (repository_id, consumer, run_id)
            identity = (workflow_id, attempt, head_sha, evidence_sha256)
            previous = db.execute("SELECT workflow, attempt, head, evidence FROM review_claims "
                                  "WHERE repo=? AND consumer=? AND run=?", key).fetchone()
            if previous is None:
                db.execute("INSERT INTO review_claims VALUES (?,?,?,?,?,?,?)", key + identity)
                decision = "new_review_claim"
            elif previous == identity:
                decision = "duplicate_review_claim"
            else:
                decision = "conflicting_claim_hold"
            db.execute("COMMIT")
            return result(decision)
    except (sqlite3.Error, OSError, TypeError, ValueError):
        return result("ledger_unavailable_hold")
