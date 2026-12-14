"""Помощник по кампании PoE 2: окно поверх игры. Читает только лог, в игру ничего не шлёт."""
import re, ctypes, glob, json, os, queue, subprocess, sys, threading, time, tkinter as tk, traceback, webbrowser
from ctypes import wintypes
from route import ZONES, BONUS
from PIL import Image, ImageDraw, ImageTk
from build import BUILDS, FEEL, FILE, LIB, PART_TREE, TREE_SRC, base, cls_of as b_cls, key_of, keys, num, plan
from bosses import DMG, advice
import coach, extra, filters, follow, fresh, gear, market, novice, suggest, treeview as tv, why
from extra import SEARCH, MAPS, TIERS
from tracker import Tracker, Log, ZONE, ORDER, TEMP, act_of

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data"); os.makedirs(DATA, exist_ok=True)
CFG = os.path.join(DATA, "window.json"); INI = os.path.join(filters.GAME, "poe2_production_Config.ini")
STEAM = f'"{os.path.join(os.path.dirname(sys.executable), "pythonw.exe")}" -X utf8 "{os.path.abspath(__file__)}" %command%'      # параметр запуска для Steam
u32 = ctypes.WinDLL("user32", use_last_error=True)
BG, CARD, CHIP, TXT, DIM = "#14161b", "#1f222a", "#2b2f39", "#eceef2", "#959ca9"
GOLD, RED, OK = "#eabf5a", "#f0776b", "#86cc8f"
W, P = 384, 12                             # ширина окна и поля, до масштаба экрана; ширину меняет игрок, см. App.widen
CLASSES = list(BUILDS)
# разделы: (название, [(подраздел, экран)]); второй ряд кнопок есть только там, где экранов несколько
TABS = [("Путь", [("Сейчас", "route"), ("Бонусы", "bonus")]), ("Умения", [("Камни", "gems"), ("Тактика", "how"), ("Сборки", "builds")]), ("Древо", [("", "tree")]),
        ("Вещи", [("Мои", "gear"), ("Рынок", "market"), ("У торговца", "find")]), ("Ещё", [("Словарь", "words"), ("Карты", "maps"), ("Забег", "run"), ("Настройки", "set")])]
