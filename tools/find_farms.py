#!/usr/bin/env python3
"""AOEStar farm finder.

Reads Polestar's reference data (data/forever/*.json, built by
`forge data fetch` + `forge data build`) and finds AOE farm spots: tight
packs of hostile, non-elite, non-rare mobs of about the same level.
Each spot is paired with the quests whose kill or loot objectives are
those mobs, so a farm session also finishes quests.

Everything it writes comes from the data: mob ids, levels, spawn points,
respawn timers and quest ids. Nothing is typed in by hand.

    python3 aoestar/tools/find_farms.py            # writes aoestar/farms/farms.json
    python3 aoestar/tools/find_farms.py --print    # also a table on stdout
"""
import argparse
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

# The pack (this folder's parent) and the Polestar checkout whose data it
# reads: POLESTAR_ROOT, else the folder above the pack (AOEStar inside a
# Polestar fork).
PACK = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROOT = os.path.abspath(os.environ.get("POLESTAR_ROOT") or os.path.join(PACK, ".."))
DATA = os.path.join(ROOT, "data", "forever")

ALLIANCE_RACES = 1 | 4 | 8 | 64     # Human, Dwarf, Night Elf, Gnome
HORDE_RACES = 2 | 16 | 32 | 128     # Orc, Undead, Tauren, Troll
MAX_DROPPERS = 20                   # an item more mobs drop than this is loot, not a quest item
QUEST_LEVEL_SLACK = 5               # a quest pairs with a farm within this many levels of its mobs


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def quest_side(q, npcs):
    races = q.get("races")
    if not races:
        # No race limit: the side whose NPC gives it (a city's quests are its side's).
        sides = {(npcs.get(str(n)) or {}).get("faction") for n in q["start"]["npc"]}
        if sides == {"A"}:
            return "Alliance"
        if sides == {"H"}:
            return "Horde"
        return "both"
    a, h = bool(races & ALLIANCE_RACES), bool(races & HORDE_RACES)
    return "both" if a and h else "Alliance" if a else "Horde" if h else "both"


def zone_of(world_x, world_y, continent, frames, zones, npc_ids, npcs):
    """The zone the pack is in. Map frames are rectangles that overlap their
    neighbours, so only the zones Polestar's data files the pack's own mobs
    under, with one of their filed spawn points near it, are candidates."""
    candidates = {k for n in npc_ids for k in (npcs[n].get("spawns") or {})}
    best = None
    for map_id, fr in frames.items():
        z = zones.get(map_id)
        if map_id not in candidates or not z or z.get("type") != 3 or fr.get("c") != continent:
            continue
        # Map frames: left/right are world Y, top/bottom world X.
        w, h = fr["left"] - fr["right"], fr["top"] - fr["bottom"]
        if w <= 0 or h <= 0:
            continue
        px = (fr["left"] - world_y) / w * 100
        py = (fr["top"] - world_x) / h * 100
        if 0 <= px <= 100 and 0 <= py <= 100:
            near = min(((p[0] - px) ** 2 + (p[1] - py) ** 2
                        for n in npc_ids
                        for p in ((npcs[n].get("spawns") or {}).get(map_id) or {}).get("pts", [])),
                       default=float("inf"))
            if near >= 25:  # no filed spawn within 5 map percent
                continue
            # Spawns on a border are filed under both zones: take the zone the
            # point lies deeper inside.
            margin = min(px, 100 - px, py, 100 - py)
            if best is None or margin > best[0]:
                best = (margin, int(map_id), z["name"], round(px, 1), round(py, 1))
    return best


# --- Forever's new zones -----------------------------------------------------
#
# The public data pack has almost no spawns in Forever's own zones
# (Riverglades, Shen'dralas, Mount Hyjal, Zephras Isle): Polestar reads those
# from the game client's quest database and from players' recordings, which a
# build server does not have. Polestar's compiled guides carry what they
# found, though: every kill and loot goal's spawn spots (`spotsPacked`: x, y,
# z, radius in yards, spawn count, alt, level) and every quest's giver and
# hand-in. Those are read here.

GUIDE_FILES = ["addon/Polestar_Guides/Guides.lua", "addon/Polestar_Guides_Alliance/Guides.lua",
               "addon/Polestar_Guides_Horde/Guides.lua", "addon/Polestar/Experimental/Guides.lua"]
MAX_PACK_RADIUS = 50  # yards: a spot wider than this is a spread-out area, not a pack
FIELD = re.compile(r'(\w+) = ("(?:[^"\\]|\\.)*"|-?[\d.]+|true)')


