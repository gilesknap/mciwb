"""
The weathering stage: the big plain stone faces of the castle, broken up by
patches of moss, cracks and old repairs.

The plan is made offline. The whole build is run against a fake client
(`dry_world`), and the blocks it leaves are searched for *faces*: plain
stone bricks, deepslate bricks (the plinths) or stone (the banks of the
moat and the ditch) with open air beside them, outside or under an eave.
Patches are then grown over the faces from a random number generator seeded
with the castle's tag, so that every build of the same layout gives the
same patches and the checks can read them back:

- moss (mossy stone bricks, mossy cobblestone, a little moss block at the
  water's edge): low down, by the moat and in the ditch, on north faces
  and under eaves;
- cracks (cracked stone bricks; cobbled deepslate in a plinth): high up
  round the crenellations, at corners and round the gates;
- repairs (a square patch of andesite, plain stone, cobblestone or tuff
  bricks): anywhere, now and then;
- a little glow lichen on mossy faces by the water and moss carpet on the
  ledges nobody walks on (the cliff's buttresses, the keep's string
  courses).

Every swap is a full block for a full block, so nothing changes shape, and
each is sent as ``fill ... replace <the plain block>``: a cell that is no
longer the wall's plain block is left as it is. No vines (they spread, and
can be climbed), nothing that falls, and never `loot.WEAK_WALL`, the one
block the prospector's pick breaks.

A face is left alone (`Faces.candidates`) if any block beside it is not
plain masonry, air, water or a window (so nothing a lever, button, torch,
sign, banner, ladder, lantern or door hangs on is touched), or if it is
within `MECHANISM_MARGIN` blocks of anything redstone, a container, a
command block, a cache's weak wall, a hanging entity (an item frame or a
painting) or the line a piston pushes along, or inside the command bank's
box, or part of a building in the bailey (the houses, the mill, the clock
tower and castle's own bailey buildings keep their own look).

castle's walls stages scatter single mossy and cracked bricks over the
curtain walls' outer faces (`castle_lib.weather`); the stage puts those
back to plain bricks first, then lays its patches. ``WEATHERING=clear``
takes the patches off again (and leaves the walls plain).
"""

from __future__ import annotations

import os
import random
import re
import time
from dataclasses import dataclass, field

import castle2_layout as C
import castle_lib as L
import loot
import numpy as np
from castle_layout import GATEHOUSE, UD, WALL_H, XG, YU, ZS, W
from mcipc.rcon.enumerations import FillMode

from mciwb.builders.placer import rectangles
from mciwb.imports import Vec3

Cell = tuple[int, int, int]  # world x, y, z

SEED = f"{C.TAG}:weathering"
FORBIDDEN = loot.WEAK_WALL  # the prospector's pick breaks this, and only this

# the plain blocks of the faces, by class
PLAIN = {L.BRICK: "brick", L.DARK_BRICK: "dark", L.STONE: "stone"}
MOSS_BLOCK = "minecraft:moss_block"
COBBLED_DARK = "minecraft:cobbled_deepslate"
REPAIRS = (
    "minecraft:andesite",
    "minecraft:andesite",
    L.STONE,
    L.STONE,
    L.COBBLE,
    "minecraft:tuff_bricks",
)
LICHEN = "minecraft:glow_lichen"
CARPET = "minecraft:moss_carpet"
# everything the stage may place (never FORBIDDEN: `problems` checks)
PALETTE = {
    L.MOSSY,
    L.CRACKED,
    L.MOSSY_COBBLE,
    L.COBBLE,
    L.STONE,
    MOSS_BLOCK,
    COBBLED_DARK,
    *REPAIRS,
}

