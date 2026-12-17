"""Persistent role, identity, session, and assessment store. SQLite for local testing, PostgreSQL for the shared cloud pilot."""
import os, sqlite3, hashlib, secrets, time, json, uuid, datetime, re, hmac, threading
from pathlib import Path
from contextlib import contextmanager
from views import FIELDS,key
BASE=Path(__file__).resolve().parent
DB=Path(os.environ.get('HANDA_DB_PATH',str(BASE/'data'/'handa.sqlite3')))
DATABASE_URL=os.environ.get('DATABASE_URL','').strip()
CLOUD=os.environ.get('HANDA_ENV','').lower()=='production' or os.environ.get('RENDER')=='true'
if CLOUD and not DATABASE_URL:
    raise RuntimeError('DATABASE_URL is required for cloud deployment; refusing to use temporary local storage.')
if DATABASE_URL:
    import psycopg
    from psycopg.rows import dict_row
    INTEGRITY_ERROR=(sqlite3.IntegrityError,psycopg.IntegrityError)
else:
    INTEGRITY_ERROR=(sqlite3.IntegrityError,)
SDOS=FIELDS['sdo']['options']
SCHEMA="""
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('regional','sdo')), sdo TEXT, active INTEGER NOT NULL DEFAULT 1,
 must_change INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 csrf TEXT NOT NULL, expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_attempts (email TEXT NOT NULL, ip TEXT NOT NULL, attempted_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS login_attempts_time ON login_attempts(attempted_at);
CREATE TABLE IF NOT EXISTS assessments (
 id TEXT PRIMARY KEY, school_id TEXT NOT NULL, year TEXT NOT NULL, period TEXT NOT NULL,
 sdo TEXT NOT NULL, payload TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(school_id,year,period)
);
CREATE INDEX IF NOT EXISTS assessments_sdo ON assessments(sdo);
CREATE TABLE IF NOT EXISTS audit_log (
 id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL,
 target TEXT NOT NULL, happened_at TEXT NOT NULL
);
"""
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def hash_token(t):return hashlib.sha256(t.encode()).hexdigest()
def email_norm(v):return str(v or '').strip().lower()
def require_email(email):
    email=email_norm(email)
    if len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):raise ValueError('Enter a valid email address.')
    return email
@contextmanager
def conn():
    if DATABASE_URL:
        # Explicitly require encrypted connections. Provider connection strings
        # are supplied through Render's private environment settings.
        with psycopg.connect(DATABASE_URL,connect_timeout=15,row_factory=dict_row,
                             sslmode='require') as raw:
            # Run one short transaction at a time. The advisory transaction lock
            # also protects original SQLite read-check-write sequences, including
            # revision tests, initial account setup and login throttling.
            raw.execute("SELECT pg_advisory_xact_lock(1530845072)")
            yield PgConnection(raw)
        return
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=20)
    c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=20000')
    try:yield c;c.commit()
    except Exception:c.rollback();raise
    finally:c.close()
class PgConnection:
    def __init__(self,raw):self.raw=raw
    def execute(self,sql,args=()):
        # All database SQL is static and parameterized. SQLite's transaction
        # lock is provided at connection start for PostgreSQL.
        if sql=='BEGIN IMMEDIATE':return None
        return self.raw.execute(sql.replace('?','%s'),args)
def init():
    if DATABASE_URL:
        schema=SCHEMA.replace('INTEGER PRIMARY KEY AUTOINCREMENT','BIGSERIAL PRIMARY KEY').replace('expires_at INTEGER','expires_at BIGINT').replace('attempted_at INTEGER','attempted_at BIGINT')
        with conn() as c:
            for statement in schema.split(';'):
                if statement.strip():c.execute(statement)
        return
    with conn() as c:
        c.execute('PRAGMA journal_mode=WAL');c.executescript(SCHEMA)
    try:os.chmod(DB,0o600)
    except OSError:pass
def audit(c,actor,action,target):
    c.execute('INSERT INTO audit_log(actor,action,target,happened_at) VALUES(?,?,?,?)',(actor,action,target,now()))
def role_check(role,sdo):
    if role not in ('regional','sdo'):raise ValueError('Invalid role.')
    if role=='sdo' and sdo not in SDOS:raise ValueError('Assign an SDO for division personnel.')
    return sdo if role=='sdo' else None
# Scrypt, independent random salt per account. Limit parallel KDF work.
_KDF_LIMIT=threading.BoundedSemaphore(2)
def _derive(password,salt):
    with _KDF_LIMIT:
        return hashlib.scrypt(password.encode('utf-8'),salt=salt,n=32768,r=8,p=3,maxmem=64*1024*1024,dklen=32)
