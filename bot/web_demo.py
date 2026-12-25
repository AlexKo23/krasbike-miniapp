"""KrasBike isolated browser demo. Synthetic data only; no bank/SMS requests."""
import os, re, secrets, tempfile, time, threading, html, hmac
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs, urlencode
from rental_store import Store
from rental_core import Tariff, VerifiedPayment, RentalError

WEEK = Tariff(7,350000)
TZ = ZoneInfo("Asia/Krasnoyarsk")
ROOT = Path(os.environ.get("KRASBIKE_DEMO_DIR", tempfile.gettempdir()+"/krasbike-web-demo"))
ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
LOCK=threading.RLock()
SESSIONS={}
TTL=3600*8
MAX_SESSIONS=60
def now(): return datetime.now(timezone.utc)
def esc(s): return html.escape(str(s),quote=True)
def rub(k): return f"{k//100:,}".replace(","," ")+" ₽"
def date(s):
    if not s: return "—"
    if isinstance(s,str): s=datetime.fromisoformat(s)
    return s.astimezone(TZ).strftime("%d.%m.%Y %H:%M")
def customer_name(i): return {1:"Тестовый курьер №1",2:"Тестовый курьер №2",3:"Тестовый курьер №3"}.get(i,"Тестовый клиент")
def status(r):
    if not r: return "Свободен","ok"
    if r["closed"]: return "Возвращён","muted"
    if not r["delivered"]:
        return ("Оплачен, ожидает выдачи","warn") if r["pending_days"] else ("Ожидает оплаты","warn")
    if datetime.fromisoformat(r["paid_until"])<=now(): return "Просрочено","danger"
    return "Аренда активна","ok"
def badge(label,cls): return f'<span class="badge {cls}">{esc(label)}</span>'
def session(sid):
    with LOCK:
        ts=time.monotonic()
        for key in list(SESSIONS):
            if ts-SESSIONS[key]["last"]>TTL:
                old=SESSIONS[key]
                if old['lock'].acquire(blocking=False):
                    try:
                        del SESSIONS[key]
                        Path(old['db'].path).unlink(missing_ok=True)
                    finally:old['lock'].release()
        if sid in SESSIONS:
            SESSIONS[sid]["last"]=ts
            return sid, SESSIONS[sid], False
        if len(SESSIONS)>=MAX_SESSIONS: raise RentalError("Демо занято. Попробуйте позже.")
        sid=secrets.token_urlsafe(24)
        store=Store(str(ROOT/(sid+".sqlite")))
        for code in ("KB-001","KB-002","KB-003"): store.add_bike(code,"Liming V8 Max")
        t=now()
        for ident,bike,start in [(2,"KB-002",t-timedelta(days=9)),(3,"KB-003",t-timedelta(days=2))]:
            rid,oid=store.reserve(ident,bike,WEEK,"demo-v1",start)
            store.apply_payment(oid,VerifiedPayment(oid,WEEK.amount_kopecks,"paid"),"demo:"+oid,start)
            store.confirm_handover(rid,start)
        s={"db":store,"csrf":secrets.token_urlsafe(24),"admin":False,"last":ts,"lock":threading.RLock()}
        SESSIONS[sid]=s
        return sid,s,True

