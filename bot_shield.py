"""Bot-Shield: a timed question plus a small payment before a badge.

One file, Python standard library only. See README.md for what it does not do.
"""

from __future__ import annotations

import secrets
import sqlite3
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass

__all__ = ["BotShield", "Challenge", "PaymentConflict"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS challenge (
    id TEXT PRIMARY KEY,
    member TEXT NOT NULL,
    answer TEXT NOT NULL,
    issued REAL NOT NULL,
    status TEXT NOT NULL,
    passed REAL
);
CREATE INDEX IF NOT EXISTS challenge_member ON challenge (member, status);
CREATE TABLE IF NOT EXISTS payment (
    id TEXT PRIMARY KEY,
    member TEXT NOT NULL,
    refunded INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS payment_member ON payment (member, refunded);
CREATE TABLE IF NOT EXISTS badge (member TEXT PRIMARY KEY);
"""


class PaymentConflict(ValueError):
    """The payment id is already recorded for a different member."""


@dataclass(frozen=True)
class Challenge:
    id: str
    question: str
    expires_at: float


def _question() -> tuple[str, str]:
    a = 10 + secrets.randbelow(90)
    b = 1 + secrets.randbelow(9)
    op = secrets.choice("+-*")
    answer = {"+": a + b, "-": a - b, "*": a * b}[op]
    return f"What is {a} {op} {b}?", str(answer)


class BotShield:
    """Give a badge only after a timed question AND a recorded payment.

    path: SQLite file that keeps the state between restarts.
    price_cents: the exact amount that counts.
    min_seconds: a faster answer fails, because people need time to read.
    max_seconds: a slower answer has expired.
    pass_lasts: how long a passed question waits for its payment, in seconds.
    """

    def __init__(
        self,
        path: str,
        *,
        price_cents: int = 100,
        min_seconds: float = 3,
        max_seconds: float = 300,
        pass_lasts: float = 172_800,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if price_cents <= 0:
            raise ValueError("price_cents must be more than zero")
        if not 0 <= min_seconds < max_seconds:
            raise ValueError("min_seconds must be below max_seconds")
        if str(path) == ":memory:":
            raise ValueError("use a file path; each call opens its own connection")
        self._path = path
        self._price = price_cents
        self._min = min_seconds
        self._max = max_seconds
        self._pass_lasts = pass_lasts
        self._clock = clock
        with self._write() as db:
            for statement in _SCHEMA.split(";"):
                db.execute(statement)

    @contextmanager
    def _write(self):
        """One locked transaction, so two requests cannot use one answer twice."""
        db = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def new_challenge(self, member: str) -> Challenge:
        """Make a question. Any older open question for this member stops working."""
        question, answer = _question()
        challenge_id = secrets.token_urlsafe(24)
        now = self._clock()
        with self._write() as db:
            db.execute(
                "UPDATE challenge SET status='replaced' "
                "WHERE member=? AND status='open'",
                (member,),
            )
            db.execute(
                "INSERT INTO challenge VALUES (?,?,?,?,'open',NULL)",
                (challenge_id, member, answer, now),
            )
        return Challenge(challenge_id, question, now + self._max)

    def answer(self, member: str, challenge_id: str, answer: str) -> str:
        """Use up a question.

        Returns "passed", "too_fast", "wrong", "expired" or "unknown".
        Every result ends that question. To try again, make a new one.
        """
        now = self._clock()
        with self._write() as db:
            row = db.execute(
                "SELECT answer, issued FROM challenge "
                "WHERE id=? AND member=? AND status='open'",
                (challenge_id, member),
            ).fetchone()
            if row is None:
                return "unknown"
            right, issued = row
            elapsed = now - issued
            if elapsed > self._max:
                result = "expired"
            elif elapsed < self._min:
                result = "too_fast"
            elif answer.strip() != right:
                result = "wrong"
            else:
                result = "passed"
            db.execute(
                "UPDATE challenge SET status=?, passed=? WHERE id=?",
                (result, now if result == "passed" else None, challenge_id),
            )
            self._give_badge_if_ready(db, member, now)
            return result

    def record_payment(self, member: str, payment_id: str, cents: int) -> bool:
        """Record a payment YOUR SERVER has already confirmed with its processor.

        Never call this with an amount or id that only the browser sent.
        Returns True if it counts. Recording the same payment again is safe.
        """
        if not payment_id:
            raise ValueError("payment_id is required")
        if cents != self._price:
            return False
        now = self._clock()
        with self._write() as db:
            db.execute(
                "INSERT OR IGNORE INTO payment (id, member) VALUES (?,?)",
                (payment_id, member),
            )
            owner, refunded = db.execute(
                "SELECT member, refunded FROM payment WHERE id=?", (payment_id,)
            ).fetchone()
            if owner != member:
                raise PaymentConflict("payment belongs to another member")
            if refunded:
                return False
            self._give_badge_if_ready(db, member, now)
            return True

    def record_refund(self, payment_id: str) -> bool:
        """Record a refund. The badge goes unless another payment still counts."""
        with self._write() as db:
            row = db.execute(
                "SELECT member FROM payment WHERE id=?", (payment_id,)
            ).fetchone()
            if row is None:
                return False
            db.execute("UPDATE payment SET refunded=1 WHERE id=?", (payment_id,))
            if not self._paid(db, row[0]):
                db.execute("DELETE FROM badge WHERE member=?", row)
            return True

    def has_badge(self, member: str) -> bool:
        with self._write() as db:
            return (
                db.execute(
                    "SELECT 1 FROM badge WHERE member=?", (member,)
                ).fetchone()
                is not None
            )

    @staticmethod
    def _paid(db: sqlite3.Connection, member: str) -> bool:
        return (
            db.execute(
                "SELECT 1 FROM payment WHERE member=? AND refunded=0", (member,)
            ).fetchone()
            is not None
        )

    def _give_badge_if_ready(
        self, db: sqlite3.Connection, member: str, now: float
    ) -> None:
        passed = db.execute(
            "SELECT 1 FROM challenge "
            "WHERE member=? AND status='passed' AND passed>=?",
            (member, now - self._pass_lasts),
        ).fetchone()
        if passed and self._paid(db, member):
            db.execute("INSERT OR IGNORE INTO badge VALUES (?)", (member,))
