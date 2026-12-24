"""Runnable polling worker for a dedicated sandbox bot only.
This program deliberately refuses live launch. Use a separate test BotFather bot,
never replace the current webhook during development.
"""
import os, json, time, sys
from datetime import datetime, timezone
from pathlib import Path
from rental_core import Tariff
from rental_store import Store
from telegram_flow import Flow
from adapters import Telegram, AlfaSandbox


def need(name):
    value=os.environ.get(name)
    if not value: raise SystemExit('Missing configuration: '+name)
    return value


def main():
    if need('KRASBIKE_MODE')!='sandbox':raise SystemExit('Production mode is not enabled. Complete hosting, fiscalization and legal review first.')
    db=Store(need('KRASBIKE_DB_PATH'));tg=Telegram(need('TELEGRAM_BOT_TOKEN'))
    profile=tg.call('getMe',{})
    if profile.get('username','').lower()=='krasbike_bot':raise SystemExit('Use a separate test bot; Krasbike_bot must not be modified by sandbox runner.')
    if tg.call('getWebhookInfo',{}).get('url'):raise SystemExit('Existing webhook detected; refusing to replace it.')
    staff={int(x) for x in need('STAFF_TELEGRAM_IDS').split(',')}
    bank=AlfaSandbox(need('ALFA_TEST_LOGIN'),need('ALFA_TEST_PASSWORD'),need('ALFA_TEST_RETURN_URL'))
    tariffs=[Tariff(int(x['days']),int(x['amount_kopecks'])) for x in json.loads(need('KRASBIKE_TEST_TARIFFS'))]
    flow=Flow(db,bank,tg,staff,tariffs,need('TEST_AGREEMENT_URL'),need('TEST_AGREEMENT_VERSION'),need('TEST_PRIVACY_URL'))
    for item in json.loads(need('KRASBIKE_TEST_BIKES')):
        if not db.get_bike(item['code']):db.add_bike(item['code'],item['model'])
    offset=0;last=0
    while True:
        try:
            if time.monotonic()-last>60:
                flow.reminders();last=time.monotonic()
            updates=tg.call('getUpdates',{'offset':offset,'timeout':20,'allowed_updates':['message','callback_query']})
            for update in updates:
                flow.handle(update,datetime.now(timezone.utc));offset=max(offset,update['update_id']+1)
        except KeyboardInterrupt:return
        except Exception:
            print('Sandbox worker request failed; waiting before retry.',file=sys.stderr);time.sleep(3)

if __name__=='__main__':main()
