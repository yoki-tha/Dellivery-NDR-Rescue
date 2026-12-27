import os, requests, server, tms
from fastapi.testclient import TestClient
seen, booked = [], set()
class R:
    def __init__(s, d): s.status_code, s.content, s.d, s.headers = 200, b'x', d, {}
    def json(s): return s.d
def fake(method, url, headers, json, timeout):
    if method == 'GET': return R({'data': [{'reason_code': 'CUSTOMER_UNAVAILABLE', 'customer': {}, 'address': {'city': 'Pune'}}]})
    seen.append(url); first = headers['Idempotency-Key'] not in booked; booked.add(headers['Idempotency-Key'])
    if first: raise requests.Timeout()  # written, response lost
    return R({})
tms.requests.request = fake
api = TestClient(server.app)
def go(awb, *texts):
    i = api.post('/api/eval/conversations', json={'awb': awb, 'tms_api_key': 'k'}).json()['conversation_id']
    return [api.post(f'/api/eval/conversations/{i}/messages', json={'text': t}).json() for t in texts]
def test_lost_response_books_once():
    go(os.urandom(4).hex(), 'tomorrow evening', 'yes', 'yes')
    assert len(booked) == 1 and len(seen) == 2
def test_stop():
    awb = os.urandom(4).hex()
    assert go(awb, 'STOP', 'hello')[1] == {'messages': []}
    assert api.post('/api/eval/conversations', json={'awb': awb, 'tms_api_key': 'k'}).status_code == 409

import json, time, ops, pytest, app as rules
@pytest.mark.parametrize('text,lang', [('tomorrow evening', 'en'), ('kal shaam ko', 'hinglish'), ('कल शाम', 'hi'), ('நாளை மாலை', 'ta')])
def test_languages(text, lang):
    c = rules.new_chat(); rules.turn(c, text)
    assert c['lang'] == lang and c['pending']['slot'] == 'evening'
def test_samples():
    rows = [json.loads(l) for l in open('data/sample_conversations.jsonl', encoding='utf-8')]; ok = 0
    for r in rows:
        c = rules.new_chat()
        for t in r['customer_turns']: rules.turn(c, t)
        got = c['result'] or {'action': 'no_reply'}
        ok += all(got.get(k) == v for k, v in r['gold'].items() if k in ('action', 'day_offset', 'slot', 'line1', 'landmark', 'pincode'))
    print(f'\nSAMPLES {ok}/{len(rows)}'); assert ok >= 259
def test_one_reminder():
    i = api.post('/api/eval/conversations', json={'awb': os.urandom(4).hex(), 'tms_api_key': 'k'}).json()['conversation_id']
    t = time.time()
    for n in (1, 2, 3): ops.tick(server, t + n * 3600)
    c = server.load(i)
    assert len(c['log']) == 2 and c['human']
    assert api.get('/').status_code == 200 and api.get(f'/?id={i}').status_code == 200
