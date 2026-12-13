"""Сборки из файлов .build: это официальный формат планировщика игры. Помощник читает их сам и замечает, когда файл обновился.
Откуда: папка планировщика (Documents/My Games/Path of Exile 2/BuildPlanner), загрузки браузера, путь из журнала игры.
Сайты помощник не опрашивает: файл скачивает игрок, а сборки по подписке обновляет сама игра."""
import json, os, re, shutil
import live, paths
import treeview as tv
from build import ASC, BUILDS, keys, plan
HERE = os.path.dirname(os.path.abspath(__file__))
PLANNER = os.path.join(paths.GAME, "BuildPlanner")
OURS = os.path.join(HERE, "planner")
GEMS = live.load("gems_ru.json")
# номер восхождения в файле: как его зовёт игра
NAMES = {"Warrior": ("Титан", "Вестник войны", "Кузнец Китавы"), "Ranger": ("Снайпер", "", "Следопыт"), "Huntress": ("Амазонка", "Ходящая среди духов", "Ритуалист"), "Witch": ("Инферналист", "Маг крови", "Лич"),
 "Sorceress": ("Ткач бурь", "Хрономант", "Ученица Варашты"), "Mercenary": ("Тактик", "Охотник на ведьм", "Легионер каменитов"), "Monk": ("Мастер боевых искусств", "Заклинатель стихий", "Служитель Чаюлы"),
 "Shadow": ("Убийца", "Лазутчик", ""), "Druid": ("Оракул", "Шаман", ""), "Duelist": ("Мастер оружия", "Рыцарь", "")}
CLS = {"Warrior": "Воин", "Ranger": "Охотница", "Huntress": "Копейщица", "Witch": "Ведьма", "Sorceress": "Чародейка", "Mercenary": "Наёмник", "Monk": "Монах", "Shadow": "Тень", "Druid": "Друид", "Duelist": "Дуэлянт"}
PLACE = {"Weapon1": "Оружие", "Weapon2": "Второе оружие", "Offhand1": "Вторая рука", "Offhand2": "Вторая рука", "BodyArmour1": "Нагрудник", "Boots1": "Сапоги", "Helm1": "Шлем", "Gloves1": "Перчатки", "Belt1": "Пояс", "Ring1": "Кольцо", "Ring2": "Кольцо", "Amulet1": "Амулет"}
_near = {}


DOWN = paths.downloads()


def read(p):
    """Файл сборки или None, если он чужой, битый или слишком большой."""
    try:
        if os.path.getsize(p) > 2_000_000: return None
        with open(p, encoding="utf-8-sig") as f: b = json.load(f)
    except (OSError, ValueError, RecursionError): return None
    if not isinstance(b, dict) or not isinstance(b.get("name"), str) or not b["name"].strip(): return None
    for k in ("passives", "skills", "inventory_slots"):
        q = b.get(k) or []
        if not isinstance(q, list): return None
        b[k] = [{"id": x} if isinstance(x, str) else x for x in q if isinstance(x, (str, dict))]
    return b


def here(d):
    try: return [e.path for e in os.scandir(d) if e.name.lower().endswith(".build") and e.is_file()]
    except OSError: return []


OWN = {b["name"] for b in map(read, here(OURS)) if b} | {"Амазонка: Кровоточащее копьё", "Мастер боевых искусств: Штормовая волна"}      # последние две были под 0.5, их файлы ещё лежат в планировщике игры


def sync():
    """Наши файлы в планировщике игры: заменить те, что устарели. Чужие не трогаем."""
    n = 0
    if os.path.isdir(os.path.dirname(PLANNER)): os.makedirs(PLANNER, exist_ok=True)      # игра на этом компьютере есть
    for p in here(OURS) if os.path.isdir(PLANNER) else ():
        d = os.path.join(PLANNER, os.path.basename(p)); old = read(d) if os.path.exists(d) else None
        try:
            if os.path.exists(d) and (not old or old["name"] not in OWN or open(d, "rb").read() == open(p, "rb").read()): continue
            shutil.copyfile(p, d); n += 1
        except OSError: pass
    return n


