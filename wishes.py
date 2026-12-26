"""Правка поиска вещи прямо в помощнике: свойства, их минимумы, предельная цена. Работает с любым запросом сайта торговли:
из находки, с вкладки «Рынок», из скопированной ссылки. Сам запрос не портит: каждая правка возвращает новый."""
import copy
import market, pricecheck

EQ = {"pdps": ("физический урон в секунду", ""), "dps": ("урон в секунду", ""), "ar": ("броня", ""), "ev": ("уклонение", ""), "es": ("энергощит", ""), "block": ("блок", "%"), "crit": ("шанс крита", "%"), "aps": ("ударов в секунду", "")}
P = pricecheck.PSEUDO
NAME = {P["life"]: ("здоровье в сумме", ""), P["mana"]: ("мана в сумме", ""), P["res"]: ("стихии в сумме", "%"), P["chaos"]: ("сопротивление хаосу", "%"), P["str"]: ("сила", ""), P["dex"]: ("ловкость", ""),
        P["int"]: ("интеллект", ""), P["speed"]: ("скорость бега", "%"), market.ELEM["fire"]: ("сопротивление огню", "%"), market.ELEM["cold"]: ("сопротивление холоду", "%"),
        market.ELEM["light"]: ("сопротивление молнии", "%"), **{market.ID[k]: market.STAT[k][:2] for k in ("sdmg", "cast", "spell", "ice", "minion")}}
for _t, _e in pricecheck.STATS.items():                       # остальные свойства называем строкой из игры
    if len(_e) > 2 and _e[2] == 1: continue
    for _i in _e[0].values(): NAME.setdefault(_i, (_t.strip(), None))
# что можно добавить: (номер, минимум, каким видам вещей; None — любым)
MAGIC = ("weapon.wand", "weapon.staff", "weapon.sceptre", "armour.focus", "accessory", "jewel")
MORE = [(P["life"], 50, None), (P["res"], 40, None), (P["chaos"], 10, None), (P["speed"], 20, ("armour.boots",)), (P["mana"], 40, None), (P["str"], 15, None), (P["dex"], 15, None), (P["int"], 15, None),
        (market.ELEM["fire"], 20, None), (market.ELEM["cold"], 20, None), (market.ELEM["light"], 20, None), (market.ID["sdmg"], 30, MAGIC), (market.ID["cast"], 10, MAGIC), (market.ID["spell"], 1, MAGIC), (market.ID["minion"], 1, MAGIC)]


def step(v): return 1 if abs(v) < 20 else 5 if abs(v) < 200 else 25


def rows(q):
    """[(путь, название, приписка, число или None, «от» или «до»)] — всё, что можно менять."""
    q = q["query"]; out = []; f = q.get("filters") or {}
    def val(d): v = d.get("value") or {}; return (v["max"], "до") if "max" in v and "min" not in v else (v.get("min"), "от")
    for k, v in ((f.get("equipment_filters") or {}).get("filters") or {}).items():
        if isinstance(v, dict) and ("min" in v or "max" in v): out.append((("eq", k), *EQ.get(k, (k, "")), *val({"value": v})))
    for i, g in enumerate(q.get("stats") or []):
        few = g.get("type") == "count" and (g.get("value") or {}).get("min", 0) < len(g["filters"])
        for j, s in enumerate(g.get("filters") or []):
            if s.get("disabled") or g.get("disabled"): continue
            n, u = NAME.get(s["id"], ("свойство с сайта", "")); u = ("%" if "#%" in n else "") if u is None else u
            out.append((("st", i, j), ("или: " if few else "") + n, u, *val(s)))
    p = ((f.get("trade_filters") or {}).get("filters") or {}).get("price") or {}
    if "max" in p: out.append((("price",), "цена", {"divine": " бож.", "chaos": " хаоса"}.get(p.get("option"), " сф."), p["max"], "до"))
    return out


def place(q, path):
    """Словарь с min/max, на который указывает путь."""
    f = q["query"].get("filters") or {}
    if path[0] == "eq": return f["equipment_filters"]["filters"][path[1]]
    if path[0] == "price": return f["trade_filters"]["filters"]["price"]
    return q["query"]["stats"][path[1]]["filters"][path[2]].setdefault("value", {})


def move(q, path, up):
    """Число больше или меньше на шаг. Минимум ниже единицы — «любое»."""
    q = copy.deepcopy(q); d = place(q, path); k = "max" if "max" in d and "min" not in d else "min"; v = d.get(k) or 0
    s = step(v if up else v - 1); n = v + s if up else v - s; n = round((n // s) * s if s > 1 else n, 1)
    if k == "min" and n < 1 and path[0] != "eq": d.pop("min", None)
    else: d[k] = max(1, n) if path[0] in ("eq", "price") else n
    return q


def drop(q, path):
    q = copy.deepcopy(q)
    if path[0] == "eq": del q["query"]["filters"]["equipment_filters"]["filters"][path[1]]
    elif path[0] == "price": del q["query"]["filters"]["trade_filters"]["filters"]["price"]
    else:
        g = q["query"]["stats"][path[1]]; del g["filters"][path[2]]
        if g.get("type") == "count" and g.get("value", {}).get("min", 0) > len(g["filters"]): g["value"]["min"] = len(g["filters"])
        if not g["filters"] and g.get("type") != "and": del q["query"]["stats"][path[1]]
    return q


def add(q, sid, v):
    q = copy.deepcopy(q); st = q["query"].setdefault("stats", []); g = next((g for g in st if g.get("type") == "and" and not g.get("disabled")), None)
    if not g: g = {"type": "and", "filters": []}; st.insert(0, g)
    g["filters"].append({"id": sid, "value": {"min": v}}); return q


def cap(q, v):
    q = copy.deepcopy(q); q["query"].setdefault("filters", {}).setdefault("trade_filters", {}).setdefault("filters", {})["price"] = {"max": max(1, round(v))}; return q


def more(q):
    """Что ещё можно добавить: [(номер, минимум, название)]. Только то, чего в поиске нет и что бывает на такой вещи."""
    have = {s["id"] for g in q["query"].get("stats") or [] for s in g["filters"]}; cat = ((((q["query"].get("filters") or {}).get("type_filters") or {}).get("filters") or {}).get("category") or {}).get("option") or ""
    return [(i, v, NAME[i][0]) for i, v, w in MORE if i not in have and (w is None or not cat or cat.startswith(w))]


def like(text, sale="securable", lvl=None):
    """Поиск «такая же или лучше» по тексту вещи или None: свойства не ниже 85% от найденной."""
    it = pricecheck.parse(text)
    if not it or pricecheck.kind(it) not in ("gear", "unique"): return None
    q = pricecheck.query(it)
    for g in q["query"]["stats"]:                             # целые числа легче читать и менять
        for f in g["filters"]:
            v = f.get("value") or {}
            for k in v: v[k] = int(v[k]) if abs(v[k]) >= 5 else v[k]
    q["query"]["status"] = {"option": sale}
    if lvl: q["query"].setdefault("filters", {})["req_filters"] = {"filters": {"lvl": {"max": lvl}}}
    return q if pricecheck.kind(it) == "unique" or q["query"]["stats"][0]["filters"] else None
