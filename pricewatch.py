"""Слежение за ценами: поиски сайта торговли, уникальные вещи, валюта и прочее с обмена poe.ninja.
Работает в своём потоке. Сайт торговли опрашивает редко (один поиск раз в 10 минут) и в пределах лимитов, которые сайт сам сообщает.
Ничего не покупает и не пишет: только смотрит самые дешёвые предложения. О себе и о персонаже ничего не отправляет."""
import gzip, json, os, re, threading, time, urllib.error, urllib.parse, urllib.request
import exchange, live

UA = "poe2-helper/1.0 (price watch)"
TRADE = {"ru": "https://ru.pathofexile.com", "www": "https://www.pathofexile.com"}
NINJA = "https://poe.ninja/poe2/api/economy/exchange/current/overview?league={}&type={}"
TYPES = ("Currency", "Fragments", "Runes", "Essences", "SoulCores", "Idols", "Abyss", "UncutGems", "LineageSupportGems", "Expedition", "Ritual", "Delirium", "Breach", "Verisium")
EVERY, NINJA_EVERY, GAP = 600, 900, 3          # поиск раз в 10 минут, poe.ninja раз в 15, между запросами к сайту не меньше 3 секунд
LONG = 60                                      # ждать разрешения сайта дольше минуты не заставляем: скажем и проверим позже
STEPS = [1, 2, 3, 5, 7, 10, 15, 20, 30, 50, 70, 100, 150, 200, 300, 500, 700, 1000, 1500, 2000, 3000, 5000, 7000, 10000]
try: NAMES = live.load("pricewatch_ru.json")
except (OSError, ValueError): NAMES = {"uniques": {}, "items": {}}
NAMES = {**NAMES, "uniques": live.even(NAMES["uniques"]), "items": live.even(NAMES["items"])}
RU = {en: ru for ru, en in NAMES["items"].items()}
LINK = re.compile(r"https?://(?:(ru|www)\.)?pathofexile\.com/trade2/search/poe2/([^/?#\s]+)(?:/([A-Za-z0-9]+))?/?(?:\?q=(\S+))?")


def real(v): return isinstance(v, (int, float)) and not isinstance(v, bool)


def offer(t):
    """Чем можно следить по тексту из буфера: ссылка на поиск, уникальная вещь, валюта. None — ничего."""
    if not t or len(t) > 20000: return None
    t = t.strip(); m = LINK.match(t)
    if m:
        host, league, sid, q = m[1] or "www", urllib.parse.unquote(m[2]), m[3], m[4]
        try: q = json.loads(urllib.parse.unquote(q)) if q else None
        except ValueError: q = None
        if not (sid or q): return None
        return dict(kind="trade", host=host, league=league, sid=sid, query=q, name="Поиск с сайта торговли", url=t)
    t = live.item(t)
    if not t: return None
    L = [l.strip() for l in t.splitlines() if l.strip()]; head = L[:L.index("--------")] if "--------" in L else L[:4]
    rar = next((l.split(":", 1)[1].strip() for l in head if l.startswith("Редкость:")), "")
    names = [l for l in head if not l.startswith(("Класс предмета:", "Редкость:"))]
    if not names: return None
    if rar.startswith("Уникальн") and names[0] in NAMES["uniques"]:
        en, bases = NAMES["uniques"][names[0]]
        base = next((b for b in bases if not b.startswith("Runemastered ")), bases[0]) if bases else None
        if any(b.startswith("Runemastered ") for b in bases) and len(names) > 1 and names[1].startswith("Рунномастерск"): base = next(b for b in bases if b.startswith("Runemastered "))
        return dict(kind="trade", host="www", league=None, sid=None, name=names[0], url=None,
                    query={"query": {"status": {"option": "securable"}, "name": en, **({"type": base} if base else {}), "stats": [{"type": "and", "filters": []}]}, "sort": {"price": "asc"}})
    n = names[-1]
    if n in NAMES["items"]: return dict(kind="ninja", en=NAMES["items"][n], name=n)
    return None


