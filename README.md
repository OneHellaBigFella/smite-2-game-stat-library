# Smite 2 Game Stat Library

Patch-stamped **SMITE 2** god and item data, refreshed automatically every day from the
official SMITE 2 wiki ([wiki.smite2.com](https://wiki.smite2.com)). It is the data source for the
*Smite 2 Build Advisor* Claude skill, but anyone can read it.

## What's in `data/`

| File | Contents |
|---|---|
| `gods.json` | Every god: game-file stats for levels 1–20 (health, protections, mana, regen, attack speed, basic attack damage, movement speed), damage type, scaling, archetype, the game's own descriptor tags (Burst Damage, Constant Damage, Lockdown, Mobile, Healing…), wiki roles, full ability data (damage per rank, scaling, CC, cooldowns), Aspect abilities, and **kit facts** (hard CC, slows, dashes/leaps, heals, shields, stealth, CC immunity) — each fact with the ability and sentence it came from. |
| `items.json` | Every item, starter, relic, curio and consumable: cost, total cost, stats, adaptive stat, passive/active text, recipe components, what it builds into, categories, and whether it has been removed from the game. |
| `patch_changes.json` | The latest official patch, the full patch list, and god/item balance changes from the 3 most recent patch notes. |
| `manifest.json` | Patch stamp, build time, source revisions and counts. |
| `validation.json` | Result of the last validation run. |

Raw URLs (stable):
```
https://raw.githubusercontent.com/OneHellaBigFella/smite-2-game-stat-library/main/data/manifest.json
https://raw.githubusercontent.com/OneHellaBigFella/smite-2-game-stat-library/main/data/gods.json
https://raw.githubusercontent.com/OneHellaBigFella/smite-2-game-stat-library/main/data/items.json
```

## Where the numbers come from

- **God stats**: the wiki page `Data:Gods.json`, which holds values mined from the game files
  (per-level curves, `patchVersion` stamped).
- **Abilities, roles**: each god's wiki page (`{{God infoboxS2}}` and `{{Ability}}` templates).
- **Items**: each item page's `{{Item infobox}}` (stats use the wiki's stat templates; every
  template's label was confirmed by expanding it through the wiki API).
- **Patches**: the wiki's `Patch notes` index and the official patch-note pages it links.

Nothing is typed in by hand. If the wiki doesn't have a number, the library doesn't either
(for example, a brand-new god with no game-file stats yet is listed with `stats_by_level: null`).

## How it stays current

`.github/workflows/refresh.yml` runs daily (and on demand via **Actions → Refresh Smite 2 data →
Run workflow**, which is worth doing right after a patch):

1. `pipeline/build.py` rebuilds everything from the wiki (~15 seconds, Python stdlib only).
2. `pipeline/validate.py` checks the result: minimum god/item counts, 20-level stat series,
   damage types, tier-3 items with costs and stats, no >5% drop versus the last good build, and
   it cross-checks item stat changes in the latest patch notes against the item pages.
3. Only if validation passes **and** the data changed is a new commit pushed.

Run locally:
```bash
python3 pipeline/build.py --out data && python3 pipeline/validate.py data
```

Data © the SMITE 2 Wiki contributors (CC BY-SA) and Hi-Rez Studios. Not affiliated with Hi-Rez.
