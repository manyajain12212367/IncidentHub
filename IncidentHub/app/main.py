"""IncidentHub API (FastAPI). Bound to 127.0.0.1 by run.py. No outbound network calls anywhere."""
import json, mimetypes, os, re, secrets, shutil, threading, time, zipfile
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import List
from urllib.parse import quote

from fastapi import Body, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from . import backup, config, db, excel_io, security
from .db import ApiError

STOP = threading.Event()
IMPORTS: dict[str, dict] = {}
IMAGE_EXT = {"png", "jpg", "jpeg", "webp", "gif"}
TEXT_EXT = {"txt", "log", "csv", "json", "xml", "md", "eml", "yaml", "yml", "ini", "cfg", "conf", "har"}


def _apply_security_cfg():
    with db.conn_ctx() as c:
        s = db.get_settings(c)
    security.PIN["hash"] = s["pin_hash"]
    security.CFG["lock_minutes"] = int(s["lock_minutes"] or 0)


@asynccontextmanager
async def lifespan(app):
    config.ensure_dirs()
    for p in config.TMP_DIR.glob("*"):
        shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    db.init_db()
    _apply_security_cfg()
    STOP.clear()
    backup.start_auto_thread(STOP)
    yield
    STOP.set()


app = FastAPI(title="IncidentHub", version=config.VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

PUBLIC = {"/api/health", "/api/auth/status", "/api/auth/login"}
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'; connect-src 'self'")


@app.middleware("http")
async def guard(request: Request, call_next):
    host = request.headers.get("host", "")
    if security.host_name(host) not in security.ALLOWED_HOSTS:  # blocks DNS-rebinding
        return JSONResponse({"message": "Forbidden host"}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):  # CSRF: same-origin + custom header
        origin = request.headers.get("origin")
        if (origin and origin.rstrip("/") != f"http://{host}") or request.headers.get("x-requested-with") != "IncidentHub":
            return JSONResponse({"message": "Cross-site request blocked"}, status_code=403)
    path = request.url.path
    if path.startswith("/api/") and path not in PUBLIC and security.PIN["hash"]:
        if not security.session_ok(request.cookies.get("ih_session"), security.CFG["lock_minutes"]):
            return JSONResponse({"message": "Locked", "locked": True}, status_code=401)
    resp = await call_next(request)
    h = resp.headers
    h.setdefault("Content-Security-Policy", CSP)
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "SAMEORIGIN")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Cache-Control", "no-store")
    return resp


@app.exception_handler(ApiError)
async def api_error(_, e: ApiError):
    return JSONResponse({"message": e.message, "errors": e.errors}, status_code=e.status)


def _int(v, default, lo, hi):
    try:
        return min(hi, max(lo, int(v)))
    except (TypeError, ValueError):
        return default


# ------------------------------------------------------------------ health / auth
@app.get("/api/health")
def health():
    return {"ok": True, "version": config.VERSION}


@app.get("/api/auth/status")
def auth_status(request: Request):
    enabled = bool(security.PIN["hash"])
    ok = (not enabled) or security.session_ok(request.cookies.get("ih_session"), security.CFG["lock_minutes"])
    return {"pin_enabled": enabled, "unlocked": ok, "lock_minutes": security.CFG["lock_minutes"]}


@app.post("/api/auth/login")
def auth_login(body: dict = Body(...)):
    if time.time() < security.FAILS["until"]:
        raise ApiError(429, f"Too many attempts. Wait {int(security.FAILS['until'] - time.time())}s.")
    if not security.PIN["hash"] or security.check_pin(str(body.get("pin", "")), security.PIN["hash"]):
        security.FAILS["count"] = 0
        resp = JSONResponse({"ok": True})
        resp.set_cookie("ih_session", security.new_session(), httponly=True, samesite="strict", path="/")
        return resp
    security.FAILS["count"] += 1
    if security.FAILS["count"] >= 5:
        security.FAILS.update(count=0, until=time.time() + 30)
    raise ApiError(401, "Incorrect PIN")


@app.post("/api/auth/lock")
def auth_lock(request: Request):
    security.SESSIONS.pop(request.cookies.get("ih_session") or "", None)
    return {"ok": True}


@app.post("/api/auth/set-pin")
def set_pin(request: Request, body: dict = Body(...)):
    new, cur = str(body.get("pin", "")), str(body.get("current_pin", ""))
    if security.PIN["hash"] and not security.check_pin(cur, security.PIN["hash"]):
        raise ApiError(403, "Current PIN is incorrect", {"current_pin": "Incorrect"})
    if new and len(new) < 4:
        raise ApiError(422, "PIN must be at least 4 characters", {"pin": "At least 4 characters"})
    with db.conn_ctx() as c:
        db.set_setting(c, "pin_hash", security.hash_pin(new) if new else "")
    _apply_security_cfg()
    resp = JSONResponse({"ok": True, "pin_enabled": bool(new)})
    if new:
        resp.set_cookie("ih_session", security.new_session(), httponly=True, samesite="strict", path="/")
    return resp


