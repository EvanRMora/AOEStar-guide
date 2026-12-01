#!/usr/bin/env python3
"""AOEStar route builder.

Turns aoestar/farms/farms.json (from find_farms.py) into Polestar guides,
one per faction, levels 10 to 60:

  * a farm step for each level window. The video's spots come first
    (aoestar/video/spots.json: its level ranges and its best picks); where
    the video names none, the best pack the scan found (pack size, respawn
    speed, quests that sync, fewer zone hops). The arrow leads to the pack;
  * the quests whose every objective is those mobs, accepted on the way
    (optional) and handed in by a step that only shows once complete;
  * the video's mage advice: prep, pulling, rotations and its talent plan,
    as notes on the steps where they apply, and the Frost respec at 26;
  * opt-in dungeon stops (`when dungeon "<Name>"`): the video's low-level
    dungeons together at 20, the rest at each dungeon's level.

Every id and coordinate comes from Polestar's data. Run from the checkout:

    python3 aoestar/tools/build_guides.py
"""
import argparse
import json
import os
import re
from collections import Counter

# The pack (this folder's parent) and the Polestar checkout whose data it
# reads: POLESTAR_ROOT, else the folder above the pack (AOEStar inside a
# Polestar fork).
PACK = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROOT = os.path.abspath(os.environ.get("POLESTAR_ROOT") or os.path.join(PACK, ".."))
DATA = os.path.join(ROOT, "data", "forever")
OUT = os.path.join(PACK, "guides")

START_LEVEL, END_LEVEL = 10, 60

# Dungeons Polestar's routes know, with the level the game tunes each to
# (client table LFGDungeons + ContentTuning). City dungeons in the other
# side's capital are left out: Polestar never offers those.
DUNGEONS = [
    ("Ragefire Chasm", 13, "Horde"),
    ("The Hall of Thanes", 13, "Alliance"),
    ("Ruins of Lordaeron", 15, "Horde"),
    ("The Deadmines", 16, None),
    ("Wailing Caverns", 17, None),
    ("Shadowfang Keep", 18, None),
    ("Blackfathom Deeps", 22, None),
    ("The Stockade", 23, "Alliance"),
    ("Razorfen Kraul", 24, None),
    ("Gnomeregan", 25, None),
    ("Excavation Site: Wetlands", 26, None),
    ("City of Dalaran", 28, None),
    ("Scarlet Monastery", 30, None),
    ("Razorfen Downs", 34, None),
    ("Uldaman", 35, None),
    ("Zul'Farrak", 42, None),
    ("Maraudon", 42, None),
    ("The Temple of Atal'Hakkar", 45, None),
    ("Blackrock Depths", 48, None),
    ("Blackrock Spire", 53, None),
    ("Dire Maul", 54, None),
    ("Stratholme", 55, None),
    ("Scholomance", 57, None),
]

# The video: at 20, run the low dungeons to 22 or 23, for a staff.
DUNGEON_BLOCK_LEVEL = 20
DUNGEON_BLOCK = {
    "Horde": ["Ragefire Chasm", "Ruins of Lordaeron", "Wailing Caverns"],
    "Alliance": ["The Hall of Thanes", "The Deadmines"],
}
STAFF_GOAL = {
    "Horde": "Staff goal: the Crescent Staff (Wailing Caverns quests).",
    "Alliance": "Staff goal: the Staff of Westfall (Deadmines quest chain), or a cheap staff from the AH.",
}

RESPEC_LEVEL = 26

