"""Своя проверка цены: разбирает вещь, скопированную в игре (Ctrl+C или Ctrl+Alt+C), и узнаёт цену.
Валюта, руны, эссенции, неогранённые камни и прочее с обмена — poe.ninja, мгновенно. Уникальные, редкие, волшебные вещи,
камни умений, путевые камни и таблички — самые дешёвые похожие предложения на сайте торговли.
Свойства вещей сопоставлены с сайтом по данным Exiled Exchange 2 (trade_ru.json)."""
import hashlib, itertools, json, re, statistics, threading, time, urllib.parse
import live, pricewatch

try: DATA = live.load("trade_ru.json")
except (OSError, ValueError): DATA = {"stats": {}, "bases": {}, "gems": {}}
STATS, BASES, GEMS = (live.even(DATA[k]) for k in ("stats", "bases", "gems"))
UNIQ = {ru: v for ru, v in pricewatch.NAMES["uniques"].items()}
TAGS = {" (implicit)": "implicit", " (rune)": "rune", " (enchant)": "enchant", " (desecrated)": "desecrated", " (crafted)": "crafted", " (fractured)": "fractured"}
CAT = {"Helmet": "armour.helmet", "Body Armour": "armour.chest", "Gloves": "armour.gloves", "Boots": "armour.boots", "Shield": "armour.shield", "Buckler": "armour.buckler",
       "Focus": "armour.focus", "Quiver": "armour.quiver", "Amulet": "accessory.amulet", "Ring": "accessory.ring", "Belt": "accessory.belt", "Bow": "weapon.bow",
       "Crossbow": "weapon.crossbow", "Wand": "weapon.wand", "Sceptre": "weapon.sceptre", "Staff": "weapon.staff", "Warstaff": "weapon.warstaff",
       "One Hand Mace": "weapon.onemace", "Two Hand Mace": "weapon.twomace", "Spear": "weapon.spear", "One Hand Sword": "weapon.onesword",
       "Two Hand Sword": "weapon.twosword", "One Hand Axe": "weapon.oneaxe", "Two Hand Axe": "weapon.twoaxe", "Dagger": "weapon.dagger", "Flail": "weapon.flail",
       "Talisman": "weapon.talisman", "TrapTool": "weapon.trap", "Charm": "flask.charm", "Flask": "flask", "Jewel": "jewel", "Targe": "armour.targe",
       "CrestShield": "armour.crestshield"}
LONG = sorted((b for b, v in BASES.items() if len(b) > 3 and v[1] in CAT), key=len, reverse=True)
PLATES = sorted((b for b, v in BASES.items() if v[1] in ("TowerAugment", "Relic")), key=len, reverse=True)      # плитки и реликвии: у волшебных имя тоже с приставкой
PROPS = re.compile(r"^(Требуется|Уровень предмета|Гнезда|Качество|Размер стопки|Броня|Уклонение|Энергетический щит|Рунический барьер|Дух|Уровень|Редкость)[^:]*: ")
HEADS = {"Собственное": "implicit", "Улучшение": "enchant", "Расколотое": "fractured", "Очернённое": "desecrated", "Ремесленное": "crafted"}      # заголовки { … } из Ctrl+Alt+C
# суммы, как их считает сайт: (шаблон строки, во сколько суммы, множитель)
EL = {"огню": "fire", "холоду": "cold", "молнии": "light"}
PSEUDO = {"life": "pseudo.pseudo_total_life", "mana": "pseudo.pseudo_total_mana", "res": "pseudo.pseudo_total_elemental_resistance", "chaos": "pseudo.pseudo_total_chaos_resistance",
          "str": "pseudo.pseudo_total_strength", "dex": "pseudo.pseudo_total_dexterity", "int": "pseudo.pseudo_total_intelligence", "speed": "pseudo.pseudo_increased_movement_speed"}
ATTR = {"силе": "str", "ловкости": "dex", "интеллекту": "int"}


