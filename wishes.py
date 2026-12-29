"""Правка поиска вещи прямо в помощнике: свойства, их минимумы, предельная цена. Работает с любым запросом сайта торговли:
из находки, с вкладки «Рынок», из скопированной ссылки. Сам запрос не портит: каждая правка возвращает новый."""
import copy, re
import market, pricecheck

EQ = {"pdps": ("физический урон в секунду", ""), "dps": ("урон в секунду", ""), "ar": ("броня", ""), "ev": ("уклонение", ""), "es": ("энергощит", ""), "block": ("блок", "%"), "crit": ("шанс крита", "%"), "aps": ("ударов в секунду", "")}
REQ = {"lvl": ("нужный уровень", ""), "str": ("нужная сила", ""), "dex": ("нужная ловкость", ""), "int": ("нужный интеллект", "")}
P = pricecheck.PSEUDO
NAME = {P["life"]: ("здоровье в сумме", ""), P["mana"]: ("мана в сумме", ""), P["res"]: ("стихии в сумме", "%"), P["chaos"]: ("сопротивление хаосу", "%"), P["str"]: ("сила", ""), P["dex"]: ("ловкость", ""),
        P["int"]: ("интеллект", ""), P["speed"]: ("скорость бега", "%"), market.ELEM["fire"]: ("сопротивление огню", "%"), market.ELEM["cold"]: ("сопротивление холоду", "%"),
        market.ELEM["light"]: ("сопротивление молнии", "%"), **{market.ID[k]: market.STAT[k][:2] for k in ("sdmg", "cast", "spell", "ice", "minion")}}
WORDS = []                                                    # (строка из игры, номер) — весь словарь свойств для поиска по слову
for _t, _e in pricecheck.STATS.items():                       # остальные свойства называем строкой из игры
    if len(_e) > 2 and _e[2] == 1: continue
    _k = next((k for k in ("explicit", "pseudo", "implicit", "enchant", "rune", "desecrated", "crafted", "fractured") if k in _e[0]), None)
    if _k: WORDS.append((_t.strip(), _e[0][_k], {"implicit": "собственное", "enchant": "зачарование", "rune": "руна", "desecrated": "очернённое"}.get(_k, ""), "fractured" in _e[0]))      # расколотыми бывают только свойства настоящих вещей
    for _i in _e[0].values(): NAME.setdefault(_i, (_t.strip(), None))
# что можно добавить: (номер, минимум, каким видам вещей; None — любым)
MAGIC = ("weapon.wand", "weapon.staff", "weapon.sceptre", "armour.focus", "accessory", "jewel")
MORE = [(P["life"], 50, None), (P["res"], 40, None), (P["chaos"], 10, None), (P["speed"], 20, ("armour.boots",)), (P["mana"], 40, None), (P["str"], 15, None), (P["dex"], 15, None), (P["int"], 15, None),
        (market.ELEM["fire"], 20, None), (market.ELEM["cold"], 20, None), (market.ELEM["light"], 20, None), (market.ID["sdmg"], 30, MAGIC), (market.ID["cast"], 10, MAGIC), (market.ID["spell"], 1, MAGIC), (market.ID["minion"], 1, MAGIC)]


KINDS = [("Кольцо", "accessory.ring"), ("Амулет", "accessory.amulet"), ("Пояс", "accessory.belt"), ("Шлем", "armour.helmet"), ("Нагрудник", "armour.chest"), ("Перчатки", "armour.gloves"), ("Сапоги", "armour.boots"), ("Щит", "armour.shield"),
         ("Баклер", "armour.buckler"), ("Фокус", "armour.focus"), ("Колчан", "armour.quiver"), ("Лук", "weapon.bow"), ("Арбалет", "weapon.crossbow"), ("Жезл", "weapon.wand"), ("Скипетр", "weapon.sceptre"), ("Посох", "weapon.staff"),
         ("Боевой посох", "weapon.warstaff"), ("Копьё", "weapon.spear"), ("Одноручная булава", "weapon.onemace"), ("Двуручная булава", "weapon.twomace"), ("Талисман", "weapon.talisman"), ("Самоцвет", "jewel")]
SAME = {"хп": "здоров", "хп.": "здоров", "резист": "сопротивлен", "резисты": "сопротивлен", "рес": "сопротивлен", "резы": "сопротивлен", "мс": "скорости передвижения", "крит": "критич", "дамаг": "урон", "дмг": "урон", "аоэ": "област", "дот": "со временем", "огонь": "огн", "лёд": "холод", "стихии": "стихи", "магию": "маги", "уровень": "уров"}
KEY = {P["life"]: "здоровья", P["mana"]: "маны", P["res"]: "сопротивление стихиям", P["speed"]: "скорость передвижения"}


