"""
Castle 2: Castle Fable (``examples/castle``) with a lower bailey twice as
deep, filled with a village. Import this module before any of castle's: it
sets castle2's defaults in the environment (the bailey's depth, the site,
the name and the banner colour), puts ``examples/castle`` on the import
path, and then re-exports ``castle_layout``'s names, so that castle's
modules and castle2's see the same layout (the names castle2 uses are
imported explicitly below; any other castle_layout name is passed through
by ``__getattr__``)::

    import castle2_layout  # first
    import build_inner     # castle's, laid out for castle2

Local coordinates are castle's (see castle_layout): x east, y up from the
bailey's standing level, z south from the upper ward's north wall. With
BAILEY_DEPTH=162 the bailey is x 0..120, z 65..226 and the gate is at
z 218..226.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).parent
CASTLE = HERE.parent / "castle"
for folder in (HERE, CASTLE):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

# castle2's defaults: the site surveyed at x 550..700, z -200..70 (flat and
# dry, ground 62..72, higher in the north-west), a name and a banner colour
# no other castle in the world uses (Fable red, the one at 148,-262 purple,
# the one at -300,-40 yellow)
DEFAULTS = {
    "BAILEY_DEPTH": "162",
    "ORIGIN": "560,68,-190",
    "SPAWN": "32,74,-64",
    "NAME": "Fable II",
    "BANNER": "cyan",
}
for _key, _value in DEFAULTS.items():
    os.environ.setdefault(_key, _value)

_early = sys.modules.get("castle_layout")
if _early is not None and str(_early.LD) != os.environ["BAILEY_DEPTH"]:
    raise SystemExit("import castle2_layout before castle's modules")

import castle_layout  # noqa: E402
from castle_layout import (  # noqa: E402, F401  (re-exported for castle2's modules)
    ALCH,
    BANNER,
    BANNER2,
    BARRACKS,
    CELL_ROWS,
    CHAPEL,
    DUNGEON_Y,
    GATE_X1,
    GATE_X2,
    GATE_Z,
    GATEHOUSE,
    KEEP,
    KEEP_ROOF,
    LD,
    NAME,
    OPPOSITE,
    ORIGIN,
    PATHS,
    ROOFED_TOWERS,
    SEATS,
    SMITHY,
    SPAWN,
    STABLES,
    SUMMONED,
    TAG,
    TELEPORTS,
    TOWER_DOORS,
    TOWER_LEVELS,
    TOWER_STYLE,
    UD,
    VAULT_Y,
    WALL_H,
    WELL,
    WELL_GATE,
    XG,
    YU,
    ZS,
    V,
    W,
    layout_problems,
    site_box,
)


def __getattr__(name: str):
    """any other name of castle_layout's"""
    try:
        return getattr(castle_layout, name)
    except AttributeError:
        raise AttributeError(f"module 'castle2_layout' has no {name!r}") from None


# ---------------------------------------------------------------- heraldry
def banner_nbt(patterns: list[tuple[str, str]]) -> str:
    """a banner's NBT from its patterns, [(pattern, colour) ...], the first
    the lowest layer: e.g. [("rhombus", "yellow")]"""
    layers = ",".join(f'{{color:"{c}",pattern:"minecraft:{p}"}}' for p, c in patterns)
    return f"{{patterns:[{layers}]}}"


# the castle's arms: on its own colour (BANNER, cyan) a golden lozenge.
# Every banner of that colour that castle's stages and castle2's fly or
# hang bears them (castle_lib.wall_banner, round_tower's arms): the
# gatehouse's, the keep's front's, the walls', the towers' pennants, the
# great hall's. The second colour (BANNER2, blue) stays plain: the
# garrison's
ARMS_PATTERNS = [("rhombus", "yellow")]
castle_layout.ARMS[BANNER] = banner_nbt(ARMS_PATTERNS)
# the arms either side of the keep's great door (local), facing south
KEEP_ARMS = [(XG - 5, YU + 7, KEEP[3] + 1), (XG + 5, YU + 7, KEEP[3] + 1)]

# ---- the towers: each kind a family (castle_layout.TOWER_STYLE, keyword
# arguments of castle_lib.round_tower over what castle's stages pass).
# Roofs of slate (the corners, the keep), timber shingles (the mid-wall
# towers), red tile (the gate), copper (the keep's lantern, waxed: it
# stays as it is; the alchemist's is castle's, oxidized already).
# A tower with battlements keeps them, and its top stays a walk: its roof
# is a canopy on the merlons. A banner here is the one the roof flies
SLATE_ROOF = "minecraft:deepslate_tiles"
SHINGLE = "minecraft:spruce_planks"
ROOF_TILE = "minecraft:terracotta"
COPPER = "minecraft:waxed_weathered_copper"
LANTERN_RISE = 6  # the keep's lantern tower stands this much taller
for _name in castle_layout.BAILEY_TOWERS:
    if "corner" in _name:
        # the bailey's corners: slate, as the upper ward's, and the arms
        TOWER_STYLE[_name] = {
            "canopy": SLATE_ROOF,
            "band": SLATE_ROOF,
            "banner": BANNER,
            "pennant": 2,
        }
    elif "junction" in _name:
        # where the bailey meets the cliff, the tallest on the walls: slate
        # over a timber hoarding
        TOWER_STYLE[_name] = {
            "canopy": SLATE_ROOF,
            "hoarding": "spruce",
            "banner": BANNER2,
            "pennant": 2,
        }
    else:
        TOWER_STYLE[_name] = {"canopy": SHINGLE}
