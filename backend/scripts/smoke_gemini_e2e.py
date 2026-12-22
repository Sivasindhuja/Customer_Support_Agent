import os, json, tempfile
from pathlib import Path
# load .env
for line in open('../.env', encoding='utf-8'):
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1)
    os.environ.setdefault(k.strip(), v.strip())
os.environ['DATABASE_URL']='sqlite:///' + str(Path(tempfile.mkdtemp())/'smoke.db').replace(chr(92),'/')
os.environ['SESSION_SECRET']='smoke-secret'
os.environ.setdefault('APP_ENV','test')
from app.core.config import get_settings
get_settings.cache_clear()
from fastapi.testclient import TestClient
from app.main import app
from app.db.base import Base
from app.db.session import engine, SessionLocal
from app.db.seed import seed_mock_data_db

Base.metadata.create_all(bind=engine)
db=SessionLocal()
try:
    seed_mock_data_db(db)
finally:
    db.close()

policy_text = b'''Returns and Refunds Policy
Customers may request a return within 30 days of delivery for most items.
Refunds are issued to the original payment method after the returned item is received and inspected.
Items must be unused and in original packaging. Some items may be non-returnable.
To check refund eligibility, provide your order number.
'''
with TestClient(app) as c:
    # admin ingests knowledge
    r=c.post('/auth/login', json={'email':'admin@example.com','password':'AdminPass123!'})
    assert r.status_code==200
    csrf=r.json().get('csrf_token')
    r=c.post('/admin/knowledge/documents', files={'file': ('policies_returns_refunds.txt', policy_text, 'text/plain')}, data={'title':'Returns Policy','approve':'true'}, headers={'X-CSRF-Token':csrf})
    print('ingest_status', r.status_code)
    if r.status_code!=200:
        print('ingest_body', r.text[:500])
        raise SystemExit(1)
    # customer asks
    r=c.post('/auth/login', json={'email':'customer@example.com','password':'CustomerPass123!'})
    csrf=r.json().get('csrf_token')
    r=c.post('/chat', json={'message':'What is the return window for delivered orders?'}, headers={'X-CSRF-Token':csrf})
    print('chat_status', r.status_code)
    data=r.json()
    print('provider', data.get('provider'))
    print('model', data.get('model'))
    print('fallback_used', data.get('fallback_used'))
    msg=(data.get('assistant_message') or {}).get('content','')
    cits=(data.get('assistant_message') or {}).get('citations',[])
    print('citations', len(cits))
    print('answer_len', len(msg))
    print('answer_preview', msg[:500].replace('\n',' '))
