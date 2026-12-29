"""Рисует древо пассивок: какие узлы сборки взяты, какие брать сейчас и какие потом."""
import json, math, os
import live
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFont
D = live.load("tree.json")
NODES, EDGES, PLANS = D["nodes"], D["edges"], D["plans"]
PHASES = {k[:-1]: (PLANS[k[:-1]], PLANS.pop(k)) for k in list(PLANS) if k[-1] == "b"}      # сборки, чьё древо на каком-то уровне меняется: до и после
R = {"": 34, "a": 34, "j": 50, "n": 62, "k": 85, "s": 110}                 # радиусы узлов в единицах древа
BACK, LINE, DOT, GOLD, TXT, GREEN = "#0c0a08", "#2d261c", "#40372a", "#e2b866", "#ece3cf", "#93c784"
ATTR = {"str": ("С", "#cf5f52"), "dex": ("Л", "#5fae5a"), "int": ("И", "#5b8fe0")}      # буква и цвет характеристики, как в игре: сила красная, ловкость зелёная, интеллект синий
LINK = {}
IDS = D["ids"]                                                              # номер узла в журнале игры: узел древа
_one = {}
for _k, _n in NODES.items(): _one.setdefault(_n[3], []).append(_k)


def taken(log):
    """Узлы из журнала {номер: имя}. Чего нет в списке номеров, ищем по имени, если оно одно на всё древо."""
    return {IDS.get(i) or _one[n][0] for i, n in log.items() if i in IDS or len(_one.get(n, ())) == 1}


for _e in EDGES: LINK.setdefault(_e[0], set()).add(_e[1]); LINK.setdefault(_e[1], set()).add(_e[0])
big = lambda k: NODES[k][2] in ("n", "k")


try:                                                                        # иконки узлов, их собирает make_icons.py
    with open(os.path.join(live.HERE, "icons.json"), encoding="utf8") as _f: _I = json.load(_f)
    SHEET = Image.open(os.path.join(live.HERE, "icons.webp")).convert("RGBA")
except (OSError, ValueError): _I, SHEET = {"boxes": [], "nodes": {}}, None
ICON, _pics = _I["nodes"], {}


def icon(i, d, dim):
    """Иконка узла i в круге диаметром d точек. dim: 0 яркая, 1 приглушённая (потом), 2 тёмная (не в плане)."""
    key = ICON[i], d, dim
    if key not in _pics:
        if len(_pics) > 1500: _pics.clear()                     # при приближении размеры меняются: память держим в пределах ~20 МБ
        x, y, w, h = _I["boxes"][ICON[i]]; im = SHEET.crop((x, y, x + w, y + h)).resize((d, d), Image.LANCZOS)
        if dim: a = im.getchannel("A"); im = ImageEnhance.Brightness(ImageEnhance.Color(im.convert("RGB")).enhance(.55 if dim == 1 else .25)).enhance(.7 if dim == 1 else .42).convert("RGBA"); im.putalpha(a)
        m = Image.new("L", (d * 2, d * 2)); ImageDraw.Draw(m).ellipse((0, 0, d * 2 - 1, d * 2 - 1), fill=255)
        im.putalpha(ImageChops.multiply(im.getchannel("A"), m.resize((d, d), Image.LANCZOS))); _pics[key] = im
    return _pics[key]


def mix(a, b, t):
    f = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x * t + y * (1 - t)) for x, y in zip(f(a), f(b)))


def steps(key, asc=False):
    """Путь, разбитый на шаги: каждый шаг кончается крупным узлом. Шаг = [(узел, уровень, набор), …]."""
    out, cur = [], []
    for q in PLANS.get(key, ()):
        if bool(NODES[q[0]][5]) != asc: continue
        cur.append(q)
        if big(q[0]): out.append(cur); cur = []
    return out + [cur] if cur else out


WORDS = {"str": "сила", "dex": "ловкость", "int": "интеллект"}
def names(step, marks=()):
    """Мелкие узлы шага одной строкой: «Урон чарами ×4». marks: какую характеристику брать в узлах «+5»."""
    n = {}
    for q in step[:-1] if big(step[-1][0]) else step: t = f"+5 {WORDS[marks[q[0]]]}" if q[0] in marks else NODES[q[0]][3]; n[t] = n.get(t, 0) + 1
    return ", ".join(t + (f" ×{c}" if c > 1 else "") for t, c in n.items())