KEYS = [("Ctrl+F7", "скрыть или показать окно"), ("Ctrl+F8", "клики сквозь окно в игру"), ("Ctrl+F9", "маленькое или полное окно"), ("Ctrl+F10", "шаг готов; если скопирована вещь — записать её как надетую")]
load = lambda f: json.load(open(os.path.join(HERE, f), encoding="utf8"))
TREE, BASES = load("passives.json"), load("bases_ru.json")
_now = {n[3]: n[4] for n in tv.NODES.values() if n[2] in ("n", "k")}             # после патча: новые описания, пропавшие узлы убираем
for _t in TREE.values(): _t["nodes"] = [[*q[:3], _now[q[2]], *q[4:]] for q in _t["nodes"] if q[2] in _now]
hms = lambda s: f"{int(s)//3600}:{int(s)//60%60:02d}:{int(s)%60:02d}"
wide = lambda n: int(n * W / 384)          # сколько знаков войдёт при нынешней ширине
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
        self.cfg = {"x": 40, "y": 160, "alpha": 0.95, "compact": False, "prices": True, "zoom": 1, "width": 384, "small": 384, "height": 0, "auto": True, "fresh": True, "news": [], "novice": True, "known": [], "met": False, "look": {"town": False, "field": True}}; self.prices = Prices();
        try: self.cfg.update(json.load(open(CFG, encoding="utf8")))
        except (OSError, ValueError): pass
        self.view, self.tab, self.through, self.q = None, "route", False, queue.Queue()
        r = self.r = tk.Tk(); r.title("PoE2 Помощник"); r.configure(bg=BG)
        r.overrideredirect(True); r.attributes("-topmost", True); r.attributes("-alpha", self.cfg["alpha"])
        G = u32.GetSystemMetrics; x = max(G(76), min(self.cfg["x"], G(76) + G(78) - 100)); y = max(G(77), min(self.cfg["y"], G(77) + G(79) - 100))      # 76, 77: экран бывает и слева от главного
        r.geometry(f"+{x}+{y}")
        global W; W = self.cfg["small" if self.cfg["compact"] else "width"]; self.game, self.seen, self.ini, self.lit = None, 0, (0, {}), None; self.h = 0; self.base = 1; self.k = self.cfg["zoom"]; self.pull = None; self.mset, self.mopen, self.fhelp, self.bopen = False, None, False, None; self.help, self.word, self.part = False, None, 0; self.view_h = self.head = self.foot = self.off = self.extra = 0; self.cut = (0, 0); self.undo, self.more, self.recent, self.full = None, False, {}, 0; self.imgs, self.hits, self.stage, self.bact, self.pick = {}, [], None, None, False; self.page, self.toast = None, None; self.look, self.cam, self.sel, self.box, self.tj = "near", None, None, None, None; self.side = None; self.taken = []; self.way = 0; r.report_callback_exception = self.oops
        try: self.files = json.load(open(os.path.join(os.path.dirname(CFG), "builds.json"), encoding="utf8"))
        except (OSError, ValueError): self.files = {}
        self.skip, self.found, self.flvl, self.fnext = {}, set(), None, 0; self.inbox, self.upt, self.busy, self.stale, self.mx, self.born = queue.Queue(), None, False, False, None, time.time(); self.hand, self.ran, self.told = False, False, None      # нажали «Обновить»; чем это кончилось: (текст, цвет)
        self.item, self.rec, self.seq = None, None, u32.GetClipboardSequenceNumber()      # что скопировано до запуска, не трогаем
        self.cv = tk.Canvas(r, bg=BG, highlightthickness=0, width=self.px(W), height=10); self.cv.pack()
        self.cv.bind("<Button-1>", self.down); self.cv.bind("<B1-Motion>", self.move); self.cv.bind("<ButtonRelease-1>", self.up)
        self.cv.bind("<Motion>", lambda e: self.cv.config(cursor={"size": "size_nw_se", "low": "size_ns", None: "hand2" if self.hit(e) else ""}.get(self.edge(self.at(e)), "size_we"))); self.cv.bind("<Button-3>", self.menu); self.cv.bind("<MouseWheel>", self.wheel)
        r.update_idletasks(); self.style(); self.adapt()
        ctypes.windll.dwmapi.DwmSetWindowAttribute(self.h, 33, ctypes.byref(ctypes.c_int(2)), 4)   # скруглённые углы Windows 11
        threading.Thread(target=self.hotkeys, daemon=True).start()
        self.last = time.time(); self.saved = 0; self.tr.backfill(self.log.find()); self.retire(); follow.sync(); self.follow(not os.path.exists(os.path.join(os.path.dirname(CFG), "builds.json"))); self.draw(); self.loop()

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
        with open(CFG + ".tmp", "w", encoding="utf8") as f: json.dump(self.cfg, f)
        os.replace(CFG + ".tmp", CFG)                          # выключили компьютер посреди записи — старые настройки целы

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
            if self.lit and filters.auto(self.lit): changed = True
        changed = self.clip(now) or self.renew(now, live) or changed
        if self.tr.asks and not self.letters(): self.tr.asks = []; changed = True                              # письмо устарело
        if not self.pull: changed = self.adapt() or changed        # сменилось разрешение, масштаб или экран
        if changed or now - self.saved > 20: self.save(); self.saved = now
        if changed: self.draw()
        elif self.clock: self.cv.itemconfig(self.clock, text=self.time_text())

    # --- вещи: игра кладёт текст предмета в буфер, когда игрок сам жмёт Ctrl+C
    def clip(self, now):
        if self.item and now - self.item[2] > 45: self.item = None; return True
        n = u32.GetClipboardSequenceNumber()
        if n == self.seq: return False
        if not u32.IsClipboardFormatAvailable(13): self.seq = n; return False
        try: t = self.r.clipboard_get()
        except tk.TclError: return False                      # буфер занят другой программой, попробуем через полсекунды
        self.seq = n; return self.take(t, now)

    def gear(self): return self.tr.c.setdefault("gear", {}) if self.tr.c else {}

    def take(self, t, now):
        it = gear.parse(t)
        if not it or not self.tr.c: return False
        s = gear.slot(self.gear(), it, self.rec or ())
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

    def save(self): self.tr.s["log"] = self.log.mark(); self.tr.save()

    def time_text(self):
        c = self.tr.c
        if not c: return ""
        a = str(act_of(self.tr.zone or "") or c["act"])
        return f"{hms(c['time'].get(a, 0))} / {hms(sum(c['time'].values()))}"

    # --- мышь: короткое нажатие — кнопка, протягивание — перенос окна
    def at(self, e): e.y = int(self.cv.canvasy(e.y)); return e
    def hit(self, e):
        """Кнопка под мышью. Шапка и подвал стоят на месте, прокручивается только середина."""
        v = e.y - self.off; a, b = self.cut
        if v < self.head: l, y = self.hits[:a], v
        elif v >= self.view_h - self.foot: l, y = self.hits[b:], v + self.px(self.y + 2) - self.view_h
        else: l, y = self.hits[a:b], e.y
        return next((f for x0, y0, x1, y1, f in reversed(l) if x0 <= e.x <= x1 and y0 <= y <= y1), None)
    def down(self, e): self.d = (e.x_root, e.y_root, self.r.winfo_x(), self.r.winfo_y()); self.moved = False; self.pull = self.edge(self.at(e)); self.grab = self.cam if self.on_map(e) else None
    def move(self, e):
        if self.pull == "low":
            v = (e.y_root - self.r.winfo_y()) / self.k
            if abs(v - (self.view_h / self.k)) >= 4: self.tall(v)
            return
        if self.pull in ("left", "right"):
            x = self.r.winfo_x(); end = x + self.px(W); w = (end - e.x_root if self.pull == "left" else e.x_root - x) / self.k
            if abs(w - W) >= 5:
                if self.pull == "left": self.cfg["x"] = end - self.px(max(320, min(900, w)))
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
        self.base, self.k = base, k; self.imgs.clear(); self.cam = None; return True

    def resize(self, z):
        self.cfg["zoom"] = max(.7, min(1.8, round(z, 2))); self.save_cfg()
        if self.adapt(): self.draw()

    def widen(self, w):
        """Ширина окна без изменения размера букв: текст и карточки перестраиваются."""
        global W
        l, _, r, _ = self.screen(); W = self.cfg["small" if self.cfg["compact"] else "width"] = round(max(320, min(900, (r - l) / self.k, w))); self.cam = None; self.save_cfg(); self.draw()

    def tall(self, v):
        """Высота окна; 0 значит по содержимому."""
        _, t, _, b = self.screen(); self.cfg["height"] = round(max(260, min((b - t) / self.k, v))) if v else 0; self.save_cfg(); self.draw()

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
        self.r.withdraw(); self.prices.stop()                  # оверлей цен закрывается несколько секунд, окно прячем сразу
        self.r.after_cancel(self.job)
        if self.toast: self.r.after_cancel(self.tj)
        self.save(); self.r.destroy()
    def show(self, tab=None, view="keep"):
        if tab: self.tab = tab; self.recent[next(t for t, l in TABS if tab in [k for _, k in l])] = tab
        self.cv.yview_moveto(0)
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
            if kind == "ring": d.ellipse((q, q, a * q - q, b * q - q), outline=255, width=round(1.6 * self.k * q))
            elif kind == "star": d.polygon([(a * q * x, b * q * y) for x, y in ((.5, 0), (.63, .37), (1, .5), (.63, .63), (.5, 1), (.37, .63), (0, .5), (.37, .37))], fill=255)
            elif kind == "check":
                d.ellipse(box, fill=255); d.line([(a * q * .28, b * q * .52), (a * q * .44, b * q * .68), (a * q * .73, b * q * .34)], fill=0, width=round(1.8 * self.k * q), joint="curve")
            else: d.rounded_rectangle(box, self.px(r) * q, fill=255)
            i = Image.new("RGBA", (a, b), col); i.putalpha(m.resize((a, b), Image.LANCZOS)); self.imgs[key] = ImageTk.PhotoImage(i, master=self.r)
        return self.imgs[key]

    def pic(self, x, y, kind, w, h, col, r=0): return self.cv.create_image(self.px(x), self.px(y), image=self.img(kind, round(w), round(h), r, col), anchor="nw")

    def text(self, x, y, t, col=TXT, size=13, bold=False, w=None, anchor="nw"):
        """Пишет текст, возвращает (номер, правый край, низ)."""
        f = ("Segoe UI Semibold" if bold else "Segoe UI", -self.px(size))
        i = self.cv.create_text(self.px(x), self.px(y), text=t, fill=col, font=f, anchor=anchor, width=self.px(w) if w else 0)
        b = self.cv.bbox(i); return i, b[2] / self.k, b[3] / self.k

    def zone(self, x0, y0, x1, y1, f): self.hits.append((*map(self.px, (x0, y0, x1, y1)), f))

    def card(self, body, click=None):
        """Плашка во всю ширину, высота по содержимому. body(x, ширина)."""
        y0 = self.y; self.y += 10; n = len(self.hits)
        body(P + 12, W - 2 * P - 24); self.y += 10
        self.cv.tag_lower(self.pic(P, y0, "box", W - 2 * P, self.y - y0, CARD, 9))
        if click: self.hits.insert(n, (*map(self.px, (P, y0, W - P, self.y)), click))
        self.y += 8

    def chips(self, items, x, w, h=28, size=12.5):
        """Ряд равных кнопок: (надпись, выбрана, цвет, действие)."""
        s = w / len(items)
        for i, (t, on, col, f) in enumerate(items):
            if on: self.pic(x + i * s + 2, self.y + 2, "box", s - 4, h - 4, CHIP, 7)
            self.text(x + i * s + s / 2, self.y + h / 2, t, col, size, on, anchor="center"); self.zone(x + i * s, self.y, x + i * s + s, self.y + h, f)
        self.y += h

    def bar(self, x, y, w, part, col, h=4):
        self.pic(x, y, "box", w, h, CHIP, h / 2)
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
            with open(os.path.join(os.path.dirname(CFG), "builds.json"), "w", encoding="utf8") as f: json.dump(self.files, f, ensure_ascii=False)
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
        self.r.clipboard_clear(); self.r.clipboard_append(t); self.say(name)

    def say(self, t, undo=None):
        self.toast, self.undo = t, undo; self.draw()
        if self.tj: self.r.after_cancel(self.tj)
        self.tj = self.r.after(5000 if undo else 1800, self.untoast)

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
        global W; W = self.cfg["small" if self.cfg["compact"] else "width"]; self.clock, self.hits, self.y, self.box = None, [], 0, None
        self.cv.delete("all"); phase(self.tr.c["lvl"] if self.tr.c else 1)
        tr, c, small = self.tr, self.tr.c, self.cfg["compact"]
        self.acc = BUILDS[self.hero()]["color"] if self.hero() else GOLD
        self.header(tr, c)
        if self.through: self.y = self.text(P + 2, self.y, "Клики идут сквозь окно. Вернуть: Ctrl+F8", GOLD, 12)[2] + 6
        if not small:
            group, subs = next(g for g in TABS if self.tab in [k for _, k in g[1]])
            self.chips([(t, t == group, self.acc if t == group else TXT, lambda t=t, l=l: self.show(self.recent.get(t, l[0][1]), None)) for t, l in TABS], P - 4, W - 2 * P + 8, 32, 13.5)
            if len(subs) > 1: self.y += 2; self.chips([(t, k == self.tab, self.acc if k == self.tab else DIM, lambda k=k: self.show(k, None)) for t, k in subs], P, W - 2 * P, 26, 12)
            self.y += 8
        self.head = self.px(self.y); nh = len(self.hits); self.cv.addtag_all("head"); self.cv.tag_lower(self.cv.create_rectangle(0, 0, self.px(W), self.head, fill=BG, width=0, tags="head"), "head")
        for q in self.letters()[-2:]: self.letter(q)
        if self.item and c: self.fresh(c)
        tab = "route" if small else self.tab; meet = not small and not self.cfg["met"] and not c and tab == "route"
        if not small and not meet: self.about()
        if meet: self.classes() if self.pick else self.meet()
        elif tab in ("gems", "how", "builds", "tree", "gear", "market", "find"):
            if self.pick or not self.hero(): self.classes() if self.pick else self.starter()
            else: {"gems": self.build, "how": self.build, "builds": self.builds, "tree": self.tree, "gear": self.things, "find": self.find, "market": self.market}[tab](self.key())
        else: {"route": self.route, "bonus": self.bonuses, "maps": self.maps, "run": self.run, "words": self.words, "set": self.settings}[tab](c)
        nf, y = len(self.hits), self.y; self.cv.addtag_all("body")
        if not small or self.toast: self.footer(c)
        self.cut = nh, nf; self.foot = self.px(self.y + 2) - self.px(y)
        for i in self.cv.find_all():
            if not self.cv.gettags(i): self.cv.itemconfig(i, tags="foot")
        if self.foot: self.cv.tag_lower(self.cv.create_rectangle(0, self.px(y), self.px(W), self.px(self.y + 2), fill=BG, width=0, tags="foot"), "foot")
        if self.box and self.cfg["height"] and not small:      # древо занимает всю свободную высоту
            was = self.MAP; self.extra += self.cfg["height"] - self.y - 2
            self.extra = max(160, min(1400, self.map_h() + self.extra)) - self.map_h()
            if abs(self.MAP - was) > 3: self.cam = None; return self.draw()
        self.fit()

    def fit(self):
        """Окно не уходит за край экрана. Что не влезло по высоте, прокручивается колесом."""
        left, top, right, low = self.screen(); room = low - top; w, h = self.px(W), self.px(self.y + 2)
        v = self.view_h = min(room, self.px(self.cfg["height"]) if self.cfg["height"] and not self.cfg["compact"] else h); self.full = h if h > v else 0; self.off = 0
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
        cv.delete("pin"); line = lambda *q, col=DIM, t=1.6: cv.create_line(*q, fill=col, width=n(t), tags="pin")
        for i in (4, 8, 12): line(w - n(3), o + v - n(i + 2), w - n(i + 2), o + v - n(3), t=1.2)                 # уголок: размер букв
        for x in (n(2), w - n(3)): line(x, o + v // 2 - n(14), x, o + v // 2 + n(14))                           # края: ширина
        if not self.cfg["compact"]: line(w // 2 - n(14), o + v - n(3), w // 2 + n(14), o + v - n(3))            # низ: высота
        if self.full:                                                                                          # где мы в длинном списке
            a, b = o + self.head, o + v - self.foot; m = b - a; s = max(n(24), m * v // self.full); y = a + (m - s) * o // max(1, self.full - v); line(w - n(6), y, w - n(6), y + s, col=self.acc, t=3)

    def header(self, tr, c):
        cur = tr.zone if c else None; zid = self.view or cur; z = ZONE.get(zid); a = act_of(zid or ""); small = self.cfg["compact"]; slim = small or self.tab != "route" or 0 < self.cfg["height"] < 560
        self.pic(0, 0, "box", W, 4, self.acc); self.y = 12
        q = (lambda: (self.expand(), setattr(self, "help", not (self.help or self.easy() and self.tab not in self.cfg["known"])), self.cfg.update(known=list({*self.cfg["known"], self.tab})), self.draw()))
        for x, t, f in ((W - 140, "?", q), (W - 106, "+" if small else "–", lambda: self.q.put(3)), (W - 72, "⋯", lambda: (self.expand(), self.show("set"))), (W - 38, "×", self.quit)): self.text(x + 14, 24, t, RED if t == "×" else DIM, 19, True, anchor="center"); self.zone(x - 2, 6, x + 30, 42, f)
        act = (f"Акт {a}" if 0 < a < 7 else "После кампании" if a else "") + (", просмотр" if self.view else "")
        name = z[1] if z else (tr.scene or "Вне кампании") if c else "Помощник PoE 2"
        who = f"{c['cls'] or ('Класс пока неизвестен' if c.get('est') else '')} {'≈' if c.get('est') else ''}{c['lvl']} ур.".strip() if c else ""
        if slim:                                # на остальных экранах место нужнее содержимому
            self.y = self.text(P + 2, self.y, cut(name, wide(32) - 10), TXT, 15.5, True)[2]; t = " · ".join(filter(None, (act, who)))
            if t: self.y = self.text(P + 2, self.y, t, DIM, 12)[2]
            self.y = max(self.y, 38) + 8; return
        if act: self.y = self.text(P + 2, self.y, act, self.acc, 12, True)[2]
        self.y = self.text(P + 2, self.y, name, TXT, 21, True, W - 2 * P - 134)[2]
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
                    self.bar(P + (n - 1) * s, self.y, s - 4, 1 if n < c["act"] else sum(i in c["seen"] for i in own) / len(own), self.acc)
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
            for t, k, l, f in (("Размер шрифта (100% — подобран под экран)", self.cfg["zoom"], (.8, .9, 1, 1.15, 1.3), self.resize), ("Ширина окна", round(W / 384, 2), (.85, 1, 1.35, 1.8), lambda v: self.widen(384 * v)), ("Высота окна", next((q for q in (.5, .7, 1) if abs(q * full - self.cfg["height"]) < 2), None) if self.cfg["height"] else 0, (0, .5, .7, 1), lambda v: self.tall(v * full)), ("Непрозрачность", self.cfg["alpha"], (.7, .85, .95, 1), lambda v: (self.alpha(v), self.draw()))):
                self.y = self.text(x, self.y, t, TXT, 13, True)[2] + 2; self.chips([(f"{round(v * 100)}%" if v else "сама", v == k, self.acc if v == k else DIM, lambda v=v, f=f: f(v)) for v in l], x - 4, w + 8, 26, 12.5); self.y += 6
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
                    self.y += 6; k, r, b = self.text(x + 16, self.y + 6, "Готово", BG, 13, True); self.text(r + 26, self.y + 7, "Ctrl+F10", DIM, 12)
                    self.cv.tag_lower(self.pic(x, self.y, "box", r - x + 16, 30, self.acc, 8), k); self.zone(x, self.y, r + 90, self.y + 30, self.done_now); self.y += 28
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
                for l, t, col in ((past, "пропущено раньше" if W > 360 else "пропущено", RED), (here, "осталось в акте" if W > 360 else "в акте", GOLD)):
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
                if k == cls: self.pic(cx - 6, cy, "box", w / n, 46, CHIP, 7)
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
    def fresh(self, c):
        it, s, _ = self.item; k = self.key()
        if not k: self.item = None; return
        v, sg, diff, warn = gear.compare(k, b_cls(k), max(1, c["lvl"]), self.gear(), it, s)
        def body(x, w):
            self.text(x + w, self.y + 1, s.lower(), DIM, 12, anchor="ne"); self.y = self.text(x, self.y, it["name"], TXT, 14, True, w - 90)[2] + 1
            self.y = self.text(x, self.y, v, OK if sg > 0 else RED if sg < 0 else GOLD, 13.5, True, w)[2] + 2
            for up, col in ((True, OK), (False, RED)):
                t = ", ".join(d for d, u in diff if u == up)
                if t: self.y = self.text(x, self.y, t, col, 12.5, w=w)[2] + 1
            for t in warn: self.y = self.text(x, self.y, t, GOLD, 12.5, w=w)[2] + 1
            self.y += 5; self.buttons(x, (("Надел · Ctrl+F10", lambda: self.wear(True)), ("Закрыть", lambda: self.wear(False)))); self.y += 24
        self.card(body)

    def buttons(self, x, items):
        for t, f in items:
            i, r, _ = self.text(x + 11, self.y + 5, t, TXT, 12.5, True); self.cv.tag_lower(self.pic(x, self.y, "box", r - x + 11, 26, CHIP, 7), i); self.zone(x, self.y, r + 11, self.y + 26, f); x = r + 19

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
        bad = gear.wrong(key, g); weak = gear.holes(g, cls, key, lvl, c["done"], self.pen(c)); tip, lack = gear.attribute(g, cls, key, lvl); side = gear.detour(key, lvl, g, cls, c["done"], self.pen(c))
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
    MAP = property(lambda self: self.map_h() + (self.extra if self.cfg["height"] else 0))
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
        self.shot = ImageTk.PhotoImage(tv.draw(c - a, d - b, self.cam, self.acc, old, now, later, self.sel, self.k, q, self.side[0] if self.side else ()), master=self.r)
        self.cv.itemconfig(self.pane, image=self.shot)

    def map(self, key):
        s = self.steps()
        if not s:
            def no(x, w): self.y = self.text(x, self.y, "Порядок восхождения — во вкладке «Список»", DIM, 12.5, w=w)[2]
            return self.card(no)
        c_ = self.tr.c or {}; g = c_.get("gear", {}); self.side = gear.detour(key, max(1, c_["lvl"]), g, b_cls(key), c_["done"], self.pen(c_), self.took()) if g and self.look != "asc" and self.page is None else None
        p = self.cur_step(); step = s[p]; last = tv.NODES[step[-1][0]]; lvl = self.tr.c["lvl"] if self.tr.c else 1
        self.box = (*map(self.px, (P, self.y, W - P, self.y + self.MAP)),); a, b, c, d = self.box
        if not self.cam:
            every = [n[0] for t in s for n in t]; start = [k for k, n in tv.NODES.items() if n[2] == "s" and n[5] == last[5]]
            show = every + (start if self.look == "asc" else []) if self.look != "near" else [n[0] for n in step] + [n[0] for n in (s[p - 1][-1:] if p else [])]
            self.cam = tv.fit(show, c - a, d - b, .008 * self.k, (.2 if self.look == "asc" else .13) * self.k)
        self.pane = self.cv.create_image(a, b, anchor="nw"); self.paint(); self.zone(P, self.y, W - P, self.y + self.MAP, self.tap)
        for i, (t, f) in enumerate((("+", 1.5), ("–", 1 / 1.5))):
            x, y = W - P - 34, self.y + 6 + i * 32; self.pic(x, y, "box", 28, 28, CHIP, 7); self.text(x + 14, y + 13, t, TXT, 17, anchor="center"); self.zone(x, y, x + 28, y + 28, lambda f=f: self.zoom(f))
        self.y += self.MAP + 8
        if self.sel:
            n = tv.NODES[self.sel]; mine = next((q for t in s for q in t if q[0] == self.sel), None)
            def info(x, w):
                self.text(x + w, self.y + 1, f"~{mine[1]} ур." if mine else "не в сборке", OK if mine else DIM, 12, anchor="ne"); self.y = self.text(x, self.y, n[3], TXT, 13.5, True, w - 84)[2] + 1
                if n[4]: self.y = self.text(x, self.y, n[4], DIM, 12, w=w)[2]
            self.card(info)
        def side(): self.cam = tv.fit(self.side[0], self.box[2] - self.box[0], self.box[3] - self.box[1], .008 * self.k, .13 * self.k); self.paint()
        def now(x, w):
            near, far = step[0][1], step[-1][1]; when = f"{near} ур." if near == far else f"{near}–{far} ур."; T = self.took(); done = far < lvl if T is None else all(q[0] in T for q in step); on = near <= lvl <= far if T is None else not done and (self.page is None or p == next((i for i, q in enumerate(s) if any(n[0] not in T for n in q)), -1))
            self.text(x + w, self.y + 1, f"шаг {p + 1} из {len(s)} · {when}", OK if on else DIM, 12, anchor="ne")
            self.y = self.text(x, self.y, "Бери сейчас" if on else "Уже взято" if done else "Дальше", GOLD, 12, True)[2] + 1
            small = tv.names(step); st = step[-1][2]
            if small and tv.big(step[-1][0]): self.y = self.text(x, self.y, small, TXT, 12.5, w=w)[2] + 1
            self.y = self.text(x, self.y, (last[3] if tv.big(step[-1][0]) else small) + (f" · набор {st}" if st else ""), self.acc, 15, True, w)[2]
            if last[4] and tv.big(step[-1][0]): self.y = self.text(x, self.y, last[4], DIM, 12, w=w)[2]
            if any(tv.NODES[q[0]][2] == "a" for q in step): self.y = self.text(x, self.y + 2, gear.attribute(g, b_cls(key), key, max(1, lvl))[0], TXT if g else DIM, 12, w=w)[2]
            no = gear.idle(last, g)
            if no: self.y = self.text(x, self.y + 2, no, RED, 12, w=w)[2]
            if self.side: y = self.y + 2; self.y = self.text(x, y, self.side[1] + " (зелёный)", OK, 12, w=w)[2]; self.zone(x - 6, y, x + w + 6, self.y, side)
        if not self.sel: self.card(now)
        def key_(x, w):
            for t, col, o in (("взято", self.acc, 0), ("сейчас, по номерам", GOLD, 66), ("потом", tv.mix(self.acc, tv.BACK, .45), 214)): self.pic(x + o, self.y + 4, "ring" if t == "потом" else "box", 10, 10, col, 5); self.text(x + o + 15, self.y, t, DIM, 11.5)
            self.y += 14
        key_(P + 4, W - 2 * P); self.y = self.text(P + 4, self.y + 4, " ".join(filter(None, ("Взятые узлы посчитаны по уровню." if self.took() is None else "Взятые узлы помощник видит сам, по журналу игры.", "Тяни мышью, приближай колесом.", PART_TREE.get(key)))), DIM, 11.5, w=W - 2 * P - 8)[2] + 8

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
            if own and abs(own["lvl"] - lvl) < 6: f = market.tune(f, own["v"]); f["own"] = True      # свой фильтр живёт, пока уровень почти тот же
            rank = 0 if bad_weapon(key, g, s) else 1 if m and not m[1] else 2 if not m and g else 3
            out.append((not new, rank, n, f, m, old))
        return [(f, m, not q, old) for q, _, _, f, m, old in sorted(out, key=lambda q: q[:3])]

    def own(self): return (self.tr.c or self.cfg).setdefault("mkf", {})

    def set_own(self, key, s, q, v):
        lvl = max(1, self.tr.c["lvl"]) if self.tr.c else 1; o = self.own().get(f"{key}:{s['name']}")
        if not o or abs(o["lvl"] - lvl) >= 6: o = self.own()[f"{key}:{s['name']}"] = {"lvl": lvl, "v": {}}
        o["lvl"] = lvl; o["v"][q] = max(0, v); self.keep()

    def keep(self): self.save() if self.tr.c else self.save_cfg(); self.draw()

    def market(self, key):
        c = self.tr.c; lvl = max(1, c["lvl"]) if c else 1; cap = self.cfg.get("budget", 5); lg = self.cfg.get("league", market.LEAGUES[0][0]); strict, sale = self.cfg.get("strict", 1), self.cfg.get("sale", "securable")
        names = dict(market.LEAGUES)
        def put(k, v): self.cfg[k] = v; self.save_cfg(); self.draw()
        def setup(x, w):
            y = self.y; self.text(x + w, y + 2, "свернуть" if self.mset else "настроить", self.acc, 12, anchor="ne"); self.y = self.text(x, y, plan(key)["name"], TXT, 14, True, w - 80)[2] + 1
            line = " · ".join((f"до {lvl} ур.", f"цена до {cap}" if cap else "любая цена", dict(market.STRICT)[strict], names.get(lg, lg)))
            self.y = self.text(x, self.y, line, DIM, 12, w=w)[2]; self.zone(x - 6, y - 6, x + w + 12, self.y + 6, lambda: (setattr(self, "mset", not self.mset), self.draw()))
            if not self.mset: return
            self.y += 8
            for t, k, l, v in (("Цена не выше, в сферах возвышения", "budget", [(str(b) if b else "любая", b) for b in market.BUDGET], cap), ("Строгость: мало вещей — ставь мягче, много хлама — строже", "strict", [(n, q) for q, n in market.STRICT], strict),
                               ("Покупка: только мгновенный выкуп или ещё и обмен при встрече", "sale", [(n, q) for q, n in market.SALE], sale), ("Лига", "league", [(n.replace(" 1.0", "").replace(" лига", ""), q) for q, n in market.LEAGUES], lg)):
                self.y = self.text(x, self.y, t, DIM, 12, w=w)[2] + 2; self.chips([(n, q == v, self.acc if q == v else TXT, lambda k=k, q=q: put(k, q)) for n, q in l], x - 4, w + 8, 26, 12.5); self.y += 6
            self.y -= 6
        self.card(setup)
        if not (c and c.get("gear")):
            def ask(x, w): self.y = self.text(x, self.y, "Запиши надетые вещи — поиск станет точнее: под твои сопротивления, характеристики и урон  ›", GOLD, 12.5, w=w)[2]
            if c: self.card(ask, lambda: self.show("gear", None))
        url = lambda s: market.link(s, lvl, cap, lg, sale)
        def go(s):
            webbrowser.open(url(s))
            if c: c.setdefault("mk", {})[s["name"]] = lvl; self.save()
            self.draw()
        rows = self.offers(key); part = [[r for r in rows if r[2]], [r for r in rows if not r[2]]]
        def lst(x, w, l, title):
            self.y = self.text(x, self.y, title, TXT, 14, True)[2] + 5
            for s, have, new, old in l:
                y = self.y; n = s["name"]; on = self.mopen == n
                self.pic(x, y + 4, "star" if new else "check", 13, 13, GOLD if new else DIM); self.text(x + 22, y, n, TXT if new else DIM, 13.5, True)
                k, left, _ = self.text(x + w, y + 1, "свернуть" if on else "фильтр" + (" •" if s.get("own") else ""), self.acc, 12, anchor="ne"); left = self.cv.bbox(k)[0] / self.k; hit = (left - 10, y - 5, x + w + 12, y + 20)
                self.y = y + 18
                if new or on: self.y = self.text(x + 22, self.y, market.note(s), DIM, 12, w=w - 22)[2]
                if have and (new or on): self.y = self.text(x + 22, self.y, "на тебе: " + (cut(gear.brief(have[0]), wide(80)) or "без нужных свойств"), RED if new else OK, 12, w=w - 22)[2]
                elif old and new: self.y = self.text(x + 22, self.y, f"смотрел на {old} ур.", DIM, 12)[2]
                self.zone(x - 6, y - 2, x + w + 6, self.y + 2, lambda s=s: go(s)); self.zone(*hit, lambda n=n, on=on: (setattr(self, "mopen", None if on else n), self.draw()))
                if on:
                    self.y += 5
                    for q, v in market.fields(s):
                        t, u, st = market.STAT[q]; y = self.y; self.text(x + 22, y + 4, cut(t, wide(28)), TXT, 12.5)
                        for o, m, d in ((104, "–", -st), (24, "+", st)): self.pic(x + w - o, y, "box", 24, 24, CHIP, 7); self.text(x + w - o + 12, y + 11, m, TXT, 15, anchor="center"); self.zone(x + w - o - 4, y - 1, x + w - o + 28, y + 26, lambda s=s, q=q, z=v + d: self.set_own(key, s, q, z))
                        self.text(x + w - 52, y + 12, f"{v:g}{u}", self.acc, 13, True, anchor="center"); self.y += 28
                    b = [("Открыть сайт", lambda s=s: go(s)), ("Ссылка", lambda s=s: self.copy(url(s), "Ссылка скопирована"))]
                    if s.get("own"): b.append(("Сбросить", lambda n=n: (self.own().pop(f"{key}:{n}", None), self.keep())))
                    self.y += 3; self.buttons(x + 22, b); self.y += 30
                self.y += 7
            self.y -= 5
        if part[0]: self.card(lambda x, w: lst(x, w, part[0], "Пора обновить"))
        if part[1]: self.card(lambda x, w: lst(x, w, part[1], "Пока хватает"))
        def tip(x, w): self.y = self.text(x, self.y, "Нажми на вещь — откроется сайт торговли с готовым фильтром. Войди там в свой аккаунт. Покупаешь ты сам.", DIM, 12, w=w)[2]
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
            for x, t, f in ((P, "‹", lambda: self.go(-1)), (P + 76, "›", lambda: self.go(1))): self.pic(x, y, "box", 34, 26, CARD, 7); self.text(x + 17, y + 11, t, TXT, 18, anchor="center"); self.zone(x, y, x + 34, y + 26, f)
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
        a.r.mainloop()
    elif game: game.wait()                                                       # помощник уже открыт, остаётся дождаться игры
