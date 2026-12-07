"""Settings from a local .env file (never committed): KEY=value per line."""

import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load_env(path: Path = ENV_FILE) -> None:
    """Put .env values into os.environ; real environment variables win.

    Mit WR_NO_DOTENV=1 (setzen die Tests) wird die Datei gar nicht gelesen."""
    if os.environ.get("WR_NO_DOTENV") == "1":
        return
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