# The video's advice, in AOEStar's words. (level from, level to, lines)
PREP = [
    "Gear: Stamina and Intellect over everything ('of the Eagle' from the AH); upgrade every 6 to 7 levels.",
    "Enchant every piece with Stamina or Intellect; leatherworking armor kits where they fit (+200 to 300 health and mana).",
    "Weapon: Revelation (optional, about 7 to 8g, on a weapon you keep) or +5 Intellect.",
    "Carry health potions, bandages (First Aid), mage scrolls and Stamina/Spirit food; skin beasts and sell on the AH.",
    "Legacy: Talented if you can afford it, otherwise Thrill of Adventure.",
    "Addons that help: a layer swapper (hop layers when a spot is taken) and a trainer list (What Training).",
]
PULLING = [
    "Gather with rank 1 spells: they cost little. Rank 1 Arcane Explosion keeps the pack leashed.",
    "A mob far from home resets after 10 to 15 s without damage: hit every mob about every 10 s.",
    "Always face the pack (jump-turn or strafe): hits from behind Daze you.",
    "Open with your wand or rank 1 Fireball; Polymorph casters in the middle of a camp first.",
]
ROTATIONS = [
    (10, 15, "Rotation: gather with wand and Fire Blast, 2 or 3 Arcane Explosions, Frost Nova, then spam Arcane Explosion."),
    (16, 25, "Rotation: gather, Frost Nova, Flamestrike, finish with Arcane Explosion."),
    (26, 60, "Rotation: gather, Cone of Cold if your health is high, Frost Nova (Blink if Dazed), run to the edge of "
             "Blizzard range, Blizzard as Nova ends, the second Blizzard just ahead of the pack, Cone of Cold when "
             "they close in, kite until Nova is back. Finish low ones with Flamestrike or Arcane Explosion."),
    (20, 60, "Mana Shield before every pull."),
    (26, 60, "Ice Block lets a spread pack stack up on you."),
    (40, 60, "Ice Barrier about 30 s before a pull, so it is back mid-pull. At 40, gather on your mount with a shield up."),
    (44, 60, "Train Blizzard's new rank at 44."),
]
# The video's talent plan. Names checked against Polestar's Forever mage tree
# (talents/forever/mage.json) where it lists them; "Arcane Geometry" is not
# there and stays marked.
TALENTS = [
    (10, 25, "Talents (Arcane, 10-26): 5 Improved Channeling, 3 Arcane Concentration, 2 Missile Barrage, "
             "Arcane Blast, 2 more Arcane Concentration, 2 Arcane Impact, Arcane Wrath, 1 Arcane Meditation at 26."),
    (27, 29, "Talents (Frost, 27-30): Ice Lance, finish Frost Channeling, Ice Block, start Ice Shards."),
    (30, 39, "Talents (30-40): max Ice Shards, Shatter, 1 Fingers of Frost, 1 Cold Snap; Ice Barrier at 40."),
    (40, 49, "Talents (40-50): finish Fingers of Frost, 3 Improved Cone of Cold, then Arcane: "
             "3 Arcane Resilience, 2 Wand Specialization."),
    (50, 60, "Talents (50-60): 5 Arcane Concentration, 2 Arcane Subtlety, 2 Magic Absorption, "
             "1 Arcane Geometry (name unconfirmed), 1 Arcane Meditation."),
]
RESPEC_TALENTS = ("Frost at 26: 2 Frost Warding, 3 Precision, max Improved Frost Nova, max Permafrost, "
                  "3 Improved Blizzard, 2 Frost Channeling, 2 Arctic Reach.")

ALLIANCE_RACES = 1 | 4 | 8 | 64
HORDE_RACES = 2 | 16 | 32 | 128


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def gray_level(level):
    """The highest mob level that gives no experience at this level (Classic's rule)."""
    if level <= 5:
        return 0
    if level <= 39:
        return level - level // 10 - 5
    if level <= 59:
        return level - level // 5 - 1
    return level - 9


def last_useful_level(mob_min):
    """The last player level at which a mob of mob_min still gives experience."""
    level = mob_min
    while level < END_LEVEL and gray_level(level + 1) < mob_min:
        level += 1
    return level


def zone_use():
    """How often each side's Polestar routes are in each zone."""
    use = {}
    for side in ("alliance", "horde"):
        c = Counter()
        for dirpath, _dirs, files in os.walk(os.path.join(ROOT, "guides", "forever", side)):
            for fn in files:
                if fn.endswith(".guide"):
                    with open(os.path.join(dirpath, fn), encoding="utf-8") as f:
                        for line in f:
                            m = re.match(r"\s*zone (?!map)(.+?)\s*$", line)
                            if m:
                                c[m.group(1)] += 1
        use[side.capitalize()] = c
    return use


def allowed_zone(zone, side, use):
    other = "Horde" if side == "Alliance" else "Alliance"
    # The other side's land: its routes are there three times as often as ours.
    return not (use[other][zone] >= 10 and use[other][zone] >= 3 * use[side][zone])


def side_ok(quest, side, npcs):
    races = quest.get("races")
    if races:
        return bool(races & (ALLIANCE_RACES if side == "Alliance" else HORDE_RACES))
    for n in quest["start"].get("npc", []):
        f = (npcs.get(str(n)) or {}).get("faction")
        if f in ("A", "H") and f != side[0]:
            return False
    return True