for _name in castle_layout.GATE_TOWERS:
    TOWER_STYLE[_name] = {
        "canopy": ROOF_TILE,
        "band": "minecraft:chiseled_stone_bricks",
        "plinth_block": "minecraft:polished_deepslate",
        "banner": BANNER,
        "pennant": 2,
    }
for _name in castle_layout.UPPER_TOWERS:
    if "corner" in _name:
        TOWER_STYLE[_name] = {"band": SLATE_ROOF, "banner": BANNER2, "pennant": 2}
    else:
        TOWER_STYLE[_name] = {"canopy": SHINGLE}
for _name in TOWER_LEVELS:
    if _name.startswith("keep turret"):
        TOWER_STYLE[_name] = {
            "band": "minecraft:chiseled_stone_bricks",
            "banner": BANNER,
            "pennant": 2,
        }
TOWER_STYLE["keep's lantern tower"] = {
    "roof": COPPER,
    "band": "minecraft:chiseled_stone_bricks",
    "banner": BANNER,
    "pennant": 3,
}
_y0, _floors, _top, _roofed, _stair = TOWER_LEVELS["keep's lantern tower"]
TOWER_LEVELS["keep's lantern tower"] = (
    _y0,
    _floors,
    _top + LANTERN_RISE,
    _roofed,
    _stair,
)
_cx, _cz, _r = TOWER_DOORS["keep's lantern tower"][:3]
# the highest block is still the rod on its roof: over the taller tower's
# cone and the mast of its pennant
castle_layout.HIGHEST += LANTERN_RISE + 2 * (
    TOWER_STYLE["keep's lantern tower"]["pennant"] - 1
)
ROOFED_TOWERS[ROOFED_TOWERS.index((_cx, _cz, _r, _top))] = (
    _cx,
    _cz,
    _r,
    _top + LANTERN_RISE,
)
# the gate's square towers either side of the middle gate (castle's
# grand_stair) get hipped slate roofs over their merlons (heraldry.py)
GATE_ROOF = "minecraft:deepslate_tile_stairs"


def tower_pennants() -> dict[str, tuple[str, list[tuple[int, int, int]]]]:
    """the banners each styled tower's roof flies: name -> (colour, their
    local cells, the lowest first), east of the roof's top (castle_lib's
    `cone_banner`; a canopy's eaves are 2 above the top floor)"""
    import castle_lib

    out = {}
    for name, style in TOWER_STYLE.items():
        roofed = TOWER_LEVELS[name][3]
        if not style.get("banner") or not (roofed or style.get("canopy")):
            continue
        cx, cz, r = TOWER_DOORS[name][:3]
        y = TOWER_LEVELS[name][2] + (0 if roofed else 2)
        p = castle_lib.cone_banner(cx, cz, r, y)
        out[name] = (
            style["banner"],
            [(int(p.x), int(p.y) + 2 * k, int(p.z)) for k in range(style["pennant"])],
        )
    return out


# every canopy that flies a banner is checked as castle's cones are
for _name, _style in TOWER_STYLE.items():
    if _style.get("canopy") and _style.get("banner"):
        _cx, _cz, _r = TOWER_DOORS[_name][:3]
        ROOFED_TOWERS.append((_cx, _cz, _r, TOWER_LEVELS[_name][2] + 2))


def castle2_problems() -> list[str]:
    """castle's layout check, plus castle2's own (houses, pens and lanes
    come in later phases)"""
    problems = layout_problems()
    if LD != 162:
        problems.append(f"castle2 is laid out for BAILEY_DEPTH=162, not {LD}")
        return problems
    import cmdblocks

    return problems + village_problems() + cmdblocks.layout_problems()


# ---------------------------------------------------------------- the village
# (local coordinates; all at the bailey's standing level 0)

# the market square, paved, with the main street (castle's gate path, x
# 58..62) running through it
SQUARE = (44, 147, 76, 165)  # x1, z1, x2, z2
MARKET_CROSS = (52, 156)  # a stone cross on steps in the square's west half
CLOCK_TOWER = (68, 156)  # the square's east half: kept clear for the clock tower
# the guilds' colours in the square (none of them the castle's cyan): a
# banner on each arm of the market cross and one on a post in each corner
# of the square. name -> (field, patterns, the banner's local cell, the
# way it faces: away from the arm or post it hangs on)
GUILD_POSTS = [(45, 148), (75, 148), (45, 164), (75, 164)]  # x, z
GUILD_Y = 4  # the banners' level: their cloth hangs over head height
GUILDS: dict[str, tuple[str, list[tuple[str, str]], tuple[int, int, int], str]] = {
    "the bakers": (
        "yellow",
        [("circle", "brown")],
        (MARKET_CROSS[0] - 2, GUILD_Y, MARKET_CROSS[1]),
        "west",
    ),
    "the butchers": (
        "red",
        [("stripe_center", "white")],
        (MARKET_CROSS[0] + 2, GUILD_Y, MARKET_CROSS[1]),
        "east",
    ),
    "the brewers": (
        "orange",
        [("half_horizontal", "black")],
        (46, GUILD_Y, 148),
        "east",
    ),
    "the carpenters": (
        "brown",
        [("straight_cross", "yellow")],
        (74, GUILD_Y, 148),
        "west",
    ),
    "the fletchers": (
        "green",
        [("triangle_bottom", "white")],
        (46, GUILD_Y, 164),
        "east",
    ),
    "the weavers": ("white", [("small_stripes", "red")], (74, GUILD_Y, 164), "west"),
}
# the lanes round the square, joining the main street; the north and south
# lanes run on past the ring to the houses by the walls (x1, z1, x2, z2)
LANES = {
    "north lane": (8, 131, 112, 133),
    "south lane": (8, 176, 112, 178),
    "west lane": (26, 131, 28, 178),
    "east lane": (94, 131, 96, 178),
}

