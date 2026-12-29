"""Вещи игрока. Понимает текст предмета, который игра сама кладёт в буфер по Ctrl+C.
Ничего не нажимает и не читает память игры. Текст, который не похож на предмет PoE 2, сразу отбрасывается."""
import json, os, re
import live, pricecheck
import treeview as tv
from build import plan
from follow import near
from market import BARE, ICE, bare, caster, gun, kind, life, res, speed
BASES = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gear_bases.json"), encoding="utf8"))
KINDS = {"Helmet": "Шлем", "Body Armour": "Нагрудник", "Gloves": "Перчатки", "Boots": "Сапоги", "Shield": "Щит", "Targe": "Щит", "CrestShield": "Щит", "Buckler": "Баклер", "Focus": "Фокус", "Quiver": "Колчан",
         "Amulet": "Амулет", "Ring": "Кольцо", "Belt": "Пояс", "Bow": "Лук", "Crossbow": "Самострел", "Wand": "Жезл", "Sceptre": "Скипетр", "Staff": "Посох", "Warstaff": "Боевой посох", "One Hand Mace": "Булава", "Two Hand Mace": "Двуручная булава",
         "Spear": "Копьё", "One Hand Sword": "Одноручный меч", "Two Hand Sword": "Двуручный меч", "One Hand Axe": "Топор", "Two Hand Axe": "Двуручный топор", "Dagger": "Кинжал", "Flail": "Кистень", "Talisman": "Талисман"}
BASES = {**{b: KINDS[v[1]] for b, v in pricecheck.BASES.items() if v[1] in KINDS}, **live.even(BASES)}      # на сайте торговли основ больше, чем в нашем списке
LONG = sorted(BASES, key=len, reverse=True)
def word(b, n): return re.search(r"(?<![а-яё])" + re.escape(b) + r"(?![а-яё])", n, re.I)      # «Сапфир» не должен найтись в «Сапфировые сапоги»
ARMOUR = ("Шлем", "Нагрудник", "Перчатки", "Сапоги", "Амулет", "Пояс"); OFF = ("Щит", "Баклер", "Фокус", "Колчан")
SLOTS = ("Оружие", "Вторая рука", "Оружие 2", "Шлем", "Нагрудник", "Перчатки", "Сапоги", "Амулет", "Кольцо 1", "Кольцо 2", "Пояс")
ATTR = {"str": "сила", "dex": "ловкость", "int": "интеллект"}; GEN = {"str": "силы", "dex": "ловкости", "int": "интеллекта"}; ACC = {"str": "силу", "dex": "ловкость", "int": "интеллект"}
ELEM = {"fire": "огонь", "cold": "холод", "light": "молния"}; RES = {**ELEM, "chaos": "хаос"}
BASE = {"Воин": (15, 7, 7), "Чародейка": (7, 7, 15), "Ведьма": (7, 7, 15), "Охотница": (7, 15, 7), "Копейщица": (7, 15, 7), "Наёмник": (11, 11, 7), "Дуэлянт": (11, 11, 7), "Монах": (7, 11, 11), "Тень": (7, 11, 11), "Друид": (11, 7, 11)}
NAME = dict(life="здоровье", mana="мана", es="энергощит", ar="броня", ev="уклонение", fire="огонь", cold="холод", light="молния", chaos="хаос", str="сила", dex="ловкость", int="интеллект",
            speed="скорость бега", spell="урон от чар", cold_dmg="урон от холода", cast="скорость чар", aspd="скорость атаки", lvl="уровень умений", minion="уровень приспешников", spirit="дух", dps="урон в секунду")
PCT = {"fire", "cold", "light", "chaos", "speed", "spell", "cold_dmg", "cast", "aspd"}
WORDS = [("огню", "fire"), ("холоду", "cold"), ("молнии", "light"), ("хаосу", "chaos"), ("силе", "str"), ("ловкости", "dex"), ("интеллекту", "int")]
num = lambda s: float(s.replace(" ", "").replace("\u00a0", "").replace(",", "."))