CSS=""":root{--ink:#131b20;--muted:#617279;--accent:#ff8b38;--accent2:#f0f7f4;--line:#e4e9e9;--green:#126d46;--red:#b72f28}*{box-sizing:border-box}body{margin:0;color:var(--ink);background:#f4f6f5;font:16px/1.5 system-ui,-apple-system,Arial,sans-serif}main{max-width:980px;margin:auto;padding:20px 20px 48px}header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:16px}.logo{font-size:30px;font-weight:950;letter-spacing:-1.6px;color:#152720}.logo b{color:#e26c24}.demo{font-weight:800;letter-spacing:1px;color:#9e4b19;font-size:12px;background:#ffe8ce;padding:7px 10px;border-radius:20px}.notice{font-size:13px;color:#7a4c24;background:#fff2e4;border:1px solid #f6d5aa;padding:12px;border-radius:12px}.nav{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:15px 0}.nav a{font-weight:700;color:#1b4237;text-decoration:none;padding:9px 13px;border:1px solid #cedcd5;border-radius:12px;background:white}.card{background:white;border:1px solid var(--line);border-radius:20px;padding:22px;margin:14px 0;box-shadow:0 6px 20px #13302006}.hero{background:#1b3d30;color:white;padding:25px;border-radius:24px;margin:14px 0}.hero .muted{color:#cfdfd7}.hero h1{margin-top:5px;font-size:30px}.hero .price{font-size:39px;font-weight:900;letter-spacing:-1px}.bike{font-size:40px}.eyebrow{font-size:12px;text-transform:uppercase;letter-spacing:1.6px;font-weight:850}.muted{color:var(--muted);font-size:14px}.row{display:flex;justify-content:space-between;gap:14px;align-items:center;padding:11px 0;border-bottom:1px solid var(--line)}.row:last-child{border:0}.badge{display:inline-block;font-size:12px;font-weight:850;border-radius:999px;padding:4px 10px;white-space:normal}.ok{background:#e2f4e9;color:#126d46}.warn{background:#fff0d6;color:#875110}.danger{background:#ffdfdc;color:#a62222}.badge.muted{background:#edf0f0}.button,button{display:inline-block;border:0;border-radius:13px;background:var(--accent);padding:13px 18px;font:inherit;font-weight:850;color:#291500;text-decoration:none;text-align:center;cursor:pointer}form button{width:100%;margin-top:8px}.secondary{background:#e8f0ed;color:#173c2b}.tiny{font-size:14px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.metric{padding:18px;border:1px solid var(--line);border-radius:16px;background:#fff}.metric strong{display:block;font-size:24px;letter-spacing:-.7px}.metric.red strong{color:var(--red)}h1,h2,h3{line-height:1.2;margin:0 0 12px}h2{font-size:21px}h3{font-size:17px}.list{overflow-x:auto}table{width:100%;border-collapse:collapse;min-width:620px}th,td{text-align:left;padding:12px 8px;border-bottom:1px solid var(--line);font-size:14px;vertical-align:top}th{color:var(--muted);font-size:12px;text-transform:uppercase}input[type=checkbox]{width:19px;height:19px;vertical-align:middle;accent-color:#e37224}.error{background:#ffdfdc;color:#a62222;padding:12px;border-radius:12px;font-weight:700}.success{background:#e2f4e9;color:#126d46;padding:12px;border-radius:12px}.item{padding:15px 0;border-bottom:1px solid var(--line)}.item:last-child{border-bottom:0}.inline{display:inline-block}.inline button{width:auto}.due{font-size:23px;font-weight:850}.small{font-size:12px}.footer{color:#617279;font-size:12px;margin-top:20px}@media(max-width:600px){main{padding:14px 14px 36px}.hero,.card{padding:18px}.logo{font-size:26px}.hero h1{font-size:26px}.row{align-items:flex-start}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.metric{padding:13px}.metric strong{font-size:21px}.list table{min-width:560px}}"""
def form(s,action,label,fields=None,extra="",klass=""):
    inp=f'<input type="hidden" name="csrf" value="{esc(s["csrf"])}">'
    for k,v in (fields or {}).items(): inp+=f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">'
    return f'<form class="{esc(klass)}" action="{esc(action)}" method="post">{inp}{extra}<button type="submit">{esc(label)}</button></form>'
def render(s,title,body,msg="",error=False):
    return '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(title)+' | КрасБайк</title><style>'+CSS+'</style></head><body><main><header><div class="logo">Крас<b>Байк</b></div><div class="demo">ТЕСТОВЫЙ РЕЖИМ</div></header><div class="notice">Демонстрация на вымышленных данных. Реальные списания, SMS и сбор персональных данных отключены.</div><nav class="nav"><a href="/?bike=KB-001">Курьер</a><a href="/admin">Кабинет владельца</a></nav>'+ (f'<p class="{"error" if error else "success"}">{esc(msg)}</p>' if msg else "")+body+'<div class="footer">КрасБайк · Красноярск<br>Перед запуском необходимо подключить банк, кассу, авторизацию, SMS и защищённое соединение.</div></main></body></html>'
