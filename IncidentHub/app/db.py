"""SQLite persistence: schema, validation, ticket operations, search, audit log."""
import json, re, shutil, sqlite3
from contextlib import contextmanager
from datetime import datetime, date

from . import config

SEVERITIES = ["Critical", "High", "Medium", "Low", "Informational"]
STATUSES = ["Open", "In Progress", "Under Review", "Resolved", "Closed"]
SEV_ALIASES = {"info": "Informational", "informational": "Informational", "information": "Informational",
               "crit": "Critical", "med": "Medium", "hi": "High", "lo": "Low"}
REQUIRED = ["incident_id", "incident_datetime", "alert_source", "severity", "description"]

# Order matches the original Excel log first, then the additional fields.
FIELDS = [
    ("incident_id", "Incident ID"), ("incident_datetime", "Date & Time"), ("alert_source", "Alert Source"),
    ("description", "Description"), ("severity", "Severity"), ("user_name", "User"), ("location", "Location"),
    ("ip_address", "IP Address"), ("remediation", "Remediation"), ("final_verdict", "Final Verdict"),
    ("primary_investigator", "Primary Investigator"), ("location_investigator", "Location Based Investigator"),
    ("status", "Ticket Status"), ("alert_title", "Alert Title"), ("hostname", "Hostname"),
    ("asset_name", "Asset Name"), ("operating_system", "Operating System"), ("mac_address", "MAC Address"),
    ("category", "Incident Category"), ("detection_rule", "Detection Rule"), ("file_name", "File Name"),
    ("file_path", "File Path"), ("process_name", "Process Name"), ("commands", "Command(s) Executed"),
    ("hashes", "Hashes"), ("investigation_notes", "Investigation Notes"), ("root_cause", "Root Cause"),
    ("recommendations", "Recommendations"), ("tags", "Tags"),
]
FIELD_KEYS = [k for k, _ in FIELDS]
LABELS = dict(FIELDS)

_cols = []
for _k in FIELD_KEYS:
    if _k in ("incident_id",):
        _cols.append("incident_id TEXT NOT NULL UNIQUE COLLATE NOCASE")
    elif _k == "status":
        _cols.append("status TEXT NOT NULL DEFAULT 'Open'")
    elif _k in REQUIRED:
        _cols.append(f"{_k} TEXT NOT NULL")
    else:
        _cols.append(f"{_k} TEXT NOT NULL DEFAULT ''")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  folder TEXT NOT NULL UNIQUE COLLATE NOCASE,
  {", ".join(_cols)},
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, search_blob TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_t_sev ON tickets(severity);
CREATE INDEX IF NOT EXISTS ix_t_status ON tickets(status);
CREATE INDEX IF NOT EXISTS ix_t_dt ON tickets(incident_datetime);
CREATE INDEX IF NOT EXISTS ix_t_upd ON tickets(updated_at);
CREATE TABLE IF NOT EXISTS ticket_activity (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER NOT NULL, incident_id TEXT NOT NULL,
  ts TEXT NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{{}}'
);
CREATE INDEX IF NOT EXISTS ix_a_ticket ON ticket_activity(ticket_id);
CREATE TRIGGER IF NOT EXISTS activity_no_update BEFORE UPDATE ON ticket_activity
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS activity_no_delete BEFORE DELETE ON ticket_activity
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TABLE IF NOT EXISTS artifacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
  stored_name TEXT NOT NULL, original_name TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '', mime TEXT NOT NULL DEFAULT '',
  size INTEGER NOT NULL DEFAULT 0, sha256 TEXT NOT NULL DEFAULT '', uploaded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_art_ticket ON artifacts(ticket_id);
