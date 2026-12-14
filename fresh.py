"""Обновления: фильтр NeverSink, древо и названия камней после патча, сам помощник с GitHub.
Только скачивает открытые файлы. О себе и о персонаже ничего не отправляет. Работает в отдельном потоке."""
import ast, hashlib, http.client, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import filters, live, treedata
HERE = os.path.dirname(os.path.abspath(__file__)); QUIET = dict(creationflags=0x08000000, stdin=subprocess.DEVNULL)
NS = "https://raw.githubusercontent.com/NeverSinkDev/NeverSink-Filter-for-PoE2/HEAD/" + urllib.parse.quote("NeverSink's filter 2 - ")
REPOE = "https://repoe-fork.github.io/poe2/"; RU = "https://raw.githubusercontent.com/Kvan7/Exiled-Exchange-2/HEAD/renderer/public/data/ru/items.ndjson"
TREE = "https://poe2db.tw/data/passive-skill-tree/{}/data_ru.json"
md5 = lambda b: hashlib.md5(b).hexdigest()


class State(dict):
    """Что уже скачано: метки файлов на сайтах, отпечатки, время проверки."""
    def __init__(self):
        self.path = os.path.join(live.DIR, "state.json")
        try:
            with open(self.path, encoding="utf8") as f: super().__init__(json.load(f))
        except (OSError, ValueError, TypeError): super().__init__()
        self.setdefault("tag", {}); self.setdefault("sum", {})

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf8") as f: json.dump(self, f, ensure_ascii=False)
        os.replace(self.path + ".tmp", self.path)


def get(url, tag=None):
    """(байты, метка) или (None, метка), если файл не менялся. Нет сети — OSError."""
    r = urllib.request.Request(url, headers={"User-Agent": "updater/1.0", **({"If-None-Match": tag} if tag else {})})
    try:
        with urllib.request.urlopen(r, timeout=40) as a:
            if not a.url.startswith("https://"): raise OSError("не https")
            b = a.read(40_000_001)
            if len(b) > 40_000_000: raise OSError("слишком большой файл")
            return b, a.headers.get("ETag")
    except urllib.error.HTTPError as e:
        if e.code == 304: return None, tag
        raise


# --- фильтр
def put(path, b):
    with open(path + ".new", "wb") as f: f.write(b)
    os.replace(path + ".new", path)


def neversink(st):
    """Скачать новую версию NeverSink. Файлы, которые игрок правил сам, не трогаем. Строка с версией или None."""
    new = None
    for n in ("0-SOFT", "1-REGULAR", "2-SEMI-STRICT"):
        p = os.path.join(filters.GAME, f"NeverSink {n}.filter"); url = NS + n + ".filter"
        if not os.path.exists(p):
            if p != os.path.join(filters.GAME, filters.SRC) or not os.path.isdir(filters.GAME): continue
            st["tag"].pop(url, None); mine = None                             # первый запуск: без NeverSink фильтры классов не собрать
        else:
            with open(p, "rb") as f: mine = md5(f.read())
        b, tag = get(url, st["tag"].get(url))
        if b is not None:
            v = re.search(rb"# VERSION:\s*(\S+)", b[:3000]); own = st["sum"].get(n)
            if not v or len(b) < 100_000 or b.count(b"\nShow") < 100 or n.encode() not in b[:3000]: raise ValueError("фильтр NeverSink не похож на фильтр")
            if mine is None or md5(b) != mine and (own == mine or own is None and version(p) not in ("", v[1].decode())):
                if mine: shutil.copyfile(p, p + ".bak")
                put(p, b); new = v[1].decode(); mine = md5(b)
            if md5(b) == mine: st["sum"][n] = mine
            st["tag"][url] = tag
    return new


def version(p):
    try:
        with open(p, encoding="utf8", errors="replace") as f: m = re.search(r"# VERSION:\s*(\S+)", f.read(3000))
        return m[1] if m else ""
    except OSError: return ""


