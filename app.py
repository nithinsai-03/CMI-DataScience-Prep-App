"""Same-origin REST API and static application. Run behind HTTPS for hosted use."""
import base64
import binascii
from contextlib import closing
from http import HTTPStatus
from http.cookies import SimpleCookie
import json
import mimetypes
import os
from pathlib import Path
import sys
import traceback

import documents
import engine
import store
import tutor

STATIC=(Path(__file__).resolve().parent/"static").resolve()
MAX_REQUEST=24*1024*1024
COOKIE="cmi_session"

def body(env):
    if env.get("CONTENT_TYPE","").split(";")[0].strip()!="application/json":
        raise ValueError("This request must use JSON.")
    size=int(env.get("CONTENT_LENGTH") or 0)
    if not 1<=size<=MAX_REQUEST: raise ValueError("The request is empty or too large.")
    data=json.loads(env["wsgi.input"].read(size))
    if not isinstance(data,dict): raise ValueError("Expected a JSON object.")
    return data

def token_from(env):
    cookie=SimpleCookie()
    cookie.load(env.get("HTTP_COOKIE",""))
    return cookie[COOKIE].value if COOKIE in cookie else ""

def cookie_header(value,age,secure):
    return COOKIE+"="+value+"; Path=/; HttpOnly; SameSite=Lax; Max-Age="+str(age)+("; Secure" if secure else "")

def check_origin(env):
    origin=env.get("HTTP_ORIGIN")
    if origin:
        expected=(os.environ.get("STUDIO_ORIGIN") or os.environ.get("RENDER_EXTERNAL_URL")
                  or f'{env["wsgi.url_scheme"]}://{env.get("HTTP_HOST","")}')
        if origin.rstrip("/")!=expected.rstrip("/"):
            raise PermissionError("This request came from another origin.")
    if env.get("HTTP_SEC_FETCH_SITE")=="cross-site": raise PermissionError("This request came from another origin.")

def respond(start,status,payload,content_type="application/json; charset=utf-8",headers=None,cache="no-store"):
    raw=json.dumps(payload,ensure_ascii=False).encode() if not isinstance(payload,bytes) else payload
    base=[("Content-Type",content_type),("Content-Length",str(len(raw))),("Cache-Control",cache),
          ("X-Content-Type-Options","nosniff"),("Referrer-Policy","same-origin"),("X-Frame-Options","SAMEORIGIN"),
          ("Permissions-Policy","camera=(), microphone=(), geolocation=()"),
          ("Content-Security-Policy","default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'")]
    start(f"{status} {HTTPStatus(status).phrase}",base+(headers or []))
    return [raw]

def pdf_file(db,doc_id):
    path=documents.document_path(db,doc_id)
    if path is None: raise FileNotFoundError
    if isinstance(path,bytes): return path
    return Path(path).read_bytes()

def application(env,start):
    path=env["PATH_INFO"]
    method=env["REQUEST_METHOD"]
    try:
        if not path.startswith("/api/"):
            if method!="GET": return respond(start,405,{"error":"Method not allowed."})
            if path=="/health": return respond(start,200,{"ok":True})
            file=(STATIC/("index.html" if path=="/" else path.lstrip("/"))).resolve()
            if not file.is_relative_to(STATIC) or not file.is_file(): raise FileNotFoundError
            return respond(start,200,file.read_bytes(),mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        if method not in ("GET","POST"): return respond(start,405,{"error":"Method not allowed."})
        if method=="POST": check_origin(env)
        secure=env["wsgi.url_scheme"]=="https" or os.environ.get("STUDIO_SECURE_COOKIE")=="1"
        if path in ("/api/register","/api/login") and method=="POST":
            a=body(env)
            with closing(store.auth_db()) as auth:
                uid,token=store.login(auth,str(a.get("email","")),str(a.get("password","")),
                                      path=="/api/register",env.get("REMOTE_ADDR","unknown"),str(a.get("invite","")))
            if path=="/api/register":
                with closing(store.vault(uid)) as db, db:
                    try: engine.set_settings(db,dict(timezone=a.get("timezone") or "Asia/Kolkata"))
                    except ValueError: pass
            return respond(start,200,{"ok":True},headers=[("Set-Cookie",cookie_header(token,86400*14,secure))])
        token=token_from(env)
        with closing(store.auth_db()) as auth,auth:
            identity=store.identity(auth,token) if token else None
            if not identity: return respond(start,401,{"error":"Sign in to open your study workspace."})
            uid=identity["id"]
            user=dict(email=identity["email"],admin=True)
            if path=="/api/logout" and method=="POST":
                auth.execute("DELETE FROM sessions WHERE token=?",(store.digest(token),))
                return respond(start,200,{"ok":True},headers=[("Set-Cookie",cookie_header("",0,secure))])
        with closing(store.vault(uid)) as db,db:
            if path=="/api/state" and method=="GET":
                db.execute("BEGIN IMMEDIATE")
                result=engine.state(db,user)
                db.commit()
                return respond(start,200,result)
            if path.startswith("/api/doc/") and method=="GET":
                doc_id=path.removeprefix("/api/doc/")
                if "/" in doc_id or not doc_id: raise FileNotFoundError
                return respond(start,200,pdf_file(db,doc_id),"application/pdf",
                               headers=[("Content-Disposition",'inline; filename="cmi-source.pdf"')])
            if method=="POST":
                a=body(env)
                if path=="/api/action":
                    if a.get("action")=="tutor":
                        engine.refresh_expired(db)
                        db.commit()
                        result=tutor.handle(db,a)
                    else:
                        db.execute("BEGIN IMMEDIATE")
                        result=engine.action(db,a)
                elif path=="/api/upload":
                    raw=base64.b64decode(a["base64"],validate=True)
                    if len(raw)>16*1024*1024: raise ValueError("PDFs must be 16 MB or smaller.")
                    if not raw.startswith(b"%PDF-"): raise ValueError("Upload a PDF document.")
                    db.execute("BEGIN IMMEDIATE")
                    doc=documents.upload_doc(db,a.get("name","study-material.pdf"),a.get("kind"),a.get("year"),raw)
                    result={"document":doc}
                else: raise FileNotFoundError
                db.commit()
                return respond(start,200,result)
        raise FileNotFoundError
    except PermissionError as exc: return respond(start,403,{"error":str(exc) or "Access denied."})
    except FileNotFoundError: return respond(start,404,{"error":"This resource was not found."})
    except (ValueError,TypeError,KeyError,binascii.Error,OverflowError) as exc:
        return respond(start,400,{"error":str(exc) if isinstance(exc,ValueError) else "Check the request fields and try again."})
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return respond(start,500,{"error":"The study server could not complete the request. Please retry."})

if __name__=="__main__":
    from socketserver import ThreadingMixIn
    from wsgiref.simple_server import make_server,WSGIServer
    class ThreadedServer(ThreadingMixIn,WSGIServer):
        daemon_threads=True
    host=os.environ.get("STUDIO_BIND","127.0.0.1")
    port=int(os.environ.get("PORT","8765"))
    with make_server(host,port,application,server_class=ThreadedServer) as server:
        print(f"CMI Studio at http://{host}:{port}",flush=True)
        server.serve_forever()
