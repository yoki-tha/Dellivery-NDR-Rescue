import os, sys, time, base64, hashlib
from cryptography.fernet import Fernet, InvalidToken
import json, sqlite3, threading, uuid, html, datetime as dt
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from app import turn, new_chat, say
from tms import call, TMSError

app = FastAPI(); LOCK = threading.RLock()
db = sqlite3.connect('ndr.db', check_same_thread=False)
db.execute('create table if not exists chat(id text primary key, data text)')
db.execute('create table if not exists optout(awb text primary key)')
db.execute('create table if not exists keys(id text primary key, enc blob)')
SECRET = os.getenv('SECRET_KEY'); MEM = {}
box = Fernet(base64.urlsafe_b64encode(hashlib.sha256(SECRET.encode()).digest())) if SECRET else None
def put_key(i, k):
    MEM[i] = k
    if box: db.execute('replace into keys values(?,?)', (i, box.encrypt(k.encode()))); db.commit()
def get_key(i):
    row = db.execute('select enc from keys where id=?', (i,)).fetchone() if box else None
    try: return MEM.get(i) or (box.decrypt(row[0]).decode() if row else None)
    except InvalidToken: return None

def save(i, c): db.execute('replace into chat values(?,?)', (i, json.dumps(c))); db.commit()
def load(i):
    row = db.execute('select data from chat where id=?', (i,)).fetchone()
    if not row: raise HTTPException(404, 'conversation not found')
    return json.loads(row[0])

def find(x):
    """Locate the NDR record inside the response."""
    if isinstance(x, dict) and 'reason_code' in x: return x
    for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else []):
        r = find(v)
        if r: return r

OPEN = {
 'en': {'ADDRESS_ISSUE': 'please send house number, street, landmark and pincode', 'other': 'which day (today to 3 days, not Sunday) and slot: morning, afternoon or evening? You can also pay online or cancel'},
 'hinglish': {'ADDRESS_ISSUE': 'house number, street, landmark aur pincode bhejein', 'other': 'kis din aur kis slot (subah, dopahar, shaam) mein bhejein? Online pay ya cancel bhi kar sakte hain'},
 'hi': {'ADDRESS_ISSUE': 'मकान नंबर, गली, लैंडमार्क और पिनकोड भेजें', 'other': 'किस दिन और किस समय (सुबह, दोपहर, शाम) भेजें?'},
 'ta': {'ADDRESS_ISSUE': 'வீட்டு எண், தெரு, அடையாளம், பின்கோடு அனுப்பவும்', 'other': 'எந்த நாள், எந்த நேரம் (காலை, மதியம், மாலை) வேண்டும்?'}}
FAIL = {'en': 'I could not complete that yet. Our team will check.', 'hinglish': 'Abhi update nahi ho paya. Team check karegi.', 'hi': 'अभी अपडेट नहीं हो सका। हमारी टीम देखेगी।', 'ta': 'இப்போது பதிவு செய்ய முடியவில்லை. எங்கள் குழு பார்க்கும்.'}

def write(key, c):
    awb, r, a = c['awb'], c['result'], c['done']; p = f'/v1/shipments/{awb}/'
    if a == 'opt_out': call(key, 'POST', p + 'opt-out', {})
    elif a == 'reattempt':
        day = (dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=5.5)).date() + dt.timedelta(r['day_offset'])
        if day.weekday() == 6: raise ValueError('sunday')
        call(key, 'POST', p + 'reattempt', {'date': day.isoformat(), 'slot': r['slot'], 'note': 'customer confirmed'})
    elif a == 'address_update':
        pin = call(key, 'GET', f"/v1/pincodes/{r['pincode']}")
        if pin.get('serviceable') is False: raise ValueError('pincode')
        call(key, 'POST', p + 'address', {**{k: r[k] for k in ('line1', 'landmark', 'pincode')}, 'city': c['city']})
    elif a == 'prepaid': call(key, 'POST', p + 'payment-mode', {'mode': 'prepaid'})
    elif a == 'rto': call(key, 'POST', p + 'rto', {'reason': 'customer confirmed refusal'})

class Start(BaseModel): awb: str; tms_api_key: str
class Msg(BaseModel): text: str

@app.post('/api/eval/conversations')
def start(s: Start):
    with LOCK:
        if db.execute('select 1 from optout where awb=?', (s.awb,)).fetchone(): raise HTTPException(409, 'customer opted out')
        try: n = find(call(s.tms_api_key, 'GET', f'/v1/ndr?awb={s.awb}'))
        except TMSError as e: raise HTTPException(502, str(e))
        if not n: raise HTTPException(404, 'NDR not found')
        return open_chat(s.awb, s.tms_api_key, n)

def open_chat(awb, key, n):
    c = new_chat(); i = uuid.uuid4().hex
    pref = (n.get('customer') or {}).get('preferred_language')
    c.update(awb=awb, reason=n['reason_code'], city=(n.get('address') or {}).get('city', ''), lang=pref if pref in OPEN else 'en', created=time.time(), reminded=0, resolved=None, unsynced=False)
    o = OPEN[c['lang']]
    text = say(c, f"Delivery failed ({n.get('brand', '')}): {o.get(c['reason'], o['other'])}. STOP = opt out.")
    put_key(i, key); save(i, c)
    return {'conversation_id': i, 'messages': [{'text': text}]}

@app.post('/api/eval/conversations/{i}/messages')
def message(i: str, m: Msg):
    with LOCK:
        c = load(i); before = c['done']; pending = c['pending']
        reply = turn(c, m.text)
        if c['done'] == 'opt_out': db.execute('insert or ignore into optout values(?)', (c['awb'],))
        if c['done'] != before and c['done'] != 'close_politely':
            try:
                k = get_key(i)
                if not k: raise TMSError('no stored key')
                write(k, c); c['resolved'] = time.time()
            except (TMSError, ValueError):
                c['log'].pop(); reply = say(c, FAIL[c['lang']]); c['human'] = True
                if c['done'] == 'opt_out': c['unsynced'] = True
                else: c.update(done=None, pending=pending)
        save(i, c)
        return {'messages': [{'text': reply}] if reply else []}

@app.get('/health')
def health(): return {'ok': True}

import ops
ops.install(app, sys.modules[__name__])