# the houses: (name, corner x, corner z, width, depth, facing, options). The
# corner is the north-west corner of the ground floor; width runs along the
# street the house faces, depth back from it (see house.medieval_house).
# Each keeps its jetties and eaves off the lanes, the square and the
# streets, with at least 3 blocks between neighbours (village_problems
# checks it); roofs, heights and sizes vary so that no row reads as a
# terrace. The houses stay within z 120..190 (the mill is south of it).
SPRUCE = "minecraft:spruce_stairs"
DARK_OAK = "minecraft:dark_oak_stairs"
SLATE = "minecraft:deepslate_tile_stairs"
MUD = "minecraft:mud_brick_stairs"
TILE = "minecraft:brick_stairs"
HOUSES: list[tuple[str, int, int, int, int, str, dict]] = [
    # north of the north lane, facing it
    (
        "cottage n1",
        9,
        125,
        7,
        5,
        "south",
        {"floors": 1, "jetty": 0, "roof_block": MUD, "window_boxes": True},
    ),
    (
        "house n2",
        21,
        125,
        7,
        5,
        "south",
        {"jetty": 0, "roof": "hip", "roof_block": DARK_OAK, "ground": "timber"},
    ),
    ("baker", 33, 121, 9, 8, "south", {"contents": "baker", "roof_block": TILE}),
    (
        "butcher",
        47,
        121,
        8,
        6,
        "south",
        {"contents": "butcher", "floors": 4, "roof": "hip", "roof_block": SLATE},
    ),
    (
        "tailor",
        64,
        121,
        8,
        7,
        "south",
        {"contents": "tailor", "floors": 3, "ground": "timber"},
    ),
    (
        "house n6",
        77,
        121,
        10,
        8,
        "south",
        {"roof": "gable_cross", "roof_block": DARK_OAK, "window_boxes": True},
    ),
    (
        "candlemaker",
        92,
        121,
        8,
        8,
        "south",
        {"contents": "candlemaker", "roof_block": MUD, "frame": "braced"},
    ),
    (
        "house n8",
        105,
        122,
        7,
        6,
        "south",
        {"floors": 3, "roof_block": SLATE, "windows": "shuttered"},
    ),
    # between the north lane and the square, facing it
    (
        "house c1",
        30,
        135,
        8,
        9,
        "south",
        {"floors": 3, "roof_block": TILE, "ground": "timber", "window_boxes": True},
    ),
    (
        "apothecary",
        43,
        135,
        9,
        8,
        "south",
        {"contents": "apothecary", "roof": "hip", "roof_block": SLATE},
    ),
    (
        "cartographer",
        64,
        135,
        8,
        9,
        "south",
        {"contents": "cartographer", "floors": 3, "roof": "gable_cross"},
    ),
    (
        "house c4",
        78,
        135,
        11,
        9,
        "south",
        {"roof_block": MUD, "jetty_sides": "front+sides", "frame": "close_studding"},
    ),
    # the square's west and east sides, facing it
    (
        "tavern",
        31,
        151,
        11,
        10,
        "east",
        {
            "contents": "tavern",
            "floors": 3,
            "roof": "gable_cross",
            "roof_block": DARK_OAK,
            "window_boxes": True,
        },
    ),
    ("house w2", 33, 167, 8, 8, "east", {"roof": "hip", "roof_block": TILE}),
    (
        "cobbler",
        79,
        151,
        8,
        9,
        "west",
        {"contents": "cobbler", "roof_block": SLATE, "ground": "timber"},
    ),
    (
        "weaver",
        80,
        164,
        9,
        9,
        "west",
        {"contents": "weaver", "floors": 3, "windows": "shuttered"},
    ),
    # south of the square, facing it
    (
        "fletcher",
        47,
        168,
        8,
        6,
        "north",
        {"contents": "fletcher", "roof_block": MUD, "frame": "braced"},
    ),
    (
        "carpenter",
        64,
        168,
        8,
        7,
        "north",
        {"contents": "carpenter", "roof": "hip", "roof_block": DARK_OAK},
    ),
    # south of the south lane, facing it
    ("house l1", 9, 181, 8, 8, "north", {"roof_block": SLATE, "window_boxes": True}),
    (
        "house l2",
        22,
        182,
        7,
        7,
        "north",
        {"floors": 3, "roof": "hip", "roof_block": SPRUCE, "ground": "timber"},
    ),
    (
        "house l3",
        34,
        181,
        9,
        8,
        "north",
        {"roof": "gable_cross", "roof_block": TILE, "windows": "shuttered"},
    ),
    ("house l4", 48, 181, 7, 6, "north", {"roof_block": DARK_OAK, "jetty": 0}),
    (
        "house l5",
        64,
        181,
        8,
        8,
        "north",
        {"roof_block": MUD, "frame": "close_studding", "ground": "timber"},
    ),
    (
        "house l6",
        77,
        182,
        7,
        7,
        "north",
        {"floors": 3, "roof_block": SLATE, "window_boxes": True},
    ),
    (
        "house l7",
        90,
        181,
        8,
        8,
        "north",
        {"roof": "hip", "roof_block": SPRUCE, "jetty_sides": "front+sides"},
    ),
    ("house l8", 104, 181, 8, 6, "north", {"roof_block": TILE, "ground": "timber"}),
    # by the west wall, facing the west lane
    (
        "house ws1",
        14,
        135,
        9,
        10,
        "east",
        {"roof_block": DARK_OAK, "window_boxes": True},
    ),
    (
        "house ws2",
        14,
        149,
        11,
        9,
        "east",
        {"floors": 3, "roof": "gable_cross", "roof_block": SLATE, "ground": "timber"},
    ),
    ("house ws3", 15, 165, 9, 8, "east", {"roof": "hip", "roof_block": MUD}),
    # by the east wall, facing the east lane
    (
        "house es1",
        100,
        135,
        9,
        11,
        "west",
        {"floors": 3, "roof_block": TILE, "frame": "braced"},
    ),
    (
        "house es2",
        99,
        149,
        8,
        10,
        "west",
        {"roof_block": SPRUCE, "ground": "timber", "windows": "shuttered"},
    ),
    ("house es3", 99, 162, 9, 9, "west", {"roof": "hip", "roof_block": DARK_OAK}),
]

