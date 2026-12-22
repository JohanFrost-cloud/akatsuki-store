"""DAIKO delivery extension. Uses the existing bot and SQLite connection."""
import asyncio
import logging
from urllib.parse import urlsplit
from aiogram import F
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiohttp import web

class DeliveryForm(StatesGroup):
    upload = State()
    revision = State()

class Delivery:
    def __init__(self, db, bot, dp, admin, lang):
        self.db, self.bot, self.dp, self.admin, self.lang = db, bot, dp, admin, lang
        self.lock = asyncio.Lock()
        db.executescript('''CREATE TABLE IF NOT EXISTS project_deliveries (
          id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
          file_id TEXT, file_name TEXT, url TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
          confirmed_at TEXT, revision TEXT, revision_at TEXT, sent INTEGER NOT NULL DEFAULT 0);
          CREATE INDEX IF NOT EXISTS project_deliveries_order ON project_deliveries(order_id,id);
          CREATE TRIGGER IF NOT EXISTS dk_delivery_cleanup AFTER DELETE ON orders BEGIN DELETE FROM project_deliveries WHERE order_id=OLD.id; END;''')
        db.commit()
        dp.message.register(self.command, Command('deliver'), F.chat.type == 'private')
        dp.message.register(self.projects, Command('projects'), F.chat.type == 'private')
        dp.callback_query.register(self.begin, F.data.startswith('delivery:admin:'))
        dp.callback_query.register(self.get, F.data.startswith('delivery:get:'))
        dp.callback_query.register(self.confirm, F.data.startswith('delivery:confirm:'))
        dp.callback_query.register(self.revision_start, F.data.startswith('delivery:rev:'))
        dp.message.register(self.upload, DeliveryForm.upload, F.chat.type == 'private', F.document | (F.text & ~F.text.startswith('/')))
        dp.message.register(self.revision_text, DeliveryForm.revision, F.chat.type == 'private', F.text, ~F.text.startswith('/'))

    def t(self, uid, en, uz, ru):
        return {'en':en, 'uz':uz, 'ru':ru}.get(self.lang(uid), en)

    def order(self, n, uid=None):
        if uid is None:
            return self.db.execute('SELECT * FROM orders WHERE id=?', (n,)).fetchone()
        return self.db.execute('SELECT * FROM orders WHERE id=? AND uid=?', (n, uid)).fetchone()

    def latest(self, n):
        return self.db.execute('SELECT * FROM project_deliveries WHERE order_id=? AND sent=1 ORDER BY id DESC LIMIT 1', (n,)).fetchone()

    def rows(self, uid):
        result=[]
        for row in self.db.execute('SELECT id,service,status,quote FROM orders WHERE uid=? ORDER BY id DESC LIMIT 20', (uid,)).fetchall():
            d=dict(row); v=self.latest(row['id'])
            d.update(delivery_available=bool(v), delivery_name=(v['file_name'] or 'Website link') if v else None,
                     delivery_confirmed=bool(v and v['confirmed_at']), revision_requested=bool(v and v['revision_at']))
            result.append(d)
        return result

    @staticmethod
    def valid_url(s):
        try:
            if not s or len(s)>1800 or any(c.isspace() or ord(c)<32 for c in s): return False
            p=urlsplit(s)
            return p.scheme=='https' and bool(p.hostname) and not p.username and not p.password
        except ValueError: return False

    @staticmethod
    def markup(rows):
        return InlineKeyboardMarkup(inline_keyboard=rows)

    def actions(self, uid, order, version):
        n=order['id']; v=version['id']; rows=[]
        if version['url']:
            rows.append([InlineKeyboardButton(text=self.t(uid,'Open website','Saytni ochish','Открыть сайт'),url=version['url'])])
        if order['status']=='delivered' and not version['confirmed_at'] and not version['revision_at']:
            rows.append([InlineKeyboardButton(text=self.t(uid,'Confirm receipt','Qabul qildim','Подтвердить получение'),callback_data=f'delivery:confirm:{n}:{v}')])
            rows.append([InlineKeyboardButton(text=self.t(uid,'Request revision','Tuzatish so‘rash','Запросить правки'),callback_data=f'delivery:rev:{n}:{v}')])
        return self.markup(rows) if rows else None

    async def send_project(self, order, version):
        uid=order['uid']; n=order['id']; text=self.t(uid,f'DAIKO 水 | Order #{n}\nYour project is ready. Please review it.',f'DAIKO 水 | Buyurtma #{n}\nLoyihangiz tayyor. Tekshirib ko‘ring.',f'DAIKO 水 | Заказ #{n}\nВаш проект готов. Пожалуйста, проверьте его.')
        if version['url']: text+='\n'+version['url']
        markup=self.actions(uid, order, version)
        if version['file_id']:
            # Keep caption below Telegram's caption limit even for long links.
            caption=text if len(text)<=950 else text.split('\nhttps://',1)[0]
            await self.bot.send_document(uid,version['file_id'],caption=caption,reply_markup=markup)
        else:
            await self.bot.send_message(uid,text,reply_markup=markup)

    async def start_upload(self, message, state, n):
        r=self.order(n)
        if not r or r['status'] not in ('accepted','working'):
            await message.answer('Only accepted or in-progress orders can be delivered.'); return
        await state.clear(); await state.update_data(delivery_order=n); await state.set_state(DeliveryForm.upload)
        await message.answer(f'Deliver order #{n}\nSend a ZIP, HTML or other project file as a Telegram document. Optionally put a single HTTPS website URL in its caption. Or send only the HTTPS URL.\nThe bot will send it to customer {r["uid"]}. /cancel to stop.')

    async def command(self, m, state):
        if m.from_user.id!=self.admin: return
        try: n=int(m.text.split()[1]); assert n>0
        except (IndexError,ValueError,AssertionError): await m.answer('Usage: /deliver ORDER_ID'); return
        await self.start_upload(m,state,n)

    async def begin(self,c,state):
        if c.from_user.id!=self.admin or not c.message or c.message.chat.type!='private':
            await c.answer('Not allowed.',show_alert=True); return
        await c.answer(); await self.start_upload(c.message,state,int(c.data.split(':')[-1]))

    async def upload(self,m,state):
        if m.from_user.id!=self.admin: return
        n=(await state.get_data()).get('delivery_order')
        if not n: await state.clear(); return
        file_id=m.document.file_id if m.document else None
        file_name=(m.document.file_name or 'Project') if m.document else None
        url=(m.caption or '').strip() if m.document else (m.text or '').strip()
        if url and not self.valid_url(url): await m.answer('Send a valid HTTPS URL only, or a document with no caption.'); return
        if not file_id and not url: await m.answer('Send a document or an HTTPS link.'); return
        async with self.lock:
            r=self.order(n)
            if not r or r['status'] not in ('accepted','working'): await state.clear(); await m.answer('Order is no longer eligible.'); return
            # Save before sending, but delete this version on a failed send.
            v=self.db.execute('INSERT INTO project_deliveries(order_id,file_id,file_name,url) VALUES(?,?,?,?)',(n,file_id,file_name,url or None)).lastrowid
            self.db.commit(); version=self.db.execute('SELECT * FROM project_deliveries WHERE id=?',(v,)).fetchone()
            try: await self.send_project({**dict(r),'status':'delivered'},version)
            except Exception:
                logging.exception('Project notification failed for order %s',n)
                self.db.execute('DELETE FROM project_deliveries WHERE id=?',(v,)); self.db.commit()
                await m.answer('Delivery failed. The customer must open the bot and press Start (or unblock it). Status unchanged. Send the file/link again to retry.'); return
            self.db.execute("UPDATE project_deliveries SET sent=1 WHERE id=?",(v,))
            self.db.execute("UPDATE orders SET status='delivered' WHERE id=? AND status IN ('accepted','working')",(n,)); self.db.commit(); await state.clear()
        await m.answer(f'Order #{n}: project sent and saved.',reply_markup=self.markup([[InlineKeyboardButton(text='Open order',callback_data=f'view:{n}')]]))

    async def show_downloads(self,message,uid):
        if message.chat.type!='private': return
        rows=[]
        for d in self.rows(uid):
            if d['delivery_available']:
                rows.append([InlineKeyboardButton(text=f'#{d["id"]} · '+self.t(uid,'Get project','Loyihani olish','Получить проект'),callback_data=f'delivery:get:{d["id"]}')])
        if rows: await message.answer(self.t(uid,'Your delivered projects','Tayyor loyihalaringiz','Ваши готовые проекты'),reply_markup=self.markup(rows))

    async def projects(self,m):
        uid=m.from_user.id
        if not any(d['delivery_available'] for d in self.rows(uid)):
            await m.answer(self.t(uid,'No delivered projects yet.','Hozircha tayyor loyiha yo‘q.','Готовых проектов пока нет.')); return
        await self.show_downloads(m,uid)

    async def resend(self,uid,n):
        async with self.lock:
            r=self.order(n,uid); v=self.latest(n) if r else None
            if not v: return False
            await self.send_project(r,v); return True

    async def get(self,c):
        if not c.message or c.message.chat.type!='private': await c.answer('Open the private bot chat.',show_alert=True); return
        await c.answer()
        try:
            if not await self.resend(c.from_user.id,int(c.data.split(':')[-1])): await c.message.answer('Project not available.')
        except Exception: await c.message.answer('Could not send project. Try again.')

    def reviewable(self,uid,n,v):
        r=self.order(n,uid); d=self.latest(n) if r else None
        return bool(r and r['status']=='delivered' and d and d['id']==v and not d['confirmed_at'] and not d['revision_at'])

    async def confirm(self,c):
        uid=c.from_user.id; _,_,n,v=c.data.split(':'); n=int(n); v=int(v)
        if not c.message or c.message.chat.type!='private': await c.answer('Open private chat.',show_alert=True); return
        async with self.lock:
            if not self.reviewable(uid,n,v): await c.answer('Not available or already reviewed.',show_alert=True); return
            self.db.execute('UPDATE project_deliveries SET confirmed_at=CURRENT_TIMESTAMP WHERE id=?',(v,)); self.db.commit()
        await c.answer(); await c.message.answer(self.t(uid,'Receipt confirmed. Thank you!','Qabul qilinganligi tasdiqlandi. Rahmat!','Получение подтверждено. Спасибо!'))
        try: await self.bot.send_message(self.admin,f'Customer {uid} confirmed receipt of order #{n}.')
        except Exception: logging.exception('Confirmation notification failed')

    async def revision_start(self,c,state):
        uid=c.from_user.id; _,_,n,v=c.data.split(':'); n=int(n); v=int(v)
        if not c.message or c.message.chat.type!='private' or not self.reviewable(uid,n,v): await c.answer('Not available.',show_alert=True); return
        await c.answer(); await state.clear(); await state.update_data(delivery_order=n,delivery_version=v); await state.set_state(DeliveryForm.revision)
        await c.message.answer(self.t(uid,'What needs to be changed? Write one message. /cancel to stop.','Nimani tuzatish kerak? Bitta xabarda yozing. Bekor qilish: /cancel.','Что нужно изменить? Напишите одним сообщением. /cancel — отмена.'))

    async def revision_text(self,m,state):
        uid=m.from_user.id; data=await state.get_data(); n=data.get('delivery_order'); v=data.get('delivery_version'); text=m.text.strip()
        if not text or len(text)>3000: await m.answer('Please write 1–3000 characters.'); return
        async with self.lock:
            if not self.reviewable(uid,n,v): await state.clear(); await m.answer('This delivery can no longer be reviewed.'); return
            self.db.execute('UPDATE project_deliveries SET revision=?,revision_at=CURRENT_TIMESTAMP WHERE id=?',(text,v))
            self.db.execute("UPDATE orders SET status='working' WHERE id=?",(n,)); self.db.commit(); await state.clear()
        await m.answer(self.t(uid,'Revision request saved.','Tuzatish so‘rovi saqlandi.','Запрос на правки сохранён.'))
        try: await self.bot.send_message(self.admin,f'Revision requested | Order #{n}\nCustomer {uid}\n{text}',reply_markup=self.markup([[InlineKeyboardButton(text='Open order',callback_data=f'view:{n}')]]))
        except Exception: logging.exception('Revision notification failed')

    def admin_buttons(self,r):
        n=r['id']; v=self.latest(n); buttons=[]
        if r['status'] in ('accepted','working'): buttons.append([('Deliver project',f'delivery:admin:{n}')])
        return buttons

    def admin_note(self,n):
        v=self.latest(n)
        if not v:return ''
        return '\n\nLatest delivery: '+(v['file_name'] or 'Website link')+ ('\nReceipt confirmed.' if v['confirmed_at'] else '')+ ('\nRevision request: '+v['revision'] if v['revision'] else '')

    async def api(self,uid,d):
        # uid is supplied ONLY by the existing verified session handler.
        if d['action']=='orders': return web.json_response({'orders':self.rows(uid)})
        n=d.get('order_id')
        if type(n) is not int or n<=0: return web.json_response({'error':'Invalid order.'},status=400)
        try:
            if not await self.resend(uid,n): return web.json_response({'error':'Project not available.'},status=404)
        except Exception: return web.json_response({'error':'Open the bot and press Start, then try again.'},status=409)
        return web.json_response({'message':self.t(uid,'Project sent to your Telegram chat.','Loyiha Telegram chatingizga yuborildi.','Проект отправлен в чат Telegram.')})
