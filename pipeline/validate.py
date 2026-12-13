#!/usr/bin/env python3
"""Sanity-check freshly built data before it is published.

Exit code 0 = safe to publish, 1 = something looks wrong (the refresh job then
keeps the previous good data instead of committing).

Usage: python3 pipeline/validate.py NEW_DATA_DIR [PREVIOUS_DATA_DIR]
"""
import json
import os
import sys

MIN_GODS, MIN_ITEMS = 90, 200
MAX_DROP = 0.05  # refuse if counts fall more than 5% vs the previous good build
CORE_STATS = ("health", "physical_protection", "magical_protection", "base_attack_speed",
              "basic_attack_damage", "movement_speed")


def load(d, name):
    with open(os.path.join(d, name), encoding="utf-8") as f:
        return json.load(f)


def main():
    new = sys.argv[1]
    prev = sys.argv[2] if len(sys.argv) > 2 else None
    errors, warnings = [], []
    gods, items, manifest = load(new, "gods.json"), load(new, "items.json"), load(new, "manifest.json")

    if len(gods) < MIN_GODS:
        errors.append(f"only {len(gods)} gods (min {MIN_GODS})")
    for name, g in gods.items():
        s = g.get("stats_by_level")
        if not s:
            warnings.append(f"{name}: no game-file stats yet (will be reported as unavailable)")
            continue
        for k in CORE_STATS:
            v = s.get(k)
            if not v or len(v) != 20 or any(not isinstance(x, (int, float)) for x in v):
                errors.append(f"{name}: stat {k} is not a 20-level numeric series")
        if g.get("damage_type") not in ("Physical", "Magical"):
            errors.append(f"{name}: unknown damage type {g.get('damage_type')!r}")
        if not g.get("abilities"):
            warnings.append(f"{name}: no abilities parsed from wiki page")

    active = [i for i in items.values() if not i["removed"]]
    if len(active) < MIN_ITEMS:
        errors.append(f"only {len(active)} active items (min {MIN_ITEMS})")
    for i in active:
        if i["kind"] == "item" and i["tier"] == 3:
            if not i["total_cost"]:
                errors.append(f"{i['name']}: tier 3 item without cost")
            if not i["stats"]:
                errors.append(f"{i['name']}: tier 3 item without parsed stats")
        if i["unparsed_stats"] and not i["god_specific"]:
            warnings.append(f"{i['name']}: unparsed stat lines {i['unparsed_stats']}")

    # Cross-check: item stat changes in the latest official patch notes vs item pages.
    stat_words = {"strength": "strength", "intelligence": "intelligence", "magical protection": "magical_protection",
                  "physical protection": "physical_protection", "max health": "max_health", "health": "max_health",
                  "attack speed": "attack_speed_pct", "cooldown rate": "cooldown_rate", "lifesteal": "lifesteal_pct",
                  "critical chance": "crit_chance_pct", "mana": "max_mana", "attack damage": "attack_damage"}
    import re
    patches = load(new, "patch_changes.json")
    latest = (patches.get("recent") or [{}])[0]
    for item_names, lines in (latest.get("items") or {}).items():
        for name in [n.strip() for n in item_names.split(",")]:
            it = items.get(name)
            if not it:
                continue
            for line in lines:
                m = re.match(r"(.+?) (?:increased|decreased|reduced) from ([\d.]+)%? to ([\d.]+)%?$", line.split(" > ")[-1])
                if not m:
                    continue
                key = stat_words.get(m.group(1).strip().lower())
                if key and key in it["stats"] and float(it["stats"][key]) != float(m.group(3)):
                    warnings.append(f"{name}: page says {key}={it['stats'][key]} but {latest.get('page')} says "
                                    f"{m.group(3)} (wiki page may lag the patch)")

    if prev and os.path.exists(os.path.join(prev, "manifest.json")):
        old = load(prev, "manifest.json")["counts"]
        cur = manifest["counts"]
        for k in ("gods", "gods_with_stats", "items_active"):
            if old.get(k) and cur.get(k, 0) < old[k] * (1 - MAX_DROP):
                errors.append(f"{k} dropped from {old[k]} to {cur.get(k)} (>5%) - refusing to publish")

    report = {"ok": not errors, "errors": errors, "warnings": warnings}
    with open(os.path.join(new, "validation.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
        f.write("\n")
    for e in errors:
        print("ERROR:", e)
    for w in warnings:
        print("warn:", w)
    print("VALID" if not errors else "INVALID", f"({len(errors)} errors, {len(warnings)} warnings)")
    sys.exit(0 if not errors else 1)


if __name__ == "__main__":
    main()
