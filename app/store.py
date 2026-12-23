"""SQLite transactions are the trust boundary; no user IDs come from tool arguments."""
import os, sqlite3, json, time, secrets, hashlib, hmac
from contextlib import contextmanager
from pathlib import Path
from .models import Profile
ROOT=Path(__file__).resolve().parents[1]
DB=Path(os.getenv("TWIGGY_DB",str(ROOT/"twiggy.sqlite")))
def connect():
    c=sqlite3.connect(DB,timeout=15,isolation_level=None)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c
@contextmanager
def txn(write=False):
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally: c.close()
def init():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=connect()
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,profile TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 0,budget_override INTEGER);
        CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS cart(user_id TEXT REFERENCES users(id),dish_id TEXT NOT NULL,quantity INTEGER CHECK(quantity BETWEEN 1 AND 100),PRIMARY KEY(user_id,dish_id));
        CREATE TABLE IF NOT EXISTS confirmations(hash TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),version INTEGER NOT NULL,total INTEGER NOT NULL,expires INTEGER NOT NULL,stage INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),snapshot TEXT NOT NULL,placed_at REAL,status TEXT NOT NULL DEFAULT 'PLACED');
        CREATE TABLE IF NOT EXISTS cart_policies(user_id TEXT PRIMARY KEY REFERENCES users(id),policy TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS groups(id TEXT PRIMARY KEY,owner_id TEXT NOT NULL REFERENCES users(id),invite_hash TEXT UNIQUE NOT NULL,created REAL NOT NULL,closed INTEGER NOT NULL DEFAULT 0,title TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS group_members(group_id TEXT REFERENCES groups(id),user_id TEXT REFERENCES users(id),PRIMARY KEY(group_id,user_id));
        CREATE TABLE IF NOT EXISTS group_items(group_id TEXT REFERENCES groups(id),user_id TEXT REFERENCES users(id),dish_id TEXT NOT NULL,quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 100),PRIMARY KEY(group_id,user_id,dish_id));
        CREATE TABLE IF NOT EXISTS conversations(user_id TEXT PRIMARY KEY REFERENCES users(id),pending TEXT,context TEXT NOT NULL DEFAULT '{}');
        """)
    finally: c.close()
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def password_hash(password,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+":"+hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def create_user(profile:Profile,email=None,password=None):
    uid=secrets.token_urlsafe(18)
    with txn(True) as c:
        c.execute("INSERT INTO users(id,email,password,profile) VALUES (?,?,?,?)",(uid,email.strip().lower() if email else None,password_hash(password) if password else None,profile.model_dump_json()))
    return uid
def issue_token(uid):
    token=secrets.token_urlsafe(32)
    with txn(True) as c:
        c.execute("INSERT INTO tokens VALUES (?,?,?)",(digest(token),uid,int(time.time())+86400*7))
    return token
def identify(token):
    if not token or len(token)>256: return None
    with txn() as c:
        r=c.execute("SELECT user_id FROM tokens WHERE hash=? AND expires>?",(digest(token),int(time.time()))).fetchone()
        return r["user_id"] if r else None
def login(email,password):
    with txn() as c:
        r=c.execute("SELECT id,password FROM users WHERE email=?",(email.strip().lower(),)).fetchone()
    stored=r["password"] if r and r["password"] else None
    check=password_hash(password,stored.split(":")[0] if stored else "0"*32)
    return r["id"] if stored and hmac.compare_digest(check,stored) else None
def user(c,uid):
    r=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
    if not r: raise ValueError("Unknown user")
    return r,Profile.model_validate_json(r["profile"])
def get_profile(uid):
    with txn() as c: return user(c,uid)[1]
def invalidate(c,uid):
    c.execute("UPDATE users SET version=version+1 WHERE id=?",(uid,))
    c.execute("UPDATE confirmations SET used=1 WHERE user_id=?",(uid,))
    c.execute("UPDATE conversations SET pending=NULL WHERE user_id=?",(uid,))
def update_profile(uid,p):
    with txn(True) as c:
        c.execute("UPDATE users SET profile=?,budget_override=NULL WHERE id=?",(p.model_dump_json(),uid))
        c.execute("DELETE FROM cart WHERE user_id=?",(uid,))
        c.execute("DELETE FROM cart_policies WHERE user_id=?",(uid,))
        c.execute("DELETE FROM conversations WHERE user_id=?",(uid,))
        invalidate(c,uid)
def convo(uid):
    with txn() as c:
        r=c.execute("SELECT pending,context FROM conversations WHERE user_id=?",(uid,)).fetchone()
        return (r["pending"],json.loads(r["context"])) if r else (None,{})
def save_convo(uid,pending,context):
    with txn(True) as c:
        c.execute("INSERT INTO conversations VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET pending=excluded.pending, context=excluded.context",(uid,pending,json.dumps(context)))
