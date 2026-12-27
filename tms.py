"""TMS client: per-key rate limit, retries, one Idempotency-Key per logical write."""
import hashlib, json, os, time, collections, requests
BASE = os.getenv('TMS_BASE_URL', 'https://d2fx6o52qv8n2b.cloudfront.net')
CALLS = collections.defaultdict(collections.deque)

class TMSError(Exception):
    def __init__(self, status): super().__init__(f'TMS status {status}'); self.status = status

def call(key, method, path, body=None, tries=5):
    head = {'Authorization': f'Bearer {key}'}
    if method == 'POST':  # same request -> same key, so a lost response cannot double-book
        head['Idempotency-Key'] = hashlib.sha256((path + json.dumps(body, sort_keys=True)).encode()).hexdigest()
    status = 0
    for n in range(tries):
        q = CALLS[key]
        while q and time.time() - q[0] > 60: q.popleft()
        if len(q) >= 30: time.sleep(max(0, 60 - (time.time() - q[0])))
        q.append(time.time())
        wait = 2 ** n * 0.5
        try:
            r = requests.request(method, BASE + path, headers=head, json=body, timeout=10)
            status = r.status_code
            if status < 300: return r.json() if r.content else {}
            if status == 429: wait = float(r.headers.get('Retry-After', wait))
            elif status < 500: break
        except requests.RequestException: status = 0
        if n < tries - 1: time.sleep(wait)
    raise TMSError(status)
