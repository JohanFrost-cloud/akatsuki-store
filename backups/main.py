import asyncio, os, sqlite3, logging, json, hmac, hashlib, time, secrets
from urllib.parse import parse_qsl
from pathlib import Path
from aiohttp import web
from delivery import Delivery
from telegram_login import TelegramLogin
from aiogram.types import ChatJoinRequest
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, WebAppInfo
from html import escape
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
load_dotenv()
browser_login=TelegramLogin()
TOKEN=os.environ['BOT_TOKEN']; ADMIN=int(os.environ['ADMIN_ID'])
bot=Bot(TOKEN); dp=Dispatcher()
# V20 presentation layer: only outgoing Telegram UI, not database/API data.
from aiogram.methods import SendMessage, SendPhoto, SendDocument, EditMessageText, EditMessageCaption
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
import re
import unicodedata
from html import unescape

_BUTTON_ICONS = {}
_STATUS_ICONS={'pending':'⏳','quoted':'💰','accepted':'☑️','declined':'','working':'','delivered':'✅','cancelled':''}
_SERVICE_ICONS=('🌐','🤖','📱','⚡','🧩')
_LANGUAGE_ICONS={'en':'🇬🇧','uz':'🇺🇿','ru':'🇷🇺'}

def button_icon(button):
 text=button.text or ''
 if text and unicodedata.category(text[0]) in ('So','Sk'): return ''
 cb=button.callback_data or ''; parts=cb.split(':'); key=parts[0]
 if key=='service' and len(parts)>1 and parts[1].isdigit():
  n=int(parts[1]); return _SERVICE_ICONS[n] if n<len(_SERVICE_ICONS) else ''
 if key=='lang': return _LANGUAGE_ICONS.get(parts[-1],'')
 if key in ('astatus','accept','decline') and len(parts)>1:
  return _STATUS_ICONS.get(parts[-1] if key=='astatus' else ('accepted' if key=='accept' else 'declined'),'')
 if key=='accept': return '☑️'
 if key=='decline': return ''
 return ''

def style_keyboard(markup):
 if not isinstance(markup,InlineKeyboardMarkup): return markup
 rows=[]
 for row in markup.inline_keyboard:
  styled=[]
  for button in row:
   icon=button_icon(button)
   styled.append(button.model_copy(update={'text':icon+' '+button.text}) if icon else button)
  rows.append(styled)
 return markup.model_copy(update={'inline_keyboard':rows})

_FIELD_ICONS={
 'username':'👤','name':'🪪','phone':'📱','telegram id':'🆔','customer':'👤',
 'service':'🛍️','status':'📌','budget':'💰','deadline':'🗓️','quote':'💬',
 'mbti':'🧠','motivation':'💭','skills':'🧩','photo':'🖼️','orders':'📦',
 'customers':'👥','applications':'📋','deliveries':'📤','delivered':'✅',
 'applications awaiting review':'⏳','saved language settings':'🌐',
 'support messages':'💬','backup':'💾','message':'💬',
}
_MONO_FIELDS={'username','telegram id','customer','budget','deadline','mbti','status','customers','orders','applications','deliveries','delivered','saved language settings','support messages','applications awaiting review','backup'}
_HEADINGS=(('DAIKO |','暁'),('DAIKO support','💬'),('HOW IT WORKS','📖'),('QANDAY ISHLAYDI','📖'),('КАК ЭТО РАБОТАЕТ','📖'),('CLEAN RESET','⚠️'),('CUSTOMERS','👥'),('Customer #','👤'),('New order #','📦'),('Order #','📦'),('Quotation #','💰'),('Application #','📋'),('Deliver order #','📤'),('Recent applications','📋'),('Revision requested','✏️'))

def telegram_html(text,admin=False,limit=4096):
 """Escape all external strings; only our own tags become Telegram entities."""
 if not isinstance(text,str) or not text: return text
 # Do not introduce extra visible characters in messages already near Telegram limits.
 # Original text is retained, never silently truncated by this styling layer.
 roomy=len(text.encode('utf-16-le'))//2 < limit-180
 lines=text.split('\n'); out=[]; in_body=False
 for i,line in enumerate(lines):
  safe=escape(line,quote=False)
  if in_body:
   out.append(safe); continue
  if line.strip()=='Message:':
   out.append(('💬 ' if roomy else '')+'<b>Message</b>'); in_body=True; continue
  label,sep,value=line.partition(': '); key=label.casefold()
  if sep and key in _FIELD_ICONS:
   val=escape(value,quote=False); lab=escape(label,quote=False)
   if key=='phone' and admin and value not in ('Not shared','Not available','Not set','—'):
    val='<tg-spoiler>'+val+'</tg-spoiler>'
   elif key in _MONO_FIELDS and value: val='<code>'+val+'</code>'
   out.append((_FIELD_ICONS[key]+' ' if roomy else '')+'<b>'+lab+':</b> '+val); continue
  if i==0:
   h=next((ico for prefix,ico in _HEADINGS if line.startswith(prefix)),None)
   if h:
    out.append((h+' ' if roomy else '')+'<b>'+safe+'</b>')
    if roomy and len(lines)>1 and lines[1] and not lines[1].startswith(' '): out.append('')
    continue
   step=re.match(r'^(?:Step )?([1-4]/4)\s*[—–-]\s*(.*)$',line)
   if step:
    out.append(('📝 ' if roomy else '')+'<b>'+step.group(1)+'</b>'+ ('\n\n' if roomy else ' — ')+escape(step.group(2),quote=False)); continue
   if line in ('Language / Til / Язык','Services','Xizmatlar','Услуги'):
    out.append(('🌐 ' if roomy and line.startswith('Language') else '🛍️ ' if roomy else '')+'<b>'+safe+'</b>'); continue
   if len(lines)==1 and len(line)<120 and not line.startswith(('http://','https://')):
    out.append('<b>'+safe+'</b>' if not re.search(r'https?://',line) else safe); continue
  if line.startswith('Usage: '):
   out.append('<b>Usage:</b> <code>'+escape(line[7:],quote=False)+'</code>'); continue
  out.append(safe)
 rendered='\n'.join(out)
 visible=unescape(re.sub(r'<[^>]+>','',rendered))
 if len(visible.encode('utf-16-le'))//2>limit: return escape(text,quote=False)
 return rendered

class DaikoPresentation(BaseRequestMiddleware):
 async def __call__(self,make_request,bot,method):
  changes={}
  try:
   markup=getattr(method,'reply_markup',None)
   if isinstance(markup,InlineKeyboardMarkup): changes['reply_markup']=style_keyboard(markup)
   if isinstance(method,(SendMessage,EditMessageText,SendPhoto,SendDocument,EditMessageCaption)):
    is_text=isinstance(method,(SendMessage,EditMessageText)); field='text' if is_text else 'caption'; entity_field='entities' if is_text else 'caption_entities'
    text=getattr(method,field,None); mode=getattr(method,'parse_mode',None)
    # Respect explicit formatting and entities from other modules.
    if isinstance(text,str) and text and not getattr(method,entity_field,None) and (mode is None or not isinstance(mode,str)):
     changes[field]=telegram_html(text,admin=str(getattr(method,'chat_id',''))==str(ADMIN),limit=4096 if is_text else 1024)
     changes['parse_mode']='HTML'
   styled=method.model_copy(update=changes) if changes else method
  except Exception:
   logging.exception('Presentation formatting failed; sending original request')
   styled=method
  return await make_request(bot,styled)

bot.session.middleware(DaikoPresentation())