def sums(t):
    """{сумма: множитель} для шаблона строки: «#% к сопротивлению огню и холоду» — 2 к сумме стихий."""
    if t == "# к максимуму здоровья": return {"life": 1}
    if t == "# к максимуму маны": return {"mana": 1}
    if t == "#% повышение скорости передвижения": return {"speed": 1}
    if t in ("#% к сопротивлению хаосу",): return {"chaos": 1}
    if t in ("#% к сопротивлению всем стихиям", "#% ко всем сопротивлениям стихиям"): return {"res": 3}
    m = re.match(r"^#% к сопротивлени(?:ю|ям) (огню|холоду|молнии)(?: и (огню|холоду|молнии))?$", t)
    if m: return {"res": len([g for g in m.groups() if g])}
    if re.match(r"^# ко? всем характеристикам$", t): return {"str": 1, "dex": 1, "int": 1}
    m = re.match(r"^# к (силе|ловкости|интеллекту)(?: и (силе|ловкости|интеллекту))?$", t)
    if m: return {ATTR[g]: 1 for g in m.groups() if g}
    return None


NUM = re.compile(r"(?<![\d)])[+-]?\d+(?:[.,]\d+)?(?:\((?:[^)]*)\))?")


def lines(t): return [l.strip() for l in t.replace("\r", "").split("\n")]


def parse(t):
    """Вещь из текста игры или None. Свойства: [(строка без чисел, [числа], вид)]."""
    t = live.item(t)
    if not t: return None
    L = lines(t); parts, cur = [], []
    for l in L:
        if l == "--------": parts.append(cur); cur = []
        elif l: cur.append(l)
    parts.append(cur); head = parts[0]
    cls = head[0].split(":", 1)[1].strip(); rar = next((l.split(":", 1)[1].strip() for l in head if l.startswith("Редкость:")), "")
    names = [l for l in head[1:] if not l.startswith("Редкость:")]
    it = dict(cls=cls, rar=rar, name=names[0] if names else "", base=names[-1] if names else "", stack=1, ilvl=0, lvl=0, tier=0, q=0,
              corrupt=any(l in ("Осквернено", "Дважды осквернено") for p in parts for l in p), unid=any(l.startswith("Неопознано") for p in parts for l in p), mods=[])
    for p in parts[1:]:
        for l in p:
            k, _, v = l.partition(": ")
            n = re.match(r"[+-]?\d[\d\s]*", v.replace("\xa0", " ")); n = int(re.sub(r"\s", "", n[0])) if n else 0
            if k == "Размер стопки": it["stack"] = int(re.sub(r"\D", "", v.split("/")[0]) or 1)
            elif k == "Уровень предмета": it["ilvl"] = n
            elif k == "Уровень" and not it["lvl"]: it["lvl"] = n
            elif k == "Уровень путевого камня": it["tier"] = n
            elif k == "Качество": it["q"] = n
    if not it["tier"]:
        m = re.search(r"\(Ур\. (\d+)\)", it["base"]); it["tier"] = int(m[1]) if m else 0
    for p in parts[1:]:
        if any(PROPS.match(l) for l in p): continue                          # «Броня увеличивается на…» — уже свойство, а не строка «Броня: 90»
        top = "explicit"
        for l in p:
            if l.startswith("{"): top = next((v for w, v in HEADS.items() if l[1:].strip().startswith(w)), "explicit"); continue
            kind = next((v for s, v in TAGS.items() if l.endswith(s)), top); l = next((l[:-len(s)] for s in TAGS if l.endswith(s)), l)
            st = stat(l)
            if st: it["mods"].append((*st, kind))
    return it


def stat(l):
    """(шаблон, значение, запись из STATS) для строки свойства или None."""
    vals = [m[0] for m in NUM.finditer(l)]
    bare = NUM.sub("#", l)
    nums = [float(re.sub(r"\(.*\)", "", v).replace(",", ".")) for v in vals]
    if bare in STATS:
        e = STATS[bare]; v = statistics.mean(nums) if nums else (e[3] if len(e) > 3 else None)
        if v is not None and len(e) > 2 and e[2] == 1: v = -v
        return bare, v, e
    sign = NUM.sub(lambda m: m[0][0] * (m[0][0] in "+-") + "#", l)      # у некоторых знак — часть текста
    if sign in STATS: return sign, abs(statistics.mean(nums)), STATS[sign]
    if l in STATS: e = STATS[l]; return l, (e[3] if len(e) > 3 else None), e
    for keep in [k for n in (1, 2, 3) for k in itertools.combinations(range(len(vals)), n)] if len(vals) < 6 else ():      # число — часть текста («в 2 раза», «за 6 секунд, до 5 раз»): оставляем как есть
        t = NUM.sub(lambda m, c=iter(range(99)): m[0] if next(c) in keep else "#", l)
        if t in STATS:
            e = STATS[t]; rest = [x for j, x in enumerate(nums) if j not in keep]
            return t, (statistics.mean(rest) if rest else None), e
    return None


