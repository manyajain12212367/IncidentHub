"""Excel (.xlsx) export/import and artifact ZIP export."""
import re, zipfile
from collections import Counter
from datetime import datetime, date
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel

from . import config, db
from .db import FIELDS, FIELD_KEYS, LABELS, REQUIRED

WIDTHS = {"incident_id": 16, "incident_datetime": 18, "alert_source": 20, "description": 50, "severity": 13, "user_name": 18,
          "location": 18, "ip_address": 16, "remediation": 40, "final_verdict": 30, "primary_investigator": 20,
          "location_investigator": 22, "status": 14, "alert_title": 30, "hostname": 18, "asset_name": 18,
          "operating_system": 16, "mac_address": 18, "category": 18, "detection_rule": 24, "file_name": 22,
          "file_path": 30, "process_name": 20, "commands": 40, "hashes": 40, "investigation_notes": 55,
          "root_cause": 35, "recommendations": 35, "tags": 22}


def _clean(v):
    if isinstance(v, str):
        v = ILLEGAL_CHARACTERS_RE.sub("", v)
    return v


def _set(cell, v):
    cell.value = _clean(v)
    if isinstance(v, str) and v.startswith("="):  # never let ticket text become a formula
        cell.data_type = "s"


def _dt(s):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return s


def export_workbook(conn, path: Path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Incidents"
    headers = ["S.No."] + [l for _, l in FIELDS] + ["Created At", "Updated At"]
    ws.append(headers)
    hfill = PatternFill("solid", fgColor="7C6BE0")
    thin = Side(style="thin", color="DDD8F0")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = hfill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 30
    for r in conn.execute("SELECT * FROM tickets ORDER BY id"):
        row = [r["id"]] + [r[k] for k in FIELD_KEYS] + [r["created_at"], r["updated_at"]]
        ws.append([None] * len(row))
        i = ws.max_row
        for j, v in enumerate(row, start=1):
            c = ws.cell(i, j)
            key = headers[j - 1]
            if key in ("Date & Time", "Created At", "Updated At"):
                c.value = _dt(v)
                c.number_format = "yyyy-mm-dd hh:mm"
            else:
                _set(c, v)
            c.alignment = Alignment(vertical="top", wrap_text=True)
            c.border = Border(bottom=thin)
    widths = [8] + [WIDTHS[k] for k in FIELD_KEYS] + [18, 18]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions

    wa = wb.create_sheet("Artifacts Index")
    wa.append(["Incident ID", "File Name", "Title", "Description", "Tags", "Type", "Size (bytes)", "Uploaded At", "Path inside Artifacts ZIP"])
    for c in wa[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), hfill
    for a in conn.execute("SELECT a.*, t.incident_id, t.folder FROM artifacts a JOIN tickets t ON t.id=a.ticket_id ORDER BY t.id, a.id"):
        wa.append([_clean(x) for x in (a["incident_id"], a["original_name"], a["title"], a["description"], a["tags"],
                                       a["mime"], a["size"], a["uploaded_at"], f"{a['folder']}/{a['stored_name']}")])
    for i, w in enumerate([16, 30, 28, 40, 20, 20, 12, 20, 40], start=1):
        wa.column_dimensions[get_column_letter(i)].width = w
    wa.freeze_panes = "A2"
    wa.auto_filter.ref = wa.dimensions
    wb.save(path)


def export_artifacts_zip(conn, path: Path):
    n = 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for a in conn.execute("SELECT a.stored_name, t.folder FROM artifacts a JOIN tickets t ON t.id=a.ticket_id ORDER BY t.id, a.id"):
            try:
                src = (config.ART_DIR / a["folder"] / a["stored_name"]).resolve()
                if config.ART_DIR.resolve() in src.parents and src.is_file():
                    z.write(src, f"{a['folder']}/{a['stored_name']}")
                    n += 1
            except OSError:
                continue
        if n == 0:
            z.writestr("README.txt", "No artifacts have been uploaded yet.\n")
    return n


# ---------------------------------------------------------------- import
def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


SYN = {
    "incident_id": ["incidentid", "incident", "id", "ticketid", "incidentno", "incidentnumber", "ticketno", "ticketnumber"],
    "incident_datetime": ["datetime", "dateandtime", "dateandtimeofincident", "date", "timestamp", "incidentdate", "incidentdatetime", "time", "datetimeofincident"],
    "alert_source": ["alertsource", "source", "alertsrc", "detectionsource"],
    "severity": ["severity", "priority", "risk", "criticality"],
    "user_name": ["user", "username", "affecteduser", "account"],
    "ip_address": ["ipaddress", "ip", "ipaddr", "sourceip", "ips"],
    "final_verdict": ["finalverdict", "verdict", "conclusion", "finalconclusion"],
    "primary_investigator": ["primaryinvestigator", "investigator", "analyst", "assignedto", "assignee", "owner"],
    "location_investigator": ["locationbasedinvestigator", "locationinvestigator", "locationbasedanalyst"],
    "status": ["ticketstatus", "status", "state"],
    "category": ["incidentcategory", "category", "type", "incidenttype"],
    "commands": ["commandsexecuted", "commands", "commandexecuted", "command"],
    "hashes": ["hashes", "hash", "sha256", "md5", "filehash"],
    "alert_title": ["alerttitle", "title", "alertname", "name", "summary"],
    "hostname": ["hostname", "host", "computername", "devicename"],
    "tags": ["tags", "labels"],
}
SKIP_HEADERS = {"sno", "srno", "serialno", "serialnumber", "slno", "no", "createdat", "updatedat", "#"}


def _synonyms(field):
    return {_norm(LABELS[field])} | set(SYN.get(field, []))


def auto_map(headers: list) -> dict:
    mapping = {}
    for idx, h in enumerate(headers):
        n = _norm(h)
        if not n or n in SKIP_HEADERS:
            continue
        for field in FIELD_KEYS:
            if field not in mapping and n in _synonyms(field):
                mapping[field] = idx
                break
        else:
            # duplicate "Description" column in the original log -> Investigation Notes
            if n == "description" and "description" in mapping and "investigation_notes" not in mapping:
                mapping["investigation_notes"] = idx
    return mapping


def read_rows(path, sheet=None):
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        names = wb.sheetnames
        name = sheet if sheet in names else ("Incidents" if "Incidents" in names else names[0])
        rows = []
        for r in wb[name].iter_rows(values_only=True):
            rows.append(list(r))
            if len(rows) > 50000:
                break
        return rows, names, name
    finally:
        wb.close()


def detect_header_row(rows) -> int:
    best, best_i = 0, 0
    for i, r in enumerate(rows[:10]):
        score = len(auto_map([c for c in r]))
        if score > best:
            best, best_i = score, i
    return best_i if best >= 2 else 0


def inspect(path, sheet=None, header_row=None):
    rows, names, name = read_rows(path, sheet)
    if not rows:
        raise ValueError("The workbook is empty")
    hr = detect_header_row(rows) if header_row is None else header_row
    width = max((len(r) for r in rows[hr:hr + 50]), default=0)
    hdr = (rows[hr] + [None] * width)[:width]
    headers = [{"idx": i, "name": str(h).strip() if h is not None else f"(column {get_column_letter(i + 1)})"} for i, h in enumerate(hdr)]
    return {"sheets": names, "sheet": name, "header_row": hr, "headers": headers, "mapping": auto_map(hdr)}


def _cell(v, field):
    if v is None:
        return ""
    if field == "incident_datetime":
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            try:
                v = from_excel(v)
            except Exception:
                pass
    if isinstance(v, datetime):
        return v.isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def analyze(conn, path, sheet, header_row, mapping):
    rows, _, _ = read_rows(path, sheet)
    mapping = {k: int(v) for k, v in (mapping or {}).items() if k in FIELD_KEYS and v is not None and str(v) != ""}
    existing = {r["incident_id"].lower(): r["id"] for r in conn.execute("SELECT id, incident_id FROM tickets")}
    missing_cols = [LABELS[r] for r in REQUIRED if r not in mapping]
    seen, records, counts = {}, [], Counter()
    for i in range(header_row + 1, len(rows)):
        row = rows[i]
        rec = {f: _cell(row[ci], f) for f, ci in mapping.items() if ci < len(row)}
        if not any(rec.values()):
            continue
        clean, errs = db.validate_ticket(rec, require_all=True)
        status, existing_id = "new", None
        key = clean.get("incident_id", "").lower()
        if errs:
            status = "invalid"
        elif key in seen:
            status, errs = "invalid", {"incident_id": f"Duplicate Incident ID in this file (first on row {seen[key]})"}
        else:
            seen[key] = i + 1
            if key in existing:
                status, existing_id = "duplicate", existing[key]
        counts[status] += 1
        records.append({"row": i + 1, "status": status, "rec": clean, "errors": errs, "existing_id": existing_id})
    summary = {"total": len(records), "new": counts["new"], "duplicates": counts["duplicate"], "invalid": counts["invalid"],
               "missing_columns": missing_cols, "mapping": mapping}
    return summary, records


def preview_rows(records, limit=100):
    out = []
    for r in records:
        c = r["rec"]
        out.append({"row": r["row"], "status": r["status"], "errors": r["errors"], "incident_id": c.get("incident_id", ""),
                    "datetime": c.get("incident_datetime", ""), "source": c.get("alert_source", ""),
                    "severity": c.get("severity", ""), "description": (c.get("description", "") or "")[:120]})
    bad = [r for r in out if r["status"] != "new"]
    good = [r for r in out if r["status"] == "new"]
    return (bad + good)[:limit]


def commit(conn, records, mode):
    created = updated = skipped = invalid = 0
    for r in records:
        if r["status"] == "invalid":
            invalid += 1
        elif r["status"] == "new":
            db.create_ticket(conn, r["rec"], action="imported")
            created += 1
        elif mode == "update":
            if db.update_ticket(conn, r["existing_id"], r["rec"], skip_empty=True, action_prefix="import_"):
                updated += 1
            else:
                skipped += 1
        else:
            skipped += 1
    return {"created": created, "updated": updated, "skipped": skipped, "invalid": invalid}