def synced_goals(quest, mob_ids, items):
    """Goal lines for the quest's objectives this pack's mobs finish, and
    whether they finish all of them. None when they finish none."""
    goals, rest = [], 0
    for idx, o in enumerate(quest["objectives"], 1):
        if o["type"] == "kill" and o.get("id") in mob_ids:
            goals.append(f'kill {o["id"]} x{o.get("count") or 1} quest {quest["id"]}.{idx} optional')
            continue
        if o["type"] == "item" and o.get("id"):
            droppers = {int(d) for d in ((items.get(str(o["id"])) or {}).get("drops", {}).get("npc") or {})}
            if droppers & mob_ids and len(droppers) <= 20:
                goals.append(f'collect {o["id"]} x{o.get("count") or 1} quest {quest["id"]}.{idx} optional')
                continue
        rest += 1
    if not goals:
        return None
    return goals, rest == 0


def for_side(f, side):
    """The farm with only the mobs this side can pull, or None."""
    mobs = [m for m in f["mobs"] if m.get("hostileTo", "both") in ("both", side)]
    if not mobs:
        return None
    if len(mobs) == len(f["mobs"]):
        return f
    lv = [x for m in mobs for x in m["level"]]
    return dict(f, mobs=mobs, packSize=max(m["count"] for m in mobs), mobLevels=[min(lv), max(lv)])


def advice(level, target, seen):
    """The video's notes that start applying between level and target, once each."""
    out = []
    for lo, hi, text in ROTATIONS + TALENTS:
        # Shown on the first step whose levels (level to target - 1) reach into its range.
        if text not in seen and lo <= max(level, target - 1) and hi >= level:
            seen.add(text)
            out.append(text)
    return out


