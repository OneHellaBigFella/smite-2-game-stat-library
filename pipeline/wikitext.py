"""Small, dependency-free helpers for reading MediaWiki wikitext from the Smite 2 wiki.

Only what the pipeline needs: find templates (with correct nesting), split their
parameters, and turn formatted wikitext into plain text.
"""
import html
import re

# Item / stat templates used on the Smite 2 wiki -> normalized stat key.
# Labels confirmed by expanding each template through the wiki API (see README).
STAT_TEMPLATES = {
    "HP": "max_health",
    "Int": "intelligence",
    "Str": "strength",
    "PProt": "physical_protection",
    "MProt": "magical_protection",
    "MPR": "mana_regen",
    "HPR": "health_regen",
    "CDR": "cooldown_rate",
    "AS": "attack_speed_pct",
    "MP": "max_mana",
    "LS": "lifesteal_pct",
    "BAP": "attack_damage",
    "Crit": "crit_chance_pct",
    "Ten": "tenacity",
    "Plat": "plating",
    "Damp": "dampening",
    "Echo": "echo",
    "MS": "movement_speed",
    "Path": "pathfinding",
    # Pen is split by unit: "10%" -> penetration_pct, "10" -> penetration_flat
}

STAT_LABELS = {
    "max_health": "Max Health", "intelligence": "Intelligence", "strength": "Strength",
    "physical_protection": "Physical Protection", "magical_protection": "Magical Protection",
    "mana_regen": "Mana Regen", "health_regen": "Health Regen", "cooldown_rate": "Cooldown Rate",
    "attack_speed_pct": "Attack Speed %", "max_mana": "Max Mana", "lifesteal_pct": "Lifesteal %",
    "attack_damage": "Attack Damage", "crit_chance_pct": "Critical Chance %", "tenacity": "Tenacity",
    "plating": "Plating", "dampening": "Dampening", "echo": "Echo", "movement_speed": "Movement Speed",
    "pathfinding": "Pathfinding", "penetration_pct": "Penetration %", "penetration_flat": "Penetration (flat)",
}


def find_templates(text, name):
    """Yield the inner body (between '{{Name' and the matching '}}') of every
    top-level-or-nested occurrence of template `name` (case-insensitive on first letter)."""
    pat = re.compile(r"\{\{\s*" + re.escape(name) + r"\s*(?=[|}\n])", re.IGNORECASE)
    pos = 0
    while True:
        m = pat.search(text, pos)
        if not m:
            return
        start = m.end()
        depth = 1
        i = start
        while i < len(text) and depth:
            if text.startswith("{{", i):
                depth += 1
                i += 2
            elif text.startswith("}}", i):
                depth -= 1
                i += 2
            else:
                i += 1
        yield text[start:i - 2]
        pos = i


def split_params(body):
    """Split a template body into {name: value} using only top-level '|' separators."""
    parts, cur, depth_t, depth_l, i = [], [], 0, 0, 0
    while i < len(body):
        two = body[i:i + 2]
        if two == "{{":
            depth_t += 1; cur.append(two); i += 2; continue
        if two == "}}":
            depth_t -= 1; cur.append(two); i += 2; continue
        if two == "[[":
            depth_l += 1; cur.append(two); i += 2; continue
        if two == "]]":
            depth_l -= 1; cur.append(two); i += 2; continue
        ch = body[i]
        if ch == "|" and depth_t == 0 and depth_l == 0:
            parts.append("".join(cur)); cur = []
        else:
            cur.append(ch)
        i += 1
    parts.append("".join(cur))
    params, pos = {}, 1
    for p in parts[1:] if parts and parts[0].strip() == "" else parts:
        if "=" in p and not p.lstrip().startswith("{{"):
            k, v = p.split("=", 1)
            params[k.strip()] = v.strip()
        elif p.strip():
            params[str(pos)] = p.strip(); pos += 1
    return params


def stat_templates_to_text(s):
    """{{Int|30}} -> '30 Intelligence' (for readable passive text)."""
    def rep(m):
        key = STAT_TEMPLATES.get(m.group(1))
        val = m.group(2)
        if m.group(1) == "Pen":
            label = "Penetration"
        else:
            label = STAT_LABELS.get(key, m.group(1))
        return f"{val} {label}" if val else label
    return re.sub(r"\{\{(\w+)\|?([^{}|]*)\}\}", rep, s)


def clean(s):
    """Wikitext/HTML -> plain readable text."""
    if not s:
        return ""
    s = s.replace("{{!}}", "|")
    s = re.sub(r"<math[^>]*>(.*?)</math>", r"\1", s, flags=re.S)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"\[\[File:[^\]]*\]\]", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = stat_templates_to_text(s)
    s = re.sub(r"\{\{ItemLink\|Name=([^|}]*)[^}]*\}\}", r"\1", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("'''", "").replace("''", "")
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


NUM = r"-?\d+(?:\.\d+)?"


def parse_values(raw):
    """'60 | 85 | 110 | 135 | 160' -> [60, 85, 110, 135, 160]; '55% Intelligence' -> [55].
    Returns (values, unit_text)."""
    raw = raw.replace("{{!}}", "|")
    raw = re.sub(r"(?<=\d),(?=\d{3}\b)", "", raw)  # 1,150 -> 1150
    vals = [float(x) for x in re.findall(NUM, raw)]
    vals = [int(v) if v.is_integer() else v for v in vals]
    unit = re.sub(NUM, "", raw).replace("|", " ").replace("%", "% ").strip()
    unit = re.sub(r"\s+", " ", unit)
    return vals, unit
