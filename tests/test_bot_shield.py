import os
import re
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bot_shield import BotShield, PaymentConflict  # noqa: E402


def solve(question):
    a, op, b = re.fullmatch(r"What is (\d+) ([-+*]) (\d+)\?", question).groups()
    a, b = int(a), int(b)
    return str({"+": a + b, "-": a - b, "*": a * b}[op])


class BotShieldTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "shield.db")
        self.now = 1000.0
        self.shield = BotShield(self.path, clock=lambda: self.now)

    def ask(self, member="ann", wait=5):
        c = self.shield.new_challenge(member)
        self.now += wait
        return c

    def do_pass(self, member="ann"):
        c = self.ask(member)
        self.assertEqual(
            self.shield.answer(member, c.id, solve(c.question)), "passed"
        )

    def test_question_then_payment_gives_badge(self):
        self.do_pass()
        self.assertFalse(self.shield.has_badge("ann"))
        self.assertTrue(self.shield.record_payment("ann", "p1", 100))
        self.assertTrue(self.shield.has_badge("ann"))

    def test_payment_then_question_gives_badge(self):
        self.shield.record_payment("ann", "p1", 100)
        self.assertFalse(self.shield.has_badge("ann"))
        self.do_pass()
        self.assertTrue(self.shield.has_badge("ann"))

    def test_time_limits(self):
        for wait, want in [
            (2.9, "too_fast"), (3, "passed"), (300, "passed"), (300.1, "expired"),
        ]:
            with self.subTest(wait=wait):
                self.now = 1000.0  # keeps the sums exact
                c = self.ask(wait=wait)
                self.assertEqual(
                    self.shield.answer("ann", c.id, solve(c.question)), want
                )

    def test_wrong_answer_uses_up_the_question(self):
        c = self.ask()
        self.assertEqual(self.shield.answer("ann", c.id, "no"), "wrong")
        self.assertEqual(
            self.shield.answer("ann", c.id, solve(c.question)), "unknown"
        )

    def test_other_member_cannot_answer(self):
        c = self.ask()
        self.assertEqual(
            self.shield.answer("bob", c.id, solve(c.question)), "unknown"
        )

    def test_new_question_replaces_old(self):
        old = self.ask()
        self.ask()
        self.assertEqual(
            self.shield.answer("ann", old.id, solve(old.question)), "unknown"
        )

    def test_wrong_amount_does_not_count(self):
        self.do_pass()
        for cents in (0, 99, 101, 999):
            self.assertFalse(self.shield.record_payment("ann", f"p{cents}", cents))
        self.assertFalse(self.shield.has_badge("ann"))

    def test_one_payment_cannot_verify_two_members(self):
        self.shield.record_payment("ann", "p1", 100)
        self.do_pass("bob")
        with self.assertRaises(PaymentConflict):
            self.shield.record_payment("bob", "p1", 100)
        self.assertFalse(self.shield.has_badge("bob"))

    def test_old_pass_does_not_count(self):
        self.do_pass()
        self.now += 172_801
        self.shield.record_payment("ann", "p1", 100)
        self.assertFalse(self.shield.has_badge("ann"))
        self.do_pass()
        self.assertTrue(self.shield.has_badge("ann"))

    def test_refund_removes_badge_and_cannot_be_replayed(self):
        self.do_pass()
        self.shield.record_payment("ann", "p1", 100)
        self.assertTrue(self.shield.record_refund("p1"))
        self.assertFalse(self.shield.has_badge("ann"))
        self.assertFalse(self.shield.record_payment("ann", "p1", 100))
        self.assertFalse(self.shield.has_badge("ann"))
        self.assertFalse(self.shield.record_refund("missing"))

    def test_badge_survives_restart(self):
        self.do_pass()
        self.shield.record_payment("ann", "p1", 100)
        self.assertTrue(BotShield(self.path).has_badge("ann"))

    def test_two_requests_cannot_use_one_answer_twice(self):
        c = self.ask()
        with ThreadPoolExecutor(8) as pool:
            got = list(pool.map(
                lambda _: self.shield.answer("ann", c.id, solve(c.question)),
                range(8),
            ))
        self.assertEqual(sorted(got), ["passed"] + ["unknown"] * 7)

    def test_bad_settings(self):
        for bad in ({"price_cents": 0}, {"min_seconds": 9, "max_seconds": 9}):
            with self.assertRaises(ValueError):
                BotShield(self.path, **bad)
        with self.assertRaises(ValueError):
            BotShield(":memory:")


if __name__ == "__main__":
    unittest.main()
