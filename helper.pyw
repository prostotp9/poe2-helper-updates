"""Помощник по кампании PoE 2: окно поверх игры. Читает только лог, в игру ничего не шлёт."""
import re, ctypes, glob, json, math, os, queue, subprocess, sys, threading, time, tkinter as tk, traceback, webbrowser
from ctypes import wintypes
from route import ZONES, BONUS
from PIL import Image, ImageDraw, ImageTk
from build import BUILDS, FEEL, FILE, LIB, PART_TREE, TREE_SRC, base, cls_of as b_cls, key_of, keys, num, plan
from bosses import DMG, advice
import coach, exchange, extra, filters, follow, fresh, gear, live, market, novice, suggest, treeview as tv, pricewatch, pricecheck, loot, upgrade, why, wishes
from extra import SEARCH, MAPS, TIERS
try: import winsound
except ImportError: winsound = None
from tracker import Tracker, Log, ZONE, ORDER, TEMP, act_of

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data"); os.makedirs(DATA, exist_ok=True)
CFG = os.path.join(DATA, "window.json"); INI = os.path.join(filters.GAME, "poe2_production_Config.ini")
STEAM = f'"{os.path.join(os.path.dirname(sys.executable), "pythonw.exe")}" -X utf8 "{os.path.abspath(__file__)}" %command%'      # параметр запуска для Steam
u32 = ctypes.WinDLL("user32", use_last_error=True)
# как в игре: тёмный камень, бронзовые рамки, золото и пергамент
BG, CARD, CHIP, TXT, DIM = "#0f0d0b", "#1d1913", "#30291f", "#ece3cf", "#a39680"
GOLD, RED, OK = "#e2b866", "#e8735f", "#93c784"
EDGE, SHINE = "#5e4b31", "#a8844c"         # бронза рамок и её блик
SERIF, SANS = "Palatino Linotype", "Segoe UI"
V = W = 384; P = 12                             # ширина окна и поля, до масштаба экрана; ширину меняет игрок, см. App.widen
CLASSES = list(BUILDS)
# разделы: (название, [(подраздел, экран)]); второй ряд кнопок есть только там, где экранов несколько
CUR = {"exalted": "сф.", "divine": "бож.", "chaos": "хаоса"}
def amount(n):
    """Число цены: 1234 -> «1 234», 0.0031 -> «0,0031», миллионы — словами."""
    if n >= 1e6: return f"{n / 1e6:.1f} млн".replace(".", ",")
    if n >= 1e5: return f"{n / 1e3:.0f} тыс."
    if n >= 10: return f"{n:,.0f}".replace(",", " ")
    if 0 < n < 1e-4: return "<0,0001"
    k = 1 if n >= 1 or not n else min(4, 1 - math.floor(math.log10(n))); return (f"{n:.{k}f}".rstrip("0").rstrip(".") or "0").replace(".", ",")
TABS = [("Путь", [("Сейчас", "route"), ("Бонусы", "bonus")]), ("Умения", [("Камни", "gems"), ("Тактика", "how"), ("Сборки", "builds")]), ("Древо", [("", "tree")]),
        ("Вещи", [("Мои", "gear"), ("Рынок", "market"), ("Слежу", "watch"), ("У торговца", "find")]), ("Цены", [("Маркет игры", "auction"), ("poe.ninja", "ninja")]), ("Ещё", [("Словарь", "words"), ("Карты", "maps"), ("Добыча", "loot"), ("Забег", "run"), ("Настройки", "set")])]
KEYS = [("Ctrl+F7", "скрыть или показать окно"), ("Ctrl+F8", "клики сквозь окно в игру"), ("Ctrl+F9", "маленькое или полное окно"), ("Ctrl+F10", "шаг готов; если скопирована вещь — записать её как надетую")]
load = lambda f: json.load(open(os.path.join(HERE, f), encoding="utf8"))
TREE, BASES = load("passives.json"), load("bases_ru.json")
_now = {n[3]: n[4] for n in tv.NODES.values() if n[2] in ("n", "k")}             # после патча: новые описания, пропавшие узлы убираем
for _t in TREE.values(): _t["nodes"] = [[*q[:3], _now[q[2]], *q[4:]] for q in _t["nodes"] if q[2] in _now]
hms = lambda s: f"{int(s)//3600}:{int(s)//60%60:02d}:{int(s)%60:02d}"
wide = lambda n: int(n * V / 384)          # сколько знаков войдёт при нынешней ширине
cut = lambda t, n: t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(" ,.;") + "…"


def many(n, one, few, lot): return lot if 10 < n % 100 < 20 else one if n % 10 == 1 else few if 1 < n % 10 < 5 else lot
SWAP = {k: (b["swap"][0], tv.PHASES[k], (TREE[k], TREE.pop(b["swap"][1])), (b["own"], b["own2"])) for k, b in LIB.items() if "swap" in b}


def phase(lvl):
    """Сборки, которые с какого-то уровня играют иначе: подставить нынешнее древо и оружие."""
    for k, (at, plans, trees, own) in SWAP.items(): i = lvl >= at; tv.PLANS[k], TREE[k] = plans[i], trees[i]; market.OWN[k] = ([tuple(q) for q in own[i]], LIB[k]["arm"])


bad_weapon = lambda key, g, s: s["cat"].startswith("weapon") and bool(gear.wrong(key, g))


def alone(wait=12, name="poe2-helper"):
    """Метка «помощник открыт» или None, если он правда открыт. Прошлый закрывается несколько секунд вместе с оверлеем цен: ждём, а не выходим молча."""
    k = ctypes.WinDLL("kernel32", use_last_error=True); k.CreateMutexW.restype = wintypes.HANDLE; k.CloseHandle.argtypes = [wintypes.HANDLE]; end = time.time() + wait
    while True:
        m = k.CreateMutexW(None, False, name)
        if ctypes.get_last_error() != 183: return m
        k.CloseHandle(m)
        if time.time() > end: return None
        time.sleep(.3)


class Monitor(ctypes.Structure): _fields_ = [("n", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("f", wintypes.DWORD)]
u32.MonitorFromWindow.restype = wintypes.HANDLE


class Prices:
    """Оверлей цен Exiled Exchange 2: запускается и закрывается вместе с помощником."""
    QUIET = dict(creationflags=0x08000000, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def __init__(self):
        self.exe = next(iter(sorted(glob.glob(os.path.join(HERE, "price-checker", "Exiled-Exchange-2*.exe")), reverse=True)), None); self.p = None

    def on(self): return bool(self.p and self.p.poll() is None)

    def start(self):
        if not self.exe or self.on(): return
        name = os.path.basename(self.exe)
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], stdout=subprocess.PIPE, **self.QUIET).stdout.lower()
        if name.lower().encode()[:20] in out: return          # уже запущен отдельно, второй не нужен
        try: self.p = subprocess.Popen([self.exe], cwd=os.path.dirname(self.exe))
        except OSError: self.p = None

    def mine(self):
        """Программа внутри оболочки: дочерний процесс именно нашего запуска."""
        q = f"(Get-CimInstance Win32_Process -Filter 'ParentProcessId={self.p.pid}').ProcessId"
        o = subprocess.run(["powershell", "-NoProfile", "-Command", q], stdout=subprocess.PIPE, **self.QUIET).stdout
        return [x for x in o.decode("ascii", "ignore").split() if x.isdigit()]

    def stop(self):
        """Закрывает только то, что запустил сам помощник."""
        if self.on():
            kill = lambda *a: subprocess.run(["taskkill", "/F", *a], stdout=subprocess.DEVNULL, **self.QUIET)
            for i in self.mine(): kill("/T", "/PID", i)
            try: self.p.wait(8)                               # оболочка сама убирает за собой временные файлы
            except subprocess.TimeoutExpired: kill("/T", "/PID", str(self.p.pid))
        self.p = None


