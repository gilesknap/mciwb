"""
The dressing stage: what makes the castle look lived in. Lights of more
than one kind, trees and beds, worn ground, and a moat and a ditch with
something in them.

Like the weathering stage, the plan is made offline, from a dry run of
every other stage against a fake client (`dry_world`: here with castle's
lantern posts, which the fake's block tests would leave out), and seeded
with the castle's tag: every build of a layout gives the same dressing,
and the checks read it back.

- **Lights** (`Dresser.lights`, `Dresser.posts`). Hanging lanterns under
  the houses' jetties and on brackets by their doors, lanterns on chains
  under the upper jetties, torches on the stone by the towers' doors and
  the gates, braziers (a campfire in a cradle of iron bars or on a stone
  post; soul fire by the chapel and the dungeon's hut) on the wall towers
  with slate or tile over them, on the bank by the bridge and by the
  keep's door, candles in a few windows. castle's lantern posts (one kind,
  on a 16-block grid) are then taken away one at a time where the light on
  the ground allows it, and the rest moved off the grid and made of four
  kinds. The light is worked out offline (`light`: a flood from every
  source over the dry build's blocks) and no cell that anyone can walk on
  out of doors inside the walls, lit before, is left under `SAFE`.
- **Planting**. An orchard north-east of the grand stair, single trees on
  the greens (oak, birch, spruce, cherry: logs and persistent leaves),
  hedges, a herb garden by the chapel, beds by the houses' doors, along
  the grand stair and the way to the keep, reeds and lily pads on the
  moat, ferns and bushes on its banks.
- **Ground**. Patches of cobbles, coarse and rooted dirt on the lanes,
  trodden earth by the doors, the well, the pen lane and the gate,
  stepping stones from doors to lanes, kerbs, and the square's cobbles
  worn into setts and moss in patches. Every swap is a full block for the
  top block of the ground (or for a path block, 1/16 lower), under open
  air: nothing is lowered.
- **The moat**. A bed of mud, clay and stones in patches, seagrass, a
  jetty with a moored boat by the bridge, a culvert's grille, sunken
  timbers, and fish that do not despawn.
- **The ditch**. Patches of rooted dirt, mud and podzol, brambles (sweet
  berry bushes: they hurt, so only here), dead bushes, stakes, rubble at
  the wall's foot, a puddle.

Nothing here spreads or grows out of hand (see `PLANTS`), falls
(`GRAVITY`), or burns anything (campfires and candles do not light their
neighbours; no fire or lava). Nothing is placed in `weathering.Faces`'
excluded volume (within 3 of a machine, a container or a cache, or in the
command bank). Each block is sent as ``fill ... replace`` of what the dry
build has there, so a cell that is not as planned is left alone, and the
stage can be run again. ``DRESSING=clear`` takes it all off again (run it
with the code that placed it, before changing the plan); ``DRESSING=off``
makes the stage do nothing (and the weathering stage plan without it).
"""

from __future__ import annotations

import os
import random
import re
from dataclasses import dataclass, field

import castle2_layout as C
import castle_lib as L
import numpy as np
import weathering as Wz
from castle_layout import (
    DITCH_FLOOR,
    GATEHOUSE,
    KEEP,
    MOAT_FLOOR,
    MOAT_W,
    UD,
    XG,
    YU,
    ZS,
    W,
)
from mcipc.rcon.enumerations import FillMode

from mciwb.imports import Vec3

Cell = tuple[int, int, int]  # local x, y, z

SEED = f"{C.TAG}:dressing"
AIR = L.AIR
WATER = L.WATER
GRASS = "minecraft:grass_block"
PATH = "minecraft:dirt_path"
GRAVEL = "minecraft:gravel"
COARSE = "minecraft:coarse_dirt"
ROOTED = "minecraft:rooted_dirt"
MUD = "minecraft:mud"
PODZOL = "minecraft:podzol"
CLAY = "minecraft:clay"
ANDESITE = "minecraft:andesite"
LANTERN_UP = f"{L.LANTERN}[hanging=false]"
LANTERN_DOWN = f"{L.LANTERN}[hanging=true]"
CAMPFIRE = "minecraft:campfire[lit=true,signal_fire=false]"
SOUL_FIRE = "minecraft:soul_campfire[lit=true,signal_fire=false]"
POST = "minecraft:dark_oak_fence"  # castle's lantern posts

# what must never be placed: blocks that fall, the prospector's block,
# fire, and plants that spread by themselves
GRAVITY = re.compile(
    r"sand$|gravel|concrete_powder|anvil|dragon_egg|scaffolding|pointed_dripstone"
)
SPREADS = re.compile(r"(^|:)(vine|fire|lava|sapling|bamboo|mushroom)|_sapling|_fungus")
# the plants the stage uses, and why each stays as placed (the 26.3
# server's classes, and a rig of each ticked 20000 times: see PROGRESS.md)
PLANTS = {
    "poppy": "a flower: no random tick",
    "cornflower": "a flower",
    "dandelion": "a flower",
    "allium": "a flower",
    "azure_bluet": "a flower",
    "oxeye_daisy": "a flower",
    "lily_of_the_valley": "a flower",
    "lilac": "a tall flower",
    "peony": "a tall flower",
    "fern": "spreads only with bone meal",
    "large_fern": "no random tick",
    "bush": "spreads only with bone meal",
    "short_grass": "no random tick",
    "dead_bush": "no random tick",
    "lily_pad": "no random tick; stays on ice",
    "seagrass": "spreads only with bone meal",
    "sugar_cane": "placed 3 high, its full height; needs unfrozen water"
    " beside its foot, so it is only planted where the light is 10+",
    "sweet_berry_bush": "ripens where it stands; does not spread",
    "leaves": "persistent: never decays, never spreads",
}
FISH = {"cod": 7, "salmon": 5}
# the parts that work on the house fronts, by `Scene.soft`'s rule
SOFT_PARTS = ("door lights", "candles", "beds", "trodden", "stepping stones", "torches")
# a fish from a bucket never despawns; invulnerable, so that the build's
# count of them stays right
FISH_NBT = "FromBucket:1b,PersistenceRequired:1b,Invulnerable:1b"
# the light a walkable cell lit before must keep (or what it had): DARK
# whatever the plan does there (a trunk's shadow costs 2), SAFE where one
# of castle's lantern posts is taken away or moved
DARK = 2
SAFE = 4
STEPS = Wz.STEPS
SIDES = ((1, 0), (-1, 0), (0, 1), (0, -1))
# a full cube beside a ground block that is swapped (with weathering's
# INERT: nothing hangs on a ground block's buried sides, but a fitting or a
# machine's part beside one is a reason to leave it)
# plain storage: furniture, not part of a machine (see `Scene.soft`)
STORAGE = re.compile(r"chest|barrel|shelf")
FULL = re.compile(
    r"(_planks|_log|_wood|bricks|terracotta|calcite|cobblestone|andesite"
    r"|diorite|granite|deepslate|tuff|mud|clay|moss_block|rooted_dirt|podzol"
    r"|farmland|hay_block|polished_\w+)$"
)

# ---- light (a model of the game's block light, for `light`)
BRIGHT = {
    "lantern": 15,
    "campfire": 15,
    "sea_lantern": 15,
    "glowstone": 15,
    "lava": 15,
    "lava_cauldron": 15,
    "fire": 15,
    "shroomlight": 15,
    "jack_o_lantern": 15,
    "torch": 14,
    "wall_torch": 14,
    "end_rod": 14,
    "soul_lantern": 10,
    "soul_torch": 10,
    "soul_wall_torch": 10,
    "soul_campfire": 10,
    "redstone_torch": 7,
    "redstone_wall_torch": 7,
    "glow_lichen": 7,
}
# what light passes through (everything else stops it: stairs and slabs
# too, which lets through less than the game does)
CLEAR = re.compile(
    r"^$|air$|water$|fence|_wall$|wall_|pane$|glass$|lantern$|torch$|chain$"
    r"|iron_bars$|_door$|trapdoor$|_gate$|_sign$|banner$|carpet$|leaves$"
    r"|campfire$|candle$|button$|lever$|redstone_wire$|repeater$|comparator$"
    r"|ladder$|_bed$|flower_pot$|potted_|snow$|rail$|pressure_plate$|skull$"
    r"|head$|bell$|lectern$|chest$|hopper$|cauldron$|grindstone$|barrier$"
    r"|brewing_stand$|end_rod$|lightning_rod$|tripwire|cobweb$|lichen$"
    r"|poppy$|cornflower$|dandelion$|allium$|azure_bluet$|oxeye_daisy$"
    r"|lily|lilac$|peony$|tulip$|fern$|_grass$|bush$|sugar_cane$|seagrass$"
    r"|kelp|wheat$|carrots$|potatoes$|beetroots$|cake$|amethyst_cluster$"
)
# (water and leaves take no more off the light than air does, since 1.13)
# what someone on foot passes through (their feet and head)
PASSABLE = re.compile(
    r"^$|air$|torch$|carpet$|_sign$|banner$|button$|lever$|redstone_wire$|snow$"
    r"|pressure_plate$|rail$|poppy$|cornflower$|dandelion$|allium$|azure_bluet$"
    r"|oxeye_daisy$|lily_of_the_valley$|lilac$|peony$|fern$|_grass$|(^|:)bush$"
    r"|lichen$"
)
FLAMMABLE = re.compile(
    r"_planks|_log$|_wood$|leaves|wool|carpet|banner|hay_block|_fence|_stairs"
    r"|_slab|_trapdoor|_door|bookshelf|_sign"
)
STONY = re.compile(
    r"stone|brick|deepslate|andesite|tuff|iron_bars|terracotta|chain|copper"
    r"|blackstone|mud|clay|dirt|grass_block|podzol|water|air$|^$|lantern|campfire"
    r"|glass|calcite"
)


def base(state: str) -> str:
    """a block state's name, without its properties and NBT"""
    return state.partition("[")[0].partition("{")[0]


def short(state: str) -> str:
    return base(state).removeprefix("minecraft:")


def emission(state: str) -> int:
    """the block light a block gives"""
    n = short(state)
    if n in BRIGHT:
        return 0 if "lit=false" in state else BRIGHT[n]
    if n.endswith("candle") and "lit=true" in state:
        m = re.search(r"candles=(\d)", state)
        return 3 * int(m.group(1) if m else 1)
    if n in ("redstone_lamp", "furnace", "smoker", "blast_furnace"):
        return (15 if n == "redstone_lamp" else 13) if "lit=true" in state else 0
    if n.endswith("copper_bulb") and "lit=true" in state:
        return 15
    return 0


# ---------------------------------------------------------------- the dry build


def dry_world():
    """castle2's build without this stage and the weathering, against a
    fake client; castle's lantern posts are stood by reading the fake's
    blocks as they are when each is asked for (the fake's own block test
    says "air" to everything, which leaves every post out)"""
    import build_inner

    from mciwb.threads import get_client

    saved = build_inner.post

    def post(x: int, y: int, z: int) -> None:
        world = get_client().world  # type: ignore[attr-defined]
        p = C.V(x, y, z)
        column = [world.at((p.x, p.y + k, p.z)) for k in range(-1, 14)]
        if all(b == AIR for b in column[1:]) and column[0] not in ("", AIR, WATER):
            L.fill(p, p + Vec3(0, 2, 0), POST)
            L.set_block(p + Vec3(0, 3, 0), L.LANTERN)

    build_inner.post = post
    try:
        return Wz.dry_world(skip=("dressing", "weathering"))
    finally:
        build_inner.post = saved


