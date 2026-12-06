"""WortRadar starten:  python -m web [--port 8000] [--local-only]

Zeigt auch die Adresse fürs iPhone im gleichen WLAN (wie früher SONGS2ANKI)."""

import argparse
import socket

import uvicorn


def lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))  # no packet is sent; just picks the LAN interface
            return s.getsockname()[0]
    except OSError:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(prog="wortradar")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--local-only", action="store_true", help="nur auf diesem Mac erreichbar (kein WLAN-Zugriff)")
    args = parser.parse_args()
    host = "127.0.0.1" if args.local_only else "0.0.0.0"
    print(f"\n  WortRadar läuft:  http://localhost:{args.port}")
    ip = lan_ip()
    if ip and not args.local_only:
        print(f"  Am iPhone (gleiches WLAN):  http://{ip}:{args.port}\n")
    uvicorn.run("web.main:app", host=host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
