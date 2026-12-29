"""Собирает фильтры под классы из NeverSink 1-REGULAR: сверху добавляется блок с оружием и бронёй класса.
Сам NeverSink не меняется. После его обновления запусти ещё раз:  python -X utf8 filters.py
"""
import json, os, sys
from paths import GAME
SRC = "NeverSink 1-REGULAR.filter"
BASES = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "bases.json"), encoding="utf8"))
# класс: (имя файла, оружие, броня: A броня, E уклонение, S энергощит)
CLS = {
 "Воин": ("Warrior", ["Two Hand Maces", "One Hand Maces", "Tower Shields"], "A"), "Охотница": ("Ranger", ["Bows", "Quivers", "Daggers"], "E"),
 "Копейщица": ("Huntress", ["Spears", "Bucklers", "Crossbows", "Sceptres", "Bows", "Quivers"], "E"), "Ведьма": ("Witch", ["Wands", "Foci", "Sceptres", "Staves"], "S"),
 "Чародейка": ("Sorceress", ["Staves", "Wands", "Foci", "Sceptres"], "S"), "Наёмник": ("Mercenary", ["Crossbows", "Staves"], "AES"),
 "Дуэлянт": ("Duelist", ["One Hand Swords", "Two Hand Swords", "Daggers"], "AE"), "Монах": ("Monk", ["Quarterstaves", "Spears", "Daggers", "Traps"], "ES"),
 "Тень": ("Shadow", ["Daggers", "Traps", "Staves"], "ES"), "Друид": ("Druid", ["Talismans", "Staves", "One Hand Maces", "Sceptres"], "AS")}
PROP = {"A": "BaseArmour", "E": "BaseEvasion", "S": "BaseEnergyShield"}
q = lambda l: " ".join(f'"{x}"' for x in l)


def rgb(h): return " ".join(str(int(h[i:i + 2], 16)) for i in (1, 3, 5))


def block(cls, color):
    _, weapons, arm = CLS[cls]; c = rgb(color)
    o = ["#" + "=" * 60, f"# PoE2 Helper: {CLS[cls][0]}. Campaign gear for this class, levels 1-64", "#" + "=" * 60, "",
         "Show # helper rare weapon", "\tRarity Rare", f"\tClass == {q(weapons)}", "\tAreaLevel <= 64", "\tSetFontSize 45",
         "\tSetTextColor 20 20 24 255", f"\tSetBackgroundColor {c} 255", "\tSetBorderColor 255 255 255 255", "\tPlayAlertSound 3 300", "\tPlayEffect Orange", "\tMinimapIcon 0 Orange Star", ""]
    for w in weapons:                                   # свежая база своего оружия видна, пока не появилась следующая
        lv = {}
        for n, l in BASES[w].items(): lv.setdefault(l, []).append(n)
        ks = sorted(lv)
        for i, l in enumerate(ks):
            if l > 62: continue
            top = min(64, max(ks[i + 1] if i + 1 < len(ks) else 64, l + 4))
            o += [f"Show # helper base {w} {l}", "\tRarity Normal Magic", f"\tClass == {q([w])}", f"\tBaseType == {q(lv[l])}", f"\tAreaLevel >= {max(1, l - 3)}", f"\tAreaLevel <= {top}",
                  "\tSetFontSize 40", f"\tSetTextColor {c} 255", f"\tSetBorderColor {c} 255", "\tSetBackgroundColor 20 22 27 230", ""]
    for a in arm:                                       # своя броня: цветная рамка, остальной вид от NeverSink
        o += [f"Show # helper armour {a}", "\tRarity Magic Rare", '\tClass == "Body Armours" "Boots" "Gloves" "Helmets"', f"\t{PROP[a]} > 0", "\tAreaLevel <= 64", f"\tSetBorderColor {c} 255", "\tContinue", ""]
    if "Talismans" not in weapons and cls in ("Копейщица", "Наёмник", "Монах"):   # любой талисман открывает Бросок
        o += ["Show # helper first talisman", "\tRarity Normal Magic Rare", '\tClass == "Talismans"', "\tAreaLevel <= 12", "\tSetFontSize 40", "\tSetTextColor 177 204 102 255", "\tSetBorderColor 177 204 102 255", ""]
    return "\n".join(o) + "\n"


def make(out=None):
    from build import BUILDS; out = out or GAME
    s = open(os.path.join(GAME, SRC), encoding="utf8").read(); i = s.index("\nShow ") + 1; done = []
    for cls in CLS:
        f = f"Helper {CLS[cls][0]}.filter"; done.append(f)
        with open(os.path.join(out, f), "w", encoding="utf8", newline="\n") as h: h.write(s[:i] + block(cls, BUILDS[cls]["color"]) + "\n" + s[i:])
    return done


AUTO = "Helper Auto.filter"
HIDE_AT = 70                                            # дешёвое прячем только на картах от этого уровня области


def names(text):
    """Названия, которые есть в фильтре NeverSink: другие игра не примет, и фильтр не загрузится."""
    import re; return set(re.findall(r'"([^"]+)"', text))


def priced(rows, div, known, hide=0.3):
    """Блок по ценам poe.ninja. rows: [(название, цена в сферах возвышения)], div — божественная в возвышениях.
    Дорогое (от полбожественной и от 15 возвышений) крупно, с лучом и звуком; дешевле hide на картах скрыто."""
    rows = sorted({n: v for n, v in rows if n in known and v}.items(), key=lambda r: -r[1])
    top = [n for n, v in rows if v >= max(30, div / 2)]; good = [n for n, v in rows if 15 <= v < max(30, div / 2)]; low = [n for n, v in rows if hide and v < hide]
    o = ["#" + "=" * 60, "# PoE2 Helper: prices from poe.ninja, rebuilt by the helper", "#" + "=" * 60, ""]
    if top: o += ["Show # helper price top", f"\tBaseType == {q(top)}", "\tSetFontSize 45", "\tSetTextColor 255 255 255 255", "\tSetBackgroundColor 180 20 30 255",
                  "\tSetBorderColor 255 255 255 255", "\tPlayAlertSound 6 300", "\tPlayEffect Red", "\tMinimapIcon 0 Red Star", ""]
    if good: o += ["Show # helper price good", f"\tBaseType == {q(good)}", "\tSetFontSize 42", "\tSetTextColor 20 20 24 255", "\tSetBackgroundColor 240 200 60 255",
                   "\tSetBorderColor 20 20 24 255", "\tPlayAlertSound 1 250", "\tPlayEffect Yellow", "\tMinimapIcon 1 Yellow Circle", ""]
    if low: o += ["Hide # helper price cheap on maps", f"\tBaseType == {q(low)}", f"\tAreaLevel >= {HIDE_AT}", ""]
    return "\n".join(o) + "\n", dict(top=len(top), good=len(good), low=len(low))


def auto(cls, out=None, extra=""):
    """Один фильтр на всех: внутри всегда класс нынешнего персонажа, сверху блок цен. True, если файл поменялся."""
    out = out or GAME
    try:
        s = open(os.path.join(out, f"Helper {CLS[cls][0]}.filter"), encoding="utf8").read(); p = os.path.join(out, AUTO)
        if extra: i = s.index("\nShow ") + 1; s = s[:i] + extra + "\n" + s[i:]
        if os.path.exists(p) and open(p, encoding="utf8").read() == s: return False
        with open(p, "w", encoding="utf8", newline="\n") as h: h.write(s)
        return True
    except (OSError, KeyError, ValueError): return False


if __name__ == "__main__": print("\n".join(make(*sys.argv[1:2])))
