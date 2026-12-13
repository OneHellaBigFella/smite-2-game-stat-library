#!/usr/bin/env python3
"""Build the Smite 2 stats library from the official Smite 2 wiki (wiki.smite2.com).

Outputs (in ../data):
  gods.json          every god: game-file stats per level (1-20), tags, abilities, kit facts
  items.json         every item/relic/starter/consumable: cost, stats, passive/active text
  patch_changes.json god + item balance changes from the most recent official patch notes
  manifest.json      patch stamp, source revisions, counts, build time

Stdlib only. Run: python3 pipeline/build.py [--out data]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wikitext import (STAT_TEMPLATES, clean, find_templates, parse_values,  # noqa: E402
                      split_params)
import kit  # noqa: E402

API = "https://wiki.smite2.com/api.php"
UA = "smite2-stats-library/1.0 (+https://github.com/OneHellaBigFella/smite-2-game-stat-library)"
SCHEMA_VERSION = 1


# ---------------------------------------------------------------- wiki access
def api(params, retries=4):
    params = dict(params, format="json")
    data = urllib.parse.urlencode(params).encode()
    for attempt in range(retries):
        try:
            req = urllib.request.Request(API, data=data, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # network hiccup -> back off and retry
            if attempt == retries - 1:
                raise
            print(f"  retry {attempt + 1} after error: {e}", file=sys.stderr)
            time.sleep(2 ** attempt)


def fetch_pages(titles, with_categories=False):
    """Return {title: {"content", "ts", "revid", "cats"}} for many titles (batched 50)."""
    out = {}
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        params = {"action": "query", "prop": "revisions" + ("|categories" if with_categories else ""),
                  "rvprop": "content|timestamp|ids", "rvslots": "main", "titles": "|".join(batch)}
        if with_categories:
            params["cllimit"] = "max"
        while True:
            d = api(params)
            norm = {n["to"]: n["from"] for n in d["query"].get("normalized", [])}
            for p in d["query"]["pages"].values():
                title = norm.get(p["title"], p["title"])
                e = out.setdefault(title, {"cats": []})
                if "revisions" in p:
                    rev = p["revisions"][0]
                    e.update(content=rev["slots"]["main"]["*"], ts=rev["timestamp"], revid=rev["revid"])
                e["cats"] += [c["title"].replace("Category:", "") for c in p.get("categories", [])]
            if "continue" in d:
                params.update(d["continue"])
            else:
                break
        time.sleep(0.3)
    return out


def embedded_in(template):
    titles, params = [], {"action": "query", "list": "embeddedin", "eititle": template,
                          "eilimit": "500", "einamespace": "0"}
    while True:
        d = api(params)
        titles += [p["title"] for p in d["query"]["embeddedin"]]
        if "continue" in d:
            params.update(d["continue"])
        else:
            return titles


# ---------------------------------------------------------------- gods
STAT_KEYS = {  # Data:Gods.json baseStats key -> our key
    "MaxHealth": "health", "MaxMana": "mana", "HealthPerTime": "health_regen",
    "ManaPerTime": "mana_regen", "PhysicalProtection": "physical_protection",
    "MagicalProtection": "magical_protection", "BaseAttackSpeed": "base_attack_speed",
    "AttackSpeedPercent": "attack_speed_pct_from_level", "InhandPower": "basic_attack_damage",
    "MovementSpeed": "movement_speed", "DamageTakenPercentModifier": "damage_taken_pct",
    "HealingTakenPercentModifier": "healing_taken_pct",
}


def tag_list(tags, prefix):
    return [t[len(prefix):] for t in tags if t.startswith(prefix)]


def parse_god_page(content):
    info = {}
    for body in find_templates(content, "God infoboxS2"):
        p = split_params(body)
        info = {
            "wiki_roles": [clean(p[k]) for k in ("role1", "role2") if clean(p.get(k, ""))],
            "attack_type": clean(p.get("attack type", "")),
            "attack_damage_type": clean(p.get("attack damage", "")),
            "wiki_specs": [clean(p[f"spec{i}"]) for i in range(1, 7) if clean(p.get(f"spec{i}", ""))],
            "title": clean(p.get("title", "")),
            "pantheon": clean(p.get("pantheon", "")),
        }
        break
    # Base kit lives under ==Abilities==; Aspect variants under ==God Aspect==.
    m_asp = re.search(r"^==\s*God Aspect\s*==\s*$", content, re.M)
    m_end = re.search(r"^==\s*(Skins|Gallery|Changelog|Trivia)\s*==\s*$", content, re.M)
    base_part = content[:m_asp.start()] if m_asp else content
    aspect_part = content[m_asp.end():(m_end.start() if m_end and m_end.start() > m_asp.end() else len(content))] if m_asp else ""
    return info, _abilities(base_part), _abilities(aspect_part)


def _abilities(content):
    abilities = []
    for body in find_templates(content, "Ability"):
        p = split_params(body)
        stats = {}
        for line in p.get("stats", "").splitlines():
            line = clean(line.strip().lstrip("*"))
            if ":" not in line:
                continue
            key, val = (x.strip() for x in line.split(":", 1))
            if not key:
                continue
            vals, unit = parse_values(val)
            stats[key] = {"text": val, "values": vals, "unit": unit}
        notes = [clean(n.lstrip("*")) for n in p.get("notes", "").splitlines() if n.strip().startswith("*")]
        abilities.append({
            "slot": clean(p.get("slot", "")),
            "name": clean(p.get("name", "")),
            "short": clean(p.get("short", "")),
            "description": clean(p.get("description", "")),
            "stats": stats,
            "notes": [n for n in notes if n],
        })
    return abilities


def build_gods():
    print("gods: Data:Gods.json")
    gj = fetch_pages(["Data:Gods.json"])["Data:Gods.json"]
    raw = json.loads(gj["content"])
    raw = raw.get("json", raw) if isinstance(raw, dict) else raw
    by_name = {}
    for g in raw:  # de-duplicate (the data page has repeated entries); prefer patch-stamped rows
        n = g.get("name")
        if not n:
            continue
        if n not in by_name or (g.get("patchVersion") and not by_name[n].get("patchVersion")):
            by_name[n] = g

    page_titles = embedded_in("Template:God infoboxS2")
    print(f"gods: {len(page_titles)} god pages")
    pages = fetch_pages(page_titles)

    gods = {}
    for name in sorted(set(page_titles) | set(by_name)):
        g = by_name.get(name, {})
        page = pages.get(name, {})
        info, abilities, aspect_abilities = (parse_god_page(page["content"]) if page.get("content")
                                             else ({}, [], []))
        tags = g.get("characterTags", [])
        stats = None
        bs = g.get("baseStats")
        if bs and len(bs.get("MaxHealth", [])) == 20:
            stats = {ours: bs[theirs] for theirs, ours in STAT_KEYS.items() if theirs in bs}
        healer = [int(t[-1]) for t in tags if t.startswith("Character.Type.Healer.Tier")]
        rec = {
            "name": name,
            "title": g.get("title") or info.get("title", ""),
            "pantheon": g.get("pantheon") or info.get("pantheon", ""),
            "archetype": (tag_list(tags, "Keyword.Archtype.") or [g.get("type") or ""])[0] or None,
            "damage_type": g.get("primaryDamageType") or info.get("attack_damage_type") or None,
            "scaling": (tag_list(tags, "Keyword.Scaling.") or [None])[0],
            "attack_range": ("Ranged" if "Keyword.Descriptor.Ranged" in tags or "Character.Type.Ranged" in tags
                             else "Melee" if tags else info.get("attack_type") or None),
            "game_descriptors": [d for d in tag_list(tags, "Keyword.Descriptor.")
                                 if d not in ("Ranged", "Melee") and not d.startswith("Pantheon")],
            "healer_tier": max(healer) if healer else None,
            "resource": (tag_list(tags, "Character.Resource.Primary.") or [None])[0],
            "item_store_roles": tag_list(g.get("roleTags", []), "ItemStore.Filter.Role."),
            "wiki_roles": info.get("wiki_roles", []),
            "wiki_specs": info.get("wiki_specs", []),
            "stats_by_level": stats,
            "stats_patch_version": g.get("patchVersion") or None,
            "abilities": abilities,
            "aspect_abilities": aspect_abilities,
            "source": {"stats": "wiki.smite2.com/w/Data:Gods.json" if stats else None,
                       "page": f"wiki.smite2.com/w/{name.replace(' ', '_')}",
                       "page_revision_time": page.get("ts")},
        }
        rec["kit"] = kit.derive(rec)
        gods[name] = rec
    return gods, {"gods_json_revision_time": gj["ts"], "gods_json_revid": gj["revid"]}


# ---------------------------------------------------------------- items
ADAPTIVE = re.compile(r"Adaptive Stat:\s*\+?(\d+(?:\.\d+)?)\s*Strength\s*or\s*\+?(\d+(?:\.\d+)?)\s*Intelligence", re.I)


def parse_item(title, page):
    content = page.get("content", "")
    bodies = list(find_templates(content, "Item infobox"))
    if not bodies:
        return None
    p = split_params(bodies[0])
    stats, unknown = {}, []
    for i in range(1, 7):
        s = p.get(f"stat{i}", "").strip()
        if not s:
            continue
        m = re.match(r"\{\{(\w+)\|([^}]*)\}\}", s)
        if not m:
            unknown.append(s)
            continue
        tmpl, val = m.group(1), m.group(2).strip()
        num = float(val.rstrip("%"))
        num = int(num) if num.is_integer() else num
        if tmpl == "Pen":
            key = "penetration_pct" if val.endswith("%") else "penetration_flat"
        else:
            key = STAT_TEMPLATES.get(tmpl)
        if key is None:
            unknown.append(s)
            continue
        stats[key] = stats.get(key, 0) + num
    passive, active = clean(p.get("passive", "")), clean(p.get("active", ""))
    adaptive = None
    m = ADAPTIVE.search(passive)
    if m:
        adaptive = {"strength": float(m.group(1)), "intelligence": float(m.group(2))}
    cats = page.get("cats", [])
    tier = p.get("tier", "").strip()
    itype = clean(p.get("type", ""))
    if "Relics" in cats:
        kind = "relic"
    elif "Curios" in cats:
        kind = "curio"
    elif "Consumable items" in cats or itype.lower() == "consumable":
        kind = "consumable"
    elif "Starter items" in cats or itype.lower() == "starter":
        kind = "starter"
    else:
        kind = "item"
    # Direct components from the {{Recipe}} tree (first level only)
    components = []
    for body in find_templates(content, "Recipe"):
        rp = split_params(body)
        _n = lambda x: re.sub(r"[^a-z0-9]", "", x.lower())  # noqa: E731
        if _n(clean(rp.get("item", ""))) in (_n(clean(p.get("name", ""))), _n(title)):
            for k in sorted(k for k in rp if re.fullmatch(r"i\d+", k)):
                inner = list(find_templates(rp[k], "Recipe"))
                if inner:
                    components.append(clean(split_params(inner[0]).get("item", "")))
            break

    def to_int(x):
        x = re.sub(r"[^\d]", "", x or "")
        return int(x) if x else None

    return {
        "name": clean(p.get("name", "")) or title,
        "kind": kind,
        "tier": int(tier) if tier.isdigit() else None,
        "type": itype or None,
        "cost": to_int(p.get("cost")),
        "total_cost": to_int(p.get("totalcost")) or to_int(p.get("cost")),
        "stats": stats,
        "adaptive_stat": adaptive,
        "passive": passive or None,
        "active": active or None,
        "components": components,
        "categories": sorted(c.replace(" items", "") for c in cats),
        "removed": "Removed items" in cats,
        "god_specific": "God Specific items" in cats,
        "unparsed_stats": unknown,
        "source": {"page": f"wiki.smite2.com/w/{title.replace(' ', '_')}", "page_revision_time": page.get("ts")},
    }


def build_items():
    titles = embedded_in("Template:Item infobox")
    print(f"items: {len(titles)} item pages")
    pages = fetch_pages(titles, with_categories=True)
    items = {}
    for t in titles:
        it = parse_item(t, pages.get(t, {}))
        if it:
            items[it["name"]] = it
    # Recipes spell names with inconsistent capitalization ("Sands of Time" vs "Sands Of Time"):
    # canonicalize components to the item's own name, then builds_into = reverse of components.
    canon = {re.sub(r"[^a-z0-9]", "", n.lower()): n for n in items}
    for it in items.values():
        it["components"] = [canon.get(re.sub(r"[^a-z0-9]", "", c.lower()), c) for c in it["components"]]
    for it in items.values():
        it["builds_into"] = sorted(o["name"] for o in items.values() if it["name"] in o["components"])
    return items


# ---------------------------------------------------------------- patches
def build_patches(n_recent=3):
    page = fetch_pages(["Patch notes"])["Patch notes"]["content"]
    rows = re.findall(r"\|-\s*\n\|\s*([^\n]+?)\s*\n\|\s*\[\[([^\]|]+)\]\]\s*\n\|\s*([^\n]*)", page)
    patches = [{"date": d.strip(), "page": t.strip(), "name": clean(nm)} for d, t, nm in rows]
    recent = patches[:n_recent]
    notes = fetch_pages([p["page"] for p in recent]) if recent else {}
    for p in recent:
        c = notes.get(p["page"], {}).get("content", "")
        p["revision_time"] = notes.get(p["page"], {}).get("ts")
        p["gods"] = balance_section(c, ("God Balance",), stop_extra=("Assault God Balance",))
        p["items"] = balance_section(c, ("Item Balance",))
        p["source"] = f"wiki.smite2.com/w/{p['page'].replace(' ', '_')}"
    return {"latest": patches[0] if patches else None, "recent": recent,
            "all": [{k: p[k] for k in ("date", "page", "name")} for p in patches]}


def balance_section(content, headings, stop_extra=()):
    """Parse '== God Balance ==' style bullet sections -> {name: [change lines]}."""
    out = {}
    for h in headings:
        m = re.search(r"^==+\s*'*" + re.escape(h) + r"'*\s*==+\s*$", content, re.M)
        if not m:
            continue
        rest = content[m.end():]
        end = re.search(r"^==[^=]", rest, re.M)
        body = rest[:end.start()] if end else rest
        cur, path = None, []
        for line in body.splitlines():
            mm = re.match(r"^(\*+)\s*(.*)$", line.strip())
            if not mm:
                continue
            depth, text = len(mm.group(1)), clean(mm.group(2))
            if depth == 1:
                cur = text.strip(" '")
                out.setdefault(cur, [])
                path = []
            elif cur:
                path = path[:depth - 2] + [text]
                out[cur].append(" > ".join(path))
        # keep only leaf lines (drop pure headers that have children)
        for k, lines in out.items():
            out[k] = [l for l in lines if not any(o != l and o.startswith(l + " > ") for o in lines)]
    return out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "data"))
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    gods, god_src = build_gods()
    items = build_items()
    patches = build_patches()

    stats_versions = sorted({g["stats_patch_version"] for g in gods.values() if g["stats_patch_version"]})
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "built_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Official SMITE 2 Wiki - https://wiki.smite2.com (game-file stat data + item/god pages + official patch notes)",
        "latest_patch": patches["latest"],
        "god_stats_patch_versions": stats_versions,
        "gods_json": god_src,
        "counts": {
            "gods": len(gods),
            "gods_with_stats": sum(1 for g in gods.values() if g["stats_by_level"]),
            "items_total": len(items),
            "items_active": sum(1 for i in items.values() if not i["removed"]),
            "by_kind": {k: sum(1 for i in items.values() if i["kind"] == k and not i["removed"])
                        for k in ("item", "starter", "relic", "curio", "consumable")},
        },
    }
    for name, obj in (("gods.json", gods), ("items.json", items),
                      ("patch_changes.json", patches), ("manifest.json", manifest)):
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=name != "manifest.json")
            f.write("\n")
    print(json.dumps(manifest["counts"], indent=1))
    print("latest patch:", (patches["latest"] or {}).get("page"))


if __name__ == "__main__":
    main()