def password_check(password,email):
    if not isinstance(password,str) or not 15<=len(password)<=256:
        raise ValueError('Use a password or passphrase of 15–256 characters.')
    if password.lower() in (email.lower(), 'passwordpassword', '123456789012345','abcdefghijklmnop','projecthanda2026','projecthanda2027') or len(set(password.lower()))<4:
        raise ValueError('Choose a less predictable password or passphrase.')
def password_hash(password):
    salt=secrets.token_bytes(16)
    return salt.hex()+':'+_derive(password,salt).hex()
def password_matches(password,stored):
    if not isinstance(password,str) or not 1<=len(password)<=256:return False
    # Unknown users still perform a KDF, with a fixed non-account dummy salt.
    salt,digest=stored.split(':') if stored else ('00'*16,'00'*32)
    actual=_derive(password,bytes.fromhex(salt))
    return hmac.compare_digest(actual,bytes.fromhex(digest)) and bool(stored)
def admin_count():
    with conn() as c:return c.execute("SELECT COUNT(*) AS n FROM users WHERE role='regional' AND active=1").fetchone()['n']
def create_user(email,password,role='regional',sdo=None,actor='bootstrap',must_change=False,first_only=False):
    email=require_email(email);sdo=role_check(role,sdo);password_check(password,email);digest=password_hash(password)
    with conn() as c:
        c.execute('BEGIN IMMEDIATE')
        if first_only and c.execute("SELECT COUNT(*) AS n FROM users WHERE active=1 AND role='regional'").fetchone()['n']:
            raise ValueError('An active Regional Office administrator already exists.')
        try:c.execute('INSERT INTO users(id,email,password_hash,role,sdo,must_change,created_at) VALUES(?,?,?,?,?,?,?)',(uuid.uuid4().hex,email,digest,role,sdo,int(must_change),now()))
        except INTEGRITY_ERROR:raise ValueError('This email address is already registered.')
        audit(c,actor,'user_created',email)
def get_users():
    with conn() as c:return [dict(x) for x in c.execute('SELECT id,email,role,sdo,active,must_change,created_at FROM users ORDER BY role,email')]
def get_user(id):
    with conn() as c:
        r=c.execute('SELECT id,email,role,sdo,active,must_change,created_at FROM users WHERE id=?',(id,)).fetchone();return dict(r) if r else None
def user_change(actor,id,role,sdo,active,new_password=''):
    if actor['id']==id:raise ValueError('You cannot change your own role or revoke your own account.')
    sdo=role_check(role,sdo)
    other=get_user(id)
    if not other:raise ValueError('User not found.')
    digest=None
    if new_password:
        password_check(new_password,other['email']);digest=password_hash(new_password)
    with conn() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('UPDATE users SET role=?,sdo=?,active=? WHERE id=?',(role,sdo,int(active),id))
        if digest:c.execute('UPDATE users SET password_hash=?,must_change=1 WHERE id=?',(digest,id))
        c.execute('DELETE FROM sessions WHERE user_id=?',(id,));audit(c,actor['email'],'user_updated',other['email'])
def authenticate(email,password,ip):
    email=email_norm(email)[:254];ip=str(ip or 'unknown')[:128];t=int(time.time())
    if not 1<=len(password)<=256:return None
    with conn() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('DELETE FROM login_attempts WHERE attempted_at<?',(t-900,))
        if c.execute('SELECT COUNT(*) AS n FROM login_attempts WHERE email=?',(email,)).fetchone()['n']>=5 or c.execute('SELECT COUNT(*) AS n FROM login_attempts WHERE ip=?',(ip,)).fetchone()['n']>=40:return None
        c.execute('INSERT INTO login_attempts VALUES(?,?,?)',(email,ip,t))
        row=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
    match=password_matches(password,row['password_hash'] if row else None)
    if not (match and row and row['active']):return None
    with conn() as c:
        fresh=c.execute('SELECT * FROM users WHERE id=? AND active=1 AND password_hash=?',(row['id'],row['password_hash'])).fetchone()
        if not fresh:return None
        c.execute('DELETE FROM login_attempts WHERE email=? AND ip=?',(email,ip))
        return dict(fresh)
def change_password(user,current,new):
    password_check(new,user['email'])
    with conn() as c:r=c.execute('SELECT password_hash FROM users WHERE id=? AND active=1',(user['id'],)).fetchone()
    if not r or not password_matches(current,r['password_hash']):raise ValueError('Current password is incorrect.')
    if current==new:raise ValueError('Choose a different password.')
    digest=password_hash(new)
    with conn() as c:
        result=c.execute('UPDATE users SET password_hash=?,must_change=0 WHERE id=? AND active=1 AND password_hash=?',(digest,user['id'],r['password_hash']))
        if result.rowcount!=1:raise ValueError('Account changed. Sign in again.')
        c.execute('DELETE FROM sessions WHERE user_id=?',(user['id'],));audit(c,user['email'],'password_changed',user['email'])
