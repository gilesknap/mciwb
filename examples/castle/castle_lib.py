"""
Building blocks for the castle: bulk fills, round towers, battlements, and
the redstone mechanisms (portcullis, bookshelf door, pit trap, arrow trap).

Everything goes through a `Placer`, which raises `BuildError` if the server
rejects a command, so a typo in a block name stops the build at once.
All block names are 26.3 ids (``minecraft:iron_chain`` not ``chain``).
"""

from __future__ import annotations

import random
import re
from collections.abc import Iterable

from castle_layout import ARMS, TAG, seat_facing
from mcipc.rcon.enumerations import FillMode

from mciwb.builders.paths import stairway, trace_path
from mciwb.builders.placer import Placer, rectangles
from mciwb.imports import Vec3
from mciwb.threads import get_client, reply_matches, retry_command

AIR = "minecraft:air"
STONE = "minecraft:stone"
BRICK = "minecraft:stone_bricks"
MOSSY = "minecraft:mossy_stone_bricks"
CRACKED = "minecraft:cracked_stone_bricks"
CHISELED = "minecraft:chiseled_stone_bricks"
BRICK_STAIRS = "minecraft:stone_brick_stairs"
BRICK_SLAB = "minecraft:stone_brick_slab"
BRICK_WALL = "minecraft:stone_brick_wall"
DARK = "minecraft:polished_deepslate"
DARK_BRICK = "minecraft:deepslate_bricks"
DARK_TILES = "minecraft:deepslate_tiles"
ANDESITE = "minecraft:polished_andesite"
COBBLE = "minecraft:cobblestone"
MOSSY_COBBLE = "minecraft:mossy_cobblestone"
PLANKS = "minecraft:dark_oak_planks"
SPRUCE = "minecraft:spruce_planks"
BARS = "minecraft:iron_bars"
LANTERN = "minecraft:lantern"
SOUL_LANTERN = "minecraft:soul_lantern"
CHAIN = "minecraft:iron_chain"
WATER = "minecraft:water"
GLASS = "minecraft:glass_pane"
DUST = "minecraft:redstone_wire"
PISTON_DOWN = "minecraft:sticky_piston[facing=down]"
PISTON_UP = "minecraft:sticky_piston[facing=up]"

_rng = random.Random(1234)


def placer() -> Placer:
    return Placer(get_client())


def fill(
    a: Vec3,
    b: Vec3,
    block: str,
    mode: FillMode | None = None,
    filter: str | None = None,
) -> None:
    """fill a box of any size (split into /fill commands of 32768 blocks)"""
    placer().fill(a, b, block, mode, filter)


def keep(a: Vec3, b: Vec3, block: str) -> None:
    """fill only the air in a box"""
    placer().fill(a, b, block, FillMode.KEEP)


def seal(a: Vec3, b: Vec3, block: str) -> None:
    """
    Make a box solid without touching what is solid already: the lining of
    an underground passage that runs close to other parts of the castle.
    Air (a cave), water and lava (an aquifer) and sand and gravel (which
    would fall in) all become ``block``.
    """
    p = placer()
    p.fill(a, b, block, FillMode.KEEP)
    for loose in (
        "minecraft:water",
        "minecraft:lava",
        "#minecraft:sand",
        "minecraft:gravel",
    ):
        p.fill(a, b, block, FillMode.REPLACE, loose)


def set_block(pos: Vec3, block: str) -> None:
    placer().setblock(pos, block)


def cmd(command: str) -> str:
    return get_client().run(command)


def wall_banner(colour: str, facing: str) -> str:
    """a wall banner's block state, with the arms the layout gives banners
    of that colour (castle_layout.ARMS; none: a plain banner)"""
    return f"minecraft:{colour}_wall_banner[facing={facing}]{ARMS.get(colour, '')}"


def snbt_string(text: str) -> str:
    """text as a double-quoted SNBT string (a plain text component)"""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def sign(pos: Vec3, block: str, *lines: str) -> None:
    """a sign (``oak_sign[rotation=4]``, ``oak_wall_sign[facing=north]`` ...)
    with up to four lines of text. Each line is a plain SNBT string: since
    Minecraft 1.21.5 text components in NBT are SNBT, and the old form (a
    JSON string inside quotes, ``'"text"'``) shows its quotes on the sign"""
    text = ",".join(snbt_string(line) for line in (*lines, "", "", "", "")[:4])
    placer().setblock(pos, f"minecraft:{block}{{front_text:{{messages:[{text}]}}}}")


# the build stage running now, for the tag on summoned entities
STAGE = "build"
# mobs are summoned with this so that they never despawn
PERSIST = "PersistenceRequired:1b"


# what a visitor must not be able to kill, knock off its wall or strip:
# the castle's fittings and people (not farm animals). An armour stand's
# armour and an item frame's item can be taken in adventure mode too, so
# the stands that wear something have every slot disabled and the frames
# are fixed. (A player in creative mode can still remove them all.)
PROTECTED = (
    "armor_stand",
    "item_frame",
    "painting",
    "villager",
    "cat",
    "wolf",
    "parrot",
    "horse",
    "iron_golem",
    "copper_golem",
)
# an armour stand's DisabledSlots with every bit set for its six slots
# (0x3F3F3F: nothing taken, placed or swapped)
ALL_SLOTS_DISABLED = 4144959


def protected(kind: str, nbt: str) -> str:
    """``nbt`` with what keeps an entity of this kind safe from visitors"""
    if kind not in PROTECTED:
        return nbt
    extra = []
    if "Invulnerable:" not in nbt:
        extra.append("Invulnerable:1b")
    if kind == "item_frame" and "Fixed:" not in nbt:
        extra.append("Fixed:1b")
    if kind == "armor_stand" and "equipment:" in nbt.split("Passengers:")[0]:
        extra.append(f"DisabledSlots:{ALL_SLOTS_DISABLED}")
    if kind == "copper_golem" and "next_weather_age:" not in nbt:
        extra.append("next_weather_age:-2L")  # waxed: it never turns to a statue
    return ",".join([*extra, nbt] if nbt else extra)


def summon(kind: str, pos: Vec3, nbt: str = "") -> None:
    """
    Summon an entity, tagged ``TAG`` (the castle's) and ``TAG.STAGE`` so that
    a rebuild of the castle or of a stage removes the old ones first (see
    build_castle.kill_stage_entities). ``nbt`` is extra NBT, without braces;
    the kinds in `PROTECTED` are made invulnerable (`protected`).

    Another RCON client can empty our reply or add its output to it, and
    mciwb sends a summon once (a lost reply does not mean it failed, and a
    second summon would make two): a reply that holds "Summoned" is taken,
    an empty one is let pass (the build counts what each stage summoned and
    summons it again if it is missing), and anything else is an error.
    """
    tags = f'Tags:["{TAG}","{TAG}.{STAGE}"]'
    nbt = protected(kind, nbt)
    data = f"{{{tags},{nbt}}}" if nbt else f"{{{tags}}}"
    command = f"summon minecraft:{kind} {pos.x} {pos.y} {pos.z} {data}"
    r = cmd(command)
    if r.strip() and "Summoned" not in r:
        raise RuntimeError(f"{command[:60]}... failed: {r!r}")


