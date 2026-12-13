"""Живые подсказки: что делать прямо сейчас. Узнаёт о событиях только из лога."""
import re
from route import BONUS
from extra import FLASK, TIPS, WEAPON
from follow import near
from market import bare
from tracker import ZONE, act_of


def left_here(c, zid):
    """Обязательные несделанные шаги зоны: (вид, ключ, коротко, подробно)."""
    out = []
    for i, s in enumerate(ZONE[zid][4]) if zid in ZONE else ():
        if s[0] == "*":
            if s[1:] not in c["done"]: out.append(("bonus", s[1:], BONUS[s[1:]][3], "Бонус: " + BONUS[s[1:]][2]))
        elif s[0] != "?" and f"{zid}:{i}" not in c["steps"]: out.append(("step", f"{zid}:{i}", s, ""))
    return out


def now(c, zid, nxt, jobs=()):
    """Что делать сейчас: (вид, ключ, главное, пояснение). В городе сначала дела по сборке: там торговцы и время подумать."""
    if "town" in zid.lower() and jobs:
        q = now(c, zid, nxt); return (*jobs[0][:3], ". ".join(filter(None, (jobs[0][3], q and (q[2] if q[2].startswith("Кампания") else "Потом " + q[2][:1].lower() + q[2][1:])))))
    l = left_here(c, zid)
    if l: return l[0]
    last = c.get("last")
    if "town" in zid.lower() and last and act_of(last) == act_of(zid):
        l = [x for x in left_here(c, last) if x[0] == "bonus"]      # обычные шаги лог не видит, по ним не судим
        if l: return (l[0][0], l[0][1], f"Вернись: {ZONE[last][1]}", ". ".join(filter(None, (l[0][3], l[0][2]))))
    if nxt: return ("go", nxt[0], f"Иди дальше: {nxt[1]}", f"Зона {nxt[3]} уровня" if nxt[3] else "")
    return None


# --- дела по сборке
def late(stages, lvl):
    """Начала имён камней, которых на этом уровне ещё нет."""
    first, count = {}, {}
    for l, _, gems, _ in stages:
        for g, _ in gems: first.setdefault(g, l)
    stem = lambda q: q[:3 if len(q) < 5 else max(4, len(q) - 2)]
    for g in first: w = stem(g.lower().split()[0]); count[w] = count.get(w, 0) + 1
    out = []
    for g, l in first.items():
        w = [stem(q) for q in g.lower().split()]
        if l > lvl: out.append(w[:1] if count[w[0]] == 1 and len(w[0]) > 4 else w)
    return out


def fight(b, boss, lvl):
    """Тактика сборки без приёмов, до которых персонаж ещё не дорос."""
    if b.get("file"):                                                       # сборка из файла: приёмов там нет, называем умения
        own = [g for l, _, gems, _ in b["stages"][::-1] if l <= lvl for g, _ in gems][:3]
        return b["clear"] if not b["clear"].startswith("Автор сборки не") else "Основные умения: " + ", ".join(own) if own else "Камни на этот уровень бери из соседней сборки"
    no, out = late(b["stages"], lvl), []
    soon = lambda m: "" if int(m[1]) > lvl else m[0]                         # «, с 41 уровня ...» до 41 уровня не показываем
    for s in re.split(r"(?<=[^.])\.\s+", re.sub(r", с (\d+) уровня [^.→]*", soon, b["boss" if boss else "clear"])):
        m = re.match(r"С (\d+) ", s)
        if m and int(m[1]) > lvl: continue
        parts = s.split("→"); keep = [p for p in parts if not any(all(q in p.lower() for q in w) for w in no)]
        if len(keep) == len(parts) or boss and len(keep) * 2 >= len(parts): out.append("→".join(keep).strip() + ("" if keep[-1] == parts[-1] else " → дальше как по пачкам"))
    t = ". ".join(out)
    if not t: t = fight(b, False, lvl) if boss else "Основные умения: " + ", ".join(g for g, _ in b["stages"][0][2][:3])
    return t[:1].upper() + t[1:]


def todo(c, key, b, bases):
    """Несделанное по сборке на этом уровне: [(вид, ключ, что сделать, пояснение)], сначала самое свежее."""
    lvl, st, out = max(1, c["lvl"]), b["stages"], []
    def add(k, t, n=""):
        if k not in c.get("did", ()): out.append(("build", k, t, n))
    ready = [s for s in st if s[0] <= lvl][-2:][::-1]                        # этот этап и прошлый
    for l, _, gems, _ in ready[:1]:
        for g, sup in gems: add(f"{key}:{l}:{g}", "Вставь камень: " + g, "Поддержки: " + sup if sup else "")
    for l, t in TIPS.items():
        if l <= lvl < l + 8: add(f"t:{l}", t)
    for w in () if bare(key, lvl) else WEAPON.get(near(key), WEAPON[key.rstrip("23")]):
        n = max(((l, x) for x, l in bases[w].items() if l <= lvl), default=None)
        if n and n[0] > 1 and lvl - n[0] < 5: add("w:" + n[1], "Посмотри у торговца: " + n[1], b["gear"])
    l = max((l for l in FLASK if l <= lvl), default=0)
    if l and lvl - l < 7: add(f"f:{l}", f"Смени флаконы: {FLASK[l]} флакон", "Жизнь и мана")
    for l, _, gems, _ in ready[1:]:
        for g, sup in gems: add(f"{key}:{l}:{g}", "Вставь камень: " + g, "Поддержки: " + sup if sup else "")
    return out