def client(s,bike):
    store=s["db"]
    if bike not in ("KB-001","KB-002","KB-003"): return '<section class="card"><h1>Велосипед не найден</h1><p>Проверьте QR-код.</p></section>'
    b=store.get_bike(bike); r=store.customer_rental(1); own=r and r["bike"]==bike
    label,cl=status(r if own else None)
    if b["occupied"] and not own: label,cl="Занят","warn"
    content=f'<section class="hero"><div class="eyebrow">Электровелосипед {esc(bike)}</div><div class="bike">🚲</div><h1>{esc(b["model"])}</h1>{badge(label,cl)}<div class="price">3 500 ₽</div><div class="muted">за 7 дней аренды · тестовый тариф</div></section>'
    if not r and not b["occupied"]:
        extra='<label><input type="checkbox" name="agree" value="yes" required> Принимаю тестовые условия аренды</label><p class="muted">Договор здесь демонстрационный. Не вводите реальные ФИО и телефон.</p>'
        content+='<section class="card"><h2>Оформить аренду</h2><p>Клиент: Тестовый курьер №1</p>'+form(s,"/reserve","Продолжить к оплате",{"bike":bike},extra)+'</section>'
    elif not own:
        content+='<section class="card"><h2>Этот велосипед сейчас недоступен</h2><a href="/?bike=KB-001">Моя тестовая аренда</a></section>'
    else:
        o=store.customer_pending_order(1)
        if o:
            content+=f'<section class="card"><h2>Оплата через СБП</h2><div class="row"><span>К оплате</span><strong>{rub(o["amount"])}</strong></div><p class="muted">Тестовый ответ банка, без перевода денег.</p>'+form(s,"/pay","Имитировать подтверждение банка",{"order":o["id"]})+'</section>'
        if not r["delivered"] and r["pending_days"]:
            content+='<section class="card"><h2>Оплата подтверждена</h2><p>Сотрудник выдаст велосипед и запустит срок аренды.</p><a class="button secondary" href="/admin">Проверить выдачу в кабинете</a></section>'
        if r["delivered"]:
            with store.transaction() as c:
                visits=list(c.execute("SELECT * FROM maintenance_visits WHERE rental=? ORDER BY arrived_at DESC",(r["id"],)))
            content+='<section class="card"><h2>Моя аренда</h2><p class="muted">Оплачено до (Красноярск)</p><div class="due">'+esc(date(r["paid_until"]))+'</div>'
            if not o: content+=form(s,"/renew","Продлить на неделю · 3 500 ₽")
            latest=visits[0] if visits else None
            if latest and not latest["confirmed_at"]:
                content+='<p class="success">Отметка о приезде на ТО отправлена сотруднику.</p>'
            else:
                if latest: content+='<p class="muted">Последнее ТО: '+esc(date(latest["confirmed_at"]))+' · '+("Выполнено" if latest["outcome"]=="completed" else "Не выполнено")+'</p>'
                content+=form(s,"/maintenance","Приехал на ТО")
            content+='</section>'
    content+='<section class="card"><h2>Напоминания об оплате</h2><p>За сутки до конца аренды, при просрочке и при следующем напоминании. SMS пока не отправляются.</p></section>'
    return content
