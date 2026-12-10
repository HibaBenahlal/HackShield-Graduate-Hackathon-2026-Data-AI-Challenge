"""Vehicle zone normalizer: FR/EN free text -> canonical snake_case zone keys.

    normalize_zones("aile avant gauche et portiere avant gauche")
    -> ["front_left_fender", "front_left_door"]

Matching ignores case and accents, accepts "-" / spaces / apostrophes as
separators and an optional plural "s". When expressions overlap, the longest
one wins ("rear bumper" -> rear_bumper, not rear).
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_SIDES = {"left": ("gauche", "left"), "right": ("droite", "right")}


def _sided_zones() -> dict[str, list[str]]:
    zones: dict[str, list[str]] = {}
    for side, (fr, en) in _SIDES.items():
        fr_m = "droit" if side == "right" else "gauche"  # masculine form
        zones[f"front_{side}_door"] = [f"portière avant {fr}", f"porte avant {fr}", f"front {en} door"]
        zones[f"rear_{side}_door"] = [f"portière arrière {fr}", f"porte arrière {fr}", f"rear {en} door"]
        zones[f"front_{side}_fender"] = [f"aile avant {fr}", f"front {en} fender", f"front {en} wing"]
        zones[f"rear_{side}_fender"] = [f"aile arrière {fr}", f"rear {en} fender", f"rear {en} wing", f"rear {en} quarter panel"]
        zones[f"front_{side}_headlight"] = [f"phare avant {fr_m}", f"phare {fr_m}", f"optique avant {fr}", f"front {en} headlight", f"{en} headlight"]
        zones[f"rear_{side}_light"] = [f"feu arrière {fr_m}", f"rear {en} light", f"{en} taillight", f"{en} tail light"]
        zones[f"{side}_mirror"] = [f"rétroviseur {fr_m}", f"{en} mirror", f"{en} wing mirror"]
        zones[f"front_{side}_wheel"] = [f"roue avant {fr}", f"front {en} wheel", f"front {en} tire", f"front {en} tyre"]
        zones[f"rear_{side}_wheel"] = [f"roue arrière {fr}", f"rear {en} wheel", f"rear {en} tire", f"rear {en} tyre"]
        zones[f"side_{side}"] = [
            f"côté {fr_m}", f"flanc {fr_m}", f"latéral {fr_m}", f"latérale {fr}", f"{en} side", f"{en} hand side",
        ]
    return zones


# Canonical zone -> expressions (FR/EN). Written with accents; matching ignores them.
ZONES: dict[str, list[str]] = {
    "front_bumper": ["pare-chocs avant", "pare-choc avant", "bouclier avant", "front bumper"],
    "rear_bumper": ["pare-chocs arrière", "pare-choc arrière", "bouclier arrière", "rear bumper", "back bumper"],
    "front": ["avant du véhicule", "face avant", "vue avant", "partie avant", "front view", "front end", "front of the car"],
    "rear": ["arrière", "carrosserie arrière", "vue arrière", "partie arrière", "rear", "rear view", "rear end", "back of the car"],
    "hood": ["capot", "hood", "bonnet"],
    "roof": ["toit", "pavillon", "roof"],
    "windshield": ["pare-brise", "windshield", "windscreen"],
    "rear_window": ["lunette arrière", "vitre arrière", "rear window", "back window"],
    "trunk": ["coffre", "hayon", "trunk", "boot lid", "tailgate"],
    **_sided_zones(),
    # Unsided parts (only used when no side is given; the sided forms are longer and win).
    "headlight": ["phare", "headlight", "headlamp"],
    "mirror": ["rétroviseur", "mirror"],
    "wheel": ["roue", "jante", "pneu", "wheel", "rim", "tire", "tyre"],
}

# Position of each zone: (longitudinal, lateral); None = not specific / whole axis.
_POSITION: dict[str, tuple[str | None, str | None]] = {
    "front_bumper": ("front", None),
    "rear_bumper": ("rear", None),
    "front": ("front", None),
    "rear": ("rear", None),
    "hood": ("front", None),
    "windshield": ("front", None),
    "rear_window": ("rear", None),
    "trunk": ("rear", None),
    "roof": (None, None),
    "headlight": ("front", None),
    "mirror": (None, None),
    "wheel": (None, None),
}
for _side in _SIDES:
    for _part in ("door", "fender", "headlight", "wheel"):
        _POSITION[f"front_{_side}_{_part}"] = ("front", _side)
    for _part in ("door", "fender", "light", "wheel"):
        _POSITION[f"rear_{_side}_{_part}"] = ("rear", _side)
    _POSITION[f"{_side}_mirror"] = ("front", _side)
    _POSITION[f"side_{_side}"] = (None, _side)

# Broad zones that contain every zone sharing their axis value.
BROAD_ZONES = {"front", "rear", "side_left", "side_right"}
_REGIONS = BROAD_ZONES

# Explicit neighbours that the position rule does not capture (symmetric).
ADJACENCY: set[frozenset[str]] = {
    frozenset(p)
    for p in [
        ("hood", "windshield"),
        ("windshield", "roof"),
        ("roof", "rear_window"),
        ("front_bumper", "front_left_fender"),
        ("front_bumper", "front_right_fender"),
        ("front_bumper", "front_left_headlight"),
        ("front_bumper", "front_right_headlight"),
        ("rear_bumper", "rear_left_fender"),
        ("rear_bumper", "rear_right_fender"),
        ("rear_bumper", "rear_left_light"),
        ("rear_bumper", "rear_right_light"),
        ("rear_bumper", "trunk"),
    ]
}


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _normalize(text: str) -> str:
    return strip_accents(text).lower().replace("’", "'")


def _expr_pattern(expr: str) -> str:
    words = re.split(r"[\s\-']+", _normalize(expr).strip())
    return r"[\s\-']+".join(re.escape(w) + "s?" for w in words)


@lru_cache(maxsize=1)
def _compiled() -> list[tuple[str, re.Pattern[str]]]:
    return [
        (key, re.compile(rf"(?<![a-z0-9]){_expr_pattern(expr)}(?![a-z0-9])"))
        for key, exprs in ZONES.items()
        for expr in exprs
    ]


def find_zone_mentions(text: str) -> list[tuple[str, str]]:
    """[(zone_key, matched_text)] in order of appearance, longest match first, no overlaps.

    matched_text comes from the lower-cased, accent-free text.
    """
    if not text:
        return []
    norm = _normalize(text)
    candidates = []
    for key, pattern in _compiled():
        for m in pattern.finditer(norm):
            candidates.append((m.start(), -(m.end() - m.start()), m.end(), key, m.group(0)))
    candidates.sort()
    mentions, last_end = [], -1
    for start, _neg_len, end, key, matched in candidates:
        if start >= last_end:
            mentions.append((key, matched))
            last_end = end
    return mentions


def normalize_zones(text: str | None) -> list[str]:
    """Canonical zone keys found in text, in order of appearance, without duplicates."""
    keys: list[str] = []
    for key, _ in find_zone_mentions(text or ""):
        if key not in keys:
            keys.append(key)
    return keys


def zone_position(zone_key: str) -> tuple[str | None, str | None]:
    return _POSITION.get(zone_key, (None, None))


def zone_side(zone_key: str) -> str:
    """'front_left', 'rear', 'left', 'right', 'front'... or 'unknown'."""
    parts = [p for p in zone_position(zone_key) if p]
    return "_".join(parts) or "unknown"


def zones_adjacent(a: str, b: str) -> bool:
    if a == b or frozenset((a, b)) in ADJACENCY:
        return True
    (la, ta), (lb, tb) = zone_position(a), zone_position(b)
    # Same side and same front/rear, e.g. front_left_door / front_left_fender.
    if (la, ta) == (lb, tb) and (la or ta):
        return True
    # A broad region (front, rear, side_left, side_right) contains its zones.
    for region, (lr, tr), (lo, to) in ((a, (la, ta), (lb, tb)), (b, (lb, tb), (la, ta))):
        if region in _REGIONS and ((lr and lr == lo) or (tr and tr == to)):
            return True
    return False


def zones_overlap(a: list[str], b: list[str]) -> bool:
    """True if a zone is shared, or if two zones are adjacent."""
    return any(zones_adjacent(x, y) for x in a for y in b)