def take():
    """Скачанные .build переложить в планировщик игры: новая версия той же сборки заменяет старую."""
    done = []
    for p in here(DOWN):
        b = read(p)
        if not b or b["name"] in OWN: continue
        same = next((q for q in here(PLANNER) if (read(q) or {}).get("name") == b["name"]), None)
        d = same or os.path.join(PLANNER, (re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", b["name"]).strip(" .")[:80] or "build") + ".build")
        try:
            if os.path.exists(d) and (not same or os.path.getmtime(d) >= os.path.getmtime(p)): continue
            os.makedirs(PLANNER, exist_ok=True); shutil.copy2(p, d); done.append(d)
        except OSError: pass
    return done


def files(more=()):
    """Чужие сборки: {путь: отпечаток}. more — пути из журнала игры."""
    out = {}
    for p in here(PLANNER) + [q for q in more if q.lower().endswith(".build")]:
        try: s = os.stat(p); out[os.path.normcase(os.path.abspath(p))] = [s.st_mtime, s.st_size]
        except OSError: pass
    return out


def logged(line):
    """Путь сборки из строки журнала «[BuildPlanner] Successfully loaded build 'file:…'»."""
    m = re.search(r"\[BuildPlanner\] Successfully loaded build '(?:file:)?([^']+)'", line); return m and m[1]


# --- разбор
def text(t): return re.sub(r"\s+", " ", re.sub(r"<[^<>]*>|[{}]", " ", t)).strip() if isinstance(t, str) else ""
def span(q):
    """С какого и по какой уровень действует запись."""
    v = q.get("level_interval"); num = lambda x, d: int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else d
    if isinstance(v, list) and v: return num(v[0], 0), num(v[1], 100) if len(v) > 1 else 100
    return num(v, 0), 100


def gem(i):
    n = str(i).rsplit("/", 1)[-1]; r = GEMS["gems"].get(n.lower())
    return r or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", re.sub(r"^(Skill|Support)Gem", "", n)) or "?"


def who(b):
    """Класс и восхождение: из поля ascendancy, иначе по тому, у чьего старта начинаются узлы."""
    m = re.match(r"([A-Za-z]+)(\d)", str(b.get("ascendancy") or ""))
    if not m: m = next(filter(None, (re.match(r"Ascendancy([A-Za-z]+?)(\d)", str(q.get("id"))) for q in b["passives"])), None)
    if m and m[1] in CLS:
        n = int(m[2]) - 1; return CLS[m[1]], (NAMES[m[1]] + ("",) * 9)[n] or "восхождение"
    return None, None


def points(n):
    """На каком уровне набирается n очков: уровни и бонусы кампании."""
    from route import BONUS, ZONES
    at = {z[0]: z[3] for z in ZONES}; give = sorted(next(at[x] for x in v[4] if at.get(x)) for v in BONUS.values() if v[1] == "points")
    return next((l for l in range(2, 101) if l - 1 + 2 * sum(p <= l for p in give) >= n), 100)


def order(b):
    """Пассивки сборки по порядку: [[узел, уровень, набор]], и сколько узлов не нашлось в древе."""
    got, lost = [], 0
    for q in b["passives"]:
        k = tv.IDS.get(q.get("id"))
        if not k: lost += 1; continue
        a, z = span(q); s = q.get("weapon_set"); got.append([k, a, s if s in (1, 2) else 0, z])
    if got and all(not g[1] for g in got):                  # уровней в файле нет: идём от старта по связям и считаем очки сами
        left, have, out, n = got, {k for k, v in tv.NODES.items() if v[2] == "s"}, [], [0, 0, 0]
        while left:
            g = next((g for g in left if tv.LINK.get(g[0], set()) & have), left[0]); left = [x for x in left if x is not g]; have.add(g[0])
            if not tv.NODES[g[0]][5]: n[g[2]] += 1
            g[1] = points(n[0] + max(n[1:])) if not tv.NODES[g[0]][5] else 0; out.append(g)
        asc = [g for g in out if tv.NODES[g[0]][5]]
        for i, g in enumerate(asc): g[1] = (22, 38, 65, 75)[min(3, i // 2)]
        got = out
    return sorted(got, key=lambda g: g[1]), lost


def stages(b):
    by = {}
    for q in b["skills"]:
        a, z = span(q); sup = []
        for x in q.get("support_skills") or []:
            x = {"id": x} if isinstance(x, str) else x
            if isinstance(x, dict): l = span(x)[0]; sup.append(gem(x.get("id")) + (f" (с {l} ур.)" if l > max(1, a) else ""))
        by.setdefault(max(1, a), []).append((gem(q.get("id")), ", ".join(sup), text(q.get("additional_text")) + (f" (до {z} ур.)" if z < 100 else "")))
    out = [(l, "Камни сборки" if len(by) == 1 else "Новые камни", [(g, s) for g, s, _ in v], [f"{g}: {t.strip()}" for g, _, t in v if t.strip()][:6]) for l, v in sorted(by.items())]
    if not out or out[0][0] > 1: out.insert(0, (1, "Начало", [], ["Камней для этих уровней в файле нет. Пока бери их из соседней сборки"]))
    return out


def make(b):
    """Сборка в том же виде, что в build.py, плюс пассивки: (класс, сборка, порядок узлов, список для «Древа»)."""
    cls, asc = who(b)
    if not cls: return None
    P, lost = order(b); st = stages(b); main = [g for s in st for g, _ in s[2]]; own = {q[0] for q in P}
    def alike(k): p = {q[0] for q in tv.PLANS[k]}; return len(p & own) / (len(p | own) or 1) + sum(g in main for s in plan(k)["stages"] for g, _ in s[2]) / 10
    _near[cls + "3"] = near = max(keys(cls), key=alike)
    look = plan(near); gear = []
    for q in b["inventory_slots"]:
        n = q.get("unique_name"); t = ", ".join(filter(None, (GEMS["uniques"].get(n, n) if isinstance(n, str) else "", text(q.get("additional_text")))))
        l = f"{PLACE.get(q.get('inventory_id'), 'Вещь')}: {t}"
        if t and l not in gear: gear.append(l)
    d = dict(asc=asc, name=text(b["name"])[:60], color=BUILDS[cls]["color"], patch="", file=True, near=look["name"], author=text(b.get("author"))[:40], lost=lost,
             src=b["link"] if str(b.get("link")).startswith("https://") else "", clear=text(b.get("description"))[:300] or "Автор сборки не написал тактику. Основные умения: " + (", ".join(main[:3]) or "в файле не указаны"),
             boss="Отдельной тактики для боссов в файле нет", gear=". ".join(gear)[:600] or look["gear"], stages=st)
    big = [(i, q) for i, q in enumerate((q for q in P if not tv.NODES[q[0]][5]), 1) if tv.big(q[0])]
    tree = {"asc": [[tv.NODES[q[0]][3], tv.NODES[q[0]][4]] for q in P if tv.NODES[q[0]][5] and tv.big(q[0])], "nodes": [[q[1], i, tv.NODES[q[0]][3], tv.NODES[q[0]][4], q[2], ""] for i, q in big]}
    return cls, d, P, tree


def near(key): return _near.get(key, key)      # на какую готовую сборку похожа сборка из файла: от неё вещи и рынок


def diff(old, new):
    """Что поменялось в сборке: короткая строка или пусто."""
    g = lambda m: {(n, s) for x in m[1]["stages"] for n, s in x[2]}; p = lambda m: {(q[0], q[2]) for q in m[2]}
    a, z, out = p(old), p(new), []
    for t, x in (("новых узлов", z - a), ("убрано узлов", a - z), ("изменений в камнях", g(new) ^ g(old))):
        if x: out.append(f"{t}: {len(x)}")
    return ", ".join(out)