def players_online() -> list[str]:
    """the names of the players online"""
    r = cmd("list")
    if ":" not in r:
        return []
    return [n.strip() for n in r.split(":", 1)[1].split(",") if n.strip()]


def player_positions() -> dict[str, Vec3]:
    """where every player online is"""
    found = {}
    for name in players_online():
        m = re.search(
            r"\[(-?[\d.]+)d, (-?[\d.]+)d, (-?[\d.]+)d\]",
            cmd(f"data get entity {name} Pos"),
        )
        if m:
            found[name] = Vec3(*(float(v) for v in m.groups()))
    return found


def players_near(a: Vec3, b: Vec3, margin: float) -> list[str]:
    """the players within ``margin`` blocks (horizontally) of a box"""
    near = []
    for name, p in player_positions().items():
        dx = max(min(a.x, b.x) - p.x, 0, p.x - max(a.x, b.x))
        dz = max(min(a.z, b.z) - p.z, 0, p.z - max(a.z, b.z))
        if dx <= margin and dz <= margin:
            near.append(name)
    return near


def tick(ticks: int) -> None:
    """
    Let the game run ``ticks`` ticks. With nobody online the server does
    not tick, so sprint them; with a player online it ticks for them, and
    ``tick sprint`` would wreck their game, so just wait that long.
    """
    import time

    if players_online():
        time.sleep(ticks / 20 + 0.5)
    else:
        cmd(f"tick sprint {ticks}")
        time.sleep(min(0.15 + ticks / 100, 3))


def wait_until(cond, ticks: int) -> bool:
    """wait up to ``ticks`` game ticks for ``cond()``, looking after every
    tick (sprinted one at a time when nobody is online; with a player online
    the game ticks by itself, and it is polled)"""
    import time

    if players_online():
        end = time.time() + ticks / 20 + 0.5
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.01)
        return cond()
    for _ in range(ticks):
        if cond():
            return True
        cmd("tick sprint 1")
        time.sleep(0.05)
    return cond()


def kill_tagged(tag: str) -> str:
    """kill every entity with a tag, wherever it has wandered to"""
    return cmd(f"kill @e[tag={tag}]")


# the hostile mobs that spawn in the dark (the night a verify's ticks bring)
HOSTILES = (
    "zombie",
    "husk",
    "drowned",
    "zombie_villager",
    "skeleton",
    "stray",
    "bogged",
    "creeper",
    "spider",
    "cave_spider",
    "enderman",
    "witch",
    "slime",
    "phantom",
    "breeze",
)


def box_selector(a: Vec3, b: Vec3) -> str:
    """the ``x=,y=,z=,dx=,dy=,dz=`` of an entity selector for a box"""
    lo = Vec3(min(a.x, b.x), min(a.y, b.y), min(a.z, b.z))
    hi = Vec3(max(a.x, b.x), max(a.y, b.y), max(a.z, b.z))
    return (
        f"x={lo.x},y={lo.y},z={lo.z},"
        f"dx={hi.x - lo.x + 1},dy={hi.y - lo.y + 1},dz={hi.z - lo.z + 1}"
    )


def kill_hostiles(a: Vec3, b: Vec3) -> int:
    """kill the hostile mobs in a box; returns how many"""
    killed = 0
    for kind in HOSTILES:
        r = cmd(f"kill @e[type=minecraft:{kind},{box_selector(a, b)}]")
        if r.startswith("Killed"):  # "Killed 3 entities", or "Killed Skeleton"
            m = re.match(r"Killed (\d+) entities", r)
            killed += int(m.group(1)) if m else 1
    return killed


def count_entities(selector: str) -> int:
    """how many entities a selector matches"""
    r = cmd(f"execute if entity @e[{selector}]")
    m = re.search(r"[Cc]ount: (\d+)", r)
    return int(m.group(1)) if m else 0


def is_block(pos: Vec3, block: str) -> bool:
    """is this block (or block tag) at pos? A read, so safe to send again:
    mciwb retries only setblock, fill and loot itself, so a reply another
    RCON client emptied or added to is checked and read again here"""
    command = f"execute if block {pos.x} {pos.y} {pos.z} {block}"
    r = retry_command(
        lambda: cmd(command), reply_matches(r"Test (passed|failed)"), command
    )
    return "Test passed" in r


def shell(a: Vec3, b: Vec3, block: str) -> None:
    """the four vertical walls of a box (not top or bottom)"""
    lo = Vec3(min(a.x, b.x), min(a.y, b.y), min(a.z, b.z))
    hi = Vec3(max(a.x, b.x), max(a.y, b.y), max(a.z, b.z))
    p = placer()
    p.fill(Vec3(lo.x, lo.y, lo.z), Vec3(hi.x, hi.y, lo.z), block)
    p.fill(Vec3(lo.x, lo.y, hi.z), Vec3(hi.x, hi.y, hi.z), block)
    p.fill(Vec3(lo.x, lo.y, lo.z), Vec3(lo.x, hi.y, hi.z), block)
    p.fill(Vec3(hi.x, lo.y, lo.z), Vec3(hi.x, hi.y, hi.z), block)


# ---------------------------------------------------------------- seats

# every seat placed so far: (first cell, last cell, the way the sitter looks)
PLACED_SEATS: list[tuple[Vec3, Vec3, str]] = []


def seat(
    pos: Vec3,
    faces: str,
    to: Vec3 | None = None,
    block: str = "minecraft:dark_oak_stairs",
) -> None:
    """
    A stair to sit on at ``pos`` (a row of them to ``to``), for someone who
    looks ``faces`` (north, south, east or west): towards their table, altar
    or hall. A stair's facing is its high back, so the stair faces the
    other way (`castle_layout.seat_facing`). Each seat is recorded in
    `PLACED_SEATS`, so that another castle's checks can learn its seats by
    running its build against a fake client.
    """
    state = f"{block}[facing={seat_facing(faces)}]"
    if to is None:
        set_block(pos, state)
    else:
        fill(pos, to, state)
    PLACED_SEATS.append((pos, pos if to is None else to, faces))


# ---------------------------------------------------------------- cells

Cells = set[tuple[int, int]]


def disc(cx: int, cz: int, r: float) -> Cells:
    """the (x, z) cells of a filled circle"""
    rr = (r + 0.5) ** 2
    span = int(r) + 1
    return {
        (cx + dx, cz + dz)
        for dx in range(-span, span + 1)
        for dz in range(-span, span + 1)
        if dx * dx + dz * dz <= rr
    }


def ring(cx: int, cz: int, r: float, thickness: int = 1) -> Cells:
    return disc(cx, cz, r) - disc(cx, cz, r - thickness)


def rect(x1: int, z1: int, x2: int, z2: int) -> Cells:
    x1, x2 = sorted((x1, x2))
    z1, z2 = sorted((z1, z2))
    return {(x, z) for x in range(x1, x2 + 1) for z in range(z1, z2 + 1)}


def fill_cells(
    cells: Iterable[tuple[int, int]],
    y1: int,
    y2: int,
    block: str,
    mode: FillMode | None = None,
) -> None:
    """fill the columns of a set of cells between two heights"""
    y1, y2 = sorted((y1, y2))
    p = placer()
    for ax, az, bx, bz in rectangles(set(cells)):
        p.fill(Vec3(ax, y1, az), Vec3(bx, y2, bz), block, mode)


