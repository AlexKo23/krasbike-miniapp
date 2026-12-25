import os, tempfile, subprocess, sys, time, unittest, re, http.cookiejar
from urllib.request import build_opener, HTTPCookieProcessor, Request
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from pathlib import Path
import socket

class WebDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        cls.base=f"http://127.0.0.1:{port}"
        cls.proc=subprocess.Popen([sys.executable,"web_demo.py"],env={**os.environ,"KRASBIKE_MODE":"demo","KRASBIKE_PORT":str(port),"KRASBIKE_DEMO_DIR":cls.tmp.name},stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        for i in range(50):
            try:
                build_opener().open(cls.base+"/healthz",timeout=1).close();break
            except (OSError,URLError):time.sleep(.1)
        else: raise RuntimeError("Demo did not start")
    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate();cls.proc.wait(timeout=5);cls.proc.stderr.close();cls.tmp.cleanup()
    def browser(self):return build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def get(self,b,path="/"):
        with b.open(self.base+path,timeout=4) as r:return r.read().decode()
    def post(self,b,path,csrf,**kwargs):
        with b.open(Request(self.base+path,data=urlencode({"csrf":csrf,**kwargs}).encode()),timeout=4) as r:return r.read().decode()
    def value(self,h,k):return re.search(f'name="{k}" value="([^"]+)"',h).group(1)
    def test_customer_owner_flow(self):
        b=self.browser();h=self.get(b,"/?bike=KB-001");c=self.value(h,"csrf")
        self.assertIn("Свободен",h)
        self.assertIn("Велосипед не найден",self.get(b,"/?bike=bad"))
        with self.assertRaises(HTTPError) as err:self.post(b,"/reserve","wrong",bike="KB-001",agree="yes")
        self.assertEqual(err.exception.code,403);err.exception.close()
        h=self.post(b,"/reserve",c,bike="KB-001",agree="yes")
        oid=self.value(h,"order")
        self.assertIn("Оплата через СБП",h)
        isolated=self.browser();other=self.get(isolated);oc=self.value(other,"csrf")
        self.assertIn("Свободен",other)
        with self.assertRaises(HTTPError) as err:self.post(isolated,"/pay",oc,order=oid)
        self.assertEqual(err.exception.code,409);err.exception.close()
        h=self.post(b,"/pay",c,order=oid)
        self.assertIn("Оплата подтверждена",h)
        self.assertNotIn("История платежей",self.get(b,"/admin"))
        with self.assertRaises(HTTPError) as err:self.post(b,"/admin/handover",c,rental="x")
        self.assertEqual(err.exception.code,403);err.exception.close()
        h=self.post(b,"/admin/demo-login",c)
        self.assertIn("10 500 ₽",h)
        self.assertIn("Просрочено",h)
        self.assertIn("Просрочена аренда",h)
        self.assertIn("История платежей",h)
        rid=self.value(h,"rental")
        h=self.post(b,"/admin/handover",c,rental=rid);self.assertNotIn("Подтвердить выдачу",h)
        h=self.get(b);self.assertIn("Моя аренда",h);self.assertIn("Продлить на неделю",h)
        h=self.post(b,"/maintenance",c);self.assertIn("Отметка о приезде",h)
        h=self.get(b,"/admin");vid=self.value(h,"visit")
        h=self.post(b,"/admin/confirm-to",c,visit=vid,outcome="completed")
        self.assertIn("ТО выполнено",h)
        h=self.get(b);self.assertIn("Последнее ТО",h)
        h=self.post(b,"/renew",c);oid2=self.value(h,"order")
        self.assertNotEqual(oid,oid2)
        self.post(b,"/pay",c,order=oid2)
        h=self.get(b,"/admin");self.assertIn("14 000 ₽",h)
        self.post(b,"/pay",c,order=oid2)
        self.assertIn("14 000 ₽",self.get(b,"/admin"))
        self.post(b,"/admin/logout",c);self.assertNotIn("История платежей",self.get(b,"/admin"))
    def test_production_guard(self):
        env={**os.environ,"KRASBIKE_MODE":"production"}
        r=subprocess.run([sys.executable,"web_demo.py"],env=env,capture_output=True,timeout=4)
        self.assertNotEqual(r.returncode,0)
        self.assertIn(b"Only explicit demo",r.stderr)

if __name__=="__main__":unittest.main()