def lines(t):
    """Строки свойств без пометок: (implicit), (rune), диапазонов 12(10-15) и заголовков { … }."""
    for l in t.replace("\r", "").split("\n"):
        l = re.sub(r"(?<=\d)\([^)]*\)", "", l.strip()); l = re.sub(r"\s*\([^()]*\)$", "", l) if not l.startswith("Требу") else l
        yield re.sub(r"\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]", r"\1", l)


def stat(l, s):
    """Одна строка свойства. Условные («при полном здоровье», «за заряд…») не считаются."""
    add = lambda k, v: s.__setitem__(k, round(s.get(k, 0) + v, 1))
    m = re.match(r"^([+-]?\d+(?:[.,]\d+)?)(%?) (.+)$", l)
    if not m: return
    v, pct, t = num(m[1]), m[2], m[3].lower()
    if pct:
        r = re.match(r"^к сопротивлени(?:ю|ям) ([а-я]+)(?: и ([а-я]+))?$", t)
        if t in ("к сопротивлению всем стихиям", "ко всем сопротивлениям стихиям"): [add(k, v) for k in ELEM]
        elif r: [add(k, v) for w, k in WORDS[:4] if w in r.groups()]
        else:
            for rx, k, sg in ((r"повышение скорости передвижения$", "speed", 1), (r"снижение скорости передвижения$", "speed", -1), (r"увеличение урона от чар$", "spell", 1), (r"увеличение урона от холода$", "cold_dmg", 1),
                              (r"повышение скорости сотворения чар$", "cast", 1), (r"повышение скорости атаки$", "aspd", 1)):
                if re.match(rx, t): add(k, v * sg)
    else:
        r = re.match(r"^к (силе|ловкости|интеллекту)(?: и (силе|ловкости|интеллекту))?$", t)
        if r: [add(k, v) for w, k in WORDS[4:] if w in r.groups()]
        elif re.match(r"^ко? всем характеристикам$", t): [add(k, v) for k in ATTR]
        elif t == "к максимуму здоровья": add("life", v)
        elif t == "к максимуму маны": add("mana", v)
        elif t == "к максимуму энергетического щита": add("es_flat", v)
        elif t == "к духу": add("spirit", v)
        elif t.startswith("к уровню всех") and "приспешник" in t: add("minion", v)
        elif re.match(r"^к уровню всех (камней )?умений( чар)?( холода)?$", t): add("lvl", v)


def parse(t):
    """Предмет из текста или None, если это не надеваемая вещь."""
    t = live.item(t)
    if not t: return None
    unid = bool(re.search(r"^Неопознано", t, re.M)); L = list(lines(t)); head = L[:L.index("--------")] if "--------" in L else L[:5]
    names = [l for l in head if not l.startswith(("Класс предмета:", "Редкость:"))]
    base = next((b for n in reversed(names) for low in (n.lower(),) for b in LONG if b.lower() in low and word(b, n)), None); cls = head[0].split(":", 1)[1].strip()
    if not base: return None
    rar = next((l.split(":", 1)[1].strip() for l in head if l.startswith("Редкость:")), ""); s, req, dmg, aps = {}, {}, 0, 0
    for l in L[len(head):]:
        k, _, v = l.partition(": ")
        if k == "Требуется" or k in ("Уровень", "Сила", "Ловкость", "Интеллект") and v[:1].isdigit():
            q = re.sub(r"\s*\([^)]*\)", "", l if k != "Требуется" else v)          # «106 (unmet) Сила»
            for rx, a in ((r"Уровень:?\s*(\d+)", "lvl"), (r"(\d+)\s*Сил|Сила:?\s*(\d+)", "str"), (r"(\d+)\s*Ловк|Ловкость:?\s*(\d+)", "dex"), (r"(\d+)\s*Инт|Интеллект:?\s*(\d+)", "int")):
                m = re.search(rx, q)
                if m: req[a] = int(next(x for x in m.groups() if x))
        elif k in ("Броня", "Уклонение", "Энергетический щит") and v[:1].isdigit(): s[{"Б": "ar", "У": "ev", "Э": "es"}[k[0]]] = num(re.match(r"[\d\s.,]+", v)[0].strip(" ,."))
        elif k == "Атак в секунду" and v[:1].isdigit(): aps = num(re.match(r"[\d.,]+", v)[0])
        elif re.match(r"^(Физический урон|Урон от )", k) and re.match(r"\d+\s*[-–]", v): dmg += sum(sum(map(int, p)) / 2 for p in ((a, b) for a, b in re.findall(r"(\d+)\s*[-–]\s*(\d+)", v)))
        else: stat(l, s)
    if dmg and aps: s["dps"] = round(dmg * aps)
    flat = s.pop("es_flat", 0)
    if flat and "es" not in s: s["es"] = flat                                # на броне прибавка уже внутри общего числа
    return dict(name=names[0] if names else base, base=base, cat=BASES[base], rar=rar, req=req, st=s, cls=cls, **({"unid": True} if unid else {}))