def owner(s):
    if not s["admin"]:
        return '<section class="card"><h1>Кабинет владельца</h1><p>В рабочей версии требуется персональный защищённый вход. Здесь доступен только изолированный демонстрационный кабинет, без реальных данных.</p>'+form(s,"/admin/demo-login","Войти в тестовый кабинет")+'</section>'
    store=s["db"]
    with store.transaction() as c:
        rentals=[dict(r) for r in c.execute("SELECT * FROM rentals ORDER BY accepted_at DESC")]
        orders=[dict(o) for o in c.execute("SELECT o.*,r.bike,r.customer FROM orders o JOIN rentals r ON r.id=o.rental ORDER BY COALESCE(o.paid_at,'') DESC")]
    paid=[o for o in orders if o["state"]=="paid"]
    live=[r for r in rentals if not r["closed"]]
    overdue=[r for r in live if status(r)[1]=="danger"]
    visits=store.list_maintenance(999,{999})
    handovers=store.pending_handovers(999,{999})
    out='<h1>Кабинет владельца</h1><p class="muted">Тестовый парк · время Красноярска</p><div class="grid"><div class="metric"><span class="muted">Получено (тест)</span><strong>'+rub(sum(o["amount"] for o in paid))+'</strong></div><div class="metric"><span class="muted">Оплаченных заказов</span><strong>'+str(len(paid))+'</strong></div><div class="metric"><span class="muted">Активные аренды</span><strong>'+str(sum(r["delivered"] and not r["closed"] for r in live))+'</strong></div><div class="metric red"><span class="muted">Просрочено</span><strong>'+str(len(overdue))+'</strong></div></div>'
    out+='<section class="card"><h2>Аренда и должники</h2><div class="list"><table><thead><tr><th>Клиент</th><th>Байк</th><th>Оплачено до</th><th>Статус</th></tr></thead><tbody>'
    for r in sorted(live,key=lambda r: status(r)[1]!="danger"):
        label,cl=status(r);out+=f'<tr><td>{esc(customer_name(r["customer"]))}</td><td>{esc(r["bike"])}</td><td>{esc(date(r["paid_until"]))}</td><td>{badge(label,cl)}</td></tr>'
    out+='</tbody></table></div></section><section class="card"><h2>История платежей</h2><div class="list"><table><thead><tr><th>Кто</th><th>Байк</th><th>Сумма</th><th>Дата и время оплаты</th><th>Статус</th></tr></thead><tbody>'
    for o in orders:
        out+=f'<tr><td>{esc(customer_name(o["customer"]))}</td><td>{esc(o["bike"])}</td><td>{rub(o["amount"])}</td><td>{esc(date(o["paid_at"]))}</td><td>{badge("Тест: подтверждено" if o["state"]=="paid" else "Ожидает оплаты","ok" if o["state"]=="paid" else "warn")}</td></tr>'
    out+='</tbody></table></div></section><section class="card"><h2>Выдача велосипеда</h2>'
    for r in handovers:
        out+=f'<div class="item"><strong>{esc(r["bike"])}</strong> · {esc(customer_name(r["customer"]))}'+form(s,"/admin/handover","Подтвердить выдачу",{"rental":r["id"]})+'</div>'
    if not handovers: out+='<p class="muted">Нет оплаченных аренд, ожидающих выдачи.</p>'
    out+='</section><section class="card"><h2>История ТО</h2>'
    for v in visits:
        out+='<div class="item"><strong>'+esc(v["bike"])+'</strong> · '+esc(customer_name(v["customer"]))+'<br>Приехал: '+esc(date(v["arrived_at"]))+'<br>'
        if v["confirmed_at"]: out+=badge("ТО выполнено" if v["outcome"]=="completed" else "ТО не выполнено","ok" if v["outcome"]=="completed" else "warn")+' '+esc(date(v["confirmed_at"]))
        else: out+=form(s,"/admin/confirm-to","ТО выполнено",{"visit":v["id"],"outcome":"completed"})+form(s,"/admin/confirm-to","ТО не выполнено",{"visit":v["id"],"outcome":"not_completed"})
        out+='</div>'
    if not visits: out+='<p class="muted">Нет отметок о приезде.</p>'
    out+='</section><section class="card"><h2>Очередь напоминаний</h2><p class="muted">Система определяет просрочки; это только предварительный просмотр SMS.</p>'
    pending=store.pending_reminders(now(),now().astimezone(TZ).date().isoformat())
    for _,ident,bike,due,kind,_ in pending:
        label="Просрочена аренда" if kind=="overdue" else "Срок истекает в течение суток"
        out+=f'<div class="item">{badge(label,"danger" if kind=="overdue" else "warn")}<p>{esc(customer_name(ident))}, {esc(bike)}. Оплачено до {esc(date(due))}.</p></div>'
    if not pending: out+='<p class="muted">Нет напоминаний.</p>'
    out+='</section>'+form(s,"/admin/logout","Выйти из кабинета")
    return out

