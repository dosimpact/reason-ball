"""Bounded local SEC vocabulary graph. Public filing facts only; no user queries."""

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path

DEFAULT_PATH = (
    Path(__file__).resolve().parents[3]
    / "cache"
    / "research-canvas"
    / "edgar-v1.sqlite"
)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS collection(
 scope TEXT PRIMARY KEY, cutoff TEXT, collected TEXT, status TEXT, failure TEXT);
CREATE TABLE IF NOT EXISTS passage(
 scope TEXT, rank INTEGER, issuer TEXT, accession TEXT, filed TEXT, sentence TEXT,
 relation TEXT, topic TEXT, payload TEXT, PRIMARY KEY(scope,rank));
CREATE INDEX IF NOT EXISTS by_topic ON passage(topic, filed, issuer);
CREATE TABLE IF NOT EXISTS edge(
 scope TEXT, source TEXT, predicate TEXT, target TEXT,
 PRIMARY KEY(scope,source,predicate,target));
"""


class LexicalStore:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)

    @staticmethod
    def key(term, context, forms, ai, exhibits):
        return sha256(
            repr((term, context, tuple(sorted(forms)), ai, exhibits)).encode()
        ).hexdigest()

    def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=1)
        try:
            db.executescript(_SCHEMA)
        except sqlite3.Error:
            db.close()
            raise
        return db

    def read(self, scope, cutoff):
        if not self.path.exists():
            return None
        with closing(self._open()) as db:
            db.execute("BEGIN")
            info = db.execute(
                "SELECT cutoff,collected,status,failure FROM collection WHERE scope=? AND cutoff<=?",
                (scope, cutoff.isoformat()),
            ).fetchone()
            if not info:
                return None
            rows = [
                json.loads(item[0])
                for item in db.execute(
                    "SELECT payload FROM passage WHERE scope=? ORDER BY rank", (scope,)
                )
            ]
            if not rows or not all(r["filingDate"] <= info[0] for r in rows):
                return None
            return rows, info

    def update(self, scope, cutoff, rows, status, edges):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT cutoff,status FROM collection WHERE scope=?", (scope,)
            ).fetchone()
            if old and old[0] and date.fromisoformat(old[0]) > cutoff:
                return False
            if (
                not rows
                or status not in ("searched", "partial_documents")
                or (old and old[0] and status != "searched")
            ):
                db.execute(
                    "INSERT INTO collection(scope,failure) VALUES (?,?) ON CONFLICT(scope) DO UPDATE SET failure=excluded.failure",
                    (scope, f"{now} {status}" if rows else f"{now} {status} empty"),
                )
                return False
            db.execute(
                "INSERT OR REPLACE INTO collection VALUES(?,?,?,?,NULL)",
                (scope, cutoff.isoformat(), now, status),
            )
            db.execute("DELETE FROM passage WHERE scope=?", (scope,))
            db.execute("DELETE FROM edge WHERE scope=?", (scope,))
            for rank, r in enumerate(rows):
                assert r["filingDate"] <= cutoff.isoformat()
                sentence = sha256(
                    ("filing:" + r["filingId"] + "\n" + r["excerpt"]).encode()
                ).hexdigest()[:20]
                db.execute(
                    "INSERT INTO passage VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        scope,
                        rank,
                        r["issuerId"],
                        r["filingId"],
                        r["filingDate"],
                        "sentence:" + sentence,
                        r["evidenceClass"],
                        r["topicId"],
                        json.dumps(r, ensure_ascii=False),
                    ),
                )
            db.executemany(
                "INSERT INTO edge VALUES(?,?,?,?)", ((scope, *edge) for edge in edges)
            )
            return True