# the looks of each house (house.INFILLS, WOODS, CHIMNEYS): its plaster,
# the wood of its frame, of its door (None: the frame's), its chimney, and
# whether it has window boxes. A village of limewash, cream and pink
# washes and bare daub in frames of dark oak, spruce and oak: neighbours
# differ, the shops keep to limewash and cream (the tavern and the smarter
# ones with stone chimneys), bare daub is for the plainer homes, and about
# half the houses have flowers under their windows
LOOKS: dict[str, tuple[str, str, str | None, str, bool]] = {
    "cottage n1": ("daub", "oak", None, "cobblestone", True),
    "house n2": ("calcite", "spruce", None, "bricks", False),
    "baker": ("cream", "dark_oak", None, "bricks", True),
    "butcher": ("calcite", "dark_oak", "spruce", "stone_bricks", False),
    "tailor": ("pink", "dark_oak", None, "bricks", True),
    "house n6": ("cream", "spruce", None, "bricks", True),
    "candlemaker": ("calcite", "spruce", None, "bricks", True),
    "house n8": ("daub", "oak", None, "stone_bricks", False),
    "house c1": ("pink", "oak", None, "bricks", True),
    "apothecary": ("calcite", "dark_oak", None, "stone_bricks", False),
    "cartographer": ("cream", "dark_oak", "oak", "bricks", True),
    "house c4": ("calcite", "spruce", None, "bricks", False),
    "tavern": ("cream", "dark_oak", None, "stone_bricks", True),
    "house w2": ("pink", "spruce", None, "bricks", False),
    "cobbler": ("calcite", "oak", None, "bricks", False),
    "weaver": ("pink", "dark_oak", None, "bricks", True),
    "fletcher": ("cream", "spruce", None, "cobblestone", False),
    "carpenter": ("calcite", "oak", None, "bricks", True),
    "house l1": ("pink", "dark_oak", None, "bricks", True),
    "house l2": ("calcite", "spruce", None, "bricks", False),
    "house l3": ("daub", "oak", None, "mud_bricks", True),
    "house l4": ("cream", "spruce", None, "cobblestone", False),
    "house l5": ("calcite", "dark_oak", "spruce", "bricks", False),
    "house l6": ("pink", "spruce", None, "bricks", True),
    "house l7": ("cream", "dark_oak", None, "bricks", False),
    "house l8": ("daub", "oak", None, "mud_bricks", False),
    "house ws1": ("cream", "dark_oak", None, "bricks", True),
    "house ws2": ("calcite", "spruce", None, "bricks", True),
    "house ws3": ("pink", "dark_oak", None, "bricks", False),
    "house es1": ("calcite", "dark_oak", None, "stone_bricks", False),
    "house es2": ("daub", "oak", None, "mud_bricks", False),
    "house es3": ("cream", "spruce", None, "bricks", True),
}
for _house in HOUSES:
    _infill, _wood, _door, _chimney, _boxes = LOOKS[_house[0]]
    _house[6].update(infill=_infill, wood=_wood, door=_door, chimney_block=_chimney)
    _house[6]["window_boxes"] = _boxes or _house[6].get("window_boxes", False)