def slot(g, it, fresh=(), key=None):
    """Куда надеть. fresh: слоты, уже записанные в этом заходе. key: сборка — новое кольцо сравниваем с худшим из двух."""
    c = it["cat"]; twice = next((s for s in fresh if g.get(s) == it), None)
    if twice: return twice                                                   # скопировал одну вещь два раза подряд
    if c == "Кольцо":
        two = [s for s in ("Кольцо 1", "Кольцо 2") if s in g]
        if len(two) == 2 and not fresh and key: w = weights(key); return next((s for s in two if g[s] == it), None) or min(two, key=lambda s: sum(v * w.get(k, 0) for k, v in g[s]["st"].items()))
        free = [s for s in ("Кольцо 1", "Кольцо 2") if s not in g]; return free[0] if free else next((s for s in ("Кольцо 1", "Кольцо 2") if s not in fresh), "Кольцо 2")
    if c in ARMOUR: return c
    if c in OFF: return "Вторая рука"
    return "Оружие 2" if "Оружие" in fresh else "Оружие"


def worn(g): return {s: i for s, i in g.items() if s != "Оружие 2"}         # второй набор в общую сумму не идёт


def stage(act, zone_lvl=0):
    """Номер акта для штрафа: он растёт по уровню зоны, поэтому в последних двух зонах акта 5 (60 ур.) уже как в акте 6."""
    return max(act, 6) if act == 5 and zone_lvl >= 60 else act


def penalty(act):
    """Штраф к стихиям: 10% за каждый пройденный акт, в акте 5 это 40%, в акте 6 50%, на картах 60%. Сходится в трёх гайдах."""
    return 10 * max(0, min(6, act - 1))


def total(g, done=(), act=1):
    """Сумма по вещам. Сопротивления стихиям уже со штрафом акта, как в листе персонажа."""
    t = {}
    for i in worn(g).values():
        for k, v in i["st"].items(): t[k] = t.get(k, 0) + v
    for k in ELEM:                                                           # награды кампании: в route.py их ключи такие же
        t[k] = t.get(k, 0) + (10 if k in done else 0) - penalty(act)
    return t


def need(lvl): return 0 if lvl < 10 else 20 if lvl < 16 else 30 if lvl < 33 else 35 if lvl < 46 else 45 if lvl < 54 else 55 if lvl < 65 else 75   # уже после штрафа


def attrs(g, cls, key, lvl):
    """Характеристики от класса, вещей и крупных узлов; отдельно число узлов «+5 к любой», взятых к этому уровню."""
    a = dict(zip(ATTR, BASE.get(cls, (7, 7, 7)))); free = 0
    for i in worn(g).values():
        for k in a: a[k] += i["st"].get(k, 0)
    for q in tv.PLANS.get(key, ()):
        if q[1] > lvl: continue
        n = tv.NODES[q[0]]
        if n[2] == "a": free += 1; continue
        s = {}; [stat(p.strip(), s) for p in n[4].split(";")]
        for k in a: a[k] += s.get(k, 0)
    return a, free


try: ASK = live.load("attrs.json")                                           # сколько характеристик просят камни умений и основы вещей, собирает make_attrs.py
except (OSError, ValueError): ASK = {"gems": {}, "bases": {}}
COST = {100: 1.7, 75: 1.31, 60: 1.07, 50: .911, 40: .74, 34: .63, 33: .62, 25: .49}      # требование камня: 4 + столько за уровень (poe2db); поддержка просит +5
def ask(p, lvl): return round(4 + COST.get(p, p * .0171) * lvl) if p else 0


