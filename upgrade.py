"""Сам ищет улучшения: раз в 20 минут проверяет на сайте торговли поиски вкладки «Рынок» и сравнивает
самые дешёвые предложения с надетым — так же, как при Ctrl+C. Нашёл вещь лучше надетой в пределах бюджета — письмо.
Ничего не покупает: открывает поиск, покупает игрок."""
import re, threading, time, urllib.parse
import gear, pricewatch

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
        if item.get(k): L += ["--------"] + [clean(m) for m in item[k]]
    return "\n".join(L)


class Finder:
    """jobs: [(название, ссылка поиска)]; в self.news — находки: dict(slot, name, diff, price, url, id)."""
    def __init__(self, watch):
        self.w, self.news, self.skip, self.next, self.busy, self.lock = watch, [], set(), time.time() + 120, False, threading.Lock()
        self.found = {}                                         # слот -> последняя находка (для вкладки «Рынок»)

    def due(self, now): return not self.busy and now >= self.next

    def start(self, jobs, key, cls, lvl, worn):
        self.busy, self.next = True, time.time() + EVERY
        threading.Thread(target=self.run, args=(jobs, key, cls, lvl, dict(worn)), daemon=True).start()

    def run(self, jobs, key, cls, lvl, worn):
        try:
            for name, url in jobs:
                if self.w.stop.is_set(): return
                try: self.one(name, url, key, cls, lvl, worn)
                except Exception: pass                          # странный ответ — пропускаем, в следующий раз снова
        finally: self.busy = False

    def one(self, name, url, key, cls, lvl, worn):
        c = pricewatch.offer(url)
        if not c or not c.get("query"): return
        lg = c["league"]; q = {**c["query"], "sort": {"price": "asc"}}
        code, d = self.w.trade("ru", f"/api/trade2/search/poe2/{urllib.parse.quote(lg)}", q)
        if code != 200 or not isinstance(d, dict) or not d.get("result"): return
        sid, ids = d.get("id"), [i for i in d["result"][:10] if i not in self.skip][:8]
        if not ids: return
        code, d = self.w.trade("ru", f"/api/trade2/fetch/{','.join(ids)}?query={sid}&realm=poe2", kind="fetch")
        if code != 200 or not isinstance(d, dict): return
        for x in d.get("result") or []:
            it = gear.parse(text((x or {}).get("item") or {}))
            if not it: continue
            slot = gear.slot(worn, it, ())
            if slot not in worn: continue                     # надетое в этом слоте не знаем — сравнивать не с чем
            v, sg, diff, warn = gear.compare(key, cls, lvl, worn, it, slot)
            if sg <= 0 or warn: continue
            p = ((x.get("listing") or {}).get("price") or {})
            try: price = self.w.ex(lg, float(p["amount"]), p["currency"])
            except (KeyError, TypeError, ValueError): price = None
            f = dict(id=x.get("id"), slot=slot, name=it["name"], verdict=v, diff=[t for t, up in diff if up], price=price, league=lg, ts=time.time(),
                     url=f"{pricewatch.TRADE['ru']}/trade2/search/poe2/{urllib.parse.quote(lg)}/{sid}", search=name)
            with self.lock:
                if self.found.get(slot, {}).get("id") != f["id"]: self.found[slot] = f; self.news.append(f)
            return                                              # самое дешёвое из лучших — достаточно
