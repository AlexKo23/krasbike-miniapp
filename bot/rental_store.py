"""Local development store. Synthetic data only until production hosting is approved.
Uses transaction locking and database constraints to prevent double bookings.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import sqlite3, uuid, re
from rental_core import Rental, Tariff, VerifiedPayment, RentalError, verify_payment, renewal_due, reminder_kind

SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS bikes(code TEXT PRIMARY KEY, model TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS rentals(id TEXT PRIMARY KEY, bike TEXT NOT NULL REFERENCES bikes(code), customer INTEGER NOT NULL,
 agreement_version TEXT NOT NULL, accepted_at TEXT NOT NULL, paid_until TEXT, delivered INTEGER NOT NULL DEFAULT 0,
 closed INTEGER NOT NULL DEFAULT 0, pending_days INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS unique_live_bike ON rentals(bike) WHERE closed=0;
CREATE UNIQUE INDEX IF NOT EXISTS unique_live_customer ON rentals(customer) WHERE closed=0;
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, rental TEXT NOT NULL REFERENCES rentals(id), days INTEGER NOT NULL CHECK(days>0),
 amount INTEGER NOT NULL CHECK(amount>0), state TEXT NOT NULL DEFAULT 'pending', provider_ref TEXT UNIQUE, paid_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS unique_pending_order ON orders(rental) WHERE state='pending';
CREATE TABLE IF NOT EXISTS maintenance_visits(id TEXT PRIMARY KEY, rental TEXT NOT NULL REFERENCES rentals(id),
 arrived_at TEXT NOT NULL, confirmed_at TEXT, confirmed_by INTEGER, outcome TEXT,
 CHECK((confirmed_at IS NULL AND confirmed_by IS NULL) OR (confirmed_at IS NOT NULL AND confirmed_by IS NOT NULL)));
CREATE UNIQUE INDEX IF NOT EXISTS unique_open_visit ON maintenance_visits(rental) WHERE confirmed_at IS NULL;
CREATE TABLE IF NOT EXISTS reminders(rental TEXT REFERENCES rentals(id), due TEXT NOT NULL, kind TEXT NOT NULL, local_day TEXT NOT NULL,
 PRIMARY KEY(rental,due,kind,local_day));
'''

class Store:
    def __init__(self,path):
        self.path=path
        with self.transaction() as conn: conn.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        conn=sqlite3.connect(self.path,timeout=10,isolation_level=None)
        conn.row_factory=sqlite3.Row;conn.execute('PRAGMA foreign_keys=ON');conn.execute('BEGIN IMMEDIATE')
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback();raise
        finally: conn.close()

    def add_bike(self,code,model):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,24}",code):raise RentalError("Некорректный номер")
        with self.transaction() as c:c.execute('INSERT INTO bikes(code,model) VALUES (?,?)',(code,model))

    def reserve(self,customer,bike,tariff,agreement_version,now):
        if not agreement_version: raise RentalError('Нужно принять договор')
        rid=uuid.uuid4().hex; oid=uuid.uuid4().hex
        with self.transaction() as c:
            b=c.execute('SELECT enabled FROM bikes WHERE code=?',(bike,)).fetchone()
            if not b or not b['enabled']:raise RentalError('Велосипед недоступен')
            try:
                c.execute('INSERT INTO rentals(id,bike,customer,agreement_version,accepted_at) VALUES (?,?,?,?,?)',(rid,bike,customer,agreement_version,now.isoformat()))
                c.execute('INSERT INTO orders(id,rental,days,amount) VALUES (?,?,?,?)',(oid,rid,tariff.days,tariff.amount_kopecks))
            except sqlite3.IntegrityError as e:raise RentalError('Велосипед уже занят или у клиента есть аренда') from e
        return rid,oid

    def request_renewal(self,customer,rid,tariff):
        with self.transaction() as c:
            r=c.execute('SELECT * FROM rentals WHERE id=? AND customer=? AND delivered=1 AND closed=0',(rid,customer)).fetchone()
            if not r:raise RentalError('Нет активной аренды')
            existing=c.execute('SELECT * FROM orders WHERE rental=? AND state=\'pending\'',(rid,)).fetchone()
            if existing:
                if existing['days']!=tariff.days or existing['amount']!=tariff.amount_kopecks:raise RentalError('Сначала завершите предыдущий заказ')
                return existing['id']
            oid=uuid.uuid4().hex;c.execute('INSERT INTO orders(id,rental,days,amount) VALUES (?,?,?,?)',(oid,rid,tariff.days,tariff.amount_kopecks));return oid

    def apply_payment(self,oid,payment,provider_ref,now):
        if not provider_ref:raise RentalError('Нужен подтверждённый идентификатор банка')
        with self.transaction() as c:
            o=c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
            if not o:raise RentalError('Заказ не найден')
            verify_payment(oid,Tariff(o['days'],o['amount']),payment)
            if o['state']=='paid':
                if o['provider_ref']!=provider_ref:raise RentalError('Идентификатор оплаты не совпадает')
                return False
            if o['state']!='pending':raise RentalError('Заказ закрыт: требуется ручная сверка')
            r=c.execute('SELECT * FROM rentals WHERE id=?',(o['rental'],)).fetchone()
            if r['closed']:raise RentalError('Аренда закрыта: требуется ручная сверка')
            try:c.execute('UPDATE orders SET state=\'paid\',provider_ref=?,paid_at=? WHERE id=?',(provider_ref,now.isoformat(),oid))
            except sqlite3.IntegrityError as e:raise RentalError('Эта оплата уже привязана к другому заказу') from e
            if r['delivered']:
                due=renewal_due(datetime.fromisoformat(r['paid_until']),now,o['days'])
                c.execute('UPDATE rentals SET paid_until=? WHERE id=?',(due.isoformat(),r['id']))
            else:
                c.execute('UPDATE rentals SET pending_days=pending_days+? WHERE id=?',(o['days'],r['id']))
            return True

    def confirm_handover(self,rid,now):
        with self.transaction() as c:
            r=c.execute('SELECT * FROM rentals WHERE id=? AND closed=0',(rid,)).fetchone()
            if not r or r['delivered'] or not r['pending_days']:raise RentalError('Не найдена оплаченная аренда к выдаче')
            due=now+timedelta(days=r['pending_days'])
            c.execute('UPDATE rentals SET delivered=1,paid_until=?,pending_days=0 WHERE id=?',(due.isoformat(),rid));return due

    def customer_rental(self,customer):
        with self.transaction() as c:
            row=c.execute('SELECT * FROM rentals WHERE customer=? AND closed=0',(customer,)).fetchone()
            if row:return dict(row)

    def pending_reminders(self,now,local_day):
        # Send outside transaction and record delivery only when Telegram returns success.
        with self.transaction() as c:
            result=[]
            for row in c.execute('SELECT * FROM rentals WHERE closed=0 AND delivered=1'):
                r=Rental(row['customer'],row['bike'],datetime.fromisoformat(row['paid_until']),True)
                kind=reminder_kind(r,now)
                if not kind:continue
                if not c.execute('SELECT 1 FROM reminders WHERE rental=? AND due=? AND kind=? AND local_day=?',(row['id'],row['paid_until'],kind,local_day)).fetchone():
                    result.append((row['id'],r.customer,r.bike,row['paid_until'],kind,local_day))
            return result

    def mark_reminder_sent(self, reminder):
        rid,_,_,due,kind,local_day=reminder
        with self.transaction() as c:c.execute('INSERT OR IGNORE INTO reminders VALUES (?,?,?,?)',(rid,due,kind,local_day))

    def close_rental(self,rid):
        # Admin operation; closure may require payment/debt reconciliation first.
        with self.transaction() as c:
            row=c.execute('SELECT * FROM rentals WHERE id=? AND closed=0',(rid,)).fetchone()
            if not row:raise RentalError('Нет открытой аренды')
            if c.execute('SELECT 1 FROM orders WHERE rental=? AND state=\'pending\'',(rid,)).fetchone():raise RentalError('Сначала сверить незакрытый платёж')
            c.execute('UPDATE rentals SET closed=1 WHERE id=?',(rid,))

    def mark_maintenance_arrival(self,customer,now):
        with self.transaction() as c:
            r=c.execute('SELECT * FROM rentals WHERE customer=? AND delivered=1 AND closed=0',(customer,)).fetchone()
            if not r:raise RentalError('У вас нет действующего договора аренды')
            v=c.execute('SELECT * FROM maintenance_visits WHERE rental=? AND confirmed_at IS NULL',(r['id'],)).fetchone()
            if v:return dict(v),False
            vid=uuid.uuid4().hex;c.execute('INSERT INTO maintenance_visits(id,rental,arrived_at) VALUES (?,?,?)',(vid,r['id'],now.isoformat()))
            data=dict(c.execute('SELECT * FROM maintenance_visits WHERE id=?',(vid,)).fetchone());data['bike']=r['bike'];data['customer']=r['customer'];return data,True

    def list_maintenance(self,staff_id,staff_ids):
        if staff_id not in staff_ids:raise RentalError('Доступ только сотрудникам')
        with self.transaction() as c:
            return [dict(row) for row in c.execute('SELECT v.*,r.bike,r.customer FROM maintenance_visits v JOIN rentals r ON r.id=v.rental ORDER BY arrived_at DESC LIMIT 100')]

    def confirm_maintenance(self,visit_id,staff_id,staff_ids,now,outcome='completed'):
        if staff_id not in staff_ids:raise RentalError('Доступ только сотрудникам')
        if outcome not in ('completed','not_completed'):raise RentalError('Некорректный результат')
        with self.transaction() as c:
            if c.execute('UPDATE maintenance_visits SET confirmed_at=?,confirmed_by=?,outcome=? WHERE id=? AND confirmed_at IS NULL',(now.isoformat(),staff_id,outcome,visit_id)).rowcount != 1:
                raise RentalError('Отметка не найдена или уже подтверждена')

    def get_bike(self,bike):
        with self.transaction() as c:
            r=c.execute('SELECT b.*, EXISTS(SELECT 1 FROM rentals WHERE bike=b.code AND closed=0) occupied FROM bikes b WHERE code=?',(bike,)).fetchone()
            return dict(r) if r else None

    def get_order(self,customer,oid):
        with self.transaction() as c:
            r=c.execute('SELECT o.*, r.bike, r.customer FROM orders o JOIN rentals r ON r.id=o.rental WHERE o.id=? AND r.customer=?',(oid,customer)).fetchone()
            if not r:raise RentalError('Заказ не найден')
            return dict(r)

    def customer_pending_order(self,customer):
        with self.transaction() as c:
            r=c.execute('SELECT o.* FROM orders o JOIN rentals r ON r.id=o.rental WHERE r.customer=? AND r.closed=0 AND o.state=\'pending\'',(customer,)).fetchone()
            return dict(r) if r else None

    def pending_handovers(self,staff_id,staff_ids):
        if staff_id not in staff_ids:raise RentalError('Доступ только сотрудникам')
        with self.transaction() as c:
            return [dict(row) for row in c.execute('SELECT id,bike,customer,pending_days FROM rentals WHERE delivered=0 AND closed=0 AND pending_days>0 ORDER BY accepted_at LIMIT 100')]
