"""Читает Client.txt и ведёт прогресс персонажей. Игру не трогает: только чтение лога."""
import json, os, re, time
import paths
from datetime import datetime
from route import ZONES, BONUS, ALIAS

START_TS = "2026/12/11 19:00:00"          # релиз 1.0, более старые строки не нужны
TEMP = "Новый персонаж"
ZONE = {z[0]: z for z in ZONES}
ORDER = {z[0]: i for i, z in enumerate(ZONES)}

P = r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) \d+ \w+ \[\w+ Client \d+\] "
RX_AREA  = re.compile(P + r'Generating level (\d+) area "(\w+)"(?: with seed (\d+))?')
RX_SCENE = re.compile(P + r"\[SCENE\] Set Source \[(.+)\]$")
RX_SYS   = re.compile(P + r": (.+)$")
RX_LOGIN = re.compile(r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) .*Async connecting to \S*login")
RX_LEVEL = re.compile(r"^(\S+) \(([^()]+)\) достигает (\d+) уровня\.?$")
RX_OTHER = re.compile(r"^(\S+) (?:присоединил|покинул)\S* ?")
RX_GAIN  = re.compile(r"^Игрок (\S+) получил\S* (.+)$")
RX_DEATH = re.compile(r"^(\S+) был\S* повержен")
RX_PASS  = re.compile(P + r"Successfully (un)?allocated passive skill id: ([^,]+), name: (.*)$")
RX_SAY   = re.compile(P + r"(?:<<\S*>>)?([А-ЯЁ][^:\[\]<>]{2,40}): \S")
RX_ASK   = re.compile(P + r"@(?:От кого|From) (?:<[^>]*> )?([^:]+): (.+)$")
DEAL     = re.compile(r"(?:хочу|хотел\S*|готов\S*|можно) купить|купить у вас|would like to buy|\bwtb\b", re.I)
GOODS    = (re.compile(r"купить (?:у вас )?(?:ваш\S* )?(?:предмет )?(.+?) (?:за|по цене) (.+?)(?: в лиге| \(|$)", re.I), re.compile(r"buy your (.+?) (?:listed )?for (?:my )?(.+?)(?: in | \(|$)", re.I))
RX_TAG   = re.compile(r"\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]")
CLASS    = dict(Warrior="Воин", Ranger="Охотница", Huntress="Копейщица", Witch="Ведьма", Sorceress="Чародейка", Mercenary="Наёмник", Monk="Монах", Shadow="Тень", Druid="Друид", Duelist="Дуэлянт")
POINTS   = "очка пассивных умений для набора оружия"


def act_of(zone):
    m = re.match(r"G(\d)_", zone)
    return int(m[1]) if m else (7 if zone.startswith("G_End") or zone.startswith("Map") else 0)


def zone_level(z):
    """Уровень зоны; у города своего нет, берём у следующей зоны маршрута."""
    return next((q[3] for q in ZONES[ORDER[z]:] if q[3]), 65) if z in ORDER else 0


def named(name, text):
    """Имя из журнала есть в тексте шага, с поправкой на падеж: «Раздувшийся мельник» и «Убей Раздувшегося мельника»."""
    return any(re.search(r"\b" + w[:max(3, len(w) - 2)], text.lower()) for w in re.findall(r"\w{4,}", name.lower()))