# ------------------------------------------------------------------ meta
@app.get("/api/meta")
def meta():
    return {"severities": db.SEVERITIES, "statuses": db.STATUSES, "version": config.VERSION,
            "fields": [{"key": k, "label": l} for k, l in db.FIELDS], "required": db.REQUIRED}


@app.get("/api/facets")
def facets():
    with db.conn_ctx() as c:
        def distinct(col):
            return [r[0] for r in c.execute(f"SELECT DISTINCT {col} FROM tickets WHERE {col}<>'' ORDER BY {col} COLLATE NOCASE")]
        inv = sorted({*distinct("primary_investigator"), *distinct("location_investigator")}, key=str.lower)
        tags = {}
        for r in c.execute("SELECT tags FROM tickets WHERE tags<>''"):
            for t in r[0].split(","):
                tags[t] = tags.get(t, 0) + 1
        return {"sources": distinct("alert_source"), "investigators": inv, "categories": distinct("category"),
                "users": distinct("user_name"), "locations": distinct("location"), "operating_systems": distinct("operating_system"),
                "tags": sorted(tags, key=str.lower),
                "incidents": [dict(r) for r in c.execute("SELECT id, incident_id FROM tickets ORDER BY incident_id COLLATE NOCASE")]}


# ------------------------------------------------------------------ tickets
@app.get("/api/tickets")
def tickets_list(q: str = "", severity: List[str] = Query([]), status: List[str] = Query([]), source: List[str] = Query([]),
                 investigator: List[str] = Query([]), category: List[str] = Query([]), user: List[str] = Query([]),
                 location: List[str] = Query([]), tags: List[str] = Query([]), date_from: str = "", date_to: str = "",
                 sort: str = "newest", page: int = 1, page_size: int = 25):
    f = dict(q=q, severity=severity, status=status, source=source, investigator=investigator, category=category, user=user,
             location=location, tags=tags, date_from=date_from, date_to=date_to, sort=sort, page=page, page_size=page_size)
    with db.conn_ctx() as c:
        return db.list_tickets(c, f)


@app.post("/api/tickets")
def ticket_create(body: dict = Body(...)):
    data, errs = db.validate_ticket(body, require_all=True)
    if errs:
        raise ApiError(422, "Please fix the highlighted fields", errs)
    cl = body.get("checklist") or []
    if not isinstance(cl, list):
        cl = []
    with db.conn_ctx() as c:
        tid = db.create_ticket(c, data, checklist=cl)
    return {"id": tid}


def _detail(c, tid):
    t = db.get_ticket(c, tid)
    t.pop("search_blob", None)
    t["checklist"] = [dict(r) for r in c.execute("SELECT id,text,done FROM checklist WHERE ticket_id=? ORDER BY position,id", (tid,))]
    t["related"] = [dict(r) for r in c.execute(
        "SELECT t.id,t.incident_id,t.alert_title,t.severity,t.status FROM related r JOIN tickets t "
        "ON t.id=CASE WHEN r.a_id=? THEN r.b_id ELSE r.a_id END WHERE r.a_id=? OR r.b_id=?", (tid, tid, tid))]
    t["artifact_count"] = c.execute("SELECT COUNT(*) FROM artifacts WHERE ticket_id=?", (tid,)).fetchone()[0]
    return t


@app.get("/api/tickets/{tid}")
def ticket_get(tid: int):
    with db.conn_ctx() as c:
        return _detail(c, tid)


@app.put("/api/tickets/{tid}")
def ticket_update(tid: int, body: dict = Body(...)):
    data, errs = db.validate_ticket(body, require_all=False)
    if errs:
        raise ApiError(422, "Please fix the highlighted fields", errs)
    with db.conn_ctx() as c:
        changed = db.update_ticket(c, tid, data)
        return {"changed": changed}


@app.delete("/api/tickets/{tid}")
def ticket_delete(tid: int):
    with db.conn_ctx() as c:
        folder = db.delete_ticket(c, tid)
    db.trash_folder(folder)  # artifacts are moved to artifacts/_trash, not destroyed
    return {"deleted": True}


@app.post("/api/tickets/{tid}/notes")
def ticket_note(tid: int, body: dict = Body(...)):
    text = str(body.get("text", "")).strip()
    if not text:
        raise ApiError(422, "Note is empty", {"text": "Required"})
    with db.conn_ctx() as c:
        db.add_note(c, tid, text[:20000])
    return {"ok": True}