def perimeter_order(cells: Cells) -> list[tuple[int, int]]:
    """the cells of a ring in order around it (by angle from the centre)"""
    from math import atan2

    cx = sum(x for x, _ in cells) / len(cells)
    cz = sum(z for _, z in cells) / len(cells)
    return sorted(cells, key=lambda c: atan2(c[1] - cz, c[0] - cx))


def weather(
    cells: Iterable[tuple[int, int]], y1: int, y2: int, fraction: float = 0.08
) -> None:
    """scatter mossy and cracked bricks over stone brick faces"""
    p = placer()
    for x, z in cells:
        for y in range(y1, y2 + 1):
            if _rng.random() < fraction:
                p.setblock(Vec3(x, y, z), _rng.choice((MOSSY, CRACKED, MOSSY)))


# ---------------------------------------------------------------- battlements


def merlons(
    cells: Iterable[tuple[int, int]], y: int, block: str = BRICK, every: int = 2
) -> None:
    """merlons (the raised teeth) on every other cell of a line, at height y"""
    p = placer()
    for i, (x, z) in enumerate(cells):
        if i % every == 0:
            p.setblock(Vec3(x, y, z), block)


def curtain(
    a: Vec3, b: Vec3, height: int, outward: Vec3, thickness: int = 3, block: str = BRICK
) -> None:
    """
    A straight curtain wall between two ground cells a and b (same y, in line
    along x or z): solid ``height`` blocks from a.y, ``thickness`` thick
    extending inward (away from ``outward``), a parapet on the outer edge one
    block higher with merlons above it, and a walkway on top of the rest.
    """
    lo = Vec3(min(a.x, b.x), a.y, min(a.z, b.z))
    hi = Vec3(max(a.x, b.x), a.y, max(a.z, b.z))
    inward = outward * -1
    far = inward * (thickness - 1)
    p = placer()
    # the solid body
    p.fill(lo, Vec3(hi.x + far.x, lo.y + height - 1, hi.z + far.z), block)
    if far.x < 0 or far.z < 0:
        p.fill(
            Vec3(lo.x + far.x, lo.y, lo.z + far.z),
            Vec3(hi.x, lo.y + height - 1, hi.z),
            block,
        )
    # dark plinth
    p.fill(lo, Vec3(hi.x, lo.y + 1, hi.z), DARK_BRICK)
    # parapet and merlons on the outer line
    top = lo.y + height
    p.fill(Vec3(lo.x, top, lo.z), Vec3(hi.x, top, hi.z), block)
    line = [(x, z) for x in range(lo.x, hi.x + 1) for z in range(lo.z, hi.z + 1)]
    merlons(line, top + 1, block)
    # arrow slits every 7 blocks through the outer face, 1 high (a 2-high
    # slit is a dark cell a mob can spawn in)
    for i, (x, z) in enumerate(line):
        if i % 7 == 3:
            p.setblock(Vec3(x, lo.y + height - 4, z), AIR)
            for k in range(1, thickness):
                q = Vec3(x, 0, z) + inward * k
                p.setblock(Vec3(q.x, lo.y + height - 4, q.z), AIR)
    # torches along the walkway's inner edge
    for i, (x, z) in enumerate(line):
        if i % 8 == 4:
            q = Vec3(x, 0, z) + far
            p.setblock(Vec3(q.x, top, q.z), LANTERN)


# ---------------------------------------------------------------- towers


def cone_banner(cx: int, cz: int, r: int, y_top: int) -> Vec3:
    """where a roofed tower's banner hangs: beside the top step of its cone
    (the apex is at y_top + 2 * (r + 1); the banner is one below, on the
    east face of the top step's upper block, so that its cloth hangs beside
    the top step's lower block, clear of the step below)"""
    return Vec3(cx + 1, y_top + 2 * (r + 1) - 1, cz)


def spiral_points(cx: int, cz: int, y1: int, y2: int, rad: int = 2) -> list[Vec3]:
    """points for a `stairway` spiralling up round a square pillar"""
    corners = [(rad, rad), (-rad, rad), (-rad, -rad), (rad, -rad)]
    side = 2 * rad
    points = []
    y = y1
    k = 0
    while True:
        dx, dz = corners[k % 4]
        points.append(Vec3(cx + dx, y, cz + dz))
        if y >= y2:
            break
        rise = min(side, y2 - y)
        if rise < side:
            # a partial side to finish exactly at y2
            nx, nz = corners[(k + 1) % 4]
            fx = dx + (nx - dx) * rise // side
            fz = dz + (nz - dz) * rise // side
            points.append(Vec3(cx + fx, y2, cz + fz))
            break
        y += rise
        k += 1
    return points


def door_line(cx: int, cz: int, r: int, direction: Vec3, offset: int) -> Cells:
    """the (x, z) cells along a round tower's doorway, from the centre out
    through its wall (see `round_tower`)"""
    side = Vec3(-direction.z, 0, direction.x) * offset
    return {
        (int(q.x), int(q.z))
        for k in range(r + 1)
        for q in [Vec3(cx, 0, cz) + direction * k + side]
    }


def lantern_spot(
    candidates: list[tuple[int, int]], room: Cells, doorways: Cells
) -> tuple[int, int] | None:
    """the first candidate cell that is in the room and not in a doorway"""
    for spot in candidates:
        if spot in room and spot not in doorways:
            return spot
    return None


def tower_stair_top(
    cx: int,
    cz: int,
    r: int,
    wall: int,
    floors: Iterable[int],
    y_top: int,
    *,
    roofed: bool = False,
    stair: bool = True,
) -> dict | None:
    """
    Where a `round_tower`'s stair (or ladder) comes out on its top floor:
    ``y_top`` for a tower with battlements, the highest of ``floors`` (the
    floor under the cone) for a roofed one. None if it has no way up.

    - "top": the top floor's standing level
    - "climb": (feet, headroom) for the last steps or rungs: the cell a
      visitor's feet pass through and how many blocks from there up must
      be free (3 on a step: room to step up onto the next, as castle's
      `reach` walks; 2 on the last step and on a ladder)
    - "exits": cells on the top floor beside the last step (or the ladder's
      top): a visitor must be able to stand on one of them
    - "hole": the (x, z) cells of the opening in the top floor's slab (at
      "top" - 1) over the last three steps below it, as the stairway's
      clearance cuts each lower floor's: kept open, the way up
    - "last": the (x, z) cells of the top step (the ladder) in the slab
    - "rail": the (x, z) cells round the opening on the top floor that get a
      rail (a tower with battlements only: its top is a walk)
    - "ladder": True for a ladder
    """
    floors = sorted(floors)
    if not floors:
        return None
    top = floors[-1] if roofed else y_top
    if top <= floors[0]:
        return None
    if stair and r - wall >= 3:
        steps = trace_path(spiral_points(cx, cz, floors[0] - 1, top - 1))
        hole = {
            (int(s.pos.x), int(s.pos.z)) for s in steps if top - 5 < s.pos.y < top - 1
        }
        last = [s for s in steps if s.pos.y == top - 1]
        climb = [
            (Vec3(s.pos.x, s.pos.y + 1, s.pos.z), 2 if s.pos.y == top - 1 else 3)
            for s in steps
            if s.pos.y >= top - 5
        ]
        end = last[-1]
        exit_cell = Vec3(end.pos.x, top, end.pos.z) + end.direction
        last_cells = {(int(s.pos.x), int(s.pos.z)) for s in last}
        rail: Cells = set()
        if not roofed:
            near = {
                (x + dx, z + dz)
                for x, z in hole
                for dx in (-1, 0, 1)
                for dz in (-1, 0, 1)
            }
            rail = (
                (near & disc(cx, cz, r - 1))
                - hole
                - last_cells
                - {(int(exit_cell.x), int(exit_cell.z)), (cx, cz), (cx + 1, cz)}
            )
        return {
            "top": top,
            "climb": climb,
            "exits": [exit_cell],
            "hole": hole,
            "last": last_cells,
            "rail": rail,
            "ladder": False,
        }
    # a ladder up the north inside wall, through a hole in each floor: step
    # off it south, east or west
    q = Vec3(cx, top, cz - (r - wall))
    return {
        "top": top,
        "climb": [(q - Vec3(0, 2, 0), 2), (q - Vec3(0, 1, 0), 2), (q, 2)],
        "exits": [q + Vec3(0, 0, 1), q + Vec3(1, 0, 0), q + Vec3(-1, 0, 0)],
        "hole": set(),
        "last": {(int(q.x), int(q.z))},
        "rail": set(),
        "ladder": True,
    }