def kind(it):
    """Как оценивать: ninja (обмен), unique, gem, waystone, tablet, gear (редкие и волшебные), base (обычные), None."""
    if it["rar"] == "Уникальный": return "unique"
    if it["base"].startswith("Неогранённ"): return "uncut"                    # игра пишет им редкость «Валюта»
    if it["rar"] == "Камень": return "gem"
    if it["tier"] and it["cls"].startswith("Путев"): return "waystone"
    if (stack_en(it) or "") in pricewatch.RU: return "ninja"
    b = BASES.get(it["base"]) or BASES.get(base_of(it))
    if b and b[1] in CAT and it["rar"] in ("Редкий", "Волшебный"): return "gear"
    if b and b[1] in CAT: return "base"
    if b: return "type"
    return None


def stack_en(it):
    """Английское имя для poe.ninja: валюта, руны и т.п.; неогранённые камни — с уровнем."""
    n = it["base"]
    if n.startswith("Неогранённ") and "(уровень" not in n: n = f"{n} (уровень {it['lvl']})"
    return pricewatch.NAMES["items"].get(n) or (BASES.get(n) or [None])[0]


def base_of(it):
    """База волшебной вещи: в имени приставка и окончание."""
    n = it["base"]; low = n.lower()
    if n in BASES: return n
    return next((b for b in (PLATES if "плитки" in it["cls"].lower() or "реликвии" in it["cls"].lower() else LONG) if b.lower() in low and re.search(r"(?<![а-яё])" + re.escape(b.lower()) + r"(?![а-яё])", low)), n)


def query(it, loose=0):
    """Запрос для сайта торговли. loose: сколько свойств можно не совпадать (0 — все)."""
    q = {"status": {"option": "securable"}, "stats": [{"type": "and", "filters": []}], "filters": {}}
    f = q["filters"]; k = kind(it)
    if k == "unique":
        if it["name"] not in UNIQ:                                      # неопознанная: известна только основа
            b = BASES.get(it["base"])
            if not b: return None
            q["type"] = b[0]; f["type_filters"] = {"filters": {"rarity": {"option": "unique"}}}; return {"query": q, "sort": {"price": "asc"}}
        en, bases = UNIQ[it["name"]]; base = next((b for b in bases if b.startswith("Runemastered ")) if it["base"].startswith("Рунномастерск") else (b for b in bases if not b.startswith("Runemastered ")), bases[0]) if bases else None
        q["name"] = en
        if base: q["type"] = base
        if it["corrupt"]: f["misc_filters"] = {"filters": {"corrupted": {"option": "true"}}}
    elif k == "gem":
        q["type"] = GEMS.get(it["base"]) or GEMS.get(it["name"])
        if not q["type"]: return None
        f["misc_filters"] = {"filters": {"gem_level": {"min": it["lvl"]}, **({"quality": {"min": it["q"]}} if it["q"] else {})}}
    elif k == "waystone":
        f["type_filters"] = {"filters": {"category": {"option": "map.waystone"}}}; f["map_filters"] = {"filters": {"map_tier": {"min": it["tier"], "max": it["tier"]}}}
    elif k in ("base", "type"):
        q["type"] = (BASES.get(it["base"]) or BASES[base_of(it)])[0]
        if k == "base": f["type_filters"] = {"filters": {"rarity": {"option": "normal"}}}; f["misc_filters"] = {"filters": {"ilvl": {"min": it["ilvl"]}}} if it["ilvl"] else {}
    elif k == "gear":
        b = BASES.get(it["base"]) or BASES[base_of(it)]
        f["type_filters"] = {"filters": {"category": {"option": CAT[b[1]]}, "rarity": {"option": "nonunique"}}}
        fl = []
        for sid, v, better in pick(it):
            lim = None if v is None else round(v * (.85 if v >= 0 else 1.15), 1)
            fl.append({"id": sid, **({"value": ({"min": lim} if better >= 0 else {"max": lim})} if lim is not None and better != 0 else {})})
        if loose and len(fl) > 1: q["stats"] = [{"type": "count", "value": {"min": max(1, len(fl) - loose)}, "filters": fl}]
        else: q["stats"][0]["filters"] = fl
        if it["corrupt"]: f["misc_filters"] = {"filters": {"corrupted": {"option": "true"}}}
    else: return None
    return {"query": q, "sort": {"price": "asc"}}


