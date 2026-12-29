"""Запросы для официального сайта торговли. Только собирает ссылку: ищет сайт, покупает игрок.
Номера свойств, категории и фильтры сверены с данными Exiled Exchange 2 (0.16.5). Минимумы подобраны на глаз:
в окне их меняет «Строгость» и кнопки - и + в фильтре вещи.
"""
import json
import treeview as tv
from build import LIB, cls_of
from follow import near
from urllib.parse import quote
HOST = "https://ru.pathofexile.com/trade2/search/poe2/"
LEAGUES = [("Conquerors of Wraeclast", "Обычная лига 1.0"), ("HC Conquerors of Wraeclast", "Хардкор 1.0"), ("Standard", "Стандарт")]
BUDGET = [1, 5, 20, 100, 0]                                  # сферы возвышения, 0 - без предела
ID = dict(speed="pseudo.pseudo_increased_movement_speed", life="pseudo.pseudo_total_life", res="pseudo.pseudo_total_elemental_resistance", spell="explicit.stat_124131830", ice="explicit.stat_2254480358",
          sdmg="explicit.stat_2974417149", cast="explicit.stat_2891184298", minion="explicit.stat_2162097452",
          phys="explicit.stat_3032590688", fire="explicit.stat_1573130764", cold="explicit.stat_4067062424", light="explicit.stat_1754445556")
ELEM = {"fire": "pseudo.pseudo_total_fire_resistance", "cold": "pseudo.pseudo_total_cold_resistance", "light": "pseudo.pseudo_total_lightning_resistance"}
STRICT = [(.7, "мягко"), (1, "обычно"), (1.4, "строго")]     # множитель к минимумам
SALE = [("securable", "сразу"), ("available", "любая")]       # мгновенный выкуп или ещё и обмен при встрече
# свойство: (как назвать, единица, шаг кнопок - и +)
STAT = dict(life=("здоровье", "", 5), res=("стихии в сумме", "%", 5), speed=("скорость бега", "%", 5), pdps=("физический урон в секунду", "", 5), dps=("урон в секунду", "", 5), es=("энергощит", "", 5),
            sdmg=("урон от чар", "%", 5), cast=("скорость чар", "%", 2), spell=("уровень умений чар", "", 1), ice=("уровень чар холода", "", 1), minion=("уровень умений приспешников", "", 1), any=("нужная стихия", "%", 5))
ATTACK = ["phys", "fire", "cold", "light"]
# сборка: ((название, категория сайта, вид), ...), броня. Виды: p2/p1 физический урон двуруч/одноруч, d общий урон, c чары, m приспешники, any любые
OWN = {
 "Воин": ([("Двуручная булава", "weapon.twomace", "p2")], "ar"), "Охотница": ([("Лук", "weapon.bow", "d"), ("Колчан", "armour.quiver", "atk")], "ev"),
 "Охотница2": ([("Лук", "weapon.bow", "p2"), ("Колчан", "armour.quiver", "any")], "ev"), "Копейщица": ([("Копьё", "weapon.spear", "d")], "ev"),
 "Ведьма": ([("Жезл", "weapon.wand", "c"), ("Фокус", "armour.focus", "c")], "es"), "Ведьма2": ([("Скипетр", "weapon.sceptre", "m"), ("Фокус", "armour.focus", "es")], "es"),
 "Чародейка": ([("Посох", "weapon.staff", "c")], "es"), "Чародейка2": ([("Скипетр", "weapon.sceptre", "m"), ("Фокус", "armour.focus", "es")], "es"),
 "Наёмник": ([("Самострел", "weapon.crossbow", "p2")], None), "Наёмник2": ([("Самострел", "weapon.crossbow", "d")], None),
 "Дуэлянт": ([("Одноручный меч", "weapon.onesword", "p1")], None), "Дуэлянт2": ([("Двуручный меч", "weapon.twosword", "p2"), ("Кинжал", "weapon.dagger", "any")], None),
 "Монах2": ([("Копьё", "weapon.spear", "d")], "ev"),
 "Тень": ([("Кинжал", "weapon.dagger", "p1")], "ev"), "Тень2": ([("Ловушка", "weapon.trap", "p1")], "ev"),
 "Друид": ([("Талисман", "weapon.talisman", "p2"), ("Посох", "weapon.staff", "c")], "ar"), "Друид2": ([("Талисман", "weapon.talisman", "p2")], None), **{k: ([tuple(q) for q in b["own"]], b["arm"]) for k, b in LIB.items()}}