# what may be beside a face that is weathered: plain masonry, earth, air,
# water and windows. Anything else (a torch, a lever, a sign, a ladder, a
# lantern, a door, redstone ...) may hang on the face or read it
INERT = {
    "",
    "minecraft:air",
    "minecraft:water",
    L.BRICK,
    L.MOSSY,
    L.CRACKED,
    L.CHISELED,
    L.BRICK_STAIRS,
    L.BRICK_SLAB,
    L.BRICK_WALL,
    L.STONE,
    L.DARK,
    L.DARK_BRICK,
    L.DARK_TILES,
    "minecraft:deepslate_tile_stairs",
    "minecraft:deepslate_tile_slab",
    L.ANDESITE,
    L.COBBLE,
    L.MOSSY_COBBLE,
    L.PLANKS,
    L.SPRUCE,
    "minecraft:oxidized_copper",
    C.ROOF_TILE,  # castle2's tower roofs (the others are in the list already)
    C.COPPER,
    "minecraft:grass_block",
    "minecraft:dirt",
    "minecraft:coarse_dirt",
    "minecraft:gravel",
    "minecraft:dirt_path",
    "minecraft:smooth_stone",
}
# the parts of a machine, a secret or a store: no face within
# MECHANISM_MARGIN blocks of one (in any direction) is weathered
MECHANISM = re.compile(
    r"redstone|repeater|comparator|piston|observer|lever|button|target"
    r"|copper_bulb|lectern|dropper|dispenser|hopper|note_block|command_block"
    r"|iron_door|iron_trapdoor|daylight_detector|tripwire|pressure_plate"
    r"|bell|chest|barrel|shelf|crafter|jukebox|rail|tnt|sculk"
    r"|cracked_deepslate_bricks"
)
MECHANISM_MARGIN = 3
PISTON_REACH = 13  # a piston's head and the 12 blocks it can push
HANGING = re.compile(
    r"summon minecraft:(?:glow_)?(?:item_frame|painting) (\S+) (\S+) (\S+)"
)
# glow lichen burns: none within this of fire or lava
FIRE = re.compile(r"fire|lava")
FIRE_MARGIN = 6

# how likely a face cell is to start a patch (multiplied where the weather
# would bite), and the patches' sizes: about one face block in nine changes
MOSS_SEED = 0.0045
CRACK_SEED = 0.0055
REPAIR_SEED = 0.0022
MOSS_SIZE = (3, 9)
CRACK_SIZE = (2, 6)
REPAIR_SIZE = ((2, 4), (2, 3))  # along the face, up
LICHEN_SHARE = 0.10  # of the mossy cells at the water's edge
CARPET_SHARE = (0.4, 0.12)  # of the buttresses' caps, of the string courses

STEPS = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}


@dataclass
class Face:
    """one cell of a face that may be weathered"""

    kind: str  # brick, dark or stone
    normal: str  # the side its open air is on
    low: int  # blocks of air under the cell in front of it (0: at the foot)
    top: int  # blocks of masonry above it (0: a merlon, the top of a wall)
    damp: bool = False  # by the moat's water or in the ditch
    sheltered: bool = False  # under an eave or a ledge
    corner: bool = False  # open on two sides
    gate: bool = False  # on a gatehouse


@dataclass
class Plan:
    """what the stage places: ``changes`` maps a cell to (its plain block,
    the weathered one), ``growth`` a cell of air to the plant in it"""

    changes: dict[Cell, tuple[str, str]] = field(default_factory=dict)
    growth: dict[Cell, str] = field(default_factory=dict)
    faces: dict[Cell, Face] = field(default_factory=dict)
    patches: dict[str, int] = field(default_factory=dict)

    def share(self) -> float:
        """the share of the face cells that change"""
        return len(self.changes) / max(1, len(self.faces))

    def summary(self) -> str:
        by_block: dict[str, int] = {}
        for _, new in self.changes.values():
            by_block[new] = by_block.get(new, 0) + 1
        for state in self.growth.values():
            name = state.partition("[")[0]
            by_block[name] = by_block.get(name, 0) + 1
        blocks = ", ".join(
            f"{n} {b.removeprefix('minecraft:')}"
            for b, n in sorted(by_block.items(), key=lambda kv: -kv[1])
        )
        return (
            f"{len(self.changes)} of {len(self.faces)} face blocks"
            f" ({self.share():.1%}) in {sum(self.patches.values())} patches"
            f" {self.patches}: {blocks}"
        )


# ---------------------------------------------------------------- the dry build