class Scene:
    """the dry build's blocks (`weathering.Faces`, with its excluded volume
    and neighbour rule), read in castle's local coordinates"""

    def __init__(self, rec=None):
        rec = rec or dry_world()
        self.fs = fs = Wz.Faces(rec)
        self.raw = fs.raw
        self.shape = fs.raw.shape
        o = C.ORIGIN
        self.off = (int(o.x) - fs.lo[0], int(o.y) - fs.lo[1], int(o.z) - fs.lo[2])
        # the house fronts' rule: weathering's margin round every part of a
        # machine, but only "not beside" for plain storage (the houses are
        # full of chests, barrels and shelves, 3 blocks from every door)
        flat = fs.raw.ravel().tolist()
        uniq = sorted(set(flat))
        index = {u: n for n, u in enumerate(uniq)}
        ids = np.fromiter((index[u] for u in flat), np.int32, len(flat)).reshape(
            fs.raw.shape
        )
        storage = np.array([bool(STORAGE.search(base(u))) for u in uniq])[ids]
        self.soft = (
            Wz.grow(fs.parts & ~storage, Wz.MECHANISM_MARGIN)
            | Wz.grow(storage, 1)
            | fs.bank
        )
        # where an entity is summoned: nothing is put on or beside one
        self.entities: set[Cell] = set()
        for command in rec.commands:
            m = re.match(r"summon \S+ (\S+) (\S+) (\S+)", command)
            if m:
                x, y, z = (int(float(v) // 1) for v in m.groups())
                self.entities.add((x - int(o.x), y - int(o.y), z - int(o.z)))
        self.near = {
            (x + dx, y + dy, z + dz)
            for x, y, z in self.entities
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1, 2)
            for dz in (-1, 0, 1)
        }

    def idx(self, c: Cell) -> tuple[int, int, int] | None:
        i, j, k = c[0] + self.off[0], c[1] + self.off[1], c[2] + self.off[2]
        if 0 <= i < self.shape[0] and 0 <= j < self.shape[1] and 0 <= k < self.shape[2]:
            return i, j, k
        return None

    def local(self, i: int, j: int, k: int) -> Cell:
        return (i - self.off[0], j - self.off[1], k - self.off[2])

    def state(self, c: Cell) -> str:
        q = self.idx(c)
        return "" if q is None else self.raw[q]

    def excluded(self, c: Cell, soft: bool = False) -> bool:
        """is this cell out of bounds? In weathering's excluded volume
        (``soft``: by the house fronts' rule), or on or beside an entity"""
        q = self.idx(c)
        if q is None or c in self.near:
            return True
        return bool(self.soft[q] if soft else self.fs.excluded[q])

    def touched(self, c: Cell) -> bool:
        """weathering's neighbour rule: something that is not plain
        masonry, earth, air or water is beside this cell"""
        q = self.idx(c)
        return q is None or bool(self.fs.touched[q])


# ---------------------------------------------------------------- the light


def _lit(emit, clear, box=None, fixed=None):
    """flood the light from its sources: each step loses 1, and only clear
    cells carry it on. With ``fixed`` (a field) and a box (slices), only
    the inside of the box is worked out again, from the field at its edge"""
    edge = None
    if fixed is None:
        level = emit.copy()
    else:
        emit, clear = emit[box], clear[box]
        level = emit.copy()
        edge = np.ones(level.shape, bool)
        edge[tuple(slice(1, -1) for _ in range(3))] = False
        level[edge] = fixed[box][edge]
    for _ in range(15):
        best = np.zeros_like(level)
        for axis in range(3):
            for d in (1, -1):
                step = [d * (a == axis) for a in range(3)]
                best = np.maximum(best, Wz.shift(level, *step))
        new = np.maximum(level, np.where(clear, best - 1, 0).astype(np.int8))
        if edge is not None:
            new[edge] = level[edge]
        if (new == level).all():
            break
        level = new
    return level


class Light:
    """the block light over a set of blocks (an array of states)"""

    def __init__(self, raw: np.ndarray):
        flat = raw.ravel().tolist()
        uniq = sorted(set(flat))
        index = {u: n for n, u in enumerate(uniq)}
        ids = np.fromiter((index[u] for u in flat), np.int32, len(flat)).reshape(
            raw.shape
        )

        def table(func, kind):
            return np.array([func(u) for u in uniq], kind)[ids]

        self.emit = table(emission, np.int8)
        self.clear = table(lambda u: bool(CLEAR.search(short(u))), bool)
        self.passable = table(lambda u: bool(PASSABLE.search(short(u))), bool)
        self.level = _lit(self.emit, self.clear)

    def walkable(self) -> np.ndarray:
        """the cells someone can stand in: feet and head free, a block
        that is not clear (or a fence, a wall: something solid) under"""
        feet = self.passable
        head = Wz.shift(self.passable, 0, 1, 0)
        floor = ~Wz.shift(self.clear, 0, -1, 0)
        return feet & head & floor

    def change(self, q: tuple[int, int, int], state: str) -> None:
        """put a block in, and work the light out again round it"""
        n = short(state)
        self.emit[q] = emission(state)
        self.clear[q] = bool(CLEAR.search(n))
        self.passable[q] = bool(PASSABLE.search(n))

    def relight(self, q: tuple[int, int, int], reach: int = 16) -> tuple:
        """work the light out again within ``reach`` of a cell (a source
        15 strong changes nothing further off); returns the box"""
        lo = tuple(max(0, v - reach) for v in q)
        hi = tuple(
            min(n, v + reach + 1) for v, n in zip(q, self.level.shape, strict=True)
        )
        box = tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))
        self.level[box] = _lit(self.emit, self.clear, box, fixed=self.level)
        return box


# ---------------------------------------------------------------- the plan


@dataclass
class Plan:
    """what the stage does, in castle's local cells: ``swaps`` (cell ->
    (the dry build's block or None for any, the new one)), ``adds`` (cell
    -> (what the dry build has there: air or water; the new block; 0 if
    something else stands or hangs on it, else 1)), ``removes`` (castle's
    lantern posts taken away: cell -> its block), the fish, and what was
    counted on the way"""

    swaps: dict[Cell, tuple[str | None, str]] = field(default_factory=dict)
    adds: dict[Cell, tuple[str, str, int]] = field(default_factory=dict)
    removes: dict[Cell, str] = field(default_factory=dict)
    fish: list[tuple[str, tuple[float, float, float]]] = field(default_factory=list)
    # the water beside the reeds: lit, so it stays open, but it may have
    # frozen during the build, before the bank's lanterns stood
    thaw: list[Cell] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    fixtures: dict[Cell, str] = field(default_factory=dict)  # a light -> its kind
    trees: dict[tuple[int, int, int], str] = field(default_factory=dict)
    light: dict[str, object] = field(default_factory=dict)
    part: dict[Cell, str] = field(default_factory=dict)  # cell -> what it is part of

    def placed(self) -> set[str]:
        return {new for _, new in self.swaps.values()} | {
            new for _, new, _ in self.adds.values()
        }

    def summary(self) -> str:
        kinds: dict[str, int] = {}
        for kind in self.fixtures.values():
            kinds[kind] = kinds.get(kind, 0) + 1
        trees: dict[str, int] = {}
        for kind in self.trees.values():
            trees[kind] = trees.get(kind, 0) + 1
        return (
            f"{len(self.swaps)} ground blocks swapped, {len(self.adds)} blocks"
            f" added, {len(self.removes) // 4} of castle's posts taken away;"
            f" lights {kinds}; trees {trees}; {self.counts};"
            f" {len(self.fish)} fish; light {self.light}"
        )


def tree_cells(kind: str, rng: random.Random) -> dict[tuple[int, int, int], str]:
    """a tree of logs and persistent leaves, by offset from its foot"""
    wood, leaf = {
        "apple": ("oak", "oak"),
        "pear": ("oak", "flowering_azalea"),
        "oak": ("oak", "oak"),
        "birch": ("birch", "birch"),
        "spruce": ("spruce", "spruce"),
        "cherry": ("cherry", "cherry"),
    }[kind]
    log = f"minecraft:{wood}_log[axis=y]"
    leaves = f"minecraft:{leaf}_leaves[persistent=true]"
    if kind == "spruce":
        height = rng.randint(6, 8)
        layers = {}
        radius = 2
        for y in range(2, height):
            layers[y] = radius if (height - y) > 1 else 1
            radius = 1 if radius == 2 else 2
        layers[height] = 0
        layers[height + 1] = 0
    elif kind == "birch":
        height = rng.randint(5, 6)
        layers = {height - 2: 2, height - 1: 2, height: 1, height + 1: 0}
    elif kind == "oak":
        height = rng.randint(4, 5)
        layers = {height - 2: 2, height - 1: 3, height: 2, height + 1: 1}
    elif kind == "cherry":
        height = 4
        layers = {height - 1: 3, height: 3, height + 1: 2}
    else:
        height = rng.randint(3, 4)
        layers = {height - 1: 2, height: 2, height + 1: 1}
    cells: dict[tuple[int, int, int], str] = {}
    for y, r in layers.items():
        for dx in range(-r, r + 1):
            for dz in range(-r, r + 1):
                far = abs(dx) + abs(dz)
                if r and far == 2 * r and (r > 1 or rng.random() < 0.5):
                    # no square corners; a ragged edge
                    if r < 3 or rng.random() < 0.8:
                        continue
                if r >= 2 and far == 2 * r - 1 and rng.random() < 0.25:
                    continue
                cells[(dx, y, dz)] = leaves
    for y in range(height):
        cells[(0, y, 0)] = log
    return cells