def wants(key, lvl, g=()):
    """Чему в сборке нужны характеристики на этом уровне: [(вес, {характеристика: число}, что просит)]. g: записанные вещи, у них требования точные."""
    out = []; own, arm = gun(key); g = g or {}; have = {i["cat"]: i for i in worn(g).values()}
    row = lambda n: next((r for r in reversed(ASK["bases"].get(n, ())) if r[0] <= lvl), None)
    for i in worn(g).values():
        if i["req"]: out.append((12, {k: i["req"].get(k, 0) for k in ATTR}, i["name"]))
    for name, cat, _ in () if bare(key, lvl) else own:
        r = row(cat)
        if r: out.append((3 if cat.startswith("weapon") else 1, dict(zip(ATTR, r[1:])), name.lower()))
    for piece in ("Нагрудник", "Шлем", "Перчатки", "Сапоги") if arm else ():
        r = row(f"{piece} {arm}")
        if r: out.append((.5, dict(zip(ATTR, r[1:])), piece.lower()))
    st = [s for s in plan(key)["stages"] if s[0] <= lvl and s[2]]; last = {}; order = []
    for n, s in enumerate(st):
        for gem, sup, *_ in s[2]: last[gem] = (n, s[0], sup or last.get(gem, ("", "", ""))[2]); order = [gem] + [o for o in order if o != gem]
    sup = dict.fromkeys(ATTR, 0)
    for gem, (n, at, ss) in last.items():
        w = ASK["gems"].get(gem); new = n >= len(st) - 2                    # камни последних двух этапов растут с тобой, про старые так сказать нельзя
        if w and not w[3]: out.append((2 if new and gem == st[-1][2][0][0] else 1 if new else .5, {k: ask(p, lvl if new else at) for k, p in zip(ATTR, w)}, f"«{gem}»"))
        for x in re.sub(r" \(с \d+ ур\.\)", "", ss).split(", ") if new else ():
            w = ASK["gems"].get(x)
            if w and w[3]:
                for k, p in zip(ATTR, w): sup[k] += 5 if p == max(w[:3]) else 0
    if any(sup.values()): out.append((1, sup, "камни поддержки"))
    return out


def picks(key, cls, lvl, g=None, taken=None, chosen=None):
    """Что брать в узлах «+5 к любой характеристике»: {узел: (характеристика, почему)}. Смотрим на требования сборки на уровне узла.
    chosen: что игрок взял на самом деле. Записанные вещи учитываем только для узлов, которые ещё впереди."""
    P = [q for q in tv.PLANS.get(key, ()) if not tv.NODES[q[0]][5]]; chosen = chosen or {}; a = dict(zip(ATTR, BASE.get(cls, (7, 7, 7)))); out = {}; memo = {}
    on = lambda q: q[0] in taken if taken is not None else q[1] <= lvl
    P = [q for q in P if on(q)] + [q for q in P if not on(q)]; worn_ = {k: sum(i["st"].get(k, 0) for i in worn(g).values()) for k in ATTR} if g else {}
    for q in P:
        n = tv.NODES[q[0]]
        if n[2] != "a":
            s = {}
            for p in n[4].split(";"): stat(p.strip(), s)
            for k in ATTR: a[k] += s.get(k, 0)
            continue
        real = bool(g) and not on(q); have = {k: a[k] + worn_.get(k, 0) * real for k in ATTR}; at = q[1] if on(q) else max(q[1], lvl); best = None
        for L in (at, at + 8, at + 20, 65, 90):                               # на этом уровне всего хватает — смотрим, что понадобится дальше
            if L < at: continue
            L = min(L, 90)
            if (L, real) not in memo: memo[L, real] = wants(key, L, g if real else None)
            W = memo[L, real]; sc = {k: sum(w * (r[k] - have[k]) / r[k] for w, r, _ in W if r[k] > have[k]) for k in ATTR}
            if max(sc.values()) > 0:
                k = max(sc, key=sc.get); w, r, who = max((x for x in W if x[1][k] > have[k]), key=lambda x: (x[0], x[1][k])); best = k, f"{who} — нужно {r[k]} {GEN[k]}" + (f" к {L} ур." if w < 5 else ""); break
        if not best:
            tot = {k: sum(w * r[k] for w, r, _ in memo[90, real]) for k in ATTR}; best = max(tot, key=tot.get), "главная для этой сборки"
        if q[0] in chosen: best = chosen[q[0]], "так ты выбрал"
        out[q[0]] = best; a[best[0]] += 5
    return out