def find(t, n=60):
    """Свойства по словам: [(строка, номер)]. Сначала суммы, потом короткие строки."""
    W = [SAME.get(w, w[:max(4, len(w) - 2)] if len(w) > 4 else w).rstrip(".") for w in re.findall(r"[а-яёa-z]+\.?", t.lower())]; R = [re.compile(r"(?<![а-яёa-z])" + re.escape(w)) for w in W]
    hit = lambda s: all(r.search(s.lower()) for r in R)
    top = [(NAME[i][0], i) for i in dict.fromkeys(m[0] for m in MORE) if hit(NAME[i][0] + " " + KEY.get(i, ""))]
    if not W: return top
    low = sorted((q for q in WORDS if hit(q[0])), key=lambda q: (not q[3], "#" not in q[0], bool(q[2]), len(q[0])))
    out, seen = [], set()
    for s, i, k, _ in low:
        if i not in seen: seen.add(i); out.append((s + (f" · {k}" if k else ""), i))
    return (top + [q for q in out if q[1] not in {i for _, i in top}])[:n]


def fresh(cat, lvl=None):
    """Новый пустой поиск вещей одного вида."""
    return {"query": {"status": {"option": "securable"}, "stats": [{"type": "and", "filters": []}], "filters": {"type_filters": {"filters": {"category": {"option": cat}, "rarity": {"option": "nonunique"}}}, **({"req_filters": {"filters": {"lvl": {"max": lvl}}}} if lvl else {})}}, "sort": {"price": "asc"}}


def num(t):
    """Что вписал игрок: «50» — от 50, «до 80», «50-80», пусто — любое. (от, до) или None, если не понял."""
    t = t.lower().replace(",", ".").replace("%", "").replace("+", "").strip()
    t = re.sub(r"(?<=\d)[ \u00a0](?=\d{3}(?!\d))", "", t)                         # «1 500»
    if not t or t == "любое": return None, None
    m = re.fullmatch(r"(?:от\s*)?(-?\d+(?:\.\d+)?)(?:\s*(?:-|–|—|\.\.|до)\s*(-?\d+(?:\.\d+)?))?", t)
    if m: a, b = float(m[1]), float(m[2]) if m[2] else None
    else:
        m = re.fullmatch(r"до\s*(-?\d+(?:\.\d+)?)", t)
        if not m: return None
        a, b = None, float(m[1])
    if a is not None and b is not None and a > b: a, b = b, a
    f = lambda v: v if v is None or v % 1 else int(v)
    return f(a), f(b)


def put(q, path, lo, hi):
    """Вписать точные границы. У цены одно число — это предел."""
    q = copy.deepcopy(q); d = place(q, path)
    if path == ("price",) and hi is None: lo, hi = None, lo
    if lo is None and hi is None and path[0] != "st" and not d.get("option"): return drop(q, path)
    for k, v in (("min", lo), ("max", hi)):
        if v is None: d.pop(k, None)
        else: d[k] = v
    return q


def lack(q):
    """Числа самой вещи, которых ещё нет в поиске: [(группа, ключ, название, начальное, min или max)]."""
    f = q["query"].get("filters") or {}; cat = (((f.get("type_filters") or {}).get("filters") or {}).get("category") or {}).get("option") or ""; out = []
    has = lambda g, k: k in ((f.get(g) or {}).get("filters") or {})
    keys = ("pdps", "dps", "crit", "aps") if cat.startswith("weapon") else ("ar", "ev", "es", *(("block",) if cat in ("armour.shield", "armour.buckler") else ())) if cat.startswith("armour") else ()
    for k in keys:
        if not has("equipment_filters", k): out.append(("equipment_filters", k, EQ[k][0], {"pdps": 50, "dps": 50, "crit": 5, "aps": 1.2, "block": 20}.get(k, 50), "min"))
    if not has("req_filters", "lvl"): out.append(("req_filters", "lvl", REQ["lvl"][0], 60, "max"))
    return out


def base(q, g, k, v, how):
    q = copy.deepcopy(q); q["query"].setdefault("filters", {}).setdefault(g, {}).setdefault("filters", {})[k] = {how: v}; return q


def step(v): return 1 if abs(v) < 20 else 5 if abs(v) < 200 else 25


PAY = {"exalted": " в возвышениях", "divine": " в божественных", "chaos": " в сферах хаоса"}