def same(a, b):
    """Одно и то же слежение: не добавлять дважды."""
    return key(a) == key(b)


def key(e):
    """Что именно отслеживается: имя для обмена, номер поиска из ссылки или сам запрос — как его добавили."""
    return e.get("orig") or json.dumps([e["kind"], e.get("en"), e.get("league"), e.get("sid") if not e.get("query") else e.get("query")], sort_keys=True, ensure_ascii=False)


def step(v, up):
    """Следующая круглая цена вверх или вниз."""
    if up: return next((s for s in STEPS if s > v + 1e-9), STEPS[-1])
    return next((s for s in reversed(STEPS) if s < v - 1e-9), 0) or None


class Limit:
    """Лимиты сайта торговли из его же заголовков X-Rate-Limit-*: ждём, пока не освободится."""
    def __init__(self): self.until = 0

    def wait(self, stop):
        while time.time() < self.until and not stop.is_set(): stop.wait(min(5, self.until - time.time()))
        self.until = max(self.until, time.time() + GAP)

    def read(self, h, code):
        h = {k.lower(): v for k, v in h.items()}                       # регистр заголовков у серверов разный
        now, wait = time.time(), 0
        for rule in (h.get("x-rate-limit-rules") or "").split(","):
            rule = rule.strip().lower()
            if not rule: continue
            lim, st = h.get(f"x-rate-limit-{rule}") or "", h.get(f"x-rate-limit-{rule}-state") or ""
            for a, b in zip(lim.split(","), st.split(",")):
                try: mx, per, _ = map(int, a.split(":")); cur, _, ban = map(int, b.split(":"))
                except ValueError: continue
                if ban: wait = max(wait, ban)
                elif cur >= mx - 1: wait = max(wait, per)                # следующий запрос упрётся в предел: переждём окно
        if code == 429:
            try: wait = max(wait, int(h.get("retry-after") or 60))
            except ValueError: wait = max(wait, 60)
        self.until = max(self.until, now + wait)


SOON = ("нет связи с сайтом", "сайт просит подождать — проверю позже")