def own_copy(): return os.path.isdir(os.path.join(HERE, ".git")) or bool(mine())      # сам помощник обновляется из своего git или, если это готовая сборка, с открытого репозитория


def rebuild(st):
    """Пересобрать фильтры классов, если поменялся NeverSink (кто бы его ни обновил) или правила помощника."""
    src = os.path.join(filters.GAME, filters.SRC)
    try:
        with open(src, "rb") as f, open(filters.__file__, "rb") as g: s = md5(f.read() + g.read() + live.stamp("bases.json").encode())
    except OSError: return False
    miss = any(not os.path.exists(os.path.join(filters.GAME, f"Helper {v[0]}.filter")) for v in filters.CLS.values())
    if st.get("built") == s and not miss: return False
    first = "built" not in st and not miss; filters.make(); st["built"] = s
    return not first


# --- древо и камни
def names(base, items, keep=None):
    """Номер камня → русское имя, английское имя уникальной вещи → русское.
    keep: прежние имена {номер: имя}; русское оттуда берём, если в items камня нет (там бывают не все камни нового патча)."""
    I = [json.loads(l) for l in items.decode("utf8").splitlines() if l.strip()]; ru = {}; keep = keep or {}
    for i in I:
        if i.get("namespace") == "GEM" and i.get("refName") and i.get("name"): ru.setdefault(i["refName"], i["name"])
    own = lambda k, en: ru.get(en) or (keep[k] if re.search("[а-яё]", keep.get(k, ""), re.I) else en)
    g = {k.rsplit("/", 1)[1].lower(): own(k.rsplit("/", 1)[1].lower(), v["name"]) for k, v in json.loads(base).items()
         if "Gem" in v.get("item_class", "") and v.get("name") and "DNT" not in v["name"] and v.get("release_state") == "released"}
    return {"gems": dict(sorted(g.items())), "uniques": {i["refName"]: i["name"] for i in I if i.get("namespace") == "UNIQUE" and i.get("name") and i.get("refName")}}


def game_data(st):
    """Новое древо и имена камней. [строки для игрока]: что обновилось и какие сборки это задело."""
    from build import KEYS, plan as plan_
    out = []; plan = lambda k: plan_(k.rstrip("b"))
    v = get(REPOE + "version.txt")[0].decode("ascii", "replace").strip(); m = re.match(r"(\d+)\.(\d+)", v)
    if not m: raise ValueError("не разобрать версию игры")
    base, t1 = get(REPOE + "base_items.min.json", st["tag"].get("base")); items, t2 = get(RU, st["tag"].get("ru"))
    if base is not None or items is not None:
        base = base or get(REPOE + "base_items.min.json")[0]; items = items or get(RU)[0]; old = live.load("gems_ru.json"); new = names(base, items, {**old["gems"], **json.load(open(os.path.join(HERE, "gems_ru.json"), encoding="utf8"))["gems"]})
        if len(new["gems"]) < .8 * len(old["gems"]): raise ValueError("список камней подозрительно короткий")
        if new != old:
            gone = set(old["gems"].values()) - set(new["gems"].values()); live.save("gems_ru.json", new); bad = []
            for k in KEYS:
                q = sorted({x for s in plan(k)["stages"] for g, sup in s[2] for x in [g, *sup.split(", ")] if x in gone})
                if q: bad.append(f"«{plan(k)['name']}»: {', '.join(q[:4])}")
            out.append("Названия камней обновлены." + (" Этих камней больше нет или их переименовали. " + "; ".join(bad) if bad else ""))
        st["tag"].update(base=t1, ru=t2)
    url = TREE.format(f"{m[1]}.{m[2]}"); b, tag = get(url, st["tag"].get(url))
    if b is not None:
        new, lost = treedata.build(json.loads(b), os.path.join(HERE, "planner")); old = live.load("tree.json")
        if len(new["nodes"]) < .8 * len(old["nodes"]) or len(new["plans"]) != len(old["plans"]): raise ValueError("древо подозрительно маленькое")
        if any(new[k] != old.get(k) for k in ("nodes", "edges", "plans", "ids")):
            torn, was = treedata.torn(new), treedata.torn(old); bad = []
            for k in new["plans"]:
                q = [old["nodes"].get(old["ids"].get(i), ["", "", "", i])[3] for i in lost.get(k, ())]; t = [x for x in torn.get(k, ()) if x not in was.get(k, ())]
                if q or t: bad.append(f"«{plan(k)['name']}»: " + ", ".join(filter(None, (f"пропали узлы {', '.join(q[:3])}{' и другие' if len(q) > 3 else ''}" if q else "", f"оборван путь к узлам: {len(t)}" if t else ""))))
            live.save("tree.json", new); n = sum(old["nodes"].get(k) != x for k, x in new["nodes"].items())
            out.append(f"Древо обновлено под {v}: изменилось узлов {n}." + (" Сборки задеты. " + "; ".join(bad) if bad else " Все сборки целы."))
        st["tag"][url] = tag
    st["game"] = v; return out


