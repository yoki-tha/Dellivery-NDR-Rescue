"""Dataset loader, polling, reminder and dashboard."""
import os, json, time, html, threading, collections, secrets
from fastapi import Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from app import say

def load_dataset(path='data/ndr_events.jsonl'):
    with open(path, encoding='utf-8') as f: return [json.loads(l) for l in f if l.strip()]

REMIND = {'en': 'Reminder: please reply so we can deliver your order. STOP = opt out.', 'hinglish': 'Reminder: delivery ke liye reply karein. STOP = band.', 'hi': 'याद दिलाना: डिलीवरी के लिए उत्तर दें। STOP = बंद।', 'ta': 'நினைவூட்டல்: டெலிவரிக்கு பதில் அனுப்பவும். STOP = நிறுத்த.'}

def chats(S): return {i: json.loads(d) for i, d in S.db.execute('select * from chat')}

def tick(S, now=None):
    """One reminder, then hand to desk; retry failed opt-outs."""
    now = now or time.time(); gap = float(os.getenv('REMINDER_MINUTES', 30)) * 60
    with S.LOCK:
        for i, c in chats(S).items():
            silent = not any(w == 'customer' for w, _ in c['log'])
            if c['unsynced'] and S.get_key(i):
                try: S.write(S.get_key(i), c); c['unsynced'] = False; S.save(i, c)
                except S.TMSError: pass
            elif silent and not c['done'] and not c['human']:
                if not c['reminded'] and now - c['created'] >= gap: say(c, REMIND[c['lang']]); c['reminded'] = now; S.save(i, c)
                elif c['reminded'] and now - c['reminded'] >= gap: c['human'] = True; S.save(i, c)

def poll(S):
    key = os.getenv('TMS_API_KEY')
    if not key: raise HTTPException(503, 'set TMS_API_KEY')
    page, started = 1, 0
    while page:
        res = S.call(key, 'GET', f'/v1/ndr?status=open&page={page}&per_page=50')
        for n in S.records(res):
            with S.LOCK:
                known = {c['awb'] for c in chats(S).values()}
                if n['awb'] not in known and not S.db.execute('select 1 from optout where awb=?', (n['awb'],)).fetchone():
                    S.open_chat(n['awb'], key, n); started += 1
        page = res.get('next_page')
    return {'started': started}

def loop(S):
    while True:
        try:
            tick(S)
            if os.getenv('AUTO_POLL') == '1': poll(S)
        except Exception as e: print('background error:', type(e).__name__)
        time.sleep(60)

def bars(title, counts):
    top = max(counts.values(), default=1)
    return f'<div class=card><h3>{title}</h3>' + ''.join(f'<div>{html.escape(str(k))}: {v}<div class=bar style="width:{100*v/top:.0f}%"></div></div>' for k, v in counts.items()) + '</div>'

CSS = '<meta name=viewport content="width=device-width"><style>body{font:14px sans-serif;background:#f3f6fb;max-width:960px;margin:auto;padding:12px}.card{background:#fff;border-radius:8px;padding:12px;margin:8px 0;overflow:auto}.bar{height:8px;background:#2563eb}td,th{padding:4px 10px;text-align:left}h2,a{color:#1d4ed8}</style>'

def install(app, S):
    basic = HTTPBasic(auto_error=False)
    def auth(c: HTTPBasicCredentials = Depends(basic)):
        pw = os.getenv('DESK_PASSWORD')
        if pw and not (c and secrets.compare_digest(c.password.encode(), pw.encode())):
            raise HTTPException(401, 'login required', headers={'WWW-Authenticate': 'Basic'})

    @app.on_event('startup')
    def begin(): threading.Thread(target=loop, args=(S,), daemon=True).start()

    @app.post('/api/sync', dependencies=[Depends(auth)])
    def sync():
        try: return poll(S)
        except S.TMSError as e: raise HTTPException(502, str(e))

    @app.get('/', response_class=HTMLResponse, dependencies=[Depends(auth)])
    def desk(id: str = '', status: str = '', reason: str = '', lang: str = ''):
        all_ = chats(S); v = all_.values()
        rescued = [c for c in v if c['resolved'] and c['done'] in ('reattempt', 'address_update', 'prepaid')]
        mins = sum(c['resolved'] - c['created'] for c in rescued) / 60 / max(len(rescued), 1)
        out = CSS + f'<h2>NDR desk (app data)</h2><div class=card>Chats {len(all_)} | Rescued {len(rescued)} | RTO {sum(c["done"]=="rto" for c in v)} | Rescue rate {100*len(rescued)/max(len(all_),1):.0f}% | Avg minutes {mins:.1f}</div>'
        out += bars('Failure reasons', collections.Counter(c['reason'] for c in v)) + bars('Languages', collections.Counter(c['lang'] for c in v))
        try: out += bars('SAMPLE pilot dataset (not live)', collections.Counter(n['reason_code'] for n in load_dataset()))
        except OSError: pass
        out += '<form class=card>' + ''.join(f'<input name={k} value="{html.escape(x)}" placeholder="{k}"> ' for k, x in (('status', status), ('reason', reason), ('lang', lang))) + '<button>Filter</button></form><div class=card><table><tr><th>AWB<th>Reason<th>Lang<th>Status'
        for i, c in all_.items():
            st = 'human' if c['human'] else c['done'] or 'open'
            if (status and status != st) or (reason and reason != c['reason']) or (lang and lang != c['lang']): continue
            out += f'<tr><td><a href="/?id={i}">{html.escape(c["awb"])}</a><td>{html.escape(c["reason"])}<td>{c["lang"]}<td>{st}'
        out += '</table></div>'
        if id in all_:
            out += '<div class=card>' + ''.join(f'<p><b>{w}:</b> {html.escape(t)}</p>' for w, t in all_[id]['log']) + f'<form method=post action="/desk/{id}"><input name=text placeholder="Manual reply"><button name=act value=send>Send / take over</button> <button name=act value=resume>Resume bot</button></form></div>'
        return out

    @app.post('/desk/{i}', dependencies=[Depends(auth)])
    def manual(i: str, act: str = Form(...), text: str = Form('')):
        with S.LOCK:
            c = S.load(i)
            if c['done'] != 'opt_out':
                c['human'] = act == 'send'
                if act == 'send' and text: c['log'].append(('desk', text))
                S.save(i, c)
        return RedirectResponse(f'/?id={i}', 303)