def attribute(g, cls, key, lvl, taken=None, chosen=None):
    """Какую характеристику брать в ближайшем узле «+5 к любой»: (текст, чего не хватает вещам сверх взятых узлов)."""
    P = picks(key, cls, lvl, g, taken, chosen); on = lambda q: q[0] in taken if taken is not None else q[1] <= lvl
    A = [q for q in tv.PLANS.get(key, ()) if q[0] in P]; have, _ = attrs(g or {}, cls, key, lvl); lack = {}
    for q in A:
        if on(q): have[P[q[0]][0]] += 5
    for i in (g or {}).values():
        for k in ATTR: lack[k] = max(lack.get(k, 0), i["req"].get(k, 0) - have[k])
    n = next((P[q[0]] for q in A if not on(q)), None)
    return (f"В «+5 к характеристике» бери {ACC[n[0]]}: {n[1]}" if n else "Все узлы «+5 к характеристике» по сборке уже взяты"), {k: round(v) for k, v in lack.items() if v > 0}


def holes(g, cls, key, lvl, done=(), act=1):
    """Слабые места по вещам: [(вид, текст)]."""
    if len(worn(g)) < 4: return []
    t, n, out = total(g, done, act), need(lvl), []
    low = sorted((round(t.get(k, 0)), k) for k in ELEM)
    for v, k in low:
        if v < n: out.append((k, f"{ELEM[k].capitalize()}: {v}%, нужно {n}%"))
    b = g.get("Сапоги")
    if b and b["st"].get("speed", 0) < min(speed(lvl), 10): out.append(("speed", "Сапоги без скорости бега"))
    for s in ("Оружие", *ARMOUR, "Кольцо 1", "Кольцо 2"):
        if s == "Оружие" and bare(key, lvl): continue
        if s not in g: out.append(("empty", f"Не записано: {s.lower()}"))
        elif lvl - g[s]["req"].get("lvl", 1) >= 15 and g[s]["rar"] != "Уникальный": out.append(("old", f"{s}: вещь {g[s]['req'].get('lvl', 1)} ур., пора менять"))
    return out


def wrong(key, g):
    """Оружие не для этой сборки: текст или None."""
    w = g.get("Оружие"); own = [n for n, *_ in gun(key)[0] if n not in OFF and n != "Ловушка"]
    if not w or not own or w["cat"] in own or near(key) in BARE or key == "Монах2": return None
    return f"Сборке нужно: {' или '.join(own).lower()}. У тебя {w['cat'].lower()}"


HOLD = [("боевым посохом", "Боевой посох"), ("булав", "булава"), ("лук", "Лук"), ("копь", "Копьё"), ("самострел", "Самострел"), ("меч", "меч"), ("кинжал", "Кинжал"), ("талисман", "Талисман")]
def idle(node, g):
    """Крупный узел работает только с оружием, которого на игроке нет."""
    have = [i["cat"].lower() for s, i in g.items() if s.startswith(("Оружие", "Вторая"))]
    if not any(s.startswith("Оружие") for s in g): return None
    for w, c in HOLD:
        if re.search(r"\b" + w, node[4].lower()) and not any(c.lower() in h for h in have): return f"Узел работает с оружием «{c.lower()}», у тебя {have[0]}"