def reset_password(email,new):
    email=require_email(email);password_check(new,email);digest=password_hash(new)
    with conn() as c:
        r=c.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()
        if not r:raise ValueError('Account does not exist.')
        c.execute('UPDATE users SET password_hash=?,must_change=1 WHERE id=?',(digest,r['id']))
        c.execute('DELETE FROM sessions WHERE user_id=?',(r['id'],));c.execute('DELETE FROM login_attempts WHERE email=?',(email,));audit(c,'server-admin','password_reset',email)
def new_session(user):
    token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32);expiry=int(time.time())+12*3600
    with conn() as c:
        # Refuse to mint a session if the credential was reset during login.
        c.execute('BEGIN IMMEDIATE')
        r=c.execute('SELECT active,password_hash FROM users WHERE id=?',(user['id'],)).fetchone()
        if not r or not r['active'] or r['password_hash']!=user.get('password_hash'):raise PermissionError('Account changed. Sign in again.')
        c.execute('DELETE FROM sessions WHERE expires_at<?',(int(time.time()),))
        c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(hash_token(token),user['id'],csrf,expiry));audit(c,user['email'],'login',user['id'])
    return token
def session(token):
    if not token or len(token)>150:return None
    with conn() as c:
        r=c.execute('SELECT u.id,u.email,u.role,u.sdo,u.active,u.must_change,s.csrf,s.expires_at FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>? AND u.active=1',(hash_token(token),int(time.time()))).fetchone()
        return dict(r) if r else None
def logout(token):
    if token:
        with conn() as c:c.execute('DELETE FROM sessions WHERE token_hash=?',(hash_token(token),))
def permit(u,sdo):return u['role']=='regional' or u['sdo']==sdo
def _record(r):return {'id':r['id'],'answers':json.loads(r['payload']),'created':r['created_at'],'updated':r['updated_at'],'revision':r['revision']}
def records(u):
    with conn() as c:
        rs=c.execute('SELECT * FROM assessments ORDER BY updated_at DESC') if u['role']=='regional' else c.execute('SELECT * FROM assessments WHERE sdo=? ORDER BY updated_at DESC',(u['sdo'],))
        return [_record(r) for r in rs]
def record(u,id):
    with conn() as c:
        r=c.execute('SELECT * FROM assessments WHERE id=?',(id,)).fetchone()
        return _record(r) if r and permit(u,r['sdo']) else None
def save(u,a,id=None,revision=None):
    if not permit(u,a['sdo']):raise PermissionError('You may manage only assessments in your assigned SDO.')
    school_id,year,period=key(a);t=now();payload=json.dumps(a,ensure_ascii=False)
    if len(payload.encode())>700000:raise ValueError('Assessment is too large.')
    with conn() as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            if id:
                row=c.execute('SELECT sdo,revision FROM assessments WHERE id=?',(id,)).fetchone()
                if not row or not permit(u,row['sdo']):raise PermissionError('Record not accessible.')
                if row['revision']!=revision:raise ValueError('Another user edited this record. Reopen it before making changes.')
                r=c.execute('UPDATE assessments SET school_id=?,year=?,period=?,sdo=?,payload=?,revision=revision+1,updated_at=? WHERE id=? AND revision=?',(school_id,year,period,a['sdo'],payload,t,id,revision))
                if r.rowcount!=1:raise ValueError('Record changed. Reopen it.')
                verb='assessment_updated'
            else:
                id=uuid.uuid4().hex
                c.execute('INSERT INTO assessments(id,school_id,year,period,sdo,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',(id,school_id,year,period,a['sdo'],payload,t,t));verb='assessment_created'
        except INTEGRITY_ERROR:raise ValueError('A record already exists for that School ID, school year and reporting period.')
        audit(c,u['email'],verb,id)
    return id
def delete(u,id,revision):
    with conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT sdo,revision FROM assessments WHERE id=?',(id,)).fetchone()
        if not row or not permit(u,row['sdo']):raise PermissionError('Record not accessible.')
        if row['revision']!=revision:raise ValueError('The record changed after you opened it. Review it again.')
        c.execute('DELETE FROM assessments WHERE id=? AND revision=?',(id,revision));audit(c,u['email'],'assessment_deleted',id)
def audit_entries(limit=200):
    with conn() as c:return [dict(r) for r in c.execute('SELECT actor,action,target,happened_at FROM audit_log ORDER BY id DESC LIMIT ?',(limit,))]

def health():
    with conn() as c:c.execute("SELECT 1 AS ok").fetchone()