def sell(q):
    """За какие сферы искать: "" — любые."""
    return ((((q["query"].get("filters") or {}).get("trade_filters") or {}).get("filters") or {}).get("price") or {}).get("option") or ""


def pay(q, cur):
    """Искать только то, что продают за эти сферы. Прежний предел был в других сферах — убираем."""
    if cur == sell(q): return q
    q = copy.deepcopy(q); f = q["query"].setdefault("filters", {}).setdefault("trade_filters", {}).setdefault("filters", {}); f.pop("price", None)
    if cur: f["price"] = {"option": cur}
    return q


def rows(q):
    """[(путь, название, приписка, число или None, «от» или «до», границы словами)] — всё, что можно менять."""
    q = q["query"]; out = []; f = q.get("filters") or {}
    def val(d, u):
        v = d.get("value") or {}; a, b = v.get("min"), v.get("max")
        return (b, "до", f"до {b:g}{u}") if a is None and b is not None else (a, "от", "любое" if a is None else f"от {a:g}{u}" if b is None else f"{a:g}–{b:g}{u}")
    for k, v in ((f.get("equipment_filters") or {}).get("filters") or {}).items():
        if isinstance(v, dict) and ("min" in v or "max" in v): e = EQ.get(k, (k, "")); out.append((("eq", k), *e, *val({"value": v}, e[1])))
    for i, g in enumerate(q.get("stats") or []):
        few = g.get("type") == "count" and (g.get("value") or {}).get("min", 0) < len(g.get("filters") or [])
        for j, s in enumerate(g.get("filters") or []):
            if s.get("disabled") or g.get("disabled"): continue
            n, u = NAME.get(s["id"], ("свойство с сайта", "")); u = ("%" if "#%" in n else "") if u is None else u
            out.append((("st", i, j), ("или: " if few else "") + n, u, *val(s, u)))
    for k, v in ((f.get("req_filters") or {}).get("filters") or {}).items():
        if k in REQ and isinstance(v, dict) and ("min" in v or "max" in v): out.append((("req", k), *REQ[k], *val({"value": v}, "")))
    p = ((f.get("trade_filters") or {}).get("filters") or {}).get("price") or {}
    if "max" in p or "min" in p or p.get("option") in PAY:
        o = p.get("option"); u = {"divine": " бож.", "chaos": " хаоса"}.get(o, " сф."); a, b = p.get("min"), p.get("max")
        out.append((("price",), "цена" + PAY.get(o, ""), u, b if b is not None and a is None else a, "до" if a is None else "от", "любая" if a is None and b is None else f"до {b:g}{u}" if a is None else f"от {a:g}{u}" if b is None else f"{a:g}–{b:g}{u}"))
    return out


def place(q, path):
    """Словарь с min/max, на который указывает путь."""
    f = q["query"].get("filters") or {}
    if path[0] == "eq": return f["equipment_filters"]["filters"][path[1]]
    if path[0] == "req": return f["req_filters"]["filters"][path[1]]
    if path[0] == "price": return f["trade_filters"]["filters"]["price"]
    return q["query"]["stats"][path[1]]["filters"][path[2]].setdefault("value", {})