CREATE TABLE IF NOT EXISTS checklist (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
  text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS related (
  a_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
  b_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
  PRIMARY KEY (a_id, b_id), CHECK (a_id < b_id)
);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
  ticket_id INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS templates (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, data TEXT NOT NULL DEFAULT '{{}}'
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

DEFAULTS = {
    "theme": "light", "backup_auto": "1", "backup_keep": "10", "backup_interval_hours": "24",
    "backup_include_artifacts": "1", "extra_backup_dir": "", "max_upload_mb": "50", "lock_minutes": "0",
    "allowed_ext": "png,jpg,jpeg,webp,gif,pdf,txt,log,csv,json,xml,md,eml,msg,zip,7z,evtx,pcap,pcapng,har,docx,xlsx,"
                   "pptx,doc,xls,ppt,rtf,yaml,yml,ini,cfg,conf",
    "pin_hash": "",
}

SEED_TEMPLATES = [
    ("Malware Alert", {"category": "Malware", "severity": "High", "tags": "malware",
        "investigation_notes": "Detection summary:\nAffected host / user:\nFile or process observed:\nScan results:\nContainment status:",
        "checklist": ["Isolate host from the network", "Record file hash and sample details", "Run a full endpoint scan",
                      "Quarantine or remove malicious files", "Reset affected credentials if needed", "Confirm a clean rescan"]}),
    ("Phishing Alert", {"category": "Phishing", "severity": "Medium", "tags": "phishing",
        "investigation_notes": "Sender / reply-to:\nSubject:\nLinks or attachments:\nRecipients affected:\nDid anyone click or reply?",
        "checklist": ["Preserve original email and headers", "Check links and attachments in a safe environment",
                      "Block sender / domain", "Purge the message from mailboxes", "Notify affected users"]}),
    ("Suspicious Login", {"category": "Suspicious Login", "severity": "Medium", "tags": "authentication",
        "investigation_notes": "Account:\nSource IP / geolocation:\nTime of activity:\nExpected activity? (travel, VPN, etc.)\nMFA status:",
        "checklist": ["Confirm activity with the user", "Review sign-in history", "Reset password / revoke sessions if not legitimate",
                      "Verify MFA is enabled"]}),
    ("Endpoint Detection Alert", {"category": "Endpoint Alert", "severity": "Medium", "tags": "endpoint",
        "investigation_notes": "Detection name:\nProcess tree:\nCommand line:\nParent process / user:\nVerdict reasoning:",
        "checklist": ["Review the process tree", "Check the file reputation", "Look for the same activity on other hosts",
                      "Apply remediation or add exclusion with justification"]}),
    ("Vulnerability Finding", {"category": "VAPT Finding", "severity": "Medium", "tags": "vulnerability",
        "investigation_notes": "Affected asset / service:\nCVE / reference:\nExploitability:\nEvidence:",
        "recommendations": "Patch or reconfigure the affected component and re-test.",
        "checklist": ["Confirm the finding", "Assess impact and exposure", "Apply fix or mitigation", "Re-test to verify closure"]}),
]


class ApiError(Exception):
    def __init__(self, status: int, message: str, errors: dict | None = None):
        self.status, self.message, self.errors = status, message, errors or {}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def conn_ctx():
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA synchronous=FULL")
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def init_db(path=None):
    config.ensure_dirs()
    c = sqlite3.connect(path or config.DB_PATH)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    if not c.execute("SELECT 1 FROM templates LIMIT 1").fetchone() and not c.execute(
            "SELECT 1 FROM settings WHERE key='templates_seeded'").fetchone():
        for n, d in SEED_TEMPLATES:
            c.execute("INSERT INTO templates(name,data) VALUES(?,?)", (n, json.dumps(d)))
        c.execute("INSERT INTO settings(key,value) VALUES('templates_seeded','1')")
    c.commit()
    c.close()


# ---------- settings ----------
def get_settings(conn) -> dict:
    d = dict(DEFAULTS)
    for r in conn.execute("SELECT key,value FROM settings"):
        d[r["key"]] = r["value"]
    return d


def set_setting(conn, key, value):
    conn.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))


# ---------- validation ----------
def normalize_severity(v: str) -> str | None:
    s = (v or "").strip().lower()
    for sev in SEVERITIES:
        if sev.lower() == s:
            return sev
    return SEV_ALIASES.get(s)


def parse_dt(v) -> str | None:
    if isinstance(v, datetime):
        return v.isoformat(timespec="seconds")
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day).isoformat(timespec="seconds")
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "").replace(" ", "T", 1)).isoformat(timespec="seconds")
    except ValueError:
        pass
    for f in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y", "%d-%m-%Y",
              "%d.%m.%Y %H:%M", "%d.%m.%Y", "%d-%b-%Y %H:%M", "%d-%b-%Y", "%d %b %Y %H:%M", "%d %b %Y",
              "%d/%m/%y %H:%M", "%d/%m/%y", "%m/%d/%Y %I:%M %p", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(s, f).isoformat(timespec="seconds")
        except ValueError:
            continue
    return None


def clean_tags(v) -> str:
    items = v if isinstance(v, list) else re.split(r"[,;\n]", str(v or ""))
    seen, out = set(), []
    for t in items:
        t = re.sub(r"\s+", " ", str(t)).strip().strip("#")[:40]
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return ",".join(out[:30])