CHANNEL_ID=int(os.getenv('CHANNEL_ID','0'))
FRONTEND_ORIGIN=os.getenv('FRONTEND_ORIGIN','https://johanfrost-cloud.github.io').rstrip('/')
ROOT=Path(__file__).resolve().parent
_legacy=ROOT/'akatsuki.db'
_dbpath=ROOT/'daiko.db'
if not _dbpath.exists() and _legacy.exists():
 _legacy.replace(_dbpath)
invite_lock=asyncio.Lock()
db=sqlite3.connect(_dbpath, check_same_thread=False); db.row_factory=sqlite3.Row
db.execute('PRAGMA journal_mode=WAL')
db.execute('PRAGMA busy_timeout=5000')
db.executescript('CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, lang TEXT); CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, service TEXT, brief TEXT, status TEXT, quote TEXT);')
db.execute("CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL, mbti TEXT, reason TEXT, skills TEXT, status TEXT DEFAULT 'pending')")
db.execute("CREATE TABLE IF NOT EXISTS native_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
db.execute("CREATE TABLE IF NOT EXISTS native_requests(uid INTEGER,request_id TEXT,result TEXT,PRIMARY KEY(uid,request_id))")
db.execute('CREATE INDEX IF NOT EXISTS orders_uid ON orders(uid,id)')
db.execute('CREATE INDEX IF NOT EXISTS applications_uid ON applications(uid,id)')
db.commit()
for column in ('first_name','last_name','username'):
 if column not in {r['name'] for r in db.execute('PRAGMA table_info(applications)')}:
  db.execute(f'ALTER TABLE applications ADD COLUMN {column} TEXT')
db.commit()

def identity_fields(user):
 def field(k):
  v=user.get(k) if isinstance(user,dict) else getattr(user,k,None)
  return ' '.join(v.split())[:128] if isinstance(v,str) else ''
 return tuple(field(k) for k in ('first_name','last_name','username'))

def identity_text(uid,fields):
 first,last,username=fields
 return f'Name: {(" ".join(filter(None,(first,last))) or "Not available")}\nUsername: {("@"+username) if username else "Not set / unavailable"}\nTelegram ID: {uid}'

def save_application(uid,mbti,reason,skills,user):
 return db.execute('INSERT INTO applications(uid,mbti,reason,skills,first_name,last_name,username) VALUES(?,?,?,?,?,?,?)',(uid,mbti,reason,skills,*identity_fields(user))).lastrowid

def application_text(r):
 return f'Application #{r["id"]} | {r["status"]}\n{identity_text(r["uid"],(r["first_name"],r["last_name"],r["username"]))}\nMBTI: {r["mbti"]}\nMotivation: {r["reason"]}\nSkills: {r["skills"]}'

def application_buttons(n,pending=True,back=False):
 rows=[[InlineKeyboardButton(text='Approve',callback_data=f'joinreview:{n}:approved'),InlineKeyboardButton(text='Reject',callback_data=f'joinreview:{n}:rejected')]] if pending else []
 r=db.execute('SELECT uid,username FROM applications WHERE id=?',(n,)).fetchone()
 if r:
  username=r['username'] or ''
  if username and username.isascii() and username.replace('_','').isalnum():
   rows.append([InlineKeyboardButton(text='Open Telegram profile',url='https://t.me/'+username)])
 if back: rows.append([InlineKeyboardButton(text='Back',callback_data='applications')])
 return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None

MBTI={a+b+c+d for a in 'EI' for b in 'SN' for c in 'TF' for d in 'JP'}
T={
'en':['Welcome to DAIKO — Digital Services','Services','My orders','Language','Describe your project, budget and deadline in one message.','Request submitted.','No orders yet.','Accept quote','Decline quote','Contact admin','Send your question in one message.','Message sent.'],
'uz':['DAIKO — Raqamli xizmatlarga xush kelibsiz','Xizmatlar','Buyurtmalarim','Til','Loyiha, budjet va muddatni bitta xabarda yozing.','Buyurtma yuborildi.','Buyurtmalar yo‘q.','Narxni qabul qilish','Rad etish','Admin bilan aloqa','Savolingizni bitta xabarda yozing.','Xabar yuborildi.'],
'ru':['Добро пожаловать в DAIKO — Цифровые услуги','Услуги','Мои заказы','Язык','Опишите проект, бюджет и сроки одним сообщением.','Заявка отправлена.','Заказов пока нет.','Принять предложение','Отклонить','Связь с админом','Напишите вопрос одним сообщением.','Сообщение отправлено.']}
S=[('Website','Veb-sayt','Веб-сайт','$30+'),('Telegram bot','Telegram bot','Telegram-бот','$20+'),('Mini app','Mini ilova','Мини-приложение','$50+'),('AI automation','AI avtomatlashtirish','ИИ-автоматизация','$50+'),('Custom project','Maxsus loyiha','Другой проект','')]
STATUS={'pending':('Pending','Kutilmoqda','Ожидает'), 'quoted':('Quoted','Narx taklif qilindi','Предложение'), 'accepted':('Accepted','Qabul qilindi','Принято'), 'declined':('Declined','Rad etildi','Отклонено'), 'working':('In progress','Jarayonda','В работе'), 'delivered':('Delivered','Yetkazildi','Доставлено'), 'cancelled':('Cancelled','Bekor qilindi','Отменено')}
_STATUS_MARK={'pending':'⏳ ','quoted':'💰 ','accepted':'☑️ ','declined':'','working':'','delivered':'✅ ','cancelled':''}
def lang(uid):
 r=db.execute('SELECT lang FROM users WHERE id=?',(uid,)).fetchone(); return r['lang'] if r and r['lang'] in T else 'uz'
def remember_lang(uid, requested=None):
 """Keep an explicit saved language. New users default to Uzbek. Never overwrite a saved choice unless the user picks a language."""
 row=db.execute('SELECT lang FROM users WHERE id=?',(uid,)).fetchone()
 if row and row['lang'] in T:
  return row['lang']
 chosen=requested if requested in T else 'uz'
 db.execute('INSERT INTO users(id,lang) VALUES(?,?) ON CONFLICT(id) DO NOTHING',(uid,chosen))
 return chosen
def set_lang(uid, code):
 if code not in T: return
 db.execute('INSERT INTO users(id,lang) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET lang=excluded.lang',(uid,code))
def status_label(code, uid):
 return _STATUS_MARK.get(code,'')+STATUS[code][ix(uid)]
def tr(uid,i): return T[lang(uid)][i]
def ix(uid): return ['en','uz','ru'].index(lang(uid))
def kb(rows): return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data=c) for t,c in row] for row in rows])
def menu(uid):
 rows=kb([[(tr(uid,1),'services'),(tr(uid,2),'orders')],[(tr(uid,9),'contact'),(L(uid,'Help','Yordam','Помощь'),'help_menu')],[(tr(uid,3),'language'),(L(uid,'Portfolio','Portfolio','Портфолио'),'portfolio')],[(L(uid,'Share phone (optional)','Telefon ulashish (ixtiyoriy)','Поделиться номером (необязательно)'),'share_phone')]]+([ [('Admin panel','panel')] ] if uid==ADMIN else [])).inline_keyboard
 url=os.getenv('MINI_APP_URL','')
 if url.startswith('https://'): rows.insert(0,[InlineKeyboardButton(text=L(uid,'Open DAIKO','DAIKO ni ochish','Открыть DAIKO'),web_app=WebAppInfo(url=url))])
 return InlineKeyboardMarkup(inline_keyboard=rows)