def fit(ids, w, h, lo=.035, hi=.2):
    """Камера (центр x, центр y, точек на единицу), чтобы узлы поместились."""
    xs, ys = [NODES[i][0] for i in ids], [NODES[i][1] for i in ids]
    z = min(w / (max(xs) - min(xs) + 1100), h / (max(ys) - min(ys) + 1100))
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(lo, min(hi, z))


def at(cam, w, h, x, y, reach=14):
    """Узел под указателем."""
    cx, cy, z = cam; best = None
    for k, n in NODES.items():
        d = math.hypot((n[0] - cx) * z + w / 2 - x, (n[1] - cy) * z + h / 2 - y)
        if d < max(reach, R[n[2]] * z) and (best is None or d < best[0]): best = d, k
    return best and best[1]


_tiers = {}


def tiers(old, new, later):
    """Связи по слоям: чужие, будущие, нынешние, взятые. Слои меняются только с шагом, поэтому запоминаем: при перетаскивании древа не считаем заново."""
    key = (frozenset(old), frozenset(new), frozenset(later))
    if key not in _tiers:
        start = {i for i, n in NODES.items() if n[2] == "s"}; mine = old | new | later; both = old | new; out = [[], [], [], []]
        for e in EDGES:
            a, b = e[0], e[1]; own = lambda s: (a in s or a in start) and (b in s or b in start) and not (a in start and b in start)
            out[1 + (2 if own(old) else 1 if own(both) else 0) if own(mine) else 0].append(e)
        if len(_tiers) > 8: _tiers.clear()
        _tiers[key] = out
    return _tiers[key]


