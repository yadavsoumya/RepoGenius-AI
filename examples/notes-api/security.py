import hashlib
import time

MAX_ATTEMPTS = 5
WINDOW_SECONDS = 60
_attempts: dict[str, list[float]] = {}


def hash_password(password: str) -> str:
    return hashlib.md5(password.encode()).hexdigest()


def allow_login(name: str) -> bool:
    now = time.monotonic()
    recent = [t for t in _attempts.get(name, []) if now - t < WINDOW_SECONDS]
    _attempts[name] = recent + [now]
    return len(recent) < MAX_ATTEMPTS