def L(u,en,uz,ru): return (en,uz,ru)[ix(u)]
def languages(): return kb([[('English','lang:en'),('O‘zbekcha','lang:uz'),('Русский','lang:ru')]])
class Form(StatesGroup): brief=State(); contact=State(); budget=State(); deadline=State(); attachment=State(); admin_quote=State(); admin_reply=State()
@dp.message(Command('shop'))
async def shop(m:Message):
 url=os.getenv('MINI_APP_URL','')
 if m.chat.type!='private' or not url.startswith('https://'):
  await m.answer('Storefront requires a configured HTTPS URL and private chat.'); return
 await m.answer(L(m.from_user.id,'Open the storefront below.','Do‘konni oching.','Откройте магазин.'),reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Open DAIKO',web_app=WebAppInfo(url=url))],[InlineKeyboardButton(text='Main menu',callback_data='home')]]))
@dp.message(F.web_app_data)
async def web_order(m:Message,state:FSMContext):
 if m.chat.type!='private': return
 u=m.from_user.id
 try:
  d=json.loads(m.web_app_data.data); action=d['action']; l=d.get('lang') if d.get('lang') in T else None
  if l not in T or action not in ('order','orders','support','join'): raise ValueError()
  if action=='join':
   mbti=d['mbti']; reason=d['reason'].strip(); skills=d['skills'].strip()
   if mbti not in MBTI or not 10<=len(reason)<=700 or not 1<=len(skills)<=300: raise ValueError()
  if action=='order':
   j=d['service']; assert type(j) is int and 0<=j<len(S)
   fields=[d[k].strip() for k in ('brief','budget','deadline')]
   if not all(fields) or len(fields[0])>1000 or any(len(x)>100 for x in fields[1:]): raise ValueError()
 except (ValueError,TypeError,KeyError,AttributeError,AssertionError):
  await m.answer('Invalid storefront request.'); return
 await state.clear(); remember_lang(u,l); db.commit()
 if action=='join':
  if db.execute("SELECT 1 FROM applications WHERE uid=? AND status IN ('pending','approved')",(u,)).fetchone():
   await m.answer('You already have a pending or approved application.'); return
  n=save_application(u,mbti,reason,skills,m.from_user); db.commit(); remember_support_customer(m.from_user)
  await m.answer(f'Application #{n} received. Awaiting review.')
  try: await send_support_customer_card(m.from_user,application_text(db.execute('SELECT * FROM applications WHERE id=?',(n,)).fetchone()),application_buttons(n))
  except Exception: logging.exception('Application saved; admin notification failed')
  return
 if action=='support':
  await state.set_state(Form.contact); await m.answer(tr(u,10)); return
 if action=='orders':
  rows=db.execute('SELECT * FROM orders WHERE uid=? ORDER BY id DESC LIMIT 20',(u,)).fetchall()
  await m.answer('\n'.join(f'#{r["id"]} · {r["service"]} · {status_label(r["status"], u)}' for r in rows) or tr(u,6),reply_markup=menu(u))
  for r in rows:
   if r['status']=='quoted': await m.answer(f'#{r["id"]}: {r["quote"]}',reply_markup=kb([[(tr(u,7),f'accept:{r["id"]}'),(tr(u,8),f'decline:{r["id"]}')]]))
  await delivery.show_downloads(m,u)
  return
 await state.update_data(service=S[j][0],brief=fields[0],budget=fields[1],deadline=fields[2]); await submit(u,state,m)
def welcome(uid):
 return L(uid,'DAIKO 水 | Digital services\n\nChoose a service or track an order.\n\nNeed help? Contact us below.\nWe agree on the price before work begins.','DAIKO 水 | Raqamli xizmatlar\n\nXizmat tanlang yoki buyurtmani kuzating.\n\nYordam kerakmi? Bizga yozing.\nIsh boshlanishidan oldin narxni kelishamiz.','DAIKO 水 | Цифровые услуги\n\nВыберите услугу или проверьте заказ.\n\nНужна помощь? Напишите нам.\nДо начала работы согласуем цену.')

@dp.message(CommandStart(),F.chat.type=='private')
async def start(m:Message,state:FSMContext):
 await state.clear(); await m.answer(welcome(m.from_user.id),reply_markup=menu(m.from_user.id))

async def help_text(m,uid):
 await m.answer(L(uid,'HOW IT WORKS\n1. Choose a service.\n2. Describe your project, budget and deadline.\n3. Review the quotation.\n4. Track progress and receive the project here.\n\nNeed help? Choose Contact admin. Phone sharing is optional: /sharephone. Cancel any step: /cancel.','QANDAY ISHLAYDI\n1. Xizmat tanlang.\n2. Loyiha, budjet va muddatni yozing.\n3. Narx taklifini ko‘rib chiqing.\n4. Jarayonni kuzating va loyihani shu yerda oling.\n\nYordam: Admin bilan aloqa. Telefon ixtiyoriy: /sharephone. Bekor qilish: /cancel.','КАК ЭТО РАБОТАЕТ\n1. Выберите услугу.\n2. Опишите проект, бюджет и сроки.\n3. Рассмотрите предложение.\n4. Следите за заказом и получите проект здесь.\n\nПомощь: Связь с админом. Телефон необязателен: /sharephone. Отмена: /cancel.'),reply_markup=menu(uid))

@dp.message(Command('help'),F.chat.type=='private')
async def help_command(m:Message,state:FSMContext):
 await state.clear(); await help_text(m,m.from_user.id)

@dp.callback_query(F.data=='help_menu')
async def help_callback(c:CallbackQuery,state:FSMContext):
 await c.answer(); await state.clear(); await help_text(c.message,c.from_user.id)
@dp.callback_query(F.data=='language')
async def choose(c:CallbackQuery): await c.answer(); await c.message.answer('Language / Til / Язык',reply_markup=languages())
@dp.callback_query(F.data.startswith('lang:'))
async def setlang(c:CallbackQuery,state:FSMContext):
 l=c.data.split(':')[1]; await c.answer(); await state.clear()
 if l not in T:return
 db.execute('INSERT INTO users(id,lang) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET lang=excluded.lang',(c.from_user.id,l)); db.commit(); await c.message.answer(welcome(c.from_user.id),reply_markup=menu(c.from_user.id))
@dp.callback_query(F.data=='services')
async def services(c:CallbackQuery,state:FSMContext):
 await c.answer(); await state.clear(); u=c.from_user.id
 await c.message.answer(tr(u,1),reply_markup=kb([[(s[ix(u)]+' '+s[3],f'service:{i}')] for i,s in enumerate(S)]))
@dp.callback_query(F.data.startswith('service:'))
async def service(c:CallbackQuery,state:FSMContext):
 await c.answer(); i=int(c.data.split(':')[1]); await state.set_state(Form.brief); await state.update_data(service=S[i][0]); await c.message.answer(L(c.from_user.id,'Step 1/4 — Describe your project and required features.','1/4 — Loyihangiz va kerakli funksiyalarni yozing.','1/4 — Опишите проект и необходимые функции.'),reply_markup=kb([[('Cancel / Bekor / Отмена','home')]]))
@dp.message(Command('cancel'))
async def cancel(m:Message,state:FSMContext): await state.clear(); await m.answer(welcome(m.from_user.id),reply_markup=menu(m.from_user.id))
@dp.message(Form.brief,F.text,~F.text.startswith("/"))
async def brief(m:Message,state:FSMContext):
 await state.update_data(brief=m.text[:2000]); await state.set_state(Form.budget); await m.answer(L(m.from_user.id,'Step 2/4 — What is your budget?','2/4 — Budjetingiz qancha?','2/4 — Какой у вас бюджет?'))
@dp.message(Form.budget,F.text,~F.text.startswith("/"))
async def budget(m:Message,state:FSMContext):
 await state.update_data(budget=m.text[:300]); await state.set_state(Form.deadline); await m.answer(L(m.from_user.id,'Step 3/4 — Desired deadline?','3/4 — Kerakli muddat?','3/4 — Желаемый срок?'))
@dp.message(Form.deadline,F.text,~F.text.startswith("/"))
async def deadline(m:Message,state:FSMContext):
 await state.update_data(deadline=m.text[:300]); await state.set_state(Form.attachment); await m.answer(L(m.from_user.id,'Step 4/4 — Send a reference photo, document or link, or skip.','4/4 — Namuna rasm, fayl yoki havola yuboring.','4/4 — Пришлите фото, файл или ссылку.'),reply_markup=kb([[('Skip / O‘tkazish / Пропустить','skipfile'),('Cancel','home')]]))
async def submit(u,state,message,attachment=None,user=None):
 data=await state.get_data(); brief=data['brief']+'\nBudget: '+data['budget']+'\nDeadline: '+data['deadline']; cur=db.execute('INSERT INTO orders(uid,service,brief,status) VALUES(?,?,?,?)',(u,data['service'],brief,'pending')); db.commit(); n=cur.lastrowid; await state.clear(); await message.answer(f'{tr(u,5)} #{n}',reply_markup=menu(u)); 
 try: await send_support_customer_card(user or message.from_user,f'New order #{n} · {data["service"]}\n{brief}',kb([[('Review order',f'view:{n}')]]))
 except Exception: logging.exception('Order saved; admin notification failed')
 if attachment:
  try: await bot.copy_message(ADMIN,attachment.chat.id,attachment.message_id)
  except Exception: logging.exception('Attachment forwarding failed')
@dp.message(Form.attachment, F.photo | F.document | (F.text & ~F.text.startswith("/")))
async def attachment(m:Message,state:FSMContext): await submit(m.from_user.id,state,m,m)
@dp.callback_query(F.data=='skipfile')
async def skipfile(c:CallbackQuery,state:FSMContext):
 await c.answer()
 if await state.get_state()==Form.attachment.state: await submit(c.from_user.id,state,c.message,user=c.from_user)
@dp.callback_query(F.data=='orders')
async def orders(c:CallbackQuery):
 await c.answer(); u=c.from_user.id; rows=db.execute('SELECT * FROM orders WHERE uid=? ORDER BY id DESC LIMIT 20',(u,)).fetchall(); await c.message.answer('\n'.join(f'#{r["id"]} · {r["service"]} · {status_label(r["status"], u)}' for r in rows) or tr(u,6))
 for r in rows:
  if r['status']=='quoted': await c.message.answer(f'#{r["id"]}: {r["quote"]}',reply_markup=kb([[(tr(u,7),f'accept:{r["id"]}'),(tr(u,8),f'decline:{r["id"]}')]]))
 await delivery.show_downloads(c.message,u)
@dp.message(Command('admin'))
async def admin(m:Message,state:FSMContext):
 if not private_admin(m):return
 await state.clear(); await panel_message(m)
@dp.message(Command('quote'))
async def quote(m:Message):
 if not private_admin(m):return
 try: _,n,q=m.text.split(maxsplit=2); n=int(n)
 except ValueError: await m.answer('Usage: /quote ID PRICE AND TERMS'); return
 r=db.execute('SELECT * FROM orders WHERE id=?',(n,)).fetchone()
 if not r or r['status'] != 'pending': await m.answer('Order unavailable for quotation.'); return
 db.execute('UPDATE orders SET quote=?,status=? WHERE id=?',(q,'quoted',n)); db.commit(); u=r['uid']; await bot.send_message(u,f'#{n}: {q}',reply_markup=kb([[(tr(u,7),f'accept:{n}'),(tr(u,8),f'decline:{n}')]])); await m.answer('Quote sent.')
@dp.callback_query(F.data.startswith('accept:')|F.data.startswith('decline:'))
async def decision(c:CallbackQuery):
 action,n=c.data.split(':'); u=c.from_user.id; status='accepted' if action=='accept' else 'declined'; cur=db.execute('UPDATE orders SET status=? WHERE id=? AND uid=? AND status=?',(status,int(n),u,'quoted')); db.commit(); await c.answer()
 if cur.rowcount: await c.message.edit_reply_markup(reply_markup=None); await c.message.answer(status_label(status, u),reply_markup=menu(u)); await bot.send_message(ADMIN,f'Order #{n}: {status}')
@dp.message(Command('status'))
async def status(m:Message):
 if not private_admin(m):return
 if delivery.lock.locked(): await m.answer('Delivery in progress. Try again.'); return
 try: _,n,s=m.text.split(); n=int(n)
 except ValueError: await m.answer('Usage: /status ID working|cancelled (use /deliver ID for delivery)'); return
 r=db.execute('SELECT * FROM orders WHERE id=?',(n,)).fetchone(); allowed={'accepted':['working','cancelled'],'working':['cancelled'],'pending':['cancelled'],'quoted':['cancelled']}
 if not r or s not in allowed.get(r['status'],[]): await m.answer('Invalid status transition.'); return
 db.execute('UPDATE orders SET status=? WHERE id=?',(s,n)); db.commit(); await bot.send_message(r['uid'],f'#{n}: {status_label(s, r["uid"])}'); await m.answer('Updated.')
@dp.callback_query(F.data=='contact')
async def contact(c:CallbackQuery,state:FSMContext):
 await c.answer(); await state.clear(); await state.set_state(Form.contact); await c.message.answer(tr(c.from_user.id,10)+'\n/cancel',reply_markup=kb([[('Cancel','home')]]))
# AK_CUSTOMER_CARDS_V1
# Separate persistent registry; existing test-reset tables are untouched.
db.execute("""CREATE TABLE IF NOT EXISTS support_customers (
 number INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL UNIQUE,
 first_name TEXT NOT NULL DEFAULT '', last_name TEXT NOT NULL DEFAULT '',
 username TEXT NOT NULL DEFAULT '', phone TEXT
)""")
db.execute("CREATE TABLE IF NOT EXISTS support_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL, body TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
db.commit()

def remember_support_customer(user):
 uid=user['id'] if isinstance(user,dict) else user.id
 first,last,username=identity_fields(user)
 with db:
  # Do not use INSERT OR REPLACE or UPSERT on every visit: avoid changing numbers
  row=db.execute('SELECT number FROM support_customers WHERE uid=?',(uid,)).fetchone()
  if row is None:
   db.execute('INSERT INTO support_customers(uid,first_name,last_name,username) VALUES(?,?,?,?)',(uid,first,last,username))
  else:
   db.execute('UPDATE support_customers SET first_name=?,last_name=?,username=? WHERE uid=?',(first,last,username,uid))
 return db.execute('SELECT * FROM support_customers WHERE uid=?',(uid,)).fetchone()

async def send_support_customer_card(user,message,extra=None):
 r=remember_support_customer(user)
 name=' '.join(filter(None,(r['first_name'],r['last_name']))) or 'Not available'
 username=r['username']
 header=(f'Customer #{r["number"]}\nUsername: '+('@'+username if username else 'Not set')+
         f'\nName: {name}\nPhone: {r["phone"] or "Not shared"}\nTelegram ID: {r["uid"]}')
 link='https://t.me/'+username if username and username.isascii() and username.replace('_','').isalnum() else f'tg://user?id={r["uid"]}'
 markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Open Telegram profile',url=link)],[InlineKeyboardButton(text='Reply to customer',callback_data=f'customerreply:{r["uid"]}:{r["number"]}')]]+(extra.inline_keyboard if extra else []))
 text=message.encode('utf-16-le')[:6200].decode('utf-16-le',errors='ignore')
 caption=header+'\n\nMessage:\n'+text
 # Caption limit is 1024 characters; use a conservative UTF-16 length check.
 short=len(caption.encode('utf-16-le'))//2<=1000
 photo=None
 try:
  photos=await bot.get_user_profile_photos(r["uid"],limit=1)
  if photos.photos and photos.photos[0]: photo=photos.photos[0][-1].file_id
 except Exception:
  logging.warning('Customer photo unavailable for %s',r['uid'])
 sent=False
 if photo:
  try:
   await bot.send_photo(ADMIN,photo,caption=caption if short else header,reply_markup=markup,parse_mode=None)
   sent=True
  except Exception:
   logging.warning('Customer photo preview could not be delivered for %s',r['uid'])
 if not sent:
  try: await bot.send_message(ADMIN,header+'\nPhoto: Unavailable\n\nMessage:\n'+text,reply_markup=markup,parse_mode=None)
  except Exception:
   fallback=InlineKeyboardMarkup(inline_keyboard=markup.inline_keyboard[1:])
   await bot.send_message(ADMIN,header+'\nPhoto: Unavailable\n\nMessage:\n'+text,reply_markup=fallback,parse_mode=None)
 elif not short:
  await bot.send_message(ADMIN,f'Customer #{r["number"]} — Message:\n'+text,parse_mode=None)

@dp.message(Command('sharephone'), F.chat.type=='private')
async def share_support_phone(m:Message):
 await send_phone_prompt(m)

@dp.callback_query(F.data=='share_phone')
async def share_phone_callback(c:CallbackQuery):
 if c.message.chat.type!='private': await c.answer('Use a private chat.',show_alert=True); return
 await c.answer(); await send_phone_prompt(c.message)

async def send_phone_prompt(m):
 await m.answer('Optional: share your own phone number with the DAIKO administrator for customer support. You can remove the saved number using /removephone. You may skip this.',reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text='📱 Share my phone number',request_contact=True)]],resize_keyboard=True,one_time_keyboard=True))

