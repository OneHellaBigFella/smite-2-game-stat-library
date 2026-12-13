"""Derive factual kit traits for a god from its wiki ability data.

Every trait carries evidence: the ability slot + name and the exact phrase that
matched, so nothing is asserted that can't be traced back to the god's page.

Rules:
- Enemy-applied crowd control is read from the ability's short label, description
  and stat names (e.g. "Stun Duration"), NOT from notes, and sentences describing
  the caster ("you are rooted while channeling") are ignored.
- Self effects (CC immunity, stealth, damage mitigation) may also come from notes.
"""
import re

HARD_CC = {
    "Stun": r"\bstun(?:s|ned|ning)?\b",
    "Knockup": r"\bknock(?:s|ing|ed)?[\s-]?up\b|\bknockup\b|\blaunch(?:es|ing)?\b",
    "Knockback": r"\bknock(?:s|ing|ed)?[\s-]?back\b|\bknockback\b",
    "Root": r"\broot(?:s|ed|ing)?\b",
    "Silence": r"\bsilenc(?:e|es|ed|ing)\b",
    "Mesmerize": r"\bmesmeri[sz](?:e|es|ed|ing)\b",
    "Fear": r"\bfear(?:s|ed|ing)?\b",
    "Taunt": r"\btaunt(?:s|ed|ing)?\b",
    "Polymorph": r"\bpolymorph(?:s|ed|ing)?\b",
    "Banish": r"\bbanish(?:es|ed|ing)?\b",
    "Disarm": r"\bdisarm(?:s|ed|ing)?\b",
    "Pull": r"\bpull(?:s|ed|ing)?\b(?![^.]*\byou\b[^.]*\btoward)",
    "Charm": r"\bcharmed\b|\bcharms (?:enemies|the|an|all|nearby)\b|\bcharm duration\b",
    "Madness": r"\bmadness\b",
}
SOFT_CC = {
    "Slow": r"\bslow(?:s|ed|ing)?\b",
    "Cripple": r"\bcripple(?:s|d)?\b|\bcrippling\b",
    "Blind": r"\bblind(?:s|ed|ing)?\b",
    "Intoxicate": r"\bintoxicat(?:e|es|ed|ing|ion)\b",
    "Tremble": r"\btrembl(?:e|es|ed|ing)\b",
    "Vortex": r"\bvortex\b",
}
MOBILITY = {
    "Dash": r"\bdash(?:es|ing)?\b",
    "Leap": r"\bleap(?:s|ing)?\b",
    "Teleport": r"\bteleport(?:s|ing)?\b",
    "Blink": r"\bblink(?:s|ing)?\b",
    "Movement Speed buff": r"\b(?:gain|grant)s?\b[^.]*\bmovement speed\b",
}
SUSTAIN = {
    "Heal": r"\bheal(?:s|ing|ed)?\b",
    "Shield": r"\bshield(?:s|ed|ing)?\b",
    "Damage Mitigation": r"\bdamage mitigation\b",
    "Lifesteal": r"\blifesteal\b",
}
SELF = {
    "CC Immunity": r"\bcc immun(?:e|ity)\b|\bcrowd control immun",
    "Stealth": r"\bstealth(?:ed)?\b|\binvisib(?:le|ility)\b|\bcamouflage\b",
    "Displacement Immunity": r"\bdisplacement immun",
}
OTHER = {
    "Healing Reduction": r"\bhealing (?:reduction|prevention)\b|\banti-?heal\b",
    "Execute": r"\bexecut(?:e|es|ing)\b",
    "Global": r"\bglobal\b",
    "Protection Reduction": r"\bprotections? reduction\b|\breduc(?:e|es|ing) [^.]*protections\b",
    "Ally Heal": r"\b(?:heal|healing)\b[^.]*\ball(?:y|ies)\b|\ball(?:y|ies)\b[^.]*\bheal",
    "Ally Shield": r"\bshield\b[^.]*\ball(?:y|ies)\b|\ball(?:y|ies)\b[^.]*\bshield",
}

SELF_SENTENCE = re.compile(r"\b(you are|you're|yourself|self[-\s]|while channeling|caster)\b", re.I)


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n", text or "") if s.strip()]


IMMUNE_PHRASE = re.compile(r"\b[\w-]+(?:\s+[\w-]+)?\s+immun(?:e|ity)\b", re.I)


def _scan(patterns, texts, skip_self):
    hits = {}
    if skip_self:  # "Root Immune", "Slow Immune" describe the caster, not CC applied to enemies
        texts = [IMMUNE_PHRASE.sub("", t or "") for t in texts]
    for label, pat in patterns.items():
        rx = re.compile(pat, re.I)
        for t in texts:
            for s in _sentences(t):
                if skip_self and SELF_SENTENCE.search(s):
                    continue
                m = rx.search(s)
                if m:
                    hits[label] = s.strip()[:160]
                    break
            if label in hits:
                break
    return hits


def derive(god):
    out = {"hard_cc": [], "soft_cc": [], "mobility": [], "sustain": [], "self": [], "other": [],
           "damage_abilities": 0, "multi_hit_abilities": 0, "abilities_considered": 0}
    for ab in god.get("abilities", []):
        slot = ab.get("slot", "")
        if slot.lower() in ("basic attack", ""):
            continue
        out["abilities_considered"] += 1
        # "Bonus Stun Duration"-style keys describe conditional extras of an effect described elsewhere
        stat_keys = [k for k in ab.get("stats", {}) if not re.search(r"\bself\b|^bonus\b|^extra\b", k, re.I)]
        enemy_texts = [ab.get("short", ""), ab.get("description", ""), ". ".join(stat_keys)]
        self_texts = enemy_texts + ab.get("notes", [])
        ref = f"{slot}: {ab.get('name', '')}"
        for bucket, pats, texts, skip in (("hard_cc", HARD_CC, enemy_texts, True),
                                          ("soft_cc", SOFT_CC, enemy_texts, True),
                                          ("mobility", MOBILITY, [ab.get("short", ""), ab.get("description", "")], False),
                                          ("sustain", SUSTAIN, enemy_texts, False),
                                          ("self", SELF, self_texts, False),
                                          ("other", OTHER, enemy_texts + ab.get("notes", []), False)):
            for label, evidence in _scan(pats, texts, skip).items():
                out[bucket].append({"type": label, "ability": ref, "evidence": evidence})
        if any("damage" in k.lower() for k in ab.get("stats", {})):
            out["damage_abilities"] += 1
        blob = " ".join([ab.get("short", "")] + list(ab.get("stats", {})) + ab.get("notes", [])).lower()
        if re.search(r"per tick|hits \d+ times|channel|damage per hit|per second", blob):
            out["multi_hit_abilities"] += 1
    out["counts"] = {
        "hard_cc_abilities": len({h["ability"] for h in out["hard_cc"]}),
        "soft_cc_abilities": len({h["ability"] for h in out["soft_cc"]}),
        "mobility_abilities": len({h["ability"] for h in out["mobility"] if h["type"] != "Movement Speed buff"}),
        "sustain_abilities": len({h["ability"] for h in out["sustain"]}),
    }
    return out
