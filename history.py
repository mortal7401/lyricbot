"""Per-user history of finished reels (persisted in data/history.json)."""
import json, os, threading, time, uuid

DATA = os.getenv("DATA_DIR", "data")
FILE = os.path.join(DATA, "history.json")
_lock = threading.Lock()


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(d):
    os.makedirs(DATA, exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, FILE)


def add(uid, entry):
    with _lock:
        d = _load()
        entry = dict(entry, id=uuid.uuid4().hex[:8], ts=time.time())
        lst = d.setdefault(str(uid), [])
        lst.append(entry)
        d[str(uid)] = lst[-50:]
        _save(d)
        return entry["id"]


def recent(uid, n=8):
    with _lock:
        return list(reversed(_load().get(str(uid), [])))[:n]


def get(uid, hid):
    with _lock:
        for e in _load().get(str(uid), []):
            if e["id"] == hid:
                return e
    return None


def stats():
    with _lock:
        d = _load()
        return len(d), sum(len(v) for v in d.values())