def goal_fields(line):
    out = {}
    for k, v in FIELD.findall(line):
        if k in out:  # the goal's own fields come first (fromNpcs repeat npc/npcName)
            continue
        out[k] = v[1:-1] if v.startswith('"') else (True if v == "true" else float(v))
    return out


def zone_names():
    """Map id -> zone name, from the `zone <Name>` header of each Polestar
    guide whose compiled goals sit mostly on that map."""
    names = {}
    for dirpath, _dirs, files in os.walk(os.path.join(ROOT, "guides", "forever")):
        for fn in files:
            if not fn.endswith(".guide"):
                continue
            gid = zone = None
            with open(os.path.join(dirpath, fn), encoding="utf-8") as f:
                for line in f:
                    if line.startswith("guide "):
                        gid = line.split()[1]
                    elif line.startswith("zone ") and not line.startswith("zone map"):
                        zone = line[5:].strip()
                        break
            if gid and zone:
                names[gid] = zone
    return names


def forever_farms(known_maps, min_mobs):
    guide_zone = zone_names()
    goals, accepts, turnins, group_quests = [], {}, {}, set()
    map_votes = defaultdict(Counter)
    for rel in GUIDE_FILES:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        guide = None
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.search(r'\bid = "((?:forever|polestar-experimental)/[^"]+)"', line)
                if m and "t = " not in line:
                    guide = m.group(1)
                if 't = "' not in line:
                    continue
                g = goal_fields(line)
                if "map" not in g:
                    continue
                mp = str(int(g["map"]))
                if mp in known_maps:
                    continue
                g["guide"], g["map"] = guide, mp
                map_votes[mp][guide_zone.get(guide)] += 1
                t, q = g.get("t"), g.get("quest")
                if t == "accept" and q:
                    accepts.setdefault(int(q), g)
                    if "group = {" in line:
                        group_quests.add(int(q))
                elif t == "turnin" and q:
                    turnins.setdefault(int(q), g)
                elif t in ("kill", "collect") and g.get("spotsPacked") and q:
                    goals.append(g)
    map_name = {mp: next((z for z, _ in c.most_common() if z), None) for mp, c in map_votes.items()}

    def side_of(guide):
        return "Alliance" if "/alliance/" in guide else "Horde" if "/horde/" in guide else "both"

    # Each quest's objectives (by their index) and where each is done.
    objectives = defaultdict(dict)
    for g in goals:
        objectives[int(g["quest"])][int(g.get("oi") or 1)] = g

    spots = []
    for g in goals:
        if g.get("fromRank") or int(g["quest"]) in group_quests:
            continue  # elites and group quests: not solo AOE work
        if g.get("fromFaction"):
            continue  # a source friendly to a side (a fort's poachers): not a pack to pull
        if g["t"] == "kill":
            mob = (int(g["npc"]), g.get("target")) if g.get("npc") else None
        else:
            mob = (int(g["fromId"]), g.get("from")) if g.get("fromKind") == "npc" and g.get("fromId") else None
        if not mob:
            continue
        for raw in g["spotsPacked"].split(";"):
            p = raw.split(",") + [""] * 7
            if not p[3] or not p[4]:
                continue
            x, y, r, n = float(p[0]), float(p[1]), float(p[3]), int(float(p[4]))
            lvl = int(float(p[6])) if p[6] else int(g.get("lvl") or 0)
            if n >= min_mobs and r <= MAX_PACK_RADIUS and lvl:
                spots.append((g["map"], x, y, r, n, lvl, mob, g))

    # Which side a mob is hostile to: the sides whose guides send players to
    # kill it or loot it (a fort's Rog'mar Poachers are only Alliance work).
    sides = defaultdict(set)
    for g in goals:
        nid = g.get("npc") if g["t"] == "kill" else g.get("fromId")
        if nid:
            sides[int(nid)].add(side_of(g["guide"]))
    hostile_to = {nid: "both" if "both" in ss or len(ss) == 2 else next(iter(ss)) for nid, ss in sides.items()}

    # Spots of different goals at one place (within 1.5 map percent) are one farm.
    spots.sort(key=lambda s: -s[4])
    merged = []
    for s in spots:
        for f in merged:
            if f["map"] == s[0] and (f["x"] - s[1]) ** 2 + (f["y"] - s[2]) ** 2 <= 1.5 ** 2:
                f["parts"].append(s)
                break
        else:
            merged.append({"map": s[0], "x": s[1], "y": s[2], "parts": [s]})

    farms = []
    for f in merged:
        mobs, quest_goals = {}, defaultdict(list)
        for _mp, _x, _y, _r, n, lvl, (nid, name), g in f["parts"]:
            if nid not in mobs or mobs[nid]["count"] < n:
                mobs[nid] = {"id": nid, "name": name, "count": n, "level": [lvl - 1, lvl],
                             "hostileTo": hostile_to[nid]}
            quest_goals[int(g["quest"])].append(g)
        lvls = [lv for m in mobs.values() for lv in m["level"]]
        quests_here = []
        for qid, gs in sorted(quest_goals.items()):
            acc, tin = accepts.get(qid), turnins.get(qid)
            here = {int(g.get("oi") or 1) for g in gs}
            if not acc or not tin or set(objectives[qid]) - here:
                continue  # no giver or hand-in known, or part of it is done elsewhere
            quests_here.append({
                "id": qid, "title": acc.get("title"), "level": int(acc.get("qlvl") or 0),
                "minLevel": int(acc.get("minLevel") or 0), "side": side_of(acc["guide"]),
                "accept": {"map": acc["map"], "x": acc["x"], "y": acc["y"]},
                "turnin": {"map": tin["map"], "x": tin["x"], "y": tin["y"]},
                "objectives": [{"oi": int(g.get("oi") or 1), "kind": g["t"],
                                "id": int(g["npc"] if g["t"] == "kill" else g["item"]),
                                "name": g.get("target") if g["t"] == "kill" else g.get("itemName"),
                                "count": int(g.get("count") or 1)}
                               for g in sorted({int(g.get("oi") or 1): g for g in gs}.values(),
                                               key=lambda g: int(g.get("oi") or 1))],
            })
        farms.append({
            "zone": map_name.get(f["map"]) or f'map {f["map"]}',
            "map": int(f["map"]),
            "x": round(f["x"], 1),
            "y": round(f["y"], 1),
            "frame": "live",
            "mobLevels": [min(lvls), max(lvls)],
            "playerLevels": [min(lvls) + 1, max(lvls) + 4],
            "packSize": max(m["count"] for m in mobs.values()),
            "respawnSeconds": None,
            "mobs": sorted(mobs.values(), key=lambda m: -m["count"]),
            "quests": quests_here,
            "source": "polestar-guides",
        })
    return farms