class Handler(BaseHTTPRequestHandler):
    server_version="KrasBikeDemo";sys_version=""
    def log_message(self,*a): pass
    def load(self,create=True):
        cookie=SimpleCookie(self.headers.get("Cookie",""))
        candidate=cookie.get("kb_demo")
        sid=candidate.value if candidate else ""
        if not create and sid not in SESSIONS: raise RentalError("Сессия истекла. Откройте главную страницу.")
        self.sid,self.s,self.new=session(sid)
    def send_page(self,body,code=200):
        data=body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        if getattr(self,"new",False): self.send_header("Set-Cookie",f"kb_demo={self.sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age={TTL}"+("; Secure" if os.environ.get("KRASBIKE_HTTPS")=="1" else ""))
        self.end_headers();self.wfile.write(data)
    def redirect(self,path):
        self.send_response(303);self.send_header("Location",path);self.send_header("Cache-Control","no-store");self.end_headers()
    def do_GET(self):
        path=urlparse(self.path)
        if path.path=="/healthz":
            self.send_page("OK: isolated demo");return
        if path.path not in ("/","/admin"):
            self.send_page("Not found",404);return
        try:
            self.load()
            with self.s["lock"]:
                content=owner(self.s) if path.path=="/admin" else client(self.s,parse_qs(path.query).get("bike",["KB-001"])[0])
                self.send_page(render(self.s,"Кабинет владельца" if path.path=="/admin" else "Аренда",content))
        except RentalError as e:self.send_page(esc(e),503)
    def do_POST(self):
        target=urlparse(self.path).path
        if target not in {"/reserve","/pay","/renew","/maintenance","/admin/demo-login","/admin/logout","/admin/handover","/admin/confirm-to"}:
            self.send_page("Not found",404);return
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=4096 or self.headers.get("Content-Type","").split(";")[0]!="application/x-www-form-urlencoded": self.send_page("Invalid request",400);return
            data=parse_qs(self.rfile.read(n).decode("utf-8"),strict_parsing=False,max_num_fields=12)
            self.load(False)
        except (RentalError,ValueError,UnicodeError): self.send_page("Invalid session or request",400);return
        val=lambda k:data.get(k,[""])[0]
        if not hmac.compare_digest(val("csrf"),self.s["csrf"]): self.send_page("Forbidden",403);return
        admin=target.startswith("/admin/")
        with self.s["lock"]:
            try:
                st=self.s["db"]; t=now()
                if target=="/admin/demo-login": self.s["admin"]=True
                elif target=="/admin/logout": self.s["admin"]=False
                elif admin:
                    if not self.s["admin"]: self.send_page("Forbidden",403);return
                    if target=="/admin/handover": st.confirm_handover(val("rental"),t)
                    elif target=="/admin/confirm-to": st.confirm_maintenance(val("visit"),999,{999},t,val("outcome"))
                elif target=="/reserve":
                    if val("agree")!="yes" or val("bike")!="KB-001": raise RentalError("Недоступный велосипед или условия не приняты")
                    st.reserve(1,val("bike"),WEEK,"demo-v1",t)
                elif target=="/pay":
                    o=st.get_order(1,val("order"))
                    st.apply_payment(o["id"],VerifiedPayment(o["id"],o["amount"],"paid"),"demo:"+o["id"],t)
                elif target=="/renew":
                    r=st.customer_rental(1)
                    if not r: raise RentalError("Нет аренды")
                    st.request_renewal(1,r["id"],WEEK)
                elif target=="/maintenance":st.mark_maintenance_arrival(1,t)
                self.redirect("/admin" if admin else "/?bike=KB-001")
            except RentalError as e:
                self.send_page(render(self.s,"Ошибка",owner(self.s) if admin else client(self.s,"KB-001"),str(e),True),409)

def main():
    if os.environ.get("KRASBIKE_MODE")!="demo": raise SystemExit("Only explicit demo mode is permitted; never use real customer data.")
    server=ThreadingHTTPServer((os.environ.get("KRASBIKE_BIND","127.0.0.1"),int(os.environ.get("KRASBIKE_PORT","8080"))),Handler)
    server.serve_forever()
if __name__=="__main__":main()
