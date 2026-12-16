"""Authentication and private study databases. One SQLite file per personal workspace."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("STUDIO_DATA", ROOT / "runtime")).resolve()
CURRICULUM_VERSION = 2
DEFAULTS = dict(timezone="Asia/Kolkata", exam_date="2027-04-15", target_date="2027-03-31",
                hours=1.5, daily_questions=10, weekly_hours=10, intervals=[1,3,7,14,30],
                theme="system", reminder=True, daily_topics=1)

def connect(path):
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=25)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db

def auth_db():
    db = connect(DATA / "accounts.sqlite")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE,salt BLOB NOT NULL,pw BLOB NOT NULL,created INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid TEXT NOT NULL REFERENCES users(id),expires INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
    CREATE TABLE IF NOT EXISTS limits(key TEXT PRIMARY KEY,window INTEGER NOT NULL,tries INTEGER NOT NULL);
    """)
    return db

def digest(raw): return hashlib.sha256(raw.encode()).hexdigest()
def hash_pw(password,salt): return hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=1,dklen=32,maxmem=67108864)

def identity(db, token):
    return db.execute("SELECT u.id,u.email FROM users u JOIN sessions s ON s.uid=u.id WHERE s.token=? AND s.expires>?",(digest(token),int(time.time()))).fetchone()

def login(db,email,password,register,remote,invite=""):
    import re
    email=email.strip().casefold()
    if not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+",email) or len(email)>254 or not 1<=len(password)<=512:
        raise ValueError("Enter a valid email address and password.")
    now=int(time.time())
    key=digest(remote)
    db.execute("BEGIN IMMEDIATE")
    db.execute("""INSERT INTO limits VALUES(?,?,1) ON CONFLICT(key) DO UPDATE SET
    tries=CASE WHEN excluded.window-window>=900 THEN 1 ELSE tries+1 END,
    window=CASE WHEN excluded.window-window>=900 THEN excluded.window ELSE window END""",(key,now))
    tries=db.execute("SELECT tries FROM limits WHERE key=?",(key,)).fetchone()[0]
    db.commit()
    if tries>30: raise ValueError("Too many sign-in attempts. Try again in 15 minutes.")
    if register:
        gate=os.environ.get("STUDIO_INVITE","")
        if not gate and (os.environ.get("STUDIO_ORIGIN") or os.environ.get("RENDER_EXTERNAL_URL")):
            raise ValueError("Registration is unavailable until an invitation code is configured.")
        if gate and not hmac.compare_digest(invite.strip().encode(),gate.encode()): raise ValueError("Enter the invitation code shared with you.")
        if len(password)<12: raise ValueError("Choose a password of at least 12 characters.")
        uid,salt=secrets.token_hex(16),secrets.token_bytes(16)
        try: db.execute("INSERT INTO users VALUES(?,?,?,?,?)",(uid,email,salt,hash_pw(password,salt),now))
        except sqlite3.IntegrityError: raise ValueError("That email is already registered.")
    else:
        row=db.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
        result=hash_pw(password,row["salt"] if row else b"unknown-user-salt")
        if not row or not hmac.compare_digest(result,row["pw"]): raise ValueError("Check your email address and password.")
        uid=row["id"]
    token=secrets.token_urlsafe(40)
    db.execute("DELETE FROM sessions WHERE expires<=?",(now,))
    db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),uid,now+86400*14))
    db.commit()
    return uid,token