@dp.message(Command('removephone'), F.chat.type=='private')
async def remove_support_phone(m:Message):
 from aiogram.types import ReplyKeyboardRemove
 with db:
  db.execute('UPDATE support_customers SET phone=NULL WHERE uid=?',(m.from_user.id,))
 await m.answer('Saved phone number removed. Previously sent admin messages are not automatically deleted.',reply_markup=ReplyKeyboardRemove())

@dp.message(F.contact, F.chat.type=='private')
async def save_support_phone(m:Message):
 from aiogram.types import ReplyKeyboardRemove
 if m.contact.user_id!=m.from_user.id:
  await m.answer('Only share your own contact, not someone else’s.',reply_markup=ReplyKeyboardRemove()); return
 remember_support_customer(m.from_user)
 with db:
  db.execute('UPDATE support_customers SET phone=? WHERE uid=?',(m.contact.phone_number[:40],m.from_user.id))
 await m.answer('Phone number saved for future admin support notifications. /removephone removes the stored number.',reply_markup=ReplyKeyboardRemove())

@dp.message(Form.contact,F.text,~F.text.startswith("/"))
async def question(m:Message,state:FSMContext):
 if m.chat.type!='private': return
 try:
  await send_support_customer_card(m.from_user,m.text)
 except Exception:
  logging.exception('Customer notification failed')
  await m.answer('Message could not be delivered. Please try again.'); return
 with db:
  db.execute('INSERT INTO support_messages(uid,body) VALUES(?,?)',(m.from_user.id,m.text[:3000]))
 await state.clear(); await m.answer(tr(m.from_user.id,11),reply_markup=menu(m.from_user.id))