# --- The video's spots ---------------------------------------------------------
#
# aoestar/video/spots.json lists the farms the video recommends, by zone and
# the reference data's mob names. Each is placed here: its mobs' spawns are
# clustered into camps and the camp nearest the named place is taken. The
# other faction's NPCs count as mobs for one side (Hillsbrad's farmers are
# Horde work), never for both.

VIDEO_RADIUS = 45.0     # yards: a mage gathers a wider pull than the scan's packs
VIDEO_MIN_MOBS = 4


def video_spots(npcs, spawnz, frames, zones, quests, quests_by_mob, forever):
    path = os.path.join(PACK, "video", "spots.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        spots = json.load(f)["spots"]
    zone_id = {z["name"]: k for k, z in zones.items() if z.get("type") == 3}
    by_name = defaultdict(list)
    for k, n in npcs.items():
        by_name[n["name"].lower()].append(k)
    out = []
    for sp in spots:
        entry = {k: sp[k] for k in ("id", "side", "levels", "zone", "priority", "place", "tip", "video") if k in sp}
        entry["farms"] = []
        want = {m.lower() for m in sp.get("mobs", [])}
        if sp.get("unplaced") or not want:
            entry["unplaced"] = sp.get("unplaced") or "no mobs named"
            out.append(entry)
            continue
        if sp["zone"] not in zone_id:
            # Forever's new zones: the packs from Polestar's guide spots.
            camps = [f for f in forever if f["zone"] == sp["zone"]
                     and any(m["name"].lower() in want for m in f["mobs"])]
            camps.sort(key=lambda f: -max(m["count"] for m in f["mobs"] if m["name"].lower() in want))
            for f in camps[: sp.get("spots", 1)]:
                mobs = [dict(m, hostileTo=sp["side"]) for m in f["mobs"] if m["name"].lower() in want]
                lv = [x for m in mobs for x in m["level"]]
                entry["farms"].append(dict(f, mobs=mobs, packSize=max(m["count"] for m in mobs),
                                           mobLevels=[min(lv), max(lv)],
                                           quests=[q for q in f["quests"]
                                                   if all(o["kind"] != "kill" or o["name"].lower() in want
                                                          for o in q["objectives"])]))
            if not entry["farms"]:
                entry["unplaced"] = "no pack of these mobs in Polestar's guide spots"
            out.append(entry)
            continue
        map_id = zone_id[sp["zone"]]
        fr = frames.get(map_id)
        ids, missing = [], []
        for name in sp["mobs"]:
            found = [k for k in by_name.get(name.lower(), []) if map_id in npcs[k]["spawns"]]
            (ids.extend(found) if found else missing.append(name))
        hostile = {}
        for k in ids:
            fac = npcs[k].get("faction")
            side = "both" if fac is None else "Horde" if fac == "A" else "Alliance" if fac == "H" else None
            if side and (sp["side"] == "both" or side in ("both", sp["side"])):
                hostile[int(k)] = side
        pts = []
        for k in hostile:
            for cont, x, y, _z, respawn in spawnz.get(str(k), []):
                if cont != fr["c"]:
                    continue
                px = (fr["left"] - y) / (fr["left"] - fr["right"]) * 100
                py = (fr["top"] - x) / (fr["top"] - fr["bottom"]) * 100
                if 0 <= px <= 100 and 0 <= py <= 100:
                    pts.append((x, y, px, py, k, respawn))
        r2 = VIDEO_RADIUS ** 2
        cands = []
        for i, (x, y, *_rest) in enumerate(pts):
            members = [j for j, p in enumerate(pts) if (p[0] - x) ** 2 + (p[1] - y) ** 2 <= r2]
            spots_n = len({(round(pts[j][0] / 2), round(pts[j][1] / 2)) for j in members})
            if spots_n >= VIDEO_MIN_MOBS:
                cands.append((spots_n, i, members))
        if cands:
            best_n = max(c[0] for c in cands)
            good = [c for c in cands if c[0] >= max(VIDEO_MIN_MOBS, best_n * 0.5)]
            near = sp.get("near")
            if near:
                good.sort(key=lambda c: (pts[c[1]][2] - near[0]) ** 2 + (pts[c[1]][3] - near[1]) ** 2)
            else:
                good.sort(key=lambda c: -c[0])
            chosen = []
            for c in good:
                x, y = pts[c[1]][:2]
                if all((pts[o[1]][0] - x) ** 2 + (pts[o[1]][1] - y) ** 2 >= 120 ** 2 for o in chosen):
                    chosen.append(c)
                if len(chosen) >= sp.get("spots", 1):
                    break
            for count, _i, members in chosen:
                per = defaultdict(set)
                for j in members:
                    per[pts[j][4]].add((round(pts[j][0] / 2), round(pts[j][1] / 2)))
                mob_list = sorted(per, key=lambda k: -len(per[k]))
                lv = [npcs[str(k)]["level"] for k in mob_list] + \
                     [npcs[str(k)].get("levelMax", npcs[str(k)]["level"]) for k in mob_list]
                qids = sorted(q for q in {q for k in mob_list for q in quests_by_mob.get(k, ())}
                              if str(q) in quests and not quests[str(q)]["title"].startswith("<")
                              and min(lv) - QUEST_LEVEL_SLACK <= (quests[str(q)]["level"] or -99) <= max(lv) + QUEST_LEVEL_SLACK)
                resp = sorted(pts[j][5] for j in members)
                entry["farms"].append({
                    "zone": sp["zone"], "map": int(map_id),
                    "x": round(sum(pts[j][2] for j in members) / len(members), 1),
                    "y": round(sum(pts[j][3] for j in members) / len(members), 1),
                    "frame": "era", "mobLevels": [min(lv), max(lv)],
                    "playerLevels": list(sp["levels"]), "packSize": count,
                    "respawnSeconds": round(resp[len(resp) // 2]),
                    "mobs": [{"id": k, "name": npcs[str(k)]["name"], "count": len(per[k]),
                              "level": [npcs[str(k)]["level"], npcs[str(k)].get("levelMax", npcs[str(k)]["level"])],
                              "hostileTo": hostile[k]} for k in mob_list],
                    "quests": [{"id": q, "title": quests[str(q)]["title"], "level": quests[str(q)]["level"],
                                "minLevel": quests[str(q)]["minLevel"], "side": quest_side(quests[str(q)], npcs)}
                               for q in qids],
                    "source": "video",
                })
        if missing:
            entry["missingMobs"] = missing
        if not entry["farms"]:
            entry["unplaced"] = ("no mob of these names in " + sp["zone"]) if not hostile else "no camp of 4 or more"
        out.append(entry)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--radius", type=float, default=35.0,
                    help="pull radius in yards: mobs within it count as one pack (default 35)")
    ap.add_argument("--spacing", type=float, default=140.0,
                    help="two farms are at least this far apart (default 140 yd)")
    ap.add_argument("--min-mobs", type=int, default=8, help="smallest pack worth listing (default 8)")
    ap.add_argument("--level-spread", type=int, default=2,
                    help="mobs within this many levels of the pack's centre mob join it (default 2)")
    ap.add_argument("--min-level", type=int, default=10)
    ap.add_argument("--max-level", type=int, default=60)
    ap.add_argument("--out", default=os.path.join(PACK, "farms", "farms.json"))
    ap.add_argument("--print", action="store_true")
    args = ap.parse_args()

    npcs = load("npcs.json")
    spawnz = load("spawnz.json")["npc"]
    frames = load("map-frames.json")["era"]
    zones = load("zones.json")
    quests = load("quests.json")
    items = load("items.json")

    # Mobs only a world event brings (the Scourge Invasion's): every quest they
    # serve, by a kill or by an item they drop, is an event quest.
    event_links, normal_links = set(), set()
    for q in quests.values():
        bucket = event_links if q.get("event") else normal_links
        for o in q["objectives"]:
            if o["type"] == "kill" and o.get("id"):
                bucket.add(o["id"])
            elif o["type"] == "item" and o.get("id"):
                drops = ((items.get(str(o["id"])) or {}).get("drops", {}).get("npc") or {})
                bucket.update(int(d) for d in drops)
    event_mobs = event_links - normal_links

    # Eligible mobs: hostile to both sides, normal rank, not rare, in range.
    mobs = {}
    for sid, n in npcs.items():
        if n.get("faction") is not None or n.get("rank") is not None:
            continue
        if int(sid) in event_mobs:
            continue
        if "rare" in (n.get("roles") or []) or n.get("instances"):
            continue
        lo, hi = n["level"], n.get("levelMax", n["level"])
        if hi < args.min_level or lo > args.max_level:
            continue
        mobs[int(sid)] = n

    # Every spawn of those mobs, per continent: (x, y, npc, respawn seconds).
    pts = defaultdict(list)
    for sid, rows in spawnz.items():
        nid = int(sid)
        if nid not in mobs:
            continue
        for cont, x, y, _z, respawn in rows:
            if cont in (0, 1):
                pts[cont].append((x, y, nid, respawn))

    # Quests a mob serves: kill objectives, and items it drops for item objectives.
    quests_by_mob = defaultdict(set)
    for q in quests.values():
        for o in q["objectives"]:
            if o["type"] == "kill" and o.get("id"):
                quests_by_mob[o["id"]].add(q["id"])
            elif o["type"] == "item" and o.get("id"):
                it = items.get(str(o["id"]))
                droppers = (it or {}).get("drops", {}).get("npc") or {}
                # A quest item, not world loot (Linen Cloth drops from 700+ mobs).
                if len(droppers) > MAX_DROPPERS:
                    continue
                for dropper in droppers:
                    quests_by_mob[int(dropper)].add(q["id"])

    r2 = args.radius ** 2
    candidates = []
    for cont, plist in pts.items():
        # Grid buckets for neighbour lookups.
        cell = args.radius
        grid = defaultdict(list)
        for i, (x, y, _n, _r) in enumerate(plist):
            grid[(int(x // cell), int(y // cell))].append(i)
        for i, (x, y, nid, _r) in enumerate(plist):
            centre_lvl = mobs[nid]["level"]
            gx, gy = int(x // cell), int(y // cell)
            members = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for j in grid.get((gx + dx, gy + dy), ()):
                        x2, y2, n2, _ = plist[j]
                        if (x - x2) ** 2 + (y - y2) ** 2 > r2:
                            continue
                        if abs(mobs[n2]["level"] - centre_lvl) > args.level_spread:
                            continue
                        members.append(j)
            # Two mob types can share a spawn point (one or the other is up):
            # the pack is the number of distinct points, not of rows.
            spots = len({(round(plist[j][0] / 2), round(plist[j][1] / 2)) for j in members})
            if spots >= args.min_mobs:
                candidates.append((spots, cont, i, members))

    candidates.sort(key=lambda c: -c[0])
    kept = []
    spacing2 = args.spacing ** 2
    for count, cont, i, members in candidates:
        x, y = pts[cont][i][:2]
        if any(k[1] == cont and (pts[cont][k[2]][0] - x) ** 2 + (pts[cont][k[2]][1] - y) ** 2 < spacing2
               for k in kept):
            continue
        kept.append((count, cont, i, members))

    farms = []
    for count, cont, i, members in kept:
        cx = sum(pts[cont][j][0] for j in members) / len(members)
        cy = sum(pts[cont][j][1] for j in members) / len(members)
        per_mob = defaultdict(int)
        respawns = []
        for j in members:
            per_mob[pts[cont][j][2]] += 1
            respawns.append(pts[cont][j][3])
        mob_list = sorted(per_mob.items(), key=lambda kv: -kv[1])
        where = zone_of(cx, cy, cont, frames, zones, [str(n) for n, _ in mob_list], npcs)
        if not where:
            continue
        _margin, map_id, zone_name, px, py = where
        levels = [mobs[n]["level"] for n, _ in mob_list] + \
                 [mobs[n].get("levelMax", mobs[n]["level"]) for n, _ in mob_list]
        qids = sorted(q for q in {q for n, _ in mob_list for q in quests_by_mob.get(n, ())}
                      if str(q) in quests
                      and not quests[str(q)]["title"].startswith("<")
                      and min(levels) - QUEST_LEVEL_SLACK <= (quests[str(q)]["level"] or -99) <= max(levels) + QUEST_LEVEL_SLACK)
        farms.append({
            "zone": zone_name,
            "map": map_id,
            "x": px,
            "y": py,
            "mobLevels": [min(levels), max(levels)],
            # A mage pulls a pack about 2-4 levels under them most safely.
            "playerLevels": [min(levels) + 1, max(levels) + 4],
            "packSize": count,
            "respawnSeconds": round(sorted(respawns)[len(respawns) // 2]),
            "frame": "era",
            "mobs": [{"id": n, "name": mobs[n]["name"], "count": c,
                      "level": [mobs[n]["level"], mobs[n].get("levelMax", mobs[n]["level"])]}
                     for n, c in mob_list],
            "quests": [{"id": q, "title": quests[str(q)]["title"], "level": quests[str(q)]["level"],
                        "minLevel": quests[str(q)]["minLevel"], "side": quest_side(quests[str(q)], npcs)}
                       for q in qids if str(q) in quests],
            "source": "data",
        })

    forever = forever_farms({str(k) for k in frames}, args.min_mobs)
    farms.extend(forever)
    video = video_spots(npcs, spawnz, frames, zones, quests, quests_by_mob, forever)
    farms.sort(key=lambda f: (f["mobLevels"][0], -f["packSize"]))
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    meta = load("meta.json")
    with open(os.path.join(ROOT, "package.json"), encoding="utf-8") as f:
        polestar_version = json.load(f).get("version")
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({
            "about": "Generated by the AOEStar pack's tools/find_farms.py from Polestar's reference data. Do not edit: rerun the tool.",
            # What the farms were found in: Polestar's version and its data's sources
            # (no build time, so the file only changes when the data does).
            "polestar": polestar_version,
            "sources": [{"name": s.get("name"), "revision": s.get("revision"), "license": s.get("license")}
                        for s in meta.get("sources", [])],
            "settings": {"radius": args.radius, "spacing": args.spacing, "minMobs": args.min_mobs,
                         "levelSpread": args.level_spread},
            "farms": farms,
            "video": video,
        }, f, indent=1, ensure_ascii=False)
        f.write("\n")

    if args.print:
        for fm in farms:
            names = ", ".join(f'{m["name"]} x{m["count"]}' for m in fm["mobs"][:3])
            print(f'{fm["mobLevels"][0]:>2}-{fm["mobLevels"][1]:<2} {fm["packSize"]:>3} mobs '
                  f'{fm["respawnSeconds"] or 0:>4}s  {fm["zone"]} {fm["x"]},{fm["y"]}  [{names}]  '
                  f'quests: {len(fm["quests"])}')
    placed = sum(1 for v in video if v["farms"])
    print(f"{len(farms)} farms and {placed} of {len(video)} video spots written to "
          f"{os.path.relpath(args.out, PACK)}", file=sys.stderr)
    for v in video:
        if v.get("unplaced") or v.get("missingMobs"):
            print(f'video spot {v["id"]}: {v.get("unplaced") or ""} {("missing mobs: " + ", ".join(v["missingMobs"])) if v.get("missingMobs") else ""}',
                  file=sys.stderr)


if __name__ == "__main__":
    main()
