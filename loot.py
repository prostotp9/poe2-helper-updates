"""Лут трекер: что принесла каждая карта и во что она обошлась.
Источник добычи — вещи, скопированные в игре (Ctrl+C), и быстрые кнопки «+1» для валюты. Карты и время — из журнала игры.
На карте всё скопированное — добыча этой карты. В убежище в первые 10 минут после карты — тоже её добыча,
а путевые камни, плитки и фрагменты — затраты на следующую карту. Решение можно поменять кнопкой в карточке цены."""
import json, os, time
import live

AFTER = 600                          # сколько секунд после карты скопированное ещё считается её добычей
GAP = 2400                           # перерыв больше 40 минут — новая сессия
DEVICE = ("Путевые камни", "Плитки", "Обрывки карт", "Верховные ключи", "Прочие предметы карт", "Камни Разлома", "Начертанные Ультиматумы", "Журналы экспедиции", "Журнал экспедиции")      # так классы называет игра
QUICK = [("Сфера возвышения", "Exalted Orb", "возвышения"), ("Божественная сфера", "Divine Orb", "божественная"), ("Сфера хаоса", "Chaos Orb", "хаоса"),
         ("Сфера ваал", "Vaal Orb", "ваал"), ("Сфера отмены", "Orb of Annulment", "отмены"), ("Сфера царей", "Regal Orb", "царей")]
TIER0 = 64                           # уровень области = 64 + ранг путевого камня