def pick(it):
    """Фильтры для поиска: [(номер свойства, значение, лучше: 1 больше, -1 меньше, 0 просто наличие)].
    Здоровье, сопротивления, характеристики, скорость — суммами со всех источников; остальное — явные свойства как есть."""
    tot, own = {}, {}
    for t, v, e, kd in it["mods"]:
        sm = sums(t) if v is not None else None
        if sm:
            for k, mul in sm.items(): tot[k] = tot.get(k, 0) + v * mul
        elif kd in ("explicit", "fractured", "desecrated", "crafted"):
            sid = e[0].get("explicit") or e[0].get(kd) or next(iter(e[0].values()))
            if sid in own and v is not None and own[sid][1] is not None: own[sid] = (sid, own[sid][1] + v, e[1])
            elif sid not in own: own[sid] = (sid, v, e[1])
    out = [(PSEUDO[k], round(v, 1), 1) for k, v in sorted(tot.items(), key=lambda q: -q[1]) if v > 0]
    return (out + list(own.values()))[:8]


def summary(prices):
    """(от, обычно): самая низкая и медиана первых предложений без явных приманок."""
    p = sorted(prices)
    if not p: return None, None
    while len(p) > 2 and p[0] < p[1] * .5: p = p[1:]                # «1 сфера» для приманки
    return p[0], round(statistics.median(p[:8]), 2)