def validate_ticket(data: dict, require_all=True):
    out, errs = {}, {}
    for key in FIELD_KEYS:
        if key not in data:
            continue
        v = data[key]
        v = clean_tags(v) if key == "tags" else ("" if v is None else str(v).strip())
        if len(v) > (100 if key == "incident_id" else 20000):
            errs[key] = "Too long"
        out[key] = v
    iid = out.get("incident_id")
    if iid and not re.fullmatch(r"[\w .\-/#:]{1,100}", iid):
        errs["incident_id"] = "Use letters, numbers, spaces and . - _ / # : only"
    for r in REQUIRED:
        if (require_all and r not in out) or (r in out and not out[r]):
            errs[r] = "Required"
    if out.get("severity") and "severity" not in errs:
        sev = normalize_severity(out["severity"])
        if sev:
            out["severity"] = sev
        else:
            errs["severity"] = f"Must be one of: {', '.join(SEVERITIES)}"
    if out.get("incident_datetime") and "incident_datetime" not in errs:
        dt = parse_dt(out["incident_datetime"])
        if dt:
            out["incident_datetime"] = dt
        else:
            errs["incident_datetime"] = "Not a valid date/time"
    if "status" in out:
        if not out["status"]:
            out["status"] = "Open"
        else:
            m = next((s for s in STATUSES if s.lower() == out["status"].lower()), None)
            if m:
                out["status"] = m
            else:
                errs["status"] = f"Must be one of: {', '.join(STATUSES)}"
    return out, errs


def build_blob(rec: dict) -> str:
    return "\n".join(str(rec.get(k, "") or "") for k in FIELD_KEYS).lower()


# ---------- folders ----------
def sanitize_folder(incident_id: str) -> str:
    from .security import RESERVED
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", incident_id.strip()).strip("._") or "ticket"
    s = s[:80]
    return "_" + s if s.upper() in RESERVED else s


def unique_folder(conn, incident_id: str, exclude_id=None) -> str:
    base, cand, n = sanitize_folder(incident_id), None, 2
    cand = base
    while conn.execute("SELECT 1 FROM tickets WHERE folder=? COLLATE NOCASE AND id IS NOT ?", (cand, exclude_id)).fetchone():
        cand = f"{base}_{n}"
        n += 1
    return cand


# ---------- audit ----------
def log(conn, ticket_id, incident_id, action, details=None):
    conn.execute("INSERT INTO ticket_activity(ticket_id,incident_id,ts,action,details) VALUES (?,?,?,?,?)",
                 (ticket_id, incident_id, now(), action, json.dumps(details or {}, ensure_ascii=False)))


def _short(v, n=160):
    v = str(v or "")
    return v if len(v) <= n else v[: n - 1] + "…"


# ---------- tickets ----------
def get_ticket(conn, tid) -> dict:
    r = conn.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()
    if not r:
        raise ApiError(404, "Ticket not found")
    return dict(r)