SCHEMA="""
CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS subjects(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS topics(id TEXT PRIMARY KEY,subject TEXT NOT NULL REFERENCES subjects(name),body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS practice(id TEXT PRIMARY KEY,topic TEXT NOT NULL REFERENCES topics(id),body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lessons(topic TEXT REFERENCES topics(id),level INTEGER CHECK(level BETWEEN 0 AND 2),ts INTEGER NOT NULL,PRIMARY KEY(topic,level));
CREATE TABLE IF NOT EXISTS attempts(id TEXT PRIMARY KEY,kind TEXT NOT NULL,title TEXT NOT NULL,topic TEXT,ids TEXT NOT NULL,snapshot TEXT NOT NULL,answers TEXT NOT NULL,flags TEXT NOT NULL,idx INTEGER NOT NULL,start INTEGER NOT NULL,deadline INTEGER,finish INTEGER,status TEXT NOT NULL,report TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS responses(sid TEXT REFERENCES attempts(id),qid TEXT NOT NULL,answer TEXT NOT NULL,correct INTEGER CHECK(correct IN (0,1)),seconds INTEGER NOT NULL,day TEXT NOT NULL,topic TEXT,subject TEXT,difficulty TEXT,type TEXT,ts INTEGER NOT NULL,PRIMARY KEY(sid,qid));
CREATE INDEX IF NOT EXISTS responses_topic ON responses(topic,day);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,kind TEXT NOT NULL,topic TEXT,day TEXT NOT NULL,ts INTEGER NOT NULL,seconds INTEGER NOT NULL,label TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_day ON events(day);
CREATE TABLE IF NOT EXISTS bookmarks(qid TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS revisions(id INTEGER PRIMARY KEY,ref TEXT UNIQUE NOT NULL,qid TEXT,topic TEXT,label TEXT NOT NULL,due TEXT NOT NULL,stage INTEGER NOT NULL,kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan(id INTEGER PRIMARY KEY,day TEXT NOT NULL,topic TEXT,label TEXT NOT NULL,done INTEGER NOT NULL DEFAULT 0,manual INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS mastery(topic TEXT PRIMARY KEY REFERENCES topics(id),sid TEXT NOT NULL REFERENCES attempts(id));
CREATE TABLE IF NOT EXISTS study_minutes(day TEXT PRIMARY KEY,seconds INTEGER NOT NULL);
PRAGMA user_version=1;
"""

def vault(uid):
    assert len(uid)==32 and all(c in 'abcdef0123456789' for c in uid)
    db=connect(DATA / (uid+".sqlite"))
    if db.execute("PRAGMA user_version").fetchone()[0]==0:
        db.executescript(SCHEMA)
    ready=cfg(db,"ready",False)
    if not ready or cfg(db,"curriculum_version",0)!=CURRICULUM_VERSION:
        from content import TOPICS
        import documents
        if not ready:
            documents.init_docs(db)
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        if cfg(db,"curriculum_version",0)!=CURRICULUM_VERSION:
            for item in TOPICS:
                topic={k:v for k,v in item.items() if k!="questions"}
                db.execute("INSERT OR IGNORE INTO subjects VALUES(?)",(item["subject"],))
                db.execute("""INSERT INTO topics VALUES(?,?,?) ON CONFLICT(id)
                              DO UPDATE SET subject=excluded.subject,body=excluded.body""",
                           (item["id"],item["subject"],json.dumps(topic)))
                for q in item["questions"]:
                    question=dict(q,source="Practice",topic=item["id"],subject=item["subject"])
                    db.execute("""INSERT INTO practice VALUES(?,?,?) ON CONFLICT(id)
                                  DO UPDATE SET topic=excluded.topic,body=excluded.body""",
                               (q["id"],item["id"],json.dumps(question)))
            setcfg(db,"curriculum_version",CURRICULUM_VERSION)
        if not cfg(db,"ready",False):
            documents.seed_docs(db)
            setcfg(db,"ready",True)
        db.commit()
    return db

def cfg(db,key,default=None):
    row=db.execute("SELECT value FROM config WHERE key=?",(key,)).fetchone()
    return json.loads(row[0]) if row else default

def setcfg(db,key,value):
    db.execute("INSERT OR REPLACE INTO config VALUES(?,?)",(key,json.dumps(value)))

def settings(db): return DEFAULTS|cfg(db,"settings",{})
