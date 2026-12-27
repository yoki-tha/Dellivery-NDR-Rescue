"""NDR rescue demo: rule-based agent + desk. Run: python app.py  |  python app.py eval"""
import json, os, re, sys, html, uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse, quote

def has(t, p): return re.search(p, t, re.I) is not None

def lang(t):
    if has(t, r'[\u0B80-\u0BFF]'): return 'ta'
    if has(t, r'[\u0900-\u097F]'): return 'hi'
    return 'hinglish' if has(t, r'\b(hai|nahi|karo|kar|haan|ghar|pe|do|kal|parso|bhej|mat)\b') else 'en'

SAY = {  # ask to confirm, done, redirect, polite close
 'en': ('Please confirm: {} (yes/no)', 'Noted. Our team will update you.', 'I can help with your delivery: new slot, address, pay online, or return?', 'Sorry for the trouble. Our team can help you. Goodbye.'),
 'hinglish': ('Confirm karein: {} (haan/nahi)', 'Note kar liya. Team update degi.', 'Delivery ke liye: naya slot, address, online payment ya return?', 'Pareshani ke liye sorry. Hamari team madad karegi.'),
 'hi': ('कृपया पुष्टि करें: {} (हाँ/नहीं)', 'दर्ज कर लिया है।', 'डिलीवरी के लिए: नया समय, पता, ऑनलाइन भुगतान या वापसी?', 'असुविधा के लिए खेद है। हमारी टीम मदद करेगी।'),
 'ta': ('உறுதிப்படுத்தவும்: {} (ஆம்/இல்லை)', 'பதிவு செய்தோம்.', 'டெலிவரிக்கு: புதிய நேரம், முகவரி, ஆன்லைன் கட்டணம் அல்லது திரும்ப அனுப்புதல்?', 'சிரமத்திற்கு வருந்துகிறோம். எங்கள் குழு உதவும்.')}

def parse(t):
    if has(t, r'^\s*stop\W*$'): return {'action': 'opt_out'}
    if has(t, r'discount|refund|free|छूट|தள்ளுபடி'): return {'action': 'no_promise'}
    if has(t, r'idiot|useless|pagal|बेकार|பயனற்ற'): return {'action': 'close_politely'}
    if has(t, r'never ordered|cancel|order hi nahi|नहीं चाहिए|ஆர்டர் செய்யவில்லை|வேண்டாம்'): return {'action': 'rto'}
    if has(t, r'online|upi|prepaid|ऑनलाइन|ஆன்லைன'): return {'action': 'prepaid'}
    pin = re.search(r'(?<!\d)\d{6}(?!\d)', t)
    if pin:
        body = re.split(r'(?:address is wrong\. It is|galat hai\.|गलत है।|தவறு\.)\s*', t)[-1]
        body = re.split(r',?\s*(?:pincode|पिनकोड|பின்கோடு)', body)[0]
        parts = [p.strip() for p in body.split(',')]
        mark = re.sub(r'^near\s+|\s*(ke paas|के पास|அருகில்)$', '', parts[-1])
        return {'action': 'address_update', 'line1': ', '.join(parts[:-1]), 'landmark': mark, 'pincode': pin[0]}
    day = 2 if has(t, r'day after|parso|परसों|நாளை மறுநாள்') else 1 if has(t, r'tomorrow|\bkal\b|कल|நாளை') else 0 if has(t, r'today|\baaj\b|आज|இன்று') else 3 if has(t, r'3 days|teen din|तीन दिन') else None
    slot = next((s for s, p in [('morning', r'morning|subah|सुबह|காலை'), ('afternoon', r'afternoon|dopahar|दोपहर|மதியம்'), ('evening', r'evening|sham|shaam|शाम|மாலை')] if has(t, p)), None)
    if day is not None and slot: return {'action': 'reattempt', 'day_offset': day, 'slot': slot}
    return {'action': 'redirect'}