def round_tower(
    cx: int,
    cz: int,
    r: int,
    y_bottom: int,
    y_top: int,
    *,
    wall: int = 2,
    floors: Iterable[int] = (),
    doors: Iterable[tuple[int, Vec3, int]] = (),
    stair: bool = True,
    block: str = BRICK,
    roof: str | None = None,
    banner: str | None = None,
    plinth: bool = True,
    plinth_block: str = DARK_BRICK,
    band: str | None = None,
    canopy: str | None = None,
    hoarding: str | None = None,
    arms: str = "",
    pennant: int = 1,
) -> None:
    """
    A hollow round tower. ``y_top`` is the top floor's standing level: the
    parapet ring stands at y_top and merlons at y_top + 1.

    :param floors: standing levels that get a floor slab (the slab is one
        block below), plus a lantern on the pillar
    :param doors: (standing level, direction, offset) triples: a 2-high
        opening through the wall in that direction, shifted sideways by
        offset blocks (to meet a wall walk that is not on the centre line)
    :param stair: a spiral stairway round a central pillar from the lowest
        floor to the top
    :param roof: a block for a stepped conical roof instead of battlements
    :param banner: a banner block to fly from the top
    :param plinth: a splayed plinth round the foot (not for a tower standing
        on a roof, where it would be a kerb in front of the door)
    :param plinth_block: the plinth's block
    :param band: a block for a string course round the wall, two below the
        top floor's level (under the parapet or the eaves)
    :param canopy: for a tower with battlements, a block for a stepped
        conical roof standing on its merlons: the top stays a walk, 3 high
        under the roof, the crenels its windows; the banner flies from the
        roof's top as a roofed tower's does (`cone_banner`, from y_top + 2)
    :param hoarding: for a tower with battlements, a wood ("spruce",
        "dark_oak" ...) for a timber gallery hung outside the parapet: a
        plank walk on struts with a boarded front, 2 beyond the wall
    :param arms: NBT for the banner (its patterns)
    :param pennant: how many banners a roof flies, one over the other from
        a mast on its top: 2 or 3 make a long pennant
    """
    floors = sorted(floors)
    doors = list(doors)
    if roof is not None and (canopy or hoarding):
        raise ValueError("a canopy or a hoarding is for a tower with battlements")
    outer = disc(cx, cz, r)
    inner = disc(cx, cz, r - wall)
    fill_cells(outer, y_bottom, y_top - 1, block)
    if band:
        fill_cells(ring(cx, cz, r, 1), y_top - 2, y_top - 2, band)
    if plinth:
        fill_cells(disc(cx, cz, r + 1) - outer, y_bottom, y_bottom + 1, plinth_block)
    # the cells each floor's doorways run through: no lantern goes there
    in_doorway: dict[int, Cells] = {}
    for dy, direction, offset in doors:
        in_doorway.setdefault(dy, set()).update(door_line(cx, cz, r, direction, offset))
    fill_cells(inner, floors[0] if floors else y_bottom + 1, y_top - 1, AIR)
    # floors
    for fy in floors:
        fill_cells(inner, fy - 1, fy - 1, PLANKS if fy > y_bottom + 1 else DARK)
    # doors
    for dy, direction, offset in doors:
        side = Vec3(-direction.z, 0, direction.x) * offset
        for k in range(0, r + 1):
            q = Vec3(cx, 0, cz) + direction * k + side
            if (q.x, q.z) in inner and k < r - wall:
                continue
            fill(Vec3(q.x, dy, q.z), Vec3(q.x, dy + 1, q.z), AIR)
    # arrow slits on each floor, in the four diagonal directions, 1 high
    for fy in floors:
        for dx, dz in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            for k in range(r - wall, r + 1):
                q = Vec3(cx + round(dx * k * 0.7071), 0, cz + round(dz * k * 0.7071))
                set_block(Vec3(q.x, fy + 1, q.z), AIR)
    # the way up: it comes out on the top floor (under the cone, for a
    # roofed tower) through an opening with headroom over its last steps
    up = tower_stair_top(
        cx, cz, r, wall, floors, y_top, roofed=roof is not None, stair=stair
    )
    if up is not None and not up["ladder"]:
        # the spiral stair round a pillar
        pillar = rect(cx - 1, cz - 1, cx + 1, cz + 1)
        fill_cells(pillar, floors[0] - 1, y_top - 1, DARK)
        stairway(
            spiral_points(cx, cz, floors[0] - 1, up["top"] - 1),
            BRICK_STAIRS,
            width=1,
            support=block,
            clearance=3,
        )
        for fy in floors:
            spot = lantern_spot(
                [(cx + 3, cz), (cx - 3, cz), (cx, cz + 3), (cx, cz - 3)],
                inner,
                in_doorway.get(fy, set()),
            )
            if spot:  # standing on the floor, out of the doorways
                set_block(Vec3(spot[0], fy, spot[1]), f"{LANTERN}[hanging=false]")
    elif floors:
        # a ladder up the north inside wall, through each floor, and a
        # lantern on every floor
        q = Vec3(cx, 0, cz - (r - wall))
        if up is not None:
            fill(
                Vec3(q.x, floors[0], q.z),
                Vec3(q.x, min(up["top"], y_top - 1), q.z),
                "minecraft:ladder[facing=south]",
            )
        for fy in floors:
            spot = lantern_spot(
                [(cx + 1, cz), (cx - 1, cz), (cx + 1, cz + 1), (cx - 1, cz + 1)],
                inner - {(q.x, q.z)},
                in_doorway.get(fy, set()),
            )
            if spot:
                set_block(Vec3(spot[0], fy, spot[1]), f"{LANTERN}[hanging=false]")
    # top: battlements or a stepped cone (clearing anything left above the
    # top floor first). The top floor's slab leaves the way up open: the
    # last steps (or the ladder) and the headroom over the steps below them
    way_up = up["hole"] | up["last"] if up is not None and up["top"] == y_top else set()
    fill_cells(inner - way_up, y_top - 1, y_top - 1, BRICK)
    fill_cells(disc(cx, cz, r + 1), y_top, y_top + 4, AIR)
    if roof is None:
        fill_cells(ring(cx, cz, r, 1), y_top, y_top, block)
        merlons(perimeter_order(ring(cx, cz, r, 1)), y_top + 1, block)
        set_block(Vec3(cx + 1, y_top, cz), f"{LANTERN}[hanging=false]")
        if banner and not canopy:
            set_block(
                Vec3(cx, y_top, cz), f"minecraft:{banner}_banner[rotation=0]{arms}"
            )
        if up is not None and up["rail"]:
            # a rail round the opening over the stair, open at its top step
            fill_cells(up["rail"], y_top, y_top, BRICK_WALL)
        if hoarding:
            hoard(cx, cz, r, y_top, hoarding, roofed=canopy is None)
        if canopy:
            cone(
                cx,
                cz,
                r,
                y_top + 2,
                canopy,
                banner,
                arms=arms,
                pennant=pennant,
                hollow=True,
                eaves=3 if hoarding else 1,
            )
    else:
        cone(cx, cz, r, y_top, roof, banner, arms=arms, pennant=pennant)