@app.get("/api/tickets/{tid}/activity")
def ticket_activity(tid: int):
    with db.conn_ctx() as c:
        rows = c.execute("SELECT id,ts,action,details FROM ticket_activity WHERE ticket_id=? ORDER BY id DESC", (tid,)).fetchall()
    return [{"id": r["id"], "ts": r["ts"], "action": r["action"], "details": json.loads(r["details"] or "{}")} for r in rows]


# checklist
@app.post("/api/tickets/{tid}/checklist")
def checklist_add(tid: int, body: dict = Body(...)):
    text = str(body.get("text", "")).strip()[:500]
    if not text:
        raise ApiError(422, "Task text is required", {"text": "Required"})
    with db.conn_ctx() as c:
        t = db.get_ticket(c, tid)
        pos = c.execute("SELECT COALESCE(MAX(position),-1)+1 FROM checklist WHERE ticket_id=?", (tid,)).fetchone()[0]
        cur = c.execute("INSERT INTO checklist(ticket_id,text,position) VALUES(?,?,?)", (tid, text, pos))
        c.execute("UPDATE tickets SET updated_at=? WHERE id=?", (db.now(), tid))
        db.log(c, tid, t["incident_id"], "checklist_added", {"task": text})
        return {"id": cur.lastrowid}


@app.patch("/api/checklist/{cid}")
def checklist_patch(cid: int, body: dict = Body(...)):
    with db.conn_ctx() as c:
        r = c.execute("SELECT c.*, t.incident_id FROM checklist c JOIN tickets t ON t.id=c.ticket_id WHERE c.id=?", (cid,)).fetchone()
        if not r:
            raise ApiError(404, "Task not found")
        if "done" in body:
            done = 1 if body["done"] else 0
            c.execute("UPDATE checklist SET done=? WHERE id=?", (done, cid))
            db.log(c, r["ticket_id"], r["incident_id"], "checklist_done" if done else "checklist_reopened", {"task": r["text"]})
        if "text" in body and str(body["text"]).strip():
            c.execute("UPDATE checklist SET text=? WHERE id=?", (str(body["text"]).strip()[:500], cid))
        c.execute("UPDATE tickets SET updated_at=? WHERE id=?", (db.now(), r["ticket_id"]))
    return {"ok": True}


@app.delete("/api/checklist/{cid}")
def checklist_delete(cid: int):
    with db.conn_ctx() as c:
        r = c.execute("SELECT c.*, t.incident_id FROM checklist c JOIN tickets t ON t.id=c.ticket_id WHERE c.id=?", (cid,)).fetchone()
        if not r:
            raise ApiError(404, "Task not found")
        c.execute("DELETE FROM checklist WHERE id=?", (cid,))
        db.log(c, r["ticket_id"], r["incident_id"], "checklist_removed", {"task": r["text"]})
    return {"ok": True}


# related tickets
@app.post("/api/tickets/{tid}/related")
def related_add(tid: int, body: dict = Body(...)):
    with db.conn_ctx() as c:
        a = db.get_ticket(c, tid)
        other = c.execute("SELECT id, incident_id FROM tickets WHERE incident_id=?", (str(body.get("incident_id", "")).strip(),)).fetchone()
        if not other:
            raise ApiError(404, "No ticket with that Incident ID", {"incident_id": "Not found"})
        if other["id"] == tid:
            raise ApiError(422, "A ticket cannot be linked to itself", {"incident_id": "Pick a different ticket"})
        lo, hi = sorted((tid, other["id"]))
        c.execute("INSERT OR IGNORE INTO related(a_id,b_id) VALUES(?,?)", (lo, hi))
        db.log(c, tid, a["incident_id"], "related_linked", {"with": other["incident_id"]})
        db.log(c, other["id"], other["incident_id"], "related_linked", {"with": a["incident_id"]})
    return {"ok": True}


@app.delete("/api/tickets/{tid}/related/{other}")
def related_remove(tid: int, other: int):
    lo, hi = sorted((tid, other))
    with db.conn_ctx() as c:
        a, b = db.get_ticket(c, tid), db.get_ticket(c, other)
        c.execute("DELETE FROM related WHERE a_id=? AND b_id=?", (lo, hi))
        db.log(c, tid, a["incident_id"], "related_unlinked", {"with": b["incident_id"]})
        db.log(c, other, b["incident_id"], "related_unlinked", {"with": a["incident_id"]})
    return {"ok": True}


# ------------------------------------------------------------------ artifacts
def _kind(ext):
    return "image" if ext in IMAGE_EXT else "pdf" if ext == "pdf" else "text" if ext in TEXT_EXT else "other"


def _art_dict(r):
    ext = r["original_name"].rsplit(".", 1)[-1].lower() if "." in r["original_name"] else ""
    d = {k: r[k] for k in ("id", "ticket_id", "incident_id", "original_name", "title", "description", "tags", "mime", "size", "uploaded_at")}
    d.update(ext=ext, kind=_kind(ext))
    return d