class CustomerForm(StatesGroup): reply=State()

def private_admin(event):
 chat=event.chat if isinstance(event,Message) else getattr(event.message,'chat',None)
 return event.from_user.id==ADMIN and chat is not None and chat.type=='private'

async def show_customers(m):
 rows=db.execute('SELECT * FROM support_customers ORDER BY number DESC LIMIT 30').fetchall()
 buttons=[[(f'#{r["number"]} · '+(' '.join(filter(None,(r['first_name'],r['last_name']))) or '@'+r['username'] or 'Customer')[:36],f'customer:{r["uid"]}:{r["number"]}')] for r in rows]
 await m.answer('CUSTOMERS\n'+str(db.execute('SELECT COUNT(*) FROM support_customers').fetchone()[0])+' registered. Showing up to 30 most recent.',reply_markup=kb(buttons+[[('Back to admin','panel')]]))

@dp.message(Command('customers'),F.chat.type=='private')
async def customers_command(m:Message,state:FSMContext):
 if not private_admin(m):return
 await state.clear(); await show_customers(m)

@dp.callback_query(F.data=='customers')
async def customers_callback(c:CallbackQuery,state:FSMContext):
 if not private_admin(c): await c.answer('Not authorized.',show_alert=True); return
 await c.answer(); await state.clear(); await show_customers(c.message)

@dp.callback_query(F.data.startswith('customer:'))
async def customer_view(c:CallbackQuery):
 if not private_admin(c): await c.answer('Not authorized.',show_alert=True); return
 await c.answer(); _,u,n=c.data.split(':'); r=db.execute('SELECT * FROM support_customers WHERE uid=? AND number=?',(int(u),int(n))).fetchone()
 if not r: await c.message.answer('Customer record no longer exists.'); return
 # Fetch current photo when available without changing the stored identity.
 await send_support_customer_card(dict(id=r['uid'],first_name=r['first_name'],last_name=r['last_name'],username=r['username']),'Customer record'+''.join('\nRecent message: '+x['body'][:300] for x in db.execute('SELECT body FROM support_messages WHERE uid=? ORDER BY id DESC LIMIT 3',(r['uid'],))),kb([[('Back to customers','customers')]]))

@dp.callback_query(F.data.startswith('customerreply:'))
async def customer_reply_prompt(c:CallbackQuery,state:FSMContext):
 if not private_admin(c): await c.answer('Not authorized.',show_alert=True); return
 await c.answer(); _,u,n=c.data.split(':'); r=db.execute('SELECT * FROM support_customers WHERE uid=? AND number=?',(int(u),int(n))).fetchone()
 if not r: await c.message.answer('Customer record no longer exists.'); return
 await state.clear(); await state.update_data(customer_uid=int(u),customer_number=int(n)); await state.set_state(CustomerForm.reply)
 await c.message.answer(f'Reply to Customer #{n}. Send one message, or /cancel.',reply_markup=kb([[('Cancel','panel')]]))

@dp.message(CustomerForm.reply,F.text,~F.text.startswith('/'),F.chat.type=='private')
async def customer_reply_send(m:Message,state:FSMContext):
 if not private_admin(m):return
 data=await state.get_data(); u=data.get('customer_uid'); n=data.get('customer_number'); await state.clear()
 if not db.execute('SELECT 1 FROM support_customers WHERE uid=? AND number=?',(u,n)).fetchone(): await m.answer('Customer record no longer exists.'); return
 await m.answer('Reply sent.' if await notify(u,'DAIKO support\n'+m.text[:1800]) else 'Could not send. The customer may have blocked the bot.',reply_markup=kb([[('Customers','customers'),('Admin','panel')]]))

