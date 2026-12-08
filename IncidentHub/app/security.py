"""Local security helpers: host checks, optional PIN, sessions, safe file names/paths."""
import hashlib, hmac, os, re, secrets, time, unicodedata
from pathlib import Path

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
SESSIONS: dict[str, float] = {}
PIN = {"hash": ""}
CFG = {"lock_minutes": 0}
FAILS = {"count": 0, "until": 0.0}

BLOCKED_EXT = {"exe", "dll", "bat", "cmd", "com", "scr", "msi", "ps1", "psm1", "vbs", "vbe", "js", "jse", "wsf", "hta",
               "jar", "sh", "py", "html", "htm", "svg", "xhtml", "lnk", "reg", "cpl", "dmg", "apk", "iso", "php", "pl"}
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def host_name(host: str) -> str:
    host = (host or "").strip().lower()
    return host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]


def hash_pin(pin: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 240_000)
    return f"{salt}${dk.hex()}"


def check_pin(pin: str, stored: str) -> bool:
    try:
        salt = stored.split("$")[0]
        return hmac.compare_digest(hash_pin(pin, salt), stored)
    except Exception:
        return False


def new_session() -> str:
    tok = secrets.token_urlsafe(32)
    SESSIONS[tok] = time.time()
    return tok


def session_ok(token: str | None, lock_minutes: int) -> bool:
    last = SESSIONS.get(token or "")
    if not last:
        return False
    if lock_minutes > 0 and time.time() - last > lock_minutes * 60:
        SESSIONS.pop(token, None)
        return False
    SESSIONS[token] = time.time()
    return True


def safe_filename(name: str) -> str:
    name = unicodedata.normalize("NFKC", os.path.basename((name or "").replace("\\", "/")))
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    stem = re.sub(r"[^\w\- ()]+", "_", stem).strip(" ._")[:100] or "file"
    if stem.upper() in RESERVED:
        stem = "_" + stem
    ext = re.sub(r"[^A-Za-z0-9]", "", ext).lower()[:10]
    return f"{stem}.{ext}" if ext else stem


def safe_join(root: Path, *parts: str) -> Path:
    root = root.resolve()
    p = root.joinpath(*parts).resolve()
    if p != root and root not in p.parents:
        raise ValueError("Path traversal blocked")
    return p


MAGIC = {
    "png": [b"\x89PNG\r\n\x1a\n"], "jpg": [b"\xff\xd8\xff"], "jpeg": [b"\xff\xd8\xff"], "gif": [b"GIF87a", b"GIF89a"],
    "pdf": [b"%PDF"], "zip": [b"PK"], "docx": [b"PK"], "xlsx": [b"PK"], "pptx": [b"PK"],
}


def magic_ok(ext: str, head: bytes) -> bool:
    if ext == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    sigs = MAGIC.get(ext)
    return True if not sigs else any(head.startswith(s) for s in sigs)