def detour(key, lvl, g, cls, done=(), act=1, got=None):
    """Крупный узел рядом с уже взятыми, который закрывает дыру в сопротивлениях: (узлы пути, текст)."""
    bad = [h[0] for h in holes(g, cls, key, lvl, done, act) if h[0] in ELEM]
    if not bad: return None
    plan = {q[0] for q in tv.PLANS.get(key, ())}; have = {i for i in got if not tv.NODES[i][5]} if got else {q[0] for q in tv.PLANS.get(key, ()) if q[1] <= lvl and not tv.NODES[q[0]][5]}
    best, prev, ring, seen = [], {}, list(have), set(have)
    for d in range(1, 4):                                                      # дальше трёх узлов крюк ради пары процентов не окупается
        nxt = []
        for u in ring:
            for v in sorted(tv.LINK.get(u, ())):
                n = tv.NODES[v]
                if v in seen or n[5] or n[2] in ("s", "j"): continue
                seen.add(v); prev[v] = u; nxt.append(v)
                if n[2] != "n" or idle(n, g): continue
                s = {}; [stat(p.strip(), s) for p in n[4].split(";")]; gain = sum(s.get(k, 0) for k in bad)
                if gain >= 3: best.append((gain / d, gain, v))
        ring = nxt
    if not best: return None
    _, gain, v = max(best); p = [v]
    while prev[p[-1]] not in have: p.append(prev[p[-1]])
    return p[::-1], ("Возьми пораньше: " if v in plan else "Можно добрать рядом: ") + f"«{tv.NODES[v][3]}», +{gain:g}% в сумме за {len(p)} узл"


def weights(key):
    cast = caster(key); arm = gun(key)[1]
    w = dict(life=1, fire=1, cold=1, light=1, chaos=1, speed=4, spirit=1, str=.3, dex=.3, int=.3, mana=.2, ar=.1, ev=.1, es=.2)
    if arm: w[arm] = {"es": 1, "ar": .3, "ev": .3}[arm]
    if kind(key) == "m": w.update(minion=30, lvl=5, spell=.2)
    elif cast: w.update(lvl=25, spell=1, cast=2, cold_dmg=1 if key in ICE else 0)
    else: w.update(dps=1.5, aspd=2)
    return w


def compare(key, cls, lvl, g, it, where):
    """Новая вещь против надетой: (вердикт, цвет, [(текст, знак)], [предупреждения])."""
    old = g.get(where); a, b = it["st"], old["st"] if old else {}; w = weights(key); diff = []; sc = 0
    for k in NAME:
        d = a.get(k, 0) - b.get(k, 0)
        if abs(d) >= .5 and w.get(k): diff.append((abs(d) * w.get(k, 0), f"{d:+.0f}{'%' if k in PCT else ''} {NAME[k]}", d > 0)); sc += d * w.get(k, 0)
    warn = []; new = {**g, where: it}; have, free = attrs(new, cls, key, lvl)
    if it["req"].get("lvl", 0) > lvl: warn.append(f"Надеть можно с {it['req']['lvl']} ур.")
    for k in ATTR:
        short = it["req"].get(k, 0) - have[k]
        if short > free * 5: warn.append(f"Не хватит {GEN[k]}: примерно {round(short - free * 5)}")
        elif short > 0: warn.append(f"Нужно {-(-round(short) // 5)} узл. характеристики на {ACC[k]}")
        for s, i in worn(g).items():                                          # снятая вещь могла держать другую
            if s != where and i["req"].get(k, 0) > have[k] + free * 5: warn.append(f"Без старой вещи не хватит {GEN[k]} на {s.lower()}")
    x = wrong(key, {"Оружие": it}) if where == "Оружие" else None
    if x: warn.append(x)
    if not old: v = ("Слот пуст, надевай", 1)
    else: t = max(4, .06 * sum(abs(b.get(k, 0)) * w.get(k, 0) for k in b)); v = ("Лучше надетой", 1) if sc > t else ("Хуже надетой", -1) if sc < -t else ("Примерно то же", 0)
    if x: v = ("Не для этой сборки", -1)
    return v[0], v[1], [(t, up) for _, t, up in sorted(diff, reverse=True)], list(dict.fromkeys(warn))


def brief(i):
    """Коротко, что даёт вещь."""
    return ", ".join(f"{NAME[k]} {i['st'][k]:g}{'%' if k in PCT else ''}" for k in NAME if i["st"].get(k))