@dp.message(Command('reply'),F.chat.type=='private')
async def reply(m:Message):
 if not private_admin(m):return
 try:
  _,u,t=m.text.split(maxsplit=2)
  if u.startswith('#'):
   r=db.execute('SELECT uid FROM support_customers WHERE number=?',(int(u[1:]),)).fetchone()
   if not r: await m.answer('Customer not found. Use /customers.'); return
   uid=r['uid']
  else: uid=int(u)
  await m.answer('Reply sent.' if await notify(uid,'DAIKO support\n'+t[:1800]) else 'Could not send the reply.')
 except ValueError: await m.answer('Usage: /reply #1 MESSAGE or /reply TELEGRAM_ID MESSAGE')
async def notify(uid,text,markup=None):
 try: await bot.send_message(uid,text,reply_markup=markup); return True
 except Exception: logging.exception('Notification failed'); return False
@dp.callback_query(F.data=='home')
async def home(c:CallbackQuery,state:FSMContext):
 await c.answer(); await state.clear(); await c.message.answer(welcome(c.from_user.id),reply_markup=menu(c.from_user.id))
@dp.callback_query(F.data=='portfolio')
async def portfolio(c:CallbackQuery):
 await c.answer(); await c.message.answer(L(c.from_user.id,'Portfolio — samples available on request.','Portfolio — namunalar so‘rov asosida.','Портфолио — примеры по запросу.'),reply_markup=kb([[(tr(c.from_user.id,9),'contact'),('Menu','home')]]))
async def panel_message(m):
 counts=db.execute('SELECT status,COUNT(*) n FROM orders GROUP BY status').fetchall(); stats={r['status']:r['n'] for r in counts}
 customers=db.execute('SELECT COUNT(*) FROM support_customers').fetchone()[0]; pending=db.execute("SELECT COUNT(*) FROM applications WHERE status='pending'").fetchone()[0]
 rows=db.execute('SELECT * FROM orders ORDER BY id DESC LIMIT 10').fetchall()
 text=f'DAIKO | ADMIN\n\nCustomers: {customers}\nOrders: {sum(stats.values())} · New: {stats.get("pending",0)} · Working: {stats.get("working",0)}\nDelivered: {stats.get("delivered",0)}\nApplications awaiting review: {pending}\n\nChoose a section or a recent order.'
 await m.answer(text,reply_markup=kb([[('Customers','customers'),('Applications','applications')]]+[[ (f'Order #{r["id"]} · {r["service"]} · {r["status"]}',f'view:{r["id"]}') ] for r in rows]+[[('Reset data','reset_test')],[('Refresh','panel'),('Main menu','home')]]))
@dp.callback_query(F.data=='panel')
async def panel(c:CallbackQuery,state:FSMContext):
 await c.answer()
 if not private_admin(c):return
 await state.clear(); await panel_message(c.message)
# Admin-only test reset. Keep AUTOINCREMENT sequences so old buttons cannot target new orders.
_reset_challenges = {}

def reset_counts():
 return {t: db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('orders','applications','native_requests','support_customers','project_deliveries','users','support_messages')}

def reset_test_records():
 folder=ROOT/'backups'; folder.mkdir(exist_ok=True)
 path=folder/('before-test-reset-'+time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)+'.sqlite3')
 with sqlite3.connect(path) as backup:
  db.backup(backup)
 try: path.chmod(0o600)
 except OSError: pass
 counts=reset_counts()
 with db:
  for table in ('native_requests','project_deliveries','orders','applications','support_messages','support_customers','users'):
   db.execute(f'DELETE FROM {table}')
  db.execute("DELETE FROM sqlite_sequence WHERE name='support_customers'")
 return counts,path

@dp.message(Command('reset'),F.chat.type=='private')
async def reset_command(m:Message,state:FSMContext):
 if not private_admin(m):return
 await state.clear(); await send_reset_prompt(m)

async def send_reset_prompt(message):
 counts=reset_counts(); token=secrets.token_hex(8)
 _reset_challenges[ADMIN]=(token,time.monotonic()+120,counts)
 await message.answer(f'CLEAN RESET | Irreversible without backup\n\nCustomers: {counts["support_customers"]}\nOrders: {counts["orders"]}\nApplications: {counts["applications"]}\nDeliveries: {counts["project_deliveries"]}\nSaved language settings: {counts["users"]}\nSupport messages: {counts["support_messages"]}\n\nClears these records and API request history. Customer numbering restarts at #1. Order/application/delivery IDs are not reused to protect against old Telegram buttons. Channel members, invite configuration and server settings stay unchanged. Existing Telegram messages and delivered files are not deleted.\n\nA local database backup is created first. Confirm within 2 minutes.',reply_markup=kb([[('Confirm clean reset',f'reset_confirm:{token}')],[('Cancel','reset_cancel')]]))

@dp.callback_query(F.data=='reset_test')
async def reset_test_prompt(c:CallbackQuery,state:FSMContext):
 if c.from_user.id!=ADMIN or c.message.chat.type!='private':
  await c.answer('Not authorized.',show_alert=True); return
 await c.answer(); await state.clear()
 await send_reset_prompt(c.message)

@dp.callback_query(F.data=='reset_cancel')
async def reset_test_cancel(c:CallbackQuery):
 if c.from_user.id!=ADMIN or c.message.chat.type!='private':
  await c.answer('Not authorized.',show_alert=True); return
 _reset_challenges.pop(ADMIN,None); await c.answer('Reset cancelled.'); await panel_message(c.message)

@dp.callback_query(F.data.startswith('reset_confirm:'))
async def reset_test_confirm(c:CallbackQuery,state:FSMContext):
 if c.from_user.id!=ADMIN or c.message.chat.type!='private':
  await c.answer('Not authorized.',show_alert=True); return
 challenge=_reset_challenges.get(ADMIN)
 token=c.data.split(':',1)[1]
 if not challenge or challenge[0]!=token or time.monotonic()>challenge[1]:
  await c.answer('Confirmation expired. Open reset again.',show_alert=True); return
 _reset_challenges.pop(ADMIN,None)
 if reset_counts()!=challenge[2]:
  await c.answer('Records changed. Review the reset again.',show_alert=True); return
 if delivery.lock.locked(): await c.answer('Delivery in progress. Try again.',show_alert=True); return
 try: counts,path=reset_test_records()
 except Exception:
  db.rollback(); logging.exception('Test reset failed'); await c.answer('Reset failed. Check terminal.',show_alert=True); return
 await c.answer('Test records cleared.'); await state.clear()
 await c.message.answer(f'Reset complete. Customer numbering starts at #1. Removed {counts["support_customers"]} customers, {counts["orders"]} orders and {counts["applications"]} applications.\nBackup: backups/{path.name}\nChannel subscribers and configuration unchanged.')
 await panel_message(c.message)

