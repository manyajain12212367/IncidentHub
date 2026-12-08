import io, os, tempfile, zipfile, base64, sqlite3, shutil
DATA = tempfile.mkdtemp(prefix="ih_test_")
os.environ["INCIDENTHUB_DATA"] = DATA
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from app.main import app
from app import config

H = {"X-Requested-With": "IncidentHub"}
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


@pytest.fixture(scope="module")
def c():
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=H) as cl:
        yield cl


def mk(c, iid="INC-001", **kw):
    d = dict(incident_id=iid, incident_datetime="2026-03-04T10:15", alert_source="Defender", severity="High",
             description="Suspicious process on HP laptop", hostname="LAP-01", ip_address="10.1.2.3",
             commands="powershell -enc AAAA", tags="malware, endpoint")
    d.update(kw)
    return c.post("/api/tickets", json=d)


def test_crud_validation_activity(c):
    assert mk(c, severity="Bogus").status_code == 422
    r = c.post("/api/tickets", json={"incident_id": "X"}); assert r.status_code == 422
    assert {"alert_source", "severity", "description", "incident_datetime"} <= set(r.json()["errors"])
    r = mk(c); assert r.status_code == 200; tid = r.json()["id"]
    assert mk(c, iid="inc-001").status_code == 409  # case-insensitive duplicate
    assert c.put(f"/api/tickets/{tid}", json={"status": "In Progress", "severity": "Critical", "remediation": "Isolated", "root_cause": "x"}).json()["changed"]
    acts = [a["action"] for a in c.get(f"/api/tickets/{tid}/activity").json()]
    for a in ("created", "status_changed", "severity_changed", "remediation_updated", "updated"):
        assert a in acts
    assert c.get(f"/api/tickets/{tid}").json()["severity"] == "Critical"
    c.post(f"/api/tickets/{tid}/notes", json={"text": "checked EDR"})
    assert "checked EDR" in c.get(f"/api/tickets/{tid}").json()["investigation_notes"]


def test_search_and_filters(c):
    mk(c, "INC-002", description="Phishing mail", alert_source="Proofpoint", severity="Low", user_name="alice", hostname="MAIL-9",
       ip_address="192.168.50.7", location="Delhi", tags="phishing", commands="whoami /all")
    s = lambda q, **p: c.get("/api/tickets", params={"q": q, **p}).json()
    assert s("hp")["total"] == 1 and s("HP")["total"] == 1
    assert s("hewlett")["total"] == 0
    assert s("192.168.50.7")["total"] == 1 and s("10.1.2")["total"] == 1
    assert s("powershell -enc")["total"] == 1 and s('"powershell -enc"')["total"] == 1 and s("whoami")["total"] == 1
    assert s("mail-9")["total"] == 1
    assert s("100%")["total"] == 0 and s("_")["total"] == 0  # LIKE wildcards are escaped
    assert s("' OR 1=1 --")["total"] == 0
    assert c.get("/api/tickets", params={"severity": ["Low", "Critical"]}).json()["total"] == 2
    assert c.get("/api/tickets", params={"severity": "Low", "location": "delhi"}).json()["total"] == 1
    assert c.get("/api/tickets", params={"tags": "phishing"}).json()["total"] == 1
    assert c.get("/api/tickets", params={"date_from": "2026-03-05"}).json()["total"] == 0
    assert c.get("/api/tickets", params={"sort": "severity"}).json()["items"][0]["severity"] == "Critical"


def test_artifacts_security_and_zip(c):
    tid = c.get("/api/tickets", params={"q": "INC-001"}).json()["items"][0]["id"]
    r = c.post("/api/artifacts", data={"incident": "INC-001", "title": "shot", "tags": "ss"},
               files=[("files", ("../../evil name.png", PNG, "image/png")), ("files", ("run.exe", b"MZ", "x")),
                      ("files", ("fake.png", b"not an image", "image/png")), ("files", ("a.txt", b"log line", "text/plain"))]).json()
    assert len(r["saved"]) == 2 and len(r["rejected"]) == 2
    arts = c.get("/api/artifacts", params={"ticket_id": tid}).json()
    names = {a["original_name"] for a in arts}
    assert "evil name.png" in names and "a.txt" in names
    img = next(a for a in arts if a["kind"] == "image")
    f = c.get(f"/api/artifacts/{img['id']}/file"); assert f.status_code == 200 and f.content == PNG
    assert f.headers["x-content-type-options"] == "nosniff"
    assert os.path.isfile(os.path.join(DATA, "artifacts", "INC-001", "evil name.png"))
    assert c.post("/api/artifacts", data={"incident": "NOPE"}, files=[("files", ("a.txt", b"x", "text/plain"))]).status_code == 404
    # export
    x = c.get("/api/export/excel"); assert x.status_code == 200
    ws = load_workbook(io.BytesIO(x.content))["Incidents"]
    hdr = [cell.value for cell in ws[1]]
    assert hdr[:4] == ["S.No.", "Incident ID", "Date & Time", "Alert Source"] and ws.freeze_panes and ws.auto_filter.ref
    assert ws.max_row == 3
    z = zipfile.ZipFile(io.BytesIO(c.get("/api/export/artifacts").content))
    assert "INC-001/evil name.png" in z.namelist() and "INC-001/a.txt" in z.namelist()
    pkg = zipfile.ZipFile(io.BytesIO(c.get("/api/export/package").content))
    assert set(pkg.namelist()) == {"IncidentHub_Export/IncidentHub_Incidents.xlsx", "IncidentHub_Export/IncidentHub_Artifacts.zip"}


