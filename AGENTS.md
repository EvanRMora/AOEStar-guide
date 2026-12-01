# Working in this pack

This repository is AOEStar, a pack: the source of a community addon for
Polestar (WoW: Forever). `pack.json` describes it; every guide id starts
with `aoestar/`.

## The guides are generated: never edit them by hand

`guides/*.guide`, `farms/farms.json` and `ROUTES.md` are written by the
tools from Polestar's data. To change the route, change one of these and
run the tools again:

- `video/spots.json`: the farm spots from the AOE mage video, by zone and
  the reference data's exact mob names (from the owner's notes on it).
- `tools/find_farms.py`: finds packs in Polestar's data and places the spots.
- `tools/build_guides.py`: the route, the advice notes, the dungeon list.

Then rebuild and check everything:

    POLESTAR_ROOT=<a Polestar clone> tools/ci.sh

It builds forge, fetches Polestar's public data pack, regenerates, lints,
compiles and playtests. `SKIP_FORGE_BUILD=1` and `SKIP_DATA=1` skip the
first two once done. Lint must report no errors, and no warnings except
"not in data" ones for Forever's new zones (Riverglades, Shen'dralas, Mount
Hyjal), which the public data does not hold.

## Never guess an id, a name or a coordinate

Mob names in `video/spots.json` must be the reference data's exact names:
look them up (`polestar find "<name>" --kind npc --json` from this folder,
with `polestar` linked from the Polestar clone). When nothing matches, say
so instead of inventing one; a spot that cannot be placed gets an
`unplaced` reason.

Before writing guide lines by hand anywhere, read the polestar-guide-pack
skill in `.agents/skills/polestar-guide-pack/SKILL.md` (also in
`.claude/skills/`).

## Never copy Polestar's guide text

The tools read Polestar's data and the spawn spots in its compiled guides,
never its guide text (tips, notes, step lists). Keep it that way: the
licence exception for community addons does not cover Polestar's text.
