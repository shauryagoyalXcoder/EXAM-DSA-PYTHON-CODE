"""Regression tests using an isolated, deterministic demo database."""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
import logic as L


class Rules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(L, 'DB_PATH', str(Path(tmp.name) / 'db.json'))
        p.start()
        self.addCleanup(p.stop)
        self.at = datetime(2026, 1, 5, 9, tzinfo=L.IST)
        L.save(L._seed(self.at))

    def offer(self, title):
        return next(o for o in L.load()['offers'].values() if o['title'] == title)

    def book(self, member='m1', index=0):
        o = self.offer('Python for Absolute Beginners')
        return L.book(member, o['id'], o['slots'][index]['id'], self.at)

    def test_booking(self):
        r = self.book()
        self.assertTrue(r.ok, r.message)
        self.assertEqual(L.reconcile(L.load(), 'm1'), (7, 7))
        self.assertFalse(self.book('m3').ok)
        self.assertFalse(self.book('m2', 1).ok)
        self.assertEqual(len(L.active_bookings(L.load(), 'm1')), 1)

    def test_invalid_booking(self):
        o = self.offer('Python for Absolute Beginners')
        for member, offer, slot in [('bad', o['id'], o['slots'][0]['id']), ('m1', 'bad', 'bad'), ('m1', o['id'], 'bad')]:
            with self.subTest(member=member, offer=offer, slot=slot):
                self.assertFalse(L.book(member, offer, slot, self.at).ok)
        self.assertFalse(L.book('m1', o['id'], o['slots'][0]['id'], L.to_dt(o['slots'][0]['start'])).ok)

    def test_refunds(self):
        for hours, expected in [(3, 3), (2, 3), (1, 1)]:
            with self.subTest(hours=hours):
                L.save(L._seed(self.at))
                bid = self.book().data['booking_id']
                b = L.load()['bookings'][bid]
                when = L.to_dt(b['start']) - timedelta(hours=hours)
                self.assertFalse(L.cancel('m3', bid, when).ok)
                self.assertTrue(L.cancel('m1', bid, when).ok)
                self.assertEqual(L.reconcile(L.load(), 'm1'), (7+expected, 7+expected))
                self.assertFalse(L.cancel('m1', bid, when).ok)
                self.assertFalse(L.complete('m2', bid, when).ok)
                self.assertTrue(self.book('m3').ok)

    def test_completion_and_rating(self):
        bid = self.book().data['booking_id']
        start = L.to_dt(L.load()['bookings'][bid]['start'])
        self.assertFalse(L.complete('m2', bid, self.at).ok)
        self.assertFalse(L.complete('m3', bid, start).ok)
        self.assertFalse(L.rate('m1', bid, 5).ok)
        self.assertFalse(L.cancel('m1', bid, start).ok)
        self.assertTrue(L.complete('m2', bid, start).ok)
        self.assertEqual(L.reconcile(L.load(), 'm2'), (13, 13))
        self.assertFalse(L.complete('m2', bid, start).ok)
        for stars in [0, 6, True, 2.5]:
            self.assertFalse(L.rate('m1', bid, stars).ok)
        self.assertFalse(L.rate('m3', bid, 5).ok)
        self.assertTrue(L.rate('m1', bid, 5).ok)
        self.assertFalse(L.rate('m1', bid, 4).ok)

    def test_offer_validation(self):
        args = dict(member_id='m1', title='Test offer', category='Programming', level='Beginner', duration=60, cost=3, slot_starts=[self.at+timedelta(hours=1)], at=self.at)
        for change in [dict(title='x'), dict(title='x'*61), dict(category='bad'), dict(level='bad'), dict(duration=45), dict(cost=0), dict(cost=6), dict(cost=True), dict(slot_starts=[]), dict(slot_starts=[self.at]), dict(slot_starts=[self.at+timedelta(days=8)]), dict(slot_starts=[self.at+timedelta(hours=1), self.at+timedelta(minutes=90)])]:
            with self.subTest(change=change):
                self.assertFalse(L.create_offer(**(args | change)).ok)
        self.assertTrue(L.create_offer(**args).ok)
        self.assertFalse(L.create_offer(**args).ok)

    def test_search_and_persistence(self):
        db = L.load()
        self.assertEqual(len(L.search_offers(db, query='Python for Absolute Beginners')), 1)
        rows = L.search_offers(db, sort='Credit cost: low to high')
        self.assertEqual([o['cost'] for o in rows], sorted(o['cost'] for o in rows))
        for mid in db['members']:
            a, b = L.reconcile(db, mid)
            self.assertEqual(a, b)
        self.assertTrue(self.book().ok)
        self.assertEqual(L.load()['members']['m1']['balance'], 7)


if __name__ == '__main__':
    unittest.main(verbosity=2)