# --- сам помощник
WEAK = "новая версия здесь не запускается, осталась прежняя"
def git(*a, t=60):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    r = subprocess.run(["git", "-C", HERE, *a], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=t, env=env, **QUIET)
    if r.returncode: raise OSError(r.stderr.decode("utf8", "replace").strip()[:200] or "git")
    return r.stdout.decode("utf8", "replace").strip()


def healthy(d=None):
    """Версия в папке d читается и запускается."""
    d = d or HERE
    try:
        for f in os.listdir(d):
            if f.endswith((".py", ".pyw")):
                with open(os.path.join(d, f), encoding="utf8") as h: ast.parse(h.read())
        return not subprocess.run([sys.executable, "-X", "utf8", os.path.join(d, "helper.pyw"), "--check"], cwd=d, timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **QUIET).returncode
    except (OSError, SyntaxError, ValueError, subprocess.SubprocessError): return False


def pull(st, hand=False):
    """Забрать новую версию с GitHub. Свои правки, свои коммиты и чужие ветки не трогаем. Строка или None.
    hand: нажали «Обновить». Тогда причина, по которой новая версия не встала, это ошибка, а не молчание."""
    if not os.path.isdir(os.path.join(HERE, ".git")): return web(st, hand)
    if not shutil.which("git"): return None
    if git("rev-parse", "--abbrev-ref", "HEAD") != "main": return None
    git("fetch", "-q", "origin", "main"); ahead, behind = map(int, git("rev-list", "--left-right", "--count", "HEAD...FETCH_HEAD").split()); to = git("rev-parse", "FETCH_HEAD")
    if not behind or st.get("bad") == to and not hand: return None
    if ahead or git("status", "--porcelain", "--untracked-files=no"):
        if hand: raise OSError("в папке есть свои правки")
        return None
    was = git("rev-parse", "HEAD"); what = git("log", "--format=%s", "-3", "HEAD..FETCH_HEAD").splitlines(); git("merge", "--ff-only", "-q", "FETCH_HEAD")
    if not healthy():
        git("reset", "--keep", was); st["bad"] = to
        if hand: raise OSError(WEAK)
        return None
    forget(st); return "Помощник обновился: " + "; ".join(what)


def forget(st):
    """После обновления помощника данные игры скачать заново: старые собирались под прежние встроенные файлы."""
    for k in [k for k in st.get("tag", ()) if k in ("base", "ru") or "passive-skill-tree" in k]: del st["tag"][k]


# --- готовая сборка: новые версии лежат в открытом репозитории, опись update.json и сами файлы
HOME = "https://raw.githubusercontent.com/prostotp9/poe2-helper-updates/main/"
LIST = "update.json"
GOOD = re.compile(r"(?:planner/)?[A-Za-z0-9_-]+\.(?:py|pyw|json|build|webp|ico|txt)")      # только файлы помощника: ни программ, ни чужих папок
sha = lambda b: hashlib.sha256(b).hexdigest()


def body(p):
    try:
        with open(p, "rb") as f: return f.read()
    except OSError: return None