class Watch:
    """Список слежения. Поток проверяет цены; помощник раз в полсекунды забирает новости из self.news."""
    def __init__(self, path, league=lambda: "Conquerors of Wraeclast", get=None, sell=lambda: ""):
        self.sell = sell; self.path, self.league, self.lock, self.news, self.stop = path, league, threading.Lock(), [], threading.Event()
        self.get = get or self._get; self.tlock = threading.Lock(); self.lim = {"search": Limit(), "fetch": Limit()}; self.ninja, self.nfresh, self.nwait, self.thread = {}, {}, {}, None; self.cx = exchange.Exchange(lambda u: self.get(u), os.path.join(os.path.dirname(path), "exchange.json"))
        self.items, self.flock = [], threading.Lock()
        for n, e in enumerate(live.read(path).get("items") or []):
            if isinstance(e, dict) and (e.get("en") if e.get("kind") == "ninja" else e.get("kind") == "trade" and (e.get("query") or e.get("sid"))):      # чего не хватает — по умолчанию
                self.items.append({"id": f"old{n}", "name": "Поиск", "league": league(), "target": None, "err": "", "fired": False, **e, "hist": e.get("hist") or [], "last": e.get("last") or 0})

    # --- список
    def save(self):
        with self.flock:                                               # пишут и окно, и поток проверки
            with self.lock: d = json.dumps({"items": self.items}, ensure_ascii=False)
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path + ".tmp", "w", encoding="utf8") as f: f.write(d)
                os.replace(self.path + ".tmp", self.path)
            except OSError: pass                                       # файл держит антивирус: запишем в следующий раз, поток проверки падать не должен

    def add(self, c):
        """Добавить из offer(). Возвращает запись (новую или уже бывшую)."""
        with self.lock:
            old = next((e for e in self.items if same(e, c)), None)
            if old: return old
            c = {**c, "league": c.get("league") or self.league()}; c["orig"] = key(c)
            old = next((e for e in self.items if same(e, c)), None)
            if old: return old
            e = {**c, "id": f"{time.time():.3f}", "hist": [], "target": None, "last": 0, "err": "", "fired": False, "sold": self.sell(), "paid": bool(c.get("sid") or "?q=" in (c.get("url") or "") and c.get("name") == "Поиск с сайта торговли")}      # вставленная ссылка — со своими условиями
            self.items.append(e)
        self.save(); self.kick(); return e

    def drop(self, i):
        with self.lock: self.items = [e for e in self.items if e["id"] != i]
        self.save()

    def aim(self, i, up, one=1):
        """one — цена сферы, в которой игрок смотрит цены: цель меняется круглыми числами в ней. Цель: сообщить, когда цена опустится до неё. Первое нажатие ставит ближайшую круглую цену ниже нынешней."""
        with self.lock:
            e = next((e for e in self.items if e["id"] == i), None)
            if not e: return
            now = e["hist"][-1][1] if e["hist"] else None
            t = step((e["target"] if e["target"] is not None else now or 0) / one, up); e["target"] = t and t * one       # первое нажатие: шаг от нынешней цены
            e["fired"] = bool(e["target"] and now is not None and now <= e["target"])     # уже дешевле цели — не кричим сразу
        self.save()

    def eff(self, e):
        """Запрос, который уйдёт на сайт: сферы общие, если для этого поиска игрок не выбрал свои."""
        import wishes
        return wishes.pay(e["query"], self.sell()) if e.get("query") and not e.get("paid") else e.get("query")

    def turn(self):
        """Общие сферы сменились: проверить заново. Прежние цены — за другие сферы, их откладываем и вернём вместе с выбором."""
        with self.lock:
            for e in self.items:
                if e["kind"] != "trade" or e.get("paid"): continue
                H = e.setdefault("hists", {}); H[e.get("sold", "")] = e["hist"]; e["sold"] = self.sell()
                e.update(hist=H.pop(e["sold"], []), url=None, total=None, got=None, near=None, last=0, err="", fired=False, here=None, after=time.time() + 2, rev=e.get("rev", 0) + 1)
        self.save()

    def edit(self, i, q):
        """Поменять сам поиск. Прежние цены были для другого поиска, их забываем; проверка — через пару секунд, когда игрок закончит нажимать."""
        with self.lock:
            e = next((e for e in self.items if e["id"] == i), None)
            if not e: return
            e.setdefault("first", e.get("query")); import wishes; e.update(query=q, paid=wishes.sell(q) != self.sell(), sold=self.sell(), hists={}, sid=None, url=None, total=None, hist=[], last=0, err="", fired=False, src=e.get("lot") or e.get("src"), lot=None, got=None, near=None, after=time.time() + 2, rev=e.get("rev", 0) + 1)
        self.save()

    def price(self, e): return e["hist"][-1][1] if e.get("hist") else None

    def div(self, league):
        """Сколько сфер возвышения стоит божественная сфера."""
        t = self.ninja.get((league, "Currency"), {}); ex, dv = t.get("exalted"), t.get("divine")
        return dv["v"] / ex["v"] if ex and dv and ex["v"] else None

    def rate(self, league, cur, game=False):
        """Сколько сфер возвышения стоит сфера cur: poe.ninja, а нет её — биржа в игре. game — наоборот, для цен самой биржи."""
        if cur == "exalted": return 1
        en = {"divine": "Divine Orb", "chaos": "Chaos Orb"}.get(cur)
        if not en: return None
        t = self.ninja.get((league, "Currency"), {}); e, v = t.get("exalted"), t.get(cur); n = v["v"] / e["v"] if e and v and e["v"] else None
        c = self.cx.price(league, en); c = c[0] if c and (c[1] >= exchange.FEW or not n) else None
        return (c or n if game else n or c) or None

    # --- сеть
    def _get(self, url, data=None):
        """(код, заголовки, тело) — тело уже разобранный JSON или None."""
        r = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                   headers={"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip", **({"Content-Type": "application/json"} if data is not None else {})})
        try:
            with urllib.request.urlopen(r, timeout=20) as f: b = f.read(); return f.status, dict(f.headers), json.loads((gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode("utf8") or "null")
        except urllib.error.HTTPError as x:
            try: b = x.read(); body = json.loads((gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode("utf8") or "null")
            except (OSError, EOFError, ValueError): body = None
            return x.code, dict(x.headers or {}), body
        except (OSError, EOFError, ValueError): return 0, {}, None

    def table(self, league, kind):
        """Цены обмена poe.ninja: {id: {"v": цена в божественных, "name", "slug"}}, по названию — тоже."""
        k = (league, kind)
        if time.time() - self.nfresh.get(k, 0) > NINJA_EVERY and time.time() > self.nwait.get(k, 0):
            code, _, d = self.get(NINJA.format(urllib.parse.quote(league), kind))
            t = {}
            try:
                names = {i["id"]: i for i in d["items"]}
                for l in d["lines"]:
                    i = names.get(l.get("id"))
                    v, w = l.get("primaryValue"), (l.get("sparkline") or {}).get("totalChange")
                    if i and real(v) and v > 0 and isinstance(i.get("name"), str): t[l["id"]] = {"v": v, "name": i["name"], "slug": i.get("detailsId"), "type": kind, "week": w if real(w) else None}
                for v in list(t.values()): t["name:" + v["name"]] = v
                good = code == 200
            except (KeyError, TypeError, ValueError, AttributeError): good = False     # непонятный ответ: потоки цен падать не должны
            if good: self.ninja[k] = t; self.nfresh[k] = time.time()
            else: self.nwait[k] = time.time() + 120                        # не ответил: спросим через пару минут
        return self.ninja.get(k)

    def ex(self, league, amount, cur):
        """Цена в сферах возвышения."""
        t = self.table(league, "Currency") or {}; a, b = t.get(cur), t.get("exalted")
        if cur == "exalted": return amount
        if a and b and b["v"]: return amount * a["v"] / b["v"]
        r = self.rate(league, cur, True); return amount * r if r else None       # poe.ninja молчит — по курсу биржи в игре

    def merge(self, league, en, n):
        """Цена штуки по двум источникам: n — с poe.ninja (или None), вторая — сделки биржи в игре.
        dict(one, ninja, cx, sold, apart) или None. Главная — биржа; расходятся больше чем вдвое — берём меньшую."""
        c = self.cx.price(league, en)
        if not c and not n: return None
        apart = bool(c and n and max(c[0] / n, n / c[0]) > 2)
        one = min(c[0], n) if apart else n if not c or n and c[1] < exchange.FEW else c[0]
        return dict(one=one, ninja=n, cx=c and c[0], sold=c and c[1], apart=apart)

    def check_ninja(self, e):
        self.cx.load()
        for kind in TYPES:
            t = self.table(e["league"], kind)
            v = t and t.get("name:" + e["en"])
            if v:
                ex = self.ex(e["league"], v["v"], "divine"); ex = ex and self.merge(e["league"], e["en"], ex)["one"]
                e["url"] = f"https://poe.ninja/poe2/economy/{e['league'].lower().replace(' ', '')}/{re.sub(r'(?<!^)(?=[A-Z])', '-', kind).lower()}/{v['slug']}"
                return (round(ex, 4), None) if ex else (None, "нет курса сферы возвышения")
        m = self.merge(e["league"], e["en"], None)
        return (round(m["one"], 4), None) if m else (None, "ни биржа, ни poe.ninja не знают этот предмет в этой лиге")

    def trade(self, host, path, data=None, kind="search"):
        with self.tlock:                                               # проверка цены и слежение — из разных потоков, лимиты общие
            lim = self.lim[kind]
            if lim.until - time.time() > LONG: return 429, None
            lim.wait(self.stop)
            code, h, d = self.get(TRADE[host] + path, data); lim.read(h, code); return code, d

    def check_trade(self, e):
        host, lg = e.get("host") or "www", e["league"]; q = e.get("query")
        if not q and e.get("sid"):                                       # своя ссылка: сам запрос лежит на сайте под номером поиска
            code, d = self.trade(host, f"/api/trade2/search/poe2/{urllib.parse.quote(lg)}/{e['sid']}")
            if code != 200 or not isinstance(d, dict) or not d.get("query"): return None, self.why(code, "не удалось прочитать поиск по ссылке")
            q = e["query"] = {"query": d["query"], "sort": d.get("sort") or {"price": "asc"}}
        q = {**self.eff(e), "sort": {"price": "asc"}}; host = self.host(q, host)
        code, d = self.trade(host, f"/api/trade2/search/poe2/{urllib.parse.quote(lg)}", q)
        if code != 200 or not isinstance(d, dict) or "result" not in d: return None, self.why(code, "сайт торговли не принял поиск")
        sid, ids, total = d.get("id"), d["result"][:10], d.get("total", len(d["result"]))
        if sid: e["sid"] = sid; e["url"] = f"{TRADE['ru']}/trade2/search/poe2/{urllib.parse.quote(lg)}/{sid}"
        e["total"] = total
        if e.get("lot"): e["here"] = True if e["lot"] in d["result"] else False if total <= len(d["result"]) else None      # та самая найденная вещь ещё продаётся?
        if not ids: e["got"] = []; self.similar(e, q); return None, "сейчас никто не продаёт"
        code, d = self.trade(host, f"/api/trade2/fetch/{','.join(ids)}?query={sid}&realm=poe2", kind="fetch")
        if code != 200 or not isinstance(d, dict): return None, self.why(code, "сайт торговли не отдал предложения")
        e["got"] = self.lots(e, q, d); got = [r["v"] for r in e["got"] if r["v"]]; self.similar(e, q)
        return (round(min(got), 2), None) if got else (None, "у предложений нет цены")

    @staticmethod
    def host(q, own="www"):
        """Где искать: русский сайт отвечает по-русски, и видно, чего вещи не хватает. Но названия он понимает только русские, а у нас они бывают английские."""
        t = str(q["query"].get("name") or "") + str(q["query"].get("type") or ""); return own if isinstance(q["query"].get("type"), dict) else "ru" if not t or re.search("[а-яё]", t, re.I) else "www"

    def lots(self, e, q, d):
        """Предложения сайта для показа: [{id, name, v, say, bad}]. Вещь, с которой начали, — в конце: ищут ведь другую."""
        import upgrade, wishes
        out = []
        for r in d.get("result") or []:
            p = ((r or {}).get("listing") or {}).get("price") or {}; i = (r or {}).get("item") or {}
            try: v = self.ex(e["league"], float(p["amount"]), p["currency"])
            except (KeyError, TypeError, ValueError): v = None
            M = [upgrade.mod(m)[0] for m in i.get("explicitMods") or []]
            try: say, bad = wishes.judge(q, upgrade.text(i)) if not M or re.search("[а-яё]", " ".join(M), re.I) else ("", [])      # ответ на английском со словарём не сверить
            except Exception: say, bad = "", []                         # вещь с непонятными свойствами всё равно показываем
            say = say or ", ".join(M[:3])
            raw = [p.get("amount"), p.get("currency")]; raw = raw if real(raw[0]) and isinstance(raw[1], str) else [None, None]
            out.append(dict(id=(r or {}).get("id"), name=str(i.get("name") or i.get("typeLine") or "Вещь"), v=v and round(v, 2), raw=raw, say=say, bad=bad))
        old = e.get("lot") or e.get("src"); return sorted(out, key=lambda r: r["id"] == old)

    def similar(self, e, q):
        """Точно подходящих мало — ищем похожие: без одного-двух свойств или чуть слабее. Раз в час, чтобы не тратить запросы."""
        import wishes
        seen = {r["id"] for r in e["got"]} | {e.get("lot"), e.get("src")}
        if len(seen - {None, e.get("lot"), e.get("src")}) >= 5: e["near"] = []; return
        if e.get("near") is not None and time.time() - e.get("ntime", 0) < 3600: e["near"] = [r for r in e["near"] if r["id"] not in seen]; return
        n = sum(len(g["filters"]) for g in q["query"].get("stats") or [] if g.get("type") == "and"); out, rev = [], e.get("rev", 0)
        for miss in ((0,) if n < 2 else (1, 2) if n > 3 else (1,)):
            z = wishes.loosen(q, miss)
            if not z or e.get("rev", 0) != rev: break
            path = urllib.parse.quote(e["league"]); host = self.host(z, e.get("host") or "www"); code, d = self.trade(host, f"/api/trade2/search/poe2/{path}", z)
            if code != 200 or not isinstance(d, dict): return
            ids = [i for i in d.get("result") or [] if i not in seen][:10]
            if not ids: continue
            url = f"{TRADE['ru']}/trade2/search/poe2/{path}/{d.get('id')}"; code, d = self.trade(host, f"/api/trade2/fetch/{','.join(ids)}?query={d.get('id')}&realm=poe2", kind="fetch")
            if code != 200 or not isinstance(d, dict): return
            out = self.lots(e, q, d); e["nurl"] = url
            if len(out) >= 3: break
        if e.get("rev", 0) == rev: e["near"], e["ntime"] = sorted(out, key=lambda r: (len(r["bad"]), r["v"] or 9e9)), time.time()

    @staticmethod
    def why(code, t):
        return {0: SOON[0], 429: SOON[1], 403: "сайт закрыл доступ", 404: "поиск не найден или устарел"}.get(code, t)

    def check(self, e):
        rev = e.get("rev", 0)
        try: v, err = self.check_ninja(e) if e["kind"] == "ninja" else self.check_trade(e)
        except Exception as x: v, err = None, f"ошибка: {type(x).__name__}"           # поток не должен падать из-за странного ответа
        with self.lock:
            if e.get("rev", 0) != rev: e.update(url=None, got=None, near=None, total=None); return             # пока проверяли, поиск поменяли
            e["last"], e["err"] = time.time(), err or ""
            if err in SOON and e["kind"] == "trade": e["last"] -= EVERY - 120         # нет связи или просят подождать: ещё раз через пару минут
            if v is None: return
            e["hist"] = (e["hist"] + [[int(time.time()), v, e.get("total")]])[-96:]
            t = e.get("target")
            if t and v <= t and not e["fired"]: e["fired"] = True; self.news.append((e["id"], e["name"], v, t))
            elif t and v > t: e["fired"] = False                       # снова подорожало — в следующий раз сообщим опять

    # --- поток
    def due(self):
        now = time.time()
        with self.lock: return [e for e in self.items if now - e["last"] >= (NINJA_EVERY if e["kind"] == "ninja" else EVERY) and now >= e.get("after", 0)]

    def kick(self): self.wake = True

    def run(self):
        self.wake = True
        while not self.stop.is_set():
            todo = self.due()
            for e in todo:
                if self.stop.is_set(): return
                self.check(e)
            if todo: self.save()
            self.wake = False
            for _ in range(30):                                        # раз в полминуты смотрим, не пора ли; новое слежение — сразу
                if self.stop.wait(1) or self.wake or self.due(): break

    def start(self):
        if not self.thread: self.thread = threading.Thread(target=self.run, daemon=True); self.thread.start()