def cone(
    cx: int,
    cz: int,
    r: int,
    y: int,
    roof: str,
    banner: str | None = None,
    *,
    arms: str = "",
    pennant: int = 1,
    hollow: bool = False,
    eaves: int = 1,
) -> None:
    """
    A stepped conical roof on a round tower of radius r, its eaves at y:
    steps two blocks high, each one narrower, a lightning rod on top and
    lanterns on the ledges. ``hollow`` leaves the lowest level open inside
    its rim (a roof over a walk); ``eaves`` is how far the eaves overhang.
    The banner hangs at `cone_banner`; with ``pennant`` n, n - 1 more hang
    over it from a mast under the rod.
    """
    fill_cells(ring(cx, cz, r + eaves, eaves), y, y, roof)  # eaves
    level = y
    rr = r
    steps = []
    while rr >= 0:
        if hollow and level == y:
            fill_cells(ring(cx, cz, rr, 1), level, level, roof)
            fill_cells(disc(cx, cz, rr), level + 1, level + 1, roof)
        else:
            fill_cells(disc(cx, cz, rr), level, level + 1, roof)
        steps.append((level, rr))
        level += 2
        rr -= 1
    mast = 2 * (pennant - 1) if banner else 0
    if mast:
        fill(Vec3(cx, level, cz), Vec3(cx, level + mast - 1, cz), BRICK_WALL)
    set_block(Vec3(cx, level + mast, cz), "minecraft:lightning_rod")
    # lanterns standing on the eaves (one block high) and on every other
    # step (two high), at the compass points: the steps are ledges a mob
    # could spawn on in the dark. Not the top step: the rod is there.
    ledges = [(y + 1, r + 1)] + [(lv + 2, rr) for lv, rr in steps[1::2] if rr > 0]
    flag = cone_banner(cx, cz, r, y) if banner else None
    for stand, step_r in ledges:
        for dx, dz in ((step_r, 0), (-step_r, 0), (0, step_r), (0, -step_r)):
            q = Vec3(cx + dx, stand, cz + dz)
            if flag is not None and q == flag - Vec3(0, 1, 0):
                continue  # the banner's cloth hangs here; the others light it
            set_block(q, f"{LANTERN}[hanging=false]")
    if flag is not None:
        for k in range(pennant):
            set_block(
                flag + Vec3(0, 2 * k, 0),
                f"minecraft:{banner}_wall_banner[facing=east]{arms}",
            )


def hoard(cx: int, cz: int, r: int, y_top: int, wood: str, roofed: bool = True) -> None:
    """
    A hoarding round the top of a tower with battlements (top floor at
    y_top): a plank walk outside the parapet on struts, a boarded front
    with openings, and (``roofed``) a roof of slabs over it. Nothing joins
    it to the tower's top: it is for show.
    """
    planks = f"minecraft:{wood}_planks"
    walk = ring(cx, cz, r + 1, 1)
    front = ring(cx, cz, r + 2, 1)
    merlons(perimeter_order(walk), y_top - 2, f"minecraft:{wood}_fence")
    fill_cells(walk | front, y_top - 1, y_top - 1, planks)
    fill_cells(front, y_top, y_top, planks)
    merlons(perimeter_order(front), y_top + 1, planks)
    if roofed:
        fill_cells(
            walk | front, y_top + 2, y_top + 2, f"minecraft:{wood}_slab[type=bottom]"
        )


# ---------------------------------------------------------------- mechanisms


def lever(
    pos: Vec3, facing: str = "north", face: str = "wall", powered: bool = False
) -> None:
    set_block(
        pos,
        f"minecraft:lever[face={face},facing={facing},powered={str(powered).lower()}]",
    )


def dust(*positions: Vec3) -> None:
    p = placer()
    for pos in positions:
        p.setblock(pos, DUST)


def portcullis_cells(x1: int, x2: int, z: int, y0: int, lever_dz: int = -1) -> dict:
    """the positions of a `portcullis`'s parts: what to check"""
    zl = z + lever_dz
    return {
        # the lever on the passage's east wall, beside the bars, facing west
        "lever": Vec3(x2, y0 + 1, zl),
        "lever_facing": "west",
        "lever_block": Vec3(x2 + 1, y0 + 1, zl),
        # the two torches that carry its signal up to the winch room
        "torches": [Vec3(x2 + 1, y0 + 2, zl), Vec3(x2 + 1, y0 + 4, zl)],
        "winch_dust": [Vec3(x, y0 + 4, z) for x in range(x1, x2 + 4)],
        "ceiling_pistons": [Vec3(x, y0 + 3, z) for x in range(x1, x2 + 1)],
        "floor_pistons": [Vec3(x, y0 - 2, z) for x in range(x1, x2 + 1)],
        "closed_cells": [
            Vec3(x, y, z) for x in range(x1, x2 + 1) for y in (y0, y0 + 1)
        ],
    }


