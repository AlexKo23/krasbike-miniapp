"""HTTP adapters for approved deployment; never embed live credentials in the repository."""
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlparse
import json, ssl
from rental_core import VerifiedPayment, RentalError


def post_json(url,data):
    req=Request(url,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'},method='POST')
    with urlopen(req, timeout=60, context=ssl.create_default_context()) as r:return json.load(r)

class Telegram:
    def __init__(self,bot_token):
        if not bot_token or ':' not in bot_token:raise ValueError('BOT_TOKEN not configured')
        self.base='https://api.telegram.org/bot'+bot_token+'/'
    def call(self,method,params):
        try:result=post_json(self.base+method,params)
        except Exception:raise RuntimeError('Telegram request failed') from None
        if not result.get('ok'):raise RuntimeError('Telegram rejected request')
        return result['result']
    def send(self,chat,text,buttons):
        rows=[]
        for label,target in buttons:
            if target.startswith('url:'):
                url=target[4:];p=urlparse(url)
                if p.scheme!='https' or not p.hostname:raise ValueError('Invalid button URL')
                b={'text':label,'url':url}
            else:
                if len(target.encode())>64:raise ValueError('Callback exceeds 64 bytes')
                b={'text':label,'callback_data':target}
            rows.append([b])
        args={'chat_id':chat,'text':text}
        if rows:args['reply_markup']={'inline_keyboard':rows}
        return self.call('sendMessage',args)
    def answer(self,id):return self.call('answerCallbackQuery',{'callback_query_id':id})

class AlfaSandbox:
    """Sandbox only; real payments disabled until merchant settings and 54-FZ receipts verified.
    Official spec: https://alfabank.ru/sme/payservice/internet-acquiring/docs/connection-options/api/rest/
    """
    BASE='https://tws.egopay.ru/api/ab/rest/'
    def __init__(self,login,password,return_url):
        if not login or not password or urlparse(return_url).scheme!='https':raise ValueError('Sandbox credentials and HTTPS return URL required')
        self.auth={'userName':login,'password':password};self.return_url=return_url;self.links={}
    def call(self,method,params):
        req=Request(self.BASE+method,data=urlencode({**self.auth,**params}).encode(),headers={'Content-Type':'application/x-www-form-urlencoded'},method='POST')
        try:
            with urlopen(req,timeout=30, context=ssl.create_default_context()) as response:data=json.load(response)
        except Exception:raise RentalError('Тестовый банк недоступен. Не создавайте повторную оплату.') from None
        if str(data.get('errorCode','0'))!='0':raise RentalError('Тестовый банк не подтвердил операцию. Требуется сверка заказа.')
        return data
    def payment_url(self,order):
        if order['id'] in self.links:return self.links[order['id']]
        d=self.call('register.do',{'orderNumber':order['id'],'amount':str(order['amount']),'currency':'643','returnUrl':self.return_url,'description':'KrasBike TEST rental'})
        link=d.get('formUrl',''); parsed=urlparse(link)
        if parsed.scheme!='https' or not parsed.hostname or not (parsed.hostname.endswith('.egopay.ru') or parsed.hostname.endswith('.alfabank.ru')):raise RentalError('Не получена проверенная ссылка оплаты')
        self.links[order['id']]=link;return link
    def check(self,order):
        d=self.call('getOrderStatusExtended.do',{'orderNumber':order['id']})
        order_number=str(d.get('orderNumber','')); amount=int(d.get('amount',0)); currency=str(d.get('currency',''))
        status='paid' if d.get('orderStatus')==2 and order_number==order['id'] and currency=='643' and amount==order['amount'] else 'pending'
        # Sandbox returns a stable merchant order number; production must store provider orderId and reconcile refunds.
        return VerifiedPayment(order_number,amount,status,currency), 'sandbox:'+order_number
