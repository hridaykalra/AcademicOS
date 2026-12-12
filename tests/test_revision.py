from datetime import date, timedelta
import unittest

from academicos.engines.revision import attention, step


class RevisionTests(unittest.TestCase):
    def test_good_good_again(self):
        monday = date(2026, 12, 14)
        first = step(None, monday, "good")
        self.assertEqual(first.due, monday + timedelta(days=1))
        second = step(first, first.due, "good")
        self.assertEqual(second.due, monday + timedelta(days=4))
        third = step(second, second.due, "again")
        self.assertEqual(third.due, monday + timedelta(days=5))

    def test_evidence_and_request_reasons(self):
        day = date(2026, 12, 14)
        first = step(None, day, "easy")
        self.assertEqual(step(first, day, "easy", "low").stage, 1)
        self.assertEqual(step(first, day, request=True).due, day)
        self.assertEqual(attention([("hard", None, None)]), [])
        self.assertEqual(len(attention([("hard", "low", 3), ("again", None, 3)])), 3)