# ---- the south of the bailey: pens and paddocks along the walls, the
# kitchen garden and allotments, a frog pond (x1, z1, x2, z2: the fence
# ring), and what lives in each. The gates open north onto the pen lane.
PEN_LANE = (12, 190, 57, 191)  # from the pens to the main street
PENS = {
    "cow pen": ((12, 192, 27, 205), {"cow": 4, "cow calf": 1}),
    "sheep pen": ((30, 192, 43, 205), {"sheep": 5}),
    "pig pen": ((46, 192, 55, 205), {"pig": 3, "pig piglet": 1}),
    "chicken run": ((12, 208, 24, 216), {"chicken": 6}),
    "goat pen": ((27, 208, 41, 216), {"goat": 3, "goat kid": 1}),
    "rabbit hutch": ((44, 208, 55, 216), {"rabbit": 4}),
    "frog pond": ((90, 208, 106, 216), {"frog": 3}),
}
GARDEN = (66, 192, 88, 205)  # the allotments, with a scarecrow (the mill east of them)
# the water mill (machines_bailey.py): its plot (x1, z1, x2, z2), east of the
# allotments and north of the frog pond
MILL = (92, 192, 108, 205)
BEEHIVES = [(10, 37), (14, 37), (18, 37)]  # by the upper ward's garden (at YU)


def pen_animals() -> dict[str, int]:
    """every animal the pens hold, by entity type (young ones included)"""
    out: dict[str, int] = {}
    for _box, animals in PENS.values():
        for what, n in animals.items():
            kind = what.split()[0]
            out[kind] = out.get(kind, 0) + n
    return out


def village_houses(origin=None):
    """every house of the village, as `house.House` (its blocks not placed),
    at ``origin`` (default: the world position of local 0, 0, 0)"""
    from house import house_blocks

    from mciwb.imports import Vec3

    o = V(0, 0, 0) if origin is None else origin
    out = {}
    for k, (name, x, z, width, depth, facing, opts) in enumerate(HOUSES):
        out[name] = house_blocks(
            Vec3(o.x + x, o.y, o.z + z), width, depth, facing=facing, seed=k, **opts
        )
    return out


def _cells(x1: int, z1: int, x2: int, z2: int) -> set[tuple[int, int]]:
    return {(x, z) for x in range(x1, x2 + 1) for z in range(z1, z2 + 1)}


def village_footprints() -> dict[str, set[tuple[int, int]]]:
    """the (x, z) cells (local) of each house (eaves and jetties included),
    the square, the market cross and the clock tower's plot, and each lane"""
    from mciwb.imports import Vec3

    out = {
        f"house '{name}'": h.footprint
        for name, h in village_houses(Vec3(0, 0, 0)).items()
    }
    for name, (box, _animals) in PENS.items():
        out[name] = _cells(*box)
    out["the allotments"] = _cells(*GARDEN)
    out["the mill"] = _cells(*MILL)
    out["market cross"] = _cells(
        MARKET_CROSS[0] - 1,
        MARKET_CROSS[1] - 1,
        MARKET_CROSS[0] + 1,
        MARKET_CROSS[1] + 1,
    )
    out["clock tower"] = _cells(
        CLOCK_TOWER[0] - 2, CLOCK_TOWER[1] - 2, CLOCK_TOWER[0] + 2, CLOCK_TOWER[1] + 2
    )
    return out


def village_problems() -> list[str]:
    """the houses against the round towers (out to radius + 1), castle's
    buildings, stairs, paths and signs, the lanes, the square and each other"""
    from castle_layout import ROUND_TOWERS, footprints

    problems = []
    feet = village_footprints()
    houses = {
        n: c
        for n, c in feet.items()
        if n.startswith("house ") or n in PENS or n in ("the allotments", "the mill")
    }
    castle = footprints()
    open_ground = {
        **{n: _cells(*r) for n, r in LANES.items()},
        "the square": _cells(*SQUARE),
        "the pen lane": _cells(*PEN_LANE),
    }
    for name, cells in houses.items():
        for tname, (cx, cz, r) in ROUND_TOWERS.items():
            rr = (r + 1 + 0.5) ** 2
            if any((x - cx) ** 2 + (z - cz) ** 2 <= rr for x, z in cells):
                problems.append(f"{name} overlaps the {tname}")
        for other, ocells in {**castle, **open_ground}.items():
            hit = cells & ocells
            if hit:
                problems.append(f"{name} overlaps {other} at {sorted(hit)[:3]}")
        if not all(4 <= x <= 116 and UD + 1 <= z <= ZS - 4 for x, z in cells):
            problems.append(f"{name} is not inside the bailey")
    names = list(houses)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            if houses[a] & houses[b]:
                problems.append(
                    f"{a} overlaps {b} at {sorted(houses[a] & houses[b])[:3]}"
                )
    # at least 3 blocks between two houses' eaves, so that rows do not read
    # as terraces; every house within the village's part of the bailey
    homes = [n for n in names if n.startswith("house ")]
    near = {
        n: {
            (x + dx, z + dz)
            for x, z in feet[n]
            for dx in range(-3, 4)
            for dz in range(-3, 4)
        }
        for n in homes
    }
    for i, a in enumerate(homes):
        if not all(120 <= z <= 190 for _x, z in feet[a]):
            problems.append(f"{a} is not within z 120..190")
        for b in homes[i + 1 :]:
            if near[a] & feet[b]:
                problems.append(f"{a} is less than 3 blocks from {b}")
    # every house: stairs climbable, stands and seats usable, white walls,
    # every storey furnished, a clue spot (house.house_problems)
    from house import house_problems

    for name, h in village_houses().items():
        problems += [f"house '{name}': {p}" for p in house_problems(h)]
    for fixture in ("market cross", "clock tower"):
        if not feet[fixture] <= _cells(*SQUARE):
            problems.append(f"the {fixture} is not in the square")
        for name, cells in castle.items():
            if feet[fixture] & cells:
                problems.append(f"the {fixture} overlaps {name}")
    return problems


