"""Сам ищет улучшения: раз в 20 минут проверяет на сайте торговли поиски вкладки «Рынок» и сравнивает
самые дешёвые предложения с надетым — так же, как при Ctrl+C. Нашёл вещь лучше надетой в пределах бюджета — письмо.
Ничего не покупает: открывает поиск, покупает игрок."""
import json, os, re, threading, time, urllib.parse
import gear, pricewatch, wishes

EVERY = 1200
RAR = {0: "Обычный", 1: "Волшебный", 2: "Редкий", 3: "Уникальный"}
MARK = re.compile(r"\[(?:[^|\]]*\|)?([^\]]*)\]")


def text(item):
    """Вещь из ответа сайта торговли в виде текста из игры: дальше её разбирает gear.parse."""
    clean = lambda t: MARK.sub(r"\1", t)
    L = ["Класс предмета: —", f"Редкость: {RAR.get(item.get('frameType'), 'Редкий')}"] + [x for x in (item.get("name"), item.get("typeLine")) if x] + ["--------"]
    for p in item.get("properties") or []:
        v = (p.get("values") or [[None]])[0][0]
        if v is not None: L.append(f"{clean(p['name'])}: {v}")
    req = [f"Уровень {v[0][0]}" if clean(r["name"]).startswith("Уров") else f"{v[0][0]} {clean(r['name'])}" for r in item.get("requirements") or [] for v in [r.get("values") or [[0]]]]
    if req: L += ["--------", "Требуется: " + ", ".join(req)]
    for k in ("implicitMods", "runeMods", "enchantMods", "explicitMods", "fracturedMods", "desecratedMods", "craftedMods"):
        if item.get(k): L += ["--------"] + [clean(m) + ("" if k == "explicitMods" else f" ({k[:-4]})") for m in item[k]]      # пометки как в игре
    return "\n".join(L)


class Finder:
    """jobs: [(название, ссылка поиска)]; в self.news — находки: dict(slot, name, diff, price, url, id, query)."""
    def __init__(self, watch, path=None):
        self.w, self.news, self.skip, self.next, self.busy, self.lock = watch, [], set(), time.time() + 120, False, threading.Lock()
        self.seen = set(); self.path, self.found = path, {}                         # персонаж:слот -> последняя находка, живёт неделю (для вкладки «Рынок»)
        try:
            with open(path, encoding="utf8") as f: d = json.load(f)
            self.found = {k: v for k, v in d["found"].items() if time.time() - v["ts"] < 7 * 86400 and v["name"] and v["slot"] and v["url"]}; self.skip = set(d["skip"])
        except (OSError, TypeError, ValueError, KeyError, AttributeError): pass

    def save(self):
        if not self.path: return
        with self.lock: b = json.dumps({"found": self.found, "skip": list(self.skip)[-300:]}, ensure_ascii=False)
        try:
            with open(self.path + ".tmp", "w", encoding="utf8") as f: f.write(b)
            os.replace(self.path + ".tmp", self.path)
        except OSError: pass

    def mine(self, who):
        """Находки персонажа, свежие сверху."""
        with self.lock: return sorted((f for f in self.found.values() if f.get("who", "") == who), key=lambda f: -f["ts"])

    def forget(self, f):
        """Не надо: убрать и больше эту вещь не предлагать."""
        with self.lock: self.skip.add(f["id"]); self.found = {k: v for k, v in self.found.items() if v["id"] != f["id"]}
        self.save()

    def drop(self, name, who):
        """Условия поиска поменяли: прежняя находка больше не ответ, сначала ищем другую."""
        with self.lock:
            old = {k: f for k, f in self.found.items() if f.get("search") == name and f.get("who", "") == who}
            self.seen |= {f["id"] for f in old.values()}; self.found = {k: f for k, f in self.found.items() if k not in old}; self.news = [f for f in self.news if f.get("search") != name]
        self.save()

    def due(self, now): return not self.busy and now >= self.next

    def start(self, jobs, key, cls, lvl, worn, who="", extra=False):
        self.busy = True
        if not extra: self.next = time.time() + EVERY
        threading.Thread(target=self.run, args=(jobs, key, cls, lvl, dict(worn), who), daemon=True).start()

    def run(self, jobs, key, cls, lvl, worn, who=""):
        try:
            for name, url in jobs:
                if self.w.stop.is_set(): return
                try: self.one(name, url, key, cls, lvl, worn, who)
                except Exception: pass                          # странный ответ — пропускаем, в следующий раз снова
        finally: self.busy = False

    def one(self, name, url, key, cls, lvl, worn, who=""):
        c = pricewatch.offer(url)
        if not c or not c.get("query"): return
        lg = c["league"]; q = {**c["query"], "sort": {"price": "asc"}}
        code, d = self.w.trade("ru", f"/api/trade2/search/poe2/{urllib.parse.quote(lg)}", q)
        if code != 200 or not isinstance(d, dict) or not d.get("result"): return
        sid, ids = d.get("id"), [i for i in d["result"][:10] if i not in self.skip][:8]
        if not ids: return
        code, d = self.w.trade("ru", f"/api/trade2/fetch/{','.join(ids)}?query={sid}&realm=poe2", kind="fetch")
        if code != 200 or not isinstance(d, dict): return
        for x in sorted(d.get("result") or [], key=lambda x: (x or {}).get("id") in self.seen):      # уже показанное до смены условий — последним
            t = text((x or {}).get("item") or {}); it = gear.parse(t)
            if not it: continue
            slot = gear.slot(worn, it, ())
            if slot not in worn: continue                     # надетое в этом слоте не знаем — сравнивать не с чем
            v, sg, diff, warn = gear.compare(key, cls, lvl, worn, it, slot)
            if sg <= 0 or warn: continue
            p = ((x.get("listing") or {}).get("price") or {})
            try: price = self.w.ex(lg, float(p["amount"]), p["currency"])
            except (KeyError, TypeError, ValueError): price = None
            f = dict(id=x.get("id"), slot=slot, name=it["name"], verdict=v, diff=[t for t, up in diff if up], price=price, league=lg, who=who, query=self.like(t, c["query"]), ts=time.time(),
                     url=f"{pricewatch.TRADE['ru']}/trade2/search/poe2/{urllib.parse.quote(lg)}/{sid}", search=name)
            with self.lock:
                new = self.found.get(f"{who}:{slot}", {}).get("id") != f["id"]; self.found[f"{who}:{slot}"] = f
                if new: self.news.append(f)
            self.save()
            return                                              # самое дешёвое из лучших — достаточно

    @staticmethod
    def like(t, q):
        """Поиск «такая же или лучше»; не вышло — тот поиск, которым вещь нашлась."""
        try: st = q["query"]; return wishes.like(t, st["status"]["option"], ((st.get("filters") or {}).get("req_filters") or {}).get("filters", {}).get("lvl", {}).get("max")) or q
        except Exception: return q
