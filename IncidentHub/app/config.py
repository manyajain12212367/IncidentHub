"""Paths and constants. User data lives OUTSIDE the source tree."""
import os
from pathlib import Path

VERSION = "1.0.0"
HOST = "127.0.0.1"  # never 0.0.0.0
PORT = int(os.environ.get("INCIDENTHUB_PORT", "8765"))

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"

DATA_DIR = Path(os.environ.get("INCIDENTHUB_DATA") or (Path.home() / "IncidentHub_Data")).expanduser().resolve()
_SRC_ROOT = APP_DIR.parent
if DATA_DIR == _SRC_ROOT or _SRC_ROOT in DATA_DIR.parents:
    # Refuse to keep user data inside the source folder (it would leak when sharing the code)
    raise SystemExit(f"Data directory {DATA_DIR} must not be inside the application folder {_SRC_ROOT}.")

DB_DIR = DATA_DIR / "database"
DB_PATH = DB_DIR / "incidents.db"
ART_DIR = DATA_DIR / "artifacts"
TRASH_DIR = ART_DIR / "_trash"
BACKUP_DIR = DATA_DIR / "backups"
CONF_DIR = DATA_DIR / "configuration"
TMP_DIR = DATA_DIR / "tmp"


def ensure_dirs():
    for d in (DB_DIR, ART_DIR, TRASH_DIR, BACKUP_DIR, CONF_DIR, TMP_DIR):
        d.mkdir(parents=True, exist_ok=True)