def dry_world(skip: tuple[str, ...] = ("weathering",)):
    """castle2's whole build (but this stage, or the stages of ``skip``)
    run against a fake client: the recorder, with the blocks it leaves in
    the site (``.world``). castle's own scatter (`castle_lib.weather`) is
    left out: it depends on how many stages ran before it, and the stage
    puts it back to plain bricks."""
    import build_castle
    import rooms
    from fake_client import dry_run

    saved = (
        list(L.PLACED_SEATS),
        list(rooms.KEYS),
        list(rooms.KEY_ENTITIES),
        L.STAGE,
        L.weather,
        time.sleep,
    )
    stages = [f for name, f in build_castle.STAGES.items() if name not in skip]
    L.weather = lambda *args, **kwargs: None
    time.sleep = lambda _s: None  # the stages' waits for the game's ticks
    try:
        return dry_run(*stages, box=C.site_box())
    finally:
        L.PLACED_SEATS[:] = saved[0]
        rooms.KEYS[:] = saved[1]
        rooms.KEY_ENTITIES[:] = saved[2]
        L.STAGE, L.weather, time.sleep = saved[3:]


def _shift(mask: np.ndarray, dx: int, dy: int, dz: int) -> np.ndarray:
    """``out[p] = mask[p + d]`` (False beyond the edge)"""
    out = np.zeros_like(mask)
    src, dst = [], []
    for d, n in zip((dx, dy, dz), mask.shape, strict=True):
        src.append(slice(max(d, 0), n + min(d, 0)))
        dst.append(slice(max(-d, 0), n + min(-d, 0)))
    out[tuple(dst)] = mask[tuple(src)]
    return out


def _grow(mask: np.ndarray, n: int) -> np.ndarray:
    """the cells within n of a marked one (a cube round each)"""
    out = mask
    for axis in range(3):
        acc = out.copy()
        for k in range(1, n + 1):
            d = [0, 0, 0]
            d[axis] = k
            acc |= _shift(out, *d)
            d[axis] = -k
            acc |= _shift(out, *d)
        out = acc
    return out


shift, grow = _shift, _grow  # (the dressing stage uses them too)


def in_scope(lx: int, lz: int) -> bool:
    """is this (local) column part of the big walls? Not the inside of the
    bailey, where the village, the pens and castle's buildings stand; the
    grand stair and the middle gate's towers are"""
    if 10 <= lx <= W - 11 and UD + 1 <= lz <= ZS - 11:
        return lz <= UD + YU + 2 and abs(lx - XG) <= 10
    return True


