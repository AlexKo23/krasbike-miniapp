import unittest
from datetime import datetime, timedelta, timezone
from rental_core import *

class Tests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026,12,25,0,tzinfo=timezone.utc)
        self.tariff = Tariff(7,350000)
    def test_qr(self):
        self.assertEqual(deep_link('001'), 'https://t.me/Krasbike_bot?start=bike_001')
        self.assertEqual(parse_start('/start bike_001'), '001')
        self.assertIsNone(parse_start('/start invalid'))
    def test_payment(self):
        verify_payment('a',self.tariff,VerifiedPayment('a',350000,'paid'))
        for p in (VerifiedPayment('b',350000,'paid'), VerifiedPayment('a',1,'paid'), VerifiedPayment('a',350000,'pending'),VerifiedPayment('a',350000,'paid','840')):
            with self.assertRaises(RentalError): verify_payment('a',self.tariff,p)
    def test_status(self):
        r=Rental(100,'001',self.now+timedelta(days=7),True)
        self.assertEqual(r.status(self.now),'active')
        self.assertEqual(r.status(self.now+timedelta(days=7)),'overdue')
        self.assertEqual(Rental(100,'001',self.now,False).status(self.now),'awaiting_handover')
        self.assertEqual(Rental(100,'001').status(self.now),'awaiting_payment')
    def test_renewal(self):
        due=self.now+timedelta(days=1)
        self.assertEqual(renewal_due(due,self.now,7),self.now+timedelta(days=8))
        self.assertEqual(renewal_due(due,self.now+timedelta(days=3),7),self.now+timedelta(days=8))
    def test_reminders(self):
        r=Rental(100,'001',self.now+timedelta(hours=24),True)
        self.assertEqual(reminder_kind(r,self.now),'due_soon')
        self.assertEqual(reminder_kind(r,self.now+timedelta(hours=24)),'overdue')
        self.assertIsNone(reminder_kind(r,self.now-timedelta(hours=1)))
        self.assertIsNone(reminder_kind(Rental(100,'001',self.now,False),self.now))

if __name__=='__main__': unittest.main()