def listing(b):
    """Опись версии: {"version": номер, "note": что нового, "files": {имя: sha256}} или ошибка."""
    d = json.loads(b); F = d["files"]
    if type(d["version"]) is not int or not isinstance(F, dict) or not {"helper.pyw", "fresh.py"} <= F.keys() or len(F) > 200: raise ValueError("непонятная опись обновления")
    for n, s in F.items():
        if not GOOD.fullmatch(n) or not re.fullmatch("[0-9a-f]{64}", str(s)): raise ValueError(f"в описи обновления лишнее: {n[:40]}")
    return d


def mine():
    """Опись версии, которая стоит сейчас, или None: у рабочей папки с git её нет."""
    try: return listing(body(os.path.join(HERE, LIST)) or b"")
    except (ValueError, KeyError, TypeError): return None


def web(st, hand=False):
    """Обновить готовую сборку. Новая версия собирается и проверяется в стороне, прежняя лежит в data/update/old. Строка или None."""
    me = mine()
    if not me: return None
    raw = get(HOME + LIST)[0]; d = listing(raw); v = d["version"]
    if v <= me["version"] or st.get("bad") == v and not hand: return None
    up = os.path.join(HERE, "data", "update"); new, old = os.path.join(up, "new"), os.path.join(up, "old")
    for q in (new, old): shutil.rmtree(q, ignore_errors=True)
    todo = []
    for n, s in d["files"].items():
        p = os.path.join(new, *n.split("/")); os.makedirs(os.path.dirname(p), exist_ok=True); b = body(os.path.join(HERE, *n.split("/")))
        if b is None or sha(b) != s:
            b = get(HOME + n)[0]; todo.append(n)
            if sha(b) != s: raise ValueError(f"{n} скачался не целиком или ещё обновляется на сайте")
        with open(p, "wb") as f: f.write(b)
    with open(os.path.join(new, LIST), "wb") as f: f.write(raw)
    if not healthy(new):
        st["bad"] = v; shutil.rmtree(new, ignore_errors=True)
        if hand: raise OSError(WEAK)
        return None
    gone = [n for n in me["files"] if n not in d["files"]]; done = []
    try:
        for n in [*todo, *gone, LIST]:                                          # опись последней: оборвётся посередине — в следующий раз докачает
            a, b = os.path.join(HERE, *n.split("/")), os.path.join(old, *n.split("/")); os.makedirs(os.path.dirname(b), exist_ok=True)
            if os.path.exists(a): shutil.copy2(a, b)
            done.append((a, b))
            if n in gone: os.path.exists(a) and os.remove(a)
            else: os.makedirs(os.path.dirname(a), exist_ok=True); os.replace(os.path.join(new, *n.split("/")), a)
    except OSError:
        for a, b in done[::-1]:
            if os.path.exists(b): shutil.copy2(b, a)
            elif os.path.exists(a): os.remove(a)
        raise
    finally: shutil.rmtree(new, ignore_errors=True)
    forget(st); return "Помощник обновился: " + re.sub(r"\s+", " ", str(d.get("note") or f"версия {v}"))[:200].rstrip(".")


def check(say, net=True, hand=False):
    """Всё по очереди. say(вид, текст): filter, data, app, error. Одна неудача не мешает остальным."""
    st = State(); err = []
    def step(name, f):
        try: return f()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError, http.client.HTTPException) as e: err.append(f"{name}: {e}"[:160])
    v = net and step("фильтр", lambda: neversink(st))
    if step("сборка фильтров", lambda: rebuild(st)) or v: say("filter", (f"Фильтр NeverSink обновлён до {v}, фильтры классов пересобраны" if v else "Фильтры классов пересобраны под новый NeverSink") + ". Чтобы игра их увидела, нажми обновление рядом с фильтром в её настройках")
    if net:
        for t in step("данные игры", lambda: game_data(st)) or (): say("data", t)
        t = step("помощник", lambda: pull(st, hand))
        if t: say("app", t)
        st["time"] = time.time()
    st["err"] = err; st.save(); say("done", ""); return err