class Checker:
    """Проверка цены в своём потоке. Результаты: self.res[ключ] = dict(state, ...); self.news — ключи готовых."""
    def __init__(self, watch):
        self.w, self.res, self.news, self.lock, self.tiers, self.busy = watch, {}, [], threading.Lock(), {}, set()

    def key(self, t): return hashlib.md5(t.strip().encode("utf8")).hexdigest()[:12]

    # --- без сети: то, что уже скачано
    def unit(self, en):
        """Цена штуки в сферах возвышения из уже скачанного (биржа и poe.ninja) или None."""
        lg = self.w.league(); ex = ((self.w.ninja.get((lg, "Currency")) or {}).get("exalted") or {}).get("v")
        v = ex and next(filter(None, ((self.w.ninja.get((lg, kind)) or {}).get("name:" + en) for kind in pricewatch.TYPES)), None)
        m = self.w.merge(lg, en, v["v"] / ex if v else None); return round(m["one"], 2) if m else None

    def warm(self):
        """Держать таблицы poe.ninja свежими: кнопки «+1» и стопки считаются без ожидания."""
        def run():
            while not self.w.stop.is_set():
                lg = self.w.league(); self.w.cx.load()
                with self.lock: self.news.append("ninja")                 # маркет игры уже можно показать, не дожидаясь poe.ninja
                for kind in pricewatch.TYPES:
                    if self.w.stop.is_set(): return
                    self.w.table(lg, kind)
                with self.lock: self.news.append("ninja")
                self.w.stop.wait(self.w.cx.pause())
        threading.Thread(target=run, daemon=True).start()

    def tier(self, t):
        """Обычная цена путевого камня ранга t (для затрат карты, если камень не скопировали). Ждать не заставляет."""
        if t <= 0: return None
        lg = self.w.league(); t0, t = t, (lg, t); v = self.tiers.get(t)
        if (not v or time.time() - v[0] > (7200 if v[1] else 900)) and t not in self.busy:      # не ответили — не долбим сайт, спросим через четверть часа
            self.busy.add(t)
            def run():
                r = dict(it=dict(tier=t0, cls="Путевые камни", rar="Обычный", base="", name="", stack=1, mods=[], corrupt=False, unid=False, ilvl=0, lvl=0, q=0), kind="waystone")
                try: self.trade(r, r["it"], lg)
                except Exception: pass
                self.tiers[t] = (time.time(), r.get("value") or (v and v[1]))
                self.busy.discard(t)
            threading.Thread(target=run, daemon=True).start()
        return v[1] if v else None

    def check(self, t, it=None):
        it = it or parse(t)
        if not it or it["unid"] and it["rar"] != "Уникальный": return None
        kd = kind(it)
        if kd == "base" or kd == "gear" and it["ilvl"] < (60 if it["rar"] == "Волшебный" else 50): return None      # дешёвое из кампании: не тратим лимиты сайта
        k = self.key(t)
        if k in self.res and self.res[k].get("state") != "error": return k
        self.res[k] = dict(state="wait", it=it, kind=kind(it), ts=time.time())
        threading.Thread(target=self.run, args=(k, self.res[k]), daemon=True).start(); return k

    def run(self, k, r):
        it = r["it"]; lg = self.w.league()
        try:
            if r["kind"] in ("ninja", "uncut"): self.ninja(r, it, lg)
            elif r["kind"]: self.trade(r, it, lg)
            else: r.update(state="none", why="такую вещь не оцениваю")
        except Exception as x: r.update(state="error", why=f"ошибка: {type(x).__name__}")
        with self.lock: self.news.append(k)
        for o in [o for o, v in list(self.res.items()) if time.time() - v["ts"] > 3600]: self.res.pop(o, None)

    def ninja(self, r, it, lg):
        en = stack_en(it); n = url = None; self.w.cx.load()
        for kind in pricewatch.TYPES:
            t = self.w.table(lg, kind); v = t and en and t.get("name:" + en)
            if v: n = self.w.ex(lg, v["v"], "divine"); url = f"https://poe.ninja/poe2/economy/{lg.lower().replace(' ', '')}/{re.sub(r'(?<!^)(?=[A-Z])', '-', kind).lower()}/{v['slug']}"; break
        m = self.w.merge(lg, en, n)
        if not m: return r.update(state="none", why="ни биржа, ни poe.ninja не знают цену")
        r.update(state="ok", one=round(m["one"], 2), value=round(m["one"] * it["stack"], 2), src="", two=m, **({"url": url} if url else {}))

    def trade(self, r, it, lg):
        for loose in (0, 1, 2) if r["kind"] == "gear" else (0,):
            q = query(it, loose)
            if not q: return r.update(state="none", why="такую вещь не оцениваю")
            code, d = self.w.trade("www", f"/api/trade2/search/poe2/{urllib.parse.quote(lg)}", q)
            if code != 200 or not isinstance(d, dict): return r.update(state="error", why=self.w.why(code, "сайт торговли не принял поиск"))
            if (d.get("total") or 0) >= 3 or loose == 2 or len(pick(it)) - loose <= 2: break
        sid, ids = d.get("id"), d.get("result", [])[:10]
        r.update(total=d.get("total", len(d.get("result", []))), url=f"{pricewatch.TRADE['ru']}/trade2/search/poe2/{urllib.parse.quote(lg)}/{sid}", loose=loose, query=q, src="аукцион (сайт торговли)")
        if not ids: return r.update(state="none", why="похожих не продают")
        code, d = self.w.trade("www", f"/api/trade2/fetch/{','.join(ids)}?query={sid}&realm=poe2", kind="fetch")
        if code != 200 or not isinstance(d, dict): return r.update(state="error", why=self.w.why(code, "сайт торговли не отдал предложения"))
        got = []
        for x in d.get("result") or []:
            p = ((x or {}).get("listing") or {}).get("price") or {}
            try: v = self.w.ex(lg, float(p["amount"]), p["currency"])
            except (KeyError, TypeError, ValueError): v = None
            if v: got.append(v)
        lo, mid = summary(got)
        if lo is None: return r.update(state="none", why="у предложений нет цены")
        r.update(state="ok", low=round(lo, 2), value=mid, one=mid)