def move(q, path, up):
    """Число больше или меньше на шаг. Минимум ниже единицы — «любое»."""
    q = copy.deepcopy(q); d = place(q, path); k = "max" if "max" in d and "min" not in d or path[0] == "price" else "min"; v = d.get(k) or 0
    s = 1 if path[0] == "req" else .1 if path[-1] == "aps" else step(v if up else v - 1); n = v + s if up else v - s; n = round((n // s) * s if s > 1 else n, 1); n = int(n) if n % 1 == 0 else n
    if k == "min" and n < 1 and path[0] == "st": d.pop("min", None)
    else: d[k] = max(1, n) if path[0] != "st" else n
    return q


def drop(q, path):
    q = copy.deepcopy(q)
    if path[0] == "eq": del q["query"]["filters"]["equipment_filters"]["filters"][path[1]]
    elif path[0] == "req": del q["query"]["filters"]["req_filters"]["filters"][path[1]]
    elif path[0] == "price": del q["query"]["filters"]["trade_filters"]["filters"]["price"]
    else:
        g = q["query"]["stats"][path[1]]; del g["filters"][path[2]]
        if g.get("type") == "count" and g.get("value", {}).get("min", 0) > len(g["filters"]): g["value"]["min"] = len(g["filters"])
        if not g["filters"] and g.get("type") != "and": del q["query"]["stats"][path[1]]
    return q


def add(q, sid, v):
    q = copy.deepcopy(q); st = q["query"].setdefault("stats", []); g = next((g for g in st if g.get("type") == "and" and not g.get("disabled")), None)
    if not g: g = {"type": "and", "filters": []}; st.insert(0, g)
    g["filters"].append({"id": sid, **({"value": {"min": v}} if v is not None else {})}); return q


def cap(q, v):
    q = copy.deepcopy(q); q["query"].setdefault("filters", {}).setdefault("trade_filters", {}).setdefault("filters", {})["price"] = {"max": max(1, round(v))}; return q


def more(q):
    """Что ещё можно добавить: [(номер, минимум, название)]. Только то, чего в поиске нет и что бывает на такой вещи."""
    have = {s["id"] for g in q["query"].get("stats") or [] for s in g.get("filters") or []}; cat = ((((q["query"].get("filters") or {}).get("type_filters") or {}).get("filters") or {}).get("category") or {}).get("option") or ""
    return [(i, v, NAME[i][0]) for i, v, w in MORE if i not in have and (w is None or not cat or cat.startswith(w))]


def like(text, sale="securable", lvl=None):
    """Поиск «такая же или лучше» по тексту вещи или None: свойства не ниже 85% от найденной."""
    it = pricecheck.parse(text)
    if not it or pricecheck.kind(it) not in ("gear", "unique"): return None
    q = pricecheck.query(it)
    if not q: return None
    for g in q["query"]["stats"]:                             # целые числа легче читать и менять
        for f in g["filters"]:
            v = f.get("value") or {}
            for k in v: v[k] = int(v[k]) if abs(v[k]) >= 5 else v[k]
    q["query"]["status"] = {"option": sale}
    if lvl: q["query"].setdefault("filters", {})["req_filters"] = {"filters": {"lvl": {"max": lvl}}}
    return q if pricecheck.kind(it) == "unique" or q["query"]["stats"][0]["filters"] else None


def loosen(q, miss):
    """Похожие вещи: можно не иметь miss свойств, а числа — до пятой части хуже. None — ослаблять нечего."""
    q = copy.deepcopy(q); z = q["query"]; F, rest = [], []
    def soft(v):
        for k, m in (("min", .8), ("max", 1.25)):
            if isinstance(v.get(k), (int, float)) and v[k] > 1: v[k] = max(1, round(v[k] * m, 1)); v[k] = int(v[k]) if v[k] >= 5 else v[k]
    for g in z.get("stats") or []:
        for f in g.get("filters") or []: soft(f.get("value") or {})
        if g.get("type", "and") == "and" and not g.get("disabled"): F += [f for f in g["filters"] if not f.get("disabled")]
        else: rest.append(g)
    eq = ((z.get("filters") or {}).get("equipment_filters") or {}).get("filters") or {}
    for v in eq.values(): isinstance(v, dict) and soft(v)
    if not F and not eq: return None
    z["stats"] = ([{"type": "count", "value": {"min": max(1, len(F) - miss)}, "filters": F}] if F else [{"type": "and", "filters": []}]) + rest; return q


def values(it):
    """{номер свойства сайта: сколько его на вещи}, вместе с суммами."""
    own = {}; plus = lambda i, v: own.__setitem__(i, own.get(i, 0) + v)
    for t, v, e, _ in it["mods"]:
        for i in set(e[0].values()): plus(i, v or 0)
        for k, m in (pricecheck.sums(t) or {}).items() if v is not None else (): plus(P[k], v * m)
        if v is not None and "к сопротивлени" in t and "максим" not in t or t.startswith("#% ко всем сопротивлениям"):
            for w, k in (("огню", "fire"), ("холоду", "cold"), ("молнии", "light")):
                if w in t or "стихи" in t: plus(market.ELEM[k], v or 0)
    return own


def judge(q, text):
    """(коротко о вещи, чего не хватает до условий) для предложения с сайта."""
    import gear
    it, g = pricecheck.parse(text), gear.parse(text); say, bad = [gear.brief(g)] if g and gear.brief(g) else [], []
    if not it: return ", ".join(say), []
    own = values(it)
    for p, n, u, v, how, s in rows(q):
        if p[0] != "st" or n.startswith("или: "): continue
        i = q["query"]["stats"][p[1]]["filters"][p[2]]; h = own.get(i["id"]); lim = i.get("value") or {}
        if h is None or h < lim.get("min", h) or h > lim.get("max", h): bad.append(f"{n.replace('#% ', '').replace('# ', '')} {f'{h:g}{u} вместо ' + s if h else s if v is not None else ''}".strip())
        elif "#" in n: say.append(n.replace("#", f"{h:g}", 1))
    return ", ".join(say), bad
