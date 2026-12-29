"""Свежие данные поверх встроенных: data/live/<файл>. Берутся, только пока встроенный файл тот же, под который их собрали."""
import hashlib, json, os, re
HERE = os.path.dirname(os.path.abspath(__file__)); DIR = os.path.join(HERE, "data", "live")


def read(path, kind=dict):
    """Свой файл помощника или пустое значение того же вида: битый файл или не тот вид не должны мешать запуску."""
    try:
        with open(path, encoding="utf8") as f: d = json.load(f)
    except (OSError, ValueError, TypeError, RecursionError): return kind()
    return d if isinstance(d, kind) else kind()


def even(d): return {" ".join(k.replace("\u00a0", " ").split()): v for k, v in d.items()}      # в именах игры встречаются неразрывные и лишние пробелы


ALIEN = ("Item Class:", "Gegenstandsklasse:", "Classe d'objet:", "Clase de objeto:", "Classe do Item:", "아이템 종류:", "物品種類:", "アイテムクラス:")
def item(t):
    """Текст вещи из игры в ровном виде или "", если это не вещь. Вещь, которую персонаж не может надеть, игра начинает со строки
    «Вы не можете использовать этот предмет…» и черты: без них имя и основа снова на своих местах."""
    t = (t or "")[:20000].strip().replace("\r", "")
    if not t.startswith("Класс предмета:"): return ""
    t = re.sub(r"\nВы не можете использовать этот предмет[^\n]*\n(?:-{8}\n)?", "\n", t, count=1)
    t = re.sub(r"[ \t]+— Неизменяемое значение", "", t.replace("\u00a0", " ")); t = re.sub(r" {2,}", " ", t)
    return re.sub(r"(?<![\d.,])(\d{1,3}),(\d{3})(?![\d.,])", r"\1\2", t)           # 1,234 — это тысяча, а не дробь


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