def draw(w, h, cam, acc, old, now, later, sel=None, k=1.0, q=2, extra=(), marks=None):
    """Картинка w×h. old, later — множества узлов; extra — крюк ради вещей; now — узлы шага по порядку, они пронумерованы.
    marks: {узел: характеристика} — такие узлы красим её цветом и подписываем буквой."""
    marks = marks or {}
    cx, cy, z = cam; z *= q; W, H = w * q, h * q
    im = Image.new("RGB", (W, H), BACK); d = ImageDraw.Draw(im); P = lambda x, y: ((x - cx) * z + W / 2, (y - cy) * z + H / 2)
    num = {i: n for n, i in enumerate(now, 1)}; new = set(num); start = {i for i, n in NODES.items() if n[2] == "s"}; far = mix(acc, BACK, .45)
    ox, oy, L, T, Rt, B = W / 2 - cx * z, H / 2 - cy * z, -99, -99, W + 99, H + 99
    def line(e, col, wd):
        a, b = NODES[e[0]], NODES[e[1]]; px, py, rx, ry = a[0] * z + ox, a[1] * z + oy, b[0] * z + ox, b[1] * z + oy
        if (px < L and rx < L) or (py < T and ry < T) or (px > Rt and rx > Rt) or (py > B and ry > B): return
        p, r = (px, py), (rx, ry)
        wd = max(1, round(wd * q * k))
        if len(e) < 5: return d.line([p, r], fill=col, width=wd)
        s, t = (math.atan2(n[1] - e[3], n[0] - e[2]) for n in (a, b)); t = s + (t - s + math.pi) % (2 * math.pi) - math.pi; n = max(2, int(abs(t - s) * 8))
        d.line([P(e[2] + e[4] * math.cos(s + (t - s) * i / n), e[3] + e[4] * math.sin(s + (t - s) * i / n)) for i in range(n + 1)], fill=col, width=wd, joint="curve")
    # порядок: чужое, будущее, нынешнее, взятое
    for t, col, wd in zip(tiers(old, new, later), (LINE, far, GOLD, acc), (1, 1.6, 2.6, 2.6)):
        for e in t: line(e, col, wd)
    side = set(extra)
    for e in EDGES if side else ():
        if (e[0] in side or e[1] in side) and all(i in side or i in old for i in e[:2]): line(e, GREEN, 2.6)
    font = lambda s: ImageFont.truetype("segoeuib.ttf", max(6, round(s)))
    layers = [(i, 0) for i in NODES if i not in old and i not in new and i not in later] + [(i, 1) for i in later] + [(i, 2) for i in old] + [(i, 3) for i in now] + [(i, 4) for i in extra]
    for i, st in layers:
        n = NODES[i]; x, y = P(n[0], n[1]); r = max(R[n[2]] * z, (1 if not st else 2.4) * q * k)
        if st == 3: r = max(r, (6.5 if big(i) else 5) * q * k)
        if not (-r < x < W + r and -r < y < H + r): continue
        o = max(1, round(1.3 * q * k)); box = (x - r, y - r, x + r, y + r)
        m = ATTR.get(marks.get(i)) if st in (1, 2, 3) else None
        if m:
            r = max(r, (9 if st == 3 else 3.8) * q * k); box = (x - r, y - r, x + r, y + r); ring = (0, far, acc, GOLD)[st]; rw = max(o, round(r * .16)); big_ = r >= 5 * q * k
            if st == 3: d.ellipse((x - r - 2 * o, y - r - 2 * o, x + r + 2 * o, y + r + 2 * o), fill=mix(GOLD, BACK, .35))
            d.ellipse(box, fill=ring); d.ellipse((x - r + rw, y - r + rw, x + r - rw, y + r - rw), fill=mix(m[1], BACK, .62) if st == 1 else m[1])
            if big_: d.text((x, y), m[0], fill=TXT if st == 1 else BACK, font=font(r * 1.15), anchor="mm")
            if st == 3:
                b = max(6 * q * k, r * .42); bx, by = x + r * .72 + b * .72, y - r * .72 - b * .72
                d.ellipse((bx - b - o, by - b - o, bx + b + o, by + b + o), fill=BACK); d.ellipse((bx - b, by - b, bx + b, by + b), fill=GOLD)
                d.text((bx, by), str(num[i]), fill=BACK, font=font(b * 1.25), anchor="mm")
        elif SHEET and i in ICON and n[2] != "s" and r >= 7 * q * k:            # крупно: иконка в кольце цвета состояния
            ring = (DOT, far, acc, GOLD, GREEN)[st]; rw = max(o, round(r * (.16 if st else .1)))
            if st == 3: d.ellipse((x - r - 2 * o, y - r - 2 * o, x + r + 2 * o, y + r + 2 * o), fill=mix(GOLD, BACK, .35))
            d.ellipse(box, fill=ring); c = max(4, round(2 * (r - rw))); pic = icon(i, c, (2, 1, 0, 0, 0)[st]); im.paste(pic, (round(x - c / 2), round(y - c / 2)), pic)
            if st == 3:
                b = max(6.5 * q * k, r * .42); bx, by = x + r * .72, y - r * .72
                d.ellipse((bx - b - o, by - b - o, bx + b + o, by + b + o), fill=BACK); d.ellipse((bx - b, by - b, bx + b, by + b), fill=GOLD)
                d.text((bx, by), str(num[i]), fill=BACK, font=font(b * 1.25), anchor="mm")
        elif n[2] == "s" and not st: d.ellipse(box, fill=LINE, outline=DOT, width=o)
        elif st == 0: d.ellipse(box, fill=BACK if big(i) or n[2] == "j" else DOT, outline=DOT, width=o)
        elif st == 1: d.ellipse(box, fill=BACK, outline=far, width=o)
        elif st == 2: d.ellipse(box, fill=acc)
        elif st == 4: d.ellipse((x - r - o, y - r - o, x + r + o, y + r + o), fill=GREEN)
        else:
            d.ellipse((x - r - 2 * o, y - r - 2 * o, x + r + 2 * o, y + r + 2 * o), fill=mix(GOLD, BACK, .35)); d.ellipse(box, fill=GOLD)
            d.text((x, y), str(num[i]), fill=BACK, font=font(r * 1.25), anchor="mm")
        if i == sel: d.ellipse((x - r - 3 * o, y - r - 3 * o, x + r + 3 * o, y + r + 3 * o), outline=TXT, width=o)
    return im.resize((w, h), Image.LANCZOS) if q > 1 else im
