"""Вещи игрока. Понимает текст предмета, который игра сама кладёт в буфер по Ctrl+C.
Ничего не нажимает и не читает память игры. Текст, который не похож на предмет PoE 2, сразу отбрасывается."""
import json, os, re
import treeview as tv
from follow import near
from market import OWN as SLOT_OF, bare, life, res, speed
BASES = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gear_bases.json"), encoding="utf8"))
LONG = sorted(BASES, key=len, reverse=True)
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
    if not t or not t.lstrip().startswith("Класс предмета:") or len(t) > 8000: return None
    L = list(lines(t)); head = L[:L.index("--------")] if "--------" in L else L[:5]
    names = [l for l in head if not l.startswith(("Класс предмета:", "Редкость:"))]
    base = next((b for n in reversed(names) for b in LONG if b.lower() in n.lower()), None); cls = head[0].split(":", 1)[1].strip()
    if not base: return None
    rar = next((l.split(":", 1)[1].strip() for l in head if l.startswith("Редкость:")), ""); s, req, dmg, aps = {}, {}, 0, 0
    for l in L[len(head):]:
        k, _, v = l.partition(": ")
        if k == "Требуется" or k in ("Уровень", "Сила", "Ловкость", "Интеллект") and v[:1].isdigit():
            q = l if k != "Требуется" else v
            for rx, a in ((r"Уровень:?\s*(\d+)", "lvl"), (r"(\d+)\s*Сил|Сила:?\s*(\d+)", "str"), (r"(\d+)\s*Ловк|Ловкость:?\s*(\d+)", "dex"), (r"(\d+)\s*Инт|Интеллект:?\s*(\d+)", "int")):
                m = re.search(rx, q)
                if m: req[a] = int(next(x for x in m.groups() if x))
        elif k in ("Броня", "Уклонение", "Энергетический щит"): s[{"Б": "ar", "У": "ev", "Э": "es"}[k[0]]] = num(re.match(r"[\d\s.,]+", v)[0].strip(" ,."))
        elif k == "Атак в секунду": aps = num(re.match(r"[\d.,]+", v)[0])
        elif re.match(r"^(Физический урон|Урон от )", k) and re.match(r"\d+\s*[-–]", v): dmg += sum(sum(map(int, p)) / 2 for p in ((a, b) for a, b in re.findall(r"(\d+)\s*[-–]\s*(\d+)", v)))
        else: stat(l, s)
    if dmg and aps: s["dps"] = round(dmg * aps)
    flat = s.pop("es_flat", 0)
    if flat and "es" not in s: s["es"] = flat                                # на броне прибавка уже внутри общего числа
    return dict(name=names[0] if names else base, base=base, cat=BASES[base], rar=rar, req=req, st=s, cls=cls)


def slot(g, it, fresh=()):
    """Куда надеть. fresh: слоты, уже записанные в этом заходе."""
    c = it["cat"]; twice = next((s for s in fresh if g.get(s) == it), None)
    if twice: return twice                                                   # скопировал одну вещь два раза подряд
    if c == "Кольцо":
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


def attribute(g, cls, key, lvl):
    """Какую характеристику брать в узлах «+5 к любой»: (текст, чего не хватает)."""
    if not g: return "Характеристику бери главную для класса. Скопируй свои вещи, и подскажу точнее", {}
    a, free = attrs(g, cls, key, lvl); lack = {}; who = {}
    for s, i in g.items():
        for k in ATTR:
            d = i["req"].get(k, 0) - a[k]
            if d > lack.get(k, 0): lack[k], who[k] = round(d), s.rstrip(" 12").lower()
    if lack:
        k = max(lack, key=lack.get); n = -(-lack[k] // 5)
        return f"В «Характеристике» бери {ACC[k]}: {who[k]} просит {max(i['req'].get(k, 0) for i in g.values())}, без этих узлов у тебя {round(a[k])}. Всего {n} узл. на {ACC[k]}", lack
    b = BASE.get(cls, (7, 7, 7)); m = list(ATTR)[b.index(max(b))]
    return f"Вещам характеристик хватает, бери {ACC[m]}", {}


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
    w = g.get("Оружие"); own = [n for n, *_ in (SLOT_OF.get(near(key)) or SLOT_OF[key.rstrip("23")])[0] if n not in OFF and n != "Ловушка"]
    if not w or not own or w["cat"] in own or key.startswith("Монах"): return None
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
    cast = key.rstrip("23") in ("Ведьма", "Чародейка"); arm = (SLOT_OF.get(near(key)) or SLOT_OF[key.rstrip("23")])[1]
    w = dict(life=1, fire=1, cold=1, light=1, chaos=1, speed=4, spirit=1, str=.3, dex=.3, int=.3, mana=.2, ar=.1, ev=.1, es=.2)
    if arm: w[arm] = {"es": 1, "ar": .3, "ev": .3}[arm]
    if key in ("Ведьма2", "Чародейка2"): w.update(minion=30, lvl=5, spell=.2)
    elif cast: w.update(lvl=25, spell=1, cast=2, cold_dmg=1 if key == "Чародейка" else 0)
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