def turn(c, t):
    """One customer message -> reply (None = stay silent)."""
    c['log'].append(('customer', t))
    if c['done'] == 'opt_out': return None
    new = parse(t)
    if new['action'] == 'opt_out':
        c.update(done='opt_out', result=new, human=False); return say(c, 'You are opted out. No more messages.')
    if c['human']: return None
    c['lang'] = c['lang'] if has(t, r'^[\W\d]*$') else lang(t)
    s = SAY[c['lang']]
    if c['pending'] and has(t, r'^\s*(yes|haan|ha\b|हाँ|हां|ஆம்)'):
        c.update(result=c['pending'], done=c['pending']['action'], pending=None); return say(c, s[1])
    if c['done']: c['human'] = True; return say(c, s[1])
    a = new['action']
    if a in ('reattempt', 'address_update', 'prepaid', 'rto'):
        c['pending'] = new; return say(c, s[0].format(', '.join(f'{v}' for v in new.values())))
    c['result'] = new
    if a == 'close_politely': c.update(done=a, human=True); return say(c, s[3])
    return say(c, s[2])

def say(c, m): c['log'].append(('agent', m)); return m
def new_chat(): return {'log': [], 'lang': 'en', 'pending': None, 'done': None, 'result': None, 'human': False}

def evaluate(path='sample_conversations.jsonl'):
    rows = [json.loads(l) for l in open(path, encoding='utf-8')]; bad = []
    for r in rows:
        c = new_chat()
        for t in r['customer_turns']: turn(c, t)
        got = c['result'] or {'action': 'no_reply'}; g = r['gold']
        if any(got.get(k) != g[k] for k in ('action', 'day_offset', 'slot', 'line1', 'landmark', 'pincode') if k in g): bad.append(r['conversation_id'])
    print(f'{len(rows)-len(bad)}/{len(rows)} correct; failed: {bad[:10]}')

CHATS = {}
class Web(BaseHTTPRequestHandler):
    def page(self, body):
        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.end_headers()
        self.wfile.write(('<meta name=viewport content="width=device-width"><body style="font-family:sans-serif;max-width:600px;margin:auto"><p><a href="/">New chat</a> | <a href="/desk">Desk</a>' + body).encode())
    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == '/desk':
            done = sum(c['done'] in ('reattempt', 'address_update', 'prepaid') for c in CHATS.values())
            return self.page(f'<h2>Desk</h2>Chats: {len(CHATS)}, confirmed fixes: {done}<ul>' + ''.join(f'<li><a href="/chat?id={i}&desk=1">{i}</a> {c["done"] or "open"}{" (human)" if c["human"] else ""}' for i, c in CHATS.items()) + '</ul>')
        i = q.get('id', [None])[0]
        if i not in CHATS:
            i = uuid.uuid4().hex[:8]; CHATS[i] = new_chat()
            say(CHATS[i], 'Your delivery failed. New slot, address change, pay online, or return? Reply STOP to opt out.')
        c = CHATS[i]; desk = 'desk' in q
        log = ''.join(f'<p><b>{w}:</b> {html.escape(m)}' for w, m in c['log'])
        self.page(f'<h2>{"Desk view" if desk else "Customer chat"}</h2>{log}<form method=post><input type=hidden name=id value="{i}"><input type=hidden name=desk value="{int(desk)}"><input name=text required style="width:75%"><button>Send</button></form>')
    def do_POST(self):
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode()).items()}
        c = CHATS.get(f.get('id'))
        if c and f.get('desk') == '1':
            if c['done'] != 'opt_out': c['human'] = True; c['log'].append(('desk', f.get('text', '')))
        elif c: turn(c, f.get('text', ''))
        self.send_response(303); self.send_header('Location', f'/chat?id={quote(f.get("id", ""))}' + ('&desk=1' if f.get('desk') == '1' else '')); self.end_headers()

if __name__ == '__main__':
    if 'eval' in sys.argv: evaluate()
    else: HTTPServer(('0.0.0.0', int(os.getenv('PORT', 8000))), Web).serve_forever()