BARE = {k: q[1] for k, p in tv.PLANS.items() for q in p if tv.NODES[q[0]][3] == "Техника пустой длани" and k in OWN and OWN[k][0][0][0] == "Боевой посох"}      # с какого уровня сборка бьёт голыми руками


ICE = ("Чародейка", "Чародейка6", "Чародейка7", "Ведьма5", "Тень5")                       # чары холода
def gun(key): return OWN.get(near(key)) or OWN[cls_of(key)]
def kind(key): return gun(key)[0][0][2]                      # вид оружия: по нему видно, чары это, приспешники или удары
def caster(key): return kind(key) in "cm"


def step(lvl, *t): return next(v for top, v in t if lvl < top)
def life(l): return step(l, (20, 10), (40, 25), (65, 40), (999, 60))
def res(l): return step(l, (12, 0), (25, 12), (40, 25), (65, 40), (999, 60))
def speed(l): return step(l, (16, 10), (33, 15), (46, 20), (65, 25), (999, 30))


def bare(key, lvl): return lvl >= BARE.get(near(key), 999)


def slots(key, lvl):
    """Что искать: name, cat, must {свойство: минимум}, some {хотя бы одно из: минимум}, eq {урон, броня: минимум}."""
    own, arm = gun(key); out = []
    if bare(key, lvl): own = []
    add = lambda name, cat, must=(), some=(), eq=(): out.append(dict(name=name, cat=cat, must=dict(must), some=dict(some), eq=dict(eq)))
    for name, cat, kind in own:
        if kind in ("p1", "p2", "d"): add(name, cat, eq={"dps" if kind == "d" else "pdps": round(lvl * (1.3 if kind == "p1" or cat == "weapon.spear" else 2))})
        elif kind == "c": add(name, cat, some={**({"ice": 1} if key in ICE else {}), "spell": 1, "sdmg": 10 + round(lvl * (1 if cat == "weapon.staff" else .6)), "cast": 8})
        elif kind == "m": add(name, cat, {"minion": 1})
        elif kind == "atk": add(name, cat, some=dict.fromkeys(ATTACK))
        elif kind == "es": add(name, cat, eq={"es": max(5, lvl // 2)})
        else: add(name, cat)
    L, R = life(lvl), res(lvl); r = {"res": R} if R else {}; both = {"life": L, **r}
    add("Сапоги", "armour.boots", {"speed": speed(lvl), **r})
    for name, cat in (("Нагрудник", "armour.chest"), ("Шлем", "armour.helmet"), ("Перчатки", "armour.gloves")): add(name, cat, both, eq={arm: 1} if arm else {})
    melee = not caster(key)
    add("Кольцо", "accessory.ring", r if melee else both, dict.fromkeys(ATTACK) if melee else {})
    add("Амулет", "accessory.amulet", both); add("Пояс", "accessory.belt", both)
    return out


def refine(s, strict=1.0, worn=None, good=False, lack=(), cap=None):
    """Подогнать под игрока. worn: свойства надетой вещи, good: она уже подходит, lack: каких стихий не хватает, cap: предел по характеристикам."""
    s = {**s, "must": dict(s["must"]), "some": dict(s["some"]), "eq": dict(s["eq"]), "any": {}, "cap": cap or {}}; worn = worn or {}; weapon = s["cat"].startswith("weapon")
    k = lambda v: max(1, round(v * strict))
    for q in ("life", "res"):
        if q in s["must"]: v = sum(worn.get(e, 0) for e in ELEM) if q == "res" else worn.get(q, 0); s["must"][q] = max(k(s["must"][q]), round(v) if good else 0)
    if "speed" in s["must"]: s["must"]["speed"] = max(s["must"]["speed"], round(worn.get("speed", 0)))     # скорость бывает только ступенями, строгость её не меняет
    for q in ("pdps", "dps", "es"):
        if q in s["eq"] and s["eq"][q] > 1: s["eq"][q] = k(s["eq"][q])
    if weapon and worn.get("dps") and ("pdps" in s["eq"] or "dps" in s["eq"]): s["eq"]["dps"] = max(s["eq"].get("dps", 0), round(worn["dps"] * 1.15))     # заметно лучше нынешнего
    for q in ("sdmg", "cast"):
        if s["some"].get(q): s["some"][q] = k(s["some"][q])
    s["of"] = 2 if strict > 1 and len(s["some"]) > 2 else 1
    if lack and "res" in s["must"]: s["any"] = {"el": list(lack)[:2], "v": max(6, s["must"]["res"] // 2)}
    return s


def tune(s, own):
    """Минимумы, которые игрок поставил сам; 0 убирает свойство из поиска."""
    for q, v in (own or {}).items():
        for part in ("must", "some", "eq"):
            if q in s[part]:
                if v: s[part][q] = v
                else: del s[part][q]
        if q == "any" and s["any"]: s["any"] = {**s["any"], "v": v} if v else {}
    return s


def fields(s):
    """Что можно менять кнопками: [(свойство, минимум)]."""
    return [(q, v) for part in ("eq", "must", "some") for q, v in s[part].items() if v and q in STAT and not (q == "es" and v == 1)] + ([("any", s["any"]["v"])] if s["any"] else [])


def note(s):
    """Фильтр словами: ровно то, что уйдёт на сайт."""
    f = lambda q, v: f"{STAT[q][0]} от {v:g}{STAT[q][1]}"; w = {"fire": "огонь", "cold": "холод", "light": "молния"}
    out = [f(q, v) for part in ("eq", "must") for q, v in s[part].items() if not (part == "eq" and v == 1)]
    if s["any"]: out.append(" или ".join(w[e] for e in s["any"]["el"]) + f" от {s['any']['v']}%")
    if s["some"]: out.append(("два из: " if s["of"] > 1 else "") + (" или " if s["of"] < 2 else ", ").join(f(q, v) for q, v in s["some"].items() if v) if any(s["some"].values()) else "добавочный урон к атакам")
    return ", ".join(out) or "любая по уровню"


def price(budget, sell=""):
    """Условие цены для сайта. sell — за какие сферы продают; пусто — за любые, сайт сам приравнивает их к возвышению."""
    return {**({"max": budget} if budget else {}), **({"option": sell} if sell else {})}


def mine(own, lvl, budget, sell=""):
    """Свой поиск игрока под нынешний уровень и цену: пока он сам не поменял уровень или цену, они идут за персонажем и настройкой."""
    q = json.loads(json.dumps(own["q"])); f = q["query"].setdefault("filters", {}); r = (f.get("req_filters") or {}).get("filters") or {}
    if (r.get("lvl") or {}) == {"max": own["lvl"]}: r["lvl"] = {"max": max(1, lvl)}
    if own.get("cap"):
        p = f.setdefault("trade_filters", {}).setdefault("filters", {}); p.pop("price", None)
        if budget or sell: p["price"] = price(budget, sell)
    elif not own.get("paid"): import wishes; q = wishes.pay(q, sell)             # цену правил сам, а сферы — общие
    return q


def link(s, lvl, budget, league, sale="securable", sell=""):
    if s.get("q"): q = {**s["q"], "query": {**s["q"]["query"], "status": {"option": sale}}}; return HOST + quote(league) + "?q=" + quote(json.dumps(q, separators=(",", ":")))
    st = [{"type": "and", "filters": [{"id": ID[k], "value": {"min": v}} for k, v in s["must"].items()]}]
    count = lambda n, l: st.append({"type": "count", "value": {"min": n}, "filters": [{"id": i, **({"value": {"min": v}} if v else {})} for i, v in l]})
    if s["some"]: count(min(s["of"], len(s["some"])), [(ID[k], v) for k, v in s["some"].items()])
    if s["any"]: count(1, [(ELEM[e], s["any"]["v"]) for e in s["any"]["el"]])
    f = {"type_filters": {"filters": {"category": {"option": s["cat"]}, "rarity": {"option": "nonunique"}}},
         "req_filters": {"filters": {"lvl": {"max": max(1, lvl)}, **{k: {"max": v} for k, v in s["cap"].items()}}}}
    if s["eq"]: f["equipment_filters"] = {"filters": {k: {"min": v} for k, v in s["eq"].items()}}
    if budget or sell: f["trade_filters"] = {"filters": {"price": price(budget, sell)}}
    q = {"query": {"status": {"option": sale}, "stats": st, "filters": f}, "sort": {"price": "asc"}}
    return HOST + quote(league) + "?q=" + quote(json.dumps(q, separators=(",", ":")))