def test_formula_injection_neutralised(c):
    mk(c, "INC-F", description="=HYPERLINK(\"http://x\")")
    ws = load_workbook(io.BytesIO(c.get("/api/export/excel").content))["Incidents"]
    cell = next(r for r in ws.iter_rows(min_row=2) if r[1].value == "INC-F")[4]
    assert cell.data_type == "s"
    tid = c.get("/api/tickets", params={"q": "INC-F"}).json()["items"][0]["id"]
    assert c.delete(f"/api/tickets/{tid}").status_code == 200


def xlsx(rows, headers):
    wb = Workbook(); ws = wb.active; ws.append(headers)
    for r in rows: ws.append(r)
    b = io.BytesIO(); wb.save(b); return b.getvalue()


def test_import_flow(c):
    hdr = ["S.No.", "Incident ID", "Date & Time", "Alert Source", "Description", "Severity", "User", "Location", "IP Address",
           "Remediation", "Final Verdict", "Primary Investigator", "Location Based Investigator", "Description"]
    rows = [[1, "INC-001", "05/03/2026 11:00", "Defender", "dup of existing", "high", "bob", "Pune", "1.1.1.1", "Reimaged", "TP", "Ann", "Raj", "second desc"],
            [2, "INC-100", "06/03/2026 09:30", "SIEM", "brand new", "Informational", "", "", "", "", "", "", "", "notes here"],
            [3, "INC-101", "not a date", "SIEM", "bad date", "High"] + [""] * 8,
            [4, "INC-100", "06/03/2026", "SIEM", "dup in file", "Low"] + [""] * 8,
            [5, "", "06/03/2026", "SIEM", "no id", "Low"] + [""] * 8]
    assert c.post("/api/import/preview", files={"file": ("x.csv", b"a,b", "text/csv")}).status_code == 400
    assert c.post("/api/import/preview", files={"file": ("x.xlsx", b"junk", "application/octet-stream")}).status_code == 400
    p = c.post("/api/import/preview", files={"file": ("log.xlsx", xlsx(rows, hdr), "application/octet-stream")}).json()
    s = p["summary"]
    assert (s["total"], s["new"], s["duplicates"], s["invalid"]) == (5, 1, 1, 3), s
    assert p["mapping"]["investigation_notes"] == 13 and p["mapping"]["description"] == 4
    tok = p["token"]
    assert c.post("/api/import/commit", json={"token": tok, "mode": "update", "sheet": p["sheet"], "header_row": p["header_row"], "mapping": p["mapping"]}).status_code == 409
    r = c.post("/api/import/commit", json={"token": tok, "mode": "update", "confirm_update": True, "sheet": p["sheet"], "header_row": p["header_row"], "mapping": p["mapping"]}).json()
    assert r == {"created": 1, "updated": 1, "skipped": 0, "invalid": 3}, r
    t = c.get("/api/tickets", params={"q": "INC-001"}).json()["items"][0]
    full = c.get(f"/api/tickets/{t['id']}").json()
    assert full["location"] == "Pune" and full["commands"] == "powershell -enc AAAA"  # untouched fields preserved
    assert c.get("/api/tickets", params={"q": "INC-100"}).json()["total"] == 1
    # skip mode + cancel
    p2 = c.post("/api/import/preview", files={"file": ("log.xlsx", xlsx(rows[:1], hdr), "x")}).json()
    r = c.post("/api/import/commit", json={"token": p2["token"], "mode": "skip", "sheet": p2["sheet"], "header_row": p2["header_row"], "mapping": p2["mapping"]}).json()
    assert r["skipped"] == 1 and r["created"] == 0
    p3 = c.post("/api/import/preview", files={"file": ("log.xlsx", xlsx(rows[:1], hdr), "x")}).json()
    assert c.delete(f"/api/import/{p3['token']}").json()["cancelled"]


