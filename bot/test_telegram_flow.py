import unittest
from tempfile import TemporaryDirectory
from datetime import datetime, timezone
from rental_core import Tariff, VerifiedPayment
from rental_store import Store
from telegram_flow import Flow

class FakeTelegram:
    def __init__(self): self.messages=[]
    def send(self,chat,text,buttons):self.messages.append((chat,text,buttons));return True
    def answer(self,id): pass
class FakeBank:
    def payment_url(self,order):return 'https://example.invalid/pay/'+order['id']
    def check(self,order):return VerifiedPayment(order['id'],order['amount'],'paid'), 'fake-'+order['id']

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.store=Store(tmp.name+'/db.sqlite');self.store.add_bike('001','Liming V8 Max')
        self.tg=FakeTelegram();self.flow=Flow(self.store,FakeBank(),self.tg,{999},[Tariff(7,350000)],'https://example.invalid/terms','test-v1','https://example.invalid/privacy');self.now=datetime(2026,12,25,tzinfo=timezone.utc)
    def msg(self,uid,text):self.flow.handle({'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid},'text':text}},self.now)
    def cb(self,uid,data):self.flow.handle({'callback_query':{'id':'1','message':{'chat':{'id':uid,'type':'private'}},'from':{'id':uid},'data':data}},self.now)
    def test_from_qr_to_maintenance(self):
        self.msg(1,'/start bike_001');self.assertIn('Выберите срок',self.tg.messages[-1][1])
        self.cb(1,'terms:001:7');self.assertIn('договор',self.tg.messages[-1][1])
        self.cb(1,'accept:001:7');oid=self.store.customer_pending_order(1)['id']
        self.cb(2,'pay:'+oid);self.assertEqual(self.tg.messages[-1][1],'Заказ не найден')
        self.cb(1,'pay:'+oid);self.assertIn('Выберите СБП',self.tg.messages[-1][1]);self.cb(1,'check:'+oid)
        self.assertIn('Оплата подтверждена',self.tg.messages[-1][1]);rid=self.store.customer_rental(1)['id']
        self.cb(1,'handover:'+rid);self.assertIn('Доступ только',self.tg.messages[-1][1]);self.cb(999,'handover:'+rid);self.msg(1,'/start')
        self.assertIn('Активна',self.tg.messages[-1][1]);self.cb(1,'maintenance')
        visit=self.store.list_maintenance(999,{999})[0];self.cb(999,'confirm_to:'+visit['id']);self.assertEqual(self.store.list_maintenance(999,{999})[0]['outcome'],'completed')

if __name__=='__main__':unittest.main()
