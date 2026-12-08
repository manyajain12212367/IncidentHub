"""Start IncidentHub on 127.0.0.1 only and open the browser."""
import socket, sys, threading, webbrowser

from app import config


def main():
    url = f"http://127.0.0.1:{config.PORT}"
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", config.PORT)) == 0:
            print(f"IncidentHub is already running at {url}")
            if "--no-browser" not in sys.argv:
                webbrowser.open(url)
            return
    config.ensure_dirs()
    print(f"IncidentHub {config.VERSION}\n  Address : {url}  (this computer only)\n  Data    : {config.DATA_DIR}\n  Close this window to stop the app.")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    import uvicorn
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