def _tavern_door() -> tuple[int, int, int]:
    from mciwb.imports import Vec3

    h = village_houses(Vec3(0, 0, 0))["tavern"]
    return (int(h.outside.x), 0, int(h.outside.z))


# castle2's places for visitors, added to castle's (castle's verify checks
# each lands on a floor with head room, and the guide lists them)
TELEPORTS.update(
    {
        "the market square, by the cross": (55, 0, 152),
        "the tavern's door": _tavern_door(),
        "the pens, on the pen lane": (34, 0, 190),
        "the allotments' gate": (70, 0, 191),
        "the mill's door": (98, 0, 191),
        "the clock tower's door": (65, 0, 156),
        "the archery range's shooting line": (37, 0, 80),
    }
)

# ---- phase 6: the secrets, the machines that open them and their clues.
# One entry per secret (castle's old ones included), in the order of the
# clue trail (each secret's clues lead on to the next):
#   "name": {
#       "machine": the machine that opens it ("lectern lock" ...), or castle's
#                  mechanism ("library bookshelf door" ...),
#       "where": (x, y, z) local: where the machine is worked (its trigger),
#       "opens": what it opens or gives,
#       "solution": how to work it (the guide's spoilers),
#       "clues": [(kind, (x, y, z) local, what it says or shows), ...]:
#                kind is "book", "sign", "frame", "map", "trade", "banner",
#                "path", "painting" ...; at least two per secret,
#   }
# verify checks every clue is in place and works every machine.
SECRETS: dict[str, dict] = {}

# ---- phase 6: the machines of machines_upper.py and organ.py (local)
# the lectern lock: the base of its sliding bookcase door in the library's
# east bookcase wall (frame: a east, b south); the lectern is at b = 7
LECTERN_LOCK = (58, YU + 10, 28)
LECTERN_PAGE = 13  # the page (1..15) that opens it
LECTERN_PAGES = 15
# how long (ticks) the book must lie open at the page before the door moves
# (play.py: someone leafing through the book for the page that works turns
# past it; the Founder's Testament says to wait)
LECTERN_PATIENCE = 80
# the astrolabe: floor levers in the alchemist's laboratory, (x, z): on?
ASTROLABE_LEVERS = {
    (16, 20): True,
    (16, 22): False,
    (16, 24): True,
    (20, 20): False,
    (20, 22): True,
    (20, 24): True,
}
ASTROLABE_PANEL = (19, 25)  # the floor panel (x, z) that slides open
# the star chart on the laboratory's west wall: a sea lantern for each lever
# that must be on, black for one that must be off (the near row high)
ASTROLABE_CHART = {
    (x, z): (13, YU + (3 if x == 16 else 2), z) for (x, z) in ASTROLABE_LEVERS
}
ENGINE_BELL = (23, YU + 25, 23)
# the transmuter on the tower's third floor: its filter hopper
TRANSMUTER = (20, YU + 18, 22)
TRANSMUTER_KEY = "amethyst_shard"
TRANSMUTER_REWARD = "nether_star"
# the copper puzzle: the vault's west wall, row 0 at y 9, columns z 23..28
COPPER_GRID = (49, VAULT_Y + 1, 23)
# lit at the start (column b, row h); the solution presses the buttons
COPPER_START = {(2, 0), (1, 1)}
COPPER_SOLUTION = [(1, 0), (5, 0), (2, 1)]
INNER_VAULT_DOOR = (49, VAULT_Y, 18)  # frame: a west, b south
# the organ: keys C D E F G A at x 87..92 on the chapel's north wall (z 16)
ORGAN_KEYS = (87, 92)
ORGAN_TUNE = ("F", "C", "G", "D")