class Dresser:
    """makes the plan, part by part, over a scene"""

    def __init__(self, scene: Scene | None = None):
        self.scene = scene or Scene()
        self.plan = Plan()
        self.now: dict[Cell, str] = {}  # the cells the plan has changed so far
        self.part = ""
        self.soft = False  # (set while a part works on the house fronts)
        self.fires: set[Cell] = set()  # the campfires the plan adds
        self.gone: set[Cell] = set()  # castle's lights the plan takes away
        self.reeds: list[list[Cell]] = []
        import village
        from castle_layout import footprints

        s = self.scene
        self.houses = C.village_houses(Vec3(0, 0, 0))
        self.house_cells: set[tuple[int, int]] = set()
        for h in self.houses.values():
            self.house_cells |= h.footprint
        self.buildings: set[tuple[int, int]] = set()
        for name, cells in footprints().items():
            if "path" not in name:
                self.buildings |= cells
        # where nothing solid may stand: in front of every door, where
        # visitors land, the archery range's line of fire, the pens
        self.clear: set[tuple[int, int]] = set()
        self.doors = self._doors()
        for (x, _y, z), (dx, dz) in self.doors.items():
            for k in range(1, 4):
                for side in (-1, 0, 1):
                    self.clear.add((x + dx * k - dz * side, z + dz * k + dx * side))
        for x, _y, z in C.TELEPORTS.values():
            self.clear |= L.rect(x - 1, z - 1, x + 1, z + 1)
        tx, _ty, tz = C.ARCHERY_TARGET
        self.clear |= L.rect(C.ARCHERY_LINE - 3, tz - 4, tx + 6, tz + 4)
        self.pens: set[tuple[int, int]] = set()
        for (x1, z1, x2, z2), _ in C.PENS.values():
            self.pens |= L.rect(x1 - 2, z1 - 2, x2 + 2, z2 + 2)
        x1, z1, x2, z2 = C.GARDEN
        self.pens |= L.rect(x1 - 1, z1 - 1, x2 + 1, z2 + 1)
        x1, z1, x2, z2 = C.MILL
        self.pens |= L.rect(x1 - 1, z1 - 1, x2 + 2, z2 + 1)
        self.square = L.rect(*C.SQUARE)
        self.lots = village.lot_cells()
        self.campfires = {
            s.local(int(i), int(j), int(k))
            for i, j, k in np.argwhere(np.vectorize(lambda u: "campfire" in u)(s.raw))
        }

    # ---- reading the scene, with what the plan has done so far
    def state(self, c: Cell) -> str:
        if c in self.now:
            return self.now[c]
        return AIR if c in self.gone else self.scene.state(c)

    def name(self, c: Cell) -> str:
        return base(self.state(c))

    def air(self, c: Cell) -> bool:
        return self.state(c) == AIR

    def dry(self, c: Cell) -> str:
        return base(self.scene.state(c))

    def ok(self, c: Cell) -> bool:
        """may the plan put something here?"""
        return not self.scene.excluded(c, self.soft) and c not in self.now

    # ---- writing the plan
    def swap(self, c: Cell, new: str, any_block: bool = False) -> bool:
        if not self.ok(c):
            return False
        self.plan.swaps[c] = (None if any_block else self.dry(c), new)
        self.now[c] = new
        self.plan.part[c] = self.part
        return True

    def add(self, c: Cell, state: str, support: bool = False) -> bool:
        if not self.ok(c):
            return False
        medium = self.dry(c)
        if medium not in (AIR, WATER):
            return False
        if medium == WATER and "waterlogged" not in state and "[" not in state:
            pass  # (a full block, or a plant of the water)
        self.plan.adds[c] = (medium, state, 0 if support else 1)
        self.now[c] = state
        self.plan.part[c] = self.part
        if "campfire" in state:
            self.fires.add(c)
        return True

    def count(self, what: str, n: int = 1) -> None:
        self.plan.counts[what] = self.plan.counts.get(what, 0) + n

    def rng(self, part: str) -> random.Random:
        self.part = part
        return random.Random(f"{SEED}:{part}")

    # ---- the lie of the land
    def lawn(self, x: int, z: int, y: int = 0, room: int = 3) -> bool:
        """open grass at a standing level, free above"""
        return (
            self.name((x, y - 1, z)) == GRASS
            and (x, y - 1, z) not in self.now
            and all(self.air((x, y + k, z)) for k in range(room))
            and self.ok((x, y, z))
        )

    def free_spot(self, x: int, z: int, y: int = 0, room: int = 3) -> bool:
        """a lawn cell where something solid may stand: not before a door,
        on a way, in a pen or under someone's feet"""
        return (
            self.lawn(x, z, y, room)
            and (y != 0 or ((x, z) not in self.clear and (x, z) not in self.pens))
            and (y != YU or (x, z) not in self.clear_upper)
        )

    def _doors(self) -> dict[Cell, tuple[int, int]]:
        """every outside door at the wards' levels: its lower cell -> the
        way out of it (the houses', and castle's buildings')"""
        s = self.scene
        found: dict[Cell, tuple[int, int]] = {}
        for h in self.houses.values():
            found[(int(h.door.x), int(h.door.y), int(h.door.z))] = STEPS[h.facing]
        lower = np.vectorize(lambda u: "_door[" in u and "half=lower" in u)(s.raw)
        for i, j, k in np.argwhere(lower):
            c = s.local(int(i), int(j), int(k))
            if c[1] not in (0, YU) or "iron" in s.state(c) or c in found:
                continue
            if (c[0], c[2]) in self.house_cells:
                continue  # (a house's inner door)
            for dx, dz in SIDES:
                outs = [s.idx((c[0] + dx * n, c[1], c[2] + dz * n)) for n in (1, 2, 3)]
                if (
                    all(q is not None and s.fs.air[q] for q in outs)
                    and any(s.fs.sky[q] for q in outs if q)
                    and base(s.state((c[0] - dx, c[1], c[2] - dz))) == AIR
                ):
                    found[c] = (dx, dz)
        self.clear_upper: set[tuple[int, int]] = set()
        for (x, y, z), (dx, dz) in found.items():
            if y == YU:
                for n in range(1, 4):
                    for side in (-1, 0, 1):
                        self.clear_upper.add(
                            (x + dx * n - dz * side, z + dz * n + dx * side)
                        )
        for x, y, z in C.TELEPORTS.values():
            if y == YU:
                self.clear_upper |= L.rect(x - 1, z - 1, x + 1, z + 1)
        return found

    # ================================================================ lights
    def fixture(self, c: Cell, kind: str) -> None:
        self.plan.fixtures[c] = kind

    def hang(self, c: Cell, kind: str, bracket: str) -> bool:
        """a lantern hanging in a cell: from the block over it, or from a
        bracket (a fence or a wall, which wants a wall beside it) put there"""
        up = (c[0], c[1] + 1, c[2])
        if not (self.air(c) and self.ok(c)):
            return False
        over = self.name(up)
        if over != AIR and not (
            over.endswith(("_log", "_planks", "bricks", "cobblestone", "_wood"))
        ):
            return False
        if over == AIR:
            beside = [self.name((up[0] + dx, up[1], up[2] + dz)) for dx, dz in SIDES]
            if not any(FULL.search(b) or b == L.BRICK for b in beside):
                return False
            if not self.add(up, bracket, support=True):
                return False
        self.add(c, LANTERN_DOWN)
        self.fixture(c, kind)
        return True

    def door_lights(self) -> None:
        """a hanging lantern by every house's door: under the jetty, or on
        a bracket; a lantern on a chain under some upper jetties"""
        rng = self.rng("door lights")
        self.soft = True
        for name, h in self.houses.items():
            door = (int(h.door.x), int(h.door.y), int(h.door.z))
            dx, dz = STEPS[h.facing]
            fence = f"minecraft:{h.wood}_fence"
            spots = [
                (door[0] + dx - dz * k, door[1] + 2, door[2] + dz + dx * k)
                for k in rng.sample((-1, 1), 2) + rng.sample((-2, 2), 2)
            ]
            for c in spots:
                if self.hang(c, "hanging lantern (door)", fence):
                    break
            # an upper jetty: a lantern on a chain out over the street
            if len(h.floors) >= 3 and rng.random() < 0.7:
                for k in rng.sample(range(-4, 5), 9):
                    for out in (2, 3, 1):
                        c = (
                            door[0] + dx * out - dz * k,
                            door[1] + 6,
                            door[2] + dz * out + dx * k,
                        )
                        up = (c[0], c[1] + 1, c[2])
                        low = (c[0], c[1] - 1, c[2])
                        if (
                            self.name(up).endswith(("_log", "_planks"))
                            and self.air(c)
                            and self.air(low)
                            and self.ok(c)
                            and self.ok(low)
                        ):
                            self.add(c, "minecraft:iron_chain[axis=y]", support=True)
                            self.add(low, LANTERN_DOWN)
                            self.fixture(low, "lantern on a chain (jetty)")
                            break
                    else:
                        continue
                    break
            del name
        self.soft = False

    def torch(self, c: Cell, kind: str) -> bool:
        """a wall torch on plain stone, if there is some behind the cell"""
        if not (self.air(c) and self.ok(c)):
            return False
        for facing, (dx, dz) in STEPS.items():
            wall = (c[0] - dx, c[1], c[2] - dz)
            if self.dry(wall) in (L.BRICK, L.COBBLE, L.DARK_BRICK, L.STONE):
                near = [
                    self.name((c[0] + a, c[1] + b, c[2] + d))
                    for a in (-1, 0, 1)
                    for b in (-1, 0, 1, 2)
                    for d in (-1, 0, 1)
                ]
                if any(FLAMMABLE.search(n) for n in near):
                    return False
                self.add(c, f"minecraft:wall_torch[facing={facing}]")
                self.fixture(c, kind)
                return True
        return False

    def torches(self) -> None:
        """torches on the stone by the towers' ground doors, the stone
        buildings' doors and the gates"""
        rng = self.rng("torches")
        for name, (cx, cz, r, _wall, doors) in C.TOWER_DOORS.items():
            for level, d, offset in doors:
                if level not in (0, YU):
                    continue
                dx, dz = int(d.x), int(d.z)
                sx, sz = -dz * offset, dx * offset
                both = "drum" in name or "junction" in name
                done = 0
                for side in rng.sample((-1, 1), 2):
                    for out in (r + 1, r + 2, r):
                        for k in (2, 1, 3):
                            c = (
                                cx + dx * out + sx - dz * side * k,
                                level + 2,
                                cz + dz * out + sz + dx * side * k,
                            )
                            if self.torch(c, "torch (tower door)"):
                                done += 1
                                break
                        else:
                            continue
                        break
                    if done and not both:
                        break
        # the stone buildings' doors (not the houses': timber)
        self.soft = True
        for (x, y, z), (dx, dz) in self.doors.items():
            if (x, z) in self.house_cells or (x - dx, z - dz) in self.house_cells:
                continue
            for side in rng.sample((-1, 1), 2):
                for k in (1, 2):
                    c = (x + dx - dz * side * k, y + 2, z + dz + dx * side * k)
                    if self.torch(c, "torch (door)"):
                        break
                else:
                    continue
                break
        self.soft = False
        # the gates: the main gate's inner face, the middle gate's both
        gz = GATEHOUSE[1] - 1
        for z, y in ((gz, 0), (UD, YU), (UD - 8, YU), (ZS + 1, 0)):
            for side in (-1, 1):
                for k in (3, 4, 5, 6, 2):
                    for h in (3, 2, 4):
                        if self.torch((XG + side * k, y + h, z), "torch (gate)"):
                            break
                    else:
                        continue
                    break

    def brazier(self, c: Cell, cradle: str, fire: str, kind: str) -> bool:
        """a campfire raised on a cradle, where nobody walks into it and
        nothing that burns is beside it"""
        x, y, z = c
        top = (x, y + 1, z)
        if not all(self.air(q) and self.ok(q) for q in (c, top, (x, y + 2, z))):
            return False
        if self.name((x, y - 1, z)) in (AIR, WATER, ""):
            return False
        near = [
            self.name((x + a, y + 1 + b, z + d))
            for a in (-1, 0, 1)
            for b in (-1, 0, 1)
            for d in (-1, 0, 1)
            if (a, b, d) != (0, -1, 0)
        ]
        if any(FLAMMABLE.search(n) for n in near):
            return False
        self.add(c, cradle, support=True)
        self.add(top, fire)
        self.fixture(top, kind)
        return True

    def braziers(self) -> None:
        self.rng("braziers")
        bars = "minecraft:iron_bars"
        post = L.BRICK_WALL
        # the wall towers under slate or tile (not the timber-roofed ones)
        for name, style in C.TOWER_STYLE.items():
            roofed = C.TOWER_LEVELS[name][3]
            if roofed or style.get("canopy") in (None, C.SHINGLE):
                continue
            cx, cz, r = C.TOWER_DOORS[name][:3]
            y = C.TOWER_LEVELS[name][2]
            spots = sorted(
                ((x, y, z) for x, z in L.disc(cx, cz, r - 2)),
                key=lambda q: (abs(q[0] - cx) + abs(q[2] - cz), q),
            )
            for c in spots:
                x, _y, z = c
                ring = [
                    (x + a, y, z + d)
                    for a in (-1, 0, 1)
                    for d in (-1, 0, 1)
                    if (a, d) != (0, 0)
                ]
                if all(
                    self.air(q) and self.name((q[0], y - 1, q[2])) not in (AIR, "")
                    for q in ring
                ) and self.brazier(c, post, CAMPFIRE, "brazier (tower)"):
                    break
        # on the bank either side of the bridge's end, in iron cradles
        # (clear of the bridge's timber and of castle's lantern there)
        z = ZS + MOAT_W + 2
        for side in (-1, 1):
            for k in (5, 6, 7):
                if self.brazier(
                    (XG + side * k, 0, z), bars, CAMPFIRE, "brazier (bridge)"
                ):
                    break
        # by the keep's great door
        for x in (XG - 5, XG + 5):
            for z in (KEEP[3] + 2, KEEP[3] + 3):
                if self.brazier((x, YU, z), post, CAMPFIRE, "brazier (keep)"):
                    break
        # soul fire by the chapel's door and the dungeon's hut
        dark = "minecraft:polished_blackstone_wall"
        cx1, _cz1, cx2, cz2 = C.CHAPEL
        mid = (cx1 + cx2) // 2
        for x in (mid - 3, mid + 3):
            for z in (cz2 + 2, cz2 + 3):
                if self.brazier((x, YU, z), dark, SOUL_FIRE, "soul brazier (chapel)"):
                    break
        hx1, hz1, hx2, _hz2 = C.DUNGEON_HUT
        for x in (hx1 - 1, hx2 + 1):
            for z in (hz1 - 1, hz1, hz1 + 1):
                if (x, z) not in self.clear and self.lawn(x, z):
                    if self.brazier((x, 0, z), dark, SOUL_FIRE, "soul brazier (hut)"):
                        break

    def candles(self) -> None:
        """candles on a sill (a trapdoor) outside an upper window, on some
        of the houses that have no window boxes"""
        rng = self.rng("candles")
        self.soft = True
        s = self.scene
        names = [n for n in self.houses if not C.LOOKS[n][4]]
        rng.shuffle(names)
        done = 0
        for name in names:
            h = self.houses[name]
            a, b = h.volume.start, h.volume.end
            spots = []
            for x in range(int(min(a.x, b.x)), int(max(a.x, b.x)) + 1):
                for z in range(int(min(a.z, b.z)), int(max(a.z, b.z)) + 1):
                    if not all(
                        s.state((x, y, z)).startswith("minecraft:glass_pane")
                        for y in (5, 6)
                    ):
                        continue
                    for dx, dz in SIDES:
                        c, sill = (x + dx, 5, z + dz), (x + dx, 4, z + dz)
                        q = s.idx(c)
                        if (
                            q
                            and s.fs.open[q]
                            and all(self.air(v) and self.ok(v) for v in (c, sill))
                            and self.air((x - dx, 5, z - dz))
                        ):
                            spots.append((c, sill))
            if spots and done < 10:
                c, sill = rng.choice(sorted(spots))
                self.add(
                    sill,
                    f"minecraft:{h.wood}_trapdoor[half=top,open=false]",
                    support=True,
                )
                self.add(c, f"minecraft:candle[candles={rng.randint(1, 3)},lit=true]")
                self.fixture(c, "candle (window)")
                done += 1
        self.soft = False

    # ================================================================ planting
    def tree(self, x: int, z: int, kind: str, rng: random.Random, y: int = 0) -> bool:
        """a tree on a lawn, its crown in free air, clear of ways, doors,
        buildings, fires and castle's posts"""
        cells = tree_cells(kind, rng)
        r = max(max(abs(dx), abs(dz)) for dx, _dy, dz in cells)
        if not self.free_spot(x, z, y, room=4):
            return False
        for a in range(-r - 1, r + 2):
            for d in range(-r - 1, r + 2):
                q = (x + a, z + d)
                if y == 0 and (
                    q in self.clear
                    or q in self.pens
                    or q in self.square
                    or q in self.house_cells
                    or q in self.buildings
                ):
                    return False
                if y == YU and q in self.clear_upper:
                    return False
                if abs(a) <= r and abs(d) <= r:
                    floor = self.name((q[0], y - 1, q[1]))
                    if floor not in (GRASS, COARSE, ROOTED):
                        return False
                    if self.name((q[0], y, q[1])) == POST:
                        return False
        for (dx, dy, dz), _block in cells.items():
            c = (x + dx, y + dy, z + dz)
            if not (self.air(c) and self.ok(c)):
                return False
            for fx, fy, fz in self.fires | self.campfires:
                if abs(fx - c[0]) <= 3 and abs(fz - c[2]) <= 3 and abs(fy - c[1]) <= 4:
                    return False
        for (dx, dy, dz), block in sorted(
            cells.items(), key=lambda kv: "leaves" in kv[1]
        ):
            self.add((x + dx, y + dy, z + dz), block, support="_log" in block)
        self.plan.trees[(x, y, z)] = kind
        return True

    def tree_near(self, x, z, kind, rng, y=0, reach=3) -> bool:
        spots = sorted(
            (
                (x + a, z + d)
                for a in range(-reach, reach + 1)
                for d in range(-reach, reach + 1)
            ),
            key=lambda q: (abs(q[0] - x) + abs(q[1] - z), q),
        )
        return any(self.tree(a, d, kind, rng, y) for a, d in spots)

    def trees(self) -> None:
        rng = self.rng("orchard")
        # the orchard, north-east of the grand stair: rows of fruit trees
        for z in (74, 82, 90):
            for x in range(74, 112, 7):
                kind = rng.choice(
                    ("apple", "apple", "pear", "apple", "pear", "apple", "cherry")
                )
                self.tree_near(
                    x + rng.randint(-1, 1), z + rng.randint(-1, 1), kind, rng, reach=1
                )
        rng = self.rng("trees")
        for x, z, kind in (
            (30, 92, "birch"),
            (44, 96, "oak"),
            (50, 90, "birch"),
            (40, 112, "oak"),
            (29, 114, "spruce"),
            (73, 112, "birch"),
            (85, 113, "oak"),
            (8, 146, "birch"),
            (8, 161, "spruce"),
            (109, 131, "birch"),
            (113, 172, "oak"),
            (66, 209, "spruce"),
            (86, 210, "birch"),
            (6, 186, "oak"),
            (114, 186, "spruce"),
            (30, 72, "spruce"),
            (46, 70, "birch"),
            (58, 141, "oak"),
            (90, 148, "birch"),
            (29, 148, "birch"),
            (60, 200, "oak"),
            (108, 128, "spruce"),
        ):
            self.tree_near(x, z, kind, rng)
        for x, z, kind in (
            (92, 50, "cherry"),
            (88, 57, "birch"),
            (110, 58, "oak"),
            (50, 6, "spruce"),
            (72, 6, "spruce"),
            (34, 8, "birch"),
            (70, 52, "cherry"),
            (46, 54, "birch"),
        ):
            self.tree_near(x, z, kind, rng, y=YU)

    def hedge(self, cells, y: int, rng: random.Random, leaf="oak") -> int:
        n = 0
        for x, z in cells:
            if self.free_spot(x, z, y, room=2) and not self.near_fire((x, y, z)):
                self.add((x, y, z), f"minecraft:{leaf}_leaves[persistent=true]")
                n += 1
                if rng.random() < 0.12:
                    self.add(
                        (x, y + 1, z),
                        "minecraft:flowering_azalea_leaves[persistent=true]",
                    )
        self.count("hedge blocks", n)
        return n

    def near_fire(self, c: Cell, reach: int = 3) -> bool:
        return any(
            abs(fx - c[0]) <= reach and abs(fz - c[2]) <= reach and abs(fy - c[1]) <= 4
            for fx, fy, fz in self.fires | self.campfires
        )

    def plant(self, x: int, y: int, z: int, what: str) -> bool:
        """a plant on earth (two cells for a tall one)"""
        soil = self.name((x, y - 1, z))
        if soil not in (GRASS, COARSE, ROOTED, PODZOL, MUD, "minecraft:moss_block"):
            return False
        c = (x, y, z)
        up = (x, y + 1, z)
        if not (self.air(c) and self.ok(c)):
            return False
        if what in ("lilac", "peony", "large_fern"):
            if not (self.air(up) and self.ok(up)):
                return False
            self.add(c, f"minecraft:{what}[half=lower]", support=True)
            self.add(up, f"minecraft:{what}[half=upper]")
        else:
            self.add(c, f"minecraft:{what}")
        self.count("plants")
        return True

    def hedges_and_beds(self) -> None:
        rng = self.rng("hedges")
        # the orchard's hedge, west and south, with gaps to walk through
        self.hedge([(70, z) for z in range(69, 93) if z not in (79, 80, 81)], 0, rng)
        self.hedge([(x, 93) for x in range(71, 97) if x not in (84, 85)], 0, rng)
        # the way from the middle gate to the keep: hedges and beds
        for x, bed in ((XG - 5, XG - 4), (XG + 5, XG + 4)):
            self.hedge([(x, z) for z in range(47, 60)], YU, rng, "azalea")
            for z in range(47, 60):
                if rng.random() < 0.7 and self.lawn(bed, z, YU):
                    self.plant(
                        bed,
                        YU,
                        z,
                        rng.choice(("peony", "lilac", "poppy", "cornflower", "allium")),
                    )
        # beds along the grand stair's flanks
        rng = self.rng("beds")
        for x in (55, 54, 67, 68):
            for z in range(UD + 3, UD + 40):
                if (x, z) in self.clear or not self.lawn(x, z):
                    continue
                r = rng.random()
                if r < (0.55 if x in (55, 67) else 0.25):
                    self.plant(
                        x,
                        0,
                        z,
                        rng.choice(
                            (
                                "fern",
                                "fern",
                                "peony",
                                "lilac",
                                "poppy",
                                "dandelion",
                                "large_fern",
                                "bush",
                            )
                        ),
                    )
        # by the houses' doors: a few flowers along the wall
        self.soft = True
        for name, h in self.houses.items():
            if rng.random() < 0.3:
                continue
            door = (int(h.door.x), int(h.door.y), int(h.door.z))
            dx, dz = STEPS[h.facing]
            kinds = rng.sample(
                ("poppy", "cornflower", "dandelion", "fern", "lilac", "peony", "bush"),
                2,
            )
            for k in (-4, -3, -2, 2, 3, 4):
                x, z = door[0] + dx - dz * k, door[2] + dz + dx * k
                if rng.random() < 0.6 and self.lawn(x, z) and (x, z) not in self.clear:
                    self.plant(x, 0, z, rng.choice(kinds))
            del name
        self.soft = False

    def herb_garden(self) -> None:
        """a herb garden south of the chapel's east end: beds of herbs between trodden
        rows, in a kerb of mossy stones"""
        rng = self.rng("herb garden")
        cx1, _cz1, cx2, cz2 = C.CHAPEL
        mid = (cx1 + cx2) // 2
        x1, x2, z1, z2 = mid + 3, mid + 11, cz2 + 4, cz2 + 10
        y = YU
        box = [(x, z) for x in range(x1, x2 + 1) for z in range(z1, z2 + 1)]
        if not all(
            self.lawn(x, z, y) and (x, z) not in self.clear_upper for x, z in box
        ):
            return
        herbs = (
            "fern",
            "allium",
            "azure_bluet",
            "oxeye_daisy",
            "lily_of_the_valley",
            "short_grass",
            "cornflower",
            "dandelion",
            "poppy",
        )
        for x, z in box:
            edge = x in (x1, x2) or z in (z1, z2)
            c = (x, y - 1, z)
            if edge:
                if (x, z) in ((x1 + 4, z1), (x1 + 4, z2)):
                    self.swap(c, COARSE)  # the ways in
                else:
                    self.swap(c, rng.choice((L.MOSSY_COBBLE, L.MOSSY_COBBLE, L.COBBLE)))
            elif (z - z1) % 2 == 0 or x == x1 + 4:
                self.swap(c, COARSE)
            else:
                self.swap(c, rng.choice((ROOTED, PODZOL)))
        for z in range(z1 + 1, z2, 2):
            for half in (range(x1 + 1, x1 + 4), range(x1 + 5, x2)):
                herb = rng.choice(herbs)
                for x in half:
                    if rng.random() < 0.85:
                        self.plant(x, y, z, herb)
        # a low hedge on the weather side, and stepping stones from the door
        self.hedge(
            [(x, z1 - 1) for x in range(x1, x2 + 1) if x != x1 + 4], y, rng, "azalea"
        )
        self.count("herb garden")

    # ================================================================ ground
    def ground_ok(self, x: int, y: int, z: int, was: tuple[str, ...]) -> bool:
        """may this top block of the ground be swapped? Open air over it,
        nothing but full blocks, earth or air round it, not in a pen, the
        allotments or the square's border"""
        c = (x, y, z)
        if self.dry(c) not in was or c in self.now:
            return False
        if self.scene.state((x, y + 1, z)) != AIR or (x, y + 1, z) in self.now:
            return False
        q = self.scene.idx(c)
        if q is None or (self.scene.soft if self.soft else self.scene.fs.excluded)[q]:
            return False
        if y == -1 and ((x, z) in self.pens_floor or (x, z) in self.border):
            return False
        for dx, dz in SIDES:
            n = self.dry((x + dx, y, z + dz))
            if n not in Wz.INERT and not FULL.search(n):
                return False
        below = self.dry((x, y - 1, z))
        return below in Wz.INERT or bool(FULL.search(below))

    def patch(self, seed, size, ok, rng) -> list[tuple[int, int]]:
        """grow a patch over the cells that are ``ok`` from a seed"""
        cells = [seed]
        inside = {seed}
        while len(cells) < size:
            options = sorted(
                {
                    (x + dx, z + dz)
                    for x, z in cells
                    for dx, dz in SIDES
                    if (x + dx, z + dz) not in inside and ok(x + dx, z + dz)
                }
            )
            if not options:
                break
            q = rng.choice(options)
            cells.append(q)
            inside.add(q)
        return cells

    def ground(self) -> None:
        self.pens_floor: set[tuple[int, int]] = set()
        for (x1, z1, x2, z2), _ in C.PENS.values():
            self.pens_floor |= L.rect(x1 - 1, z1 - 1, x2 + 1, z2 + 1)
        x1, z1, x2, z2 = C.GARDEN
        self.pens_floor |= L.rect(x1 - 1, z1 - 1, x2 + 1, z2 + 1)
        x1, z1, x2, z2 = C.SQUARE
        self.border = L.rect(x1, z1, x2, z2) - L.rect(x1 + 1, z1 + 1, x2 - 1, z2 - 1)
        s = self.scene
        # ---- the lanes and paths: worn patches
        rng = self.rng("lanes")
        paths = sorted(
            (c[0], c[2])
            for i, j, k in np.argwhere(np.vectorize(lambda u: u == PATH)(s.raw))
            for c in [s.local(int(i), int(j), int(k))]
            if c[1] == -1 and 0 < c[0] < W - 1 and UD < c[2] < ZS
        )

        def path_ok(x, z):
            return self.ground_ok(x, -1, z, (PATH,))

        n = 0
        for x, z in paths:
            r = rng.random()
            if r > 0.035 or not path_ok(x, z):
                continue
            block = rng.choice(
                (
                    L.COBBLE,
                    L.COBBLE,
                    L.COBBLE,
                    L.MOSSY_COBBLE,
                    COARSE,
                    COARSE,
                    ROOTED,
                    ANDESITE,
                )
            )
            for q in self.patch((x, z), rng.randint(3, 9), path_ok, rng):
                self.swap((q[0], -1, q[1]), block)
            n += 1
        self.count("lane patches", n)
        # ---- trodden earth: before the doors, round the well, on the pen
        # lane, inside the gate
        rng = self.rng("trodden")
        self.soft = True

        def grass_ok(x, z, y=-1):
            return self.ground_ok(x, y, z, (GRASS,))

        n = 0
        spots = [
            ((x + dx, z + dz), y - 1, 3, 6)
            for (x, y, z), (dx, dz) in sorted(self.doors.items())
        ]
        wx, wz = C.WELL
        spots += [
            ((wx + a, wz + d), -1, 5, 9)
            for a, d in ((-3, -2), (3, 2), (-2, 3), (2, -3))
        ]
        px1, pz1, px2, _pz2 = C.PEN_LANE
        spots += [((x, pz1 - 1), -1, 4, 8) for x in range(px1 + 4, px2, 9)]
        spots += [
            ((XG + a, GATEHOUSE[1] - d), -1, 5, 10)
            for a, d in ((-4, 2), (4, 3), (-6, 5), (5, 6))
        ]
        for (x, z), y, lo, hi in spots:
            seeds = [(x + a, z + d) for a in (0, 1, -1) for d in (0, 1, -1)]
            seed = next((q for q in seeds if grass_ok(q[0], q[1], y)), None)
            if seed is None:
                continue
            block = rng.choice((COARSE, COARSE, COARSE, ROOTED, L.COBBLE))
            for q in self.patch(
                seed, rng.randint(lo, hi), lambda a, d, y=y: grass_ok(a, d, y), rng
            ):
                self.swap((q[0], y, q[1]), block if rng.random() < 0.8 else COARSE)
            n += 1
        self.count("trodden patches", n)
        # ---- stepping stones from the houses' doors to the nearest lane
        rng = self.rng("stepping stones")
        n = 0
        for (x, y, z), (dx, dz) in sorted(self.doors.items()):
            if y != 0:
                continue
            run = []
            for k in range(1, 12):
                q = (x + dx * k, z + dz * k)
                if (
                    self.dry((q[0], -1, q[1])) != GRASS
                    and (q[0], -1, q[1]) not in self.now
                ):
                    break
                run.append(q)
            else:
                continue
            if len(run) < 3:
                continue
            stone = rng.choice((L.COBBLE, ANDESITE, L.STONE, L.MOSSY_COBBLE))
            for q in run[1::2]:
                c = (q[0], -1, q[1])
                if c in self.now:
                    old, _new = self.plan.swaps[c]
                    self.plan.swaps[c] = (old, stone)
                    self.now[c] = stone
                    n += 1
                elif grass_ok(*q):
                    self.swap(c, stone)
                    n += 1
        self.count("stepping stones", n)
        self.soft = False
        # ---- kerbs: short runs of stone along the lanes' edges
        rng = self.rng("kerbs")
        n = 0
        for name, (x1, z1, x2, z2) in sorted(C.LANES.items()):
            along_x = x2 - x1 > z2 - z1
            for edge in (z1 - 1, z2 + 1) if along_x else (x1 - 1, x2 + 1):
                k = (x1 if along_x else z1) + rng.randint(0, 6)
                end = x2 if along_x else z2
                while k < end:
                    length = rng.randint(3, 7)
                    stone = rng.choice((ANDESITE, L.COBBLE, L.STONE))
                    for a in range(k, min(end, k + length)):
                        q = (a, edge) if along_x else (edge, a)
                        if grass_ok(*q):
                            self.swap((q[0], -1, q[1]), stone)
                            n += 1
                    k += length + rng.randint(6, 16)
            del name
        self.count("kerb stones", n)
        # ---- the square: its cobbles worn into patches (castle2 lays
        # mossy cobbles on a 4-block grid: those go back to cobbles first)
        rng = self.rng("square")
        x1, z1, x2, z2 = C.SQUARE
        inner = sorted(L.rect(x1 + 1, z1 + 1, x2 - 1, z2 - 1))
        cobbles = (L.COBBLE, L.MOSSY_COBBLE)

        def square_ok(x, z):
            return x1 < x < x2 and z1 < z < z2 and self.ground_ok(x, -1, z, cobbles)

        n = 0
        for x, z in inner:
            r = rng.random()
            if r > 0.03 or not square_ok(x, z):
                continue
            block = rng.choice(
                (L.MOSSY_COBBLE, L.MOSSY_COBBLE, ANDESITE, ANDESITE, L.STONE, COARSE)
            )
            for q in self.patch((x, z), rng.randint(3, 8), square_ok, rng):
                self.swap((q[0], -1, q[1]), block)
            n += 1
        for x, z in inner:
            if self.dry((x, -1, z)) == L.MOSSY_COBBLE and square_ok(x, z):
                self.swap((x, -1, z), L.COBBLE)
        self.count("square patches", n)

    # ================================================================ the moat
    def moat(self) -> None:
        import build_outer

        s = self.scene
        bed = MOAT_FLOOR
        top = -2  # the water's top block
        moat = sorted(build_outer.MOAT)

        def wet(x, z):
            """a whole column of water over the gravel"""
            return self.dry((x, bed, z)) == GRAVEL and all(
                self.dry((x, y, z)) == WATER and (x, y, z) not in self.now
                for y in range(bed + 1, top + 1)
            )

        # ---- the bed, in patches
        rng = self.rng("moat bed")

        def bed_ok(x, z):
            c = (x, bed, z)
            q = s.idx(c)
            return (
                (x, z) in build_outer.MOAT
                and c not in self.now
                and q is not None
                and not s.fs.excluded[q]
                and wet(x, z)
            )

        n = 0
        for x, z in moat:
            r = rng.random()
            if r > 0.03 or not bed_ok(x, z):
                continue
            block = rng.choice(
                (MUD, MUD, MUD, CLAY, CLAY, L.MOSSY_COBBLE, COARSE, L.COBBLE, L.STONE)
            )
            for q in self.patch((x, z), rng.randint(5, 16), bed_ok, rng):
                self.swap((q[0], bed, q[1]), block)
            n += 1
        self.count("moat bed patches", n)
        # ---- the jetty and its boat, west of the bridge on the far bank
        self.rng("jetty")
        zb = ZS + MOAT_W + 2  # the bank's row
        jx = XG - 14
        deck = "minecraft:spruce_slab[type=bottom,waterlogged=false]"
        pile = "minecraft:spruce_fence[waterlogged=true]"
        dry_pile = "minecraft:spruce_fence[waterlogged=false]"
        if all(
            wet(x, z) for x in range(jx - 4, jx + 2) for z in (zb - 1, zb - 2, zb - 3)
        ):
            for x in (jx, jx + 1):
                for z in (zb - 1, zb - 2):
                    self.add((x, -1, z), deck, support=True)
            for x in (jx, jx + 1):
                for y in range(bed + 1, top + 1):
                    self.add((x, y, zb - 2), pile, support=True)
            # a mooring post with a lantern at the jetty's corner
            self.plan.adds[(jx, -1, zb - 2)] = (AIR, dry_pile, 0)
            self.now[(jx, -1, zb - 2)] = dry_pile
            self.add((jx, 0, zb - 2), dry_pile, support=True)
            self.add((jx, 1, zb - 2), LANTERN_UP)
            self.fixture((jx, 1, zb - 2), "lantern (jetty)")
            # the boat, moored alongside: stem, thwart and stern
            hull = "minecraft:dark_oak"
            self.add(
                (jx - 3, -1, zb - 2),
                f"{hull}_stairs[facing=west,half=bottom,waterlogged=false]",
            )
            self.add(
                (jx - 2, -1, zb - 2), f"{hull}_slab[type=bottom,waterlogged=false]"
            )
            self.add(
                (jx - 1, -1, zb - 2),
                f"{hull}_stairs[facing=east,half=bottom,waterlogged=false]",
            )
            self.count("jetty and boat")
        # ---- a culvert's grille in the bailey's bank, on the west side
        self.rng("culvert")
        gz = (UD + ZS) // 2 + 9
        grille = "minecraft:iron_bars[waterlogged=true]"
        cells = [(-1, y, z) for z in (gz, gz + 1) for y in (top, top - 1)]
        if all(
            self.dry(c) == L.STONE and not s.excluded(c) and not s.touched(c)
            for c in cells
        ):
            for c in cells:
                self.swap(c, grille, any_block=True)
            self.count("culvert grille")
        # ---- sunken timbers: an old boat's ribs on the bed
        rng = self.rng("sunken")
        n = 0
        for _ in range(40):
            x, z = rng.choice(moat)
            if n >= 3 or not all(wet(x + a, z + d) for a in range(3) for d in range(2)):
                continue
            if any(
                s.excluded((x + a, bed + 1, z + d)) for a in range(3) for d in range(2)
            ):
                continue
            wood = "minecraft:dark_oak"
            self.add(
                (x, bed + 1, z),
                f"{wood}_stairs[facing=west,half=bottom,waterlogged=true]",
            )
            self.add((x + 1, bed + 1, z), f"{wood}_slab[type=bottom,waterlogged=true]")
            self.add(
                (x + 2, bed + 1, z),
                f"{wood}_trapdoor[half=bottom,open=false,waterlogged=true]",
            )
            self.add((x + 1, bed + 1, z + 1), f"{wood}_fence[waterlogged=true]")
            n += 1
        self.count("sunken timbers", n)
        # ---- reeds on shoals by the bank's lanterns (where the light
        # keeps the water open), and lily pads
        rng = self.rng("reeds")
        lanterns = sorted(
            (x, z)
            for x, z in build_outer.BANK
            if self.name((x, 0, z)) == L.LANTERN and abs(x - XG) > 12
        )
        n = 0
        for x, z in lanterns:
            if rng.random() > 0.3:
                continue
            # the moat's cell beside the bank here, and the way along it
            for dx, dz in SIDES:
                if (x + dx, z + dz) in build_outer.MOAT:
                    break
            else:
                continue
            ax, az = -dz, dx
            cells = [(x + dx + ax * k, z + dz + az * k) for k in (-1, 0, 1)]
            if not all(wet(*q) and wet(q[0] + dx, q[1] + dz) for q in cells):
                continue
            if any(s.excluded((q[0], y, q[1])) for q in cells for y in range(bed, 2)):
                continue
            for qx, qz in cells:
                for y in range(bed + 1, top + 1):
                    self.swap((qx, y, qz), MUD, any_block=False)
                for y in range(-1, 2):  # (3 high: as tall as it grows)
                    self.add((qx, y, qz), "minecraft:sugar_cane", support=True)
            self.reeds.append([(q[0], top, q[1]) for q in cells])
            self.plan.thaw += [(q[0] + dx, top, q[1] + dz) for q in cells]
            n += 1
        self.count("reed beds", n)
        rng = self.rng("lily pads")

        def pad_ok(a, d):
            return (
                wet(a, d)
                and self.air((a, top + 1, d))
                and self.ok((a, top + 1, d))
                and self.air((a, top + 2, d))
                and abs(a - XG) > 5
            )

        n = 0
        for x, z in moat:
            r = rng.random()
            if r > 0.008 or not wet(x, z):
                continue
            for q in self.patch((x, z), rng.randint(2, 6), pad_ok, rng):
                if pad_ok(*q) and rng.random() < 0.75:
                    self.add((q[0], top + 1, q[1]), "minecraft:lily_pad")
                    n += 1
        self.count("lily pads", n)
        # ---- seagrass on the bed (no kelp: a stalk placed block by block
        # turns its lower blocks into heads of any age, which grow)
        rng = self.rng("seagrass")
        n = 0
        for x, z in moat:
            r = rng.random()
            if r > 0.02 or not wet(x, z):
                continue
            for qx, qz in self.patch((x, z), rng.randint(3, 10), wet, rng):
                c = (qx, bed + 1, qz)
                # (mud is 14/16 high: nothing roots on it)
                if (
                    not self.ok(c)
                    or self.dry(c) != WATER
                    or self.name((qx, bed, qz)) == MUD
                ):
                    continue
                r = rng.random()
                if r < 0.8:
                    self.add(c, "minecraft:seagrass")
                    n += 1
        self.count("seagrass", n)
        # ---- the banks: earth in the kerb, with ferns and bushes
        rng = self.rng("banks")
        kerb = sorted(build_outer.BANK)
        berm = sorted(
            (x, z)
            for x, z in build_outer.BAILEY
            if (x in (-1, W) or z == ZS + 1) and z >= UD + 8 and abs(x - XG) > 8
        )
        n = 0
        for cells, plain in ((kerb, L.BRICK), (berm, L.STONE)):

            def bank_ok(x, z, plain=plain):
                c = (x, -1, z)
                return (
                    self.dry(c) == plain
                    and c not in self.now
                    and self.scene.state((x, 0, z)) == AIR
                    and (x, 0, z) not in self.now
                    and not s.excluded(c)
                    and not s.touched(c)
                    and abs(x - XG) > 8
                )

            for x, z in cells:
                r = rng.random()
                if r > 0.05 or not bank_ok(x, z):
                    continue
                soil = rng.choice(
                    (GRASS, GRASS, COARSE, ROOTED, "minecraft:moss_block")
                )
                for qx, qz in self.patch((x, z), rng.randint(2, 6), bank_ok, rng):
                    self.swap((qx, -1, qz), soil)
                    if rng.random() < 0.7:
                        self.plant(
                            qx,
                            0,
                            qz,
                            rng.choice(
                                ("fern", "fern", "large_fern", "bush", "short_grass")
                            ),
                        )
                n += 1
        self.count("bank patches", n)
        # ---- the fish
        rng = self.rng("fish")
        open_water = [
            q for q in moat if wet(*q) and not s.excluded((q[0], bed + 2, q[1]))
        ]
        for kind, count in FISH.items():
            for x, z in rng.sample(open_water, count):
                self.plan.fish.append((kind, (x + 0.5, bed + 2.5, z + 0.5)))

    # ================================================================ the ditch
    def ditch(self) -> None:
        import build_outer

        s = self.scene
        y = DITCH_FLOOR
        ditch = sorted(build_outer.DITCH)

        def floor_ok(x, z):
            c = (x, y, z)
            q = s.idx(c)
            return (
                (x, z) in build_outer.DITCH
                and self.dry(c) == COARSE
                and c not in self.now
                and self.scene.state((x, y + 1, z)) == AIR
                and (x, y + 1, z) not in self.now
                and q is not None
                and not s.fs.excluded[q]
            )

        # ---- a puddle in the north-west corner, in a rim of mud
        rng = self.rng("puddle")
        seed = (-MOAT_W + 1, -MOAT_W + 2)

        def inner(a, d):
            return floor_ok(a, d) and all(
                (a + dx, d + dz) in build_outer.DITCH for dx, dz in SIDES
            )

        pool = self.patch(seed, 9, inner, rng) if inner(*seed) else []
        for x, z in pool:
            self.swap((x, y, z), "minecraft:water[level=0]")
        for x, z in pool:
            for dx, dz in SIDES:
                if floor_ok(x + dx, z + dz):
                    self.swap((x + dx, y, z + dz), MUD)
        self.pool = [(x, y, z) for x, z in pool]
        self.count("puddle cells", len(pool))
        # ---- the floor, in patches
        rng = self.rng("ditch floor")
        n = 0
        for x, z in ditch:
            r = rng.random()
            if r > 0.03 or not floor_ok(x, z):
                continue
            block = rng.choice(
                (ROOTED, ROOTED, MUD, PODZOL, PODZOL, L.MOSSY_COBBLE, L.COBBLE)
            )
            for q in self.patch((x, z), rng.randint(4, 12), floor_ok, rng):
                self.swap((q[0], y, q[1]), block)
            n += 1
        self.count("ditch patches", n)

        def stand_ok(x, z):
            c = (x, y + 1, z)
            return (
                (x, z) in build_outer.DITCH
                and self.air(c)
                and self.ok(c)
                and self.name((x, y, z)) in (COARSE, ROOTED, PODZOL, MUD)
                and not any(
                    self.name((x + a, y + 1, z + d)) == L.LANTERN
                    for a in (-1, 0, 1)
                    for d in (-1, 0, 1)
                )
            )

        # ---- brambles and dead bushes
        rng = self.rng("brambles")
        n = 0
        for x, z in ditch:
            r = rng.random()
            if r > 0.022 or not stand_ok(x, z):
                continue
            for qx, qz in self.patch((x, z), rng.randint(2, 7), stand_ok, rng):
                if rng.random() < 0.8:
                    self.add(
                        (qx, y + 1, qz),
                        f"minecraft:sweet_berry_bush[age={rng.choice((1, 2, 2, 3))}]",
                    )
                    n += 1
        self.count("brambles", n)
        n = 0
        for x, z in ditch:
            if rng.random() < 0.02 and stand_ok(x, z):
                self.add(
                    (x, y + 1, z), rng.choice(("minecraft:dead_bush", "minecraft:fern"))
                )
                n += 1
        self.count("dead bushes and ferns", n)
        # ---- stakes: rows of fence posts across the ditch
        rng = self.rng("stakes")
        n = 0
        for x, z in ditch:
            if rng.random() > 0.006 or not stand_ok(x, z):
                continue
            along = rng.choice(SIDES)
            for k in range(rng.randint(3, 5)):
                q = (x + along[0] * k, z + along[1] * k)
                if stand_ok(*q):
                    for h in range(rng.choice((1, 2, 2))):
                        self.add(
                            (q[0], y + 1 + h, q[1]),
                            "minecraft:spruce_fence",
                            support=True,
                        )
                    n += 1
        self.count("stakes", n)
        # ---- rubble at the foot of the upper ward's wall
        rng = self.rng("rubble")
        foot = [
            (x, z)
            for x, z in ditch
            if any((x + dx, z + dz) in build_outer.UPPER for dx, dz in SIDES)
        ]
        n = 0
        for x, z in foot:
            if rng.random() > 0.035 or not stand_ok(x, z):
                continue
            for qx, qz in self.patch((x, z), rng.randint(1, 4), stand_ok, rng):
                self.add(
                    (qx, y + 1, qz),
                    rng.choice(
                        (
                            L.COBBLE,
                            L.MOSSY_COBBLE,
                            "minecraft:cobblestone_slab[type=bottom]",
                            "minecraft:mossy_cobblestone_slab[type=bottom]",
                            "minecraft:stone_brick_slab[type=bottom]",
                            f"{L.BRICK_STAIRS}[facing={rng.choice(sorted(STEPS))},half=bottom]",
                        )
                    ),
                )
                n += 1
        self.count("rubble", n)

    # ================================================================ posts
    def lit_before(self) -> None:
        """the light before the dressing, and the cells it must keep lit:
        where someone can stand out of doors inside the walls"""
        s = self.scene
        self.before = Light(s.raw)
        inside = np.zeros(s.shape, bool)
        a, b = s.idx((0, -1, 0)), s.idx((W - 1, 0, ZS))
        assert a and b
        inside[a[0] : b[0] + 1, a[1] :, a[2] : b[2] + 1] = True
        self.outdoors = s.fs.open & inside
        self.watch = self.before.walkable() & self.outdoors

    def after_blocks(self) -> np.ndarray:
        raw = self.scene.raw.copy()
        for c in self.plan.removes:
            raw[self.scene.idx(c)] = AIR
        for c, (_old, new) in self.plan.swaps.items():
            raw[self.scene.idx(c)] = new
        for c, (_medium, new, _phase) in self.plan.adds.items():
            raw[self.scene.idx(c)] = new
        return raw

    def worse(self, box=None, safe: int = DARK) -> np.ndarray:
        """the watched cells that the plan leaves darker than they may be:
        under ``safe`` where they had that much before"""
        box = box or (slice(None),) * 3
        before, after = self.before.level[box], self.after.level[box]
        feet = self.after.passable[box]
        head = Wz.shift(self.after.passable, 0, 1, 0)[box]
        return self.watch[box] & feet & head & (after < np.minimum(before, safe))

    def posts(self) -> None:
        """castle's lantern posts: each is taken away if the light allows
        it, or else moved off the grid and made one of four kinds"""
        rng = self.rng("posts")
        s = self.scene
        posts = []
        lantern = np.vectorize(lambda u: base(u) == L.LANTERN)(s.raw)
        for i, j, k in np.argwhere(lantern):
            c = s.local(int(i), int(j), int(k))
            if all(self.dry((c[0], c[1] - n, c[2])) == POST for n in (1, 2, 3)):
                foot = (c[0], c[1] - 3, c[2])
                if foot[1] == 0 and (foot[0], foot[2]) in self.pens:
                    continue  # (in a pen: left as it is)
                if foot[1] in (0, YU) and not any(
                    s.excluded((foot[0], foot[1] + n, foot[2]))
                    and (foot[0], foot[1] + n, foot[2]) not in s.near
                    for n in range(4)
                ):
                    posts.append(foot)
        self.after = Light(self.after_blocks())
        shadows = self.worse(safe=SAFE)  # (what the trees have dimmed already)
        kinds = ("post", "crook", "stone post", "low post")

        def too_dark(box) -> bool:
            return bool(
                (self.worse(box, SAFE) & ~shadows[box]).any() or self.worse(box).any()
            )

        def index(c: Cell) -> tuple[int, int, int]:
            q = s.idx(c)
            assert q is not None
            return q

        def cells_of(kind: str, foot: Cell, arm=(1, 0)) -> list[tuple[Cell, str, bool]]:
            x, y, z = foot
            if kind == "post":
                return [((x, y + n, z), POST, True) for n in range(3)] + [
                    ((x, y + 3, z), LANTERN_UP, False)
                ]
            if kind == "crook":
                ax, az = arm
                return [
                    *(
                        ((x, y + n, z), "minecraft:spruce_fence", True)
                        for n in range(4)
                    ),
                    ((x + ax, y + 3, z + az), "minecraft:spruce_fence", True),
                    ((x + ax, y + 2, z + az), LANTERN_DOWN, False),
                ]
            if kind == "stone post":
                return [
                    ((x, y, z), L.BRICK_WALL, True),
                    ((x, y + 1, z), L.BRICK_WALL, True),
                    ((x, y + 2, z), LANTERN_UP, False),
                ]
            return [
                ((x, y, z), "minecraft:cobblestone_wall", True),
                ((x, y + 1, z), LANTERN_UP, False),
            ]

        def put(cells, on: bool, old: list[Cell]) -> tuple:
            """try a change in the light's blocks; returns the box"""
            for c in old:
                self.after.change(index(c), AIR if on else self.scene.state(c))
            for c, state, _ in cells:
                self.after.change(index(c), state if on else AIR)
            return self.after.relight(index(old[1] if old else cells[0][0]), 22)

        taken = moved = 0
        order = list(posts)
        rng.shuffle(order)
        for foot in order:
            x, y, z = foot
            old = [(x, y + n, z) for n in range(4)]
            # take it away, if nothing it lit is left dark
            box = put([], True, old)
            if not too_dark(box):
                for c in old:
                    self.plan.removes[c] = base(self.scene.state(c))
                    self.gone.add(c)
                taken += 1
                continue
            put([], False, old)
            # or move it off the grid, in another shape
            options = [
                (a, d) for a in range(-3, 4) for d in range(-3, 4) if (a, d) != (0, 0)
            ]
            rng.shuffle(options)
            placed = False
            for a, d in [*options[:10], (0, 0)]:
                kind = rng.choice(kinds)
                arm = rng.choice(SIDES)
                new = (x + a, y, z + d)
                cells = cells_of(kind, new, arm)
                here = (a, d) == (0, 0)
                if not here and not self.free_spot(new[0], new[2], y, room=5):
                    continue
                if any(
                    not (self.air(c) or c in old) or (not self.ok(c) and c not in old)
                    for c, _state, _ in cells
                ):
                    continue
                if (
                    kind == "crook"
                    and y == 0
                    and (new[0] + arm[0], new[2] + arm[1]) in self.clear
                ):
                    continue
                box = put(cells, True, old)
                if too_dark(box):
                    put(cells, False, old)
                    continue
                for c in old:
                    self.plan.removes[c] = base(self.scene.state(c))
                    self.gone.add(c)
                for c, state, support in cells:
                    self.plan.adds[c] = (AIR, state, 0 if support else 1)
                    self.now[c] = state
                    self.plan.part[c] = "posts"
                    if "lantern" in state:
                        self.fixture(c, f"lantern ({kind})")
                placed = True
                moved += 1
                break
            if not placed:
                self.fixture((x, y + 3, z), "lantern (castle's post)")
        # anything still too dark (a tree or a hedge in a light's way): a
        # low light beside it
        mended = 0
        for _ in range(40):
            bad = np.argwhere(self.worse())
            if not len(bad):
                break
            x, y, z = s.local(*(int(v) for v in bad[0]))
            spots = sorted(
                ((x + a, z + d) for a in range(-5, 6) for d in range(-5, 6)),
                key=lambda q: (abs(q[0] - x) + abs(q[1] - z), q),
            )
            for a, d in spots:
                cells = cells_of("low post", (a, y, d))
                if self.free_spot(a, d, y, room=3):
                    put(cells, True, [])
                    for c, state, support in cells:
                        self.plan.adds[c] = (AIR, state, 0 if support else 1)
                        self.now[c] = state
                        self.plan.part[c] = "posts"
                    self.fixture(cells[-1][0], "lantern (low post)")
                    mended += 1
                    break
            else:
                break
        self.count("lights added for the dark", mended)
        self.count("castle's posts", len(posts))
        self.count("posts taken away", taken)
        self.count("posts moved", moved)

    # ================================================================ all of it
    def make(self) -> Plan:
        self.lit_before()
        self.braziers()
        self.door_lights()
        self.torches()
        self.candles()
        self.trees()
        self.herb_garden()
        self.hedges_and_beds()
        self.ground()
        self.moat()
        self.ditch()
        self.posts()
        self.light_report()
        return self.plan

    def light_report(self) -> None:
        self.after = Light(self.after_blocks())
        watch = self.watch & self.after.walkable()
        before, after = self.before.level[watch], self.after.level[watch]
        bad = self.worse()
        self.plan.light = {
            "cells": int(watch.sum()),
            "darkest before": int(before.min()),
            "darkest after": int(after.min()),
            "dark before": int((before == 0).sum()),
            "dark after": int((after == 0).sum()),
            "under 4 before": int((before < SAFE).sum()),
            "under 4 after": int((after < SAFE).sum()),
            "mean before": round(float(before.mean()), 2),
            "mean after": round(float(after.mean()), 2),
            "left darker than allowed": int(bad.sum()),
        }
        # reeds stand only where the water beside them cannot freeze
        self.plan.light["reeds in the dark"] = sum(
            1
            for bed in self.reeds
            for c in bed
            if not any(
                self.after.level[s] >= 10
                for dx, dz in SIDES
                for s in [self.scene.idx((c[0] + dx, c[1], c[2] + dz))]
                if s
                and base(
                    self.now.get(
                        (c[0] + dx, c[1], c[2] + dz),
                        self.scene.state((c[0] + dx, c[1], c[2] + dz)),
                    )
                )
                == WATER
            )
        )