def create_ticket(conn, data: dict, checklist=(), action="created") -> int:
    rec = {k: data.get(k, "") or "" for k in FIELD_KEYS}
    rec["status"] = rec["status"] or "Open"
    if conn.execute("SELECT 1 FROM tickets WHERE incident_id=?", (rec["incident_id"],)).fetchone():
        raise ApiError(409, "Incident ID already exists", {"incident_id": "This Incident ID already exists"})
    ts = now()
    cols = FIELD_KEYS + ["folder", "created_at", "updated_at", "search_blob"]
    vals = [rec[k] for k in FIELD_KEYS] + [unique_folder(conn, rec["incident_id"]), ts, ts, build_blob(rec)]
    cur = conn.execute(f"INSERT INTO tickets ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
    tid = cur.lastrowid
    for i, t in enumerate(checklist or []):
        t = str(t).strip()[:500]
        if t:
            conn.execute("INSERT INTO checklist(ticket_id,text,position) VALUES(?,?,?)", (tid, t, i))
    log(conn, tid, rec["incident_id"], action, {"severity": rec["severity"], "status": rec["status"]})
    return tid


def update_ticket(conn, tid, data: dict, skip_empty=False, action_prefix="") -> bool:
    old = get_ticket(conn, tid)
    changes = {}
    for k, v in data.items():
        if k not in FIELD_KEYS or (skip_empty and v == ""):
            continue
        if v != old[k]:
            changes[k] = (old[k], v)
    if not changes:
        return False
    if "incident_id" in changes:
        if conn.execute("SELECT 1 FROM tickets WHERE incident_id=? AND id<>?", (changes["incident_id"][1], tid)).fetchone():
            raise ApiError(409, "Incident ID already exists", {"incident_id": "This Incident ID already exists"})
    new = {**old, **{k: v[1] for k, v in changes.items()}}
    folder = old["folder"]
    if "incident_id" in changes:
        folder = unique_folder(conn, new["incident_id"], exclude_id=tid)
        src, dst = config.ART_DIR / old["folder"], config.ART_DIR / folder
        if folder != old["folder"] and src.exists():
            try:
                src.rename(dst)
            except OSError as e:
                raise ApiError(500, f"Could not rename artifact folder: {e}")
    sets = ", ".join(f"{k}=?" for k in changes)
    conn.execute(f"UPDATE tickets SET {sets}, folder=?, updated_at=?, search_blob=? WHERE id=?",
                 [v[1] for v in changes.values()] + [folder, now(), build_blob(new), tid])
    iid = new["incident_id"]
    special = {"status": "status_changed", "severity": "severity_changed", "remediation": "remediation_updated",
               "final_verdict": "verdict_updated"}
    others = {}
    for k, (o, n) in changes.items():
        if k in special:
            det = {"from": _short(o), "to": _short(n)}
            log(conn, tid, iid, action_prefix + special[k], det)
        else:
            others[LABELS[k]] = [_short(o, 80), _short(n, 80)]
    if others:
        log(conn, tid, iid, action_prefix + "updated", {"fields": others})
    return True


def add_note(conn, tid, text: str):
    t = get_ticket(conn, tid)
    stamp = now().replace("T", " ")[:16]
    notes = (t["investigation_notes"] + "\n\n" if t["investigation_notes"] else "") + f"[{stamp}] {text}"
    new = {**t, "investigation_notes": notes}
    conn.execute("UPDATE tickets SET investigation_notes=?, updated_at=?, search_blob=? WHERE id=?",
                 (notes, now(), build_blob(new), tid))
    log(conn, tid, t["incident_id"], "note_added", {"note": _short(text, 300)})


def delete_ticket(conn, tid) -> str:
    t = get_ticket(conn, tid)
    log(conn, tid, t["incident_id"], "deleted", {"severity": t["severity"], "title": _short(t["alert_title"] or t["description"], 100)})
    conn.execute("DELETE FROM tickets WHERE id=?", (tid,))
    return t["folder"]


def trash_folder(folder: str):
    src = config.ART_DIR / folder
    if src.exists():
        config.TRASH_DIR.mkdir(parents=True, exist_ok=True)
        dst = config.TRASH_DIR / f"{folder}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        shutil.move(str(src), str(dst))


# ---------- search & listing ----------
LIST_COLS = ("id, incident_id, incident_datetime, alert_source, alert_title, description, severity, status, user_name, "
             "location, ip_address, hostname, category, primary_investigator, location_investigator, tags, created_at, updated_at")
SORTS = {
    "newest": "incident_datetime DESC, id DESC", "oldest": "incident_datetime ASC, id ASC",
    "severity": "CASE severity WHEN 'Critical' THEN 5 WHEN 'High' THEN 4 WHEN 'Medium' THEN 3 WHEN 'Low' THEN 2 ELSE 1 END DESC, incident_datetime DESC",
    "updated": "updated_at DESC, id DESC", "incident_id": "incident_id COLLATE NOCASE ASC",
}


def _like(term: str) -> str:
    return "%" + term.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_tickets(conn, f: dict) -> dict:
    where, p = [], []
    for m in re.finditer(r'"([^"]+)"|(\S+)', f.get("q") or ""):
        where.append("search_blob LIKE ? ESCAPE '\\'")
        p.append(_like(m.group(1) or m.group(2)))

    def inlist(col, vals):
        vals = [v for v in (vals or []) if v]
        if vals:
            where.append(f"{col} COLLATE NOCASE IN ({','.join('?' * len(vals))})")
            p.extend(vals)

    for col, key in (("severity", "severity"), ("status", "status"), ("alert_source", "source"),
                     ("category", "category"), ("user_name", "user"), ("location", "location")):
        inlist(col, f.get(key))
    inv = [v for v in (f.get("investigator") or []) if v]
    if inv:
        ph = ",".join("?" * len(inv))
        where.append(f"(primary_investigator COLLATE NOCASE IN ({ph}) OR location_investigator COLLATE NOCASE IN ({ph}))")
        p.extend(inv + inv)
    for tag in [t for t in (f.get("tags") or []) if t]:
        where.append("(',' || lower(tags) || ',') LIKE ? ESCAPE '\\'")
        p.append(_like("," + tag.strip() + ","))
    if f.get("date_from"):
        where.append("substr(incident_datetime,1,10) >= ?")
        p.append(f["date_from"])
    if f.get("date_to"):
        where.append("substr(incident_datetime,1,10) <= ?")
        p.append(f["date_to"])
    sql_where = ("WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM tickets {sql_where}", p).fetchone()[0]
    size = min(200, max(1, int(f.get("page_size") or 25)))
    page = max(1, int(f.get("page") or 1))
    rows = conn.execute(f"SELECT {LIST_COLS} FROM tickets {sql_where} ORDER BY {SORTS.get(f.get('sort'), SORTS['newest'])} LIMIT ? OFFSET ?",
                        p + [size, (page - 1) * size]).fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "page": page, "page_size": size,
            "pages": max(1, -(-total // size))}
