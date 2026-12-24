"""Telegram chat workflow; adapter is injectable for testability.
Do not connect live customers until local hosting, approved documents and payments are ready.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from rental_core import Rental, RentalError, Tariff, parse_start
import re

class Flow:
    def __init__(self,store,bank,telegram,staff_ids,tariffs,agreement_url,agreement_version,privacy_url):
        self.store=store; self.bank=bank; self.tg=telegram; self.staff=set(staff_ids); self.tariffs={t.days:t for t in tariffs}
        self.agreement_url=agreement_url; self.agreement_version=agreement_version;self.privacy_url=privacy_url
        if not self.agreement_url or not self.privacy_url or not self.agreement_version:raise ValueError('Требуются утвержденные договор и политика обработки данных')

    def send(self,chat,text,*buttons):
        return self.tg.send(chat,text,list(buttons))

    def home(self,chat,customer,now):
        row=self.store.customer_rental(customer)
        if not row:return self.send(chat,'КрасБайк 🚲\nОтсканируйте QR-код на велосипеде, чтобы начать аренду.')
        if not row['delivered']:
            pending=self.store.customer_pending_order(customer)
            if pending:return self.send(chat,'Аренда ожидает оплаты.',('Перейти к оплате','pay:'+pending['id']))
            return self.send(chat,'Оплата подтверждена. Получите велосипед у сотрудника.')
        due=datetime.fromisoformat(row['paid_until']); status='Активна' if now<due else 'Просрочена'
        local=due.astimezone(ZoneInfo('Asia/Krasnoyarsk')).strftime('%d.%m.%Y %H:%M')
        return self.send(chat,f'Ваш велосипед: №{row["bike"]}\nАренда: {status}\nОплачено до: {local}',('Продлить','renew'),('Приехал на ТО','maintenance'))

    def show_bike(self,chat,bike):
        row=self.store.get_bike(bike)
        if not row or not row['enabled'] or row['occupied']:return self.send(chat,'Этот велосипед сейчас недоступен. Обратитесь к сотруднику.')
        return self.send(chat,f'🚲 Велосипед №{bike}\n{row["model"]}\nВыберите срок аренды.',*[(f'{t.days} дн. — {t.amount_kopecks/100:,.0f} ₽',f'terms:{bike}:{t.days}') for t in self.tariffs.values()])

    def handle(self,update,now=None):
        now=now or datetime.now(timezone.utc)
        cb=update.get('callback_query');msg=cb.get('message') if cb else update.get('message')
        if not msg or msg['chat'].get('type')!='private':return
        chat=msg['chat']['id'];sender=cb.get('from') if cb else msg.get('from');uid=sender['id']
        if chat!=uid:return
        try:
            if not cb:
                text=msg.get('text',''); bike=parse_start(text)
                if bike:return self.show_bike(chat,bike)
                if text in ('/staff','/staff TO'):
                    if uid not in self.staff:raise RentalError('Доступ только сотрудникам')
                    for row in self.store.pending_handovers(uid,self.staff):
                        self.send(chat,f'Получение №{row["bike"]}, клиент {row["customer"]}',('Подтвердить выдачу','handover:'+row['id']))
                    for row in self.store.list_maintenance(uid,self.staff):
                        if not row['confirmed_at']:self.send(chat,f'ТО: №{row["bike"]}, клиент {row["customer"]}\nЧек-ин: {row["arrived_at"]}',('ТО выполнено','confirm_to:'+row['id']),('Не выполнено','reject_to:'+row['id']))
                    return self.send(chat,'Список ожидающих выдачи и ТО обновлён.')
                return self.home(chat,uid,now)
            data=cb.get('data',''); self.tg.answer(cb['id'])
            if data=='home':return self.home(chat,uid,now)
            if data=='renew':
                return self.send(chat,'Выберите срок продления.',*[(f'{t.days} дн. — {t.amount_kopecks/100:,.0f} ₽',f'renew:{t.days}') for t in self.tariffs.values()])
            if data=='maintenance':
                visit,created=self.store.mark_maintenance_arrival(uid,now)
                if created:
                    for staff in self.staff:self.send(staff,f'Курьер {uid} отметил приезд на ТО. Велосипед №{visit["bike"]}.',('ТО выполнено','confirm_to:'+visit['id']),('Не выполнено','reject_to:'+visit['id']))
                return self.send(chat,'Отметка о приезде сохранена. Ожидайте подтверждения сотрудника.')
            parts=data.split(':')
            if parts[0]=='terms' and len(parts)==3:
                bike=parts[1];t=self.tariffs.get(int(parts[2]));row=self.store.get_bike(bike)
                if not t or not row or row['occupied'] or not row['enabled']:raise RentalError('Велосипед или тариф недоступны')
                return self.send(chat,f'Велосипед №{bike}, {t.days} дн., {t.amount_kopecks/100:,.0f} ₽. Перед оплатой прочитайте договор и политику обработки данных. Подтверждая, вы принимаете договор версии {self.agreement_version}.',('Договор','url:'+self.agreement_url),('Политика данных','url:'+self.privacy_url),('Принять договор','accept:'+bike+':'+str(t.days)))
            if parts[0]=='accept' and len(parts)==3:
                t=self.tariffs.get(int(parts[2]));
                if not t:raise RentalError('Тариф недоступен')
                _,oid=self.store.reserve(uid,parts[1],t,self.agreement_version,now)
                return self.send(chat,'Велосипед зарезервирован, оплатите аренду через банк.',('Оплатить','pay:'+oid))
            if parts[0]=='renew' and len(parts)==2:
                row=self.store.customer_rental(uid);t=self.tariffs.get(int(parts[1]));
                if not row or not t:raise RentalError('Нет аренды или тариф недоступен')
                oid=self.store.request_renewal(uid,row['id'],t);return self.send(chat,'Заказ на продление создан.',('Оплатить','pay:'+oid))
            if parts[0]=='pay' and len(parts)==2:
                order=self.store.get_order(uid,parts[1]);
                if order['state']!='pending':return self.home(chat,uid,now)
                url=self.bank.payment_url(order)
                return self.send(chat,f'Заказ: {order["amount"]/100:,.0f} ₽\nВыберите СБП на странице банка.',('Оплата в банке','url:'+url),('Проверить оплату','check:'+order['id']))
            if parts[0]=='check' and len(parts)==2:
                order=self.store.get_order(uid,parts[1]); payment,ref=self.bank.check(order)
                if payment.status!='paid':return self.send(chat,'Банк пока не подтвердил оплату.',('Проверить ещё раз','check:'+order['id']))
                self.store.apply_payment(order['id'],payment,ref,now);return self.home(chat,uid,now)
            if len(parts)==2 and parts[0] in ('confirm_to','reject_to','handover'):
                if uid not in self.staff:raise RentalError('Доступ только сотрудникам')
                if parts[0]=='handover':self.store.confirm_handover(parts[1],now);return self.send(chat,'Выдача подтверждена, срок аренды начался.')
                self.store.confirm_maintenance(parts[1],uid,self.staff,now,'completed' if parts[0]=='confirm_to' else 'not_completed');return self.send(chat,'Результат ТО сохранён.')
            return self.home(chat,uid,now)
        except (RentalError,ValueError) as e:
            return self.send(chat,str(e))
        except Exception:
            return self.send(chat,'Сервис временно недоступен. Обратитесь к сотруднику. Не повторяйте оплату, если деньги уже списаны.')

    def reminders(self,now=None):
        now=now or datetime.now(timezone.utc);day=now.astimezone(ZoneInfo('Asia/Krasnoyarsk')).date().isoformat()
        for item in self.store.pending_reminders(now,day):
            _,uid,bike,due,kind,_=item
            text=(f'Просрочена аренда велосипеда №{bike}. Продлите аренду или свяжитесь с КрасБайк.' if kind=='overdue' else f'Аренда велосипеда №{bike} заканчивается менее чем через 24 часа.')
            try:
                if self.send(uid,text,('Продлить','renew')):self.store.mark_reminder_sent(item)
            except Exception:continue