@dp.callback_query(F.data.startswith('view:'))
async def view(c:CallbackQuery):
 await c.answer()
 if not private_admin(c):return
 n=int(c.data.split(':')[1]); r=db.execute('SELECT * FROM orders WHERE id=?',(n,)).fetchone()
 if not r:return
 buttons=[]
 if r['status']=='pending': buttons.append([('Send quotation',f'aquote:{n}')])
 for st in {'accepted':['working','cancelled'],'working':['cancelled'],'pending':['cancelled'],'quoted':['cancelled']}.get(r['status'],[]): buttons.append([(st.title(),f'astatus:{n}:{st}')])
 buttons += delivery.admin_buttons(r)
 buttons += [[('Message customer',f'amsg:{n}')],[('Back','panel')]]
 await c.message.answer(f'Order #{n}\nCustomer: {r["uid"]}\nService: {r["service"]}\nStatus: {r["status"]}\n\n{r["brief"]}\n\nQuote: {r["quote"] or "—"}'[:2800]+delivery.admin_note(n)[:1100],reply_markup=kb(buttons))
@dp.callback_query(F.data.startswith('aquote:')|F.data.startswith('amsg:'))
async def admin_input(c:CallbackQuery,state:FSMContext):
 await c.answer()
 if not private_admin(c):return
 action,n=c.data.split(':'); await state.clear(); await state.update_data(n=int(n)); await state.set_state(Form.admin_quote if action=='aquote' else Form.admin_reply); await c.message.answer('Enter price, currency and terms.' if action=='aquote' else 'Enter message to customer.',reply_markup=kb([[('Cancel','panel')]]))
@dp.message(Form.admin_quote,F.text,~F.text.startswith("/"))
async def admin_quote(m:Message,state:FSMContext):
 if not private_admin(m):return
 n=(await state.get_data())['n']; r=db.execute('SELECT * FROM orders WHERE id=?',(n,)).fetchone(); await state.clear()
 if not r or r['status'] != 'pending': await m.answer('Order unavailable.'); return
 db.execute('UPDATE orders SET quote=?,status=? WHERE id=?',(m.text[:3000],'quoted',n)); db.commit(); u=r['uid']; ok=await notify(u,f'Quotation #{n}\n{m.text[:3000]}',kb([[(tr(u,7),f'accept:{n}'),(tr(u,8),f'decline:{n}')]])); await m.answer('Quote saved and sent.' if ok else 'Quote saved; notification failed.',reply_markup=kb([[('Order',f'view:{n}')]]))
@dp.message(Form.admin_reply,F.text,~F.text.startswith("/"))
async def admin_reply(m:Message,state:FSMContext):
 if not private_admin(m):return
 n=(await state.get_data())['n']; await state.clear(); r=db.execute('SELECT uid FROM orders WHERE id=?',(n,)).fetchone()
 if r: await m.answer('Sent.' if await notify(r['uid'],m.text) else 'Delivery failed.')
@dp.callback_query(F.data.startswith('astatus:'))
async def admin_status(c:CallbackQuery):
 await c.answer()
 if not private_admin(c):return
 if delivery.lock.locked(): await c.message.answer('Delivery in progress. Try again.'); return
 _,n,st=c.data.split(':'); r=db.execute('SELECT * FROM orders WHERE id=?',(int(n),)).fetchone()
 if not r or st not in {'accepted':['working','cancelled'],'working':['cancelled'],'pending':['cancelled'],'quoted':['cancelled']}.get(r['status'],[]): await c.message.answer('Invalid transition.'); return
 db.execute('UPDATE orders SET status=? WHERE id=?',(st,int(n))); db.commit(); ok=await notify(r['uid'],f'#{n}: {status_label(st, r["uid"])}'); await c.message.answer('Updated.' if ok else 'Updated; notification failed.',reply_markup=kb([[('Order',f'view:{n}')]]))

@dp.message(Command('applications'))
async def applications_command(m:Message):
 if private_admin(m): await show_applications(m)
async def show_applications(m):
 rows=db.execute('SELECT * FROM applications ORDER BY id DESC LIMIT 20').fetchall()
 await m.answer('Recent applications',reply_markup=kb([[(f'#{r["id"]} · {r["mbti"]} · {r["status"]}',f'joinview:{r["id"]}')] for r in rows]+[[('Back','panel')]]))
@dp.callback_query(F.data=='applications')
async def applications_panel(c:CallbackQuery):
 await c.answer()
 if private_admin(c): await show_applications(c.message)
@dp.callback_query(F.data.startswith('joinview:'))
async def application_view(c:CallbackQuery):
 await c.answer()
 if not private_admin(c):return
 n=int(c.data.split(':')[1]); r=db.execute('SELECT * FROM applications WHERE id=?',(n,)).fetchone()
 if not r:return
 buttons=[[('Approve',f'joinreview:{n}:approved'),('Reject',f'joinreview:{n}:rejected')]] if r['status']=='pending' else []
 await c.message.answer(application_text(r),reply_markup=application_buttons(n,r["status"]=="pending",True))
@dp.callback_query(F.data.startswith('joinreview:'))
async def application_review(c:CallbackQuery):
 await c.answer()
 if not private_admin(c):return
 _,n,status=c.data.split(':'); n=int(n)
 if status not in ('approved','rejected'):return
 r=db.execute('SELECT * FROM applications WHERE id=? AND status=?',(n,'pending')).fetchone()
 if not r: await c.message.answer('Already reviewed.'); return
 if status=='approved':
  try: link=await channel_link()
  except Exception:
   logging.exception('Invite setup failed'); await c.message.answer('Cannot create a join-request link. Check CHANNEL_ID and bot invite permissions.'); return
 else: link=''
 changed=db.execute("UPDATE applications SET status=? WHERE id=? AND status='pending'",(status,n)).rowcount; db.commit()
 if not changed: await c.message.answer('Already reviewed.'); return
 ok=await notify(r['uid'],f'Application #{n}: '+('Approved! Tap the link and request to join: '+link if status=='approved' else 'Not accepted at this time.'))
 await c.message.answer(f'Application #{n}: {status}. '+('Notification sent.' if ok else 'Notification unavailable; applicant can check status inside the Mini App.'))

async def channel_link():
 if not CHANNEL_ID: raise RuntimeError('CHANNEL_ID missing')
 async with invite_lock:
  key=f'join_link:{CHANNEL_ID}'
  r=db.execute('SELECT value FROM native_settings WHERE key=?',(key,)).fetchone()
  if r: return r['value']
  invite=await bot.create_chat_invite_link(CHANNEL_ID,name='DAIKO approved applicants',creates_join_request=True)
  db.execute('INSERT OR REPLACE INTO native_settings VALUES(?,?)',(key,invite.invite_link)); db.commit()
  return invite.invite_link

@dp.channel_post(F.text == "/channelid")
async def channel_id_help(m:Message):
 await notify(ADMIN,f"Channel ID for {m.chat.title}: {m.chat.id}")

@dp.chat_join_request()
async def channel_join(req:ChatJoinRequest):
 if req.chat.id!=CHANNEL_ID: return
 r=db.execute("SELECT 1 FROM applications WHERE uid=? AND status='approved'",(req.from_user.id,)).fetchone()
 try:
  if r: await bot.approve_chat_join_request(CHANNEL_ID,req.from_user.id)
  else: await bot.decline_chat_join_request(CHANNEL_ID,req.from_user.id)
 except Exception: logging.exception('Join request processing failed')

