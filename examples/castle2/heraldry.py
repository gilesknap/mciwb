"""
castle2's heraldry: what shows whose the castle is, and who trades in its
village.

- The castle's arms (`castle2_layout.ARMS_PATTERNS`: on cyan, a golden
  lozenge) are data: `castle_layout.ARMS` gives every cyan banner that
  castle's stages hang its patterns, and the towers' roofs fly them as
  pennants (`castle2_layout.TOWER_STYLE`). This module adds the two either
  side of the keep's great door (the keep stage).
- The middle gate's two square towers get hipped slate roofs over their
  merlons (the stair stage).
- The guilds' colours hang from the market cross and from a post in each
  corner of the square (the village stage): `castle2_layout.GUILDS`.

`checks` reads them all back: every banner with its patterns.
"""

from __future__ import annotations

import castle2_layout as C
import castle_lib as L
from castle2_layout import BANNER, GATE_BANNER_DX, GATEHOUSE, UD, WALL_H, XG, YU, V

from mciwb.builders import hip_roof
from mciwb.imports import Vec3


def keep_arms() -> None:
    """the arms either side of the keep's great door"""
    for x, y, z in C.KEEP_ARMS:
        L.set_block(V(x, y, z), L.wall_banner(BANNER, "south"))


def gate_roof_boxes() -> list[tuple[Vec3, Vec3]]:
    """the middle gate's square towers (castle's grand_stair): the corners
    of each one's top, at its merlons' level"""
    y = YU + WALL_H + 7
    return [(V(x1, y, UD - 6), V(x1 + 4, y, UD + 2)) for x1 in (XG - 9, XG + 5)]


def gate_roofs() -> None:
    """a hipped slate roof on each of the middle gate's towers, standing
    on its merlons"""
    for a, b in gate_roof_boxes():
        hip_roof(a, b, C.GATE_ROOF, overhang=1)


def guild_state(name: str) -> str:
    """a guild's banner as a block state (to place, or to test for)"""
    colour, patterns, _cell, facing = C.GUILDS[name]
    return f"minecraft:{colour}_wall_banner[facing={facing}]{C.banner_nbt(patterns)}"


def guilds() -> None:
    """a post in each corner of the square with a lantern on it, and the
    guilds' banners on the posts and on the market cross's arms"""
    for x, z in C.GUILD_POSTS:
        L.fill(V(x, 0, z), V(x, C.GUILD_Y, z), L.BRICK_WALL)
        L.set_block(V(x, C.GUILD_Y + 1, z), f"{L.LANTERN}[hanging=false]")
    for name, (_colour, _patterns, cell, _facing) in C.GUILDS.items():
        L.set_block(V(*cell), guild_state(name))


def arms_cells() -> dict[str, tuple[tuple[int, int, int], str]]:
    """where the castle's arms hang outdoors: what -> (local cell, the
    banner's block state). The gatehouse's two, the keep's two and every
    pennant of the castle's colour on a tower's roof"""
    out = {}
    z = GATEHOUSE[3] + 1
    for x in (XG - GATE_BANNER_DX, XG + GATE_BANNER_DX):
        out[f"the gatehouse at x {x}"] = ((x, 5, z), L.wall_banner(BANNER, "south"))
    for x, y, z in C.KEEP_ARMS:
        out[f"the keep's front at x {x}"] = ((x, y, z), L.wall_banner(BANNER, "south"))
    for name, (colour, cells) in C.tower_pennants().items():
        for k, cell in enumerate(cells):
            out[f"the {name}'s pennant {k + 1}"] = (cell, L.wall_banner(colour, "east"))
    return out


def checks(check) -> None:
    arms = arms_cells()
    bad = [
        f"{what} at {cell}"
        for what, (cell, state) in arms.items()
        if not L.is_block(V(*cell), state)
    ]
    ours = sum(1 for _c, state in arms.values() if C.ARMS[BANNER] in state)
    check(
        f"heraldry: {len(arms)} banners on the gatehouse, the keep and the"
        f" towers' roofs, {ours} of them the castle's arms"
        f"{' (not: ' + '; '.join(bad[:5]) + ')' if bad else ''}",
        not bad,
    )
    bad = [
        f"{name} at {cell}"
        for name, (_colour, _patterns, cell, _facing) in C.GUILDS.items()
        if not L.is_block(V(*cell), guild_state(name))
    ]
    check(
        f"heraldry: the {len(C.GUILDS)} guilds' banners in the square"
        f"{' (not: ' + '; '.join(bad) + ')' if bad else ''}",
        not bad,
    )
    # (the second course of each roof stands over the tower's corner)
    bad = [
        (a.x, a.y, a.z)
        for a, _b in gate_roof_boxes()
        if not L.is_block(Vec3(a.x, a.y + 2, a.z), C.GATE_ROOF)
    ]
    check(
        "heraldry: the middle gate's towers are roofed"
        f"{' (not: ' + str(bad) + ')' if bad else ''}",
        not bad,
    )