def test_checklist_related_notes_templates_dashboard(c):
    a = c.get("/api/tickets", params={"q": "INC-001"}).json()["items"][0]["id"]
    b = c.get("/api/tickets", params={"q": "INC-002"}).json()["items"][0]["id"]
    cid = c.post(f"/api/tickets/{a}/checklist", json={"text": "Isolate"}).json()["id"]
    c.patch(f"/api/checklist/{cid}", json={"done": True})
    assert c.get(f"/api/tickets/{a}").json()["checklist"][0]["done"] == 1
    assert c.post(f"/api/tickets/{a}/related", json={"incident_id": "INC-002"}).status_code == 200
    assert c.get(f"/api/tickets/{b}").json()["related"][0]["incident_id"] == "INC-001"
    assert c.post(f"/api/tickets/{a}/related", json={"incident_id": "INC-001"}).status_code == 422
    n = c.post("/api/notes", json={"title": "idea", "body": "look at host"}).json()["id"]
    assert c.get("/api/notes").json()[0]["id"] == n
    assert len(c.get("/api/templates").json()) == 5
    d = c.get("/api/dashboard").json()
    assert d["cards"]["total"] >= 3 and d["cards"]["high"] >= 1 and len(d["monthly"]) == 12
    assert c.get("/api/dashboard", params={"range": "7"}).json()["cards"]["total"] == 0
    assert c.get("/api/dashboard", params={"range": "custom", "from": "2026-03-01", "to": "2026-03-31"}).json()["cards"]["total"] >= 3


def test_audit_log_append_only(c):
    con = sqlite3.connect(config.DB_PATH)
    for sql in ("UPDATE ticket_activity SET action='x'", "DELETE FROM ticket_activity"):
        with pytest.raises(sqlite3.DatabaseError):
            con.execute(sql)
    con.close()


def test_delete_ticket_keeps_history_and_artifacts_in_trash(c):
    mk(c, "INC-DEL")
    tid = c.get("/api/tickets", params={"q": "INC-DEL"}).json()["items"][0]["id"]
    c.post("/api/artifacts", data={"incident": "INC-DEL"}, files=[("files", ("n.txt", b"keep me", "text/plain"))])
    assert c.delete(f"/api/tickets/{tid}").status_code == 200
    assert c.get(f"/api/tickets/{tid}").status_code == 404
    assert [a["action"] for a in c.get(f"/api/tickets/{tid}/activity").json()][0] == "deleted"
    assert any(p.name.startswith("INC-DEL_") for p in (config.ART_DIR / "_trash").iterdir())


def test_backup_restore_roundtrip_and_persistence(c):
    b = c.post("/api/backups").json(); assert b["name"].endswith("_manual.zip")
    before = c.get("/api/tickets").json()["total"]
    mk(c, "INC-AFTER")
    assert c.post("/api/backups/restore", json={"name": b["name"]}).status_code == 409  # needs confirm
    r = c.post("/api/backups/restore", json={"name": b["name"], "confirm": True}).json(); assert r["restored"]
    assert c.get("/api/tickets").json()["total"] == before
    assert c.get("/api/tickets", params={"q": "INC-AFTER"}).json()["total"] == 0
    assert any(x["name"] == r["safety_backup"] for x in c.get("/api/backups").json())
    assert c.get("/api/backups/..%2Fx/download").status_code in (400, 404)
    # data survives a fresh process / app restart (new connection to the same files)
    con = sqlite3.connect(config.DB_PATH); assert con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == before; con.close()
    st = c.get("/api/storage").json(); assert st["data_dir"] == DATA and st["tickets"] == before


def test_host_csrf_and_pin(c):
    assert c.get("/api/health", headers={"Host": "evil.example.com"}).status_code == 403
    bad = TestClient(app, base_url="http://127.0.0.1:8765")
    assert bad.post("/api/notes", json={"title": "x"}).status_code == 403          # no custom header
    assert c.post("/api/notes", json={"title": "x"}, headers={"Origin": "http://evil.com"}).status_code == 403
    assert c.post("/api/auth/set-pin", json={"pin": "12"}).status_code == 422
    assert c.post("/api/auth/set-pin", json={"pin": "1234"}).status_code == 200
    anon = TestClient(app, base_url="http://127.0.0.1:8765", headers=H)
    assert anon.get("/api/tickets").status_code == 401
    assert anon.post("/api/auth/login", json={"pin": "0000"}).status_code == 401
    assert anon.post("/api/auth/login", json={"pin": "1234"}).status_code == 200
    assert anon.get("/api/tickets").status_code == 200
    assert c.post("/api/auth/lock").status_code == 200 and c.get("/api/tickets").status_code == 401
    assert c.post("/api/auth/login", json={"pin": "1234"}).status_code == 200
    assert c.post("/api/auth/set-pin", json={"pin": "", "current_pin": "nope"}).status_code == 403
    assert c.post("/api/auth/set-pin", json={"pin": "", "current_pin": "1234"}).status_code == 200
    assert c.get("/api/tickets").status_code == 200


def test_settings(c):
    assert c.put("/api/settings", json={"theme": "dark", "backup_keep": 5}).json()["theme"] == "dark"
    assert c.put("/api/settings", json={"theme": "neon"}).status_code == 422
    assert "exe" not in c.put("/api/settings", json={"allowed_ext": "png,exe,PDF"}).json()["allowed_ext"]
    assert "pin_hash" not in c.get("/api/settings").json()