_plan: list[Plan] = []


def make_plan(scene: Scene | None = None) -> Plan:
    return Dresser(scene).make()


def plan() -> Plan:
    """the stage's plan (made once)"""
    if not _plan:
        _plan.append(make_plan())
    return _plan[0]


# ---------------------------------------------------------------- the stage


def _boxes(cells: dict[Cell, str]):
    """`weathering.boxes` over local cells, as world corners"""
    return [(C.V(*a), C.V(*b), key) for a, b, key in Wz.boxes(cells)]


def dressing() -> str:
    """the stage (``DRESSING=clear`` takes it off, ``DRESSING=off`` skips it)"""
    mode = os.environ.get("DRESSING", "")
    if mode in ("off", "clear"):
        C.SUMMONED.pop("dressing", None)  # (no fish for the build to count)
    if mode == "off":
        return "off"
    clear = mode == "clear"
    p = plan()
    placer = L.placer()
    sent = 0

    def fill(cells: dict[Cell, str]) -> None:
        nonlocal sent
        for a, b, key in _boxes(cells):
            new, _, old = key.partition(">")
            if old:
                placer.fill(a, b, new, FillMode.REPLACE, old)
            else:
                placer.fill(a, b, new)
            sent += 1

    removes = {c: f"{AIR}>{old}" for c, old in p.removes.items()}
    swaps = {c: f"{new}>{old}" if old else new for c, (old, new) in p.swaps.items()}
    if clear:
        # the added blocks off (dependents first), the ground back, castle's
        # posts back
        for phase in (1, 0):
            fill(
                {
                    c: f"{medium}>{base(new)}"
                    for c, (medium, new, ph) in p.adds.items()
                    if ph == phase
                }
            )
        fill({c: f"{old or L.STONE}>{base(new)}" for c, (old, new) in p.swaps.items()})
        fill({c: f"{POST}>{AIR}" for c, old in p.removes.items() if old == POST})
        fill({c: f"{L.LANTERN}>{AIR}" for c, old in p.removes.items() if old != POST})
        return f"cleared: {p.summary()}; {sent} commands"
    fill(removes)
    # (in a cold biome the moat's top may be ice by now: what is planned
    # for water goes into ice as well)
    ice = "minecraft:ice"
    fill(dict.fromkeys(p.thaw, f"{WATER}>{ice}"))
    fill(swaps)
    fill({c: f"{new}>{ice}" for c, (old, new) in p.swaps.items() if old == WATER})
    for phase in (0, 1):
        for old in (None, "minecraft:snow", ice):
            fill(
                {
                    c: f"{new}>{old or medium}"
                    for c, (medium, new, ph) in p.adds.items()
                    if ph == phase
                    and (old is None or medium == (WATER if old == ice else AIR))
                }
            )
    for kind, (x, y, z) in p.fish:
        o = C.ORIGIN
        L.summon(kind, Vec3(o.x + x, o.y + y, o.z + z), FISH_NBT)
    return f"{p.summary()}; {sent} commands"