class Faces:
    """the dry build's blocks, and which of them may be weathered"""

    def __init__(self, rec=None):
        rec = rec or dry_world()
        raw = rec.world.blocks
        self.lo = tuple(int(v) for v in rec.world.lo)
        flat = raw.ravel().tolist()
        uniq = sorted(set(flat))
        index = {u: n for n, u in enumerate(uniq)}
        ids = np.fromiter((index[u] for u in flat), np.int32, len(flat)).reshape(
            raw.shape
        )
        base = [u.partition("[")[0].partition("{")[0] for u in uniq]

        def where(test) -> np.ndarray:
            return np.array(
                [bool(test(u, b)) for u, b in zip(uniq, base, strict=True)]
            )[ids]

        self.raw = raw
        self.air = where(lambda u, b: b == "minecraft:air")
        clear = where(lambda u, b: b in ("", "minecraft:air"))
        # a tower's hoarding overhangs its wall by 3: the wall under it is
        # still out in the weather, so the hoarding does not hide the sky
        for name, style in C.TOWER_STYLE.items():
            if style.get("hoarding"):
                cx, cz, r = C.TOWER_DOORS[name][:3]
                o = C.V(cx, C.TOWER_LEVELS[name][2], cz)
                j = int(o.y) - self.lo[1]
                for x, z in L.ring(int(o.x), int(o.z), r + 3, 3):
                    i, k = x - self.lo[0], z - self.lo[2]
                    if 0 <= i < raw.shape[0] and 0 <= k < raw.shape[2]:
                        clear[i, j - 2 : j + 3, k] = True
        # the open air: under the sky, or beside a cell that is (the cell
        # under an eave, a string course or a parapet's overhang)
        blocked = np.zeros(raw.shape, bool)
        blocked[:, :-1, :] = np.cumsum((~clear)[:, ::-1, :], axis=1)[:, ::-1, :][
            :, 1:, :
        ].astype(bool)
        self.sky = self.air & ~blocked
        beside = np.zeros(raw.shape, bool)
        for dx, dz in STEPS.values():
            beside |= _shift(self.sky, dx, 0, dz)
        self.open = self.air & (self.sky | beside)
        # what must not be touched, and what must not be beside a face
        mechanism = where(lambda u, b: MECHANISM.search(b))
        for x, y, z in np.argwhere(where(lambda u, b: "piston" in b)):
            m = re.search(r"facing=(\w+)", str(raw[x, y, z]))
            d = {"up": (0, 1, 0), "down": (0, -1, 0)}.get(m.group(1) if m else "")
            if d is None and m:
                dx, dz = STEPS[m.group(1)]
                d = (dx, 0, dz)
            for k in range(1, PISTON_REACH + 1 if d else 0):
                q = (x + d[0] * k, y + d[1] * k, z + d[2] * k)  # type: ignore[index]
                if all(0 <= v < n for v, n in zip(q, raw.shape, strict=True)):
                    mechanism[q] = True
        for command in rec.commands:
            if m := HANGING.match(command):
                q = tuple(
                    int(float(v) // 1) - o
                    for v, o in zip(m.groups(), self.lo, strict=True)
                )
                if all(0 <= v < n for v, n in zip(q, raw.shape, strict=True)):
                    mechanism[q] = True
        self.parts = mechanism  # (as found: the dressing grows it its own way)
        self.mechanism = _grow(mechanism, MECHANISM_MARGIN)
        a = C.V(*C.COMMAND_BANK[:3])
        b = C.V(*C.COMMAND_BANK[3:])
        bank = np.zeros(raw.shape, bool)
        bank[
            tuple(
                slice(max(0, int(p) - o - 2), int(q) - o + 3)
                for p, q, o in zip(a, b, self.lo, strict=True)
            )
        ] = True
        self.bank = bank
        self.excluded = self.mechanism | bank
        self.bad = ~where(lambda u, b: b in INERT or b.endswith("glass_pane"))
        self.touched = np.zeros(raw.shape, bool)
        for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            self.touched |= _shift(self.bad, *d)
        self.water = _grow(where(lambda u, b: b == "minecraft:water"), 3)
        self.fire = _grow(where(lambda u, b: FIRE.search(b)), FIRE_MARGIN)
        self.ledge = where(
            lambda u, b: b == L.BRICK_STAIRS and "half=top" in u
        ) & _shift(self.open, 0, 1, 0)
        self.plain = {
            kind: where(lambda u, b, block=block: u == block)
            for block, kind in PLAIN.items()
        }
        self.forbidden = where(lambda u, b: b == FORBIDDEN)

    def local(self, i: int, j: int, k: int) -> tuple[int, int, int]:
        """array indices to castle's local coordinates"""
        return (
            i + self.lo[0] - int(C.ORIGIN.x),
            j + self.lo[1] - int(C.ORIGIN.y),
            k + self.lo[2] - int(C.ORIGIN.z),
        )

    def world(self, i: int, j: int, k: int) -> Cell:
        return (i + self.lo[0], j + self.lo[1], k + self.lo[2])

    def candidates(self) -> dict[Cell, Face]:
        """the face cells that may be weathered, by world cell"""
        found: dict[Cell, Face] = {}
        nx, ny, nz = self.raw.shape
        solid = ~(self.air | (self.raw == ""))
        for kind, plain in self.plain.items():
            exposed = np.zeros(plain.shape, bool)
            for dx, dz in STEPS.values():
                exposed |= _shift(self.open, dx, 0, dz)
            ok = plain & exposed & ~self.excluded & ~self.touched
            for i, j, k in np.argwhere(ok):
                i, j, k = int(i), int(j), int(k)
                lx, ly, lz = self.local(i, j, k)
                if not in_scope(lx, lz):
                    continue
                sides = [
                    name
                    for name, (dx, dz) in STEPS.items()
                    if 0 <= i + dx < nx
                    and 0 <= k + dz < nz
                    and self.open[i + dx, j, k + dz]
                ]
                dx, dz = STEPS[sides[0]]
                fi, fk = i + dx, k + dz
                low = 0
                while j - low - 1 >= 0 and self.air[fi, j - low - 1, fk]:
                    low += 1
                top = 0
                while j + top + 1 < ny and solid[i, j + top + 1, k]:
                    top += 1
                ditch = lz < UD - 1 and (lx < 0 or lx >= W or lz < 0) and ly < YU
                gx1, gz1, gx2, gz2 = GATEHOUSE
                found[self.world(i, j, k)] = Face(
                    kind=kind,
                    normal=sides[0],
                    low=low,
                    top=top,
                    damp=bool(self.water[i, j, k]) or ditch,
                    sheltered=not self.sky[fi, j, fk],
                    corner=len(sides) > 1,
                    gate=(gx1 - 6 <= lx <= gx2 + 6 and lz >= gz1 - 1)
                    or (abs(lx - XG) <= 10 and UD - 7 <= lz <= UD + 3 and ly >= YU),
                )
        return dict(sorted(found.items()))


# ---------------------------------------------------------------- the plan


def _chances(f: Face) -> tuple[float, float, float]:
    """the chance that a face cell starts a patch of moss, of cracks, a repair"""
    moss = MOSS_SEED
    if f.low <= 2:
        moss *= 3
    if f.damp:
        moss *= 2.2
    if f.normal == "north":
        moss *= 1.8
    if f.sheltered:
        moss *= 1.6
    crack = CRACK_SEED
    if f.top <= 2:
        crack *= 2.6
    if f.corner:
        crack *= 1.8
    if f.gate:
        crack *= 1.8
    if f.damp and f.low <= 2:
        crack *= 0.4
    repair = REPAIR_SEED if f.kind == "brick" and f.low >= 1 and f.top >= 2 else 0.0
    return moss, crack, repair


def _moss(f: Face, rng: random.Random) -> str:
    wet = f.damp and f.low <= 1
    if f.kind == "brick":
        return L.MOSSY_COBBLE if wet and rng.random() < 0.25 else L.MOSSY
    if f.kind == "dark":
        return L.MOSSY_COBBLE if rng.random() < 0.65 else COBBLED_DARK
    r = rng.random()
    if wet and r < 0.2:
        return MOSS_BLOCK
    return L.MOSSY_COBBLE if r < 0.8 else L.COBBLE


def _crack(f: Face, rng: random.Random) -> str:
    return {"brick": L.CRACKED, "dark": COBBLED_DARK, "stone": L.COBBLE}[f.kind]


def _patch(
    seed: Cell, size: int, faces: dict[Cell, Face], taken: set[Cell], rng, weight
) -> list[Cell]:
    """grow a patch over the free face cells from a seed: each step adds a
    neighbour (touching, diagonals too) of a cell of the patch"""
    patch = [seed]
    inside = {seed}
    while len(patch) < size:
        options: dict[Cell, float] = {}
        for x, y, z in patch:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        q = (x + dx, y + dy, z + dz)
                        if q in faces and q not in taken and q not in inside:
                            options[q] = options.get(q, 0) + weight(q, dy)
        if not options:
            break
        cells = sorted(options)
        q = rng.choices(cells, [options[c] for c in cells])[0]
        patch.append(q)
        inside.add(q)
    return patch


def make_plan(faces_of: Faces | None = None) -> Plan:
    """the patches, from a generator seeded with the castle's tag"""
    fs = faces_of or Faces()
    faces = fs.candidates()
    rng = random.Random(SEED)
    plan = Plan(faces=faces, patches={"moss": 0, "cracks": 0, "repairs": 0})
    taken: set[Cell] = set()
    for cell, f in faces.items():
        r = rng.random()  # (one draw a cell, taken or not: a stable sequence)
        if cell in taken:
            continue
        moss, crack, repair = _chances(f)
        if r < moss:
            size = rng.randint(*MOSS_SIZE) + (3 if f.damp and f.low <= 2 else 0)
            # moss creeps sideways and down
            cells = _patch(
                cell, size, faces, taken, rng, lambda q, dy: 2.0 if dy <= 0 else 0.7
            )
            if len(cells) < 2:
                continue
            for q in cells:
                plan.changes[q] = (_plain(faces[q]), _moss(faces[q], rng))
            plan.patches["moss"] += 1
        elif r < moss + crack:
            # cracks run up and down
            cells = _patch(
                cell,
                rng.randint(*CRACK_SIZE),
                faces,
                taken,
                rng,
                lambda q, dy: 2.5 if dy else 0.6,
            )
            if len(cells) < 2:
                continue
            for q in cells:
                plan.changes[q] = (_plain(faces[q]), _crack(faces[q], rng))
            plan.patches["cracks"] += 1
        elif r < moss + crack + repair:
            (w1, w2), (h1, h2) = REPAIR_SIZE
            wide, high = rng.randint(w1, w2), rng.randint(h1, h2)
            block = rng.choice(REPAIRS)
            nx, nz = STEPS[f.normal]
            x, y, z = cell
            cells = [
                q
                for a in range(wide)
                for b in range(high)
                for q in [(x - nz * a, y + b, z + nx * a)]
                if q in faces and q not in taken and faces[q].kind == "brick"
            ]
            if len(cells) < 3:
                continue
            for q in cells:
                plan.changes[q] = (L.BRICK, block)
            plan.patches["repairs"] += 1
        else:
            continue
        taken.update(cells)
    _plants(fs, plan, rng)
    return plan


def _plain(f: Face) -> str:
    return next(block for block, kind in PLAIN.items() if kind == f.kind)


def _plants(fs: Faces, plan: Plan, rng: random.Random) -> None:
    """glow lichen in front of some mossy cells by the water (not where
    anyone stands, not near fire), moss carpet on some ledges"""
    lo = fs.lo
    shape = fs.raw.shape

    def free(cell: Cell) -> bool:
        i, j, k = (c - o for c, o in zip(cell, lo, strict=True))
        return (
            all(0 < v < n - 1 for v, n in zip((i, j, k), shape, strict=True))
            and bool(fs.open[i, j, k])
            and not fs.touched[i, j, k]
            and not fs.excluded[i, j, k]
            and not fs.bad[i, j, k]
        )

    for cell, (_, new) in plan.changes.items():
        f = plan.faces[cell]
        r = rng.random()
        if not (new in (L.MOSSY, L.MOSSY_COBBLE) and f.damp and 1 <= f.low <= 4):
            continue
        dx, dz = STEPS[f.normal]
        front = (cell[0] + dx, cell[1], cell[2] + dz)
        i, j, k = (c - o for c, o in zip(front, lo, strict=True))
        if r < LICHEN_SHARE and front not in plan.growth and free(front):
            if not fs.fire[i, j, k]:
                wall = next(n for n, s in STEPS.items() if s == (-dx, -dz))
                plan.growth[front] = f"{LICHEN}[{wall}=true]"
    for i, j, k in np.argwhere(fs.ledge):
        lx, ly, lz = fs.local(int(i), int(j), int(k))
        r = rng.random()
        above = fs.world(int(i), int(j) + 1, int(k))
        if in_scope(lx, lz) and r < CARPET_SHARE[ly >= YU] and free(above):
            plan.growth[above] = CARPET


_plan: list[Plan] = []


def plan() -> Plan:
    """the stage's plan (made once)"""
    if not _plan:
        _plan.append(make_plan())
    return _plan[0]


def boxes(cells: dict[Cell, str]) -> list[tuple[Cell, Cell, str]]:
    """cover cells (each with a key) with boxes of one key: (corner,
    corner, key). Each box is flat, in a plane of constant x or z,
    whichever needs fewer for that key"""
    out: list[tuple[Cell, Cell, str]] = []
    by_key: dict[str, list[Cell]] = {}
    for cell, key in cells.items():
        by_key.setdefault(key, []).append(cell)
    for key, group in sorted(by_key.items()):
        best: list[tuple[Cell, Cell, str]] | None = None
        for axis in (0, 2):
            planes: dict[int, list[tuple[int, int]]] = {}
            for c in group:
                planes.setdefault(c[axis], []).append((c[2 - axis], c[1]))
            found = []
            for at, flat in sorted(planes.items()):
                for a1, y1, a2, y2 in rectangles(flat):
                    p, q = [0, y1, 0], [0, y2, 0]
                    p[axis] = q[axis] = at
                    p[2 - axis], q[2 - axis] = a1, a2
                    found.append(((p[0], p[1], p[2]), (q[0], q[1], q[2]), key))
            if best is None or len(found) < len(best):
                best = found
        out += best or []
    return out


def scatter_boxes() -> list[tuple[Vec3, Vec3]]:
    """where castle's walls stages scatter single mossy and cracked bricks
    (build_outer.bailey_walls and upper_walls): the curtains' outer lines"""
    lines = [
        (0, 0, UD, 0, ZS),
        (0, W - 1, UD, W - 1, ZS),
        (0, 0, ZS, W - 1, ZS),
        (YU, 0, 0, 0, UD - 1),
        (YU, W - 1, 0, W - 1, UD - 1),
        (YU, 0, 0, W - 1, 0),
    ]
    return [
        (C.V(x1, y + 2, z1), C.V(x2, y + WALL_H - 1, z2)) for y, x1, z1, x2, z2 in lines
    ]


# ---------------------------------------------------------------- the stage


def weathering() -> str:
    """the stage: castle's scatter back to plain bricks, then the patches
    (or, with WEATHERING=clear, the patches off again)"""
    clear = os.environ.get("WEATHERING") == "clear"
    p = plan()
    placer = L.placer()
    sent = 0
    for a, b in scatter_boxes():
        for old in (L.MOSSY, L.CRACKED):
            placer.fill(a, b, L.BRICK, FillMode.REPLACE, old)
            sent += 1
    swaps = {cell: f"{old}>{new}" for cell, (old, new) in p.changes.items()}
    for a, b, key in boxes(swaps):
        old, new = key.split(">")
        if clear:
            old, new = new, old
        placer.fill(Vec3(*a), Vec3(*b), new, FillMode.REPLACE, old)
        sent += 1
    for a, b, state in boxes(p.growth):
        name = state.partition("[")[0]
        # (snow lies on a ledge: the carpet takes its place)
        pairs = (
            [(L.AIR, name)] if clear else [(state, L.AIR), (state, "minecraft:snow")]
        )
        for new, old in pairs:
            placer.fill(Vec3(*a), Vec3(*b), new, FillMode.REPLACE, old)
            sent += 1
    return f"{'cleared: ' if clear else ''}{p.summary()}; {sent} commands"


# ---------------------------------------------------------------- the checks


def problems(p: Plan | None = None, fs: Faces | None = None) -> list[str]:
    """what is wrong with a plan, offline: it is empty or too heavy, names
    the forbidden block, or touches what it must not (read again from the
    dry build, apart from `Faces.candidates`)"""
    fs = fs or Faces()
    p = p or make_plan(fs)
    found = []
    if not 0.05 <= p.share() <= 0.20:
        found.append(f"{p.share():.1%} of the faces change: wanted 5% to 20%")
    placed = {new for _, new in p.changes.values()} | set(p.growth.values())
    if FORBIDDEN in placed or any(FORBIDDEN in b for b in placed):
        found.append(f"the plan places {FORBIDDEN}")
    if (
        stray := placed
        - PALETTE
        - {b for b in placed if b.startswith((LICHEN, CARPET))}
    ):
        found.append(f"the plan places {sorted(stray)}: not in the palette")
    bank_a, bank_b = C.V(*C.COMMAND_BANK[:3]), C.V(*C.COMMAND_BANK[3:])
    caches = [C.V(*wall) for wall, _, _ in C.CACHES.values()]
    for cell in [*p.changes, *p.growth]:
        i, j, k = (c - o for c, o in zip(cell, fs.lo, strict=True))
        what = fs.raw[i, j, k]
        if cell in p.changes and what != p.changes[cell][0]:
            found.append(f"{cell}: the build leaves {what}, not the plain block")
        if cell in p.growth and what != L.AIR:
            found.append(f"{cell}: a plant where the build leaves {what}")
        if fs.mechanism[i, j, k]:
            found.append(f"{cell}: within {MECHANISM_MARGIN} of a mechanism")
        if all(a <= c <= b for c, a, b in zip(cell, bank_a, bank_b, strict=True)):
            found.append(f"{cell}: in the command bank")
        if any(
            max(abs(c - w) for c, w in zip(cell, q, strict=True)) <= 3 for q in caches
        ):
            found.append(f"{cell}: beside a cache's weak wall")
        for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            near = fs.raw[i + d[0], j + d[1], k + d[2]].partition("[")[0]
            near = near.partition("{")[0]
            if near not in INERT and not near.endswith("glass_pane"):
                found.append(f"{cell}: beside {near}")
    weak = int(np.count_nonzero(fs.forbidden))
    if weak != len(C.CACHES):
        found.append(f"the build places {weak} {FORBIDDEN}, not the caches' alone")
    return found


def count_block(block: str) -> int:
    """how many of a block the site holds, read from the world without
    changing it: each column of chunks is cloned, ``filtered`` to the
    block, to the empty air above the site (nothing is written when it
    holds none), counted from the reply, and that air cleared again"""
    a, b = C.site_box()
    ax, ay, az, bx, by, bz = (int(v) for v in (*a, *b))
    rise = by - ay + 1
    if by + rise > 319:
        raise ValueError("no room above the site to count blocks in")
    total = 0
    for cx in range(ax - ax % 16, bx + 1, 16):
        for cz in range(az - az % 16, bz + 1, 16):
            x1, z1 = max(cx, ax), max(cz, az)
            x2, z2 = min(cx + 15, bx), min(cz + 15, bz)
            r = L.cmd(
                f"clone {x1} {ay} {z1} {x2} {by} {z2} {x1} {ay + rise} {z1}"
                f" filtered {block}"
            )
            if m := re.search(r"cloned (\d+)", r):
                total += int(m.group(1))
                L.cmd(
                    f"fill {x1} {ay + rise} {z1} {x2} {by + rise} {z2}"
                    f" minecraft:air replace {block}"
                )
            elif "No blocks were cloned" not in r:
                raise RuntimeError(f"clone to count {block}: {r!r}")
    return total


SAMPLE = 400  # how many of the plan's changes the check reads back


def checks(check) -> None:
    """the stage as built: a sample of the changes and every plant read
    back, and the forbidden block nowhere but in the caches' walls"""
    p = plan()
    cells = sorted(p.changes)
    step = max(1, len(cells) // SAMPLE)
    wrong = [
        (c, p.changes[c][1])
        for c in cells[::step]
        if not L.is_block(Vec3(*c), p.changes[c][1])
    ]
    # a bank is stone in the dry build, down to its made-up ground. Where
    # the real ground stands higher the bank is the hill's own earth, and
    # the stage (which only replaces the plain block) leaves it alone
    earth = [
        w
        for w in wrong
        if p.changes[w[0]][0] == L.STONE and L.is_block(Vec3(*w[0]), "#minecraft:dirt")
    ]
    wrong = [w for w in wrong if w not in earth]
    check(
        f"weathering: {len(cells[::step])} of the plan's {len(cells)} weathered"
        f" blocks ({p.share():.1%} of the faces) read back"
        f"{f' ({len(earth)} of them in a bank that is earth here, left as it is)' if earth else ''}"
        f"{' (not: ' + str(wrong[:5]) + ')' if wrong else ''}",
        bool(cells) and not wrong,
    )
    missing = [
        c for c, state in sorted(p.growth.items()) if not L.is_block(Vec3(*c), state)
    ]
    check(
        f"weathering: {len(p.growth)} plants (glow lichen, moss carpet) in place"
        f"{' (not: ' + str(missing[:5]) + ')' if missing else ''}",
        not missing,
    )
    found = count_block(FORBIDDEN)
    check(
        f"weathering: {FORBIDDEN.removeprefix('minecraft:')} only in the"
        f" {len(C.CACHES)} caches' walls (the site holds {found}), and the"
        " plan never places it",
        found == len(C.CACHES)
        and not any(FORBIDDEN in new for _, new in p.changes.values()),
    )
