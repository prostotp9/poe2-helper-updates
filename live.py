"""Свежие данные поверх встроенных: data/live/<файл>. Берутся, только пока встроенный файл тот же, под который их собрали."""
import hashlib, json, os
HERE = os.path.dirname(os.path.abspath(__file__)); DIR = os.path.join(HERE, "data", "live")


def stamp(name):
    try:
        with open(os.path.join(HERE, name), "rb") as f: return hashlib.md5(f.read()).hexdigest()
    except OSError: return ""


def load(name):
    try:
        with open(os.path.join(DIR, name), encoding="utf8") as f: d = json.load(f)
        if d.pop("base", None) == stamp(name): return d
    except (OSError, ValueError, AttributeError): pass
    with open(os.path.join(HERE, name), encoding="utf8") as f: return json.load(f)


def save(name, d):
    os.makedirs(DIR, exist_ok=True); p = os.path.join(DIR, name)
    with open(p + ".tmp", "w", encoding="utf8") as f: json.dump({**d, "base": stamp(name)}, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(p + ".tmp", p)
