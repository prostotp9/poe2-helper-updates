"""Биржа валют в самой игре: официальная открытая сводка сделок по часам, без входа в аккаунт.
Текущий час игра не показывает, поэтому цена — по сделкам последних законченных часов."""
import json, os, threading, time
import live

URL = "https://web.poecdn.com/api/currency-exchange/poe2/{}"
HOURS, RETRY, FEW, MANY = 3, 60, 5, 20                # сколько часов складываем; пауза после неудачи; меньше сделок — цена ненадёжна; столько продано за последний час — хватит его одного
HEAD = "Metadata/Items/"
EX, DIV, CHAOS = "Currency/CurrencyAddModToRare", "Currency/CurrencyModValues", "Currency/CurrencyRerollRare"
try: IDS = live.load("exchange_ids.json")             # номер предмета в игре -> [английское название, раздел как на poe.ninja или ""]
except (OSError, ValueError): IDS = {}
NAMES = {k: v[0] for k, v in IDS.items()}; KIND = {v[0]: v[1] for v in IDS.values()}


def digest(d):
    """Ответ за час -> {лига: {(предмет, валюта расчёта): [штук, валюты]}}. Берём только пары с возвышением, божественной и хаосом."""
    out = {}
    for m in d["markets"]:
        a, b = (i.removeprefix(HEAD) for i in m["market_id"].split("|")); v = {k.removeprefix(HEAD): n for k, n in m["volume_traded"].items() if isinstance(n, (int, float))}
        if not v.get(a) or not v.get(b): continue
        t = out.setdefault(m["league"], {})
        for x, y in ((a, b), (b, a)):
            if y in (EX, DIV, CHAOS): t[x, y] = [v[x], v[y]]
    return out


def middle(l):
    """Медиана [(цена, вес)]: одна ошибочная сделка «осколок за божественную» её не сдвинет."""
    l = sorted(l); half = sum(w for _, w in l) / 2; n = 0
    for p, w in l:
        n += w
        if n >= half: return p


def prices(hours):
    """Часы одной лиги, свежий первым -> {название: (цена штуки в сферах возвышения, продано штук)}.
    Ходовое — по одному последнему часу, чтобы цена не отставала; редкое — по медиане всех часов."""
    rate = {EX: 1.0}
    for c in (DIV, CHAOS):
        l = [h[c, EX] for h in hours if (c, EX) in h]; l = l[:1] if l and l[0][0] >= MANY else l
        if l: rate[c] = middle([(v / n, n) for n, v in l])
    s = {}
    for i, h in enumerate(hours):
        for (x, y), (n, c) in h.items():
            if y in rate and x not in rate: s.setdefault(x, []).append((c * rate[y] / n, n, i))
    def one(l): new = [q for q in l if q[2] == 0]; return middle([q[:2] for q in (new if sum(q[1] for q in new) >= MANY else l)]), sum(q[1] for q in l)
    out = {NAMES[x]: one(l) for x, l in s.items() if x in NAMES}
    for c, r in rate.items(): out[NAMES.get(c, c)] = (r, sum(n for h in hours for (x, _), (n, _) in h.items() if x == c))
    return out


class Exchange:
    def __init__(self, get, path=None):
        self.get, self.path, self.lock, self.hours, self.wait, self.memo = get, path, threading.Lock(), {}, 0, {}
        try:                                                                      # прошлые часы с диска: цены видны сразу после запуска
            with open(path, encoding="utf8") as f: self.hours = {int(t): {lg: {(x, y): [n, c] for x, y, n, c in l} for lg, l in h.items()} for t, h in json.load(f).items()}
        except (OSError, TypeError, ValueError, AttributeError): pass

    def save(self):
        if not self.path: return
        try:
            with open(self.path + ".tmp", "w", encoding="utf8") as f: json.dump({t: {lg: [[*k, *v] for k, v in q.items()] for lg, q in h.items()} for t, h in self.hours.items()}, f, separators=(",", ":"))
            os.replace(self.path + ".tmp", self.path)
        except OSError: pass

    def pause(self):
        """Сколько секунд до следующей проверки: сразу после конца часа, а если его ещё не выложили — через минуту."""
        now = time.time(); last = int(now) // 3600 * 3600 - 3600
        return max(5, min(900, last + 7200 + 20 - now)) if last in self.hours else RETRY + 5

    def load(self):
        """Докачать недостающие законченные часы. Готовый час не меняется, второй раз его не берём."""
        with self.lock:
            last = int(time.time()) // 3600 * 3600 - 3600; want = [last - 3600 * i for i in range(HOURS)]; had = set(self.hours)
            if time.time() < self.wait: return
            for t in want:
                if t in self.hours: continue
                code = 0
                try: code, _, d = self.get(URL.format(t)); q = digest(d) if code == 200 else None
                except (KeyError, TypeError, ValueError, AttributeError): q = None
                if not q:
                    self.wait = time.time() + RETRY
                    if q is None and code != 404: break                       # нет связи; 404 — час ещё не готов
                    continue                                                  # час ещё не выложен, прежние уже есть
                self.hours = {k: v for k, v in {**self.hours, t: q}.items() if k > last - 3600 * (HOURS + 1)}; self.memo = {}
            if set(self.hours) != had: self.save()

    def table(self, league):
        """Все цены лиги: ({название: (цена штуки в сферах возвышения, продано штук)}, конец последнего часа) или None. Сеть не трогает."""
        H = {t: h[league] for t, h in list(self.hours.items()) if league in h and time.time() - t < 86400}; H = dict(sorted(H.items(), reverse=True)[:HOURS])
        if not H: return None
        k = (league, *sorted(H)); m = self.memo
        if k not in m: m = self.memo = {**m, k: prices(list(H.values()))}
        return m[k], max(H) + 3600

    def price(self, league, en):
        """(цена штуки, продано штук) или None."""
        t = self.table(league); return t[0].get(en) if t and en else None
