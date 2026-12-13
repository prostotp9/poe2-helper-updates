"""Какую сборку посоветовать. Судит только по тому, что знает точно: гайд, взятые узлы древа, записанное оружие. Выбирает игрок."""
import gear
import treeview as tv
from build import BUILDS, FEEL, KEYS, cls_of, keys, plan
from market import bare, gun

FAR = ("Издалека", "С расстояния", "Приспешники", "Джинны")


def nodes(took): return {i for i in took or () if not tv.NODES[i][5] and tv.NODES[i][2] != "a"}      # без восхождения и узлов «+5 к любой»
def fit(key, own): return len(own & {q[0] for q in tv.PLANS.get(key, ())}) / len(own) if own else 0
def holds(key, g, lvl):
    """Оружие в руках: True своё, False чужое, None не записано или всё равно."""
    w = g.get("Оружие")
    if not w or bare(key, lvl): return None
    return w["cat"] in [n for n, *_ in gun(key)[0]]


def rate(key, other, own, g, lvl, novice):
    """(очки, [причины]) сборки рядом с другой сборкой того же класса."""
    b, o = plan(key), plan(other); n, why = 0, []; far = lambda k: FEEL[k].startswith(FAR)
    if len(own) >= 6:
        a, z = fit(key, own), fit(other, own); n += 10 * a
        if a > z: why.append(f"из взятых узлов подойдёт {round(a * len(own))} из {len(own)}")
    h = holds(key, g, lvl)
    if h: n += 4
    if h and holds(other, g, lvl) is False: why.append(f"оружие уже подходит: {g['Оружие']['cat'].lower()}")
    p = lambda q: 3 if q["patch"] == "1.0" else 1 if q["patch"].startswith("1.0") else 0
    n += p(b)
    if p(b) > p(o): why.append("гайд полностью под 1.0")
    if not b.get("warn"):
        n += 2.5 if novice else 1                                              # новичку сложная в управлении сборка хуже, чем чуть устаревшая
        if o.get("warn"): why.append("играть проще: в гайде нет предупреждений")
    if novice and far(key):
        n += 1
        if not far(other): why.append("бьёшь издалека, это безопаснее")
    return n, why


def best(cls, took=None, g=None, lvl=1, novice=True):
    """(ключ сборки, почему)."""
    own, g = nodes(took), g or {}; a, b = sorted(keys(cls), key=lambda k: -rate(k, k, own, g, lvl, novice)[0])[:2]      # при равных очках первая по списку
    k, why = a, rate(a, b, own, g, lvl, novice)[1]
    return k, ", ".join(why) or "она первая среди равных. Выбирай ту, которой приятнее играть"


def other(key, took, g, lvl):
    """Играет не по той сборке: (другая сборка, почему) или None. Только когда разница большая."""
    if key[-1] == "3": return None
    own = nodes(took); a = fit(key, own); o = max((k for k in keys(cls_of(key)) if k != key), key=lambda k: (fit(k, own) if len(own) >= 8 else 0, holds(k, g, lvl) or False)); z = fit(o, own)
    if len(own) >= 8 and z >= .6 and z - a >= .3: return o, f"из взятых узлов ей подходят {round(z * len(own))} из {len(own)}, а нынешней {round(a * len(own))}"
    if lvl >= 5 and holds(o, g, lvl) and holds(key, g, lvl) is False and (len(own) < 8 or z >= a): return o, f"у тебя {g['Оружие']['cat'].lower()}, это её оружие"
    return None


# --- с чего начать: список до выбора класса
WAYS = (("Лучшие 10", None), ("Издалека", ("Издалека", "С расстояния")), ("Вблизи", ("Вблизи", "Рядом")), ("Приспешники", ("Приспешники", "Джинны")))


def start(way=0, novice=True):
    """Ключи сборок для первого экрана. «Лучшие 10»: по одной на класс, сверху свежие гайды и те, где играть проще."""
    score = lambda k: -rate(k, k, set(), {}, 1, novice)[0]; feel = WAYS[way][1]
    return sorted([best(c, novice=novice)[0] for c in BUILDS] if not feel else [k for k in KEYS if FEEL[k].startswith(feel)], key=score)
