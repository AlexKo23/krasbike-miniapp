from tempfile import TemporaryDirectory
from datetime import datetime, timedelta, timezone
import unittest
from rental_core import *
from rental_store import Store

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=Store(self.tmp.name+'/test.db');self.s.add_bike('001','Liming V8 Max');self.s.add_bike('002','Liming V8 Max')
        self.now=datetime(2026,12,25,tzinfo=timezone.utc);self.t=Tariff(7,350000)
    def test_booking_payment_and_reminders(self):
        rid,oid=self.s.reserve(1,'001',self.t,'draft-test',self.now)
        with self.assertRaises(RentalError):self.s.reserve(2,'001',self.t,'draft-test',self.now)
        with self.assertRaises(RentalError):self.s.reserve(1,'002',self.t,'draft-test',self.now)
        with self.assertRaises(RentalError): self.s.confirm_handover(rid,self.now)
        with self.assertRaises(RentalError): self.s.apply_payment(oid,VerifiedPayment(oid,100,'paid'),'p1',self.now)
        self.assertTrue(self.s.apply_payment(oid,VerifiedPayment(oid,350000,'paid'),'p1',self.now))
        self.assertFalse(self.s.apply_payment(oid,VerifiedPayment(oid,350000,'paid'),'p1',self.now))
        due=self.s.confirm_handover(rid,self.now+timedelta(hours=1))
        self.assertEqual(due,self.now+timedelta(days=7,hours=1))
        reminders=self.s.pending_reminders(due-timedelta(hours=2),'2027-01-01');self.assertEqual(len(reminders),1)
        self.s.mark_reminder_sent(reminders[0]);self.assertEqual(self.s.pending_reminders(due-timedelta(hours=1),'2027-01-01'),[])
        self.assertEqual(self.s.pending_reminders(due,'2027-01-01')[0][4],'overdue')
        oid2=self.s.request_renewal(1,rid,self.t);self.assertEqual(oid2,self.s.request_renewal(1,rid,self.t))
        with self.assertRaises(RentalError):self.s.request_renewal(2,rid,self.t)
        self.s.apply_payment(oid2,VerifiedPayment(oid2,350000,'paid'),'p2',due)
        self.assertEqual(self.s.customer_rental(1)['paid_until'],(due+timedelta(days=7)).isoformat())
    def test_maintenance(self):
        rid,oid=self.s.reserve(1,'001',self.t,'draft-test',self.now)
        with self.assertRaises(RentalError):self.s.mark_maintenance_arrival(1,self.now)
        self.s.apply_payment(oid,VerifiedPayment(oid,350000,'paid'),'p1',self.now)
        self.s.confirm_handover(rid,self.now)
        visit,new=self.s.mark_maintenance_arrival(1,self.now);self.assertTrue(new);self.assertEqual(visit['bike'],'001')
        duplicate,new=self.s.mark_maintenance_arrival(1,self.now);self.assertFalse(new);self.assertEqual(duplicate['id'],visit['id'])
        with self.assertRaises(RentalError):self.s.confirm_maintenance(visit['id'],1,{999},self.now)
        self.s.confirm_maintenance(visit['id'],999,{999},self.now)
        self.assertEqual(self.s.list_maintenance(999,{999})[0]['outcome'],'completed')
        with self.assertRaises(RentalError):self.s.confirm_maintenance(visit['id'],999,{999},self.now)
    def test_invalid_bike(self):
        with self.assertRaises(RentalError):self.s.reserve(1,'999',self.t,'draft-test',self.now)
        with self.assertRaises(RentalError):self.s.reserve(1,'001',self.t,'',self.now)

if __name__=='__main__':unittest.main()