def portcullis(x1: int, x2: int, z: int, y0: int, lever_dz: int = -1) -> dict:
    """
    A piston portcullis across a passage ``x1..x2`` wide running north-south
    through ``z``, whose floor is at ``y0 - 1`` (people stand at ``y0``; the
    passage is 2 high, y0..y0+1).

    When the lever is on, iron bars drop from the ceiling and rise from the
    floor, closing the passage completely: sticky pistons at y0+3 face down
    (dust on top of them), sticky pistons at y0-2 face up, powered through
    repeaters from a dust line at y0-3, two blocks south of the gate line.

    The lever is in the passage, on its east wall at head height one block
    from the bars (``lever_dz``: -1 north of them, +1 south), so whoever
    pulls it watches the bars move. Its wall block carries a redstone torch
    inside the wall above it, and that torch's block above it a second
    torch, standing on the floor of the "winch room" over the passage,
    beside the dust line that runs over the ceiling pistons (two
    inversions: the second torch is lit while the lever is on). A diagonal
    dust channel descends from that line inside the wall mass east of the
    passage (x2+4 .. x2+10) to the floor line. Everything from x1-1 ..
    x2+10, y0-4 .. y0+6, z-1 .. z+3 must be solid wall mass before this is
    called, and the passage's east wall (x2+1) beside the lever: the module
    carves what it needs. Returns the positions to check.
    """
    p = placer()
    c = portcullis_cells(x1, x2, z, y0, lever_dz)
    xr = x2 + 10  # the bottom of the diagonal channel
    for x in range(x1, x2 + 1):
        p.setblock(Vec3(x, y0 + 3, z), PISTON_DOWN)
        p.setblock(Vec3(x, y0 + 2, z), BARS)
        p.setblock(Vec3(x, y0 + 4, z), DUST)
        p.setblock(Vec3(x, y0 - 2, z), PISTON_UP)
        p.setblock(Vec3(x, y0 - 1, z), BARS)
        p.setblock(Vec3(x, y0 - 3, z), STONE)  # power block under the piston
        p.setblock(Vec3(x, y0 - 4, z + 1), STONE)
        p.setblock(
            Vec3(x, y0 - 3, z + 1), "minecraft:repeater[facing=south]"
        )  # input from z+2, output north
        p.setblock(Vec3(x, y0 - 4, z + 2), STONE)
        p.setblock(Vec3(x, y0 - 3, z + 2), DUST)
    # the winch room: 3 high above the piston row, from x1-1 to x2+3
    p.fill(Vec3(x1 - 1, y0 + 4, z - 1), Vec3(x2 + 3, y0 + 6, z + 1), AIR)
    p.fill(
        Vec3(x1 - 1, y0 + 3, z - 1), Vec3(x2 + 3, y0 + 3, z + 1), BRICK
    )  # its floor (the pistons are re-set below)
    for x in range(x1, x2 + 1):
        p.setblock(Vec3(x, y0 + 3, z), PISTON_DOWN)
    for q in c["winch_dust"]:
        p.setblock(q, DUST)
    p.setblock(Vec3(x2 + 2, y0 + 5, z), LANTERN)  # light over the winch
    # the lever, its wall block and the two torches over it
    lever_block, (torch1, torch2) = c["lever_block"], c["torches"]
    p.setblock(lever_block, BRICK)
    p.setblock(torch1, "minecraft:redstone_torch")
    p.setblock(torch1 + Vec3(0, 1, 0), BRICK)
    # unlit: its block is powered by the first torch (a torch set by
    # command keeps the state it is given until a neighbour changes)
    p.setblock(torch2, "minecraft:redstone_torch[lit=false]")
    lever(c["lever"], c["lever_facing"], "wall")
    # the diagonal channel down: dust at (x2+3+k, y0+4-k, z) for k = 1..7, air above each
    for k in range(1, 8):
        x = x2 + 3 + k
        y = y0 + 4 - k
        p.setblock(Vec3(x, y - 1, z), STONE)
        p.setblock(Vec3(x, y, z), DUST)
        p.setblock(Vec3(x, y + 1, z), AIR)
    # at the bottom (xr, y0-3, z): a repeater south into the floor line's row z+2
    p.setblock(Vec3(xr, y0 - 4, z + 1), STONE)
    p.setblock(
        Vec3(xr, y0 - 3, z + 1), "minecraft:repeater[facing=north]"
    )  # input from z, output south
    p.setblock(Vec3(xr, y0 - 4, z + 2), STONE)
    p.fill(Vec3(x2 + 1, y0 - 4, z + 2), Vec3(xr, y0 - 4, z + 2), STONE)
    for x in range(x2 + 1, xr + 1):
        p.setblock(Vec3(x, y0 - 3, z + 2), DUST)
    return c


def _facing(d: Vec3) -> str:
    return {(0, -1): "north", (0, 1): "south", (1, 0): "east", (-1, 0): "west"}[
        (int(d.x), int(d.z))
    ]


def cell_cells(x: int, y: int, zc: int, zdoor: int, into: int) -> dict:
    """
    The parts of a dungeon cell (see `cell`): the iron door in the cell's
    front at ``x+1``, the grille of two open iron trapdoors beside it at
    ``x``, the brick frame at ``x+2`` that carries a stone button on each
    side (so nobody is shut in), and which block each button is attached to.

    ``facing`` is the door's and the trapdoors' facing: towards the cell.
    A closed door's panel and an open trapdoor's panel both lie against the
    edge of their block opposite their facing, so with the same facing the
    two panels are one flush plane on the corridor edge (``corridor``) of
    the front. Iron bars would stand in the middle of the block instead, a
    quarter of a block behind the door.
    """
    corridor = "south" if into > 0 else "north"
    inside = "north" if into > 0 else "south"
    frame = [Vec3(x + 2, y, zdoor), Vec3(x + 2, y + 1, zdoor)]
    return {
        "door": [Vec3(x + 1, y, zdoor), Vec3(x + 1, y + 1, zdoor)],
        "grille": [Vec3(x, y, zdoor), Vec3(x, y + 1, zdoor)],
        "facing": inside,
        "corridor": corridor,
        "frame": frame,
        # (button position, its facing, the block it is attached to)
        "buttons": [
            (Vec3(x + 2, y + 1, zdoor + into), corridor, frame[1]),
            (Vec3(x + 2, y + 1, zdoor - into), inside, frame[1]),
        ],
        "inside": Vec3(x + 1, y, zc + 1),
    }


def cell(x: int, y: int, zc: int, zdoor: int, into: int) -> dict:
    """
    A dungeon cell, 3 wide from ``x``, with its 3-deep interior from ``zc``
    and its front at ``zdoor`` (people stand at ``y``): a grille of open
    iron trapdoors and an iron door, their panels flush on the corridor
    edge of the front, and a brick frame with a stone button on each side
    of it, each attached to the frame and powering it, so that the door
    opens from either side. Nothing that gives power may touch the grille:
    an iron trapdoor follows its power, and closes when the power goes.
    """
    p = placer()
    c = cell_cells(x, y, zc, zdoor, into)
    f = c["facing"]
    p.fill(Vec3(x, y, zc), Vec3(x + 2, y + 1, zc + 2), AIR)
    for q, half in zip(c["grille"], ("bottom", "top"), strict=True):
        p.setblock(q, f"minecraft:iron_trapdoor[facing={f},half={half},open=true]")
    for q in c["frame"]:
        p.setblock(q, BRICK)
    p.setblock(c["door"][0], f"minecraft:iron_door[facing={f},half=lower]")
    p.setblock(c["door"][1], f"minecraft:iron_door[facing={f},half=upper]")
    for q, bf, _ in c["buttons"]:
        p.setblock(q, f"minecraft:stone_button[face=wall,facing={bf}]")
    return c