class App:
    def __init__(self, data=DATA, log=None):
        self.tr = Tracker(os.path.join(data, "progress.json"))
        self.log = Log(log); self.log.saved = tuple(self.tr.s.get("log", ("", 0)))
        self.cfg = {"x": 40, "y": 160, "alpha": 0.95, "compact": False, "prices": True, "zoom": 1, "width": 384, "small": 384, "height": 0, "wide": False, "wwide": 1120, "swide": 760, "hwide": 440, "pos": {}, "auto": True, "fresh": True, "news": [], "novice": True, "known": [], "met": False, "look": {"town": False, "field": True}}; self.prices = Prices();
        num_ = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        self.cfg.update({k: v for k, v in live.read(CFG).items() if k not in self.cfg or type(v) is type(self.cfg[k]) or num_(v) and num_(self.cfg[k])})      # испорченная настройка — берём обычную
        self.cfg["look"] = {"town": False, "field": True, **self.cfg["look"]}
        self.changes = live.read(os.path.join(HERE, "changes.json"), list)
        top = max((q["n"] for q in self.changes), default=0); self.hist = False                       # «Что нового»: с чем игрок уже знаком; новичку прошлые обновления не показываем
        if type(self.cfg.get("told")) is not int: self.cfg["told"] = max(0, top - 3) if self.cfg["met"] or self.tr.s.get("chars") else top
        if self.cfg["told"] < top: self.cfg["news"] = [t for t in self.cfg["news"] if not t.startswith("Помощник обновился")]
        self.view, self.tab, self.through, self.q = None, "route", False, queue.Queue()
        r = self.r = tk.Tk(); r.title("PoE2 Помощник"); r.configure(bg=BG)
        r.overrideredirect(True); r.attributes("-topmost", True); r.attributes("-alpha", self.cfg["alpha"])
        G = u32.GetSystemMetrics; x = max(G(76), min(self.cfg["x"], G(76) + G(78) - 100)); y = max(G(77), min(self.cfg["y"], G(77) + G(79) - 100))      # 76, 77: экран бывает и слева от главного
        r.geometry(f"+{x}+{y}")
        sold = self.cfg.pop("sell", ""); self.cfg["cur"] = sold if sold in wishes.PAY else self.cfg.get("cur", "auto")            # раньше сферы поиска выбирали отдельно
        global W; W = self.cfg[self.wkey()]; self.game, self.seen, self.ini, self.lit = None, 0, (0, {}), None; self.h = 0; self.base = 1; self.k = self.cfg["zoom"]; self.pull = None; self.mset, self.mopen, self.fhelp, self.bopen = False, None, False, None; self.help, self.word, self.part = False, None, 0; self.view_h = self.head = self.foot = self.off = self.extra = 0; self.cut = (0, 0); self.undo, self.more, self.recent, self.full = None, False, {}, 0; self.parts, self.hover, self.tips = {}, None, {}; self.imgs, self.hits, self.stage, self.bact, self.pick = {}, [], None, None, False; self.page, self.toast = None, None; self.look, self.cam, self.sel, self.box, self.tj = "near", None, None, None, None; self.side = None; self.taken = []; self.way = 0; r.report_callback_exception = self.oops
        self.files = {p: f for p, f in live.read(os.path.join(os.path.dirname(CFG), "builds.json")).items() if isinstance(f, dict) and {"mark", "raw", "note"} <= f.keys() and self.whole(f["raw"])}
        self.skip, self.found, self.flvl, self.fnext = {}, set(), None, 0; self.inbox, self.upt, self.busy, self.stale, self.mx, self.born = queue.Queue(), None, False, False, None, time.time(); self.hand, self.ran, self.told = False, False, None      # нажали «Обновить»; чем это кончилось: (текст, цвет)
        self.item, self.rec, self.seq = None, None, u32.GetClipboardSequenceNumber()      # что скопировано до запуска, не трогаем
        self.pcard = None
        self.watch, self.wcand, self.wnews = pricewatch.Watch(os.path.join(os.path.dirname(CFG), "watch.json"), lambda: self.cfg.get("league", market.LEAGUES[0][0]), sell=self.sell), None, []
        self.pextra, self.pfnext, self.pknown = "", 0, None; self.pkind, self.pfull, self.npull, self.cpull = {}, None, 0, 0      # вкладки «Цены»: раздел, развёрнутый список, пауза загрузки
        self.upf, self.upnews = upgrade.Finder(self.watch, os.path.join(os.path.dirname(CFG), "finds.json")), []; self.wopen, self.wadd, self.asking, self.plan, self.redo, self.seek, self.back, self.pone = None, False, None, None, None, {}, None, None      # «Слежу»: у какой вещи открыта правка; выбор вида для нового поиска; закрыть окошко ввода
        self.pc, self.lt = pricecheck.Checker(self.watch), loot.Loot(os.path.join(os.path.dirname(CFG), "loot.json"))
        self.cv = tk.Canvas(r, bg=BG, highlightthickness=0, width=self.px(W), height=10); self.cv.pack()
        self.cv.bind("<Button-1>", self.down); self.cv.bind("<B1-Motion>", self.move); self.cv.bind("<ButtonRelease-1>", self.up)
        self.cv.bind("<Motion>", self.over); self.cv.bind("<Leave>", lambda e: (self.cv.delete("hover"), setattr(self, "hover", None))); self.cv.bind("<Button-3>", self.menu); self.cv.bind("<MouseWheel>", self.wheel)
        r.update_idletasks(); self.style(); self.adapt()
        ctypes.windll.dwmapi.DwmSetWindowAttribute(self.h, 33, ctypes.byref(ctypes.c_int(2)), 4)   # скруглённые углы Windows 11
        threading.Thread(target=self.hotkeys, daemon=True).start()
        self.last = time.time(); self.saved = 0; self.tr.backfill(self.log.find()); self.retire(); follow.sync(); self.follow(not os.path.exists(os.path.join(os.path.dirname(CFG), "builds.json"))); self.draw(); self.loop()

    @staticmethod
    def whole(raw):
        """Сборка из прошлого запуска ещё читается."""
        try: return bool(follow.make(raw))
        except Exception: return False

    # --- окно: не забирает фокус у игры
    def style(self):
        self.h = u32.GetAncestor(self.r.winfo_id(), 2)
        s = u32.GetWindowLongW(self.h, -20) | 0x08000000 | 0x80000 | 0x80   # NOACTIVATE, LAYERED, TOOLWINDOW
        s = s | 0x20 if self.through else s & ~0x20                          # TRANSPARENT: клики насквозь
        u32.SetWindowLongW(self.h, -20, s)

    def hotkeys(self):
        # Ctrl+F7 скрыть, F8 клики насквозь, F9 компактный вид, F10 шаг готов
        self.taken = [KEYS[i - 1][0] for i, vk in enumerate((0x76, 0x77, 0x78, 0x79), 1) if not u32.RegisterHotKey(None, i, 0x4002, vk)]      # занятые другой программой
        m = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
            if m.message == 0x312: self.q.put(m.wParam)

    def on_key(self, k):
        if k == 1: self.r.withdraw() if self.r.state() == "normal" else (self.r.deiconify(), self.r.attributes("-topmost", True), self.style())
        elif k == 2: self.through = not self.through; self.style(); self.draw()
        elif k == 3:
            self.cfg["compact"] = not self.cfg["compact"]
            if self.cfg["auto"]: self.cfg["look"] = {**self.cfg["look"], self.place(): self.cfg["compact"]}      # так и запомним для города или для боя
            self.save_cfg(); self.draw()
        elif k == 4: self.done_now()

    # --- само: вид окна, фильтр добычи, настройки игры
    def place(self): z = (self.tr.zone or "town").lower(); return "town" if "town" in z or "hub" in z or z.startswith("hideout") else "field"

    def auto_look(self):
        v = self.cfg["look"][self.place()]
        if self.cfg["auto"] and v != self.cfg["compact"]: self.cfg["compact"] = v; self.save_cfg()

    def option(self, k):
        """Настройка из файла игры, только чтение. Игра сохраняет его сама, обычно при выходе."""
        try:
            t = os.path.getmtime(INI)
            if t != self.ini[0]: 
                d = {}                                                          # один и тот же параметр бывает в разделах мыши, WASD и геймпада: берём первый заполненный
                for l in open(INI, encoding="utf-8-sig", errors="replace"):
                    k_, e, v = l.strip().partition("=")
                    if e and d.get(k_, "") in ("", "0"): d[k_] = v
                self.ini = t, d
        except OSError: return None
        return self.ini[1].get(k)

    def hidden(self):
        """Игра занимает экран целиком и закрывает окно помощника."""
        if self.cfg.get("fs") or self.option("fullscreen") != "true" or self.option("borderless_windowed_fullscreen") == "true": return False
        mon = lambda w, f: u32.MonitorFromWindow(wintypes.HWND(w), f); g = u32.FindWindowW(None, "Path of Exile 2")
        return u32.GetSystemMetrics(80) < 2 or mon(self.h, 2) == mon(g or 0, 2 if g else 1)

    def took(self):
        """Взятые узлы древа, если журнал видел их все, иначе None: тогда считаем по уровню."""
        c = self.tr.c
        if not c or not c.get("tree"): return None
        return tv.taken(c["tree"]) if c.get("full") or not c.get("est") and self.spent() >= (c["lvl"] - 1) * .8 else None

    def pen(self, c): return gear.stage(c["act"], c.get("zlvl") or 0)
    def spent(self): return sum(not i.startswith("Ascendancy") for i in self.tr.c.get("tree", ()))

    # --- живые подсказки
    def now(self):
        c, z = self.tr.c, self.tr.zone
        return coach.now(c, z, self.next(z), self.jobs()) if c and z in ZONE else None

    def jobs(self):
        c, k = self.tr.c, self.key()
        if not (c and k): return []
        g = c.get("gear", {}); lvl = max(1, c["lvl"]); boots, arm = g.get("Сапоги"), g.get("Оружие"); out = []
        if not self.cfg.get("flt") and os.path.exists(os.path.join(filters.GAME, filters.AUTO)) and "helper" not in (self.option("item_filter") or "").lower():
            out.append(("build", "flt", "Включи в игре фильтр Helper Auto", "Настройки → Игра → Фильтр предметов. Он подсветит вещи твоего класса, под новый класс помощник поменяет его сам"))
        if len(gear.worn(g)) < 3 and lvl >= 8 and "rec" not in c.get("did", []):
            out.append(("build", "rec", "Скопируй надетые вещи", "Открой инвентарь (I), наведи на каждую надетую вещь и нажми Ctrl+C. Дальше помощник сам сравнивает новые вещи и ищет улучшения"))
        bad = gear.wrong(k, g); asc = sum(i.startswith("Ascendancy") for i in c.get("tree", ()))
        for q in coach.todo(c, k, plan(k), BASES):                # по вещам видно, что покупка уже не нужна
            if q[1].startswith("t:") and "Сапоги с" in q[2] and boots and boots["st"].get("speed", 0) >= int(q[2].split("%")[0].split()[-1]): continue
            if asc >= {"t:22": 1, "t:38": 3}.get(q[1], 99): continue      # очки восхождения уже вложены
            if q[1].startswith("w:") and arm and not bad and max((BASES[w].get(arm["base"], 0) for w in BASES), default=0) >= max(BASES[w].get(q[1][2:], 0) for w in BASES): continue
            out.append(q)
        return out

    def tick(self, k):
        if k == "flt": self.cfg[k] = not self.cfg.get(k); return self.save_cfg()
        d = self.tr.c.setdefault("did", []); d.remove(k) if k in d else d.append(k)

    def done_now(self):
        """Игрок сам отметил шаг: перейти к следующему."""
        if self.item: return self.wear(True)
        n = self.now()
        if n and n[0] != "go": self.flip((lambda: self.tick(n[1])) if n[0] == "build" else lambda: self.tr.toggle(**{n[0]: n[1]}), n[2])

    def flip(self, f, name):
        """Отметить шаг и на пять секунд предложить вернуть его."""
        def back(): f(); self.save(); self.untoast()
        f(); self.save(); self.say("Готово: " + name, back)

    def save_cfg(self):
        try:
            with open(CFG + ".tmp", "w", encoding="utf8") as f: json.dump(self.cfg, f)
            os.replace(CFG + ".tmp", CFG)
        except OSError: pass                                   # файл держит антивирус: окно из-за этого работать не перестаёт, запишем в следующий раз. Выключили компьютер посреди записи — старые настройки целы

    def oops(self, *e):
        """Ошибку в файл: окна с ошибками у помощника нет. Одна и та же подряд не повторяется."""
        t = "".join(traceback.format_exception(*e))
        if t == self.err: return
        self.err = t; p = os.path.join(os.path.dirname(CFG), "errors.txt")
        try:
            with open(p, "a" if os.path.exists(p) and os.path.getsize(p) < 200_000 else "w", encoding="utf8") as f: f.write(time.strftime("%d.%m.%Y %H:%M:%S\n") + t + "\n")
        except OSError: pass
    err = None

    def loop(self):
        self.job = self.r.after(500, self.loop)
        changed = False
        while not self.q.empty(): self.on_key(self.q.get())
        zone = self.tr.zone
        for l in self.log.read():
            try: changed = self.tr.feed(l) or changed
            except Exception: self.oops(*sys.exc_info())       # одна непонятная строка журнала не должна терять остальные
            if "[BuildPlanner]" in l and follow.logged(l): self.found.add(follow.logged(l))
        now = time.time()
        if now > self.fnext: self.fnext = now + 4; changed = self.follow() or changed
        now = time.time(); dt, self.last = now - self.last, now; live = bool(u32.FindWindowW(None, "Path of Exile 2"))
        if self.tr.zone != zone:
            self.view = self.bact = None
            if live: self.auto_look()
        if live or not self.seen: self.seen = now
        if live and dt < 5: self.tr.tick(dt)
        if self.game and self.game.poll() is not None and now - self.seen > 10: return self.quit()      # запускались вместе с игрой, вместе и закрываемся
        if self.hero() != self.lit:
            self.lit = self.hero()
            if self.lit and filters.auto(self.lit, extra=self.pextra): changed = True
        changed = self.pfilter(now) or changed
        changed = self.clip(now) or self.renew(now, live) or changed
        changed = self.autobuild(now) or changed
        c = self.tr.c; k = self.key() if c else None
        if k and self.cfg.get("autou", True) and self.upf.due(now) and c["lvl"] >= 10 and self.gear():          # сам ищет улучшения
            lvl, cap, lg, sale = c["lvl"], self.cfg.get("budget", 5) or 50, self.cfg.get("league", market.LEAGUES[0][0]), self.cfg.get("sale", "securable")
            self.upf.start([(s["name"], market.link(s, lvl, cap, lg, sale, self.sell())) for s, have, new, old in self.offers(k) if have], k, b_cls(k), lvl, self.gear(), self.tr.s.get("current") or "")
        if k and self.redo and now >= self.redo[1] and not self.upf.busy and self.gear():                      # условия на «Рынке» поменяли: искать улучшение по ним сейчас, а не через 20 минут
            n, self.redo = self.redo[0], None; J = [(s["name"], market.link(s, c["lvl"], self.cfg.get("budget", 5) or 50, self.cfg.get("league", market.LEAGUES[0][0]), self.cfg.get("sale", "securable"), self.sell())) for s, have, *_ in self.offers(k) if have and s["name"] == n]
            if J: self.upf.start(J, k, b_cls(k), c["lvl"], self.gear(), self.tr.s.get("current") or "", True)
        changed = self.seeking(now) or changed
        with self.upf.lock: found, self.upf.news = self.upf.news, []
        for f in found:
            self.upnews = [o for o in self.upnews if o["slot"] != f["slot"]][-3:] + [f]; changed = True
            if self.cfg.get("wsound", True) and winsound:
                try: winsound.MessageBeep(0x40)
                except RuntimeError: pass
        if self.tr.asks and not self.letters(): self.tr.asks = []; changed = True                              # письмо устарело
        with self.pc.lock: news, self.pc.news = self.pc.news, []
        for k in news:
            r = self.pc.res.get(k)
            if r and r.get("value") is not None: self.lt.price(k, r["value"])
            changed = True
        if news: self.lt.save()
        cur = self.lt.sync(self.tr.c, self.tr.s.get("current", ""))
        if cur is not getattr(self, "lcur", None): self.lcur = cur; self.lt.save(); changed = changed or self.tab == "loot"
        if self.tab == "loot" and cur and now - getattr(self, "lseen", 0) > 30: self.lseen = now; changed = True    # время карты идёт
        while self.watch.news:
            n = self.watch.news.pop(0); changed = True
            if self.cfg.get("wletter", True): self.wnews = ([o for o in self.wnews if o[0] != n[0]] + [(*n, now)])[-5:]       # по одной вещи — одно письмо
            if self.cfg.get("wsound", True) and winsound:
                try: winsound.MessageBeep(0x40)
                except RuntimeError: pass
        if self.wnews and now - self.wnews[0][-1] > 1800: self.wnews.pop(0); changed = True            # через полчаса письмо уходит само
        ws = [(e["id"], e["last"]) for e in list(self.watch.items)]
        if ws != getattr(self, "wlast", None): self.wlast = ws; changed = changed or self.tab == "watch"            # пришла цена: показать сразу
        if self.tab == "watch" and now - getattr(self, "wseen", 0) > 30: self.wseen = now; changed = True     # экран слежения: свежие цены
        if not self.pull: changed = self.adapt() or changed        # сменилось разрешение, масштаб или экран
        if changed or now - self.saved > 20: self.save(); self.saved = now
        if changed: self.draw()
        elif self.clock: self.cv.itemconfig(self.clock, text=self.time_text())

    # --- вещи: игра кладёт текст предмета в буфер, когда игрок сам жмёт Ctrl+C
    def clip(self, now):
        if self.item and now - self.item[2] > 30:                # вещь лучше надетой и «Не надел» не нажали — значит, надел
            if self.better(): name = self.item[0]["name"]; self.wear(True); self.say(f"Считаю надетой: {name}", self.undo, 15000)
            else: self.item = None
            return True
        if self.wcand and now - self.wcand[1] > 45: self.wcand = None; return True
        if self.pcard and now - self.pcard[1] > 60: self.pcard = None; return True
        n = u32.GetClipboardSequenceNumber()
        if n == self.seq: return False
        if not u32.IsClipboardFormatAvailable(13): self.seq = n; return False
        try: t = self.r.clipboard_get()
        except tk.TclError: return False                      # буфер занят другой программой, попробуем через полсекунды
        self.seq = n; w = pricewatch.offer(t) if t != self.mycopy else None; self.mycopy = None      # свою же ссылку не предлагаем
        it = pricecheck.parse(t); k = it and self.pc.check(t, it)
        if w: self.wcand = (w, now)
        elif it: self.wcand = None                              # предложение и цена были про прошлую вещь
        if it and not k: self.pcard = None
        if k:                                                   # цена и, если идёт карта, запись в добычу
            r = self.pc.res[k]; en = it["base"] if r["kind"] != "ninja" else pricecheck.stack_en(it)
            nm = it["name"] if it["rar"] in ("Уникальный", "Редкий") else it["base"]
            got, _ = self.lt.add(dict(h=k, name=nm, n=it["stack"], v=r.get("value"), cls=it["cls"], en=en), self.lt.sync(self.tr.c, self.tr.s.get("current", "")), now)
            self.pcard = (k, now, got); self.lt.save()
        got = self.take(t, now) or bool(w) or bool(k)
        if not got and live.item(t): self.say("Вещь не опознана: сначала опознай" if it and it["unid"] else "Вещь из кампании: её цену не ищу" if it and pricecheck.kind(it) in ("gear", "base") else "Такую вещь помощник не оценивает", ms=4000)      # молчать нельзя: кажется, что копирование сломалось
        elif t.lstrip().startswith(live.ALIEN): self.say("Помощник понимает вещи только на русском языке игры", ms=6000)
        return got

    def gear(self): return self.tr.c.setdefault("gear", {}) if self.tr.c else {}

    def take(self, t, now):
        it = gear.parse(t)
        if not it or it.get("unid") or not self.tr.c: return False
        s = gear.slot(self.gear(), it, self.rec or (), self.key() if self.rec is None else None)
        if self.rec is not None: self.gear()[s] = it; self.rec += [s] if s not in self.rec else []
        else: self.item = (it, s, now)
        return True

    def wear(self, yes):
        if yes and self.item:
            s, it = self.item[1], self.item[0]; g = self.gear(); old = g.get(s); g[s] = it; self.item = None; self.save()
            def back():
                if old: g[s] = old
                else: g.pop(s, None)
                self.save(); self.untoast()
            return self.say(f"Записано: {s.lower()}", back)
        self.item = None; self.draw()

    def save(self):
        self.tr.s["log"] = self.log.mark()
        try: self.tr.save()
        except OSError: pass                                   # запишем в следующий раз

    def time_text(self):
        c = self.tr.c
        if not c: return ""
        a = str(act_of(self.tr.zone or "") or c["act"])
        return f"{hms(c['time'].get(a, 0))} / {hms(sum(c['time'].values()))}"

    # --- мышь: короткое нажатие — кнопка, протягивание — перенос окна
    def at(self, e): e.y = int(self.cv.canvasy(e.y)); return e
    def hit(self, e): return (self.spot(e) or (None,) * 5)[4]
    def spot(self, e):
        """Кнопка под мышью: (x0, y0, x1, y1 на холсте, действие). Шапка и подвал стоят на месте, прокручивается только середина."""
        v = e.y - self.off; a, b = self.cut
        if v < self.head: l, y, d = self.hits[:a], v, self.off
        elif v >= self.view_h - self.foot: l, y = self.hits[b:], v + self.px(self.y + 2) - self.view_h; d = e.y - y
        else: l, y, d = self.hits[a:b], e.y, 0
        return next(((x0, y0 + d, x1, y1 + d, f) for x0, y0, x1, y1, f in reversed(l) if x0 <= e.x <= x1 and y0 <= y <= y1), None)

    def over(self, e):
        """Под мышью: курсор, мягкая подсветка кнопки и подсказка к значку."""
        e = self.at(e); edge = self.edge(e); s = None if edge or self.pull else self.spot(e)
        self.cv.config(cursor={"size": "size_nw_se", "low": "size_ns", None: "hand2" if s else ""}.get(edge, "size_we"))
        if s and self.box and s[4] == self.tap: s = None                    # древо подсвечивать не нужно, по нему водят
        if (s and s[:4]) == (self.hover and self.hover[:4]): return
        self.cv.delete("hover"); self.hover = s
        if not s: return
        x0, y0, x1, y1, f = s; w, h = x1 - x0, y1 - y0
        if h < self.px(160):
            self.cv.create_image(x0, y0, image=self.glow(w, h), anchor="nw", tags="hover")
        tip = self.tips.get(id(f))
        if tip:
            i = self.cv.create_text(0, 0, text=tip, fill=TXT, font=(SANS, -self.px(11.5)), anchor="nw", tags="hover"); b = self.cv.bbox(i)
            tw, th = b[2] - b[0] + self.px(14), b[3] - b[1] + self.px(8); o = int(self.cv.canvasy(0))
            x = max(self.px(4), min((x0 + x1) // 2 - tw // 2, self.px(W) - tw - self.px(4))); y = y1 + self.px(4)
            if y + th > o + self.view_h: y = y0 - th - self.px(4)
            self.cv.coords(i, x + self.px(7), y + self.px(4)); self.cv.create_image(x, y, image=self.img("plate", tw / self.k, th / self.k, 4, "#15110c"), anchor="nw", tags="hover"); self.cv.tag_raise(i)
        self.cv.tag_raise("hover")

    def glow(self, w, h):
        """Прозрачная золотая подсветка кнопки под мышью."""
        key = ("glow", w, h)
        if key not in self.imgs:
            q = 3; i = Image.new("RGBA", (w * q, h * q), (0, 0, 0, 0)); r = self.px(5) * q
            ImageDraw.Draw(i).rounded_rectangle((0, 0, w * q - 1, h * q - 1), r, fill=(226, 184, 102, 20), outline=(226, 184, 102, 110), width=max(1, round(self.k * q)))
            self.imgs[key] = ImageTk.PhotoImage(i.resize((w, h), Image.LANCZOS), master=self.r)
        return self.imgs[key]
    def down(self, e): self.d = (e.x_root, e.y_root, self.r.winfo_x(), self.r.winfo_y()); self.moved = False; self.pull = self.edge(self.at(e)); self.grab = self.cam if self.on_map(e) else None
    def move(self, e):
        if self.pull == "low":
            v = (e.y_root - self.r.winfo_y()) / self.k
            if abs(v - (self.view_h / self.k)) >= 4: self.tall(v)
            return
        if self.pull in ("left", "right"):
            x = self.r.winfo_x(); end = x + self.px(W); lo, hi = self.limits(); w = (end - e.x_root if self.pull == "left" else e.x_root - x) / self.k
            if abs(w - W) >= 5:
                if self.pull == "left": self.cfg["x"] = end - self.px(max(lo, min(hi, w)))
                self.widen(w)
            return
        if self.pull:
            z = (e.x_root - self.r.winfo_x()) / (W * self.base)
            if abs(z - self.cfg["zoom"]) >= .02: self.resize(z)
            return
        dx, dy = e.x_root - self.d[0], e.y_root - self.d[1]
        if self.moved or abs(dx) + abs(dy) > 5:
            self.moved = True
            if self.grab: x, y, z = self.grab; self.cam = x - dx / z, y - dy / z, z; return self.paint(1)      # по древу: двигаем само древо
            self.r.geometry(f"+{self.d[2] + dx}+{self.d[3] + dy}")
    def up(self, e):
        if self.pull: self.pull = None
        elif self.moved and self.grab: self.paint()
        elif self.moved: self.cfg.update(x=self.r.winfo_x(), y=self.r.winfo_y()); self.save_cfg(); self.adapt(); self.draw()
        else:
            f = self.hit(self.at(e))
            if f: f()

    # --- размер: 100% подобраны под экран, игрок может сделать крупнее или мельче
    def screen(self):
        """(лево, верх, право, низ) экрана, на котором окно."""
        m = Monitor(); m.n = ctypes.sizeof(m)
        return (m.all.left, m.all.top, m.all.right, m.all.bottom) if self.h and u32.GetMonitorInfoW(wintypes.HANDLE(u32.MonitorFromWindow(wintypes.HWND(self.h), 2)), ctypes.byref(m)) else (0, 0, 1920, 1080)

    def adapt(self):
        """Подогнать размер под экран. Растёт вместе с высотой, как интерфейс игры, и учитывает масштаб Windows. True, если размер изменился."""
        _, t, _, b = self.screen(); dpi = (u32.GetDpiForWindow(wintypes.HWND(self.h)) or 96) / 96
        base = max(.85, min(max((b - t) / 1080, dpi), (b - t) / 840))          # 840: самый высокий экран помощника с запасом
        k = max(.6, min(4, base * self.cfg["zoom"]))
        if abs(k - self.k) < .001 and base == self.base: return False
        self.base, self.k = base, k; self.imgs.clear(); self.parts.clear(); self.cam = None; return True

    def resize(self, z):
        self.cfg["zoom"] = max(.7, min(1.8, round(z, 2))); self.save_cfg()
        if self.adapt(): self.draw()

    def widen(self, w):
        """Ширина окна без изменения размера букв: текст и карточки перестраиваются."""
        global W
        l, _, r, _ = self.screen(); lo, hi = self.limits(); W = self.cfg[self.wkey()] = round(max(lo, min(hi, (r - l) / self.k, w))); self.cam = None; self.save_cfg(); self.draw()

    # окно в высоту или в ширину: у каждого вида свои размеры и своё место на экране
    def wkey(self): return ("s" if self.cfg["compact"] else "w") + "wide" if self.cfg["wide"] else "small" if self.cfg["compact"] else "width"
    def hkey(self): return "hwide" if self.cfg["wide"] else "height"
    def limits(self): return 320, 1900                                    # столбцы появляются сами, см. card

    def turn(self):
        """Повернуть окно: из высокого в широкое, где карточки стоят столбцами, и обратно."""
        c = self.cfg; c["pos"] = {**c["pos"], "wide" if c["wide"] else "tall": [c["x"], c["y"]]}; c["wide"] = not c["wide"]
        c["x"], c["y"] = c["pos"].get("wide" if c["wide"] else "tall", (c["x"], c["y"])); self.cam = None; self.extra = 0; self.save_cfg(); self.draw()

    def tall(self, v):
        """Высота окна; 0 значит по содержимому."""
        _, t, _, b = self.screen(); self.cfg[self.hkey()] = round(max(260, min((b - t) / self.k, v))) if v else 0; self.save_cfg(); self.draw()

    def edge(self, e):
        """За что взялись: угол меняет размер, края меняют ширину и высоту."""
        v = self.view_h - (e.y - self.off)
        if e.x > self.px(W - 18) and v < self.px(18): return "size"
        if v < self.px(6) and not self.cfg["compact"]: return "low"
        return "right" if e.x > self.px(W - 7) else "left" if e.x < self.px(6) else None

    def menu(self, e=None):
        m = tk.Menu(self.r, tearoff=0)
        for n, c in self.tr.s["chars"].items():
            m.add_command(label=("● " if n == self.tr.s["current"] else "    ") + f"{n} {c['cls']} {c['lvl']}", command=lambda n=n: self.person(n))
        cur = self.tr.s["current"]
        if cur: m.add_command(label=f"«{cur}» — не мой персонаж", command=lambda: self.stranger(cur)); m.add_separator()
        m.add_command(label="Окно в высоту" if self.cfg["wide"] else "Окно в ширину", command=self.turn)
        for t, k in (("Компактный вид\tCtrl+F9", 3), ("Клики сквозь окно\tCtrl+F8", 2), ("Скрыть или показать\tCtrl+F7", 1), ("Шаг готов\tCtrl+F10", 4)): m.add_command(label=t, command=lambda k=k: self.q.put(k))
        m.add_separator()
        if self.prices.exe: m.add_command(label=("● " if self.cfg["prices"] else "    ") + "Оверлей цен", command=self.toggle_prices); m.add_separator()
        for a in (1, .95, .85, .7): m.add_command(label=f"Непрозрачность {round(a*100)}%", command=lambda a=a: self.alpha(a))
        m.add_separator(); m.add_command(label="Закрыть помощник", command=self.quit)
        m.tk_popup(self.r.winfo_pointerx(), self.r.winfo_pointery())

    def person(self, n):
        """Показать другого персонажа. Пока игра закрыта, с его зоной, а не с той, где вышел последний."""
        self.tr.select(n); c = self.tr.c; self.item = self.rec = None
        if c["zone"] and not u32.FindWindowW(None, "Path of Exile 2"): self.tr.zone, self.tr.zone_lvl, self.tr.scene = c["zone"], c["zlvl"], ""
        self.save(); self.show(view=None)

    def stranger(self, n):
        """«Это не мой персонаж»: убрать, но на пять секунд оставить возможность вернуть."""
        s = self.tr.s; was, cur, others = s["chars"].get(n), s["current"], list(s["others"]); self.tr.not_mine(n)
        def back(): s["chars"][n] = was; s["current"] = cur; s["others"] = others; self.save(); self.untoast()
        self.save(); self.say(f"Убран: {n}", back)

    def alpha(self, a): self.cfg["alpha"] = a; self.r.attributes("-alpha", a); self.save_cfg()
    def act(self, f, *a, **k): f(*a, **k); self.save(); self.draw()
    def toggle_prices(self):
        on = self.cfg["prices"] = not self.cfg["prices"]; self.save_cfg(); self.draw()
        threading.Thread(target=self.prices.start if on else self.prices.stop, daemon=True).start()

    def quit(self):
        self.r.withdraw(); self.prices.stop(); self.watch.stop.set()                  # оверлей цен закрывается несколько секунд, окно прячем сразу
        self.r.after_cancel(self.job)
        if self.toast: self.r.after_cancel(self.tj)
        self.save(); self.r.destroy()
    def show(self, tab=None, view="keep"):
        if tab: self.tab = tab; self.recent[next(t for t, l in TABS if tab in [k for _, k in l])] = tab
        self.cv.yview_moveto(0); self.back = self.pone = None
        if view != "keep": self.view = view
        self.stage, self.pick, self.page, self.cam, self.sel, self.mopen = None, False, None, None, None, None; self.help = False
        self.draw()

    # --- для новичка
    def say_how(self, t): return novice.fill(t, self.option)
    def easy(self): return self.cfg["novice"] and not self.cfg["compact"]

    def about(self):
        """Что на этом экране. Само показывается один раз, потом по кнопке «?»."""
        new = self.easy() and self.tab not in self.cfg["known"]
        if self.tab not in novice.ABOUT or not (self.help or new): return
        title, lines = novice.ABOUT[self.tab]
        def ok(): self.help = False; self.cfg["known"] = list({*self.cfg["known"], self.tab}); self.save_cfg(); self.draw()
        def body(x, w):
            self.y = self.text(x, self.y, title, OK, 14, True, w)[2] + 2
            for t in lines: self.y = self.text(x, self.y, self.say_how(t), TXT, 12.5, w=w)[2] + 4
            self.y += 2; self.buttons(x, [("Понятно", ok)] + ([("Словарь", lambda: (ok(), self.show("words")))] if self.tab != "words" else [])); self.y += 24
        self.card(body)

    def words(self, c):
        pick = lambda n: (setattr(self, "part", n), setattr(self, "word", None), self.draw())
        self.chips([(t, n == self.part, self.acc if n == self.part else TXT, lambda n=n: pick(n)) for n, (t, _) in enumerate(novice.WORDS)], P - 4, W - 2 * P + 8, 28, 12.5); self.y += 6
        for t, l in novice.WORDS[self.part:self.part + 1]:
            def body(x, w):
                for n, d in l:
                    y = self.y; on = self.word == n; self.y = self.text(x, y, n, self.acc if on else TXT, 13, on, w - 24)[2]; self.text(x + w, y - 1, "–" if on else "+", DIM, 15, anchor="ne")
                    if on: self.y = self.text(x, self.y, self.say_how(d), DIM, 12.5, w=w)[2] + 2
                    self.zone(x - 6, y - 2, x + w + 6, self.y + 2, lambda n=n, on=on: (setattr(self, "word", None if on else n), self.draw())); self.y += 4
                self.y -= 4
            self.card(body)

    def meet(self):
        """Знакомство: четыре шага, после которых можно играть."""
        hero = self.hero(); done = lambda: (self.cfg.update(met=True), self.save_cfg(), self.draw())
        def hi(x, w):
            self.y = self.text(x, self.y, "Привет! Это твой помощник", TXT, 17, True, w)[2] + 2
            self.y = self.text(x, self.y, "Он подсказывает, куда идти, какие умения брать и что надеть. Он сам видит, где ты, и ничего не нажимает за тебя. Осталось четыре шага.", TXT, 13, w=w)[2]
        self.card(hi)
        if not hero: return self.starter()
        def row(x, w, ok, n, t, d):
            y = self.y; self.pic(x, y + 4, "check" if ok else "ring", 14, 14, OK if ok else GOLD); self.y = self.text(x + 24, y, f"{n}. {t}", DIM if ok else TXT, 14, True, w - 24)[2]
            if d: self.y = self.text(x + 24, self.y, d, DIM, 12.5, w=w - 24)[2]
            self.y += 8
        k, why_ = suggest.best(hero, novice=self.cfg["novice"]); tip = ("Выбрана тобой" if self.picked() else f"Советую её: {why_}" if k == self.key() else f"Советую «{plan(k)['name']}»: {why_}") + ". Нажми сюда, чтобы сравнить и выбрать"
        def body(x, w):
            y = self.y; row(x, w, True, 1, "Кем играешь: " + hero, "Нажми сюда, чтобы выбрать другой класс"); self.zone(x - 6, y - 4, x + w + 6, self.y - 4, lambda: (setattr(self, "pick", True), self.draw()))
            y = self.y; row(x, w, True, 2, "Сборка: " + plan(self.key())["name"], tip); self.zone(x - 6, y - 4, x + w + 6, self.y - 4, lambda: self.show("builds", None))
            full = self.option("fullscreen") == "true" and self.option("borderless_windowed_fullscreen") != "true"
            row(x, w, self.option("fullscreen") is not None and not full, 3, "Чтобы окно было видно в игре", "В игре: Настройки → Графика → Режим «Оконный без рамки»")
            row(x, w, "helper" in (self.option("item_filter") or "").lower(), 4, "Чтобы видеть нужную добычу", "В игре: Настройки → Игра → Фильтр предметов → Helper Auto")
            self.y = self.text(x, self.y, "Галочки 3 и 4 появятся, когда игра сохранит настройки, обычно после выхода из неё. Ждать их не нужно.", DIM, 12, w=w)[2] + 8; self.buttons(x, (("Начать", done),)); self.y += 24
        self.card(body)

    # --- кирпичики рисования; все размеры в точках 96 dpi
    def px(self, v): return round(v * self.k)

    def img(self, kind, w, h, r, col):
        """Сглаженная картинка: плашка, кружок, галочка или звезда."""
        key = (kind, w, h, r, col)
        if key not in self.imgs:
            a, b, q = self.px(w), self.px(h), 4
            m = Image.new("L", (a * q, b * q), 0); d = ImageDraw.Draw(m); box = (0, 0, a * q - 1, b * q - 1)
            if kind in ("panel", "plate", "button", "rule"): self.imgs[key] = ImageTk.PhotoImage(self.slab(kind, a, b, self.px(r), col), master=self.r); return self.imgs[key]
            if kind == "ring": d.ellipse((q, q, a * q - q, b * q - q), outline=255, width=round(1.6 * self.k * q))
            elif kind == "star": d.polygon([(a * q * x, b * q * y) for x, y in ((.5, 0), (.63, .37), (1, .5), (.63, .63), (.5, 1), (.37, .63), (0, .5), (.37, .37))], fill=255)
            elif kind == "check":
                d.ellipse(box, fill=255); d.line([(a * q * .28, b * q * .52), (a * q * .44, b * q * .68), (a * q * .73, b * q * .34)], fill=0, width=round(1.8 * self.k * q), joint="curve")
            else: d.rounded_rectangle(box, self.px(r) * q, fill=255)
            i = Image.new("RGBA", (a, b), col); i.putalpha(m.resize((a, b), Image.LANCZOS)); self.imgs[key] = ImageTk.PhotoImage(i, master=self.r)
        return self.imgs[key]

    def slab(self, kind, a, b, r, col):
        """Плита в духе интерфейса игры: камень с градиентом, бронзовая рамка, золотые уголки; кнопка — литое золото; линия с ромбом.
        Рамку со сглаживанием рисуем один раз маленьким образцом и растягиваем по девяти частям: большая плашка строится за доли миллисекунды."""
        q = 4; t = max(1, round(self.k * q))
        rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        light = lambda c, f: tuple(min(255, round(v * f)) for v in rgb(c))
        if kind == "rule":                                  # тонкая золотая линия, гаснет к краям, ромб посередине
            A, B = a * q, b * q; i = Image.new("RGBA", (A, B), (0, 0, 0, 0)); d = ImageDraw.Draw(i); m = B // 2; c = rgb(col)
            for x in range(0, A, q): d.line([(x, m), (x + q, m)], fill=c + (round(255 * (1 - abs(x / A * 2 - 1)) ** .6),), width=t * 2)
            s2 = B // 2 - t; d.polygon([(A / 2, m - s2), (A / 2 + s2, m), (A / 2, m + s2), (A / 2 - s2, m)], fill=c + (255,), outline=rgb(SHINE) + (255,))
            return i.resize((a, b), Image.LANCZOS)
        C = max(r, self.px(9)) + 2; T = 2 * C + 2           # образец: уголки по C точек и полоска между ними
        key = ("frame", kind, r, col, C)
        if key not in self.parts:
            A = R = T * q; R = r * q; m = Image.new("L", (A, A), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, A - 1, A - 1), R, fill=255)
            o = Image.new("RGBA", (A, A), (0, 0, 0, 0)); d = ImageDraw.Draw(o); edge = rgb("#f3d58f" if kind == "button" else SHINE if kind == "plate" else EDGE)
            d.rounded_rectangle((0, 0, A - 1, A - 1), R, outline=edge + (255,), width=t)
            if kind != "button": d.line([(R, t * 2), (A - R, t * 2)], fill=light(col, 1.6) + (90,), width=t)     # блик по верхнему краю
            if kind == "panel":                                                                                 # золотые ромбы по углам
                s2 = 3 * t; g = rgb(SHINE) + (255,); u = max(R * .55, 5 * t)
                for x, y in ((u, u), (A - u, u), (u, A - u), (A - u, A - u)): d.polygon([(x, y - s2), (x + s2, y), (x, y + s2), (x - s2, y)], fill=g)
            self.parts[key] = m.resize((T, T), Image.LANCZOS), o.resize((T, T), Image.LANCZOS)
        mask, over = (self.nine(x, a, b, C) for x in self.parts[key])
        top, low = (light(col, 1.35), light(col, .72)) if kind == "button" else (light(col, 1.18), light(col, .82))
        g = Image.new("RGBA", (1, b)); g.putdata([tuple(round(u + (v - u) * y / max(1, b - 1)) for u, v in zip(top, low)) + (255,) for y in range(b)])
        i = g.resize((a, b)); i.putalpha(mask)
        return Image.alpha_composite(i, over)

    @staticmethod
    def nine(im, a, b, C):
        """Растянуть образец на a×b: уголки как есть, края и середина тянутся."""
        T = im.size[0]
        if a < 2 * C or b < 2 * C: return im.resize((max(1, a), max(1, b)), Image.LANCZOS)
        out = Image.new(im.mode, (a, b)); xs = ((0, C, 0, C), (C, T - C, C, a - C), (T - C, T, a - C, a)); ys = ((0, C, 0, C), (C, T - C, C, b - C), (T - C, T, b - C, b))
        for x0, x1, X0, X1 in xs:
            for y0, y1, Y0, Y1 in ys:
                if X1 > X0 and Y1 > Y0: out.paste(im.crop((x0, y0, x1, y1)).resize((X1 - X0, Y1 - Y0), Image.NEAREST), (X0, Y0))
        return out

    def pic(self, x, y, kind, w, h, col, r=0): return self.cv.create_image(self.px(x), self.px(y), image=self.img(kind, round(w), round(h), r, col), anchor="nw")

    def text(self, x, y, t, col=TXT, size=13, bold=False, w=None, anchor="nw"):
        """Пишет текст, возвращает (номер, правый край, низ)."""
        head = bold and size >= 14 and len(t) > 2                       # заголовки — шрифтом с засечками, как в игре
        f = (SERIF, -self.px(size + 1), "bold") if head else ("Segoe UI Semibold" if bold else SANS, -self.px(size))
        i = self.cv.create_text(self.px(x), self.px(y), text=t, fill=col, font=f, anchor=anchor, width=self.px(w) if w else 0)
        b = self.cv.bbox(i); return i, b[2] / self.k, b[3] / self.k

    def zone(self, x0, y0, x1, y1, f, tip=None):
        self.hits.append((*map(self.px, (x0, y0, x1, y1)), f))
        if tip: self.tips[id(f)] = tip

    def card(self, body, click=None, full=False):
        """Плашка, высота по содержимому. body(x, ширина). В широком окне встаёт в самый короткий столбец; full — всё равно во всю ширину."""
        global W, V
        if self.cols < 2 or full: return self.panel(P, W - 2 * P, body, click)
        if not self.row or self.row[1] != self.y:                                                # между карточками что-то нарисовали: столбцы заново
            k = len(self.runs); self.runs.append(0); self.row = [[self.y] * (self.plan[k] if self.plan and k < len(self.plan) else self.cols), self.y]
        self.runs[-1:] = [q + 1 for q in self.runs[-1:]]; tops = self.row[0]; n = len(tops); i = tops.index(min(tops)); w = (W - 2 * P - 8 * (n - 1)) / n; x = P + i * (w + 8); was = W, V
        W, V, self.y = x + w + P, w + 2 * P, tops[i]                                             # правый край и ширина этого столбца
        try: self.panel(x, w, body, click)
        finally: W, V = was
        tops[i] = self.y; self.y = self.row[1] = max(tops)

    def panel(self, x, w, body, click):
        y0 = self.y; self.y += 10; n = len(self.hits)
        body(x + 12, w - 24); self.y += 10
        self.cv.tag_lower(self.pic(x, y0, "panel", w, self.y - y0, CARD, 6))
        if click: self.hits.insert(n, (*map(self.px, (x, y0, x + w, self.y)), click))
        self.y += 8

    def chips(self, items, x, w, h=28, size=12.5):
        """Ряд равных кнопок: (надпись, выбрана, цвет, действие)."""
        s = w / len(items)
        for i, (t, on, col, f) in enumerate(items):
            if on: self.pic(x + i * s + 2, self.y + 2, "plate", s - 4, h - 4, CHIP, 4)
            self.text(x + i * s + s / 2, self.y + h / 2, t, col, size, on, anchor="center"); self.zone(x + i * s, self.y, x + i * s + s, self.y + h, f)
        self.y += h

    def bar(self, x, y, w, part, col, h=4):
        self.pic(x, y, "box", w, h, "#2a231a", h / 2)
        if part > 0: self.pic(x, y, "box", max(h, w * min(1, part)), h, col, h / 2)

    # --- данные для окна
    def xp(self, lvl, z):
        if not z: return "", DIM
        safe, d = 3 + lvl // 16, lvl - z
        if d < -safe: return f"Зона {z} ур.: ты отстаёшь, опыт урезан", RED
        if d > safe: return f"Зона {z} ур.: ты её перерос, иди дальше", GOLD
        return f"Зона {z} ур.: опыт без потерь", OK

    def hero(self):
        """Чью сборку показывать: выбор игрока, иначе класс из лога."""
        c = self.tr.c
        return (c and (c.get("build") or base(c["cls"]))) or self.cfg.get("build")

    def choose(self, cls):
        c = self.tr.c
        if c and base(c["cls"]):
            c.pop("build", None); c["alt"] = c["sure"] = False
            if cls != base(c["cls"]): c["build"] = cls
            self.save()
        else: self.cfg.update(build=cls, alt=False, sure=None); self.save_cfg()
        self.bopen = None; self.show("builds" if self.cfg["met"] or c else None)                   # класс известен, теперь сборка

    def key(self):
        """Ключ сборки: класс и номер, см. build.key_of. Сборки, которой больше нет, тоже нет: берётся первая."""
        h = self.hero(); v = self.variant()                                   # 3 — сборка из файла
        k = h and key_of(h, v); return k if not h or k in FILE or k in keys(h) else h

    def variant(self):
        """Какая из сборок класса выбрана. Выбор, сделанный до входа в игру, остаётся, когда журнал назовёт класс."""
        c = self.tr.c; mine = self.cfg.get("alt") if self.hero() == self.cfg.get("build") else False
        return c.get("alt", mine) if c and base(c["cls"]) else self.cfg.get("alt")

    def retire(self):
        """Один раз: сборки под 0.5 убраны, их места заняли другие. Кто играл такой, пусть выберет заново, а не сменит сборку молча."""
        if self.cfg.get("lib") == 1: return
        self.cfg["lib"] = 1; hit = False
        for s, cls in [(c, c.get("build") or base(c["cls"])) for c in self.tr.s["chars"].values()] + [(self.cfg, self.cfg.get("build"))]:
            if (cls, s.get("alt") or False) in (("Копейщица", True), ("Монах", False)) and s.get("sure", "alt" in s and s is not self.cfg): s["alt"] = s["sure"] = False; hit = True
        if hit: self.cfg["news"] = self.cfg["news"][-4:] + ["Сборки под 0.5 убраны: Кровоточащее копьё и прежняя Штормовая волна. Выбери новую во вкладке «Умения»"]
        self.save(); self.save_cfg()

    # --- помощник сам советует сборку
    def picked(self):
        """Игрок уже сам выбрал сборку: для этого персонажа или до входа в игру."""
        c, g, me = self.tr.c, self.cfg, self.hero(); early = bool(me) and me == g.get("build") and g.get("sure", me if g.get("alt") else None) == me
        return c.get("sure", "alt" in c or early) if c and base(c["cls"]) else early

    def advice(self):
        """Совет: (сборка, почему, менять ли уже выбранную) или None."""
        k, c = self.key(), self.tr.c or {}; me = self.hero()
        if not me or k[-1] == "3": return None
        T, g, lvl = self.took(), c.get("gear", {}), max(1, c.get("lvl") or 1)
        if not self.picked(): return (*suggest.best(me, T, g, lvl, self.cfg["novice"]), False)
        o = suggest.other(k, T, g, lvl); n = len(suggest.nodes(T)); was = c.get("stay")
        return (*o, True) if o and not (was and was[0] == k and n < was[1] + 15) else None

    def offer(self):
        """Карточка с советом на главном экране."""
        q = self.advice()
        if not q: return
        k, why_, swap = q; b, now = plan(k), self.key(); rest = [o for o in keys(self.hero()) if o != k]
        def keep():
            c = self.tr.c; c["stay"] = [now, len(suggest.nodes(self.took()))]; self.save(); self.draw()
        def body(x, w):
            self.y = self.text(x, self.y, "Похоже, ты играешь другой сборкой" if swap else "Какой сборкой играть?", GOLD, 14, True, w)[2] + 2
            self.y = self.text(x, self.y, ("Больше подходит: " if swap else "Советую: ") + b["name"], TXT, 14, True, w)[2]
            self.y = self.text(x, self.y, FEEL[k], TXT, 12.5, w=w)[2]
            self.y = self.text(x, self.y, "Почему: " + why_, DIM, 12.5, w=w)[2] + 1
            if not swap: self.y = self.text(x, self.y, f"Другая: {plan(rest[0])['name']}. {FEEL[rest[0]]}" if len(rest) == 1 else f"Есть ещё {len(rest)}: " + ", ".join(f"«{plan(o)['name']}»" for o in rest), DIM, 12.5, w=w)[2] + 1
            self.y += 5; self.buttons(x, (("Переключить" if swap else "Играть этой", lambda: self.pickb(num(k))), ("Оставить мою", keep) if swap else ("Сравнить", lambda: self.show("builds", None)))); self.y += 24
        self.card(body)

    def autobuild(self, now):
        """Сборка сама: советуемую включает без кнопки, при другом стиле игры сама переключает. 20 секунд можно вернуть."""
        c = self.tr.c
        if not self.cfg.get("autob", True) or now < getattr(self, "abnext", 0) or not c or not base(c["cls"]): return False
        self.abnext = now + 10; q = self.advice()
        if not q: return False
        k, why_, swap = q; old = self.key(); n = len(suggest.nodes(self.took()))
        self.pickb(num(k)); c["stay"] = [self.key(), n]; back = self.undo
        def undo():
            back(); c["sure"] = True; c["stay"] = [self.key(), n]; self.save(); self.untoast()       # вернул — больше сам не трогаю, пока стиль заметно не сменится
        self.say(("Сменил сборку: " if swap else "Выбрал сборку: ") + plan(self.key())["name"], undo, 20000)
        self.save(); return True

    def alt(self, on):
        c = self.tr.c
        if c and base(c["cls"]): c["alt"] = on; c["sure"] = True; self.save()
        else: self.cfg.update(alt=on, sure=self.hero()); self.save_cfg()
        self.show()

    # --- обновления: качает отдельный поток, здесь только итоги
    def renew(self, now, live):
        """Принять итоги обновления, по времени запустить новое. True, если надо перерисовать."""
        if self.upt is not None and now > self.upt and not self.busy: self.check()
        hit = False
        while not self.inbox.empty():
            k, t = self.inbox.get(); hit = True
            if k == "done": self.busy = False; self.lit = None; self.hand and (self.result() if self.ran else self.check())      # нажали во время обычной проверки: повторить по-настоящему
            else: self.stale = self.stale or k in ("data", "app"); self.cfg["news"] = [q for q in self.cfg["news"] if q != t][-4:] + [t]; self.save_cfg()
        if self.stale and not self.busy and (self.hand or not live) and not self.game and now - self.born > 5 and self.mx: self.stale = False; self.r.after(50, self.restart)      # после этого круга, чтобы не рисовать в закрытом окне
        return hit

    def update(self):
        """Кнопка «Обновить»: проверить сейчас и сразу включить новое, даже если автообновление выключено."""
        self.hand, self.told = True, None
        if not self.busy: self.check()
        self.draw()

    def result(self):
        """Чем кончилось нажатие «Обновить». Если новое скачалось, hand остаётся: помощник сейчас откроется заново."""
        err = next((q.split(": ", 1)[-1] for q in fresh.State().get("err") or () if q.startswith("помощник:")), None)
        if self.stale: self.told = ("Новое скачано. Включится, когда закроешь игру." if self.game else "Новое скачано, открываюсь заново…", OK); return
        self.hand = False
        self.told = (f"Не вышло: {err}." if err and re.search("[а-яё]", err) and not re.search(r"urlopen|\[", err) else "Не вышло: нет связи с сайтом обновлений. Проверь интернет и нажми ещё раз.", GOLD) if err else ("У тебя последняя версия.", OK)

    def check(self):
        self.busy = True; self.upt = time.time() + 6 * 3600; hand = self.ran = self.hand; net = self.cfg["fresh"] or hand
        def work():
            try: fresh.check(lambda k, t: self.inbox.put((k, t)), net, hand)
            except Exception: self.inbox.put(("done", ""))                       # обновление не должно ронять окно
        threading.Thread(target=work, daemon=True).start()

    def restart(self):
        """Открыться заново с новыми данными. Только когда игра закрыта."""
        ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(self.mx)); self.mx = None; self.quit()
        subprocess.Popen([sys.executable, "-X", "utf8", os.path.abspath(__file__)], cwd=HERE, **Prices.QUIET)

    # --- письма о покупке
    def letters(self):
        fresh_ = lambda q: abs(time.time() - time.mktime(time.strptime(q["ts"], "%Y/%m/%d %H:%M:%S"))) < 180
        return [q for q in self.tr.asks if fresh_(q)]

    def letter(self, q):
        def body(x, w):
            self.y = self.text(x, self.y, "Хотят купить у тебя", OK, 12.5, True)[2] + 1
            self.y = self.text(x, self.y, q["item"] or cut(q["text"], 160), TXT, 17 if q["item"] else 13.5, True, w)[2] + 1
            if q["price"]: self.y = self.text(x, self.y, "за " + q["price"], GOLD, 15, True, w)[2] + 1
            self.y = self.text(x, self.y, f"{q['who']} · {q['ts'][11:16]}", DIM, 12.5, w=w)[2] + 6
            def off(): self.tr.asks = [o for o in self.tr.asks if o is not q]; self.draw()
            self.buttons(x, (("Ответ в буфер", lambda: self.copy(f"@{q['who']} минуту, сейчас отвечу", "Открой чат (Enter) и нажми Ctrl+V")), ("Убрать", off))); self.y += 24
        self.card(body)

    # --- сборки из файлов .build: сами появляются, сами обновляются
    def follow(self, first=False):
        """Проверить файлы сборок. True, если что-то поменялось."""
        lvl = max(1, self.tr.c["lvl"]) if self.tr.c else 1; phase(lvl); follow.take(); now = follow.files([*self.files, *self.found]); told = None
        for p in [p for p in self.files if p not in now]: del self.files[p]; told = told or ""
        for p, m in now.items():
            old = self.files.get(p)
            if self.skip.get(p) == m or old and old["mark"] == m: continue
            b = follow.read(p); new = b and b["name"] not in follow.OWN and follow.make(b)
            if not new:
                if b or not old: self.skip[p] = m                             # не сборка или наша; недописанный файл проверим ещё раз
                continue
            was = follow.make(old["raw"]) if old else None; d = follow.diff(was, new) if was else ""
            self.files[p] = {"mark": m, "raw": b, "note": f"Обновилась {time.strftime('%d.%m')}: {d}" if d else old["note"] if old else ""}
            if was: told = f"Сборка обновилась: {new[1]['name']}. {d}" if d else told or ""
            elif not first: told = f"Новая сборка: {new[1]['name']}"; self.cfg.setdefault("file", {})[new[0]] = p; self.save_cfg()
            else: told = told or ""
            if not was and not first and new[0] == self.hero(): told = (told, p)
        if told is None and self.flvl == lvl: return False
        self.flvl = lvl
        for k in list(FILE): del FILE[k]; tv.PLANS.pop(k, None); TREE.pop(k, None)
        for p, f in self.files.items():
            q = follow.who(f["raw"])[0]; mine = [x for x in self.files if follow.who(self.files[x]["raw"])[0] == q]; pick = self.cfg.get("file", {}).get(q)
            if p != (pick if pick in mine else max(mine, key=lambda x: self.files[x]["mark"][0])): continue
            _, b, P, t = follow.make(f["raw"]); b["note"] = f["note"]; b["path"] = p; FILE[q + "3"] = b; tv.PLANS[q + "3"] = [x[:3] for x in P if x[3] >= lvl]; TREE[q + "3"] = t
        if told is not None or first:
            p = os.path.join(os.path.dirname(CFG), "builds.json")
            try:
                with open(p + ".tmp", "w", encoding="utf8") as f: json.dump(self.files, f, ensure_ascii=False)
                os.replace(p + ".tmp", p)
            except OSError: pass
        self.stage = self.page = self.cam = self.sel = None
        if isinstance(told, tuple):                                          # файл скачали ради нынешнего персонажа: сразу включаем
            c = self.tr.c; s = c if c and base(c["cls"]) else self.cfg; v = self.variant() or False; s["alt"] = 3; self.save(); self.save_cfg()
            def back(): s["alt"] = v; self.save(); self.save_cfg(); self.untoast()
            self.say(told[0] + ". Включена", back)
        elif told: self.say(told)
        return True

    def use(self, p):
        """Включить сборку из файла."""
        self.cfg.setdefault("file", {})[follow.who(self.files[p]["raw"])[0]] = p; self.save_cfg(); self.flvl = None; self.follow(); self.alt(3)

    def copy(self, t, name):
        self.r.clipboard_clear(); self.r.clipboard_append(t); self.mycopy = t; self.say(name)
    mycopy = None

    def say(self, t, undo=None, ms=None):
        self.toast, self.undo = t, undo; self.draw()
        if self.tj: self.r.after_cancel(self.tj)
        self.tj = self.r.after(ms or (5000 if undo else 1800), self.untoast)

    def untoast(self):
        if self.tj: self.r.after_cancel(self.tj)
        self.toast = self.tj = self.undo = None; self.draw()

    def mine(self, c, z, shown):
        """Карточка сборки: чем бить сейчас, что вставить и купить на этом уровне, куда вести пассивку."""
        k = self.key()
        if not k:
            def ask(x, w): self.y = self.text(x, self.y, "Выбери сборку — подсказки подстроятся под неё", GOLD, 13, w=w)[2]
            return self.card(ask, lambda: (self.expand(), self.show("gems")))
        b, lvl = plan(k), max(1, c["lvl"]); fat = bool(z and advice(z)); top = 1 if fat else 3; town = "town" in (self.tr.zone or "").lower()
        jobs = [q for q in self.jobs() if q[1] != shown]; nodes = [p for p in TREE.get(k, {}).get("nodes", ()) if p[0] >= lvl]; T = self.took(); free = lvl - 1 - self.spent() if T is not None else 0
        if T is not None: nodes = [(0, 0, tv.NODES[q[-1][0]][3]) for q in tv.steps(k) if any(n[0] not in T for n in q)]
        def more(): self.more = not self.more; self.draw()
        def body(x, w):
            y = self.y; self.text(x + w, y + 1, ("свернуть" if self.more else f"ещё {len(jobs) - top}") if len(jobs) > top else "", self.acc, 12, anchor="ne"); self.zone(x + w - 70, y - 8, x + w + 12, y + 20, more) if len(jobs) > top else None; i, r, self.y = self.text(x, y, b["name"] + " ›", self.acc, 14, True, w - 75); self.zone(x - 6, y - 6, min(r + 6, x + w - 72), self.y + 1, lambda: self.show("builds", None)); self.y += 3
            def row(t, v, col=TXT): y = self.y; self.text(x, y, t, DIM, 12.5); self.y = self.text(x + 66, y, v, col, 12.5, w=w - 66)[2] + 3
            if not town: row("Как бить", coach.fight(b, False, lvl))
            for q in jobs[:99 if self.more else top]:
                self.y += 1; self.mark(x, "star", GOLD, q[2], TXT, 13, False, w, lambda q=q: self.flip(lambda: self.tick(q[1]), q[2]))
                if q[3] and not q[1].startswith(("w:", "f:")): self.y = self.text(x + 22, self.y - 1, q[3], DIM, 12, w=w - 22)[2]
                self.y += 3
            tip = b["stages"][self.my_stage()][3]
            if tip and not town and not fat: row("Совет", tip[0])
            g = c.get("gear", {}); weak = [gear.wrong(k, g)] if gear.wrong(k, g) else [t for _, t in gear.holes(g, b_cls(k), k, lvl, c["done"], self.pen(c))]
            if weak: y = self.y; row("Вещи", weak[0] + "  ›", GOLD); self.zone(x - 6, y - 1, x + w + 6, self.y, self.open_gear)
            if nodes:
                y = self.y; row("В древе", (f"свободно очков: {free}, " if free > 0 else "") + f"бери узлы к «{nodes[0][2]}»  ›", GOLD if free > 0 else TXT); self.zone(x - 6, y - 1, x + w + 6, self.y, self.open_tree)
            elif TREE.get(k): y = self.y; row("В древе", "путь сборки пройден. Куда вкладывать новые очки, смотри в гайде  ›", DIM); self.zone(x - 6, y - 1, x + w + 6, self.y, lambda: self.show("builds", None))
            self.y -= 3
        self.card(body)

    def open_gear(self):
        self.expand(); self.show("gear")

    def expand(self):
        if self.cfg["compact"]: self.cfg["compact"] = False; self.save_cfg()      # в маленьком окне вкладок нет

    def open_tree(self):
        self.expand(); self.look = "near"; self.show("tree")

    def boss(self, z):
        for name, dmg, tips, res, charm in advice(z) if z else ():
            def body(x, w):
                self.y = self.text(x, self.y, "Босс: " + name, RED, 13.5, True, w)[2] + 3
                o = x
                for d in dmg:
                    t, col = DMG[d]; i, r, b = self.text(o + 7, self.y + 2, t, col, 11.5); self.cv.tag_lower(self.pic(o, self.y, "box", r - o + 7, 20, CHIP, 6), i); o = r + 12
                self.y += 24
                if self.key() and not self.view: self.y = self.text(x, self.y, coach.fight(plan(self.key()), True, max(1, self.tr.c["lvl"])), self.acc, 12.5, w=w)[2] + 4
                for t in tips: y = self.y; self.text(x, y, "•", DIM, 12.5); self.y = self.text(x + 12, y, t, TXT, 12.5, w=w - 12)[2] + 2
                low = gear.total(self.tr.c["gear"], self.tr.c["done"], self.pen(self.tr.c)) if self.tr.c and len(self.tr.c.get("gear", {})) > 3 else None
                el = [gear.NAME[k] + f" {low.get(k, 0):g}%" for d, k in (("о", "fire"), ("х", "cold"), ("м", "light"), ("т", "chaos")) if d in dmg] if low else []
                if el: self.y = self.text(x, self.y + 1, "У тебя по вещам: " + ", ".join(el), TXT, 12.5, w=w)[2]
                t = ". ".join(filter(None, (res, charm)))
                if t: self.y = self.text(x, self.y + 1, t, GOLD, 12.5, w=w)[2]
            self.card(body)

    # --- окно целиком
    def draw(self):
        global W, V; l, _, r, _ = self.screen(); V = W = min(self.cfg[self.wkey()], round((r - l) / self.k)); self.cols, self.row, self.runs = max(1, int((W - 2 * P + 8) // 330)), None, [];      # столбцов столько, сколько входит по ширине
        self.clock, self.hits, self.y, self.box = None, [], 0, None
        self.cv.delete("all"); self.hover, self.tips = None, {}; phase(self.tr.c["lvl"] if self.tr.c else 1)
        if len(self.imgs) > 160: self.imgs.clear()               # окно перерисовано целиком: старые картинки больше не на холсте
        tr, c, small = self.tr, self.tr.c, self.cfg["compact"]
        self.acc = BUILDS[self.hero()]["color"] if self.hero() else GOLD
        self.header(tr, c)
        if self.through: self.y = self.text(P + 2, self.y, "Клики идут сквозь окно. Вернуть: Ctrl+F8", GOLD, 12)[2] + 6
        if not small:
            group, subs = next(g for g in TABS if self.tab in [k for _, k in g[1]])
            self.chips([(t, t == group, GOLD if t == group else TXT, lambda t=t, l=l: self.show(self.recent.get(t, l[0][1]), None)) for t, l in TABS], P - 4, (W - 2 * P + 8) * (.56 if W >= 900 else 1), 32, 13.5); one = W >= 900      # в широком окне обе строки вкладок рядом
            if len(subs) > 1: self.y += -29 if one else 2; self.chips([(t, k == self.tab, GOLD if k == self.tab else DIM, lambda k=k: self.show(k, None)) for t, k in subs], P + (W - 2 * P) * .6 if one else P, (W - 2 * P) * (.4 if one else 1), 26, 12); self.y += 3 * one
            self.y += 8
        self.head = self.px(self.y); nh = len(self.hits); self.cv.addtag_all("head"); self.cv.tag_lower(self.cv.create_rectangle(0, 0, self.px(W), self.head, fill=BG, width=0, tags="head"), "head")
        for q in self.letters()[-2:]: self.letter(q)
        for n in self.wnews[-2:]: self.cheap(n)
        for f in self.upnews[-2:]: self.upcard(f)
        if self.tab == "route" and not small and not self.view: self.whatsnew()
        if self.tab == "route" and self.tr.c and not self.tr.c.get("run") and self.lt.last():          # между картами: совет, если есть что сказать
            adv = loot.advise(self.lt, sorted(self.lt.maps.values(), key=lambda m: m["t"]), self.pc.tier, lambda v: self.money(v, self.watch.league()))
            if adv and adv["say"] and (adv["down"] or adv["best"] != adv["cur"]): self.mapcard(adv, False)
        card = self.pcard and self.pcard[0] in self.pc.res; both = card and self.item and self.pcard[1] != self.item[2]      # скопировали вещь, а следом — валюту: карточки две
        if both: self.pricecard()
        if self.item and c: self.fresh(c)
        elif card: self.pricecard()
        if self.wcand and not (card and self.pcard[1] == self.wcand[1]) and not (self.item and self.item[2] == self.wcand[1]): self.woffer()
        tab = "route" if small else self.tab; meet = not small and not self.cfg["met"] and not c and tab == "route"
        if not small and not meet: self.about()
        if meet: self.classes() if self.pick else self.meet()
        elif tab in ("gems", "how", "builds", "tree", "gear", "market", "find"):
            if self.pick or not self.hero(): self.classes() if self.pick else self.starter()
            else: {"gems": self.build, "how": self.build, "builds": self.builds, "tree": self.tree, "gear": self.things, "find": self.find, "market": self.market}[tab](self.key())
        else: {"route": self.route, "bonus": self.bonuses, "maps": self.maps, "run": self.run, "words": self.words, "set": self.settings, "watch": self.watching, "loot": self.looting, "auction": self.auction, "ninja": self.ninjas}[tab](c)
        need = [min(self.cols, q) for q in self.runs]
        if not self.plan and any(0 < q < self.cols for q in need):                                # карточек меньше, чем столбцов: растянуть их на всё окно
            self.plan = [max(1, q) for q in need]
            try: return self.draw()
            finally: self.plan = None
        nf, y = len(self.hits), self.y; self.cv.addtag_all("body")
        if not small or self.toast: self.footer(c)
        self.cut = nh, nf; self.foot = self.px(self.y + 2) - self.px(y)
        for i in self.cv.find_all():
            if not self.cv.gettags(i): self.cv.itemconfig(i, tags="foot")
        if self.foot: self.cv.tag_lower(self.cv.create_rectangle(0, self.px(y), self.px(W), self.px(self.y + 2), fill=BG, width=0, tags="foot"), "foot")
        if self.box and self.cfg[self.hkey()] and not small and self.cols < 2:      # древо занимает всю свободную высоту
            was = self.MAP; self.extra += self.cfg[self.hkey()] - self.y - 2
            self.extra = max(160, min(1400, self.map_h() + self.extra)) - self.map_h()
            if abs(self.MAP - was) > 3: self.cam = None; return self.draw()
        self.fit()

    def fit(self):
        """Окно не уходит за край экрана. Что не влезло по высоте, прокручивается колесом."""
        left, top, right, low = self.screen(); room = low - top; w, h = self.px(W), self.px(self.y + 2)
        # широкое окно на коротких экранах ниже заданной высоты
        v = self.view_h = min(room, self.px(self.cfg[self.hkey()]) if self.cfg[self.hkey()] and not self.cfg["compact"] else h, h if self.cfg["wide"] else 99999); self.full = h if h > v else 0; self.off = 0
        self.cv.config(width=w, height=v, scrollregion=(0, 0, w, max(h, v)), yscrollincrement=self.px(40))
        self.cv.update_idletasks()
        if not self.full: self.cv.yview_moveto(0)
        self.cv.move("foot", 0, v - h); self.pins()
        x, y = max(left, min(self.cfg["x"], right - w)), max(top, min(self.cfg["y"], low - v))
        if (x, y) != (self.r.winfo_x(), self.r.winfo_y()): self.r.geometry(f"+{x}+{y}")

    def pins(self):
        """Вернуть на место шапку, подвал и края после прокрутки."""
        cv, w, v, n = self.cv, self.px(W), self.view_h, self.px; o = int(cv.canvasy(0)); d = o - self.off; self.off = o
        for t in ("head", "foot"): cv.move(t, 0, d); cv.tag_raise(t)
        cv.delete("pin", "hover"); self.hover = None; line = lambda *q, col=DIM, t=1.6: cv.create_line(*q, fill=col, width=n(t), tags="pin")
        cv.create_rectangle(0, o, w - 1, o + v - 1, outline=EDGE, width=1, tags="pin")
        for i in (4, 8, 12): line(w - n(3), o + v - n(i + 2), w - n(i + 2), o + v - n(3), t=1.2)                 # уголок: размер букв
        for x in (n(2), w - n(3)): line(x, o + v // 2 - n(14), x, o + v // 2 + n(14))                           # края: ширина
        if not self.cfg["compact"]: line(w // 2 - n(14), o + v - n(3), w // 2 + n(14), o + v - n(3))            # низ: высота
        if self.full:                                                                                          # где мы в длинном списке
            a, b = o + self.head, o + v - self.foot; m = b - a; s = max(n(24), m * v // self.full); y = a + (m - s) * o // max(1, self.full - v); line(w - n(6), y, w - n(6), y + s, col=self.acc, t=3)

    def header(self, tr, c):
        cur = tr.zone if c else None; zid = self.view or cur; z = ZONE.get(zid); a = act_of(zid or ""); small = self.cfg["compact"]; slim = small or self.cols > 1 or self.tab != "route" or 0 < self.cfg["height"] < 560
        self.pic(0, -1, "rule", W, 10, GOLD); self.y = 12
        q = (lambda: (self.expand(), setattr(self, "help", not (self.help or self.easy() and self.tab not in self.cfg["known"])), self.cfg.update(known=list({*self.cfg["known"], self.tab})), self.draw()))
        for x, t, f, tip in (*(((W - 174, "↕" if self.cfg["wide"] else "↔", self.turn, "Окно в высоту" if self.cfg["wide"] else "Окно в ширину"),) if not small and W >= 350 else ()), (W - 140, "?", q, "Пояснение к этому экрану"), (W - 106, "+" if small else "–", lambda: self.q.put(3), ("Полное окно" if small else "Маленькое окно") + " · Ctrl+F9"), (W - 72, "⋯", lambda: (self.expand(), self.show("set")), "Настройки"), (W - 38, "×", self.quit, "Закрыть помощник")): self.text(x + 14, 24, t, RED if t == "×" else DIM, 19, True, anchor="center"); self.zone(x - 2, 6, x + 30, 42, f, tip)
        act = (f"Акт {a}" if 0 < a < 7 else "После кампании" if a else "") + (", просмотр" if self.view else "")
        name = z[1] if z else (tr.scene or "Вне кампании") if c else "Помощник PoE 2"
        who = f"{c['cls'] or ('Класс пока неизвестен' if c.get('est') else '')} {'≈' if c.get('est') else ''}{c['lvl']} ур.".strip() if c else ""
        if slim:                                # на остальных экранах место нужнее содержимому
            self.y = self.text(P + 2, self.y, cut(name, wide(32) - 10), TXT, 15.5, True)[2]; t = " · ".join(filter(None, (act, who, self.cols > 1 and c and self.xp(c["lvl"], 0 if (cur or "").lower().endswith("town") or c.get("est") else tr.zone_lvl)[0])))
            if t: self.y = self.text(P + 2, self.y, t, DIM, 12, w=0 if small or W < 350 else W - 190)[2]
            self.y = max(self.y, 38) + 8; return
        if act: self.y = self.text(P + 2, self.y, act, GOLD, 12, True)[2]
        self.y = self.text(P + 2, self.y, name, TXT, 21, True, W - 2 * P - 168)[2]
        if z: self.y = self.text(P + 2, self.y, z[2] + (f", уровень {z[3]}" if z[3] else ""), DIM, 12)[2]
        if c:
            self.y += 4; _, x, b = self.text(P + 2, self.y, who, TXT, 12.5, True)
            t, col = self.xp(c["lvl"], 0 if (cur or "").lower().endswith("town") or c.get("est") else tr.zone_lvl)
            if t:
                i, e, _ = self.text(x + 10, self.y, t, col, 12.5)
                if e > W - P: self.cv.delete(i); b = self.text(P + 2, b, t, col, 12.5, w=W - 2 * P)[2]      # в узком окне с новой строки
            self.y = b + 5
            if 0 < a < 7:                       # шесть полосок: сколько зон каждого акта пройдено
                s = (W - 2 * P + 4) / 6
                for n in range(1, 7):
                    own = [q[0] for q in ZONES if act_of(q[0]) == n]
                    self.bar(P + (n - 1) * s, self.y, s - 4, 1 if n < c["act"] else sum(i in c["seen"] for i in own) / len(own), GOLD)
                self.y += 4
        self.y += 10

    # --- настройки
    def settings(self, c):
        def upd(x, w):
            v = str((fresh.mine() or {}).get("version", "")); y = self.y
            if len(v) == 12: self.text(x + w, y + 2, f"версия от {v[6:8]}.{v[4:6]}", DIM, 12, anchor="ne")
            self.y = self.text(x, y, "Обновления", TXT, 14, True)[2] + 6; wait = self.busy and self.hand
            i, r, _ = self.text(x + 16, self.y + 6, "Проверяю…" if wait else "Обновить", DIM if wait else BG, 13, True); self.cv.tag_lower(self.pic(x, self.y, "box", r - x + 16, 30, CHIP if wait else self.acc, 8), i)
            if not wait: self.zone(x, self.y, r + 16, self.y + 30, self.update)
            self.y += 38
            if self.told: self.y = self.text(x, self.y, self.told[0], self.told[1], 12.5, w=w)[2] + 4
            on = self.cfg["fresh"]; self.mark(x, "check" if on else "ring", self.acc if on else DIM, "Обновлять без спроса: фильтр NeverSink, древо и камни после патча" + (", новую версию помощника" if fresh.own_copy() else ""), TXT, 13, False, w, lambda: (self.cfg.update(fresh=not on), self.save_cfg(), self.draw())); self.y += 4
            st = fresh.State(); t = [f"Проверено {time.strftime('%d.%m в %H:%M', time.localtime(st['time']))}" if st.get("time") else "Ещё не проверялось", f"фильтр {fresh.version(os.path.join(filters.GAME, filters.SRC)) or 'не найден'}"] + ([f"данные игры {st['game']}"] if st.get("game") else [])
            self.y = self.text(x, self.y, " · ".join(t), DIM, 12, w=w)[2]
            err = [q.split(":")[0] for q in st.get("err") or () if not (self.told and q.startswith("помощник:"))]
            if self.changes: self.y += 6; self.flow(x, w, [("Свернуть" if self.hist else "Что нового", lambda: (setattr(self, "hist", not self.hist), self.draw()))])
            if self.changes and self.hist: self.y += 8; self.changed(x, w, self.changes); self.y -= 5
            if err: self.y = self.text(x, self.y + 1, "Не вышло: " + ", ".join(err) + ". Попробую ещё раз через несколько часов.", GOLD, 12, w=w)[2]
        self.card(upd)
        def who(x, w):
            self.y = self.text(x, self.y, "Персонаж", TXT, 14, True)[2] + 4; cur = self.tr.s["current"]
            for n, q in self.tr.s["chars"].items():
                on = n == cur; y = self.y; self.mark(x, "check" if on else "ring", self.acc if on else DIM, n, TXT if on else DIM, 13, on, w - 110, None if on else lambda n=n: self.person(n))
                self.text(x + w, y + 1, f"{q['cls']} {'≈' if q.get('est') else ''}{q['lvl']} ур.".strip(), DIM, 12, anchor="ne"); self.y += 5
            if not cur: self.y = self.text(x, self.y, "Появится, когда войдёшь в игру", DIM, 12.5)[2]
            else: self.y += 3; self.buttons(x, (("Это не мой персонаж", lambda: self.stranger(cur)),)); self.y += 24
        self.card(who)
        _, t0, _, b0 = self.screen(); full = (b0 - t0) / self.k
        def win(x, w):
            wd, hg = self.cfg["wide"], self.cfg[self.hkey()]; self.y = self.text(x, self.y, "Вид окна", TXT, 13, True)[2] + 2
            self.chips([(t, v == wd, self.acc if v == wd else DIM, lambda v=v: v != self.cfg["wide"] and self.turn()) for t, v in (("в высоту", False), ("в ширину", True))], x - 4, w + 8, 26, 12.5); self.y += 6
            for t, k, l, f in (("Размер шрифта (100% — подобран под экран)", self.cfg["zoom"], (.8, .9, 1, 1.15, 1.3), self.resize), ("Ширина окна", round(self.cfg[self.wkey()] / 1120, 2), (.68, 1, 1.32, 1.65), lambda v: self.widen(1120 * v)) if wd else ("Ширина окна", round(self.cfg[self.wkey()] / 384, 2), (.85, 1, 1.35, 1.8), lambda v: self.widen(384 * v)), ("Высота окна", next((q for q in (.5, .7, 1) if abs(q * full - hg) < 2), None) if hg else 0, (0, .3, .4, .5, .7) if wd else (0, .5, .7, 1), lambda v: self.tall(v * full)), ("Непрозрачность", self.cfg["alpha"], (.7, .85, .95, 1), lambda v: (self.alpha(v), self.draw()))):
                self.y = self.text(x, self.y, t, TXT, 13, True)[2] + 2; self.chips([(f"{round(v * 100)}%" if v else "сама", v == k, self.acc if v == k else DIM, lambda v=v, f=f: f(v)) for v in l], x - 4, w + 8, 26, 12.5); self.y += 6
            fs = self.cfg.get("fstat")
            for t, k in (("Фильтр Helper Auto по ценам биржи и poe.ninja: дорогое крупно и со звуком" + (f" (сейчас {fs['top'] + fs['good']} видов)" if fs else ""), "fprice"), ("На картах от 70 уровня скрывать валюту дешевле трети сферы возвышения", "fhide")):
                on = self.cfg.get(k, True); self.mark(x, "check" if on else "ring", self.acc if on else DIM, t, TXT, 13, False, w, lambda k=k, on=on: (self.cfg.update({k: not on}), self.cfg.update(ftime=0), setattr(self, "pfnext", 0), self.save_cfg(), self.draw())); self.y += 6
            for t, k in (("Сборку выбирает и переключает сам помощник", "autob"), ("Скопированная вещь лучше надетой — через полминуты считать надетой", "autow"), ("Сам искать улучшения на рынке раз в 20 минут", "autou")):
                on = self.cfg.get(k, True); self.mark(x, "check" if on else "ring", self.acc if on else DIM, t, TXT, 13, False, w, lambda k=k, on=on: (self.cfg.update({k: not on}), self.save_cfg(), self.draw())); self.y += 6
            for t, on, f in (("Подсказки для новичка", self.cfg["novice"], lambda: (self.cfg.update(novice=not self.cfg["novice"], known=[]), self.save_cfg(), self.draw())), ("Размер окна по обстановке: в бою маленькое, в городе полное. Поменяешь вручную — запомнит", self.cfg["auto"], lambda: (self.cfg.update(auto=not self.cfg["auto"]), self.save_cfg(), self.draw())), ("Оверлей цен запускать вместе с помощником", self.cfg["prices"], self.toggle_prices), ("Клики сквозь окно", self.through, lambda: self.q.put(2))):
                if t[:3] == "Ове" and not self.prices.exe: continue
                self.mark(x, "check" if on else "ring", self.acc if on else DIM, t, TXT, 13, False, w, f); self.y += 6
            self.y -= 4
        self.card(win)
        def steam(x, w):
            self.y = self.text(x, self.y, "Запуск вместе с игрой", TXT, 14, True)[2] + 2
            self.y = self.text(x, self.y, "Скопируй строку и вставь в Steam: Path of Exile 2 → Свойства → Общие → Параметры запуска. Помощник будет сам открываться и закрываться с игрой.", DIM, 12, w=w)[2] + 6
            self.buttons(x, (("Скопировать строку", lambda: self.copy(STEAM, "Строка для Steam скопирована")),)); self.y += 24
        self.card(steam)
        def keys(x, w):
            self.y = self.text(x, self.y, "Клавиши в игре", TXT, 14, True)[2] + 3
            for k, t in KEYS: y = self.y; self.text(x, y, k, self.acc, 12.5, True); self.y = self.text(x + 74, y, t + (" — клавиша занята другой программой" if k in self.taken else ""), GOLD if k in self.taken else TXT, 12.5, w=w - 74)[2] + 3
            self.y = self.text(x, self.y + 1, "Окно перетаскивай за любое место, ширину и высоту меняй за края, размер букв за нижний угол или Ctrl+колесо. Если его не видно поверх игры, включи в PoE 2 «Оконный без рамки».", DIM, 12, w=w)[2]
        self.card(keys)
        def out(x, w): self.y = self.text(x, self.y, "Закрыть помощник", RED, 13, True)[2]
        self.card(out, self.quit)

    def mark(self, x, kind, col, t, tcol, size, bold, w, click):
        """Строка со значком; нажать можно на всю строку."""
        y = self.y; self.pic(x, y + size * .26, kind, 13, 13, col)
        self.y = self.text(x + 22, y, t, tcol, size, bold, w - 22)[2]
        if click: self.zone(x - 6, y - 1, x + w + 6, self.y + 1, click)

    def bonus(self, x, w, b, where=""):
        v = BONUS[b]; on = b in self.tr.c["done"]
        self.mark(x, "check" if on else "star", DIM if on else GOLD, v[2] + where, DIM if on else GOLD, 13.5, not on, w, lambda: self.act(self.tr.toggle, bonus=b))
        if not on: self.y = self.text(x + 22, self.y, v[3], TXT, 12.5, w=w - 22)[2]

    def route(self, c):
        if not c:
            def wait(x, w):
                self.y = self.text(x, self.y, "Жду игру" if self.log.path else "Лог игры пока не найден", TXT, 15, True)[2] + 2
                self.y = self.text(x, self.y, "Маршрут включится сам, как только войдёшь персонажем." if self.log.path else "Он появится после первого запуска PoE 2.", DIM, 13, w=w)[2]
            self.card(wait)
            if not self.hero() and not self.cfg["compact"]: self.classes() if self.pick else self.starter()
            return
        if not self.cfg["compact"] and self.hidden():
            def full(x, w):
                self.y = self.text(x, self.y, "Игра закрывает это окно", GOLD, 14, True, w)[2] + 1
                self.y = self.text(x, self.y, "Игра сейчас в полноэкранном режиме. Включи в ней: Настройки → Графика → Режим «Оконный без рамки».", TXT, 12.5, w=w)[2] + 6
                self.buttons(x, (("Окно видно, не напоминать", lambda: (self.cfg.update(fs=True), self.save_cfg(), self.draw())),)); self.y += 24
            self.card(full)
        zid = self.view or self.tr.zone; z = ZONE.get(zid); past, here = self.tr.left()
        def steps(x, w):
            q = None if self.view else self.now(); first = True
            for i, s in enumerate(z[4]):
                if q and q[1] in (s[1:] if s[0] == "*" else "", f"{zid}:{i}"): continue       # этот шаг уже показан крупно
                if not first: self.y += 6
                first = False
                if s[0] == "*": self.bonus(x, w, s[1:]); continue
                k = f"{zid}:{i}"; on = k in c["steps"]; opt = s[0] == "?"
                self.mark(x, "check" if on else "ring", DIM if on or opt else self.acc, s.lstrip("?"), DIM if on or opt else TXT, 13.5, False, w, lambda k=k: self.act(self.tr.toggle, step=k))
            if not z[4]: self.y = self.text(x, self.y, "Здесь нет ничего обязательного", DIM, 13.5)[2]
        if not self.view and z:
            q = self.now()
            def cur(x, w):
                self.y = self.text(x, self.y, q[2], TXT, 17, True, w)[2] + 2
                if q[3]: self.y = self.text(x, self.y, q[3], GOLD if q[0] == "bonus" else DIM, 13, w=w)[2] + 2
                t = self.easy() and self.say_how(novice.how(q))
                if t: self.y = self.text(x, self.y + 2, t, TXT, 12.5, w=w)[2] + 2
                if q[0] != "go":
                    self.y += 6; k, r, b = self.text(x + 16, self.y + 6, "Готово", "#1c140a", 13, True); self.text(r + 26, self.y + 7, "Ctrl+F10", DIM, 12)
                    self.cv.tag_lower(self.pic(x, self.y, "button", r - x + 16, 30, "#c8974a", 4), k); self.zone(x, self.y, r + 90, self.y + 30, self.done_now); self.y += 28
            if q: self.card(cur)
        if self.cfg["compact"]:                  # маленькое окно: шаг, а к нему босс или связка для боя
            if z and advice(z): self.grave(c, True); return self.boss(z)
            if self.grave(c): return
            def brief(x, w): self.y = self.text(x, self.y, coach.fight(plan(self.key()), False, max(1, c["lvl"])), DIM, 12.5, w=w)[2]
            return self.card(brief) if self.key() and "town" not in (zid or "").lower() else None
        if self.cfg["news"] and not self.view:
            def news(x, w):
                self.y = self.text(x, self.y, "Обновления", OK, 14, True)[2] + 2
                for t in self.cfg["news"]: self.y = self.text(x, self.y, t + ".", TXT, 12.5, w=w)[2] + 3
                if self.stale: self.y = self.text(x, self.y, "Включатся, когда закроешь игру.", DIM, 12, w=w)[2] + 3
                self.y += 3; self.buttons(x, (("Понятно", lambda: (self.cfg.update(news=[]), self.save_cfg(), self.draw())),)); self.y += 24
            self.card(news)
        if not self.view: self.grave(c)
        if (not z or act_of(self.tr.zone) == 7) and c.get("maps") and not self.view:
            k, t = why.ready(c)
            def road(x, w): self.y = self.text(x, self.y, "Карты", TXT, 14, True)[2] + 2; self.y = self.text(x, self.y, t + "  ›", {"up": OK, "down": RED}.get(k, TXT), 12.5, w=w)[2]
            self.card(road, lambda: self.show("maps"))
        if not self.view: self.offer()
        if not self.view: self.mine(c, z, (self.now() or ("", ""))[1] if z else "")
        if z and (self.view or len(z[4]) > 1): self.card(steps)
        if z: self.boss(z)
        fat = not self.view and bool(z and advice(z)); n = z and not fat and self.next(zid)
        if n:
            def nxt(x, w):
                y = self.y; self.text(x, y, "Дальше", DIM, 12.5)
                self.y = self.text(x + 58, y - 1, n[1] + (f", {n[3]} ур." if n[3] else ""), self.acc, 13.5, True, w - 80)[2]; self.text(x + w, y - 4, "›", DIM, 19, anchor="ne")
            self.card(nxt, lambda: self.show(view=n[0]))
        if (past or here) and not fat:
            def left(x, w):
                y = self.y; o = self.text(x, y, "Бонусы", DIM, 12.5)[1] + 12; e = y
                for l, t, col in ((past, "пропущено раньше" if V > 360 else "пропущено", RED), (here, "осталось в акте" if V > 360 else "в акте", GOLD)):
                    if l: _, o, e = self.text(o, y, f"{t}: {len(l)}", col, 12.5, True); o += 14
                self.y = e; self.text(x + w, y - 4, "›", DIM, 19, anchor="ne")
            def go(a=BONUS[(past or here)[0]][0]): self.show("bonus"); self.bact = a; self.draw()
            self.card(left, go)

    def next(self, zid):
        """Следующая непосещённая зона; из города — первая непройденная в этом акте."""
        seen = self.tr.c["seen"]
        for z in ZONES[ORDER[zid] + 1:]:
            if z[0] not in seen: return z

    def go(self, d):
        if self.tab in ("gems", "tree") and self.hero() and not self.pick:
            if self.tab == "tree":
                self.page = max(0, self.cur_page() + d) if self.look == "list" else self.cur_step() + d; self.cam = self.sel = None; return self.draw()
            n = len(plan(self.key())["stages"]); self.stage = max(0, min(n - 1, self.cur_stage() + d)); return self.draw()
        if self.tab == "bonus": self.bact = max(1, min(6, self.bonus_act() + d)); return self.draw()
        i = ORDER.get(self.view or (self.tr.zone if self.tr.c else None), -1 if d > 0 else len(ZONES))
        if self.tr.c: self.show("route", ZONES[max(0, min(len(ZONES) - 1, i + d))][0])

    def my_stage(self):
        lvl = max(1, self.tr.c["lvl"]) if self.tr.c else 1
        return max(i for i, s in enumerate(plan(self.key())["stages"]) if s[0] <= lvl)
    def cur_stage(self): return self.my_stage() if self.stage is None else self.stage

    def starter(self):
        """Класс ещё не выбран: сразу предлагаем готовые сборки, нажатие выбирает и класс, и сборку."""
        def take(k):
            cls = b_cls(k); self.cfg.update(build=cls, alt=num(k), sure=cls); self.save_cfg(); self.show("route" if not self.cfg["met"] and not self.tr.c else None)
        def body(x, w):
            y = self.y; self.text(x + w, y + 2, "по классу ›", self.acc, 12, anchor="ne"); self.zone(x + w - 80, y - 8, x + w + 12, y + 20, lambda: (setattr(self, "pick", True), self.draw()))
            self.y = self.text(x, y, "Выбери сборку", TXT, 15, True, w - 90)[2] + 1; l = suggest.start(self.way, self.cfg["novice"])
            self.y = self.text(x, self.y, "По одной на каждый класс. Сверху те, где гайд свежее и играть проще." if not self.way else f"Подходят: {len(l)}. Сверху те, где гайд свежее и играть проще.", DIM, 12, w=w)[2] + 4
            self.chips([(t, i == self.way, self.acc if i == self.way else DIM, lambda i=i: (setattr(self, "way", i), self.draw())) for i, (t, _) in enumerate(suggest.WAYS)], x - 4, w + 8, 26, 12); self.y += 6
            for k in l:
                cls = b_cls(k); y = self.y; self.text(x + w, y + 8, "›", DIM, 19, anchor="ne"); self.y = self.text(x + 14, y, plan(k)["name"], TXT, 13.5, True, w - 34)[2] - 1
                self.y = self.text(x + 14, self.y, f"{cls} · {FEEL[k][:1].lower() + FEEL[k][1:]}", DIM, 12, w=w - 34)[2]; self.pic(x + 2, y + 3, "box", 4, self.y - y - 4, BUILDS[cls]["color"], 2)
                self.zone(x - 6, y - 2, x + w + 6, self.y + 2, lambda k=k: take(k)); self.y += 6
            self.y -= 4
        self.card(body)

    def classes(self):
        cls = self.hero()
        def grid(x, w):
            self.y = self.text(x, self.y, "Кем играешь?", TXT, 15, True)[2] + 4
            n = max(2, int(w // 180))
            for i, k in enumerate(CLASSES):
                cx, cy = x + i % n * (w / n), self.y + i // n * 48
                if k == cls: self.pic(cx - 6, cy, "plate", w / n, 46, CHIP, 4)
                self.pic(cx + 2, cy + 8, "box", 4, 30, BUILDS[k]["color"], 2); self.text(cx + 14, cy + 4, k, TXT, 14, True); self.text(cx + 14, cy + 23, novice.STYLE[k] if self.cfg["novice"] else BUILDS[k]["name"], DIM, 11.5, w=w / n - 18)
                self.zone(cx - 6, cy, cx + w / n - 6, cy + 46, lambda k=k: self.choose(k))
            self.y += 48 * -(-len(CLASSES) // n)
        return self.card(grid)

    def pickb(self, v, p=None):
        """Выбрать сборку: v — номер сборки: False первая, True вторая, 4 и дальше остальные, 3 из файла p. Пять секунд можно вернуть."""
        c = self.tr.c; s = c if c and base(c["cls"]) else self.cfg; was, f = self.variant() or False, dict(self.cfg.get("file", {})); yes = True if c is s else self.hero(); sure = yes if self.picked() else False
        def put(v, f, q):
            self.cfg["file"] = f; s["alt"] = v; s["sure"] = q
            self.flvl = None; self.follow(); self.save(); self.save_cfg()
        def back(): put(was, f, sure); self.untoast()
        put(v, {**f, self.hero(): p} if p else f, yes); self.say("Играем: " + plan(self.key())["name"], back)

    def builds(self, key):
        """Все сборки класса: сравнить и выбрать."""
        cls = self.hero(); T = self.took(); own = {i for i in T or () if not tv.NODES[i][5] and tv.NODES[i][2] != "a"}
        def top(x, w):
            y = self.y; self.text(x + w, y + 2, "другой класс ›", self.acc, 12, anchor="ne"); self.y = self.text(x, y, f"Сборки: {cls}", TXT, 15, True, w - 100)[2]
            self.y = self.text(x, self.y, "Подсказки, древо, вещи и рынок меняются вместе со сборкой.", DIM, 12, w=w)[2]; self.zone(x + w - 100, y - 8, x + w + 12, y + 20, lambda: (setattr(self, "pick", True), self.draw()))
        self.card(top)
        mine = [p for p, f in self.files.items() if follow.who(f["raw"])[0] == cls]; hint = self.advice() or (None, "")
        for v, p in [(num(k), None) for k in keys(cls)] + [(3, p) for p in mine]:
            k = key_of(cls, v); act = plan(key).get("path") if key[-1] == "3" else None; on = act == p if p else key == k
            b = FILE[k] if p and FILE.get(k, {}).get("path") == p else (follow.make(self.files[p]["raw"]) or (0, BUILDS[cls]))[1] if p else plan(k); i = p or k; big = self.bopen == i
            def one(x, w):
                y = self.y
                if on: self.text(x + w, y + 2, "играешь", OK, 12, True, anchor="ne")
                elif not p and k == hint[0]: self.text(x + w, y + 2, "советую", GOLD, 12, True, anchor="ne")
                self.y = self.text(x, y, b["name"], self.acc if on else TXT, 15, True, w - 70)[2]
                self.y = self.text(x, self.y, f"{b['asc']} · " + (f"из файла{', ' + b['author'] if b.get('author') else ''}" if p else "гайд под " + b["patch"]), DIM, 12, w=w)[2] + 3
                if not p: self.y = self.text(x, self.y, FEEL[k], TXT, 13, w=w)[2] + 2
                if not p and k == hint[0]: self.y = self.text(x, self.y, "Советую: " + hint[1], GOLD, 12.5, w=w)[2] + 2
                main = [g for s in b["stages"] for g, _ in s[2]][:4]
                if main: self.y = self.text(x, self.y, "Умения: " + ", ".join(main), DIM, 12.5, w=w)[2] + 2
                if own and not on and (not p or p == FILE.get(k, {}).get("path")):                       # во что обойдётся смена
                    n = len(own & {q[0] for q in tv.PLANS.get(k, ())}); self.y = self.text(x, self.y, f"Из взятых узлов подойдёт {n} из {len(own)}, остальные можно вернуть за золото", GOLD, 12, w=w)[2] + 2
                if big:
                    for t, q, col in (("Толпа", "clear", TXT), ("Босс", "boss", TXT), ("Вещи", "gear", TXT), ("Важно", "warn", GOLD)):
                        if b.get(q): self.y += 3; y = self.y; self.text(x, y, t, DIM, 12.5); self.y = self.text(x + 52, y, b[q], col, 12.5, w=w - 52)[2]
                    self.y = self.text(x, self.y + 7, "Что и когда открывается", TXT, 13, True)[2] + 1
                    for l, t, g, _ in b["stages"]: y = self.y; self.text(x, y, f"{l} ур.", DIM, 12.5); self.y = self.text(x + 52, y, ", ".join(n for n, _ in g) or t, TXT, 12.5, w=w - 52)[2] + 1
                    nodes = TREE.get(k, {}).get("nodes", ()) if not p or b is FILE.get(k) else ()
                    if nodes: self.y = self.text(x, self.y + 5, "Главные пассивки: " + ", ".join(dict.fromkeys(q[2] for q in nodes[:6])), DIM, 12.5, w=w)[2]
                    if not p and k in PART_TREE: self.y = self.text(x, self.y + 3, PART_TREE[k], DIM, 12, w=w)[2]
                self.y += 6; row = [] if on and (p or self.picked()) else [("Играть этой" if on else "Выбрать", lambda v=v, p=p: self.pickb(v, p))]
                row.append(("Свернуть" if big else "Подробнее", lambda i=None if big else i: (setattr(self, "bopen", i), self.draw())))
                if b["src"]: row.append(("Гайд", lambda u=b["src"]: webbrowser.open(u)))
                if not p and k in TREE_SRC: row.append(("Древо", lambda u=TREE_SRC[k]: webbrowser.open(u)))
                self.buttons(x, row); self.y += 24
            self.card(one)
        def own_(x, w):
            self.y = self.text(x, self.y, "Есть своя сборка?", TXT, 14, True)[2] + 2
            self.y = self.text(x, self.y, "Скачай файл .build на странице гайда или из планировщика. Через несколько секунд она появится здесь и включится сама. Так можно добавить сколько угодно сборок.", DIM, 12.5, w=w)[2]
        self.card(own_)

    def build(self, key):
        cls = self.hero(); b = plan(key); st = b["stages"]; i = self.cur_stage(); mine = self.my_stage()
        def who(x, w):
            y = self.y; self.text(x + w, y + 2, "все сборки ›", self.acc, 12, anchor="ne"); self.y = self.text(x, y, b["name"], self.acc, 14, True, w - 90)[2]
            self.y = self.text(x, self.y, f"{cls} → {b['asc']}" + (" · из файла" if b.get("file") else ""), DIM, 12, w=w)[2]; self.zone(x - 6, y - 6, x + w + 8, self.y + 6, lambda: self.show("builds", None))
        self.card(who)
        def now(x, w):
            lvl, title, gems, tips = st[i]
            y = self.y; self.text(x + w, y + 2, "сейчас" if i == mine else "пройдено" if i < mine else "впереди", OK if i == mine else DIM, 12, anchor="ne")
            self.y = self.text(x, y, f"{lvl} ур. {title}", TXT, 15, True, w - 64)[2] + 4
            for g, sup in gems:
                y = self.y; self.pic(x, y + 4, "star", 12, 12, self.acc); self.y = self.text(x + 22, y, g, self.acc, 13.5, True)[2]
                if sup: self.y = self.text(x + 22, self.y - 1, "+ " + sup, DIM, 12.5, w=w - 22)[2]
                self.y += 3
            for t in tips: self.y = self.text(x, self.y + 2, t, TXT, 13, w=w)[2] + 1
            s = (w + 3) / len(st); self.y += 8
            for k in range(len(st)): self.pic(x + k * s, self.y, "box", s - 3, 4, self.acc if k == i else DIM if k <= mine else CHIP, 2)
            self.y += 4
        if self.tab == "gems": self.card(now)
        if self.tab == "gems" and i == mine and i + 1 < len(st):
            def soon(x, w):
                n = st[i + 1]; y = self.y; _, r, _ = self.text(x, y, f"С {n[0]} ур.", DIM, 12.5)
                self.y = self.text(r + 8, y, ", ".join(g for g, _ in n[2]) or n[1], TXT, 12.5, w=W - P - 34 - r)[2]; self.text(x + w, y - 5, "›", DIM, 19, anchor="ne")
            self.card(soon, lambda: self.go(1))
        def how(x, w):
            for t, k, col in (("Толпа", "clear", TXT), ("Босс", "boss", TXT), ("Вещи", "gear", TXT), ("Важно", "warn", GOLD)):
                if b.get(k): y = self.y; self.text(x, y, t, col if k == "warn" else DIM, 12.5); self.y = self.text(x + 52, y, b[k], col, 12.5, w=w - 52)[2] + 4
            # камни из тактики, которых на этом этапе ещё нет
            txt = (b["clear"] + " " + b["boss"]).lower(); first = {}
            for lvl, _, gems, _ in st:
                for g, _ in gems: first.setdefault(g, lvl)
            late = [f"{g} с {l}" for g, l in first.items() if l > st[i][0] and all(q[:max(4, len(q) - 2)] in txt for q in g.lower().split())]
            if late: self.y = self.text(x + 52, self.y, "Откроется позже: " + ", ".join(late) + " ур.", DIM, 12, w=w - 52)[2] + 4
            self.y -= 4
        if self.tab == "how": self.card(how)
        def source(x, w):
            y = self.y; site = b["src"].split("/")[2].replace("www.", "") if b["src"] else ""; new = bool(b.get("file")); self.text(x + w, y + 2, "свернуть" if self.fhelp else "как обновлять", self.acc, 12, anchor="ne")
            self.y = self.text(x, y, "Откуда сборка", TXT, 14, True, w - 110)[2] + 2; self.zone(x - 6, y - 6, x + w + 12, y + 20, lambda: (setattr(self, "fhelp", not self.fhelp), self.draw()))
            t = f"Из файла планировщика{', автор ' + b['author'] if b['author'] else ''}. Помощник следит за файлом сам" if new else f"Гайд {site} под версию {b['patch']}. Сборка уже встроена в помощник"
            self.y = self.text(x, self.y, t, DIM, 12, w=w)[2]
            if b.get("note"): self.y = self.text(x, self.y + 2, b["note"], OK, 12, w=w)[2]
            if new: self.y = self.text(x, self.y + 2, f"Вещи и рынок взяты от похожей сборки «{b['near']}»." + (f" Узлов, которых нет в древе помощника: {b['lost']}." if b["lost"] else ""), DIM, 12, w=w)[2]
            if self.fhelp:
                for n, q in enumerate(("Открой гайд и найди на странице файл для планировщика игры (.build).", "Скачай его. Помощник за несколько секунд найдёт файл в загрузках, положит в планировщик игры и включит сборку.", "Вышла новая версия — скачай ещё раз. Помощник заменит старую и покажет, что изменилось."), 1):
                    self.y += 4; y = self.y; self.text(x, y, str(n), self.acc, 13, True); self.y = self.text(x + 18, y, q, TXT, 12.5, w=w - 18)[2]
                self.y = self.text(x, self.y + 5, "Есть кнопка подписки (Subscribe)? Тогда сборку обновляет сама игра, а помощник увидит её, только если игра хранит её в файле.", DIM, 12, w=w)[2]
            if site: self.y += 7; self.buttons(x, (("Открыть гайд", lambda: webbrowser.open(b["src"])),)); self.y += 24
        self.card(source)

    # --- вкладка «Вещи» и карточка новой вещи
    def pfilter(self, now):
        """Фильтр по ценам: раз в два часа пересобрать блок цен по бирже и poe.ninja. True, если файл поменялся."""
        if now < self.pfnext or not self.lit: return False
        self.pfnext = now + 300
        if not self.cfg.get("fprice", True):
            if not self.pextra: return False
            self.pextra = ""; return filters.auto(self.lit)
        lg = self.watch.league(); N = self.watch.ninja; cur = N.get((lg, "Currency")) or {}; e = cur.get("exalted")
        if not e or not e["v"]: return False
        if self.pknown is None:
            try: self.pknown = filters.names(open(os.path.join(filters.GAME, filters.SRC), encoding="utf8", errors="replace").read())
            except OSError: return False                      # NeverSink ещё качается: посмотрим через пять минут
        rows = [(v["name"], self.watch.merge(lg, v["name"], v["v"] / e["v"])["one"]) for kind in pricewatch.TYPES for k, v in (N.get((lg, kind)) or {}).items() if not k.startswith("name:")]
        extra, st = filters.priced(rows, 1 / e["v"], self.pknown, 0.3 if self.cfg.get("fhide", True) else 0)
        if extra == self.pextra: return False
        if self.pextra and now - self.cfg.get("ftime", 0) < 7200: return False      # цены скачут — фильтр не дёргаем чаще раза в два часа
        first = not self.pextra; self.pextra = extra; self.cfg.update(ftime=now, fstat=st); self.save_cfg()
        if filters.auto(self.lit, extra=extra) and not first: self.say("Фильтр обновлён по ценам. В игре: Настройки → Игра → Фильтр → перезагрузить")
        return True

    def better(self):
        """Скопированная вещь лучше надетой и её можно надеть: тогда через 30 секунд она сама запишется надетой."""
        if not self.item or not self.cfg.get("autow", True) or not self.tr.c: return False
        k = self.key(); it, s, _ = self.item
        if not k: return False
        v, sg, diff, warn = gear.compare(k, b_cls(k), max(1, self.tr.c["lvl"]), self.gear(), it, s)
        return sg > 0 and not warn

    def fresh(self, c):
        it, s, at = self.item; k = self.key()
        if not k: self.item = None; return
        v, sg, diff, warn = gear.compare(k, b_cls(k), max(1, c["lvl"]), self.gear(), it, s)
        def body(x, w):
            self.text(x + w, self.y + 1, s.lower(), DIM, 12, anchor="ne"); self.y = self.text(x, self.y, it["name"], TXT, 14, True, w - 90)[2] + 1
            self.y = self.text(x, self.y, v, OK if sg > 0 else RED if sg < 0 else GOLD, 13.5, True, w)[2] + 2
            for up, col in ((True, OK), (False, RED)):
                t = ", ".join(d for d, u in diff if u == up)
                if t: self.y = self.text(x, self.y, t, col, 12.5, w=w)[2] + 1
            for t in warn: self.y = self.text(x, self.y, t, GOLD, 12.5, w=w)[2] + 1
            if self.pcard and self.pcard[0] in self.pc.res and self.pcard[1] == at: self.y += 3; self.priceline(x, w, self.pc.res[self.pcard[0]])
            if self.better(): self.y = self.text(x, self.y + 3, "Через полминуты запишу её как надетую. Не надел — нажми «Не надел»", DIM, 12, w=w)[2] + 1
            self.y += 5; self.buttons(x, (("Надел · Ctrl+F10", lambda: self.wear(True)), *((("Следить за ценой", self.track),) if self.wcand and self.wcand[1] == at else ()), ("Не надел", lambda: (setattr(self, "wcand", None), self.wear(False))))); self.y += 24
        self.card(body)

    # --- проверка цены и добыча
    def priceline(self, x, w, r):
        """Строки цены в карточке: сколько стоит, откуда, похожие ли."""
        lg = self.watch.league(); it = r["it"]
        if r["state"] == "wait": self.y = self.text(x, self.y, "Узнаю цену…" if r["kind"] not in ("ninja", "uncut") else "Смотрю биржу и poe.ninja…", DIM, 13)[2] + 1; return
        if r["state"] != "ok": self.y = self.text(x, self.y, r.get("why", "цену не узнать"), RED if r["state"] == "error" else DIM, 12.5, w=w)[2] + 1; return
        n = it["stack"]; big = f"≈ {self.money(r['value'], lg)}" if r.get("low") is None else f"{self.money(r['value'], lg)}"
        if r["kind"] in ("ninja", "uncut") and n > 1: big = f"{n} × {self.money(r['one'], lg)} = {self.money(r['value'], lg)}"
        _, rr, b = self.text(x, self.y, big, GOLD, 17, True)
        if r.get("low") is not None: self.text(rr + 8, self.y + 5, f"обычно · от {self.money(r['low'], lg)}", DIM, 12)
        self.y = b + 1; src = r.get("src", ""); q = r.get("two")
        if q:                                                    # две цены рядом: сделки биржи в игре и poe.ninja
            hrs = f"продано {q['sold']:,} за {exchange.HOURS} ч".replace(",", " ") if q["cx"] else "за последние часы сделок нет"
            for t, v, note in (("Биржа в игре", q["cx"], hrs), ("poe.ninja", q["ninja"], "" if q["ninja"] else "цены нет")):
                y = self.y; self.text(x, y, t, DIM, 12); self.text(x + 92, y, self.money(v, lg) if v else "—", TXT if v else DIM, 12.5, bool(v)); self.y = self.text(x + w, y, note, DIM, 11.5, anchor="ne")[2] + 2 if note else y + 18
            if q["apart"]: self.y = self.text(x, self.y, "Цены сильно расходятся, считаю по меньшей. Перед продажей проверь в игре", GOLD, 12, w=w)[2] + 1
            return
        if r.get("total") is not None: src += f" · продают {r['total']}"
        if r.get("loose"): src += f" · похожие: без {r['loose']} {'свойства' if r['loose'] == 1 else 'свойств'}"
        self.y = self.text(x, self.y, src, DIM, 11.5, w=w)[2] + 1

    def pricecard(self):
        k, _, got = self.pcard; r = self.pc.res[k]; it = r["it"]
        def body(x, w):
            where = self.lt.where(k)
            tag = {"loot": "в добыче карты", "cost": "затрата на следующую карту", "out": "не в добыче", None: "не в счёт"}.get(where, "")
            self.text(x + w, self.y + 1, tag, OK if where == "loot" else GOLD if where == "cost" else DIM, 11.5, anchor="ne")
            self.y = self.text(x, self.y, "Цена", GOLD, 12.5, True)[2] + 1
            self.y = self.text(x, self.y, it["name"] if it["rar"] in ("Уникальный", "Редкий") else it["base"], TXT, 15, True, w)[2] + 1
            if it["rar"] == "Редкий" and it["base"]: self.y = self.text(x, self.y, it["base"], DIM, 12, w=w)[2] + 1
            self.priceline(x, w, r); self.y += 5
            b = []
            if r.get("url"): b.append(("Открыть", lambda: self.site(r["url"], r.get("query"))))
            c = self.wcand[0] if self.wcand and self.wcand[1] == self.pcard[1] else (dict(kind="trade", host="www", league=None, sid=None, name=it["name"] or it["base"], url=r.get("url"), query=r["query"]) if r.get("query") else None)
            if c: b.append(("Следить", lambda: (self.track(c), setattr(self, "pcard", None))))
            nxt = {"loot": ("Это затрата", "cost"), "cost": ("Не считать", "drop"), "out": ("В добычу", "loot"), None: ("В добычу", "loot")}[where]
            b.append((nxt[0], lambda: (self.lt.move(k, nxt[1], self.lt.sync(self.tr.c)), self.lt.save(), self.draw())))
            b.append(("×", lambda: (setattr(self, "pcard", None), self.draw())))
            self.buttons(x, b); self.y += 24
        self.card(body)

    def looting(self, c):
        lg = self.watch.league(); L = self.lt; cur = L.sync(self.tr.c, self.tr.s.get("current", "")); m = cur or L.last()
        tp = self.pc.tier; S = L.stats(L.session(), tp); A = L.stats(sorted(L.maps.values(), key=lambda m: m["t"]), tp)
        M = lambda v: self.money(v, lg) if v else "0"
        def now_(x, w):
            if not m:
                self.y = self.text(x, self.y, "Сейчас не на карте", TXT, 14, True)[2] + 2
                self.y = self.text(x, self.y, "Зайди на карту — добыча начнёт считаться. Затраты: перед картой скопируй путевой камень, плитку и фрагменты (Ctrl+C)", DIM, 12.5, w=w)[2]
                if L.next: self.y = self.text(x, self.y + 3, f"Отложено на следующую карту: {M(L.worth(L.next))}", GOLD, 12.5, w=w)[2]
                return
            y = self.y; nm = m["n"] or m["z"]; t = max(0, m["l"] - loot.TIER0)
            self.text(x + w, y + 2, "идёт" if cur else "закончена", OK if cur else DIM, 12, anchor="ne")
            self.y = self.text(x, y, nm, TXT, 15, True, w - 80)[2]
            self.y = self.text(x, self.y, f"ранг {t} · {hms(m['sec'])}" + (f" · {m['d']} {many(m['d'], 'смерть', 'смерти', 'смертей')}" if m["d"] else ""), DIM, 12)[2] + 4
            inc, cost = L.worth(m["loot"]), L.cost(m, tp); y = self.y
            for i, (v, n, col) in enumerate(((M(inc), "добыча", GOLD), (M(cost), "затраты", RED if cost else DIM), (M(inc - cost) if inc - cost >= 0 else "−" + M(cost - inc), "чистыми", OK if inc >= cost else RED))):
                _, _, e = self.text(x + i * w / 3, y, v, col, 16, True); self.text(x + i * w / 3, e, n, DIM, 11.5)
            self.y = e + 20
            for r in sorted(m["loot"], key=lambda r: -(r.get("v") or 0))[:6]:
                y = self.y; self.text(x + w, y, M(r.get("v")) if r.get("v") else "…", GOLD if r.get("v") else DIM, 12.5, anchor="ne")
                self.y = self.text(x, y, (f"{r['n']} × " if r.get("n", 1) > 1 else "") + r["name"], TXT, 12.5, w=w - 80)[2] + 1
            if len(m["loot"]) > 6: self.y = self.text(x, self.y, f"и ещё {len(m['loot']) - 6}", DIM, 12)[2]
            self.y += 6; self.y = self.text(x, self.y, "Подобрал валюту — нажми:", DIM, 12)[2] + 3
            items = []
            for ru, en, short in loot.QUICK:
                have = next((r["n"] for r in m["loot"] if r.get("quick") == en), 0)
                items.append((f"+ {short}" + (f"  {have}" if have else ""), lambda ru=ru, en=en: self.plus(m, ru, en, 1)))
            self.flow(x, w, items); self.y += 4
            q = [r for r in m["loot"] if r.get("quick")]
            if q:
                last = max(q, key=lambda r: r["ts"])
                y = self.y; self.text(x, y, f"Ошибся? Убрать одну: {last['name']}", self.acc, 12); self.zone(x - 4, y - 4, x + w, y + 18, lambda: self.plus(m, last["name"], last["quick"], -1)); self.y += 20
        self.card(now_)
        def sess(x, w):
            self.y = self.text(x, self.y, "Сессия", TXT, 14, True)[2] + 3
            if not S: self.y = self.text(x, self.y, "Карт пока не было", DIM, 12.5)[2]; return
            y = self.y; h = w / 3
            for i, (v, n) in enumerate(((str(S["n"]), many(S["n"], "карта", "карты", "карт")), (("" if S["net"] >= 0 else "−") + M(abs(S["net"])), "чистыми"), (("" if S["hour"] >= 0 else "−") + M(abs(S["hour"])), "в час"))):
                _, _, e = self.text(x + i * h, y, v, GOLD if i else TXT, 18, True); self.text(x + i * h, e, n, DIM, 12)
            self.y = e + 20
            self.y = self.text(x, self.y, f"Добыча {M(S['inc'])}, затраты {M(S['cost'])}, на картах {hms(S['sec'])} из {hms(S['span'])}", DIM, 12, w=w)[2]
        self.card(sess)
        recent = sorted(L.maps.values(), key=lambda m: -m["t"])[:8]
        if recent:
            def maps_(x, w):
                self.y = self.text(x, self.y, "Последние карты", TXT, 14, True)[2] + 3
                for q in recent:
                    y = self.y; net = L.worth(q["loot"]) - L.cost(q, tp)
                    self.text(x + w, y, ("+" if net >= 0 else "−") + M(abs(net)), OK if net > 0 else RED if net < 0 else DIM, 12.5, True, anchor="ne")
                    self.text(x + w - 92, y, hms(q["sec"]), DIM, 12, anchor="ne")
                    self.y = self.text(x, y, f"{q['n'] or q['z']} · р{max(0, q['l'] - loot.TIER0)}", TXT, 12.5, w=w - 170)[2] + 2
            self.card(maps_)
        if A and A["best"]:
            def best(x, w):
                self.y = self.text(x, self.y, "Лучшие находки", TXT, 14, True)[2] + 3
                for title, st in (("за сессию", S), ("за всё время", A)):
                    if not st or not st["best"]: continue
                    self.y = self.text(x, self.y + 2, title, DIM, 12)[2] + 1
                    for r in st["best"][:5]:
                        y = self.y; self.text(x + w, y, M(r["v"]), GOLD, 12.5, True, anchor="ne")
                        self.y = self.text(x + 10, y, (f"{r['n']} × " if r.get("n", 1) > 1 else "") + r["name"], TXT, 12.5, w=w - 100)[2] + 1
            self.card(best)
        adv = loot.advise(L, sorted(L.maps.values(), key=lambda m: m["t"]), tp, lambda v: self.money(v, lg))
        if adv and adv["say"]: self.mapcard(adv, True)
        if A:
            def roi(x, w):
                M, unit = self.cells(lg)
                y = self.y; self.text(x, y, "Окупаемость карт", TXT, 14, True)
                if A["roi"] is not None: self.text(x + w, y + 2, f"{A['roi']}% от вложенного", OK if A["roi"] >= 100 else RED, 12.5, True, anchor="ne")
                self.y = y + 24
                for i, t in enumerate(("ранг", "карт", "добыча", "затраты", "итог")): self.text(x + [0, .2, .38, .62, 1][i] * w, self.y, t, DIM, 11.5, anchor="ne" if i == 4 else "nw")
                self.y += 18
                for t, q in A["tiers"].items():
                    y = self.y; net = q["inc"] - q["cost"]
                    for i, v in enumerate((str(t), str(q["n"]), M(q["inc"]), M(q["cost"]), ("+" if net >= 0 else "−") + M(abs(net)))):
                        self.text(x + [0, .2, .38, .62, 1][i] * w, y, v, (OK if net >= 0 else RED) if i == 4 else TXT, 12.5, i == 4, anchor="ne" if i == 4 else "nw")
                    self.y += 19
                self.y = self.text(x, self.y + 2, unit + "Средние за карту. Затраты без скопированного камня считаются по обычной цене камня того же ранга", DIM, 11.5, w=w)[2]
            self.card(roi)

    def mapcard(self, adv, full):
        """Какие карты бегать: совет и, во вкладке «Добыча», таблица по рангам."""
        lg = self.watch.league()
        def body(x, w):
            self.y = self.text(x, self.y, "Какие карты бегать", RED if adv["down"] else TXT, 14, True)[2] + 3
            for t in adv["say"] if full else adv["say"][:1]: self.y = self.text(x, self.y, t, TXT, 12.5, w=w)[2] + 3
            if not full: return
            self.y += 3; M, unit = self.cells(lg)
            for i, t in enumerate(("ранг", "карт", "за карту", "в час", "смертей")): self.text(x + [0, .18, .5, .78, 1][i] * w, self.y, t, DIM, 11.5, anchor="ne" if i in (2, 3, 4) else "nw")
            self.y += 18
            for t, n, net, hour, d in adv["tiers"]:
                y = self.y; me = t == adv["cur"]; col = OK if net >= 0 else RED
                for i, v in enumerate((str(t) + (" ◂" if me else ""), str(n), ("+" if net >= 0 else "−") + M(abs(net)), ("+" if hour >= 0 else "−") + M(abs(hour)), f"{d:g}")):
                    self.text(x + [0, .18, .5, .78, 1][i] * w, y, v, col if i in (2, 3) else RED if i == 4 and d >= 1 else TXT, 12.5, i == 3 or me and i == 0, anchor="ne" if i in (2, 3, 4) else "nw")
                self.y += 19
            self.y = self.text(x, self.y + 2, unit + "Чистыми: добыча минус камень. В час — по времени внутри карт", DIM, 11.5, w=w)[2]
        self.card(body, None if full else lambda: self.show("loot"))

    def plus(self, m, ru, en, n):
        one = self.pc.unit(en); have = next((r for r in m["loot"] if r.get("quick") == en), None)
        cnt = (have["n"] if have else 0) + n
        self.lt.quick(m, ru, en, n, round(one * cnt, 2) if one is not None else None); self.lt.save(); self.draw()

    # --- слежение за ценами
    def money(self, v, league, game=False):
        """Цена словами в сферах, которые выбрал игрок. «Сама»: сферы возвышения, дорогое — в божественных."""
        if v is None: return ""
        c = self.cfg.get("cur", "auto"); d = self.watch.rate(league, "divine" if c == "auto" else c, game)
        if c == "auto": c = "divine" if d and v >= d else "exalted"
        return f"{amount(v / d)} {CUR[c]}" if d and c != "exalted" else f"{amount(v)} {CUR['exalted']}"

    def cells(self, league):
        """Для таблиц в пять столбцов: (цена -> надпись, приписка под таблицей). Сфера выбрана — в клетках одни числа, иначе тесно."""
        if self.cfg.get("cur", "auto") == "auto": return lambda v: self.money(v, league) if v else "0", ""
        return lambda v: self.money(v, league).rsplit(" ", 1)[0] if v else "0", f"Цены — {'в сферах хаоса' if (u := self.money(1, league).rsplit(' ', 1)[1]) == CUR['chaos'] else 'в божественных' if u == CUR['divine'] else 'в сферах возвышения'}. "

    def sell(self):
        """За какие сферы искать на аукционе: выбор один на показ, поиск и ссылки. "" — любые."""
        c = self.cfg.get("cur", "auto"); return c if c in wishes.PAY else ""

    def pick_orb(self, k):
        """Сменили сферы: прежние находки искали за другие — ищем заново."""
        if k == self.cfg.get("cur", "auto"): return
        self.cfg["cur"] = k; self.save_cfg(); self.watch.turn(); self.anew()

    def anew(self):
        """Общие условия другие — сферы, цена, строгость, лига: прежние находки и списки забываем и ищем заново."""
        self.upf.reset(); self.upnews = []; old, self.seek = self.seek, {}
        if self.tab == "market" and self.mopen and f"{self.key()}:{self.mopen}" in old:                 # открытая вещь: показать новое сразу
            q = next((q for n, q in self.wants() if n == self.mopen), None)
            if q: self.hunt(self.key(), self.mopen, q)
        self.draw()

    def wants(self):
        c = self.tr.c; lvl = max(1, c["lvl"]) if c else 1
        return [(s["name"], pricewatch.offer(market.link(s, lvl, self.cfg.get("budget", 5), self.watch.league(), self.cfg.get("sale", "securable"), self.sell()))["query"]) for s, *_ in self.offers(self.key())]

    def site(self, url, q=None, league=None):
        """Открыть поиск на сайте; выбраны сферы — вместе с этим условием."""
        if q and self.sell() and wishes.sell(q) != self.sell(): url = f"{market.HOST.replace('//ru.', '//www.') if self.watch.host(q) == 'www' else market.HOST}{market.quote(league or self.watch.league())}?q={market.quote(json.dumps(wishes.pay(q, self.sell()), separators=(',', ':')))}"
        webbrowser.open(url)

    def orbs(self, x, w, first, zero, on, f):
        """Ряд выбора сферы; ширина кнопки — по длине слова."""
        y, F = self.y, min(w + 8, 480); at = x - 4
        for t, k, part in ((first, zero, .17), ("Возвышения", "exalted", .3), ("Божественные", "divine", .34), ("Хаоса", "chaos", .19)):
            self.y = y; self.chips([(t, k == on, self.acc if k == on else TXT, lambda k=k: f(k))], at, F * part, 26, 12); at += F * part

    def paid(self, x, w, on, cap, f):
        """За какие сферы продают: уходит условием на сайт."""
        self.y = self.text(x, self.y, "Продают за сферы", DIM, 12, w=w)[2] + 1; self.orbs(x, w, "Любые", "", on, f)
        self.low(x, w, on, cap)

    def low(self, x, w, on, cap):
        """Предел в возвышениях отсекает вещи за божественные: сказать об этом."""
        d = self.watch.rate(self.watch.league(), "divine")
        if not on and cap and d and cap < d: self.y = self.text(x, self.y + 1, f"Предел — {amount(cap)} сф., а 1 бож. = {amount(d)} сф.: вещи за божественные не попадут. Выбери «Божественные»", GOLD, 11.5, w=w)[2]

    def cost(self, r, lg):
        """Цена предложения так, как её поставил продавец; выбраны свои сферы — в них."""
        n, c = r.get("raw") or (None, None)
        return f"{amount(float(n))} {CUR[c]}" if n and c in CUR and self.cfg.get("cur", "auto") in ("auto", c) else self.money(r["v"], lg) if r["v"] else f"{amount(float(n))} {c}" if n and c else "—"

    def curs(self, x, w, game=False):
        """В каких сферах показывать цены: выбор и нынешний курс."""
        on = self.cfg.get("cur", "auto"); lg = self.watch.league(); d, c = (self.watch.rate(lg, k, game) for k in ("divine", "chaos"))
        self.y = self.text(x, self.y, "Цены и поиск на аукционе — в сферах", DIM, 12, w=w)[2] + 1
        self.orbs(x, w, "Авто", "auto", on, self.pick_orb)
        r = " · ".join(f"1 {CUR[k]} = {amount(v)} сф." for k, v in (("divine", d), ("chaos", c)) if v)
        self.y = self.text(x, self.y + 1, "Курс: " + r if r else "Курс ещё загружается, пока цены в сферах возвышения", DIM, 11.5, w=w)[2]

    def table(self, t):
        """Таблица цен как при открытии: сверху, свёрнутая, ничего не раскрыто."""
        self.pfull = None; self.show(t, None)

    def goback(self):
        """Вернуться туда, где нажали. Цены — к таблице с начала, рынок — к той же вещи."""
        t, y, _, m = self.back
        if t != "market": return self.table(t)
        self.show(t, None); self.mopen = m; self.draw()
        if self.full: self.cv.yview_moveto(y / max(1, self.full)); self.pins()

    def track(self, c=None, name=None):
        """Начать следить; показать экран слежения."""
        c = c or (self.wcand and self.wcand[0])
        if not c: return
        b = (self.tab, self.cv.canvasy(0), self.pfull, self.mopen) if self.tab in ("auction", "ninja", "market") else None      # оттуда пришли: на экране слежения будет кнопка назад
        e = self.watch.add({**c, **({"name": name} if name else {})}); self.wcand = None; self.watch.kick(); self.wopen = e["id"] if e["kind"] == "trade" else self.wopen
        self.say(f"Слежу: {cut(e['name'], 40)}", lambda: (self.watch.drop(e["id"]), self.untoast(), self.draw())); self.show("watch", None); self.back = b; self.draw()

    def woffer(self):
        c = self.wcand[0]
        def body(x, w):
            self.y = self.text(x, self.y, "Следить за ценой?", GOLD, 12.5, True)[2] + 1
            self.y = self.text(x, self.y, c["name"], TXT, 15, True, w)[2] + 1
            how = "цена биржи в игре и poe.ninja, раз в 15 минут" if c["kind"] == "ninja" else "самые дешёвые на сайте торговли, раз в 10 минут"
            self.y = self.text(x, self.y, how, DIM, 12, w=w)[2] + 6
            self.buttons(x, (("Следить", self.track), ("Не надо", lambda: (setattr(self, "wcand", None), self.draw())))); self.y += 24
        self.card(body)

    def upcard(self, f):
        lg = f["league"]
        def body(x, w):
            self.text(x + w, self.y + 1, f["slot"].lower(), DIM, 12, anchor="ne")
            self.y = self.text(x, self.y, "Нашёл улучшение", OK, 12.5, True)[2] + 1
            self.y = self.text(x, self.y, f["name"], TXT, 15, True, w)[2] + 1
            if f["diff"]: self.y = self.text(x, self.y, ", ".join(f["diff"]), OK, 12.5, w=w)[2] + 1
            if f.get("price"): self.y = self.text(x, self.y, "за " + self.money(f["price"], lg), GOLD, 14, True)[2] + 1
            self.y += 5; self.flow(x, w, [("Открыть", lambda: webbrowser.open(f["url"])), ("Следить", lambda: self.want(f)), ("Скрыть", lambda: (self.upnews.remove(f), self.draw())), ("Не надо", lambda: self.unwant(f))])
        self.card(body)

    def whatsnew(self):
        """После обновления: что изменилось. Висит, пока игрок не нажмёт «Понятно»."""
        L = [q for q in self.changes if q["n"] > self.cfg["told"]]
        if not L: return
        def body(x, w):
            self.text(x + w, self.y + 1, "помощник обновился", DIM, 12, anchor="ne"); self.y = self.text(x, self.y, "Что нового", OK, 14, True)[2] + 4; self.changed(x, w, L[:1])                      # целиком только последнее, чтобы задание не уехало за край
            if L[1:]: self.y = self.text(x, self.y, "Ещё с прошлого раза: " + ", ".join(f"«{q['title']}»" for q in L[1:4]), DIM, 12, w=w)[2] + 5
            self.flow(x, w, [("Понятно", lambda: (self.cfg.update(told=L[0]["n"]), self.save_cfg(), self.draw())), ("Все обновления", lambda: (self.cfg.update(told=L[0]["n"]), self.save_cfg(), setattr(self, "hist", True), self.show("set", None)))])
        self.card(body)

    def changed(self, x, w, L):
        for q in L:
            y = self.y; self.text(x + w, y + 1, q["date"][:5], DIM, 12, anchor="ne"); self.y = self.text(x, y, q["title"], GOLD, 13, True, w - 50)[2] + 2
            for t in q["items"]: y = self.y; self.pic(x + 2, y + 6, "box", 4, 4, DIM, 2); self.y = self.text(x + 14, y, t, TXT, 12.5, w=w - 14)[2] + 2
            self.y += 5

    def want(self, f):
        """Следить за найденной вещью: поиск «такая же или лучше», сразу открыта правка."""
        q = f.get("query"); self.upnews = [o for o in self.upnews if o["id"] != f["id"]]
        c = dict(kind="trade", host="ru", league=f["league"], sid=None, name=f["name"], url=f["url"], query=q, lot=f["id"], slot=f["slot"]) if q else {**(pricewatch.offer(f["url"]) or {}), "name": f["name"]}
        self.track(c)
        e = next((e for e in self.watch.items if pricewatch.same(e, c)), None)
        if e: self.wopen = e["id"]; self.draw()

    def unwant(self, f): self.upnews = [o for o in self.upnews if o["id"] != f["id"]]; self.upf.forget(f); self.draw()

    def finds(self):
        """Что помощник нашёл на аукционе: список остаётся, даже если письмо закрыли."""
        L = self.upf.mine(self.tr.s.get("current") or "")
        if not L: return
        def body(x, w):
            self.y = self.text(x, self.y, "Нашёл на аукционе", TXT, 14, True)[2] + 4
            for f in L:
                y = self.y; self.text(x + w, y, "×", DIM, 17, anchor="ne"); self.zone(x + w - 18, y - 3, x + w + 10, y + 20, lambda f=f: self.unwant(f), "Не надо, больше не предлагать")
                k = self.text(x + w - 24, y + 2, "следить", self.acc, 12, anchor="ne")[0]; l = self.cv.bbox(k)[0] / self.k; self.zone(l - 6, y - 3, x + w - 20, y + 20, lambda f=f: self.want(f), "Следить за ценой такой же или лучше; условия можно поменять")
                self.y = self.text(x, y, f["name"], TXT, 13.5, True, l - x - 10)[2]
                m = int(time.time() - f["ts"]) // 60; ago = "только что" if m < 2 else f"{m} мин назад" if m < 60 else f"{m // 60} ч назад" if m < 2880 else f"{m // 1440} дн назад"
                self.y = self.text(x, self.y, " · ".join(filter(None, (f["slot"].lower(), f.get("price") and self.money(f["price"], f["league"]), ago))), GOLD, 12, w=w)[2]
                if f["diff"]: self.y = self.text(x, self.y, ", ".join(f["diff"]), OK, 12, w=w)[2]
                self.zone(x - 6, y - 2, l - 8, self.y + 2, lambda f=f: webbrowser.open(f["url"]), "Открыть на сайте"); self.y += 7
            self.y -= 5
        self.card(body)

    def ask(self, title, hint, done, find=None, value=""):
        """Окошко с полем ввода рядом с помощником. done(текст или номер) -> строка ошибки или None. Главное окно фокус не берёт, поэтому ввод отдельно; потом фокус вернём игре."""
        if self.asking: self.asking()
        was = u32.GetForegroundWindow(); k = self.k; f = lambda n, b=False: (SANS, -round(n * k), "bold" if b else "normal"); p = tk.Toplevel(self.r, bg=SHINE); p.overrideredirect(True); p.attributes("-topmost", True)
        b = tk.Frame(p, bg=CARD, padx=round(12 * k), pady=round(10 * k)); b.pack(padx=1, pady=1); lab = lambda t, c, n, bold=False: tk.Label(b, text=t, bg=CARD, fg=c, font=f(n, bold), anchor="w", justify="left", wraplength=round(430 * k if find else 260 * k))
        def close():
            self.asking = None; p.destroy()
            if was: u32.SetForegroundWindow(was)
        self.asking = close
        def end(v):
            err = done(v)
            if err: note.config(text=err, fg=RED)
        def ok(_=None):
            if not find: return end(var.get())
            s = box.curselection(); l = p.rows
            if l: end(l[s[0] if s else 0][1])
        top = tk.Frame(b, bg=CARD); top.pack(fill="x"); tk.Label(top, text=title, bg=CARD, fg=TXT, font=f(14, True), anchor="w", justify="left", wraplength=round(400 * k if find else 230 * k)).pack(side="left")
        x = tk.Label(top, text="×", bg=CARD, fg=DIM, font=f(18), cursor="hand2"); x.pack(side="right", anchor="n"); x.bind("<Button-1>", lambda e: close())
        var = tk.StringVar(p, value); ent = tk.Entry(b, textvariable=var, bg=BG, fg=TXT, insertbackground=TXT, relief="flat", font=f(15), highlightthickness=1, highlightbackground=EDGE, highlightcolor=SHINE, width=44 if find else 20); ent.pack(fill="x", pady=round(6 * k), ipady=round(4 * k))
        if find:
            box = tk.Listbox(b, bg=BG, fg=TXT, selectbackground=EDGE, selectforeground=TXT, relief="flat", highlightthickness=0, font=f(13), height=12, activestyle="none"); box.pack(fill="x"); p.box = box
            def fill(*_):
                p.rows = find(var.get()); box.delete(0, "end")
                for t, _i in p.rows: box.insert("end", " " + t)
                note.config(text=hint if p.rows else "Ничего не нашёл. Попробуй другое слово: «урон», «скорость», «огню»", fg=DIM)
            def over(e):
                n = box.nearest(e.y)
                if 0 <= n < len(p.rows): box.selection_clear(0, "end"); box.selection_set(n); note.config(text=p.rows[n][0], fg=TXT)
            def step(d):
                n = max(0, min(len(p.rows) - 1, (box.curselection() or (0 if d < 0 else -1,))[0] + d)); box.selection_clear(0, "end")
                if p.rows: box.selection_set(n); box.see(n); note.config(text=p.rows[n][0], fg=TXT)
            box.bind("<Motion>", over); box.bind("<ButtonRelease-1>", ok); ent.bind("<Down>", lambda e: step(1)); ent.bind("<Up>", lambda e: step(-1))
        note = lab(hint, DIM, 12); note.pack(fill="x", pady=(round(6 * k), 0))
        if find: var.trace_add("write", fill); fill()
        else:
            g = tk.Label(b, text="Готово", bg=CHIP, fg=TXT, font=f(13, True), padx=round(12 * k), pady=round(4 * k), cursor="hand2"); g.pack(anchor="w", pady=(round(8 * k), 0)); g.bind("<Button-1>", ok)
        p.ent, p.var, p.ok, p.note = ent, var, ok, note; self.askbox = p; p.bind("<Return>", ok); p.bind("<Escape>", lambda e: close()); p.update_idletasks()
        G = u32.GetSystemMetrics; pw, ph, x0, y0 = p.winfo_reqwidth(), p.winfo_reqheight(), self.r.winfo_x(), self.r.winfo_y(); l, t, r, d = G(76), G(77), G(76) + G(78), G(77) + G(79)
        X = x0 + self.r.winfo_width() + 6; X = X if X + pw <= r else max(l, x0 - pw - 6); Y = max(t, min(self.r.winfo_pointery() - ph // 3, d - ph)); p.wm_geometry(f"+{X}+{Y}")
        def grab(_=None):
            """Клавиатуру — сюда: щелчок по помощнику сам её не передаёт, его окно нарочно не берёт фокус."""
            if self.askbox is p and p.winfo_exists(): u32.SetForegroundWindow(u32.GetAncestor(p.winfo_id(), 2)); p.focus_force(); ent.focus_force()
        p.update(); p.lift(); grab(); ent.selection_range(0, "end"); ent.icursor("end"); p.after(60, grab); ent.bind("<Button-1>", lambda e: grab(), add="+")

    def tuner(self, x, w, q, put, price, end, find=None, show=None):
        """Правка поиска: числа, убрать и добавить любое свойство, предельная цена. put(новый запрос) сохраняет, end — кнопки внизу, find — искать сейчас, show(x, w) рисует найденное сразу под условиями."""
        X, F, y0 = x, w, self.y; N = 1 if w <= 640 else 3 if show and w > 900 else 2; w = (w - 20 * (N - 1)) / N; at = lambda i: X + i * (w + 20)      # широко: числа, найденное и что добавить — рядом
        L = wishes.rows(q); self.y = self.text(x, self.y + 4, "Что искать", TXT, 13, True)[2]
        self.y = self.text(x, self.y, "Нажми на число, чтобы вписать своё" if L else "Условий нет: подходит любая такая вещь", DIM, 12, w=w)[2] + 4
        def typed(q, p, n, now=""):
            def done(t):
                v = wishes.num(re.sub(r"\s*(бож|хаос|сф|возв)[а-яё.]*", "", t.lower())); m = re.search("бож|хаос", t.lower())
                if v is None: return "Не понял. Напиши так: 50, до 80 или 50-80"
                if m and p == ("price",): self.asking(); put(wishes.put(wishes.pay(q, "divine" if m[0] == "бож" else "chaos"), p, *v)); return
                self.asking(); put(wishes.put(q, p, *v))
            self.ask(n[:1].upper() + n[1:], "50 — предельная цена, 10-50 — промежуток, 2 бож — только за божественные. Пусто — любая" if p == ("price",) else "50 — не меньше, до 80 — не больше, 50-80 — промежуток. Пусто — любое", done, value=now)
        def fresh():
            def done(i):
                z = wishes.add(q, i, None); r = next(r for r in reversed(wishes.rows(z)) if r[0][0] == "st" and z["query"]["stats"][r[0][1]]["filters"][r[0][2]]["id"] == i); self.asking(); put(z)
                if "#" in r[1] or i.startswith("pseudo."): typed(z, r[0], r[1])
            self.ask("Какое свойство добавить?", "Напиши слово, например «урон от огня» или «скорость атаки»", done, wishes.find)
        for p, n, u, v, how, say in L:
            y = self.y; b = self.text(x, y + 4, n, TXT, 12.5, w=w - 168)[2]
            self.pic(x + w - 128, y, "plate", 72, 24, BG, 4); self.text(x + w - 92, y + 12, say, self.acc, 12 if len(say) < 10 else 10.5, True, anchor="center")
            self.zone(x + w - 127, y - 1, x + w - 57, y + 26, lambda p=p, n=n, say=say: typed(q, p, n, say.split(" сф")[0].split(" бож")[0].split(" хаоса")[0].removeprefix("от ").replace("любое", "").replace("любая", "").replace("–", "-")), "Вписать своё число")
            for o, m, f, tip in ((156, "–", lambda p=p: put(wishes.move(q, p, False)), "Меньше"), (52, "+", lambda p=p: put(wishes.move(q, p, True)), "Больше"), (24, "×", lambda p=p: put(wishes.drop(q, p)), "Убрать это условие")):
                self.pic(x + w - o, y, "plate", 24, 24, CHIP, 4); self.text(x + w - o + 12, y + 11, m, TXT if m != "×" else DIM, 15, anchor="center"); self.zone(x + w - o - 1, y - 1, x + w - o + 25, y + 26, f, tip)
            self.y = max(b + 2, y + 28)
        cap = next((r[3] for r in L if r[0] == ("price",) and r[4] == "до"), 0) or 0; self.y += 2; self.paid(x, w, wishes.sell(q), cap, lambda k: put(wishes.pay(q, k)))
        self.y += 6; self.flow(x, w, [("+ Любое свойство", fresh)] + ([("Найти сейчас", find)] if find else [])); self.y += 4; low = self.y
        if N == 3: self.y = y0 - 2
        if show: show(at(1) if N == 3 else x, w); low = max(low, self.y)
        if N > 1: x, self.y = at(N - 1), y0 - 2
        self.y = self.text(x, self.y + 6, "Или сразу", DIM, 12)[2] + 3
        A = [("+ " + n, lambda i=i, v=v: put(wishes.add(q, i, v))) for i, v, n in wishes.more(q)] + [("+ " + n, lambda g=g, k=k, v=v, m=m: put(wishes.base(q, g, k, v, m))) for g, k, n, v, m in wishes.lack(q)]
        if not any(r[0] == ("price",) for r in L): A.append(("+ цена до", lambda: put(wishes.cap(q, price or 5))))
        if A: self.flow(x, w, A, 24)
        self.y = max(self.y, low) + 8; self.flow(X, F, end); self.y += 2

    def newfind(self, x, w):
        """Поиск с нуля: выбрать вид вещи, дальше обычная правка."""
        lvl = self.tr.c["lvl"] if self.tr.c else None
        def go(n, cat): self.wadd = False; self.track(dict(kind="trade", host="ru", league=self.watch.league(), sid=None, name=n, url=None, query=wishes.fresh(cat, lvl), orig=f"new{time.time()}"))
        if not self.wadd: return self.flow(x, w, [("+ Новый поиск", lambda: (setattr(self, "wadd", True), self.draw()))])
        self.y = self.text(x, self.y, "Что искать на аукционе?", TXT, 13, True)[2] + 4; self.flow(x, w, [(n, lambda n=n, c=c: go(n, c)) for n, c in wishes.KINDS] + [("Отмена", lambda: (setattr(self, "wadd", False), self.draw()))], 24)

    def cheap(self, n):
        i, name, v, t, _ = n; e = next((e for e in self.watch.items if e["id"] == i), {})
        def body(x, w):
            self.y = self.text(x, self.y, "Подешевело", OK, 12.5, True)[2] + 1
            self.y = self.text(x, self.y, name, TXT, 17, True, w)[2] + 1
            lg = e.get("league", ""); self.y = self.text(x, self.y, f"от {self.money(v, lg)} — ты ждал {self.money(t, lg)}", GOLD, 14, True, w)[2] + 6
            off = lambda: (self.wnews.remove(n), self.draw())
            self.buttons(x, ((("Открыть", lambda: (webbrowser.open(e["url"]), off())),) if e.get("url") else ()) + (("Убрать", off),)); self.y += 24
        self.card(body)

    def watching(self, c):
        W_ = self.watch; L = list(W_.items)
        def opts(x, w):
            self.y = self.text(x, self.y, "Когда цена дойдёт до твоей", TXT, 13, True)[2] + 4
            for k, t in (("wletter", "сообщить письмом в окне"), ("wsound", "и звуком")):
                on = self.cfg.get(k, True); self.mark(x, "check" if on else "ring", self.acc if on else DIM, t, TXT if on else DIM, 13, False, w, lambda k=k, on=on: (self.cfg.update({k: not on}), self.save_cfg(), self.draw())); self.y += 4
            self.y += 4; self.curs(x, w)
        def empty(x, w):
            self.y = self.text(x, self.y, "Пока ни за чем не слежу", TXT, 14, True)[2] + 3
            for t in ("Скопируй в игре уникальную вещь или валюту — Ctrl+C", "Или скопируй ссылку на поиск с сайта торговли", "Или нажми «следить» у вещи на вкладке «Рынок», в том числе у той, что нашёл помощник"):
                y = self.y; self.pic(x, y + 6, "box", 5, 5, GOLD, 2); self.y = self.text(x + 14, y, t, TXT, 12.5, w=w - 14)[2] + 2
            self.y = self.text(x, self.y + 4, "Помощник предложит следить, а здесь покажет цену и как она менялась", DIM, 12, w=w)[2] + 8; self.newfind(x, w)
        if self.back:
            n = next(k for _, l in TABS for k, t in l if t == self.back[0])
            def ret(x, w): self.y = self.text(x, self.y, f"‹  Назад: {n}", GOLD, 13.5, True, w)[2]
            self.card(ret, self.goback, full=True)
        if not L: return self.card(empty)
        self.card(self.newfind)
        for e in L:
            def row(x, w, e=e):
                lg = e["league"]; v = W_.price(e); y = self.y
                self.text(x + w, y - 1, "×", DIM, 17, anchor="ne"); self.zone(x + w - 22, y - 6, x + w + 10, y + 22, lambda: (W_.drop(e["id"]), self.draw()), "Больше не следить")
                self.y = self.text(x, y, e["name"], TXT, 14, True, w - 30)[2] + 1
                src = "биржа и poe.ninja" if e["kind"] == "ninja" else "сайт торговли"; self.y = self.text(x, self.y, f"{src} · {dict(market.LEAGUES).get(lg, lg)}", DIM, 11.5, w=w)[2] + 4
                y = self.y
                if v is not None:
                    t = f"от {self.money(v, lg)}" if e["kind"] == "trade" else self.money(v, lg, True)
                    _, r, b = self.text(x, y, t, GOLD, 17, True)
                    if e.get("total"): self.text(r + 8, y + 5, f"продают {e['total']}", DIM, 12)
                    h = [q[1] for q in e["hist"][-24:]]
                    if len(h) > 1:                                       # как менялась цена: столбики, последний ярче
                        bw, top, lo = 5, max(h), min(h); x0 = x + w - len(h) * (bw + 2)
                        for i, q in enumerate(h): hh = 4 + 18 * ((q - lo) / (top - lo) if top > lo else .5); self.pic(x0 + i * (bw + 2), y + 22 - hh, "box", bw, hh, GOLD if i == len(h) - 1 else EDGE, 1.5)
                        d = (h[-1] - h[0]) / h[0] * 100 if h[0] else 0
                        if abs(d) >= 1: b = self.text(x, b, f"{'дешевле' if d < 0 else 'дороже'} на {abs(d):.0f}% за {self.span(e)}", OK if d < 0 else RED, 12)[2]
                    self.y = b + 2
                else: self.y = self.text(x, y, "ищу по новым условиям…" if not e["err"] and e.get("first") else "проверяю…" if not e["err"] else "", DIM, 13)[2]
                if e.get("lot") and e.get("here") is not None: self.y = self.text(x, self.y, "та самая найденная вещь ещё продаётся" if e["here"] else "той самой вещи уже нет, это цена похожих", OK if e["here"] else DIM, 12, w=w)[2] + 1
                if e["err"]: self.y = self.text(x, self.y, e["err"], RED if v is None else DIM, 12, w=w)[2] + 1
                if e.get("url"): self.zone(x - 6, y - 2, x + w - 30, self.y, lambda: webbrowser.open(e["url"]), "Открыть на сайте")
                if e["kind"] == "trade" and e.get("query"):
                    on = self.wopen == e["id"]; T = [n + (f" {say}" if v is not None else "") for _, n, u, v, how, say in wishes.rows(W_.eff(e))]
                    if T and not on: self.y = self.text(x, self.y + 1, ", ".join(T[:4]) + (f" и ещё {len(T) - 4}" if len(T) > 4 else ""), DIM, 12, w=w)[2]
                    if on:
                        put = lambda n: (W_.edit(e["id"], n), self.draw()); b = [("Готово", lambda: (setattr(self, "wopen", None), self.draw()))]
                        if e.get("first") and e["first"] != e["query"]: b.append(("Вернуть как было", lambda: put(e["first"])))
                        self.tuner(x, w, W_.eff(e), put, v, b, show=lambda x, w: self.lots(x, w, e, 6) if e.get("got") is not None or not e["last"] else None)
                    else: self.y += 4; self.flow(x, w, [("Изменить условия", lambda: (setattr(self, "wopen", e["id"]), self.draw()))], 24)
                    if not on and e.get("got") is not None: self.lots(x, w, e, 2)
                self.y += 6; y = self.y; t = e["target"]
                self.text(x, y + 4, f"Сообщить при цене до {self.money(t, lg, e['kind'] == 'ninja')}" if t else "Цель не задана — нажми – или +", TXT if t else DIM, 12.5)
                for o, m, up in ((60, "–", False), (28, "+", True)):
                    self.pic(x + w - o, y, "plate", 26, 24, CHIP, 4); self.text(x + w - o + 13, y + 11, m, TXT, 15, anchor="center")
                    self.zone(x + w - o - 2, y - 1, x + w - o + 28, y + 25, lambda up=up: (W_.aim(e["id"], up, (W_.rate(lg, self.cfg.get("cur", "auto"), e["kind"] == "ninja") or 1) if self.cfg.get("cur", "auto") != "auto" else 1), self.draw()), "Цель дороже" if up else "Цель дешевле")
                self.y += 24
            self.card(row, full=self.wopen == e["id"])
        self.card(opts)

    # --- цены: маркет игры и poe.ninja, каждый на своей вкладке
    KINDS = (("Валюта", "Currency"), ("Фрагменты", "Fragments"), ("Руны", "Runes"), ("Эссенции", "Essences"), ("Ядра душ", "SoulCores"), ("Идолы", "Idols"), ("Бездна", "Abyss"), ("Камни", "UncutGems"),
             ("Родовые", "LineageSupportGems"), ("Экспедиция", "Expedition"), ("Ритуал", "Ritual"), ("Делириум", "Delirium"), ("Разлом", "Breach"), ("Веризий", "Verisium"))

    def pricelist(self, tab, kinds, rows, head, none):
        """Список цен: разделы и строки (название, цена, пометка справа, её цвет, действие, подсказка). rows(раздел) -> список или None, пока цен нет."""
        lg = self.watch.league(); on = self.pkind.get(tab, kinds[0][1]); L = rows(on); full = self.pfull == (tab, on)
        def pick(k): self.pkind[tab] = k; self.pfull = self.pone = None; self.draw()
        def top(x, w):
            self.y = self.text(x, self.y, head, DIM, 12, w=w)[2] + 5
            z = 8 if w > 640 else 4
            for i in range(0, len(kinds), z):
                q = kinds[i:i + z]; self.chips([(t, k == on, self.acc if k == on else TXT, lambda k=k: pick(k)) for t, k in q], x - 4, (w + 8) * len(q) / z, 26, 12)
            self.y += 6; self.curs(x, w, tab == "auction")
        self.card(top, full=True); S = (L or []) if full else (L or [])[:30]; m = -(-len(S) // self.cols) or 1
        def lst(x, w, S=(), last=True):
            if not L: self.y = self.text(x, self.y, none if L is None else "В этом разделе сейчас цен нет", DIM, 12.5, w=w)[2]; return
            for name, v, note, col, f, tip in S:
                y = self.y; i = self.text(x + w - 78, y, self.money(v, lg, tab == "auction" and on != "items") if v is not None else "—", GOLD, 12.5, True, anchor="ne")[0]; l = self.cv.bbox(i)[0] / self.k; self.text(x + w, y + 1, note, col, 11.5, anchor="ne")
                one = isinstance(f, str); on1 = one and self.pone == f
                self.y = self.text(x, y, name, self.acc if on1 else TXT, 12.5, on1, w=l - x - 8)[2] + 3; self.zone(x - 6, y - 1, x + w + 6, self.y - 1, (lambda f=f, on1=on1: (setattr(self, "pone", None if on1 else f), self.draw())) if one else f, tip)
                if on1: self.coin(x, w, f, name, v, lg, tab == "auction")
            if last and len(L) > 30: self.y += 4; self.flow(x, w, [("Свернуть" if full else f"Показать все {len(L)}", lambda: (setattr(self, "pfull", None if full else (tab, on)), self.draw()))])
        for i in range(0, max(1, len(S)), m): self.card(lambda x, w, i=i: lst(x, w, S[i:i + m], i + m >= len(S)))              # в широком окне список идёт столбцами

    def coin(self, x, w, en, ru, v, lg, game):
        """Раскрытая строка: цена в каждой сфере и слежение. Список остаётся на месте."""
        R = [(k, self.watch.rate(lg, k, game)) for k in CUR]; e = next((e for e in self.watch.items if e["kind"] == "ninja" and e.get("en") == en and e["league"] == lg), None)
        self.y = self.text(x + 8, self.y, " = ".join(f"{amount(v / r)} {CUR[k]}" for k, r in R if r), GOLD, 12, w=w - 8)[2] + 4
        def add(): e = self.watch.add(dict(kind="ninja", en=en, name=ru, league=lg)); self.watch.kick(); self.say(f"Слежу: {cut(ru, 40)}", lambda: (self.watch.drop(e["id"]), self.untoast(), self.draw()))
        close = ("‹ К таблице", lambda: self.table(self.tab))
        self.flow(x + 8, w - 8, [("Не следить", lambda: (self.watch.drop(e["id"]), self.draw())), ("Мои цены", self.follow_price(en, ru)), close] if e else [("Следить за ценой", add), close], 24); self.y += 8

    def follow_price(self, en, ru): return lambda: self.track(dict(kind="ninja", en=en, name=ru))

    def auction(self, c):
        """Маркет игры: сделки биржи валют и вещи, которые проверяли на аукционе."""
        cx = self.watch.cx; T = cx.table(self.watch.league())
        if (not T or time.time() - T[1] > 3700) and time.time() > self.cpull:      # закончился час или цен ещё нет: не ждём, качаем сразу
            self.cpull = time.time() + 65
            def run():
                cx.load()
                with self.pc.lock: self.pc.news.append("ninja")
            threading.Thread(target=run, daemon=True).start()
        known = set(k for _, k in self.KINDS)
        def rows(kind):
            if kind == "items":
                l = sorted((r for r in list(self.pc.res.values()) if r.get("url") and r["kind"] not in ("ninja", "uncut") and r["state"] in ("ok", "none")), key=lambda r: -r["ts"])
                return [(r["it"]["name"] or r["it"]["base"], r.get("value"), f"от {self.money(r['low'], self.watch.league())}" if r.get("low") is not None else "не продают", DIM, lambda r=r: self.site(r["url"], r.get("query")), "Открыть на сайте игры") for r in l] or None
            if not T: return None
            f = lambda n: f"{n / 1e6:.1f} млн".replace(".", ",") if n >= 1e6 else f"{n / 1e3:.0f} тыс." if n >= 1e4 else f"{n:,}".replace(",", " ")
            l = [(en, *v) for en, v in T[0].items() if (exchange.KIND.get(en) if exchange.KIND.get(en) in known else "") == kind]
            N = self.watch.ninja; lg = self.watch.league(); e = ((N.get((lg, "Currency")) or {}).get("exalted") or {}).get("v"); t = N.get((lg, kind)) or {}
            far = lambda en, v: bool(e and "name:" + en in t and max(v * e / t["name:" + en]["v"], t["name:" + en]["v"] / e / v) > 2)
            return [(pricewatch.RU.get(en, en), v, *(("сверь", GOLD) if far(en, v) else (f(n) + " шт.", DIM)), en,
                     f"На poe.ninja {self.money(t['name:' + en]['v'] / e, lg)}" if far(en, v) else "Подробнее") for en, v, n in sorted(l, key=lambda q: -q[1])]
        items = self.pkind.get("auction") == "items"
        head = "Вещи с аукциона на сайте игры: обычная цена и самая низкая. Нажми на строку — откроется поиск" if items else \
               "Настоящие сделки биржи валют в игре" + (f" по {time.strftime('%H:%M', time.localtime(T[1]))}" + ("" if time.time() - T[1] < 5400 else ", свежие загружаются") if T else "") + f". Справа — сколько продано за {exchange.HOURS} ч; «сверь» — на poe.ninja цена другая больше чем вдвое. Нажми на строку: цена в разных сферах и слежение"
        self.pricelist("auction", (*self.KINDS, ("Прочее", ""), ("Вещи", "items")), rows, head,
                       "Скопируй в игре вещь (Ctrl+C) — здесь появится её цена с аукциона" if items else "Цены загружаются. Если их нет больше пары минут, проверь интернет")

    def ninjas(self, c):
        """Цены poe.ninja по разделам, с изменением за неделю."""
        W_ = self.watch; lg = W_.league(); e = ((W_.ninja.get((lg, "Currency")) or {}).get("exalted") or {}).get("v")
        if not e and time.time() > self.npull:                                 # сменили лигу: основной поток возьмёт её только через четверть часа
            self.npull = time.time() + 120
            def run():
                for k in pricewatch.TYPES:
                    if W_.stop.is_set(): return
                    W_.table(lg, k)
                with self.pc.lock: self.pc.news.append("ninja")
            threading.Thread(target=run, daemon=True).start()
        def rows(kind):
            t = W_.ninja.get((lg, kind))
            if not e or t is None: return None
            l = sorted((v for k, v in t.items() if not k.startswith("name:")), key=lambda v: -v["v"]); g = lambda q: ("", DIM) if q is None or abs(q) < 1 else (f"{'+' if q > 0 else '−'}{abs(q):.0f}%", OK if q > 0 else RED)
            return [(pricewatch.RU.get(v["name"], v["name"]), v["v"] / e, *g(v.get("week")), v["name"], "Подробнее") for v in l]
        at = W_.nfresh.get((lg, self.pkind.get("ninja", "Currency")))
        self.pricelist("ninja", self.KINDS, rows, "Цены сайта poe.ninja" + (f", обновлены в {time.strftime('%H:%M', time.localtime(at))}" if at else "") + ". Справа — изменение за неделю. Нажми на строку: цена в разных сферах и слежение",
                       "Цены загружаются. Если их нет больше пары минут, проверь интернет")

    def span(self, e):
        s = e["hist"][-1][0] - e["hist"][-min(24, len(e["hist"]))][0]
        return f"{s // 3600} ч" if s >= 3600 else f"{max(1, s // 60)} мин"

    def flow(self, x, w, items, h=26):
        """Кнопки с переносом на новую строку."""
        x0 = x
        for t, f in items:
            j = self.text(-999, -999, t, TXT, 12.5, True)[0]; tw = self.cv.bbox(j); tw = (tw[2] - tw[0]) / self.k if tw else 60; self.cv.delete(j)
            if x + tw + 22 > x0 + w and x > x0: x = x0; self.y += h + 6
            i, r, _ = self.text(x + 11, self.y + 5, t, TXT, 12.5, True); self.cv.tag_lower(self.pic(x, self.y, "plate", r - x + 11, h, CHIP, 4), i); self.zone(x, self.y, r + 11, self.y + h, f); x = r + 19
        self.y += h

    def buttons(self, x, items):
        for t, f in items:
            i, r, _ = self.text(x + 11, self.y + 5, t, TXT, 12.5, True); self.cv.tag_lower(self.pic(x, self.y, "plate", r - x + 11, 26, CHIP, 4), i); self.zone(x, self.y, r + 11, self.y + 26, f); x = r + 19

    def things(self, key):
        c = self.tr.c
        if not c:
            def no(x, w): self.y = self.text(x, self.y, "Вещи появятся, когда начнёшь играть персонажем", DIM, 12.5, w=w)[2]
            return self.card(no)
        g, lvl, cls = self.gear(), max(1, c["lvl"]), b_cls(key)
        def rec(): self.rec = [] if self.rec is None else None; self.save(); self.draw()
        def how(x, w):
            on = self.rec is not None
            self.y = self.text(x, self.y, f"Записываю: {len(self.rec)}" if on else "Запись вещей", GOLD if on else TXT, 14, True)[2] + 1
            self.y = self.text(x, self.y, "Открой инвентарь, наводи на каждую надетую вещь и жми Ctrl+C. Второе оружие запишется во второй набор." if on else "Помощник узнаёт вещь, когда ты копируешь её в игре: наведи на неё и нажми Ctrl+C. Если не записывать, он сравнит её с надетой.", DIM, 12, w=w)[2] + 6
            self.buttons(x, (("Готово" if on else "Записать надетое", rec),)); self.y += 24
        if not g or self.rec is not None: self.card(how)     # пока вещей нет, это главное на экране, потом уходит вниз
        if not g: return
        bad = gear.wrong(key, g); weak = gear.holes(g, cls, key, lvl, c["done"], self.pen(c)); tip, lack = gear.attribute(g, cls, key, lvl, self.took(), (c.get("attr") or {}).get(key)); side = gear.detour(key, lvl, g, cls, c["done"], self.pen(c))
        def todo(x, w):
            self.y = self.text(x, self.y, "Что подтянуть", TXT, 14, True)[2] + 3
            for t, col in ([(bad, RED)] if bad else []) + [(t, GOLD) for _, t in weak[:5]] + ([(side[1] + ", в древе показан зелёным", OK)] if side else []) + [(tip, TXT)]:
                y = self.y; self.text(x, y, "•", DIM, 12.5); self.y = self.text(x + 12, y, t, col, 12.5, w=w - 12)[2] + 2
        self.card(todo)
        t = gear.total(g, c["done"], self.pen(c)); pen = gear.penalty(self.pen(c))
        def sums(x, w):
            self.text(x + w, self.y + 1, f"нужно {gear.need(lvl)}%" if gear.need(lvl) else "", DIM, 12, anchor="ne"); self.y = self.text(x, self.y, "Сопротивления по вещам", TXT, 14, True)[2] + 3; h = w / 4; y = self.y
            for i, k in enumerate(gear.RES): v = t.get(k, 0); self.text(x + i * h, y, f"{v:g}%", (OK if v >= gear.need(lvl) else RED) if k != "chaos" else TXT, 15, True); self.y = self.text(x + i * h, y + 20, gear.NAME[k], DIM, 12)[2]
            self.y = self.text(x, self.y + 2, (f"Уже со штрафом кампании −{pen}%" if pen else "В первом акте штрафа нет") + ". Сверь с листом персонажа (C)", DIM, 11.5, w=w)[2]
        self.card(sums)
        def lst(x, w):
            for s in gear.SLOTS:
                if s not in g: continue
                y = self.y; i = g[s]; self.text(x, y, s, DIM, 12); self.text(x + w, y, "убрать", DIM, 11.5, anchor="ne"); self.zone(x + w - 50, y - 3, x + w + 8, y + 17, lambda s=s: self.act(g.pop, s))
                self.y = self.text(x + 86, y, cut(i["name"], wide(32)), TXT, 12.5, True, w - 136)[2] + 3
            self.y -= 3
        self.card(lst)
        if self.rec is None: self.card(how)

    # --- пассивки
    PER = 5
    def cur_page(self):
        n = TREE[self.key()]["nodes"]; last = max(0, (len(n) - 1) // self.PER); lvl = self.tr.c["lvl"] if self.tr.c else 1
        p = next((i for i, q in enumerate(n) if q[0] >= lvl), len(n) - 1) // self.PER if self.page is None else self.page
        return max(0, min(last, p))

    def tree(self, key):
        t = TREE.get(key); lvl = self.tr.c["lvl"] if self.tr.c else 0
        if not t: return
        def look(k): self.look = k; self.page = self.cam = self.sel = None; self.draw()
        self.chips([(n, self.look == k, self.acc if self.look == k else DIM, lambda k=k: look(k)) for n, k in (("Рядом", "near"), ("Всё древо", "all"), ("Восхождение", "asc"), ("Список", "list"))], P, W - 2 * P, 26, 12); self.y += 6
        if self.look != "list": return self.map(key)
        T = self.took(); names = None if T is None else {tv.NODES[i][3] for i in T}; n, p = t["nodes"], self.cur_page(); part = n[p * self.PER:(p + 1) * self.PER]
        def body(x, w):
            self.text(x + w, self.y + 1, f"{p + 1} из {(len(n) - 1) // self.PER + 1}", DIM, 12, anchor="ne"); self.y = self.text(x, self.y, "Крупные узлы по порядку", TXT, 14, True)[2] + 4
            for l, _, name, stat, st, _ in part:
                y = self.y; old = l < lvl if names is None else name in names; self.text(x, y + 1, f"~{l}", DIM if old else OK if l <= lvl + 2 else TXT, 12.5, True)
                self.y = self.text(x + 34, y, name + (f"  · набор {st}" if st else ""), DIM if old else self.acc, 13, not old, w - 34)[2]
                if stat and not old: self.y = self.text(x + 34, self.y - 1, cut(stat, wide(90)), DIM, 11.5, w=w - 34)[2]
                self.zone(x - 6, y - 1, x + w + 6, self.y + 1, lambda name=name: self.copy(name, f"Скопировано: {name}")); self.y += 4
            self.y = self.text(x, self.y, "Слева примерный уровень. Нажми на узел и вставь его имя в поиск по древу (P)", DIM, 11.5, w=w)[2]
        self.card(body)
        if t["asc"]:
            def asc(x, w):
                self.y = self.text(x, self.y, "Восхождение", TXT, 14, True)[2] + 2
                self.y = self.text(x, self.y, " → ".join(n for n, _ in t["asc"]), self.acc, 12.5, w=w)[2]
            self.card(asc)

    # --- само древо: картинка, которую можно двигать и приближать
    def map_h(self): return max(290, min(430, round(290 * W / 384)))              # в широком окне древо выше
    MAP = property(lambda self: self.map_h() + (self.extra if self.cfg[self.hkey()] else 0))
    def steps(self): return tv.steps(self.key(), self.look == "asc")
    def cur_step(self):
        s = self.steps(); lvl = self.tr.c["lvl"] if self.tr.c else 1
        T = self.took(); p = next((i for i, q in enumerate(s) if (q[-1][1] >= lvl if T is None else any(n[0] not in T for n in q))), len(s) - 1) if self.page is None else self.page
        return max(0, min(len(s) - 1, p))

    def on_map(self, e): return bool(self.box and self.box[0] <= e.x < self.box[2] and self.box[1] <= e.y < self.box[3] and self.hit(e) == self.tap)

    def wheel(self, e):
        self.at(e)
        if e.state & 4: return self.resize(self.cfg["zoom"] + (.05 if e.delta > 0 else -.05))
        if self.on_map(e): return self.zoom(1.25 if e.delta > 0 else .8, e.x, e.y)
        if self.full: self.cv.yview_scroll(-1 if e.delta > 0 else 1, "units"); self.pins()

    def zoom(self, f, x=None, y=None):
        """Приблизить, оставив на месте точку под указателем."""
        a, b, c, d = self.box; cx, cy, z = self.cam; n = max(.008 * self.k, min(.35 * self.k, z * f)); x = (x - (a + c) / 2) if x is not None else 0; y = (y - (b + d) / 2) if y is not None else 0
        self.cam = cx + x / z - x / n, cy + y / z - y / n, n; self.paint()

    def tap(self):
        """Нажатие на узел: показать его и скопировать имя."""
        a, b, c, d = self.box; self.sel = tv.at(self.cam, c - a, d - b, self.d[0] - self.cv.winfo_rootx() - a, self.cv.canvasy(self.d[1] - self.cv.winfo_rooty()) - b)
        if self.sel: self.copy(tv.NODES[self.sel][3], "Скопировано: " + tv.NODES[self.sel][3])
        else: self.draw()

    def paint(self, q=2):
        a, b, c, d = self.box; s = self.steps(); p = self.cur_step(); ids = lambda l: {n[0] for t in l for n in t}; T = self.took()
        old, now, later = (ids(s[:p]), [n[0] for n in s[p]], ids(s[p + 1:])) if T is None else (T, [n[0] for n in s[p] if n[0] not in T], ids(s) - T - ids(s[p:p + 1]))
        self.shot = ImageTk.PhotoImage(tv.draw(c - a, d - b, self.cam, self.acc, old, now, later, self.sel, self.k, q, self.side[0] if self.side else (), {i: v[0] for i, v in self.marks.items()}), master=self.r)
        self.cv.itemconfig(self.pane, image=self.shot)

    marks = {}
    def attr_of(self, key):
        """Что брать в каждом узле «+5 к характеристике»: {узел: (характеристика, почему)}. Совет для взятого узла запоминаем: новые вещи не должны менять прошлое."""
        c = self.tr.c or {}; T = self.took(); lvl = max(1, c.get("lvl", 1)); mine = c.setdefault("attr", {}).setdefault(key, {}) if c else {}; own = {i: k for i, k in mine.items() if k in gear.ATTR}
        P = gear.picks(key, b_cls(key), lvl, c.get("gear"), T, own); on = {q[0] for q in tv.PLANS.get(key, ()) if q[1] <= lvl} if T is None else T
        for i, (k, _) in P.items():
            if T is not None and i in on and i not in mine and i in self.marks and self.mkey == (key, self.tr.s.get("current")): mine[i] = self.marks[i][0]; P[i] = mine[i], P[i][1]
        return P
    mkey = None

    def set_attr(self, key, i, k):
        """Игрок взял не то, что советовали: дальше считаем от его выбора. Повторное нажатие возвращает совет."""
        mine = self.tr.c.setdefault("attr", {}).setdefault(key, {})
        if mine.get(i) == k: mine.pop(i)
        else: mine[i] = k
        self.save(); self.draw()

    def map(self, key):
        self.marks = self.attr_of(key); self.mkey = key, self.tr.s.get("current")
        s = self.steps()
        if not s:
            def no(x, w): self.y = self.text(x, self.y, "Порядок восхождения — во вкладке «Список»", DIM, 12.5, w=w)[2]
            return self.card(no)
        c_ = self.tr.c or {}; g = c_.get("gear", {}); self.side = gear.detour(key, max(1, c_["lvl"]), g, b_cls(key), c_["done"], self.pen(c_), self.took()) if g and self.look != "asc" and self.page is None else None
        p = self.cur_step(); step = s[p]; last = tv.NODES[step[-1][0]]; lvl = self.tr.c["lvl"] if self.tr.c else 1
        n = self.cols; cw = (W - 2 * P - 8 * (n - 1)) / n; R, H, y0 = (W - P, self.MAP, self.y) if n < 2 else (W - P - cw - 8, max(220, (self.cfg[self.hkey()] or 560) - self.y - 44), self.y)      # в широком окне карта слева, подсказки справа
        self.box = (*map(self.px, (P, self.y, R, self.y + H)),); a, b, c, d = self.box
        if not self.cam:
            every = [n[0] for t in s for n in t]; start = [k for k, n in tv.NODES.items() if n[2] == "s" and n[5] == last[5]]
            show = every + (start if self.look == "asc" else []) if self.look != "near" else [n[0] for n in step] + [n[0] for n in (s[p - 1][-1:] if p else [])]
            self.cam = tv.fit(show, c - a, d - b, .008 * self.k, (.2 if self.look == "asc" else .13) * self.k)
        self.pane = self.cv.create_image(a, b, anchor="nw"); self.paint(); self.zone(P, self.y, R, self.y + H, self.tap)
        for i, (t, f) in enumerate((("+", 1.5), ("–", 1 / 1.5))):
            x, y = R - 34, self.y + 6 + i * 32; self.pic(x, y, "plate", 28, 28, CHIP, 4); self.text(x + 14, y + 13, t, TXT, 17, anchor="center"); self.zone(x, y, x + 28, y + 28, lambda f=f: self.zoom(f), "Приблизить" if f > 1 else "Отдалить")
        self.y += H + 8
        if n > 1: self.row = [[self.y] * (n - 1) + [y0], self.y]; self.runs.append(self.cols)
        if self.sel:
            nd = tv.NODES[self.sel]; mine = next((q for t in s for q in t if q[0] == self.sel), None)
            def info(x, w):
                self.text(x + w, self.y + 1, f"~{mine[1]} ур." if mine else "не в сборке", OK if mine else DIM, 12, anchor="ne"); self.y = self.text(x, self.y, nd[3], TXT, 13.5, True, w - 84)[2] + 1
                if nd[4]: self.y = self.text(x, self.y, nd[4], DIM, 12, w=w)[2]
                m = self.marks.get(self.sel)
                if m:
                    self.y = self.text(x, self.y + 3, f"Бери {gear.ACC[m[0]]}", tv.ATTR[m[0]][1], 14, True, w)[2]; self.y = self.text(x, self.y, m[1][:1].upper() + m[1][1:], DIM, 12, w=w)[2]
                    if self.tr.c:
                        self.y = self.text(x, self.y + 4, "Взял другое? Нажми что, и дальше посчитаю от этого:", DIM, 12, w=w)[2] + 3; i = self.sel
                        self.buttons(x, tuple(((("✓ " if m[0] == k else "") + tv.WORDS[k].capitalize()), lambda k=k: self.set_attr(key, i, k)) for k in gear.ATTR)); self.y += 24
            self.card(info)
        def side(): self.cam = tv.fit(self.side[0], self.box[2] - self.box[0], self.box[3] - self.box[1], .008 * self.k, .13 * self.k); self.paint()
        def now(x, w):
            near, far = step[0][1], step[-1][1]; when = f"{near} ур." if near == far else f"{near}–{far} ур."; T = self.took(); done = far < lvl if T is None else all(q[0] in T for q in step); on = near <= lvl <= far if T is None else not done and (self.page is None or p == next((i for i, q in enumerate(s) if any(n[0] not in T for n in q)), -1))
            self.text(x + w, self.y + 1, f"шаг {p + 1} из {len(s)} · {when}", OK if on else DIM, 12, anchor="ne")
            self.y = self.text(x, self.y, "Бери сейчас" if on else "Уже взято" if done else "Дальше", GOLD, 12, True)[2] + 1
            mk = {i: v[0] for i, v in self.marks.items()}; small = tv.names(step, mk); st = step[-1][2]
            if small and tv.big(step[-1][0]): self.y = self.text(x, self.y, small, TXT, 12.5, w=w)[2] + 1
            self.y = self.text(x, self.y, (last[3] if tv.big(step[-1][0]) else small) + (f" · набор {st}" if st else ""), self.acc, 15, True, w)[2]
            if last[4] and tv.big(step[-1][0]): self.y = self.text(x, self.y, last[4], DIM, 12, w=w)[2]
            why_ = {}; left = [q[0] for q in step if T is None or q[0] not in T]
            for q in step:
                if q[0] in self.marks: k, t = self.marks[q[0]]; e = why_.setdefault(k, [[], t]); e[0].append(str(left.index(q[0]) + 1)) if on and q[0] in left else None
            if why_: self.y += 4
            for k, (ns, t) in why_.items():                      # какой узел чем взять и зачем: номера те же, что на древе
                y = self.y; self.pic(x, y + 1, "box", 15, 15, tv.ATTR[k][1], 7); self.text(x + 7.5, y + 8, tv.ATTR[k][0], tv.BACK, 11, True, anchor="center")
                self.y = self.text(x + 22, y, f"В «+5 к характеристике»{' №' + ', '.join(ns) if ns else ''} бери {gear.ACC[k]}: {t}", TXT, 12.5, w=w - 22)[2] + 3
            no = gear.idle(last, g)
            if no: self.y = self.text(x, self.y + 2, no, RED, 12, w=w)[2]
            if self.side: y = self.y + 2; self.y = self.text(x, y, self.side[1] + " (зелёный)", OK, 12, w=w)[2]; self.zone(x - 6, y, x + w + 6, self.y, side)
        if not self.sel: self.card(now)
        def key_(x, w):
            for t, col, o in (("взято", self.acc, 0), ("сейчас, по номерам", GOLD, 66), ("потом", tv.mix(self.acc, tv.BACK, .45), 214)): self.pic(x + o, self.y + 4, "ring" if t == "потом" else "box", 10, 10, col, 5); self.text(x + o + 15, self.y, t, DIM, 11.5)
            self.y += 14
        def dots(x, w):
            if self.look == "asc" or not self.marks: return
            self.y += 4; o = 0
            for k, (_, col) in tv.ATTR.items(): self.pic(x + o, self.y + 4, "box", 10, 10, col, 5); self.text(x + o + 15, self.y, "+5 " + tv.WORDS[k], DIM, 11.5); o += 78 + 14 * (k == "dex")
            self.y += 14
        def legend(x, w): key_(x, w); dots(x, w); self.y = self.text(x, self.y + 4, " ".join(filter(None, ("Взятые узлы посчитаны по уровню." if self.took() is None else "Взятые узлы помощник видит сам, по журналу игры.", "Тяни мышью, приближай колесом.", PART_TREE.get(key)))), DIM, 11.5, w=w)[2]
        if n > 1: self.card(legend)
        else: legend(P + 4, W - 2 * P - 8); self.y += 8

    def find(self, key):
        def body(x, w):
            self.y = self.text(x, self.y, "Нажми здесь, потом Ctrl+V в поиске у торговца или в сундуке", DIM, 12, w=w)[2] + 5
            for n, (t, q) in enumerate(extra.own(key) + SEARCH):
                y = self.y; self.text(x, y, t, self.acc if n < len(extra.own(key)) else TXT, 13, True); self.text(x + w, y + 1, "копировать", DIM, 11.5, anchor="ne")
                self.y = self.text(x, y + 18, q, DIM, 11.5, w=w)[2]; self.zone(x - 6, y - 2, x + w + 6, self.y + 2, lambda q=q, t=t: self.copy(q, f"Скопировано: {t}")); self.y += 7
            self.y -= 5
        self.card(body)

    def mine_slot(self, s):
        """Что надето под строку рынка: (вещь, подходит ли) или None, если не записано."""
        g = self.tr.c.get("gear", {}) if self.tr.c else {}; l = [i for n, i in g.items() if n.rstrip(" 12") == s["name"] or i["cat"] == s["name"]]
        if not l: return None
        if s["cat"].startswith("weapon"): return l[0], self.tr.c["lvl"] - l[0]["req"].get("lvl", 1) < 8
        ok = lambda i: all((sum(i["st"].get(q, 0) for q in gear.ELEM) if k == "res" else i["st"].get(k, 0)) >= v for k, v in s["must"].items() if k in ("life", "res", "speed"))
        i = min(l, key=lambda i: (ok(i), i["req"].get("lvl", 1))); return i, ok(i)

    # --- рынок: открывает поиск на официальном сайте, покупает игрок
    def offers(self, key):
        """Строки рынка: [(фильтр, надетое, пора ли менять)], сначала то, что менять нужнее."""
        c = self.tr.c; lvl = max(1, c["lvl"]) if c else 1; g = c.get("gear", {}) if c else {}; was = (c or {}).get("mk", {}); lack, cap = [], {}
        if len(gear.worn(g)) > 3:                              # по паре вещей судить рано
            t, n = gear.total(g, c["done"], self.pen(c)), gear.need(lvl); lack = [k for k in sorted(gear.ELEM, key=lambda k: t.get(k, 0)) if t.get(k, 0) < n]
            have, free = gear.attrs(g, b_cls(key), key, lvl); cap = {k: int(v + free * 5) for k, v in have.items()}
        out = []
        for n, s in enumerate(market.slots(key, lvl)):
            m = self.mine_slot(s); old = was.get(s["name"]); new = not m[1] if m else old is None or lvl - old >= 8
            f = market.refine(s, self.cfg.get("strict", 1), m and m[0]["st"], bool(m and m[1]), lack, cap); own = self.own().get(f"{key}:{s['name']}")
            if own and own.get("q"): f["q"] = market.mine(own, lvl, self.cfg.get("budget", 5), self.sell()); f["own"] = True      # правил сам: живёт, пока не сбросит
            elif own and abs(own["lvl"] - lvl) < 6: f = market.tune(f, own["v"]); f["own"] = True      # свой фильтр живёт, пока уровень почти тот же
            rank = 0 if bad_weapon(key, g, s) else 1 if m and not m[1] else 2 if not m and g else 3
            out.append((not new, rank, n, f, m, old))
        return [(f, m, not q, old) for q, _, _, f, m, old in sorted(out, key=lambda q: q[:3])]

    def own(self): return (self.tr.c or self.cfg).setdefault("mkf", {})

    def set_own(self, key, s, q):
        """Свой поиск для этой вещи. Его же возьмёт и помощник, когда сам ищет улучшения."""
        p = (((q["query"].get("filters") or {}).get("trade_filters") or {}).get("filters") or {}).get("price"); cap = market.price(self.cfg.get("budget", 5), self.sell())
        self.own()[f"{key}:{s['name']}"] = {"paid": wishes.sell(q) != self.sell(), "lvl": max(1, self.tr.c["lvl"]) if self.tr.c else 1, "q": q, "cap": (p or {}) == cap}
        who = self.tr.s.get("current") or ""; self.upf.drop(s["name"], who); self.upnews = [f for f in self.upnews if f.get("search") != s["name"]]; self.redo = (s["name"], time.time() + 25)
        self.hunt(key, s["name"], q); self.keep()

    # «Рынок»: что продают по этим условиям прямо сейчас
    def hunt(self, key, name, q, wait=2):
        """Поставить поиск: начнётся, когда игрок закончит нажимать. Прежний ответ для других условий уже не нужен."""
        self.seek[f"{key}:{name}"] = dict(kind="trade", paid=True, host="ru", league=self.cfg.get("league", market.LEAGUES[0][0]), sid=None, name=name, url=None, query=q, after=time.time() + wait, last=0, err="", hist=[])

    def seeking(self, now):
        new = False
        for e in list(self.seek.values()):
            if e.get("busy") and e["err"] in pricewatch.SOON and e["last"] and now > e["last"] + pricewatch.EVERY: e["busy"] = False      # нет связи или сайт просил подождать
            if not e.get("busy") and now >= e["after"]: e["busy"] = True; e["last"] = 0; threading.Thread(target=self.watch.check, args=(e,), daemon=True).start()
            if e["last"] and e.get("shown") != e["last"]: e["shown"] = e["last"]; new = True
        return new and self.tab == "market"

    def lots(self, x, w, e, top=5):
        """Найденные вещи: подходящие и похожие."""
        got, near = e.get("got"), e.get("near")
        if got is None and not e.get("last"): self.y = self.text(x, self.y + 4, "Ищу на аукционе по этим условиям…", GOLD, 12.5, w=w)[2] + 2; return
        if e.get("err") and not got and not near: self.y = self.text(x, self.y + 4, e["err"][:1].upper() + e["err"][1:] + ("" if e["err"] in pricewatch.SOON else ". Убавь числа или убери условие"), DIM, 12.5, w=w)[2] + 2; return
        two = w > 640 and got and near; X, F, y0, low = x, w, self.y, 0; w = w / 2 - 10 if two else w
        for t, L, url, col in (("Подходят" + (f" · продают {e['total']}" if e.get("total") else ""), got, e.get("url"), OK), ("Похожие: чуть слабее или без одного-двух свойств", near, e.get("nurl"), GOLD)):
            if not L: continue
            self.y = self.text(x, self.y + 5, t, col, 12.5, True, w)[2] + 3
            for r in L[:top]:
                y = self.y; i = self.text(x + w, y, self.cost(r, e["league"]), GOLD, 12.5, True, anchor="ne")[0]; l = self.cv.bbox(i)[0] / self.k
                self.y = self.text(x, y, r["name"] + (" · прежняя находка" if r["id"] and r["id"] == e.get("src") else ""), TXT, 12.5, True, l - x - 8)[2]
                if r["say"]: self.y = self.text(x, self.y, cut(r["say"], 150), DIM, 11.5, w=w)[2]
                if r["bad"]: self.y = self.text(x, self.y, "не хватает: " + ", ".join(r["bad"][:3]), RED, 11.5, w=w)[2]
                if url: self.zone(x - 4, y - 2, x + w + 4, self.y + 1, lambda url=url: webbrowser.open(url), "Открыть на сайте")
                self.y += 5
            low = max(low, self.y)
            if two: x, self.y = X + F / 2 + 10, y0
        self.y = max(low, self.y)

    def keep(self): self.save() if self.tr.c else self.save_cfg(); self.draw()

    def market(self, key):
        c = self.tr.c; lvl = max(1, c["lvl"]) if c else 1; cap = self.cfg.get("budget", 5); lg = self.cfg.get("league", market.LEAGUES[0][0]); strict, sale = self.cfg.get("strict", 1), self.cfg.get("sale", "securable"); sell = self.sell()
        names = dict(market.LEAGUES)
        def put(k, v):
            if self.cfg.get(k, {"budget": cap, "strict": strict, "sale": sale, "league": lg}[k]) == v: return
            self.cfg[k] = v
            if k == "league": self.pc.res.clear(); self.pcard = None; self.pfnext = 0; self.cfg["ftime"] = 0; self.watch.kick()      # цены другой лиги
            self.save_cfg(); self.anew()
        def setup(x, w):
            y = self.y; self.text(x + w, y + 2, "свернуть" if self.mset else "настроить", self.acc, 12, anchor="ne"); self.y = self.text(x, y, plan(key)["name"], TXT, 14, True, w - 80)[2] + 1
            line = " · ".join((f"до {lvl} ур.", (f"цена до {cap} {CUR[sell or 'exalted']}" if cap else "любая цена") + (f", только за {dict(exalted='возвышения', divine='божественные', chaos='хаос')[sell]}" if sell else ""), dict(market.STRICT)[strict], names.get(lg, lg)))
            self.y = self.text(x, self.y, line, DIM, 12, w=w)[2]; self.zone(x - 6, y - 6, x + w + 12, self.y + 6, lambda: (setattr(self, "mset", not self.mset), self.draw()))
            self.y += 8; self.curs(x, w); self.low(x, w, sell, cap); self.y += 6
            if not self.mset: self.y -= 4; return
            for t, k, l, v in ((f"Цена не выше, в {dict(divine='божественных', chaos='сферах хаоса').get(sell, 'сферах возвышения')}", "budget", [(str(b) if b else "любая", b) for b in market.BUDGET], cap), ("Строгость: мало вещей — ставь мягче, много хлама — строже", "strict", [(n, q) for q, n in market.STRICT], strict),
                               ("Покупка: только мгновенный выкуп или ещё и обмен при встрече", "sale", [(n, q) for q, n in market.SALE], sale), ("Лига", "league", [(n.replace(" 1.0", "").replace(" лига", ""), q) for q, n in market.LEAGUES], lg)):
                self.y = self.text(x, self.y, t, DIM, 12, w=w)[2] + 2; self.chips([(n, q == v, self.acc if q == v else TXT, lambda k=k, q=q: put(k, q)) for n, q in l], x - 4, w + 8, 26, 12.5); self.y += 6
            self.y -= 6
        self.card(setup)
        if not (c and c.get("gear")):
            def ask(x, w): self.y = self.text(x, self.y, "Запиши надетые вещи — поиск станет точнее: под твои сопротивления, характеристики и урон  ›", GOLD, 12.5, w=w)[2]
            if c: self.card(ask, lambda: self.show("gear", None))
        url = lambda s: market.link(s, lvl, cap, lg, sale, sell)
        def go(s):
            webbrowser.open(url(s))
            if c: c.setdefault("mk", {})[s["name"]] = lvl; self.save()
            self.draw()
        self.finds(); rows = self.offers(key); part = [[r for r in rows if r[2]], [r for r in rows if not r[2]]]
        def lst(x, w, l, title):
            self.y = self.text(x, self.y, title, TXT, 14, True)[2] + 5
            for s, have, new, old in l:
                y = self.y; n = s["name"]; on = self.mopen == n
                self.pic(x, y + 4, "star" if new else "check", 13, 13, GOLD if new else DIM); self.text(x + 22, y, n, TXT if new else DIM, 13.5, True)
                k, left, _ = self.text(x + w, y + 1, "свернуть" if on else "изменить" + (" •" if s.get("own") else ""), self.acc, 12, anchor="ne"); left = self.cv.bbox(k)[0] / self.k; hit = (left - 10, y - 5, x + w + 12, y + 20)
                self.y = y + 18
                if new or on: self.y = self.text(x + 22, self.y, ", ".join(r[1] + (f" {r[5]}" if r[3] is not None else "") for r in wishes.rows(s["q"]) if r[0] != ("req", "lvl")) or "любая по уровню" if s.get("q") else market.note(s), DIM, 12, w=w - 22)[2]
                if have and (new or on): self.y = self.text(x + 22, self.y, "на тебе: " + (cut(gear.brief(have[0]), wide(80)) or "без нужных свойств"), RED if new else OK, 12, w=w - 22)[2]
                elif old and new: self.y = self.text(x + 22, self.y, f"смотрел на {old} ур.", DIM, 12)[2]
                self.zone(x - 6, y - 2, x + w + 6, self.y + 2, lambda s=s: go(s)); self.zone(*hit, lambda n=n, on=on: (setattr(self, "mopen", None if on else n), self.draw()))
                if new or on:
                    i = self.text(left - 14, y + 1, "следить", self.acc, 12, anchor="ne")[0]; sl = self.cv.bbox(i)[0] / self.k
                    self.zone(sl - 6, y - 5, left - 8, y + 18, lambda s=s: self.track(pricewatch.offer(url(s)), s["name"]), "Следить за ценой этого поиска")
                if on:
                    b = [("Открыть сайт", lambda s=s: go(s)), ("Ссылка", lambda s=s: self.copy(url(s), "Ссылка скопирована"))]
                    if s.get("own"): b.append(("Сбросить", lambda n=n: (self.own().pop(f"{key}:{n}", None), self.seek.pop(f"{key}:{n}", None), self.keep())))
                    q = pricewatch.offer(url(s))["query"]; e = self.seek.get(f"{key}:{n}")
                    self.tuner(x, w, q, lambda z, s=s: self.set_own(key, s, z), cap, b, None if e else lambda: (self.hunt(key, n, q, 0), self.draw()), e and (lambda x, w: self.lots(x, w, e)))
                self.y += 7
            self.y -= 5
        for l, t in zip(part, ("Пора обновить", "Пока хватает")):
            if self.cols > 1:                                          # широкое окно: открытая вещь во всю ширину, остальные столбцами
                for r in [r for r in l if r[0]["name"] == self.mopen]: self.card(lambda x, w, r=r: lst(x, w, [r], t), full=True)
                l = [r for r in l if r[0]["name"] != self.mopen]
            m = -(-len(l) // self.cols) or 1; self.row = None                  # столбцы заново: список читается слева направо
            for i in range(0, len(l), m): self.card(lambda x, w, i=i, l=l, t=t, m=m: lst(x, w, l[i:i + m], t if not i else "Ещё"))
        def tip(x, w): self.y = self.text(x, self.y, "«изменить» — поменять, убрать или добавить свойства. Нажми на вещь — откроется сайт торговли с готовым фильтром. Войди там в свой аккаунт. Покупаешь ты сам.", DIM, 12, w=w)[2]
        self.card(tip)

    # --- разбор смертей: со второй в одной зоне
    def grave(self, c, short=False):
        """Карточка «Почему умираешь». True, если показана."""
        zid = self.tr.zone or ""; town = "town" in zid.lower(); e = why.run_of(c); zid = c.get("last") if town and zid.lower() != "g_endgame_town" else zid
        n = e["d"] if e else c.get("dz", {}).get(zid, 0); last = next((d for d in reversed(c.get("dl", ())) if d["z"] == zid), None)
        if n < 2 or not e and zid not in ZONE or self.cfg.get("calm", {}).get(zid) == n or town and not (last and last is c["dl"][-1]): return False
        z = ZONE.get(zid); k = self.key(); act = 7 if e else gear.stage(act_of(zid), z[3]); R, full = why.reasons(c, z, k, b_cls(k) if k else None, act); boss = z and advice(z); small = self.cfg["compact"]
        def body(x, w):
            y = self.y; self.y = self.text(x, y, f"Почему умираешь: смертей {'на этой карте' if e else 'в зоне «' + z[1] + '»' if town else 'здесь'} {n}", GOLD, 12.5 if small else 14, True, w)[2] + 2
            for _, t, do in R[:1 if small else 3]:
                y = self.y; self.text(x, y, "•", RED, 13); self.y = self.text(x + 12, y, t, TXT, 12.5, True, w - 12)[2]
                if not small: self.y = self.text(x + 12, self.y, do, DIM, 12, w=w - 12)[2] + 3
            if not R and full: self.y = self.text(x, self.y, "Вещи и уровень в порядке, так что дело в уклонении: " + ("смотри советы про босса ниже." if boss and not town else "не стой на месте и не трать кувырок зря."), TXT, 12.5, w=w)[2] + 2
            if small: return
            if not full: self.y = self.text(x, self.y + 1, "Запиши надетые вещи — тогда скажу точнее, хватает ли здоровья и сопротивлений.", GOLD, 12, w=w)[2] + 2
            b = [] if full else [("Записать вещи", lambda: self.show("gear", None))]
            self.y += 5; self.buttons(x, b + [("Понятно", lambda: (self.cfg.setdefault("calm", {}).update({zid: n}), self.save_cfg(), self.draw()))]); self.y += 24
        if small and not R: return False
        self.card(body); return True

    # --- карты и забег
    def maps(self, c):
        M = c.get("maps", []) if c else []
        if M:
            k, t = why.ready(c); run = why.run_of(c)
            def book(x, w):
                done = why.ended(c); y = self.y; self.text(x + w, y + 2, f"всего {len(done)}", DIM, 12, anchor="ne"); self.y = self.text(x, y, "Журнал карт", TXT, 14, True)[2] + 2
                self.y = self.text(x, self.y, t, {"up": OK, "down": RED}.get(k, GOLD), 12.5, w=w)[2] + 6
                for e in M[::-1][:8]:
                    on = e is run; y = self.y; good = why.ok(e); i, left, _ = self.text(x + w, y + 1, ("сейчас · " if on else "") + (f"смертей {e['d']} · " if e["d"] else "") + f"{e['sec'] // 60}:{e['sec'] % 60:02d}", RED if e["d"] else DIM, 12, anchor="ne"); left = self.cv.bbox(i)[0] / self.k
                    self.mark(x, "ring" if on else "check" if good else "star", self.acc if on else OK if good else RED, f"{e['n'] or 'Карта'}, ступень {why.tier(e)}", TXT, 12.5, False, left - x - 8, None if on else lambda e=e, good=good: self.act(e.update, ok=not good)); self.y += 4
                T = [e["sec"] for e in done if why.ok(e)]
                if T: self.y = self.text(x, self.y + 1, f"В среднем {sum(T) // len(T) // 60} мин на карту, смертей всего {sum(e['d'] for e in M)}", DIM, 12, w=w)[2]
                self.y = self.text(x, self.y + 1, "Победу над боссом журнал игры не пишет. Галочка ставится, если ты ушёл с карты живым и пробыл на ней от 2 минут. Ошибся — нажми на карту.", DIM, 11.5, w=w)[2]
            self.card(book)
        lv = self.tr.zone_lvl if c else 0; tier = lv - 64 if (self.tr.zone or "").startswith("Map") and lv > 64 else 0
        for n, (title, steps) in enumerate(MAPS):
            def body(x, w):
                self.y = self.text(x, self.y, title, TXT, 14, True)[2] + 3
                for i, t in enumerate(steps):
                    k = f"map{n}:{i}"; on = bool(c) and k in c["steps"]
                    self.mark(x, "check" if on else "ring", DIM if on else self.acc, t, DIM if on else TXT, 12.5, False, w, (lambda k=k: self.act(self.tr.toggle, step=k)) if c else None); self.y += 3
                self.y -= 3
            self.card(body)
        def tiers(x, w):
            self.y = self.text(x, self.y, "Что нужно по ступеням" + (f" · сейчас {tier}" if tier else ""), TXT, 14, True)[2] + 3
            for a, b, col, name, need in TIERS:
                on = a <= tier <= b; y = self.y; self.text(x, y, name, col, 12.5, True); self.y = self.text(x + 112, y, need, TXT if on or not tier else DIM, 12.5, w=w - 112)[2] + 4
            self.y -= 4
        self.card(tiers)

    def run(self, c):
        if not c: return self.route(c)
        old = [(n, q) for n, q in self.tr.s["chars"].items() if q is not c and sum(q["time"].values()) > 60]
        pn, prev = old[-1] if old else (None, None); T = lambda q, a: q["time"].get(str(a), 0)
        def head(x, w):
            h = w / 3; y = self.y; t = sum(c["time"].values()); l0, t0 = (1, 0) if c.get("full") and not c.get("est") else min(((int(l), s) for l, s in c.get("lv", {}).items()), default=(c["lvl"], t))      # считаем с уровня, который видели сами
            for q, (v, n) in enumerate(((hms(t), "в игре"), (str(c["deaths"]), many(c["deaths"], "смерть", "смерти", "смертей")), (f"{(c['lvl'] - l0) / (t - t0) * 3600:.1f}" if t - t0 > 600 else "—", "уровней в час"))):
                _, _, e = self.text(x + q * h, y, v, TXT, 19, True); _, _, e = self.text(x + q * h, e, n, DIM, 12)
            self.y = e
        self.card(head)
        def acts(x, w):
            y = self.y; self.text(x, y, "Время по актам", TXT, 14, True); self.y = y + 24
            if prev: self.text(x + w, y + 2, cut(pn, 14), DIM, 12, anchor="ne")
            m = max([T(q, a) for q in (c, prev) if q for a in range(1, 8)] + [1]); far = act_of(self.tr.zone or "") or c["act"]
            for a in range(1, 8):
                t, p = T(c, a), T(prev, a) if prev else 0
                if a == 7 and not (t or p): continue
                y = self.y; self.text(x, y, f"Акт {a}" if a < 7 else "Карты", TXT if t else DIM, 12.5); self.text(x + 108, y, hms(t) if t else "—", TXT if t else DIM, 12.5, a == far, anchor="ne")
                self.bar(x + 118, y + 4, w - 118 - (62 if prev else 0), t / m, self.acc, 5)
                if prev:
                    self.bar(x + 118, y + 11, w - 180, p / m, DIM, 3)
                    if p: self.text(x + w, y, hms(p), (OK if t < p else RED) if t and a < far else DIM, 12.5, anchor="ne")
                self.y += 21
            self.y -= 4
        self.card(acts)
        sums = {}
        for z, n in c.get("dz", {}).items(): z = ZONE[z][1] if z in ZONE else "Карты" if z.startswith("Map") else "Вне кампании"; sums[z] = sums.get(z, 0) + n
        dz = sorted(sums.items(), key=lambda q: -q[1])[:5]
        def dead(x, w):
            self.y = self.text(x, self.y, "Где умираешь чаще", TXT, 14, True)[2] + 3
            for z, n in dz: y = self.y; self.text(x + w, y, str(n), RED, 12.5, True, anchor="ne"); self.y = self.text(x, y, z, TXT, 12.5, w=w - 30)[2] + 2
            if not dz: self.y = self.text(x, self.y, "Зоны этих смертей не записаны" if c["deaths"] else "Пока нигде", DIM, 12.5)[2]
        self.card(dead)
        if not prev: 
            def tip(x, w): self.y = self.text(x, self.y, "Когда начнёшь играть вторым персонажем, рядом появится время первого — для сравнения", DIM, 12, w=w)[2]
            self.card(tip)

    def bonus_act(self): return self.bact or (max(1, min(6, self.tr.c["act"])) if self.tr.c else 1)

    def bonuses(self, c):
        if not c: return self.route(c)
        act = self.bonus_act()
        def pick(a): self.bact = a; self.draw()
        def col(a):
            miss = any(v[0] == a and b not in c["done"] for b, v in BONUS.items())
            return (RED if a < c["act"] else GOLD) if miss else OK
        self.chips([(f"Акт {a}", a == act, col(a), lambda a=a: pick(a)) for a in range(1, 7)], P, W - 2 * P); self.y += 6
        def lst(x, w):
            for n, b in enumerate(b for b in BONUS if BONUS[b][0] == act):
                if n: self.y += 6
                self.bonus(x, w, b, f" · {ZONE[BONUS[b][4][0]][1]}")
        self.card(lst)
        n = sum(2 for b in c["done"] if BONUS[b][1] == "points"); sp = sum({"sp1": 30, "sp2": 30, "sp3": 40}.get(b, 0) for b in c["done"])
        def total(x, w):
            h = w / 2 - 8; y = self.y
            for q, (t, v, m) in enumerate((("Очки пассивок", n, 24), ("Дух", sp, 100))):
                o = x + q * (h + 16); self.text(o, y, t, DIM, 12.5); _, _, e = self.text(o + h, y, f"{v} из {m}", TXT, 12.5, True, anchor="ne"); self.bar(o, e + 3, h, v / m, GOLD)
            self.y = e + 7
        self.card(total)

    def footer(self, c):
        y = self.y
        here = self.view or self.stage is not None or self.bact or self.page is not None; o = P + 2
        def back(): self.bact = None; self.show(view=None)
        unit = {"route": "зона", "bonus": "акт", "gems": "этап", "tree": "шаг"}.get(self.tab) if not self.cfg["compact"] and (self.tr.c if self.tab in ("route", "bonus") else self.hero() and not self.pick) else None
        if self.toast:
            if self.undo: self.text(W - P - 2, y + 13, "вернуть", self.acc, 13, True, anchor="e"); self.zone(W - P - 80, y, W, y + 28, self.undo)
            self.text(o, y + 13, cut(self.toast, wide(40 if self.undo else 54)), OK, 12.5, anchor="w"); self.y += 34; return
        if unit:
            for x, t, f in ((P, "‹", lambda: self.go(-1)), (P + 76, "›", lambda: self.go(1))): self.pic(x, y, "plate", 34, 26, CARD, 4); self.text(x + 17, y + 11, t, TXT, 18, anchor="center"); self.zone(x, y, x + 34, y + 26, f, ("Назад: " if t == "‹" else "Вперёд: ") + {"зона": "зона", "акт": "акт", "этап": "этап сборки", "шаг": "шаг по древу"}.get(unit, unit))
            self.text(P + 55, y + 13, unit, DIM, 12, anchor="center"); o = P + 122
            if here: self.text(o, y + 13, "к текущему", self.acc, 12.5, True, anchor="w"); self.zone(o - 6, y, o + 90, y + 26, back)
        self.clock = self.text(W - P - 2, y + 13, self.time_text(), DIM, 11.5, anchor="e")[0]
        self.y += 34


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]: sys.exit()                                  # проверка новой версии после обновления: всё ли загружается
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    game = subprocess.Popen(sys.argv[1:]) if len(sys.argv) > 1 else None         # Steam передаёт сюда команду запуска игры
    mx = alone()
    if mx:
        a = App(); a.mx = mx; a.upt = time.time() + 3; a.game = game
        if a.cfg["prices"]: threading.Thread(target=a.prices.start, daemon=True).start()
        a.watch.start(); a.pc.warm(); a.r.mainloop()
    elif game: game.wait()                                                       # помощник уже открыт, остаётся дождаться игры