@app.get("/api/artifacts")
def artifacts_list(ticket_id: int = 0, q: str = "", incident: str = ""):
    sql = "SELECT a.*, t.incident_id FROM artifacts a JOIN tickets t ON t.id=a.ticket_id WHERE 1=1"
    p = []
    if ticket_id:
        sql += " AND a.ticket_id=?"
        p.append(ticket_id)
    if incident:
        sql += " AND t.incident_id=? COLLATE NOCASE"
        p.append(incident)
    for term in q.lower().split():
        sql += " AND lower(a.title||' '||a.original_name||' '||a.description||' '||a.tags||' '||t.incident_id) LIKE ? ESCAPE '\\'"
        p.append("%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    with db.conn_ctx() as c:
        return [_art_dict(r) for r in c.execute(sql + " ORDER BY a.id DESC", p)]


@app.post("/api/artifacts")
def artifacts_upload(incident: str = Form(...), title: str = Form(""), description: str = Form(""), tags: str = Form(""),
                     files: List[UploadFile] = File(...)):
    with db.conn_ctx() as c:
        s = db.get_settings(c)
        t = c.execute("SELECT id, incident_id, folder FROM tickets WHERE incident_id=?", (incident.strip(),)).fetchone()
        if not t:
            raise ApiError(404, "No ticket with that Incident ID", {"incident": "Pick an existing ticket"})
        allowed = {e.strip().lower() for e in s["allowed_ext"].split(",") if e.strip()} - security.BLOCKED_EXT
        limit = _int(s["max_upload_mb"], 50, 1, 2048) * 1024 * 1024
        folder = security.safe_join(config.ART_DIR, t["folder"])
        folder.mkdir(parents=True, exist_ok=True)
        saved, rejected = [], []
        for f in files:
            name = security.safe_filename(f.filename or "file")
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext in security.BLOCKED_EXT or ext not in allowed:
                rejected.append({"name": f.filename, "reason": f"File type .{ext or '(none)'} is not allowed"})
                continue
            stem = name.rsplit(".", 1)[0]
            final, n = name, 1
            while (folder / final).exists():
                final, n = f"{stem}_{n}.{ext}", n + 1
            dest = security.safe_join(folder, final)
            part = dest.with_name(dest.name + ".part")
            size, head, h = 0, b"", __import__("hashlib").sha256()
            try:
                with open(part, "wb") as out:
                    while chunk := f.file.read(1 << 20):
                        if not head:
                            head = chunk[:16]
                        size += len(chunk)
                        if size > limit:
                            raise ValueError(f"File exceeds the {limit // (1024 * 1024)} MB limit")
                        h.update(chunk)
                        out.write(chunk)
                if size == 0:
                    raise ValueError("File is empty")
                if not security.magic_ok(ext, head):
                    raise ValueError("File contents do not match its extension")
                os.replace(part, dest)
            except ValueError as e:
                part.unlink(missing_ok=True)
                rejected.append({"name": f.filename, "reason": str(e)})
                continue
            except OSError as e:
                part.unlink(missing_ok=True)
                rejected.append({"name": f.filename, "reason": f"Could not save file: {e.strerror}"})
                continue
            mime = mimetypes.guess_type(final)[0] or "application/octet-stream"
            ttl = (title.strip() or f.filename or final)[:200]
            cur = c.execute("INSERT INTO artifacts(ticket_id,stored_name,original_name,title,description,tags,mime,size,sha256,uploaded_at) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?)", (t["id"], final, final, ttl, description.strip()[:5000],
                                                            db.clean_tags(tags), mime, size, h.hexdigest(), db.now()))
            db.log(c, t["id"], t["incident_id"], "artifact_uploaded", {"file": final, "size": size})
            saved.append(cur.lastrowid)
        if saved:
            c.execute("UPDATE tickets SET updated_at=? WHERE id=?", (db.now(), t["id"]))
    return {"saved": saved, "rejected": rejected}


def _art_row(c, aid):
    r = c.execute("SELECT a.*, t.incident_id, t.folder FROM artifacts a JOIN tickets t ON t.id=a.ticket_id WHERE a.id=?", (aid,)).fetchone()
    if not r:
        raise ApiError(404, "Artifact not found")
    return r


@app.get("/api/artifacts/{aid}/file")
def artifact_file(aid: int, download: int = 0):
    with db.conn_ctx() as c:
        r = _art_row(c, aid)
    try:
        path = security.safe_join(config.ART_DIR, r["folder"], r["stored_name"])
    except ValueError:
        raise ApiError(400, "Invalid path")
    if not path.is_file():
        raise ApiError(404, "File is missing from disk")
    ext = r["stored_name"].rsplit(".", 1)[-1].lower() if "." in r["stored_name"] else ""
    kind = _kind(ext)
    headers = {}
    if kind == "image":
        mime, headers["Content-Security-Policy"] = r["mime"], "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    elif kind == "pdf":
        mime = "application/pdf"
    elif kind == "text":
        mime, headers["Content-Security-Policy"] = "text/plain; charset=utf-8", "default-src 'none'; sandbox"
    else:
        mime = "application/octet-stream"
    inline = kind != "other" and not download
    return FileResponse(path, media_type=mime, filename=r["original_name"], headers=headers,
                        content_disposition_type="inline" if inline else "attachment")


@app.patch("/api/artifacts/{aid}")
def artifact_patch(aid: int, body: dict = Body(...)):
    with db.conn_ctx() as c:
        r = _art_row(c, aid)
        title = str(body.get("title", r["title"])).strip()[:200]
        desc = str(body.get("description", r["description"])).strip()[:5000]
        tags = db.clean_tags(body.get("tags", r["tags"]))
        c.execute("UPDATE artifacts SET title=?, description=?, tags=? WHERE id=?", (title, desc, tags, aid))
        db.log(c, r["ticket_id"], r["incident_id"], "artifact_updated", {"file": r["stored_name"]})
    return {"ok": True}


@app.delete("/api/artifacts/{aid}")
def artifact_delete(aid: int):
    with db.conn_ctx() as c:
        r = _art_row(c, aid)
        c.execute("DELETE FROM artifacts WHERE id=?", (aid,))
        db.log(c, r["ticket_id"], r["incident_id"], "artifact_deleted", {"file": r["stored_name"]})
        c.execute("UPDATE tickets SET updated_at=? WHERE id=?", (db.now(), r["ticket_id"]))
    try:
        src = security.safe_join(config.ART_DIR, r["folder"], r["stored_name"])
        if src.is_file():
            dst = config.TRASH_DIR / r["folder"]
            dst.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{r['stored_name']}"))
    except (ValueError, OSError):
        pass
    return {"deleted": True}


# ------------------------------------------------------------------ dashboard
@app.get("/api/dashboard")
def dashboard(rng: str = Query("all", alias="range"), date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to")):
    where, p, span = "1=1", [], None
    today = date.today()
    if rng in ("7", "30", "90"):
        span = int(rng)
        where += " AND substr(incident_datetime,1,10) >= ?"
        p.append((today - timedelta(days=span)).isoformat())
        date_from, date_to = p[0], today.isoformat()
    elif rng == "custom":
        try:
            d1 = date.fromisoformat(date_from) if date_from else None
            d2 = date.fromisoformat(date_to) if date_to else None
        except ValueError:
            raise ApiError(422, "Invalid date range")
        if d1:
            where += " AND substr(incident_datetime,1,10) >= ?"
            p.append(d1.isoformat())
        if d2:
            where += " AND substr(incident_datetime,1,10) <= ?"
            p.append(d2.isoformat())
        if d1 and d2:
            span = (d2 - d1).days
    with db.conn_ctx() as c:
        r = c.execute(f"""SELECT COUNT(*) total, COALESCE(SUM(status='Open'),0) open_, COALESCE(SUM(status='In Progress'),0) inprog,
            COALESCE(SUM(status IN ('Resolved','Closed')),0) resolved, COALESCE(SUM(severity='Critical'),0) crit,
            COALESCE(SUM(severity='High'),0) high, COALESCE(SUM(status='Under Review'),0) review FROM tickets WHERE {where}""", p).fetchone()
        cards = {"total": r["total"], "open": r["open_"], "in_progress": r["inprog"], "resolved": r["resolved"],
                 "critical": r["crit"], "high": r["high"], "under_review": r["review"]}
        sev = {x[0]: x[1] for x in c.execute(f"SELECT severity, COUNT(*) FROM tickets WHERE {where} GROUP BY severity", p)}
        st = {x[0]: x[1] for x in c.execute(f"SELECT status, COUNT(*) FROM tickets WHERE {where} GROUP BY status", p)}
        src = [{"label": x[0], "value": x[1]} for x in c.execute(
            f"SELECT alert_source, COUNT(*) n FROM tickets WHERE {where} GROUP BY alert_source ORDER BY n DESC LIMIT 8", p)]
        daily = span is not None and span <= 92
        expr = "substr(incident_datetime,1,10)" if daily else "substr(incident_datetime,1,7)"
        found = {x[0]: x[1] for x in c.execute(f"SELECT {expr} k, COUNT(*) FROM tickets WHERE {where} GROUP BY k ORDER BY k", p)}
        if daily and date_from and date_to:
            d, end, trend = date.fromisoformat(date_from), date.fromisoformat(date_to), []
            while d <= end:
                trend.append({"label": d.isoformat(), "value": found.get(d.isoformat(), 0)})
                d += timedelta(days=1)
        else:
            trend = [{"label": k, "value": v} for k, v in found.items()]
        months, y, m = [], today.year, today.month
        for _ in range(12):
            months.append(f"{y:04d}-{m:02d}")
            m -= 1
            if m == 0:
                y, m = y - 1, 12
        months.reverse()
        made = {x[0]: x[1] for x in c.execute("SELECT substr(created_at,1,7), COUNT(*) FROM tickets GROUP BY 1")}
        acts = {x[0]: x[1] for x in c.execute("SELECT substr(ts,1,7), COUNT(*) FROM ticket_activity GROUP BY 1")}
        monthly = [{"month": mm, "tickets": made.get(mm, 0), "activity": acts.get(mm, 0)} for mm in months]
        cols = "id, incident_id, alert_title, description, severity, status, created_at, updated_at"
        recent = {
            "created": [dict(x) for x in c.execute(f"SELECT {cols} FROM tickets ORDER BY created_at DESC, id DESC LIMIT 6")],
            "updated": [dict(x) for x in c.execute(f"SELECT {cols} FROM tickets WHERE updated_at>created_at ORDER BY updated_at DESC LIMIT 6")],
            "resolved": [dict(x) for x in c.execute(f"SELECT {cols} FROM tickets WHERE status IN ('Resolved','Closed') ORDER BY updated_at DESC LIMIT 6")],
        }
    return {"cards": cards, "severity": sev, "status": st, "sources": src, "trend": trend, "trend_unit": "day" if daily else "month",
            "monthly": monthly, "recent": recent}


# ------------------------------------------------------------------ notes & templates
@app.get("/api/notes")
def notes_list():
    with db.conn_ctx() as c:
        return [dict(r) for r in c.execute(
            "SELECT n.*, t.incident_id FROM notes n LEFT JOIN tickets t ON t.id=n.ticket_id ORDER BY n.updated_at DESC")]


@app.post("/api/notes")
def notes_create(body: dict = Body(...)):
    title, text = str(body.get("title", "")).strip()[:200], str(body.get("body", "")).strip()[:20000]
    if not title and not text:
        raise ApiError(422, "A note needs a title or some text")
    with db.conn_ctx() as c:
        cur = c.execute("INSERT INTO notes(title,body,created_at,updated_at) VALUES(?,?,?,?)", (title, text, db.now(), db.now()))
        return {"id": cur.lastrowid}


@app.put("/api/notes/{nid}")
def notes_update(nid: int, body: dict = Body(...)):
    with db.conn_ctx() as c:
        if not c.execute("SELECT 1 FROM notes WHERE id=?", (nid,)).fetchone():
            raise ApiError(404, "Note not found")
        c.execute("UPDATE notes SET title=?, body=?, updated_at=? WHERE id=?",
                  (str(body.get("title", "")).strip()[:200], str(body.get("body", "")).strip()[:20000], db.now(), nid))
    return {"ok": True}


@app.delete("/api/notes/{nid}")
def notes_delete(nid: int):
    with db.conn_ctx() as c:
        c.execute("DELETE FROM notes WHERE id=?", (nid,))
    return {"ok": True}


@app.post("/api/notes/{nid}/link")
def notes_link(nid: int, body: dict = Body(...)):
    with db.conn_ctx() as c:
        c.execute("UPDATE notes SET ticket_id=? WHERE id=?", (int(body.get("ticket_id")), nid))
    return {"ok": True}


def _tpl(r):
    return {"id": r["id"], "name": r["name"], **json.loads(r["data"] or "{}")}


def _tpl_data(body):
    name = str(body.get("name", "")).strip()[:80]
    if not name:
        raise ApiError(422, "Template name is required", {"name": "Required"})
    data = {k: str(body.get(k, "")).strip()[:20000] for k in ("category", "severity", "tags", "investigation_notes", "recommendations")}
    if data["severity"] and not db.normalize_severity(data["severity"]):
        data["severity"] = ""
    elif data["severity"]:
        data["severity"] = db.normalize_severity(data["severity"])
    cl = body.get("checklist") or []
    if isinstance(cl, str):
        cl = cl.splitlines()
    data["checklist"] = [str(x).strip()[:500] for x in cl if str(x).strip()][:50]
    return name, data


@app.get("/api/templates")
def templates_list():
    with db.conn_ctx() as c:
        return [_tpl(r) for r in c.execute("SELECT * FROM templates ORDER BY name COLLATE NOCASE")]


@app.post("/api/templates")
def templates_create(body: dict = Body(...)):
    name, data = _tpl_data(body)
    with db.conn_ctx() as c:
        if c.execute("SELECT 1 FROM templates WHERE name=? COLLATE NOCASE", (name,)).fetchone():
            raise ApiError(409, "A template with that name exists", {"name": "Already exists"})
        cur = c.execute("INSERT INTO templates(name,data) VALUES(?,?)", (name, json.dumps(data)))
        return {"id": cur.lastrowid}


@app.put("/api/templates/{tpl}")
def templates_update(tpl: int, body: dict = Body(...)):
    name, data = _tpl_data(body)
    with db.conn_ctx() as c:
        if c.execute("SELECT 1 FROM templates WHERE name=? COLLATE NOCASE AND id<>?", (name, tpl)).fetchone():
            raise ApiError(409, "A template with that name exists", {"name": "Already exists"})
        c.execute("UPDATE templates SET name=?, data=? WHERE id=?", (name, json.dumps(data), tpl))
    return {"ok": True}


@app.delete("/api/templates/{tpl}")
def templates_delete(tpl: int):
    with db.conn_ctx() as c:
        c.execute("DELETE FROM templates WHERE id=?", (tpl,))
    return {"ok": True}


# ------------------------------------------------------------------ export
def _tmp(suffix):
    config.ensure_dirs()
    return config.TMP_DIR / f"{secrets.token_hex(8)}{suffix}"


def _send(path, filename, media):
    return FileResponse(path, media_type=media, filename=filename, background=BackgroundTask(lambda: path.unlink(missing_ok=True)))


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@app.get("/api/export/excel")
def export_excel():
    p = _tmp(".xlsx")
    with db.conn_ctx() as c:
        excel_io.export_workbook(c, p)
    return _send(p, "IncidentHub_Incidents.xlsx", XLSX)


@app.get("/api/export/artifacts")
def export_artifacts():
    p = _tmp(".zip")
    with db.conn_ctx() as c:
        excel_io.export_artifacts_zip(c, p)
    return _send(p, "IncidentHub_Artifacts.zip", "application/zip")


@app.get("/api/export/package")
def export_package():
    x, a, pkg = _tmp(".xlsx"), _tmp(".zip"), _tmp(".zip")
    with db.conn_ctx() as c:
        excel_io.export_workbook(c, x)
        excel_io.export_artifacts_zip(c, a)
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_STORED) as z:
        z.write(x, "IncidentHub_Export/IncidentHub_Incidents.xlsx")
        z.write(a, "IncidentHub_Export/IncidentHub_Artifacts.zip")
    x.unlink(missing_ok=True)
    a.unlink(missing_ok=True)
    return _send(pkg, "IncidentHub_Export.zip", "application/zip")


# ------------------------------------------------------------------ import
def _import_path(token):
    info = IMPORTS.get(token or "")
    if not info or not info["path"].exists():
        raise ApiError(404, "Import session expired. Please choose the file again.")
    return info["path"]


def _analysis(path, sheet, header_row, mapping):
    with db.conn_ctx() as c:
        summary, records = excel_io.analyze(c, path, sheet, header_row, mapping)
    return summary, records


@app.post("/api/import/preview")
def import_preview(file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise ApiError(400, "Only .xlsx Excel files can be imported")
    token = secrets.token_hex(12)
    path = config.TMP_DIR / f"import_{token}.xlsx"
    size = 0
    with open(path, "wb") as out:
        while chunk := file.file.read(1 << 20):
            size += len(chunk)
            if size > 25 * 1024 * 1024:
                out.close()
                path.unlink(missing_ok=True)
                raise ApiError(400, "Import file is larger than 25 MB")
            out.write(chunk)
    if not zipfile.is_zipfile(path):
        path.unlink(missing_ok=True)
        raise ApiError(400, "This is not a valid .xlsx workbook")
    try:
        info = excel_io.inspect(path)
        summary, records = _analysis(path, info["sheet"], info["header_row"], info["mapping"])
    except Exception as e:
        path.unlink(missing_ok=True)
        raise ApiError(400, f"Could not read the workbook: {e}")
    IMPORTS[token] = {"path": path, "time": time.time()}
    return {"token": token, **info, "summary": summary, "rows": excel_io.preview_rows(records)}


@app.post("/api/import/analyze")
def import_analyze(body: dict = Body(...)):
    path = _import_path(body.get("token"))
    try:
        sheet = body.get("sheet")
        hr = body.get("header_row")
        info = excel_io.inspect(path, sheet, int(hr) if hr is not None else None)
        mapping = body.get("mapping") if body.get("mapping") is not None else info["mapping"]
        summary, records = _analysis(path, info["sheet"], info["header_row"], mapping)
    except ApiError:
        raise
    except Exception as e:
        raise ApiError(400, f"Could not analyze: {e}")
    return {**info, "mapping": summary["mapping"], "summary": summary, "rows": excel_io.preview_rows(records)}


@app.post("/api/import/commit")
def import_commit(body: dict = Body(...)):
    path = _import_path(body.get("token"))
    mode = body.get("mode", "skip")
    if mode not in ("skip", "update"):
        raise ApiError(422, "Choose how to handle duplicates")
    summary, records = _analysis(path, body.get("sheet"), int(body.get("header_row", 0)), body.get("mapping"))
    if summary["missing_columns"]:
        raise ApiError(422, "Map the required columns first: " + ", ".join(summary["missing_columns"]))
    if mode == "update" and summary["duplicates"] and not body.get("confirm_update"):
        raise ApiError(409, "Updating existing tickets needs confirmation", {"confirm_update": "required"})
    backup.create_backup("pre-import")  # safety net before bulk changes
    with db.conn_ctx() as c:
        result = excel_io.commit(c, records, mode)
    path.unlink(missing_ok=True)
    IMPORTS.pop(body.get("token"), None)
    return result


@app.delete("/api/import/{token}")
def import_cancel(token: str):
    info = IMPORTS.pop(token, None)
    if info:
        info["path"].unlink(missing_ok=True)
    return {"cancelled": True}


# ------------------------------------------------------------------ backups
@app.get("/api/backups")
def backups_list():
    return backup.list_backups()


@app.post("/api/backups")
def backups_create():
    return backup.create_backup("manual")


@app.get("/api/backups/{name}/download")
def backups_download(name: str):
    return FileResponse(backup.backup_path(name), media_type="application/zip", filename=name)


@app.post("/api/backups/restore")
def backups_restore(body: dict = Body(...)):
    if not body.get("confirm"):
        raise ApiError(409, "Restoring replaces all current data. Confirmation required.")
    result = backup.restore_backup(backup.backup_path(str(body.get("name", ""))))
    _apply_security_cfg()
    security.SESSIONS.clear()
    return result


@app.post("/api/backups/restore-upload")
def backups_restore_upload(file: UploadFile = File(...), confirm: str = Form("")):
    if confirm != "yes":
        raise ApiError(409, "Restoring replaces all current data. Confirmation required.")
    tmp = _tmp(".zip")
    try:
        with open(tmp, "wb") as out:
            shutil.copyfileobj(file.file, out)
        result = backup.restore_backup(tmp)
    finally:
        tmp.unlink(missing_ok=True)
    _apply_security_cfg()
    security.SESSIONS.clear()
    return result


# ------------------------------------------------------------------ settings & storage
def _dir_size(p):
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


@app.get("/api/settings")
def settings_get():
    with db.conn_ctx() as c:
        s = db.get_settings(c)
    s.pop("pin_hash", None)
    s.pop("templates_seeded", None)
    return s


@app.put("/api/settings")
def settings_put(body: dict = Body(...)):
    upd = {}
    if "theme" in body:
        if body["theme"] not in ("light", "dark", "system"):
            raise ApiError(422, "Invalid theme")
        upd["theme"] = body["theme"]
    for key, lo, hi in (("backup_keep", 3, 100), ("backup_interval_hours", 1, 720), ("max_upload_mb", 1, 2048), ("lock_minutes", 0, 1440)):
        if key in body:
            upd[key] = str(_int(body[key], int(db.DEFAULTS[key]), lo, hi))
    for key in ("backup_auto", "backup_include_artifacts"):
        if key in body:
            upd[key] = "1" if body[key] in (True, "1", 1, "true") else "0"
    if "extra_backup_dir" in body:
        d = str(body["extra_backup_dir"] or "").strip()
        if d:
            pth = os.path.abspath(os.path.expanduser(d))
            if pth.startswith(str(config.DB_DIR)):
                raise ApiError(422, "Choose a folder outside the database directory", {"extra_backup_dir": "Not allowed"})
            try:
                os.makedirs(pth, exist_ok=True)
            except OSError as e:
                raise ApiError(422, f"Cannot use that folder: {e.strerror}", {"extra_backup_dir": "Unusable folder"})
            d = pth
        upd["extra_backup_dir"] = d
    if "allowed_ext" in body:
        exts = sorted({re.sub(r"[^a-z0-9]", "", e.lower()) for e in str(body["allowed_ext"]).split(",")} - {""} - security.BLOCKED_EXT)
        upd["allowed_ext"] = ",".join(exts)
    with db.conn_ctx() as c:
        for k, v in upd.items():
            db.set_setting(c, k, v)
    _apply_security_cfg()
    return settings_get()


@app.get("/api/storage")
def storage():
    wal = [Path_ for Path_ in (config.DB_DIR.glob("incidents.db*"))]
    with db.conn_ctx() as c:
        counts = {"tickets": c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0],
                  "artifacts": c.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]}
    return {"data_dir": str(config.DATA_DIR), "database_path": str(config.DB_PATH), "artifacts_path": str(config.ART_DIR),
            "backups_path": str(config.BACKUP_DIR), "db_size": sum(p.stat().st_size for p in wal),
            "artifacts_size": _dir_size(config.ART_DIR), "backups_size": _dir_size(config.BACKUP_DIR),
            "version": config.VERSION, "encrypted": False, **counts}


app.mount("/", StaticFiles(directory=str(config.STATIC_DIR), html=True), name="static")
