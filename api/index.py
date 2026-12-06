import os

# Vercel's deployment filesystem is read-only outside /tmp.
os.environ.setdefault("XDG_CACHE_HOME", "/tmp")
os.environ.setdefault("HOME", "/tmp")

from app.main import app  # noqa: E402,F401