C.SUMMONED["dressing"] = dict(FISH)


# ---------------------------------------------------------------- the checks

# the full blocks the ground may be swapped for (none lower than what it
# replaces), and the water of the ditch's puddle
GROUND = {
    L.COBBLE,
    L.MOSSY_COBBLE,
    L.STONE,
    COARSE,
    ROOTED,
    ANDESITE,
    MUD,
    PODZOL,
    CLAY,
    GRASS,
    "minecraft:moss_block",
}


def problems(p: Plan | None = None, scene: Scene | None = None) -> list[str]:
    """what is wrong with a plan, offline (read again from the dry build,
    apart from the checks the plan was made with)"""
    import build_outer

    scene = scene or Scene()
    p = p or make_plan(scene)
    found = []
    for what, least in (
        ("lane patches", 10),
        ("trodden patches", 10),
        ("square patches", 5),
        ("moat bed patches", 10),
        ("ditch patches", 10),
        ("lily pads", 10),
        ("brambles", 10),
        ("plants", 50),
        ("hedge blocks", 20),
        ("herb garden", 1),
        ("jetty and boat", 1),
        ("reed beds", 1),
    ):
        if p.counts.get(what, 0) < least:
            found.append(f"{p.counts.get(what, 0)} {what}: wanted {least} or more")
    kinds = {k.partition(" (")[0] for k in p.fixtures.values()}
    for kind in ("hanging lantern", "torch", "brazier", "soul brazier", "candle"):
        if kind not in kinds:
            found.append(f"no {kind} among the lights")
    if len(set(p.trees.values())) < 4 or len(p.trees) < 15:
        found.append(f"{len(p.trees)} trees of {set(p.trees.values())}")
    if sorted(k for k, _ in p.fish) != sorted(
        k for k, n in FISH.items() for _ in range(n)
    ):
        found.append("the fish are not `FISH`")
    for state in sorted(p.placed()):
        n = short(state)
        if GRAVITY.search(n) or SPREADS.search(n) or n == short(Wz.FORBIDDEN):
            found.append(f"the plan places {state}")
        if "leaves" in n and "persistent=true" not in state:
            found.append(f"{state}: leaves that decay")
        if n.startswith("kelp"):
            found.append(f"{state}: kelp grows")
    bank_a, bank_b = C.COMMAND_BANK[:3], C.COMMAND_BANK[3:]
    caches = [wall for wall, _, _ in C.CACHES.values()]
    fires = [c for c, (_m, new, _ph) in p.adds.items() if "campfire" in new]
    for c in [*p.swaps, *p.adds, *p.removes]:
        q = scene.idx(c)
        if q is None:
            found.append(f"{c}: outside the site")
            continue
        dry = base(scene.raw[q])
        if scene.soft[q]:
            found.append(f"{c}: beside a machine or a store")
        elif scene.fs.excluded[q] and p.part.get(c) not in SOFT_PARTS:
            found.append(f"{c} ({p.part.get(c)}): within 3 of a mechanism")
        if c in scene.entities:
            found.append(f"{c}: where an entity is summoned")
        if all(a <= v <= b for v, a, b in zip(c, bank_a, bank_b, strict=True)):
            found.append(f"{c}: in the command bank")
        if any(
            max(abs(v - w) for v, w in zip(c, wall, strict=True)) <= 3
            for wall in caches
        ):
            found.append(f"{c}: beside a cache's weak wall")
        if c in p.swaps:
            old, new = p.swaps[c]
            if old is not None and dry != old:
                found.append(f"{c}: the build leaves {dry}, not {old}")
            inside = 0 <= c[0] < W and 0 <= c[2] <= ZS
            if inside and (new not in GROUND or dry == PATH and new == PATH):
                found.append(f"{c}: {new} for the ground's {dry}")
            if inside and scene.state((c[0], c[1] + 1, c[2])) != AIR:
                found.append(f"{c}: the ground under something")
        if c in p.adds:
            medium, new, _phase = p.adds[c]
            if dry != medium and c not in p.removes:
                found.append(f"{c}: {new} where the build leaves {dry}")
            if FLAMMABLE.search(short(new)) and "campfire" not in new:
                for f in fires:
                    if max(abs(v - w) for v, w in zip(c, f, strict=True)) <= 1:
                        found.append(f"{c}: {new} beside the fire at {f}")
    # the pens, the allotments and the square's border are as built
    x1, z1, x2, z2 = C.SQUARE
    keep = L.rect(x1, z1, x2, z2) - L.rect(x1 + 1, z1 + 1, x2 - 1, z2 - 1)
    for (a1, b1, a2, b2), _ in [*C.PENS.values(), (C.GARDEN, None)]:
        keep |= L.rect(a1 - 1, b1 - 1, a2 + 1, b2 + 1)
    for c in [*p.swaps, *p.adds]:
        if (c[0], c[2]) in keep and -1 <= c[1] <= 8:
            found.append(f"{c}: in a pen, the allotments or the square's border")
    # trees: off the ways, the doors' fronts and the range, clear of fire
    d = Dresser(scene)
    for (x, y, z), kind in p.trees.items():
        if y == 0 and ((x, z) in d.clear or (x, z) in d.pens or (x, z) in d.square):
            found.append(f"the {kind} at {(x, z)} stands where it must not")
        if base(scene.state((x, y - 1, z))) != GRASS:
            found.append(f"the {kind} at {(x, z)} is not on grass")
    for c, (_m, new, _ph) in p.adds.items():
        if "leaves" in new and any(
            max(abs(v - w) for v, w in zip(c, f, strict=True)) <= 2
            for f in [*fires, *d.campfires]
        ):
            found.append(f"{c}: leaves by a fire")
    # nothing bridges the moat: every row across it keeps 3 cells of water
    blocked = {
        (c[0], c[2])
        for c, (_m, new, _ph) in p.adds.items()
        if c[1] in (-2, -1) and short(new) not in ("lily_pad",)
    } | {(c[0], c[2]) for c, (_o, new) in p.swaps.items() if c[1] == -2}
    for x, z in sorted(blocked & build_outer.MOAT):
        row = [
            q
            for k in range(-MOAT_W, MOAT_W + 1)
            for q in ((x + k, z), (x, z + k))
            if q in build_outer.MOAT
        ]
        if sum(q not in blocked for q in row) < 3:
            found.append(f"the moat is nearly bridged at {(x, z)}")
    for what in ("left darker than allowed", "reeds in the dark"):
        if p.light.get(what):
            found.append(f"light: {p.light[what]} {what}")
    if int(p.light.get("dark after", 0)) > int(p.light.get("dark before", 0)):  # type: ignore[call-overload]
        found.append(f"light: more dark cells than before: {p.light}")
    return found