def hidden_door(
    base: Vec3,
    u: Vec3,
    v: Vec3,
    *,
    trigger: str = "bookshelf",
    material: str = "minecraft:bookshelf",
    lever_b: int = 8,
) -> dict:
    """
    A secret sliding door in a wall. ``base`` is the lower door cell, in the
    wall's face plane. ``u`` is the horizontal direction from the room into
    the hidden space behind the wall; ``v`` runs along the wall. Cells are
    ``base + u*a + v*b + (0, h, 0)``.

    The door is the two ``material`` blocks at a=0, b=0, h=0..1. Sticky
    pistons at b=2 (extended into b=1) hold it; the trigger cuts the power
    to a redstone torch and the pistons pull the door to b=1, opening b=0.

    - ``trigger="bookshelf"``: a chiseled bookshelf at (a=0, b=8, h=1) read
      by a comparator: taking or replacing the LAST (6th) book opens the
      door; touching any other slot closes it.
    - ``trigger="lever"``: a lever on the room side of the wall at
      (a=-1, b=lever_b, h=1): on opens, off closes. lever_b may be negative
      (the other side of the door) but not 0..2.

    The hidden space a=1..3, h=0..3 is carved and floored, along b=0..8 for
    the bookshelf (its dust line) or from the lever to the pistons for a
    lever; the room side a=-1 at b=1..2 gets a 2-high pilaster of
    ``material`` hiding the piston faces. Everything from a=-1 to a=3,
    h=-1 to h=4 along the strip must be solid before this is called: it
    carves what it needs and leaves the rest as the walls. Returns the
    positions to check (`hidden_door_cells`).
    """
    p = placer()
    up = Vec3(0, 1, 0)

    def at(a: int, b: int, h: int) -> Vec3:
        return base + u * a + v * b + up * h

    f_mv = _facing(v * -1)  # towards the door
    f_mu = _facing(u * -1)  # towards the room
    b_lo, b_hi = _hidden_door_strip(trigger, lever_b)
    # the wall strip, solid
    for b in range(b_lo, b_hi + 1):
        p.fill(at(0, b, -1), at(0, b, 2), material)
        p.setblock(at(0, b, -1), BRICK)
        p.setblock(at(0, b, 2), BRICK)
    for h in (0, 1):
        p.setblock(at(0, 2, h), f"minecraft:sticky_piston[facing={f_mv}]")
        p.setblock(at(0, 1, h), AIR)
        p.setblock(at(0, 0, h), material)
    for b in (1, 2):
        p.fill(at(-1, b, 0), at(-1, b, 1), material)
        p.setblock(at(-1, b, 2), BRICK_SLAB)
    # the hidden space
    for b in range(b_lo + 1, b_hi):
        p.fill(at(1, b, -1), at(3, b, -1), BRICK)
        p.fill(at(1, b, 0), at(3, b, 3), AIR)
    if trigger == "bookshelf":
        for b in range(3, 9):
            p.setblock(at(2, b, 0), BRICK)  # under the dust line
        p.setblock(at(1, 8, 0), BRICK)  # under the comparator
        s = at(0, 8, 1)
        p.setblock(s, f"minecraft:chiseled_bookshelf[facing={f_mu}]")
        for slot in range(6):
            cmd(
                f"item replace block {s.x} {s.y} {s.z} container.{slot} with minecraft:book 1"
            )
        cmd(f"data merge block {s.x} {s.y} {s.z} {{last_interacted_slot:-1}}")
        p.setblock(at(1, 8, 1), f"minecraft:comparator[facing={f_mu}]")
        for b in range(3, 9):
            p.setblock(at(2, b, 1), DUST)
    else:
        s = at(-1, lever_b, 1)
        p.setblock(at(0, lever_b, 1), BRICK)
        p.setblock(s, f"minecraft:lever[face=wall,facing={f_mu},powered=false]")
        p.setblock(at(1, lever_b, 0), BRICK)
        p.setblock(at(1, lever_b, 1), DUST)
        run = range(lever_b, 2) if lever_b < 2 else range(lever_b, 2, -1)
        for b in run:
            p.setblock(at(2, b, 0), BRICK)
            p.setblock(at(2, b, 1), DUST)
    # the block whose power turns the torch off, and the torch beside the upper piston
    p.setblock(at(2, 2, 1), BRICK)
    p.setblock(at(1, 2, 1), f"minecraft:redstone_wall_torch[facing={f_mu}]")
    return hidden_door_cells(base, u, v, trigger=trigger, lever_b=lever_b)


def _hidden_door_strip(trigger: str, lever_b: int) -> tuple[int, int]:
    """the extent along the wall (b) of a hidden door's wall strip"""
    if trigger == "lever" and lever_b in (0, 1, 2):
        raise ValueError("lever_b must not be 0..2 (the door and its pistons)")
    if trigger == "lever":
        return min(-1, lever_b - 1), max(3, lever_b + 1)
    return -1, 9


def hidden_door_cells(
    base: Vec3, u: Vec3, v: Vec3, *, trigger: str = "bookshelf", lever_b: int = 8
) -> dict:
    """the positions of a `hidden_door`'s parts: what to check and trigger"""
    up = Vec3(0, 1, 0)

    def at(a: int, b: int, h: int) -> Vec3:
        return base + u * a + v * b + up * h

    if trigger == "bookshelf":
        s, first = at(0, 8, 1), at(2, 8, 1)
    else:
        s, first = at(-1, lever_b, 1), at(1, lever_b, 1)
    return {
        "trigger": s,
        "trigger_facing": _facing(u * -1),  # a lever faces the room
        "first_dust": first,
        "pistons": [at(0, 2, 0), at(0, 2, 1)],
        "door": [at(0, 0, 0), at(0, 0, 1)],
        "inside": at(1, 0, 0),
    }


def bookshelf_door(xw: int, y: int, zd: int) -> dict:
    """the library's secret door: wall plane x = xw, room to the west"""
    return hidden_door(Vec3(xw, y, zd), Vec3(1, 0, 0), Vec3(0, 0, 1))


def pit_trap(x: int, y: int, zw: int, depth: int) -> dict:
    """
    A pit trap in a 1-wide corridor running north-south at ``x`` with its
    floor at ``y - 1`` (people stand at ``y``): a tripwire across the
    corridor at ``zw`` opens three iron trapdoors set flush in the floor,
    under the wire and either side of it, over a shaft ``depth`` deep.

    Whoever sets the wire off is standing over the opening, from either
    direction: a walker's feet are on the string for about 7 ticks (a block
    and a half at 4.3 blocks a second), the hooks hold their signal at least
    10 ticks, and the trapdoors open 2 ticks after the wire (one repeater),
    so the floor is open under them while they are still on the string. A
    trap two blocks on from the wire would need its walker to arrive within
    the hold: a walker takes about 12 ticks to be wholly over it, by when
    the trapdoors are shutting. Nothing holds the floor open longer, so it
    shuts again (resets) once the victim has fallen off the string.

    The wiring runs inside the west wall: the west hook's block powers a
    dust line along x-3 (on stone), and under each dust a repeater facing
    east powers the stone beside its trapdoor. The corridor's walls must be
    solid from x-3 to x-1 and x+1 to x+2 (the hooks sit in alcoves).
    """
    p = placer()
    c = pit_trap_cells(x, y, zw, depth)
    z1, z2 = zw - 1, zw + 1
    # the shaft under the trapdoors
    p.fill(Vec3(x, y - depth - 1, z1), Vec3(x, y - 2, z2), AIR)
    p.fill(Vec3(x, y - depth - 1, z1), Vec3(x, y - depth - 1, z2), COBBLE)
    for t in c["trapdoors"]:
        z = t.z
        p.setblock(t, "minecraft:iron_trapdoor[facing=north,half=top,open=false]")
        p.setblock(Vec3(x - 1, y - 1, z), STONE)  # beside the trapdoor: its power
        p.setblock(Vec3(x - 2, y - 2, z), STONE)
        p.setblock(
            Vec3(x - 2, y - 1, z), "minecraft:repeater[facing=west]"
        )  # input from x-3, output east
        p.setblock(Vec3(x - 3, y - 1, z), STONE)  # powered by the dust on it
        p.setblock(Vec3(x - 3, y, z), DUST)
        p.setblock(Vec3(x - 2, y, z), STONE)
    # the tripwire: hooks in alcoves either side, on the alcove backs; the
    # west hook powers its block (x-2, y, zw), and the dust line beside it
    p.setblock(Vec3(x + 2, y, zw), STONE)
    p.setblock(Vec3(x - 1, y, zw), "minecraft:tripwire_hook[facing=east,attached=true]")
    p.setblock(Vec3(x + 1, y, zw), "minecraft:tripwire_hook[facing=west,attached=true]")
    p.setblock(Vec3(x, y, zw), "minecraft:tripwire[attached=true,east=true,west=true]")
    return c


