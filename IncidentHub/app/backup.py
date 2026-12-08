"""Local backups (database snapshot + artifacts) with retention and safe restore."""
import json, os, re, shutil, sqlite3, threading, zipfile
from datetime import datetime
from pathlib import Path

from . import config, db

RESTORE_LOCK = threading.Lock()
NAME_RE = re.compile(r"^IncidentHub_Backup_\d{8}_\d{6}(_\d+)?_[a-z\-]+\.zip$")


def _settings():
    with db.conn_ctx() as c:
        return db.get_settings(c)


def _extra_dir(s):
    d = (s.get("extra_backup_dir") or "").strip()
    return Path(d) if d else None


def create_backup(reason="manual") -> dict:
    s = _settings()
    include_art = s["backup_include_artifacts"] == "1"
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    reason = re.sub(r"[^a-z\-]", "", reason.lower()) or "manual"
    name, n = f"IncidentHub_Backup_{ts}_{reason}.zip", 1
    while (config.BACKUP_DIR / name).exists():
        n += 1
        name = f"IncidentHub_Backup_{ts}_{n}_{reason}.zip"
    config.ensure_dirs()
    snap = config.TMP_DIR / f"snap_{ts}_{os.getpid()}.db"
    src = sqlite3.connect(config.DB_PATH)
    dst = sqlite3.connect(snap)
    try:
        src.backup(dst)  # consistent snapshot even while the app is running
    finally:
        dst.close()
        src.close()
    part = config.BACKUP_DIR / (name + ".part")
    files = 0
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps({"app": "IncidentHub", "version": config.VERSION,
                                                    "created": db.now(), "reason": reason, "includes_artifacts": include_art}))
            z.write(snap, "database/incidents.db")
            if include_art:
                for p in config.ART_DIR.rglob("*"):
                    rel = p.relative_to(config.ART_DIR)
                    if p.is_file() and rel.parts[0] != "_trash":
                        z.write(p, "artifacts/" + rel.as_posix())
                        files += 1
        os.replace(part, config.BACKUP_DIR / name)
    finally:
        snap.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
    extra = _extra_dir(s)
    copied = False
    if extra:
        try:
            extra.mkdir(parents=True, exist_ok=True)
            shutil.copy2(config.BACKUP_DIR / name, extra / name)
            copied = True
        except OSError:
            pass
    prune(int(s["backup_keep"]))
    p = config.BACKUP_DIR / name
    return {"name": name, "size": p.stat().st_size, "artifact_files": files, "copied_to_extra": copied}


def _list_dir(d: Path):
    return sorted([p for p in d.glob("IncidentHub_Backup_*.zip") if NAME_RE.match(p.name)], key=lambda p: p.name, reverse=True)


def prune(keep: int):
    keep = max(3, keep)  # always retain several generations; never delete the only backup
    s = _settings()
    for d in filter(None, (config.BACKUP_DIR, _extra_dir(s))):
        try:
            for p in _list_dir(d)[keep:]:
                p.unlink(missing_ok=True)
        except OSError:
            pass


def list_backups():
    out = []
    for p in _list_dir(config.BACKUP_DIR):
        st = p.stat()
        reason = p.stem.rsplit("_", 1)[-1]
        out.append({"name": p.name, "size": st.st_size, "created": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                    "reason": reason})
    return out


def backup_path(name: str) -> Path:
    if not NAME_RE.match(name or ""):
        raise db.ApiError(400, "Invalid backup name")
    p = config.BACKUP_DIR / name
    if not p.is_file():
        raise db.ApiError(404, "Backup not found")
    return p


def auto_backup_due() -> bool:
    s = _settings()
    if s["backup_auto"] != "1":
        return False
    autos = [p for p in _list_dir(config.BACKUP_DIR) if p.stem.endswith("_auto")]
    if not autos:
        return True
    age_h = (datetime.now().timestamp() - autos[0].stat().st_mtime) / 3600
    return age_h >= max(1, int(s["backup_interval_hours"]))


def restore_backup(zip_path: Path) -> dict:
    if not zipfile.is_zipfile(zip_path):
        raise db.ApiError(400, "Not a valid backup file")
    with RESTORE_LOCK:
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()
            for n in names:
                parts = Path(n).parts
                if n.startswith(("/", "\\")) or ".." in parts or (parts and ":" in parts[0]):
                    raise db.ApiError(400, "Backup contains unsafe paths")
            if "database/incidents.db" not in names:
                raise db.ApiError(400, "Backup does not contain a database")
            manifest = {}
            if "manifest.json" in names:
                try:
                    manifest = json.loads(z.read("manifest.json"))
                except Exception:
                    pass
            stage = config.TMP_DIR / f"restore_{os.getpid()}"
            shutil.rmtree(stage, ignore_errors=True)
            stage.mkdir(parents=True)
            try:
                new_db = stage / "incidents.db"
                with z.open("database/incidents.db") as src, open(new_db, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                chk = sqlite3.connect(new_db)
                try:
                    ok = chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    has = chk.execute("SELECT 1 FROM sqlite_master WHERE name='tickets'").fetchone()
                finally:
                    chk.close()
                if not ok or not has:
                    raise db.ApiError(400, "Backup database failed integrity check")
                has_art = any(n.startswith("artifacts/") for n in names) or manifest.get("includes_artifacts")
                new_art = stage / "artifacts"
                if has_art:
                    new_art.mkdir()
                    for info in z.infolist():
                        if info.filename.startswith("artifacts/") and not info.is_dir():
                            target = (stage / info.filename).resolve()
                            if stage.resolve() not in target.parents:
                                raise db.ApiError(400, "Backup contains unsafe paths")
                            target.parent.mkdir(parents=True, exist_ok=True)
                            with z.open(info) as s_, open(target, "wb") as d_:
                                shutil.copyfileobj(s_, d_)
                safety = create_backup("pre-restore")  # always keep the current state recoverable
                for suffix in ("-wal", "-shm"):
                    Path(str(config.DB_PATH) + suffix).unlink(missing_ok=True)
                os.replace(new_db, config.DB_PATH)
                db.init_db()  # apply any newer schema objects
                if has_art:
                    trash = config.ART_DIR / "_trash"
                    old = config.DATA_DIR / f"artifacts_old_{os.getpid()}"
                    shutil.rmtree(old, ignore_errors=True)
                    config.ART_DIR.rename(old)
                    new_art.rename(config.ART_DIR)
                    (config.ART_DIR / "_trash").mkdir(exist_ok=True)
                    if (old / "_trash").exists():
                        for item in (old / "_trash").iterdir():
                            shutil.move(str(item), str(config.ART_DIR / "_trash" / item.name))
                    shutil.rmtree(old, ignore_errors=True)
            finally:
                shutil.rmtree(stage, ignore_errors=True)
    return {"restored": True, "safety_backup": safety["name"], "artifacts_restored": bool(has_art)}


def start_auto_thread(stop: threading.Event):
    def loop():
        if stop.wait(5):
            return
        while True:
            try:
                if auto_backup_due():
                    create_backup("auto")
            except Exception:
                pass
            if stop.wait(1800):
                return
    t = threading.Thread(target=loop, daemon=True, name="auto-backup")
    t.start()
    return t