def build(side, farms, video, quests, npcs, items, use, summary):
    pool = [g for g in (for_side(f, side) for f in farms if allowed_zone(f["zone"], side, use)) if g]
    spots = []
    for v in video:
        if v.get("unplaced") or v["side"] not in ("both", side):
            continue
        camps = [g for g in (for_side(f, side) for f in v["farms"]) if g]
        if camps:
            spots.append(dict(v, farms=camps))
    used_quests, seen = set(), set()
    steps = []
    level, zone = START_LEVEL, None
    dungeons = [d for d in DUNGEONS if d[2] in (None, side)]
    block = [d for d in dungeons if d[0] in DUNGEON_BLOCK[side]]
    dungeons = [d for d in dungeons if d[0] not in DUNGEON_BLOCK[side]]
    respec_done = False
    first = True

    def dungeon_step(name, tip):
        return "\n".join([f"step Dungeon: {name}", f'  when dungeon "{name}"', f"  tip {tip}", f'  enter "{name}"'])

    while level < END_LEVEL:
        if level >= DUNGEON_BLOCK_LEVEL and block:
            for name, tuned, _ in block:
                summary.append(("dungeon", level, name, tuned))
                steps.append(dungeon_step(name, f"Opt-in: at 20 the video runs {name} and the other low "
                                                f"dungeons to 22 or 23. {STAFF_GOAL[side]}"))
            block = []
        while dungeons and dungeons[0][1] - 2 <= level:
            name, tuned, _ = dungeons.pop(0)
            summary.append(("dungeon", level, name, tuned))
            steps.append(dungeon_step(name, f"Opt-in: {name} is tuned for level {tuned}. Worth a run or two "
                                            f"for its quests and gear; skip it to keep farming."))
        if level >= RESPEC_LEVEL and not respec_done:
            respec_done = True
            steps.append("\n".join([
                "step Respec to Frost",
                "  only Mage",
                "  tip The video's build: Arcane to 26, then Frost for Blizzard.",
                "  train class",
                f"  note {RESPEC_TALENTS}",
            ]))

        # The video's spots for this level, best first; else the scan's packs.
        # A spot may start a level early, so the route stays put rather than
        # crossing the map for one level.
        live_spots = [s for s in spots if s["levels"][0] - 1 <= level < s["levels"][1]
                      and gray_level(level + 1) < s["farms"][0]["mobLevels"][0]]
        alternatives = []
        if live_spots:
            # Best first: the video's ranking, then a spot only this side can use
            # (the video's own picks per faction), the newer level range, the bigger pack.
            live_spots.sort(key=lambda s: (-s["priority"], s["side"] == "both", -s["levels"][0],
                                           -s["farms"][0]["packSize"]))
            spot = live_spots[0]
            best = spot["farms"][0]
            target = min(spot["levels"][1], last_useful_level(best["mobLevels"][0]))
            # Hand over to a better spot of the video's when it opens.
            for s in spots:
                if s["priority"] > spot["priority"] and level < s["levels"][0] < target:
                    target = s["levels"][0]
            alternatives = [s for s in live_spots[1:] if s["id"] != spot["id"]][:2]
        else:
            spot = None
            fit = [f for f in pool if f["mobLevels"][1] <= level + 1 and f["mobLevels"][0] + 4 >= level + 1]
            if not fit:
                level += 1
                steps.append(f"step Level {level}\n  tip No tight pack for this level: quest or grind on.\n"
                             f"  level {level}")
                continue

            def score(f):
                q = sum(1 for qq in f["quests"] if qq["id"] not in used_quests)
                s = f["packSize"] * (300 / max(f.get("respawnSeconds") or 300, 60)) + 3 * q
                return s + (6 if f["zone"] == zone else 0)

            best = max(fit, key=score)
            # Stop before the pack's lowest mob turns gray.
            target = min(best["mobLevels"][0] + 4, END_LEVEL)
        if level < RESPEC_LEVEL < target:
            target = RESPEC_LEVEL
        if target <= level:
            target = level + 1

        mob_ids = {m["id"] for m in best["mobs"]}
        main = best["mobs"][0]
        live = best.get("frame") == "live"
        # Forever's own zones are named in game but not in the reference data:
        # name them by map id, in the game's live coordinates.
        zone_line = f'map {best["map"]}' if live else best["zone"]
        suffix = " live" if live else ""

        def at(pt):
            m = f' map {pt["map"]}' if str(pt["map"]) != str(best["map"]) else ""
            return f'{m} @{pt["x"]},{pt["y"]}{suffix}'

        title = spot["place"] if spot else main["name"]
        lines = [f'step AOE: {title} ({best["zone"]})', f"  zone {zone_line}"]
        names = ", ".join(m["name"] for m in best["mobs"][:3])
        respawn = ""
        if best.get("respawnSeconds"):
            secs = best["respawnSeconds"]
            respawn = f", back every {secs // 60} min" if secs >= 60 else f", back every {secs} s"
        facts = (f'{best["packSize"]} mobs ({names}), levels {best["mobLevels"][0]}-{best["mobLevels"][1]}'
                 f'{respawn}.')
        lines.append(f'  tip {spot["tip"]} {facts}' if spot else f"  tip {facts}")
        if first:
            lines += [f"  note {t}" for t in PREP + PULLING]
            first = False
        lines += [f"  note {t}" for t in advice(level, target, seen)]
        catch_up = "At 40, catch up on dungeons and quests if farming wears you out."
        if catch_up not in seen and target > 40 and level >= 39:
            seen.add(catch_up)
            lines.append(f"  note {catch_up}")
        for alt in alternatives:
            f = alt["farms"][0]
            lines.append(f'  note Also good at these levels: {alt["place"]} ({f["zone"]} {f["x"]},{f["y"]}).')
        handins = []  # (title, hand-in step)
        for q in best["quests"]:
            if q["id"] in used_quests:
                continue
            if live:
                # From Polestar's own guides: its giver, hand-in and objectives.
                if q["side"] not in ("both", side) or q["minLevel"] > level:
                    continue
                used_quests.add(q["id"])
                qt = q["title"].replace('"', "'")
                lines.append(f'  accept {q["id"]} "{qt}" optional{at(q["accept"])}')
                for o in q["objectives"]:
                    name = (o["name"] or "").replace('"', "'")
                    lines.append(f'  {o["kind"]} {o["id"]} "{name}" x{o["count"]} quest {q["id"]}.{o["oi"]} '
                                 f'optional @{best["x"]},{best["y"]}{suffix}')
                handins.append((q["title"], f'step Hand in: {q["title"]}\n  zone {zone_line}\n'
                                            f'  when complete {q["id"]}\n  turnin {q["id"]} "{qt}"{at(q["turnin"])}'))
                continue
            quest = quests.get(str(q["id"]))
            if not quest or quest.get("classes"):
                continue
            if quest["pre"] or quest.get("preAny") or quest.get("preAll") or quest.get("escort"):
                continue
            if quest["minLevel"] > level or not side_ok(quest, side, npcs):
                continue
            # Given in this farm's zone, and finished on this pack alone.
            givers = quest["start"].get("npc", [])
            if not givers or not all(str(best["map"]) in (npcs.get(str(n)) or {}).get("spawns", {})
                                     for n in givers):
                continue
            synced = synced_goals(quest, mob_ids, items)
            if not synced or not synced[1]:
                continue
            used_quests.add(q["id"])
            lines.append(f'  accept {q["id"]} optional')
            lines.extend("  " + g for g in synced[0])
            handins.append((quest["title"], f'step Hand in: {quest["title"]}\n  when complete {q["id"]}\n'
                                            f'  turnin {q["id"]}'))
        camps = (spot["farms"] if spot else [best])
        if len(camps) > 1:
            # The video's rotations: several camps, the arrow takes the nearest.
            for i, c in enumerate(camps, 1):
                lines.append(f'  goto {c["x"]},{c["y"]}{suffix} "AOE camp {i}: {title}" r 30 nearest')
        else:
            lines.append(f'  goto {best["x"]},{best["y"]}{suffix} "AOE pack: {title}" r 30')
        # The reference data knows the classic zones' mobs: the arrow leads to their spawns.
        lines.append(f'  level {target}' + ("" if live else f' grind {main["id"]}'))
        steps.append("\n".join(lines))
        summary.append(("farm", level, target, best, [t for t, _ in handins], spot))
        steps.extend(step for _, step in handins)
        level, zone = target, best["zone"]

    first_zone = re.search(r"\n  zone (.+)", "\n".join(steps)).group(1)
    header = "\n".join([
        "# Generated by the AOEStar pack's tools/build_guides.py from farms/farms.json.",
        "# Do not edit by hand: change the tool and run it again.",
        f"guide aoestar/aoe-{side.lower()}",
        f"title AOEStar: AOE farms 10-60 ({side})",
        f"faction {side}",
        f"levels {START_LEVEL}-{END_LEVEL}",
        f"zone {first_zone}",
        "keywords aoe, mage, farm, grind, blizzard, arcane explosion, frost",
    ])
    return header + "\n\n" + "\n\n".join(steps) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--classic-only", action="store_true",
                    help="leave out Forever's new zones (for playtest, which needs the game client's data for them)")
    ap.add_argument("--out", default=OUT, help="folder for the .guide files (default aoestar/guides)")
    args = ap.parse_args()
    data = load(os.path.join(PACK, "farms", "farms.json"))
    farms, video = data["farms"], data.get("video", [])
    if args.classic_only:
        farms = [f for f in farms if f.get("frame") != "live"]
        video = [dict(v, farms=[f for f in v["farms"] if f.get("frame") != "live"]) for v in video]
        video = [v if v["farms"] or v.get("unplaced") else dict(v, unplaced="Forever zone") for v in video]
    quests = load(os.path.join(DATA, "quests.json"))
    npcs = load(os.path.join(DATA, "npcs.json"))
    items = load(os.path.join(DATA, "items.json"))
    use = zone_use()
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(ROOT, "package.json"), encoding="utf-8") as f:
        polestar = json.load(f)["version"]
    md = ["# AOEStar routes", "",
          f"Generated by `tools/build_guides.py` on Polestar {polestar}'s data. "
          "Do not edit: run the tools again. In game, Polestar's arrow leads to each pack. "
          "Spots marked **video** are the ones the video recommends (video/spots.json); "
          "the rest fill the levels it leaves open.", ""]
    for side in ("Alliance", "Horde"):
        summary = []
        text = build(side, farms, video, quests, npcs, items, use, summary)
        md += [f"## {side}", "", "| Levels | Where | Pack | Mob levels | Respawn | Quests that sync |",
               "|---|---|---|---|---|---|"]
        for row in summary:
            if row[0] == "dungeon":
                md.append(f"| {row[1]}+ | **Dungeon (opt-in): {row[2]}** | tuned for {row[3]} | | | |")
                continue
            _, lo, hi, f, qs, spot = row
            mobs = ", ".join(m["name"] for m in f["mobs"][:3])
            where = f'{f["zone"]} {f["x"]}, {f["y"]}'
            if spot:
                where = f'**video**: {spot["place"]}, {where}'
            md.append(f'| {lo}-{hi} | {where} | {f["packSize"]}: {mobs} | '
                      f'{f["mobLevels"][0]}-{f["mobLevels"][1]} | '
                      f'{str(f["respawnSeconds"] // 60) + " min" if f.get("respawnSeconds") else "?"} | '
                      f'{"; ".join(qs)} |')
        md.append("")
        path = os.path.join(args.out, f"aoe-{side.lower()}.guide")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {os.path.relpath(path, PACK)}: {text.count(chr(10) + 'step ')} steps")
    if not args.classic_only:
        unplaced = [v for v in video if v.get("unplaced")]
        if unplaced:
            md += ["## Video spots not placed", ""]
            md += [f'- {v["place"]} ({v["zone"]}, {v["levels"][0]}-{v["levels"][1]}): {v["unplaced"]}' for v in unplaced]
            md.append("")
        with open(os.path.join(PACK, "ROUTES.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(md))


if __name__ == "__main__":
    main()