class Loot:
    def __init__(self, path):
        self.path = path
        d = live.read(path); get = lambda k, kind: d[k] if isinstance(d.get(k), kind) else kind()
        self.maps, self.next, self.out = get("maps", dict), get("next", list), get("out", list)      # out: добыча вне карт

    def save(self):
        for s in sorted(self.maps, key=lambda s: self.maps[s]["t"])[:-500]: self.maps.pop(s)      # хватит последних 500 карт
        try: self.write()
        except OSError: pass                                            # файл держит антивирус: запишем в следующий раз

    def write(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf8") as f: json.dump({"maps": self.maps, "next": self.next[-20:], "out": self.out[-200:]}, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(self.path + ".tmp", self.path)

    # --- карты из журнала
    def sync(self, c, who="", now=None):
        """Карты персонажа из журнала. Вошли в новую карту — завести её и отдать ей отложенные затраты.
        Вышли из карты — запомнить время конца. Возвращает текущую карту или None."""
        if not c: return None
        now = now or time.time(); run = c.get("run"); cur = str(run[0]) if run else None
        for e in c.get("maps", [])[-30:]:
            s = str(e["s"])
            if s not in self.maps and s == cur:                       # карты до трекера не заводим
                self.maps[s] = dict(z=e["z"], n=e.get("n", ""), l=e.get("l", 0), t=now, sec=0, d=0, who=who, loot=[], cost=self.next); self.next = []
            m = self.maps.get(s)
            if m: m.update(n=e.get("n") or m["n"], sec=e.get("sec", 0), d=e.get("d", 0))
        if cur and cur in self.maps: self.maps[cur].pop("end", None)
        elif self.maps:
            m = max(self.maps.values(), key=lambda m: m["t"])
            if "end" not in m: m["end"] = now
        return self.maps.get(cur) if cur else None

    def last(self, now=None):
        """Последняя карта, если с её конца прошло меньше AFTER секунд."""
        now = now or time.time()
        if not self.maps: return None
        m = max(self.maps.values(), key=lambda m: m["t"])
        return m if m.get("end") and now - m["end"] < AFTER else None

    # --- добыча и затраты
    def add(self, rec, cur, now=None):
        """rec: dict(h, name, n, v, cls). cur: текущая карта (или None). Возвращает (куда: loot/cost/out, карта)."""
        now = now or time.time(); rec = {**rec, "ts": now}
        if cur is not None:
            if any(r["h"] == rec["h"] for r in cur["loot"]): return "dup", cur
            cur["loot"].append(rec); return "loot", cur
        m = self.last(now)
        if rec.get("cls") in DEVICE:
            if any(r["h"] == rec["h"] for r in self.next): return "dup", None
            self.next.append(rec); return "cost", None
        if m is not None:
            if any(r["h"] == rec["h"] for r in m["loot"]): return "dup", m
            m["loot"].append(rec); return "loot", m
        if any(r["h"] == rec["h"] for r in self.out[-50:]): return "dup", None
        self.out.append(rec); return "out", None

    def move(self, h, to, cur=None):
        """Переложить запись: в добычу карты, в затраты следующей карты или убрать совсем."""
        got = self.find(h)                                              # такая же стопка могла выпасть и на прошлых картах: их добычу не трогаем
        if not got: return
        l, rec = got; l[:] = [r for r in l if r is not rec]
        if to == "drop": return
        if to == "cost": self.next.append(rec)
        elif to == "loot":
            m = cur or self.last() or (max(self.maps.values(), key=lambda m: m["t"]) if self.maps else None)
            (m["loot"] if m else self.out).append(rec)

    def where(self, h):
        got = self.find(h)
        return got and ("cost" if got[0] is self.next or any(got[0] is m["cost"] for m in self.maps.values()) else "out" if got[0] is self.out else "loot")

    def find(self, h):
        """Самая свежая запись этой вещи: (список, запись) или None."""
        L = [m["loot"] for m in self.maps.values()] + [m["cost"] for m in self.maps.values()] + [self.next, self.out]
        return max(((l, r) for l in L for r in l if r["h"] == h), key=lambda q: q[1].get("ts", 0), default=None)

    def quick(self, cur, ru, en, n=1, v=None):
        """Кнопка «+1»: валюта в добычу текущей или только что законченной карты."""
        m = cur or self.last()
        if m is None: return None
        old = next((r for r in m["loot"] if r.get("quick") == en), None)
        if old: old["n"] = max(0, old["n"] + n); old["v"] = v if v is not None else old.get("v")
        elif n > 0: m["loot"].append(dict(h=f"q:{en}:{m['t']}", name=ru, en=en, n=n, v=v, quick=en, cls="Валюта", ts=time.time()))
        if old and old["n"] == 0: m["loot"].remove(old)
        return m

    def price(self, h, v):
        """Цена пришла позже (сайт торговли отвечает не сразу)."""
        for l in [m["loot"] for m in self.maps.values()] + [m["cost"] for m in self.maps.values()] + [self.next, self.out]:
            for r in l:
                if r["h"] == h: r["v"] = v

    def reprice(self, f):
        """Валюта с кнопок и стопки с poe.ninja: обновить цену за штуку. f(en) -> цена штуки или None."""
        for m in self.maps.values():
            for r in m["loot"] + m["cost"]:
                if r.get("en") and r.get("one") is None and r.get("quick"):
                    one = f(r["en"])
                    if one is not None: r["v"] = round(one * r["n"], 2)

    # --- итоги
    @staticmethod
    def worth(l): return round(sum(r.get("v") or 0 for r in l), 2)

    def cost(self, m, tier_price=None):
        """Затраты карты: записанные, а если путевой камень не записан — средняя цена камня этого ранга."""
        c = self.worth(m["cost"])
        if tier_price and not any(r.get("cls") == "Путевые камни" for r in m["cost"]):
            p = tier_price(m["l"] - TIER0)
            if p: c += p
        return round(c, 2)

    def session(self, now=None):
        """Карты текущей сессии: идут подряд без перерыва больше GAP."""
        now = now or time.time(); L = sorted(self.maps.values(), key=lambda m: m["t"]); out = []
        for m in reversed(L):
            end = m.get("end", m["t"] + m["sec"])
            if (out and out[-1]["t"] - end > GAP) or (not out and now - end > GAP and now - m["t"] > GAP): break
            out.append(m)
        return out[::-1]

    def stats(self, maps, tier_price=None, now=None):
        """Итог по картам: доход, затраты, чистыми, в час, лучшие находки, окупаемость по рангам."""
        now = now or time.time()
        if not maps: return None
        inc = sum(self.worth(m["loot"]) for m in maps); cost = sum(self.cost(m, tier_price) for m in maps)
        span = max(60, (maps[-1].get("end") or now) - maps[0]["t"])
        best = sorted((r for m in maps for r in m["loot"] if r.get("v")), key=lambda r: -r["v"])[:5]
        tiers = {}
        for m in maps:
            t = max(0, m["l"] - TIER0); q = tiers.setdefault(t, [0, 0, 0]); q[0] += 1; q[1] += self.worth(m["loot"]); q[2] += self.cost(m, tier_price)
        return dict(n=len(maps), inc=round(inc, 2), cost=round(cost, 2), net=round(inc - cost, 2), hour=round((inc - cost) / span * 3600, 2), span=span,
                    best=best, tiers={t: dict(n=q[0], inc=round(q[1] / q[0], 2), cost=round(q[2] / q[0], 2)) for t, q in sorted(tiers.items())},
                    roi=round(inc / cost * 100) if cost else None, sec=sum(m["sec"] for m in maps))


def word(n, one, few, many):
    n = abs(n) % 100; return many if 11 <= n <= 14 else one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def advise(L, maps, tier_price=None, money=lambda v: f"{v:g} сф. возв."):
    """Какие карты бегать: по рангам путевых камней и по видам карт, сколько чистыми в час и сколько смертей.
    Возвращает dict(tiers=[(ранг, карт, чистыми за карту, в час, смертей за карту)], cur, best, down, names=[(карта, карт, чистыми)], say=[строки])."""
    done = [m for m in maps if m.get("end") and m["sec"] >= 30]
    if len(done) < 3: return None
    t = {}
    for m in done:
        q = t.setdefault(max(0, m["l"] - TIER0), [0, 0.0, 0, 0]); q[0] += 1; q[1] += L.worth(m["loot"]) - L.cost(m, tier_price); q[2] += m["sec"]; q[3] += m.get("d", 0)
    tiers = [(k, q[0], round(q[1] / q[0], 2), round(q[1] / max(60, q[2]) * 3600, 2), round(q[3] / q[0], 2)) for k, q in sorted(t.items())]
    cur = max(0, done[-1]["l"] - TIER0); ok = [r for r in tiers if r[1] >= 3]
    best = max(ok, key=lambda r: r[3])[0] if ok else None
    last = [m for m in done if max(0, m["l"] - TIER0) == cur][-5:]
    dead = sum(m.get("d", 0) for m in last); down = len(last) >= 2 and (dead / len(last) >= 1 or sum(m.get("d", 0) >= 2 for m in last) >= 2)
    nm = {}
    for m in done:
        if m.get("n"): q = nm.setdefault(m["n"], [0, 0.0]); q[0] += 1; q[1] += L.worth(m["loot"]) - L.cost(m, tier_price)
    names = sorted(((n, q[0], round(q[1] / q[0], 2)) for n, q in nm.items() if q[0] >= 2), key=lambda r: -r[2])
    say = []
    if down: say.append(f"На {cur} ранге ты часто умираешь: {dead} {word(dead, 'смерть', 'смерти', 'смертей')} за {len(last)} {word(len(last), 'карту', 'карты', 'карт')}. Спустись на ранг ниже и подтяни защиту — смерть съедает опыт и добычу")
    if best is not None and best != cur and not (down and best > cur):
        say.append(f"Выгоднее всего у тебя {best} ранг: {money(next(r[3] for r in tiers if r[0] == best))} чистыми в час" + (" — выше нынешнего" if best > cur else " — ниже нынешнего, но окупается лучше"))
    elif best == cur and not down: say.append(f"{cur} ранг окупается у тебя лучше всего — продолжай" + (". Можно пробовать ранг выше" if all(m.get("d", 0) == 0 for m in last) and len(last) >= 3 else ""))
    if len(names) >= 2 and names[0][2] > 0: say.append(f"Лучшая карта: {names[0][0]} ({money(names[0][2])} за карту), хуже всех: {names[-1][0]} ({'−' if names[-1][2] < 0 else ''}{money(abs(names[-1][2]))})")
    return dict(tiers=tiers, cur=cur, best=best, down=down, names=names, say=say)