def verify_init_data(raw):
 if not isinstance(raw,str) or not raw or len(raw)>16000: raise ValueError('Open the app from Telegram.')
 pairs=parse_qsl(raw,keep_blank_values=True,strict_parsing=True)
 d=dict(pairs)
 if len(d)!=len(pairs): raise ValueError('Invalid session.')
 received=d.pop('hash','')
 secret=hmac.new(b'WebAppData',TOKEN.encode(),hashlib.sha256).digest()
 expected=hmac.new(secret,'\n'.join(f'{k}={v}' for k,v in sorted(d.items())).encode(),hashlib.sha256).hexdigest()
 if not hmac.compare_digest(received,expected): raise ValueError('Invalid Telegram session.')
 age=time.time()-int(d['auth_date'])
 if not -60<=age<=3600: raise ValueError('Session expired. Reopen the app.')
 user=json.loads(d['user']); uid=user['id']
 if type(uid) is not int or uid<=0: raise ValueError('Invalid user.')
 return user

async def membership(uid):
 r=db.execute('SELECT * FROM applications WHERE uid=? ORDER BY id DESC LIMIT 1',(uid,)).fetchone()
 if not r: return {'status':'none'}
 result={'status':r['status'],'id':r['id']}
 if r['status']=='approved':
  try: result['link']=await channel_link()
  except Exception: result['message']='Channel access is temporarily unavailable. Contact the administrator.'
 return result

@web.middleware
async def cors(request,handler):
 origin=request.headers.get('Origin','')
 if request.method=='OPTIONS': response=web.Response(status=204)
 else: response=await handler(request)
 if origin==FRONTEND_ORIGIN:
  response.headers['Access-Control-Allow-Origin']=origin
  response.headers['Access-Control-Allow-Methods']='POST, OPTIONS'
  response.headers['Access-Control-Allow-Headers']='Content-Type'
  response.headers['Vary']='Origin'
 response.headers['Cache-Control']='no-store'
 return response

async def api(request):
 try:
  payload=await request.json(); user=verify_init_data(payload['initData']) if payload.get('initData') else browser_login.user(request); uid=user['id']; d=payload['data']; action=d['action']; requested=d.get('lang') if d.get('lang') in T else None; l=remember_lang(uid, requested)
  if l not in T: raise ValueError('Invalid language.')
  if action in ('orders','delivery_get'): return await delivery.api(uid,d)
  if action=='membership': return web.json_response(await membership(uid))
  if action=='profile':
   first,last,username=identity_fields(user)
   counts=db.execute("SELECT COUNT(*) total, SUM(CASE WHEN status='delivered' THEN 1 ELSE 0 END) delivered FROM orders WHERE uid=?",(uid,)).fetchone()
   latest=db.execute('SELECT status FROM applications WHERE uid=? ORDER BY id DESC LIMIT 1',(uid,)).fetchone()
   return web.json_response({'user':{'id':uid,'first_name':first,'last_name':last,'username':username},'orders':counts['total'],'delivered':counts['delivered'] or 0,'membership':latest['status'] if latest else 'none'})
  if action=='orders':
   rows=db.execute('SELECT id,service,status,quote FROM orders WHERE uid=? ORDER BY id DESC LIMIT 20',(uid,)).fetchall()
   return web.json_response({'orders':[dict(r) for r in rows]})
  if action=='support':
   db.commit()
   ctx=dp.fsm.get_context(bot=bot,chat_id=uid,user_id=uid); await ctx.set_state(Form.contact)
   ok=await notify(uid,tr(uid,10)); me=await bot.get_me()
   return web.json_response({'message':'Continue in the bot chat.' if ok else 'Open the bot chat, press Start, and choose Contact admin.','bot_url':f'https://t.me/{me.username}'})
  if action not in ('join','order'): raise ValueError('Invalid action.')
  rid=d['request_id']
  if not isinstance(rid,str) or not 8<=len(rid)<=80: raise ValueError('Invalid request ID.')
  old=db.execute('SELECT result FROM native_requests WHERE uid=? AND request_id=?',(uid,rid)).fetchone()
  if old: return web.json_response(json.loads(old['result']))
  if action=='join':
   mbti=d['mbti']; reason=d['reason'].strip(); skills=d['skills'].strip()
   if mbti not in MBTI or not 10<=len(reason)<=700 or not 1<=len(skills)<=300: raise ValueError('Check all application fields.')
   r=db.execute("SELECT id FROM applications WHERE uid=? AND status IN ('pending','approved')",(uid,)).fetchone()
   if r: db.commit(); return web.json_response(await membership(uid))
   n=save_application(uid,mbti,reason,skills,user)
   result={'status':'pending','id':n,'message':f'Application #{n} saved. Awaiting review.'}
   text=application_text(db.execute('SELECT * FROM applications WHERE id=?',(n,)).fetchone())
   buttons=application_buttons(n)
  else:
   j=d['service']; fields=[d[k].strip() for k in ('brief','budget','deadline')]
   if type(j) is not int or not 0<=j<len(S) or not all(fields) or len(fields[0])>1000 or any(len(x)>100 for x in fields[1:]): raise ValueError('Check your order fields.')
   brief=fields[0]+'\nBudget: '+fields[1]+'\nDeadline: '+fields[2]
   n=db.execute('INSERT INTO orders(uid,service,brief,status) VALUES(?,?,?,?)',(uid,S[j][0],brief,'pending')).lastrowid
   result={'status':'pending','id':n,'message':f'Order #{n} saved.'}; text=f'New order #{n} · {S[j][0]}\nCustomer:\n{identity_text(uid,identity_fields(user))}\n{brief}'; buttons=kb([[('Review order',f'view:{n}')]])
  db.execute('INSERT INTO native_requests VALUES(?,?,?)',(uid,rid,json.dumps(result))); db.commit()
  try: await send_support_customer_card(user,text,buttons)
  except Exception: logging.exception('Request %s saved but administrator notification failed',n)
  await notify(uid,result['message']); return web.json_response(result)
 except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
  db.rollback(); return web.json_response({'error':'Invalid request or expired Telegram session. Reopen the app and check your fields.'},status=400)

async def main():
 logging.basicConfig(level=logging.INFO)
 from aiogram.types import BotCommand, BotCommandScopeChat
 try:
  await asyncio.wait_for(bot.set_my_commands([BotCommand(command='start',description='🏠 Main menu'),BotCommand(command='shop',description='🚀 Open storefront'),BotCommand(command='projects',description='📦 Delivered projects'),BotCommand(command='help',description='📖 How it works'),BotCommand(command='cancel',description='❌ Cancel current step')]),timeout=12)
  await asyncio.wait_for(bot.set_my_commands([BotCommand(command='admin',description='⚙️ Admin control center'),BotCommand(command='customers',description='👥 Customer registry'),BotCommand(command='applications',description='📋 Community applications'),BotCommand(command='reset',description='⚠️ Back up and reset records'),BotCommand(command='start',description='🏠 Main menu'),BotCommand(command='cancel',description='❌ Cancel current step')],scope=BotCommandScopeChat(chat_id=ADMIN)),timeout=12)
 except Exception: logging.warning('Could not update Telegram command menu',exc_info=True)
 app=web.Application(middlewares=[cors],client_max_size=32768)
 browser_login.install(app)
 async def index(request): return web.FileResponse(ROOT/'index.html')
 async def options(request): return web.Response(status=204)
 app.router.add_get('/',index)
 app.router.add_get('/index.html',index)
 app.router.add_post('/api/submit',api); app.router.add_route('OPTIONS','/api/submit',options)
 runner=web.AppRunner(app,access_log=None); await runner.setup(); await web.TCPSite(runner,'0.0.0.0',int(os.getenv('PORT','8080'))).start()
 try: await dp.start_polling(bot,allowed_updates=dp.resolve_used_update_types())
 finally: await runner.cleanup()
delivery = Delivery(db, bot, dp, ADMIN, lang)
if __name__=='__main__': asyncio.run(main())