SECRETS.update(
    {
        "the hidden study": {
            "machine": "lectern lock",
            "where": (57, YU + 10, 35),
            "opens": "a bookcase in the library's east wall slides aside onto a "
            "study hidden in the wall, with a chest (amethyst shards, "
            "diamonds, gold)",
            "solution": f"turn the Book of Hours on the lectern by the east "
            f"bookcases to page {LECTERN_PAGE} and leave it open there for "
            f"{LECTERN_PATIENCE // 20} seconds: the shelves do not move while "
            "the pages are being turned",
            "page": LECTERN_PAGE,
            "clues": [
                (
                    "book",
                    (58, YU + 10, 35),
                    f"the Book of Hours: page {LECTERN_PAGE} speaks of the "
                    "thirteenth hour that opens what the twelve keep shut",
                ),
            ],
        },
        "the alchemist's cellar": {
            "machine": "astrolabe",
            "where": (18, YU, 22),
            "opens": "a floor panel by the laboratory's door slides aside "
            "onto a ladder down to a cellar with a chest",
            "solution": "levers on at "
            + ", ".join(f"({x}, {z})" for (x, z), on in ASTROLABE_LEVERS.items() if on)
            + "; off at "
            + ", ".join(
                f"({x}, {z})" for (x, z), on in ASTROLABE_LEVERS.items() if not on
            ),
            "levers": dict(ASTROLABE_LEVERS),
            "clues": [
                (
                    "chart",
                    (13, YU + 2, 22),
                    "the star chart on the laboratory's west wall: lit stars "
                    "for the levers that must be on (upper row: the levers by "
                    "the wall, lower row: the far ones)",
                ),
                ("sign", (14, YU + 4, 22), "As above, so below"),
            ],
        },
        "the engine's bell": {
            "machine": "engine",
            "where": ENGINE_BELL,
            "opens": "the engine's east chase ends in a lamp and a bell that "
            "ring while the astrolabe is set",
            "solution": "set the astrolabe; a copper pipe of torches carries it "
            "up the tower",
            "clues": [("pipe", (22, YU, 24), "a copper pipe up the tower's east wall")],
        },
        "the transmuter": {
            "machine": "transmuter",
            "where": (TRANSMUTER[0] - 1, TRANSMUTER[1] + 1, TRANSMUTER[2] - 1),
            "opens": f"gives back the {TRANSMUTER_KEY} with a {TRANSMUTER_REWARD} "
            "in its tray (16 in stock)",
            "solution": f"drop an {TRANSMUTER_KEY} into the transmuter's hopper",
            "key": TRANSMUTER_KEY,
            "reward": TRANSMUTER_REWARD,
            "clues": [
                ("chest", (59, YU + 12, 39), "amethyst shards in the hidden study"),
                ("chest", (20, 11, 21), "amethyst shards in the alchemist's cellar"),
            ],
        },
        "the crypt's second chamber": {
            "machine": "organ",
            "where": (89, YU, 18),
            "opens": "a door in the crypt's south wall slides aside onto the "
            "second chamber: the organist's tomb and a chest",
            "solution": "play " + " ".join(ORGAN_TUNE) + " on the chapel's organ "
            "(keys C D E F G A from the west); a wrong key starts again, with "
            "a sour note and a puff of smoke; a key in its turn chimes",
            "tune": list(ORGAN_TUNE),
            "clues": [
                (
                    "sign",
                    (97, 8, 27),
                    "Brother Cantor's tomb in the crypt: Play me home: "
                    + "  ".join(ORGAN_TUNE),
                ),
                ("sign", (88, YU + 2, 17), "the organ's keys: C D E / F G A"),
            ],
        },
        "the inner vault": {
            "machine": "copper puzzle",
            "where": (50, VAULT_Y, 25),
            "opens": "a door in the vault's west wall slides aside onto the "
            "inner vault: the Founder's hoard (a nether star, an elytra, a "
            "trident, netherite) and his last word, the end of the trail",
            "solution": "press the buttons at (column, row) "
            + ", ".join(str(b) for b in COPPER_SOLUTION)
            + " (columns from the north, row 0 the lower) to light every bulb",
            "start": sorted(COPPER_START),
            "presses": list(COPPER_SOLUTION),
            "clues": [],
        },
    }
)

# ---- phase 6: the bailey's machines (machines_bailey.py), local coordinates
# the listening door: the lower cell of the sliding door in the oubliette's
# west wall (the hidden space and the ossuary are west of it); a bell before
# a carved face 5 blocks south of it, a sculk sensor tuned to bells behind
LISTENING_DOOR = (91, -15, 125)
# the archery range in the barracks yard: the target (on its post, facing
# west; its straw butt and the cache east of it) and the shooting line's x
ARCHERY_TARGET = (51, 1, 80)
ARCHERY_LINE = 38
# the mill: the house's north-west corner (11 x 9, door north), the water
# wheel's hub (in the race east of the house), and the secret door in the
# house's south wall (lower cell) with the tunnel at x 95 down to the
# dungeon's guard room (castle's, its south wall at z 140)
MILL_HOUSE = (93, 0, 193)
MILL_WHEEL = (107, 1, 197)
MILL_DOOR = (95, 0, 201)
MILL_TUNNEL = (95, -8, 140)  # x, standing level, the guard room wall's z
SECRETS.update(
    {
        "the ossuary": {
            "machine": "listening door",
            "where": (92, -15, 130),
            "opens": "a sliding door in the oubliette's west wall (91, -15, 125)"
            " onto a hidden ossuary (x 81..87, z 120..128) with the founder's"
            " reliquary (a chest, with the prospector's pick in it) and, through"
            " an iron door in its south wall, the restless dead",
            "solution": "In the oubliette, ring the bell before the carved face"
            " in the west wall: a calibrated sculk sensor behind the face hears"
            " only bells (vibration frequency 11) and the wall beside it slides"
            " open. Ring it again to shut it; inside, the ossuary's own bell"
            " does the same. Footsteps, arrows, the pit's trapdoors, doors and"
            " chests opening do nothing.",
            "clues": [
                ("sign", (92, -13, 130), "The dead hear / only the bell"),
                (
                    "carving",
                    (91, -14, 130),
                    "a carved face (chiseled polished"
                    " blackstone) in the oubliette's west wall, a bell before it",
                ),
            ],
        },
        "the archery cache": {
            "machine": "archery lock",
            "where": ARCHERY_TARGET,
            "opens": "an iron hatch behind the target's straw butt (55, 0, 80)"
            " over a barrel: arrows, a bow and a note",
            "solution": "From the shooting line (x 38: bows and an arrow dropper"
            " with a button are there) hit the target's bullseye: only a"
            " bullseye gives 15, the comparator behind it passes nothing less,"
            " and a copper bulb latches the hatch open. Another bullseye shuts"
            " it. Three lamps on the butt show how near a shot came: one for"
            " a hit, two for the inner half, three for a near miss.",
            "clues": [
                ("sign", (37, 0, 77), "Archery range / a true eye / opens the stores"),
            ],
        },
        "the miller's way": {
            "machine": "water wheel and mill",
            "where": (99, 1, 200),
            "opens": "the wall beside the mill's fireplace (95, 0, 201): a"
            " ladder down to a tunnel north to the dungeon's guard room"
            " (95, -8, 140)",
            "solution": "Pull the lever marked 'Sluice' on the mill's south"
            " wall (it does not stop the wheel): the stones beside the hearth"
            " slide aside. The lever on the far side (on the brick in the"
            " passage) opens it from within.",
            "clues": [
                ("sign", (100, 1, 200), "Sluice"),
                (
                    "mark",
                    (95, 2, 201),
                    "a mason's mark (chiseled stone bricks) over the stones that move",
                ),
            ],
        },
    }
)

