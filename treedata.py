"""Из данных poe2db собирает древо для помощника: узлы, связи, номера и путь каждой сборки. Нужен make_tree.py и fresh.py."""
import collections, json, os, re
clean = lambda s: re.sub(r"<[^>]+>|[{}]", "", re.sub(r"\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]", r"\1", s)).replace("\n", " / ")
RADII = (0, 82, 162, 335, 493, 662, 846, 248, 1086, 1326)
FILES = {"Воин": "Warrior", "Охотница": "Ranger", "Копейщица": "Huntress", "Ведьма": "Witch", "Чародейка": "Sorceress", "Наёмник": "Mercenary", "Монах": "Monk", "Тень": "Shadow", "Друид": "Druid", "Дуэлянт": "Duelist"}


def kind(n):
    return "s" if "classStartIndex" in n or n.get("isAscendancyStart") else "k" if n.get("isKeystone") else "n" if n.get("isNotable") else "j" if n.get("isJewelSocket") else "a" if n.get("isGenericAttribute") else ""


# Узлы, которые русская игра пока показывает служебной строкой
RAW = {"Shadow1Notable6": "First Blood", "Shadow1Notable4": "Marked for Death", "Shadow1Notable3": "Lethal Venom"}
title = lambda n: next((v for q, v in RAW.items() if "DNT" in n["name"] and q in n["name"]), clean(n["name"]))


def build(data, planner):
    """(древо, {сборка: [номера узлов, которых в древе больше нет]})"""
    N, G = data["nodes"], data["groups"]; ID = {n["id"]: k for k, n in N.items() if n.get("id")}; A = collections.defaultdict(set)
    for k, n in N.items():
        for o in n["out"] + n["in"]:
            if "root" not in (k, o) and o in N: A[k].add(o); A[o].add(k)
    plans, lost = {}, {}
    for cls, f in FILES.items():
        for name in sorted(q for q in os.listdir(planner) if re.fullmatch(f + r"(-\d+b?)?\.build", q)):           # «b» в конце: древо после перехода на другую игру
            key = cls + name[len(f):-6].lstrip("-")
            with open(os.path.join(planner, name), encoding="utf8") as h: P = json.load(h)["passives"]
            plans[key] = [[ID[q["id"]], q["level_interval"][0], q.get("weapon_set", 0)] for q in P if q["id"] in ID]
            if len(plans[key]) < len(P): lost[key] = [q["id"] for q in P if q["id"] not in ID]
    used = {q[0] for p in plans.values() for q in p}
    keep = {k for k, n in N.items() if k != "root" and (k in used or (n.get("name") and not n.get("isMastery") and not n.get("isBlighted") and not n.get("unlockConstraint") and not n.get("ascendancyName", "").startswith(("Templar", "Marauder")) and (A[k] or "classStartIndex" in n)))}
    nodes = {k: [round(N[k]["x"]), round(N[k]["y"]), kind(N[k]), title(N[k]), "; ".join(map(clean, N[k]["stats"])), N[k].get("ascendancyName", "")] for k in sorted(keep, key=int)}; edges = []
    for a in sorted(keep, key=int):
        for b in sorted(A[a], key=int):
            if int(a) >= int(b) or b not in keep or N[a].get("ascendancyName") != N[b].get("ascendancyName"): continue
            p, q = N[a], N[b]; e = [a, b]
            if p["group"] == q["group"] and p["orbit"] == q["orbit"] and p["orbit"]:            # соседи по кругу соединены дугой
                g = G[str(p["group"])]; e += [round(g["x"]), round(g["y"]), RADII[p["orbit"]]]
            edges.append(e)
    return {"nodes": nodes, "edges": edges, "plans": plans, "ids": {n["id"]: k for k, n in N.items() if k in keep and n.get("id")}}, lost


def torn(tree):
    """{сборка: узлы, до которых путь сборки больше не доходит}"""
    L, out = collections.defaultdict(set), {}
    for e in tree["edges"]: L[e[0]].add(e[1]); L[e[1]].add(e[0])
    for k, p in tree["plans"].items():
        have, off = set(), []
        for q in p:
            n = tree["nodes"][q[0]]
            if n[5]: continue
            if not any(x in have or tree["nodes"][x][2] == "s" for x in L[q[0]]): off.append(n[3])
            have.add(q[0])
        if off: out[k] = off
    return out
