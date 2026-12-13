"""Почему персонаж умирает и пора ли на карты выше. Считает по журналу игры и записанным вещам."""
import gear
from bosses import BOSS, RES, resist
from market import life
LET = {"о": "fire", "х": "cold", "м": "light", "т": "chaos"}; DAT = {"fire": "огню", "cold": "холоду", "light": "молнии", "chaos": "хаосу"}


def reasons(c, zone, key, cls, act):
    """[(вес, что не так, что сделать)], сначала главное. zone — (id, имя, …, уровень) или None для карты."""
    lvl, zl, g, out = max(1, c["lvl"]), (zone[3] if zone else c.get("zlvl", 0)), c.get("gear", {}), []; boss = BOSS.get(zone[0], ()) if zone else ()
    if not c.get("est") and zl - lvl >= 2: out.append((3 * (zl - lvl), f"Уровень: ты {lvl}, зона {zl}", f"Пройди ещё раз прошлые зоны и набери {zl - lvl - 1 or 1} ур."))
    worn = gear.worn(g); bad = gear.wrong(key, g) if key else None; arm = g.get("Оружие")
    if bad: out.append((14, "Оружие не для этой сборки", bad))
    elif arm and not (key and gear.bare(key, lvl)) and arm["rar"] != "Уникальный" and lvl - arm["req"].get("lvl", 1) >= 8: out.append((lvl - arm["req"].get("lvl", 1), f"Оружие старое: {arm['req'].get('lvl', 1)} ур.", f"Возьми новое, ближе к {lvl} ур. Слабый урон затягивает бой"))
    if len(worn) < 4: return sorted(out, key=lambda q: -q[0]), False
    t = gear.total(g, c["done"], act); own = {LET[d] for b in boss for d in b[1] if d in LET}
    for k in ("fire", "cold", "light", "chaos"):
        if k == "chaos" and k not in own: continue
        n = 75 if zl >= 65 and k != "chaos" else resist(zl) if k in own and k != "chaos" else gear.need(lvl) if k != "chaos" else 0 if zl < 33 else 20; v = round(t.get(k, 0))
        if v < n: out.append(((n - v) / 4 + (5 if k in own else 0), f"Сопротивление {DAT[k]}: {v}%, нужно {n}%", "Этим бьёт здешний босс. Ищи на кольцах, амулете и броне" if k in own else "Ищи на кольцах, амулете и броне"))
    slots = sum(s in worn for s in ("Шлем", "Нагрудник", "Перчатки", "Сапоги", "Пояс", "Амулет", "Кольцо 1", "Кольцо 2")); hp, want = round(t.get("life", 0)), round(life(lvl) * slots * .6)
    if slots and hp < want and not t.get("es", 0) > 2 * want: out.append((10 * (want - hp) / want, f"Здоровья с вещей: +{hp}, хорошо бы от +{want}", "Ищи «к максимуму здоровья» на каждой вещи"))
    b = g.get("Сапоги")
    if b and not b["st"].get("speed"): out.append((4, "Сапоги без скорости бега", "Со скоростью проще уходить от ударов"))
    return sorted(out, key=lambda q: -q[0]), True


# --- карты
tier = lambda e: max(1, e["l"] - 64)
def ok(e): return e.get("ok", not e.get("x") and e["sec"] >= 120)
def run_of(c): return next((e for e in reversed(c.get("maps", ())) if e["s"] == c["run"][0]), None) if c.get("run") else None
def ended(c): return [e for e in c.get("maps", ()) if not (c.get("run") and c["run"][0] == e["s"])]


def ready(c, act=7):
    """Совет про ступень: (вид: up, stay, down, wait; строка)."""
    M = ended(c)[-5:]
    if len(M) < 3: return "wait", f"Пройди ещё карт: {3 - len(M)}, и скажу, пора ли на ступень выше"
    t = max(tier(e) for e in M[-3:]); last = [e for e in M if tier(e) == t]; bad, d = sum(not ok(e) for e in last), sum(e["d"] for e in last)
    if bad >= 2 or d >= 3: return "down", f"Ступень {t} пока тяжела: смертей {d}, не пройдено {bad} из {len(last)}." + (f" Вернись на {t - 1}" if t > 1 else " Сначала подтяни вещи")
    if len(last) < 3 or bad or d > 1: return "stay", f"Пока оставайся на ступени {t}: пройди хотя бы три карты подряд почти без смертей"
    if t >= 15: return "stay", "Ты уже на верхних ступенях"
    n = t + 1; g = c.get("gear", {}); s = gear.total(g, c["done"], act); lack = [f"{DAT[k]} {round(s.get(k, 0))}%" for k in ("fire", "cold", "light") if s.get(k, 0) < 75]; need = 60 if n > 10 else 40 if n > 5 else 0
    if len(gear.worn(g)) < 4: return "up", f"Можно на ступень {n}. Запиши вещи, и проверю сопротивления"
    if s.get("chaos", 0) < need: lack.append(f"хаосу {round(s.get('chaos', 0))}%, нужно {need}%")
    if lack: return "stay", f"Карты идут легко, но до ступени {n} подними сопротивления: " + ", ".join(lack)
    return "up", f"Пора на ступень {n}: последние карты пройдены почти без смертей, сопротивления в порядке"
