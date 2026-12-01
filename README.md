# AOEStar

**A community guide for [Polestar](https://github.com/fitzforge/polestar): AOE leveling farms from 10 to 60
in World of Warcraft: Forever.**

AOEStar adds an AOE route for each faction to Polestar. It takes you from one tight pack of mobs to the
next as you level. It also picks up the quests you can finish on those same mobs, and offers a dungeon
stop when one is at your level. Polestar's arrow walks you to every pack.

This is a community addon for Polestar, not part of Polestar or made by its authors.

## What the guide does

- **Follows Treymanblok's AOE mage video.** From level 13 the route uses the spots recommended in
  [The ULTIMATE AOE Mage Leveling Guide 1-60! – WoW Forever](https://youtu.be/xXbuaMev_dk), at the
  video's level ranges and with its best picks first. Its other spots for the same levels are shown as
  alternatives. Each camp is matched to real mobs in Polestar's data, which supplies the coordinates
  ([video/spots.json](video/spots.json)). The video's prep, pulling advice, rotations and talent plan
  are notes on the steps where they apply, with a Frost respec stop at 26.
- **Picks a farm for every other level.** A tight pack of 8 or more non-elite mobs of about one level,
  1 to 4 levels under you, left before the mobs turn gray.
- **Suggests the quests that sync.** When every objective of a nearby quest is done on that pack's mobs,
  the step offers it (optional), with a hand-in step once it's complete.
- **Says when to go to dungeons.** The video's low dungeons together at 20 (with its staff goals), then
  each other dungeon at its level. Polestar asks whether you want to run it; skip it and the route
  carries on farming.
- **Knows Forever's new zones.** The video's Riverglades spots are placed from the spawn spots in
  Polestar's own guides for that zone.

The whole route, level by level, is in [ROUTES.md](ROUTES.md).

## Install

1. Install Polestar ([CurseForge](https://www.curseforge.com/wow/addons/polestar) or the Polestar Client).
2. Download **PolestarPack_AOEStar-<version>.zip** from this repository's **Releases** page and unzip it
   into `World of Warcraft/_forever_/Interface/AddOns`.
3. In game, open Polestar's guide menu → **Community guides** → **AOEStar**, and pick your faction's route.

## Support

Report problems with AOEStar on this repository's **Issues** page, not to Polestar: Polestar's authors
don't make or support it. Say your faction, level and the step's title.

## How it stays up to date

The **AOEStar update** workflow ([.github/workflows/update.yml](.github/workflows/update.yml)) runs every
day at 07:37 UTC:

1. It checks out Polestar's latest release (`fitzforge/polestar` `main`) next to this pack.
2. It rebuilds the farms and guides from Polestar's newest data, then lints, compiles and playtests
   them.
3. When the guides changed, it commits them and publishes a release with the addon zip.
4. A failed check opens an issue here, and nothing broken is pushed.

Nothing is merged, so nothing can conflict, and it needs no extra tokens. After creating the repository,
enable Actions and run **AOEStar update** once by hand.

## How it is built

Nothing in the guide is typed by hand. Every mob, quest, coordinate and dungeon comes from Polestar's data:

| File | What it does |
|---|---|
| [`tools/find_farms.py`](tools/find_farms.py) | Finds the packs in Polestar's reference data, and for Forever's new zones in its compiled guides; places the video's spots; pairs each with its quests. Writes `farms/farms.json`. |
| [`tools/build_guides.py`](tools/build_guides.py) | Walks levels 10 to 60 per faction and writes the `.guide` files and `ROUTES.md`. |
| [`tools/ci.sh`](tools/ci.sh) | Builds Polestar's `forge`, fetches Polestar's public data pack, rebuilds and checks everything. |
| [`video/spots.json`](video/spots.json) | The video's farm spots, by zone and mob name. |
| [`guides/`](guides) | The generated guides, in Polestar's guide format. |

To run it locally, clone Polestar next to this repository and run
`POLESTAR_ROOT=../polestar tools/ci.sh` (Node 24+, Lua 5.1, Rust and Python 3). To change the route,
edit `video/spots.json` or the tools and run it again. The **AOEStar check** workflow runs the same on
every pull request. The repository also opens ready to use in GitHub Codespaces (`.devcontainer/`).

## Licence

GNU General Public License, version 3 ([LICENSE](LICENSE)), like Polestar. Polestar is by the Polestar
authors; AOEStar only reads its public data and builds with its tools.