SAMPLE = 300  # how many of the swaps and of the added blocks a check reads


def _test(state: str) -> str:
    """a block state to test for: without what the game changes by itself
    (a bush's age, a cane's) and what it works out (fences' sides)"""
    name = base(state)
    if short(name) in ("sweet_berry_bush", "sugar_cane"):
        return name
    return state


def checks(check) -> None:
    """the stage as built: samples of the ground and of the added blocks
    read back, every light, the fish, castle's posts gone, and nothing
    that falls or spreads in the plan"""
    p = plan()

    def at(c: Cell, state: str) -> bool:
        pos = C.V(*c)
        if L.is_block(pos, _test(state)):
            return True
        # the puddle freezes in a cold biome
        return base(state) == WATER and L.is_block(pos, "minecraft:ice")

    cells = sorted(p.swaps)
    step = max(1, len(cells) // SAMPLE)
    wrong = [(c, p.swaps[c][1]) for c in cells[::step] if not at(c, p.swaps[c][1])]
    # (a bank that is the hill's own earth here: see weathering.checks)
    earth = [w for w in wrong if L.is_block(C.V(*w[0]), "#minecraft:dirt")]
    wrong = [w for w in wrong if w not in earth]
    check(
        f"dressing: {len(cells[::step])} of the {len(cells)} swapped blocks of"
        " the ground, the moat's bed and the ditch read back"
        f"{f' ({len(earth)} in earth that was not as planned)' if earth else ''}"
        f"{' (not: ' + str(wrong[:5]) + ')' if wrong else ''}",
        bool(cells) and not wrong,
    )
    cells = sorted(c for c in p.adds if c not in p.fixtures)
    step = max(1, len(cells) // SAMPLE)
    wrong = [(c, p.adds[c][1]) for c in cells[::step] if not at(c, p.adds[c][1])]
    check(
        f"dressing: {len(cells[::step])} of the {len(cells)} added blocks"
        " (trees, hedges, plants, the jetty, stakes, rubble) read back"
        f"{' (not: ' + str(wrong[:5]) + ')' if wrong else ''}",
        bool(cells) and not wrong,
    )
    kinds: dict[str, int] = {}
    wrong = []
    for c, kind in sorted(p.fixtures.items()):
        kinds[kind.partition(" (")[0]] = kinds.get(kind.partition(" (")[0], 0) + 1
        state = p.adds[c][1] if c in p.adds else L.LANTERN
        if not at(c, state):
            wrong.append((c, kind))
    check(
        f"dressing: all {len(p.fixtures)} lights in place {kinds}"
        f"{' (not: ' + str(wrong[:5]) + ')' if wrong else ''}",
        bool(p.fixtures) and not wrong,
    )
    left = [
        c
        for c, old in sorted(p.removes.items())
        if not L.is_block(C.V(*c), AIR)
        and c not in p.adds
        and not L.is_block(C.V(*c), "minecraft:snow")
    ]
    check(
        f"dressing: castle's {len(p.removes) // 4} lantern posts that were"
        " moved or taken away are gone from their grid"
        f"{' (not: ' + str(left[:5]) + ')' if left else ''}",
        not left,
    )
    a = C.V(-MOAT_W - 2, MOAT_FLOOR, UD - 2)
    b = C.V(W + MOAT_W + 1, -1, ZS + MOAT_W + 2)

    def fish() -> dict[str, tuple[int, int]]:
        return {
            kind: (
                L.count_entities(f"type=minecraft:{kind},tag={C.TAG}.dressing"),
                L.count_entities(
                    f"type=minecraft:{kind},tag={C.TAG}.dressing,{L.box_selector(a, b)}"
                ),
            )
            for kind in FISH
        }

    counts = fish()
    for _ in range(2):  # (a count is one reply, which another client can mix up)
        if all(counts[k] == (n, n) for k, n in FISH.items()):
            break
        L.tick(20)
        counts = fish()
    check(
        f"dressing: the moat's fish {dict(FISH)}, all in the moat"
        f" (found, in the moat: {counts})",
        all(counts[k] == (n, n) for k, n in FISH.items()),
    )
    bad = sorted(
        s
        for s in p.placed()
        if GRAVITY.search(short(s)) or SPREADS.search(short(s)) or s == Wz.FORBIDDEN
    )
    light = p.light
    check(
        "dressing: nothing that falls, spreads or is the prospector's block in"
        f" the plan; of {light.get('cells')} walkable outdoor cells inside the"
        f" walls {light.get('dark before')} were dark and"
        f" {light.get('dark after')} are (by the plan's light model), none"
        f" lit before is dark now{' (' + str(bad) + ')' if bad else ''}",
        not bad and not light.get("left darker than allowed"),
    )