def seconds(a, b):
    f = "%Y/%m/%d %H:%M:%S"; return (datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds()


def kind_of(text):
    t = RX_TAG.sub(r"\1", text).lower()
    if "духу" in t: return "spirit", t
    if "сопротивлени" in t:
        for k, w in (("res_cold", "холод"), ("res_fire", "огн"), ("res_lightning", "молни"), ("res_chaos", "хаос")):
            if w in t: return ("tattoo", t) if "+5%" in t and k != "res_chaos" else (k, t)
    if "ячейка" in t: return "charm", t
    if "флакон" in t: return "flask", t
    if re.search(r"ловкост|интеллект|силе", t): return "tattoo", t
    if "порог" in t or "регенерац" in t: return "venom", t
    if "маны" in t: return "mana", t
    if "здоровь" in t: return ("life_pct" if "%" in t else "life"), t
    if "брон" in t or "отклонени" in t: return "shark", t
    return None, t


class Tracker:
    def __init__(self, path):
        self.path = path
        self.s = {"current": None, "others": [], "last_ts": START_TS, "chars": {}}
        try:
            with open(path, encoding="utf8") as f: self.s.update(json.load(f))
        except FileNotFoundError: pass
        except (ValueError, TypeError): os.replace(path, path + ".broken")
        if self.s.get("v", 1) < 2: self._heal(); self.s["v"] = 2
        self.zone, self.zone_lvl, self.scene, self.fight = None, 0, "", None
        self.asks, self.now = [], ""                          # письма о покупке, только пока окно открыто
        if self.c: self.zone, self.zone_lvl = self.c["zone"], self.c["zlvl"]

    # --- персонажи
    @property
    def c(self): return self.s["chars"].get(self.s["current"])

    def select(self, name):
        self.s["chars"].setdefault(name, dict(cls="", lvl=1, zone=None, zlvl=0, far=-1, act=0,
                                              done=[], steps=[], seen=[], deaths=0, time={}))
        self.s["current"] = name

    def _arrive(self):
        """Первая зона после входа в игру. Персонаж появляется там, где вышел, иначе выбран другой."""
        c, z, chars = self.c, self.zone, self.s["chars"]
        if not c or c["zone"] == z or z == "G1_1": return       # новых персонажей ловит feed
        same = next((n for n, q in chars.items() if q["zone"] == z), None)
        if same: self.s["current"] = same
        elif z not in c["seen"] and (z in ORDER or c["lvl"] < 40): chars.pop(TEMP, None); self.select(TEMP)

    def _heal(self):
        """Разово: старая версия приписывала зоны другого персонажа тому, кем играли раньше."""
        for name, c in list(self.s["chars"].items()):
            bad = [z for z in c["seen"] if zone_level(z) > c["lvl"] + 15]
            if name == TEMP or not bad: continue
            acts = {act_of(z) for z in bad}; c["seen"] = [z for z in c["seen"] if z not in bad]; now = c["zone"]
            alien = lambda x: x.split(":")[0] in bad or x in BONUS and BONUS[x][0] in acts and set(BONUS[x][4]) & set(bad)
            mv = {k: [x for x in c[k] if alien(x)] for k in ("done", "steps")}
            for k in mv: c[k] = [x for x in c[k] if x not in mv[k]]
            far = max(c["seen"], key=lambda z: ORDER.get(z, -1), default=None)
            c.update(zone=far, zlvl=0, far=ORDER.get(far, -1), act=act_of(far or "")); c["last"] = next((z for z in reversed(c["seen"]) if "town" not in z.lower()), far)
            t = {a: c["time"].pop(a) for a in [str(a) for a in acts if a > c["act"]] if a in c["time"]}
            if self.s["current"] == name and now in bad:
                self.s["chars"].pop(TEMP, None); self.select(TEMP); n = self.c; n.update(mv, time=t)
                for self.zone in bad + [now]: self.zone_lvl = zone_level(self.zone); self._visit()

    def drop(self, name):
        self.s["chars"].pop(name, None)
        if self.s["current"] == name: self.s["current"] = next(iter(self.s["chars"]), None)

    def not_mine(self, name):
        if name not in self.s["others"]: self.s["others"].append(name)
        self.drop(name)

    def _own(self, name):
        """Имя точно или почти точно наше: переключиться, слив временный профиль."""
        tmp = self.s["chars"].get(TEMP) if self.s["current"] == TEMP else None
        self.select(name)
        if tmp:
            c = self.c
            for k in ("done", "steps", "seen"): c[k] += [x for x in tmp[k] if x not in c[k]]
            for a, t in tmp["time"].items(): c["time"][a] = c["time"].get(a, 0) + t
            c["deaths"] += tmp["deaths"]
            for z, n in tmp.get("dz", {}).items(): c.setdefault("dz", {})[z] = c.get("dz", {}).get(z, 0) + n
            for k in ("maps", "dl"):
                if tmp.get(k): c[k] = (c.get(k, []) + tmp[k])[-200:]
            if tmp.get("run"): c["run"] = tmp["run"]
            if tmp.get("full") and not c.get("tree"): c["full"] = True
            if tmp.get("tree"): c["tree"] = {**c.get("tree", {}), **tmp["tree"]}
            if c["lvl"] == 1 and tmp.get("est"): c["lvl"], c["est"] = tmp["lvl"], True
            if tmp.get("gear"): c["gear"] = {**c.get("gear", {}), **tmp["gear"]}      # вещи, сборка и отметки, пока имени ещё не знали
            if tmp.get("did"): c["did"] = list(dict.fromkeys(c.get("did", []) + tmp["did"]))
            for k in ("build", "alt", "sure", "stay", "mk", "mkf", "last", "attr"):
                if k in tmp: c.setdefault(k, tmp[k])
            c["far"], c["act"] = max(c["far"], tmp["far"]), max(c["act"], tmp["act"])
            del self.s["chars"][TEMP]
        if self.zone: self._visit()

    def _visit(self):
        c, z = self.c, self.zone
        c["zone"], c["zlvl"] = z, self.zone_lvl
        if z in ORDER:
            if act_of(z) > c["act"] > 0:                       # прошлые акты пройдены, их обычные шаги больше не нужны
                for q in c["seen"]:
                    if act_of(q) < act_of(z): [self._step(q, i) for i, s in enumerate(ZONE[q][4] if q in ZONE else ()) if s[0] not in "*?"]
            c["far"] = max(c["far"], ORDER[z]); c["act"] = max(c["act"], act_of(z))
            if z not in c["seen"]: c["seen"].append(z)
            if self.s["current"] == TEMP and zone_level(z) > c["lvl"] + 1: c["lvl"], c["est"] = zone_level(z), True   # уровень неизвестен, оценка по зоне
            if "town" not in z.lower(): c["last"] = z          # откуда ушёл порталом в город

    # --- бонусы
    def _grant(self, kind):
        c = self.c
        if not c: return
        free = [b for b, v in BONUS.items() if v[1] == kind and b not in c["done"]]
        act = act_of(self.zone or "") or c["act"]
        pick = ([b for b in free if self.zone in BONUS[b][4] and "town" not in self.zone]
                or [b for b in free if self.zone in BONUS[b][4] and set(BONUS[b][4]) & set(c["seen"]) - {self.zone}]
                or [b for b in free if self.zone in BONUS[b][4]]
                or [b for b in free if BONUS[b][0] == act and set(BONUS[b][4]) & set(c["seen"])]
                or [b for b in free if BONUS[b][0] == act])
        if pick: c["done"].append(pick[0])

    def _tattoo(self, t):
        c = self.c
        if not c: return
        b = "tat1" if re.search("ловк|молни", t) else "tat2" if re.search("интел|холод", t) else "tat3"
        if b not in c["done"]: c["done"].append(b)

    def toggle(self, bonus=None, step=None):
        lst, x = (self.c["done"], bonus) if bonus else (self.c["steps"], step)
        lst.remove(x) if x in lst else lst.append(x)

    def left(self):
        """(пропущено в прошлых актах, ещё не взято в текущем)"""
        c = self.c
        if not c: return [], []
        free = [b for b in BONUS if b not in c["done"]]
        return [b for b in free if BONUS[b][0] < c["act"]], [b for b in free if BONUS[b][0] == c["act"]]

    # --- шаги зоны, которые видно по журналу
    def _step(self, zone, i):
        k = f"{zone}:{i}"
        if k in self.c["steps"]: return False
        self.c["steps"].append(k); return True

    def _say(self, who, ts):
        """Заговорил босс: бой начался, всё до него в этой зоне сделано. Заговорил нужный собеседник: поговорили."""
        z, hit = self.zone, False
        if not self.c or z not in ZONE: return False
        for i, s in enumerate(ZONE[z][4]):
            if s[0] in "*?" or not named(who, s): continue
            if re.match("Поговори|Позови|Сними|Освободи|Вернись к", s) or re.search(r"поговори", s): hit = self._step(z, i) or hit
            elif re.search(r"Убей|убей|бой", s):
                if not self.fight or self.fight[:2] != (z, i): self.fight = (z, i, ts)
                for j, q in enumerate(ZONE[z][4][:i]):
                    if q[0] not in "*?": hit = self._step(z, j) or hit
        return hit

    def _trial(self):
        """Очки восхождения вложены — шаг испытания сделан: «Первые 2 очка», «Ещё 2 очка»."""
        n = sum(k.startswith("Ascendancy") for k in self.c.get("tree", {}))
        for z, v in ZONE.items():
            for i, s in enumerate(v[4]):
                m = re.match(r"(Первые|Ещё) 2 очка восхождения", s)
                if m and n >= (2 if m[1] == "Первые" else 4): self._step(z, i)

    def _leave(self, old, new, ts):
        """Вышел из зоны. Бой был и без смерти: босс убит. Пришёл туда, куда звал шаг: шаг сделан."""
        f, self.fight = self.fight, None
        if not self.c or old not in ZONE or new == old: return
        if f and f[0] == old and seconds(f[2], ts) >= 20: self._step(old, f[1])
        if new in ORDER and old in ORDER and ORDER[new] > ORDER[old] and "town" not in new.lower():   # пошёл дальше по кампании: всё обычное здесь сделано
            for i, s in enumerate(ZONE[old][4]):
                if s[0] not in "*?": self._step(old, i)
        if new in ZONE and "town" not in new:
            for i, s in enumerate(ZONE[old][4]):
                if re.match("Иди |Дальше |Найди |Отсюда |Не пропусти ", s) and named(ZONE[new][1], s):
                    for j, q in enumerate(ZONE[old][4][:i + 1]):
                        if j == i or s[:6] == "Дальше" and q[0] not in "*?": self._step(old, j)

    # --- карты: одна карта — один номер в журнале, сколько бы раз в неё ни заходили
    def _out(self, ts):
        c = self.c; r = c and c.pop("run", None); e = r and next((e for e in reversed(c.get("maps", ())) if e["s"] == r[0]), None)
        if e and ts: e["sec"] += round(max(0, min(5400, seconds(r[1], ts))))

    def _map(self, z, lvl, seed, ts):
        if not self.c or not re.match("Map(?!Hideout)", z): return
        M = self.c.setdefault("maps", []); e = next((e for e in M[-6:] if e["s"] == seed and e["z"] == z), None)
        if not e: e = dict(z=z, n="", l=lvl, s=seed, t=ts, sec=0, d=0); M.append(e); del M[:-200]
        e.pop("x", None); self.c["run"] = [seed, ts]

    def _ask(self, ts, who, text):
        if not DEAL.search(text): return False
        g = next(filter(None, (r.search(text) for r in GOODS)), None)
        self.asks = [q for q in self.asks if q["who"] != who or q["text"] != text][-4:] + [dict(ts=ts, who=who, text=text, item=g[1].strip() if g else "", price=g[2].strip() if g else "")]
        return True

    def backfill(self, path):
        """Разово: пассивки, взятые до того, как помощник научился их видеть."""
        if self.s.get("v", 1) >= 3 or not path: return
        t = Tracker("")
        with open(path, encoding="utf8", errors="replace") as f:
            for l in f: t.feed(l)
        for n, c in t.s["chars"].items():
            if n in self.s["chars"]:
                for k in ("tree", "full"):
                    if c.get(k): self.s["chars"][n].setdefault(k, c[k])
        self.s["v"] = 3

    # --- лог
    def feed(self, line):
        line = line.rstrip("\r\n")
        if "LOG FILE OPENING" in line and self.now: self._out(self.now); self.now = ""      # игру закрыли прямо на карте
        if line[4:5] == "/" and line[:19] >= self.s["last_ts"]: self.now = line[:19]
        m = RX_AREA.match(line)
        if m:
            if m[1] < self.s["last_ts"]: return False
            self.s["last_ts"] = m[1]
            if not self.s.get("login"): self._leave(self.zone, ALIAS.get(m[3], m[3]), m[1])
            self.fight = None; self._out(m[1])
            self.zone_lvl, self.zone, self.scene = int(m[2]), ALIAS.get(m[3], m[3]), ""
            if self.s.pop("login", None): self._arrive()
            if self.zone == "G1_1" and (not self.c or self.c["lvl"] > 2 or self.c["far"] > ORDER["G1_town"]):
                self.s["chars"].pop(TEMP, None); self.select(TEMP); self.c["full"] = True      # видим персонажа с самого начала
            if not self.c: self.select(TEMP)
            self._visit(); self._map(m[3], int(m[2]), m[4] or m[1], m[1])
            return True
        m = RX_LOGIN.match(line)
        if m:
            if m[1] >= self.s["last_ts"]: self.s["login"] = True; self._out(m[1])
            return False
        m = RX_PASS.match(line)
        if m:
            if m[1] < self.s["last_ts"] or not self.c or m[3].startswith("QuestFlag"): return False
            t = self.c.setdefault("tree", {}); t.pop(m[3], None)
            if not m[2]: t[m[3]] = m[4]
            q = re.match(r"Ascendancy([A-Z][a-z]+)\d", m[3])
            if q and not self.c["cls"]: self.c["cls"] = CLASS.get(q[1], "")
            if q: self._trial()
            return True
        m = RX_SAY.match(line)
        if m: return m[1] >= self.s["last_ts"] and self._say(m[2], m[1])
        m = RX_SCENE.match(line)
        if m:
            if m[1] < self.s["last_ts"] or m[2] in ("(null)", "(unknown)"): return False
            self.scene = m[2]
            r = self.c and self.c.get("run"); e = r and next((e for e in reversed(self.c.get("maps", ())) if e["s"] == r[0]), None)
            if e and not e["n"]: e["n"] = m[2]
            return True
        m = RX_ASK.match(line)
        if m: return m[1] >= self.s["last_ts"] and self._ask(*m.groups())
        m = RX_SYS.match(line)
        if not m or m[1] < self.s["last_ts"]: return False
        self.s["last_ts"] = m[1]
        return self._system(m[2])

    def _system(self, t):
        m = RX_LEVEL.match(t)
        if m:
            name, cls, lvl = m[1], m[2], int(m[3])
            if name in self.s["others"]: return False
            known = name in self.s["chars"]
            # незнакомое имя берём, только если своего персонажа ещё не знаем
            if not known and self.s["current"] not in (None, TEMP): return False
            self._own(name); old = 0 if self.c.pop("est", None) else self.c["lvl"]; self.c["lvl"], self.c["cls"] = lvl, cls
            if lvl > old: self.c.setdefault("lv", {})[str(lvl)] = round(sum(self.c["time"].values()))
            return True
        m = RX_GAIN.match(t)
        if m:
            if m[1] in self.s["others"]: return False
            if m[1] != self.s["current"]: self._own(m[1])
            kind, low = kind_of(m[2])
            if kind == "tattoo": self._tattoo(low)
            elif kind: self._grant(kind)
            return True
        if POINTS in t and t.startswith("Вы получили"):
            self._grant("points"); return True
        m = RX_DEATH.match(t)
        boss = bool(self.fight)
        if m and (m[1] == self.s["current"] or self.s["current"] == TEMP and m[1] not in self.s["others"]): self.fight = None
        if m and m[1] == self.s["current"]:
            c = self.c; c["deaths"] += 1; z = self.zone or ""; d = c.setdefault("dz", {}); d[z] = d.get(z, 0) + 1
            c["dl"] = (c.get("dl", []) + [dict(z=z, l=self.zone_lvl, lvl=c["lvl"], boss=boss, ts=self.s["last_ts"])])[-30:]
            e = c.get("run") and next((e for e in reversed(c["maps"]) if e["s"] == c["run"][0]), None)
            if e: e["d"] += 1; e["x"] = True
            return True
        m = RX_OTHER.match(t)
        if m and (t.endswith("область.") or t.endswith("присоединился.") or t.endswith("присоединилась.")):
            # «X присоединился» игра пишет только про других игроков
            if m[1] not in self.s["others"]: self.s["others"].append(m[1])
            if m[1] in self.s["chars"]: self.drop(m[1])
            return True
        return False

    def tick(self, sec):
        if self.c:
            a = str(act_of(self.zone or "") or self.c["act"]); self.c["time"][a] = self.c["time"].get(a, 0) + sec

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf8") as f: json.dump(self.s, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)


class Log:
    """Дочитывает новые строки самого свежего Client.txt."""
    def __init__(self, override=None): 
        self.override, self.path, self.pos, self.buf, self.t = override, None, 0, b"", 0
        self.saved = ("", 0)

    def mark(self): return [self.path or "", self.pos - len(self.buf)]

    def find(self):
        if self.override: return self.override if os.path.exists(self.override) else None
        c = [p for p in paths.logs() if os.path.exists(p)]
        return max(c, key=os.path.getmtime) if c else None

    def read(self):
        if time.time() - self.t > 5:
            self.t = time.time(); p = self.find()
            if p != self.path:
                self.path, self.buf = p, b""
                self.pos = self.saved[1] if p == self.saved[0] else 0
        if not self.path: return []
        try:
            if os.path.getsize(self.path) < self.pos: self.pos, self.buf = 0, b""
            with open(self.path, "rb") as f:
                f.seek(self.pos); data = f.read(); self.pos = f.tell()
        except OSError: return []
        *lines, self.buf = (self.buf + data).split(b"\n")
        return [l.decode("utf8", "replace") for l in lines]