def pit_trap_cells(x: int, y: int, zw: int, depth: int) -> dict:
    """the positions of a `pit_trap`'s parts: what to check and trigger"""
    return {
        "hooks": [Vec3(x - 1, y, zw), Vec3(x + 1, y, zw)],
        "wire": Vec3(x, y, zw),
        "trapdoors": [Vec3(x, y - 1, z) for z in (zw - 1, zw, zw + 1)],
        "shaft": [Vec3(x, yy, zw) for yy in range(y - depth, y - 1)],
        "bottom": y - depth,  # where a victim lands
    }


WALK_SPEED = 4.317 / 20  # a walking player, in blocks per tick
PLAYER_HALF_WIDTH = 0.3


def pit_timing(wire_z: int, trapdoor_zs: list[int], travel: int) -> tuple[float, float]:
    """
    For a player walking along z in direction ``travel`` (+1 or -1) across a
    pit trap: (ticks from first touching the wire's block to standing wholly
    over the opening, ticks until they step off the string). The first must
    not be later than the second: the hook holds its signal only a few ticks
    after they step off (10 at least from the first touch), and once off the
    string they keep walking (inf if they never stand wholly over it).
    """
    lo, hi = min(trapdoor_zs), max(trapdoor_zs) + 1  # the opening, z lo..hi
    if travel > 0:
        touch = wire_z - PLAYER_HALF_WIDTH  # centre when the front edge arrives
        leave = wire_z + 1 + PLAYER_HALF_WIDTH
        over = lo + PLAYER_HALF_WIDTH  # first centre wholly over the opening
        if over + PLAYER_HALF_WIDTH > hi:
            return float("inf"), (leave - touch) / WALK_SPEED
    else:
        touch = wire_z + 1 + PLAYER_HALF_WIDTH
        leave = wire_z - PLAYER_HALF_WIDTH
        over = hi - PLAYER_HALF_WIDTH
        if over - PLAYER_HALF_WIDTH < lo:
            return float("inf"), (touch - leave) / WALK_SPEED
    reach = max(0.0, (over - touch) * travel) / WALK_SPEED
    return reach, abs(leave - touch) / WALK_SPEED


def arrow_trap(x1: int, x2: int, y: int, zw: int, zdisp: int) -> dict:
    """
    Dispensers in the end wall of a corridor ``x1..x2`` wide (people stand
    at ``y``) at ``zdisp``, firing arrows along the corridor when a tripwire
    at ``zw`` is crossed. The wiring climbs inside the corridor's east wall
    (which must be solid 2 thick, x2+1 and x2+2, from y-1 to y+4) and runs
    at y+3, above head height, so doorways through that wall are fine, then
    drops to a dust line lying directly on the dispensers: a dispenser only
    fires again once it has had a block update while unpowered, and dust on
    the block above it (the usual trick) left the end one stuck "triggered".
    """
    p = placer()
    side = -1 if zdisp < zw else 1  # from the wire towards the dispensers
    facing = "south" if side < 0 else "north"
    cells = []
    for x in range(x1, x2 + 1):
        p.setblock(Vec3(x, y + 1, zdisp), f"minecraft:dispenser[facing={facing}]")
        cmd(
            f"item replace block {x} {y + 1} {zdisp} container.4 with minecraft:arrow 64"
        )
        cells.append(Vec3(x, y + 1, zdisp))
    # the dust line lies on the dispensers themselves (and on the wall
    # beyond them), under a stone ceiling; its last cell, under the drop
    # from the run at y+3, stays open so that the dust connects down
    p.fill(Vec3(x1, y + 3, zdisp), Vec3(x2 + 1, y + 3, zdisp), STONE)
    p.setblock(Vec3(x2 + 2, y + 3, zdisp), AIR)
    p.fill(Vec3(x1, y + 4, zdisp), Vec3(x2 + 2, y + 4, zdisp), STONE)
    for x in range(x1, x2 + 3):
        p.setblock(Vec3(x, y + 2, zdisp), DUST)
    # the tripwire
    p.setblock(Vec3(x1 - 1, y, zw), STONE)
    p.setblock(Vec3(x2 + 1, y, zw), STONE)
    p.setblock(Vec3(x1, y, zw), "minecraft:tripwire_hook[facing=east,attached=true]")
    p.setblock(Vec3(x2, y, zw), "minecraft:tripwire_hook[facing=west,attached=true]")
    for x in range(x1 + 1, x2):
        p.setblock(
            Vec3(x, y, zw), "minecraft:tripwire[attached=true,east=true,west=true]"
        )
    # the east hook powers (x2+1, y, zw); dust beside it climbs three diagonal steps to y+3
    steps = [
        (x2 + 1, y, zw + side),
        (x2 + 2, y + 1, zw + side),
        (x2 + 2, y + 2, zw + 2 * side),
        (x2 + 2, y + 3, zw + 3 * side),
    ]
    for sx, sy, sz in steps:
        p.setblock(Vec3(sx, sy - 1, sz), STONE)
        p.setblock(Vec3(sx, sy, sz), DUST)
        p.setblock(Vec3(sx, sy + 1, sz), AIR)
    p.setblock(Vec3(x2 + 2, y + 4, zw + 3 * side), STONE)
    # a repeater, then the run at y+3 inside the wall to the dispenser row
    z4 = zw + 4 * side
    p.setblock(Vec3(x2 + 2, y + 2, z4), STONE)
    p.setblock(
        Vec3(x2 + 2, y + 3, z4),
        f"minecraft:repeater[facing={'south' if side < 0 else 'north'}]",
    )
    p.setblock(Vec3(x2 + 2, y + 4, z4), STONE)
    za, zb = sorted((zw + 5 * side, zdisp - side))
    if za <= zb:
        p.fill(Vec3(x2 + 2, y + 2, za), Vec3(x2 + 2, y + 2, zb), STONE)
        p.fill(Vec3(x2 + 2, y + 4, za), Vec3(x2 + 2, y + 4, zb), STONE)
        for z in range(za, zb + 1):
            p.setblock(Vec3(x2 + 2, y + 3, z), DUST)
    return arrow_trap_cells(x1, x2, y, zw, zdisp)


def arrow_trap_cells(x1: int, x2: int, y: int, zw: int, zdisp: int) -> dict:
    """the positions of an `arrow_trap`'s parts: what to check and trigger"""
    return {
        "hooks": [Vec3(x1, y, zw), Vec3(x2, y, zw)],
        "dispensers": [Vec3(x, y + 1, zdisp) for x in range(x1, x2 + 1)],
        "wire": Vec3(x1 + 1, y, zw),
    }