# ---- protection (protect.py, cmdblocks.py). Visitors in survival mode are
# put in adventure mode while they are in the zone: the site box and this
# much round it, at any height. Each is tagged with ZONE_TAG while the zone
# holds them, and put back in survival when they leave it
ZONE_MARGIN = 8
ZONE_TAG = f"{TAG}.zone"
DIMENSION = "minecraft:overworld"
# the command bank (local x1, y1, z1, x2, y2, z2): a box of stone bricks in
# the upper ward's fill, south-west of the keep, that holds every command
# block (its top layer the store of master copies, rows of commands on
# every second layer below). It must lie in one chunk (cmdblocks.layout_problems), which the
# protect stage leaves forceloaded: the only chunk that is
COMMAND_BANK = (33, 0, 47, 46, 12, 60)


def zone_box() -> tuple[int, int, int, int]:
    """the adventure zone in the world: x1, z1, x2, z2 (every height)"""
    a, b = site_box()
    return (
        int(a.x) - ZONE_MARGIN,
        int(a.z) - ZONE_MARGIN,
        int(b.x) + ZONE_MARGIN,
        int(b.z) + ZONE_MARGIN,
    )


def zone_selector() -> str:
    """the zone as an entity selector's box, bedrock to the build limit"""
    x1, z1, x2, z2 = zone_box()
    return f"x={x1},y=-64,z={z1},dx={x2 - x1},dy=384,dz={z2 - z1}"


# ---- play (play.py): what makes the castle a game for more than one
# visitor. Local coordinates
# the Steward's bell: a button on the north wall of the gatehouse's winch
# room (over the guard room, up its stair) that sets the castle to rights
STEWARD_BELL = (GATEHOUSE[0] + 10, 5, GATEHOUSE[1] + 1)
# Hal the Crier, just inside the gate west of the main street, and his
# notice board east of it (its west post; the signs face the gate)
CRIER = (GATE_X1 - 2, 0, GATEHOUSE[1] - 5)
NOTICE_BOARD = (GATE_X2 + 2, 0, GATEHOUSE[1] - 5)
# the starter purse: emeralds, once for each player (tag PURSE_TAG), on
# coming into this box (x1, y1, z1, x2, y2, z2): the gate passage, the
# guard room and the bailey just inside, where the crier stands
PURSE_BOX = (GATEHOUSE[0] + 7, -1, GATEHOUSE[1] - 7, GATE_X2 + 5, 3, GATEHOUSE[3])
PURSE = 5
PURSE_TAG = f"{TAG}.purse"
# the crier greets once for each visit: the tag is put on at the gate and
# taken off when the player is out of the zone's box (zone_selector)
VISIT_TAG = f"{TAG}.visit"
# the restless dead: a chamber south of the ossuary (its inside, x1, y1, z1,
# x2, y2, z2), its iron door in its north wall (the lower cell; the cell
# north of it is the way through the ossuary's wall)
CHARNEL = (77, -15, 131, 86, -12, 141)
CHARNEL_DOOR = (85, -15, 130)
FIGHT_TAG = f"{TAG}.fight"  # on every mob of a wave, and on nothing else
# the caches behind weak walls (loot.WEAK_WALL), which only the prospector's
# pick breaks: (the wall block, the barrel behind it, the way the barrel
# faces: towards whoever broke the wall)
CACHES = {
    "the restless dead": ((76, -15, 138), (75, -15, 138), "east"),
    "the miller's way": ((94, -8, 170), (93, -8, 170), "east"),
    "the guard room": ((100, -8, 137), (101, -8, 137), "west"),
    "the alchemist's cellar": ((14, 11, 22), (13, 11, 22), "east"),
}

BAILEY_DEPTH_NOTE = (
    f"Its lower bailey is {LD} blocks deep (BAILEY_DEPTH), with a village in it."
)
