"""
The Switchboard (a spur: ``layout.SPURS``) of The Drowned Station: an optional
side dome north of the Signal Room, reached by a branch tunnel from the
Signal Room's north wall. Its build stage (``dome_<n>_inside``), its
datapack functions (``dome/<n>/...`` and ``rod/...``) and its live check
(``switchboard``).

**Optional.** The ring does not need it: it is not counted in "Domes x of
9", it opens nothing and the win does not wait for it (see "Spurs" in
game.py). It opens when the Signal Room is restored: a second pump engine
wakes there, by the north airlock. Its prize is a weapon for the Engine:
the arc rod. It is not on the Pump House's map and is no fast-travel
target: it is there to be found.

**The puzzle.** The floor of the dome is the board: real redstone, laid
open so that every wire can be walked and followed by eye. Six levers
(``LEVERS``): A, B and C down the port (left) edge, D, E and F down the
starboard edge, each on brass with its letter. Four lamps (``LAMPS``) down
the middle, numbered 1 to 4 from the way in. Between them, the gates
(``circuit``):

- lamp 1 = A AND D
- lamp 2 = B OR (NOT D)
- lamp 3 = (NOT B) AND E
- lamp 4 = C OR NOT (E OR F)

Every lamp hangs on a lever of each desk, and D, B and E each feed two
lamps, so a lever thrown for one lamp may put out the next. The TARGET
panel on the far wall shows, for each lamp, whether it must be lit (a
bright block), dark (a dead lamp) or does not matter (a grate). Set the
levers so that the lamps match and hold them so for ``HOLD`` ticks: that
is a round. A new target is then drawn; the last round restores the dome.

A target is drawn as a random setting of the six levers (``draw``): what
the lamps would then show is the target, so every target can be met
(``TABLE``, each setting's lamps, is worked out from the plan of the
board by ``simulate``, a small model of dust, repeaters, torches and
lamps; the tests hold it to the four lines above). A target the lamps
already show is drawn again.

**The gates, as built** (all on the floor, one block high; ``circuit``):

- a *wire* is redstone dust; a repeater (its arrow shows the way) starts
  each run and feeds each gate, so nothing flows backwards;
- *NOT* (a block of copper): a repeater into the block, a redstone torch
  on its far side, which is lit unless the block is powered;
- *OR* (bare): two repeaters into one piece of dust;
- *AND* (three blocks of oxidized copper): each input into a NOT, the two
  torches onto one piece of dust (lit if either input is off), and that
  into a third NOT: lit only if both inputs are on.

Each gate has its name over it (``GATE_TAG``), hidden from level
``HIDE_FROM``.

**Levels** (``scaled``): the rounds to win (2 at levels 1 to 3, 3 at 4 to
7, 4 from 8), how many lamps a target names (the first 2 at levels 1 and
2, 3 at 3 to 5, all 4 from 6), the gates' names hidden from 7, and from 8
a clock on each target (60, 45, 30 s; ``WALK`` s more in the solo form):
when it runs out the target *drifts* to a new one, and the rounds won are
kept.

**Forms.** The same board for one or two. *Solo:* one player walks
between the desks (the board can be walked over). *Duo:* a round locks
only while somebody stands at each desk (``desk_boxes``: the strip along
each edge of the board): the panel says MAN BOTH DESKS until then. The
form changes nothing a player is using: only that rule and the clock.

**Real inputs and logic, datapack brain.** The levers, the wires, the
gates and the lamps are real blocks and work by themselves. The functions
only read the four lamps (``read``), compare them with the target, count
the hold, draw targets and write the panel. They never set a lamp.

**State** (scores in ``st``, all ``#sw.<name>``): ``st`` 0 not armed, 1
playing, 2 restored; ``lvl`` the level it was armed at; ``round`` (from 1)
and ``rounds``; ``mask`` how many lamps count; ``want1`` .. ``want4`` (1
lit, 0 dark, -1 either); ``lit1`` .. ``lit4`` the lamps as read; ``ok``
1 while they match; ``man`` 1 while the desks are manned as the form
asks; ``hold``; ``limit`` and ``clock`` (ticks; 0: no clock); ``form``;
``hide``; ``msg`` what the panel says.

**Functions** (the core calls the hooks, see game.py): ``enter`` arms an
open room (``arm``: the level's values, round 1, a target), gives one who
comes back at another level to an empty room the new level's values, and
hands the prize to whoever has not had it once the room is restored;
``tick`` reads the lamps and, while playing, runs ``step``; ``solo`` and
``duo`` note the form; ``empty`` drops the hold and no more (*leaving
costs nothing that was won*: the rounds and the levers are kept);
``reset`` puts the levers back, clears the panel and takes the rods.

**The prize: the arc rod** (``ROD``; ``rod/...``). Given once per player
per run (``st.sw.rod`` holds the run's number): to everyone in the dome
when it is restored, and to anyone who comes in afterwards. A
carrot-on-a-stick that looks like a lightning rod, so that a right-click
with it in hand is counted by the game itself (the objective
``st.sw.use``), in adventure mode too. Each use, with a charge left
(``CHARGES``) and ``COOLDOWN`` ticks since the last:

- every automaton within ``RADIUS`` blocks is *stunned* for ``STUN``
  ticks: it stands still and strikes nothing (``NoAI``, with Slowness and
  Weakness as well), glowing, and wakes by itself (``rod/tick``);
- the dome the player is in may answer too: the core runs its hook
  ``dome/<n>/arc`` as the player (``station:rod/hooks``). The Engine's
  staggers the Master and Old Grinder (dome_boss.py).

The last charge spent, the rod is taken. A rod from an earlier run (the
core's reset clears kits, but an item can outlive it in a chest of its
owner's making) does nothing and is taken at its first use. It works
anywhere in the game: charges spent on the way to the Engine are spent.

**The room** (everything in the dome's own frame: forward from the
entrance, right, up from the floor): the plaque, the logbook and the
recall post by the way in; the board from ``ROWS[0]`` to the far side;
the TARGET panel on the far wall with the rod rack at its foot. A spur
has no way out and no pump engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING, Any

import automatons
import datapack as dp
import domes
import fittings
import game
import game_checks
import rooms
import station_layout as layout
import tunnels
from domes import AIR, Cell, middle
from fittings import Frame, frame, label_text, text_line

if TYPE_CHECKING:
    from station_layout import Dome

DOME = layout.dome("switchboard")
INDEX = DOME.index  # the spur's own number, on from the ring's
OBJ = game.OBJ

HOLD = 30  # ticks the lamps must match for a round
WALK = 15  # seconds more on the clock in the solo form
HIDE_FROM = 7  # from this level the gates' names are hidden
CHARGES = 3  # uses of an arc rod
COOLDOWN = 40  # ticks between uses
RADIUS = 8  # how far round the player an arc reaches
STUN = 100  # ticks an automaton is stunned

BRASS = fittings.BRASS
CUT = fittings.CUT
CHISELED = fittings.CHISELED
DUST = "minecraft:redstone_wire"
LAMP = "minecraft:redstone_lamp"
AND_BODY = "minecraft:waxed_oxidized_copper"
NOT_BODY = "minecraft:waxed_copper_block"
WANT_LIT = "minecraft:ochre_froglight"
WANT_DARK = f"{LAMP}[lit=false]"
WANT_ANY = "minecraft:waxed_copper_grate"
ENTITY_TAG = "st.sw"  # everything this module summons
RECALL_TAG = "st.sw.recall"
STATUS_TAG = "st.sw.status"
GATE_TAG = "st.sw.gate"
STUNNED = "st.sw.stun"
ROD_RUN, ROD_CHARGES, ROD_USE, ROD_CLOCK = (
    "st.sw.rod",
    "st.sw.chg",
    "st.sw.use",
    "st.sw.cd",
)
ROD_MARK = "st_rod"
ROD_ITEM = "minecraft:carrot_on_a_stick"
#: the arc rod, as ``give`` takes it
ROD = (
    f"{ROD_ITEM}["
    'minecraft:custom_name={text:"Arc Rod",color:"aqua",italic:false},'
    'minecraft:lore=[{text:"Right-click: stuns the automatons",color:"gray",'
    'italic:false},{text:"round you, staggers the Master.",color:"gray",'
    f'italic:false}},{{text:"{CHARGES} charges.",color:"yellow",italic:false}}],'
    f"minecraft:custom_data={{{ROD_MARK}:1b}},"
    'minecraft:item_model="minecraft:lightning_rod",'
    "minecraft:enchantment_glint_override=true,minecraft:unbreakable={}]"
)
ROD_IS = f"*[minecraft:custom_data~{{{ROD_MARK}:1b}}]"

# ----------------------------------------------------------------- the board
# Places on the board are (u, v): u across (the frame's right; the port
# desk is at -EDGE, the starboard desk at EDGE), v forward. A part is
# "dust", "lamp", ("rep", way) a repeater sending the way (du, dv),
# ("block", body) a gate's block, ("torch", way) a torch on the block
# behind it, standing out the way (du, dv), or ("gold", lever) the brass
# a lever stands on.

EDGE = 10  # the levers' brass; the repeater is at 9, the edge wire at 8
#: the four bands' rows (where the two sides meet), from the way in
ROWS = (-7, -1, 3, 9)
#: lever -> (side, row): -1 the port desk, 1 the starboard desk
LEVERS = {
    "A": (-1, ROWS[0]),
    "B": (-1, ROWS[1]),
    "C": (-1, ROWS[3]),
    "D": (1, ROWS[0]),
    "E": (1, ROWS[2]),
    "F": (1, ROWS[3]),
}
#: the lamps' places, lamp 1 first
LAMPS = ((0, ROWS[0] + 4), (0, ROWS[1] + 2), (0, ROWS[2] + 4), (0, ROWS[3] + 2))
Part = Any
Board = dict[tuple[int, int], Part]


def truth(on: dict[str, bool]) -> tuple[bool, bool, bool, bool]:
    """the four lamps for a setting of the levers: what the board is meant
    to work out (the module docstring's four lines)"""
    a, b, c, d, e, f = (on[k] for k in "ABCDEF")
    return (a and d, b or not d, (not b) and e, c or not (e or f))


def _not(board: Board, side: int, u: int, v: int) -> None:
    """a NOT on a side's run, its repeater at u, sending towards the middle"""
    way = (-side, 0)
    board[u, v] = ("rep", way)
    board[u - side, v] = ("block", NOT_BODY)
    board[u - 2 * side, v] = ("torch", way)


@cache
def circuit() -> Board:
    """the board: every part by its place (see the module docstring)"""
    board: Board = {}

    def wire(us, v: int) -> None:
        for u in us:
            board[u, v] = "dust"

    def run(side: int, v: int, start: int, gate: str) -> None:
        """a side's wire along row v from u = start (times side) to its
        gate at the middle: an AND's leg (a NOT onto the middle dust) or an
        OR's (a repeater into it)"""
        last = 4 if gate == "and" else 2
        wire((side * u for u in range(last, start + 1)), v)
        if gate == "and":
            board[3 * side, v] = ("rep", (-side, 0))
            board[2 * side, v] = ("block", AND_BODY)
            board[side, v] = ("torch", (-side, 0))
        else:
            board[side, v] = ("rep", (-side, 0))

    for name, (side, v) in LEVERS.items():
        board[side * EDGE, v] = ("gold", name)
        board[side * (EDGE - 1), v] = ("rep", (-side, 0))
    r1, r2, r3, r4 = ROWS
    # band 1: lamp 1 = A AND D
    run(-1, r1, 8, "and")
    run(1, r1, 8, "and")
    # band 2: lamp 2 = B OR (NOT D); D comes down the starboard edge
    run(-1, r2, 8, "or")
    wire([8], r1)
    for v in range(r1 + 1, r2 + 1):
        board[8, v] = "dust"
    _not(board, 1, 7, r2)
    run(1, r2, 4, "or")
    # band 3: lamp 3 = (NOT B) AND E; B comes down the port edge
    for v in range(r2 + 1, r3 + 1):
        board[-8, v] = "dust"
    _not(board, -1, -7, r3)
    run(-1, r3, 4, "and")
    run(1, r3, 8, "and")
    # band 4: lamp 4 = C OR NOT (E OR F); E comes down the starboard edge
    # and meets F, a repeater each, on one piece of dust
    run(-1, r4, 8, "or")
    for v in range(r3 + 1, r4 - 1):
        board[8, v] = "dust"
    board[8, r4 - 1] = ("rep", (0, 1))
    board[8, r4] = "dust"
    _not(board, 1, 7, r4)
    run(1, r4, 4, "or")
    # the middles: an AND's third NOT and its lamp; an OR's dust and lamp
    for v, lamp in zip(ROWS, LAMPS, strict=True):
        board[0, v] = "dust"
        if lamp[1] - v == 4:
            board[0, v + 1] = ("rep", (0, 1))
            board[0, v + 2] = ("block", AND_BODY)
            board[0, v + 3] = ("torch", (0, 1))
        else:
            board[0, v + 1] = "dust"
        board[lamp] = "lamp"
    return board


WAYS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _kind(part: Part) -> str:
    return part if isinstance(part, str) else part[0]


def simulate(on: dict[str, bool], board: Board | None = None) -> dict[str, Any]:
    """
    The board at rest with the levers set: a model of the redstone it is
    built of, on one level. Gives ``lamps`` (lit or not, lamp 1 first),
    ``dust`` (place -> strength), ``points`` (place -> the ways its dust
    points) and ``weak`` (the least strength of powered dust that feeds a
    repeater).

    The rules modelled: a lever powers its brass; a repeater is on if what
    is behind it is powered dust, a powered block or a lit torch, and
    powers the dust or block before it; a block is powered by a repeater
    into it or by dust pointing at it; a torch is lit unless its block is
    powered, and powers dust and lamps beside it; dust takes 15 from a
    source beside it, else one less than the dust beside it, joins dust,
    torches and the ends of repeaters, and points where it is joined (a
    piece joined on one side points on through; one joined nowhere points
    every way); a lamp is lit by a torch or a powered block beside it or
    by powered dust pointing at it.
    """
    board = circuit() if board is None else board

    def at(place, way):
        return (place[0] + way[0], place[1] + way[1])

    def joins(place, way) -> bool:
        part = board.get(at(place, way))
        if part is None:
            return False
        kind = _kind(part)
        if kind in ("dust", "torch"):
            return True
        return kind == "rep" and part[1] in (way, (-way[0], -way[1]))

    points: dict[tuple[int, int], tuple] = {}
    for place, part in board.items():
        if part != "dust":
            continue
        ways = [w for w in WAYS if joins(place, w)]
        if len(ways) == 1:
            ways.append((-ways[0][0], -ways[0][1]))
        points[place] = tuple(ways or WAYS)

    dust = dict.fromkeys(points, 0)
    reps = {p: False for p, part in board.items() if _kind(part) == "rep"}
    torches = {p: True for p, part in board.items() if _kind(part) == "torch"}
    strong: set = set()
    powered: set = set()
    for _ in range(200):
        # blocks: strongly by a lever or a repeater, weakly by dust
        strong = {
            p for p, part in board.items() if _kind(part) == "gold" and on[part[1]]
        }
        strong |= {
            at(p, board[p][1])
            for p, lit in reps.items()
            if lit and _kind(board.get(at(p, board[p][1]), "")) == "block"
        }
        powered = set(strong)
        for p, ways in points.items():
            if dust[p]:
                powered |= {
                    at(p, w)
                    for w in ways
                    if _kind(board.get(at(p, w), "")) in ("block", "gold")
                }
        new_torches = {
            p: (p[0] - board[p][1][0], p[1] - board[p][1][1]) not in powered
            for p in torches
        }
        new_reps = {}
        for p in reps:
            way = board[p][1]
            behind = (p[0] - way[0], p[1] - way[1])
            new_reps[p] = bool(
                dust.get(behind)
                or behind in powered
                or torches.get(behind)
                or (reps.get(behind) and board[behind][1] == way)
            )
        new_dust = {}
        for p in dust:
            level = 0
            for w in WAYS:
                q = at(p, w)
                fed = torches.get(q) and board[q][1] != w
                fed = fed or (reps.get(q) and at(q, board[q][1]) == p)
                if fed or q in strong:
                    level = 15
                level = max(level, dust.get(q, 0) - 1)
            new_dust[p] = level
        if (new_torches, new_reps, new_dust) == (torches, reps, dust):
            break
        torches, reps, dust = new_torches, new_reps, new_dust
    else:
        raise ValueError("the board does not settle")

    def lit(lamp) -> bool:
        for w in WAYS:
            q = at(lamp, w)
            back = (-w[0], -w[1])
            if torches.get(q) or q in powered:
                return True
            if reps.get(q) and board[q][1] == back:
                return True
            if dust.get(q) and back in points[q]:
                return True
        return False

    fed = [
        dust[(p[0] - board[p][1][0], p[1] - board[p][1][1])]
        for p in reps
        if (p[0] - board[p][1][0], p[1] - board[p][1][1]) in dust
    ]
    lamps = tuple(lit(lamp) for lamp in LAMPS)
    weak = min([level for level in fed if level] or [15])
    return {"lamps": lamps, "dust": dust, "weak": weak, "points": points}


def settings() -> list[dict[str, bool]]:
    """the 64 settings of the levers, in the order of ``TABLE``: setting k
    has A on if bit 0 of k is set, B bit 1 ... F bit 5"""
    return [
        {name: bool(k >> i & 1) for i, name in enumerate("ABCDEF")} for k in range(64)
    ]


@cache
def table() -> tuple[tuple[bool, bool, bool, bool], ...]:
    """each setting's lamps, by the model of the board as built"""
    return tuple(simulate(on)["lamps"] for on in settings())


def circuit_problems() -> list[str]:
    """the board as built against what it is meant to work out: every
    setting's lamps, every repeater fed strongly enough, and no wire of
    one lever beside a wire of another"""
    problems = []
    board = circuit()
    for k, on in enumerate(settings()):
        got = simulate(on)
        if got["lamps"] != truth(on):
            problems.append(f"setting {k}: lamps {got['lamps']}, not {truth(on)}")
        if got["weak"] < 2:
            problems.append(
                f"setting {k}: a repeater is fed by dust of strength {got['weak']}"
            )
    # a lamp is fed from one side only: nothing else of the board touches it
    for lamp in LAMPS:
        feeds = [
            w
            for w in WAYS
            if _kind(board.get((lamp[0] + w[0], lamp[1] + w[1]), "")) != ""
        ]
        if len(feeds) != 1:
            problems.append(f"the lamp at {lamp} has {len(feeds)} parts beside it")
    return problems


def scaled(level: int) -> dict[str, int]:
    """the level's values: rounds to win, lamps a target names, the gates'
    names hidden, the clock on a target in seconds (0: none)"""
    return {
        "rounds": 2 if level <= 3 else 3 if level <= 7 else 4,
        "mask": 2 if level <= 2 else 3 if level <= 5 else 4,
        "hide": int(level >= HIDE_FROM),
        "limit": {8: 60, 9: 45, 10: 30}.get(level, 0),
    }


def targets(level: int) -> set[tuple[int, ...]]:
    """every target that can be drawn at a level: 1 lit, 0 dark, -1 either"""
    mask = scaled(level)["mask"]
    return {
        tuple(int(lit) if i < mask else -1 for i, lit in enumerate(row))
        for row in table()
    }


def solutions(target: tuple[int, ...]) -> list[dict[str, bool]]:
    """the settings of the levers that meet a target"""
    return [
        on
        for on, row in zip(settings(), table(), strict=True)
        if all(
            want < 0 or want == int(lit) for want, lit in zip(target, row, strict=True)
        )
    ]


# ------------------------------------------------------------------ the room

PLAQUE = (-9, -5)
LECTERN = (-9, 5)
RECALL = (-10, 3, -1)
PANEL_F = 13  # the TARGET panel's wall
PANEL_R = 4  # it reaches this far each way
PANEL_H = 5
WANT_R = (-3, -1, 1, 3)  # lamp 1's want first
WANT_H = 4
RACK_R = 6  # the rod racks, either side of the panel
RACK_F = 12

LOG_TITLE, LOG_AUTHOR = "Switchboard notes", "I. Vane"
LOG_PAGES = [
    "Switchboard notes\nI. Vane, exchange fitter\n\nThe floor is the board. "
    "Walk it. A wire glows when it carries; a repeater's arrow shows the way "
    "it runs.",
    "NOT (copper block): the torch behind it is lit unless the block is fed. "
    "On becomes off.\n\nOR: two arrows into one wire. Either will do.",
    "AND (three green blocks): each side through a NOT, then both through a "
    "third. Lit only if BOTH sides are on.\n\nRead the panel: bright means "
    "lit, a dead lamp means dark, a grate means either.",
    "Mind D, B and E: each feeds two lamps.\n\nMatch the panel and hold. Do "
    "it as often as it asks and the rack opens: an arc rod each. The Engine's "
    "automatons hate them.\nI. Vane",
]
PLAQUE_SIGNS = (
    ("SWITCHBOARD", "Exchange", "logic floor"),
    ("Set the levers", "so the lamps", "match TARGET."),
    ("Prize:", "an arc rod", "for the Engine."),
)


@dataclass
class Blocks:
    """every block of the room, as built and as ``reset`` leaves it"""

    solid: dict[Cell, str] = field(default_factory=dict)
    attached: dict[Cell, str] = field(default_factory=dict)  # need a support

    def everything(self) -> dict[Cell, str]:
        return {**self.solid, **self.attached}


def board_cell(fr: Frame, place: tuple[int, int], h: int = 1) -> Cell:
    """the cell of a place (u, v) of the board"""
    return fr.at(place[1], place[0], h)


def lever_cell(fr: Frame, name: str) -> Cell:
    """a lever's cell: on top of its brass"""
    side, v = LEVERS[name]
    return board_cell(fr, (side * EDGE, v), 2)


def lever_block(fr: Frame, name: str, on: bool = False) -> str:
    side, _ = LEVERS[name]
    return fittings.lever(fr.facing(0, side), on, "floor")


def lamp_cells(fr: Frame) -> tuple[Cell, ...]:
    return tuple(board_cell(fr, lamp) for lamp in LAMPS)


def want_cells(fr: Frame) -> tuple[Cell, ...]:
    """the panel's four blocks, lamp 1's first (on the left as it is
    read): they stand out a block from its wall, so that they are seen
    from the far ends of both desks too"""
    return tuple(fr.at(PANEL_F - 1, r, WANT_H) for r in WANT_R)


def stand_cells(fr: Frame) -> dict[str, Cell]:
    """where a player stands to work each lever: beside its brass, off the
    board"""
    return {
        name: board_cell(fr, (side * (EDGE + 1), v))
        for name, (side, v) in LEVERS.items()
    }


def desk_boxes(fr: Frame) -> tuple[tuple[Cell, Cell], tuple[Cell, Cell]]:
    """the port and the starboard desk, each as the corners of the strip
    of floor along its edge of the board where its levers are worked"""
    out = []
    for side in (-1, 1):
        a = fr.at(ROWS[0] - 2, side * (EDGE + 1), 1)
        b = fr.at(ROWS[-1] + 2, side * (EDGE + 3), 3)
        lo = tuple(min(p, q) for p, q in zip(a, b, strict=True))
        hi = tuple(max(p, q) for p, q in zip(a, b, strict=True))
        out.append(((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2])))
    return out[0], out[1]


def part_block(fr: Frame, part: Part) -> str:
    """the block of a part of the board, as built (levers off)"""
    kind = _kind(part)
    if kind == "dust":
        return DUST
    if kind == "lamp":
        return f"{LAMP}[lit=false]"
    if kind == "gold":
        return BRASS
    if kind == "block":
        return part[1]
    du, dv = part[1]
    if kind == "torch":
        return f"minecraft:redstone_wall_torch[facing={fr.facing(dv, du)}]"
    # a repeater's facing names the side its input is on
    return f"minecraft:repeater[facing={fr.facing(-dv, -du)},delay=1]"


@cache
def room_blocks(dome: Dome = DOME) -> Blocks:
    """the Switchboard's blocks: the board, the desks' levers and signs,
    the panel, the plaque, the logbook, the recall post and the rod racks"""
    fr = frame(dome)
    b = Blocks()
    for place, part in circuit().items():
        block = part_block(fr, part)
        if _kind(part) in ("gold", "block", "lamp"):
            b.solid[board_cell(fr, place)] = block
        else:
            b.attached[board_cell(fr, place)] = block
    for name, (side, v) in LEVERS.items():
        b.attached[lever_cell(fr, name)] = lever_block(fr, name)
        desk = "PORT DESK" if side < 0 else "STARBOARD DESK"
        b.attached[board_cell(fr, (side * (EDGE + 1), v))] = fittings.wall_sign(
            fr.facing(0, side), f"LEVER {name}", desk
        )
    # the TARGET panel: a wall of brass and cut copper, its four blocks
    for r in range(-PANEL_R, PANEL_R + 1):
        for h in range(1, PANEL_H + 1):
            edge = abs(r) == PANEL_R or h in (1, PANEL_H)
            b.solid[fr.at(PANEL_F, r, h)] = BRASS if edge else CUT
    for cell in want_cells(fr):
        b.solid[cell] = WANT_ANY
    # the rod racks: a rod on a chiseled block, either side of the panel
    for side in (-1, 1):
        b.solid[fr.at(RACK_F, side * RACK_R, 1)] = CHISELED
        b.attached[fr.at(RACK_F, side * RACK_R, 2)] = "minecraft:waxed_lightning_rod"
    solid, attached = fittings.plaque_blocks(fr, *PLAQUE, signs=PLAQUE_SIGNS)
    b.solid |= solid
    b.attached |= attached
    b.solid[fr.at(*LECTERN, 1)] = fittings.lectern_with_book(
        fr.facing(-1, 0), LOG_TITLE, LOG_AUTHOR, LOG_PAGES
    )
    solid, attached = fittings.recall_post_blocks(fr, *RECALL)
    b.solid |= solid
    b.attached |= attached
    return b


def inputs(dome: Dome = DOME) -> set[Cell]:
    """every lever and button of the room: the six levers and the recall"""
    fr = frame(dome)
    f, r, side = RECALL
    return {lever_cell(fr, name) for name in LEVERS} | {fr.at(f, r + side, 2)}


def worked(dome: Dome = DOME) -> set[Cell]:
    """what the levers drive by real redstone: the repeater beside each
    lever's brass"""
    fr = frame(dome)
    return {board_cell(fr, (side * (EDGE - 1), v)) for side, v in LEVERS.values()}


def walks(dome: Dome = DOME) -> dict[str, Cell]:
    """where a player must be able to walk to from the entrance"""
    fr = frame(dome)
    f, r, side = RECALL
    targets = {
        "the plaque": fr.at(PLAQUE[0] - 2, PLAQUE[1], 1),
        "the logbook": fr.at(LECTERN[0] - 1, LECTERN[1], 1),
        "the recall button": fr.at(f, r + 2 * side, 1),
        "before the panel": fr.at(PANEL_F - 1, 1, 1),
    }
    for name, cell in stand_cells(fr).items():
        targets[f"lever {name}"] = cell
    for i, lamp in enumerate(LAMPS, 1):
        targets[f"beside lamp {i}"] = board_cell(fr, (lamp[0] + 1, lamp[1]))
    return targets


def room_problems(dome: Dome = DOME) -> list[str]:
    """the room's plan against its dome and its own rules: the board's
    logic, every cell inside the dome and off the reserved cells, the
    inputs on brass with a sign and beside nothing redstone works but
    their own repeater, the walks, the panel and the lamps in sight from
    every lever, and every part of the board on the floor"""
    fr = frame(dome)
    b = room_blocks(dome)
    blocks = b.everything()
    problems = circuit_problems()
    if set(b.solid) & set(b.attached):
        problems.append("a cell is given two blocks")
    labels = {_cell_of(pos) for _, pos, _, _ in labels_of(dome)}
    problems += rooms.room_problems(dome, blocks, more=labels)
    problems += rooms.input_problems(blocks, inputs(dome), worked(dome))
    solid = {c for c, block in b.solid.items()}
    problems += rooms.walk_problems(dome, solid, walks(dome))
    eyes = {f"lever {n}": c for n, c in stand_cells(fr).items()}
    seen = {f"want {i}": c for i, c in enumerate(want_cells(fr), 1)}
    # (a lamp is seen from above: the cell over it; and only what is a
    # whole block hides anything: not a player's own lever)
    seen |= {
        f"lamp {i}": (x, y + 1, z) for i, (x, y, z) in enumerate(lamp_cells(fr), 1)
    }
    problems += rooms.sight_problems(b.solid, eyes, seen)
    floor = domes.dome_cells(dome).floor
    for place in circuit():
        x, y, z = board_cell(fr, place)
        if (x, y - 1, z) not in floor:
            problems.append(f"the board's part at {place} is not on the floor")
    for name, cell in stand_cells(fr).items():
        side = LEVERS[name][0]
        a, c = desk_boxes(fr)[0 if side < 0 else 1]
        if not all(a[i] <= cell[i] <= c[i] for i in range(3)):
            problems.append(f"lever {name} is not worked from its desk's strip")
    return problems


def _cell_of(pos: tuple[float, float, float]) -> Cell:
    return (int(pos[0] // 1), int(pos[1] // 1), int(pos[2] // 1))


def labels_of(dome: Dome = DOME) -> list[tuple[tuple[str, ...], tuple, str, float]]:
    """the room's text displays: (tags, position, text, scale). The gates'
    names (``GATE_TAG`` and the gate's own tag), the lamps' numbers, the
    levers' letters, and the panel's title, numbers and status"""
    fr = frame(dome)
    out: list[tuple[tuple[str, ...], tuple, str, float]] = []

    def over(place, h: float) -> tuple[float, float, float]:
        x, y, z = board_cell(fr, place)
        return (x + 0.5, y + h, z + 0.5)

    for place, part in circuit().items():
        if _kind(part) != "block":
            continue
        kind = "and" if part[1] == AND_BODY else "not"
        # an AND's name once, over its third block (the one in the middle)
        if kind == "and" and place[0] != 0:
            continue
        tags = (ENTITY_TAG, GATE_TAG, f"{GATE_TAG}.{kind}")
        out.append((tags, over(place, 1.3), GATE_TEXT[kind], 0.9))
    for v, lamp in zip(ROWS, LAMPS, strict=True):
        if lamp[1] - v == 2:
            tags = (ENTITY_TAG, GATE_TAG, f"{GATE_TAG}.or")
            out.append((tags, over((0, v), 0.6), GATE_TEXT["or"], 0.9))
    for i, lamp in enumerate(LAMPS, 1):
        out.append(((ENTITY_TAG,), over(lamp, 1.3), label_text(str(i), "white"), 1.4))
    for name in LEVERS:
        x, y, z = lever_cell(fr, name)
        text = label_text(name, "gold", bold="true")
        out.append(((ENTITY_TAG,), (x + 0.5, y + 1.0, z + 0.5), text, 1.6))
    return out


GATE_TEXT = {
    "and": label_text("AND", "aqua", bold="true"),
    "or": label_text("OR", "yellow", bold="true"),
    "not": label_text("NOT", "red", bold="true"),
}
#: what the panel says, by ``#sw.msg``
MESSAGES = {
    0: label_text("NO LINE", "gray", bold="true"),
    1: label_text("SET THE LEVERS", "gold", bold="true"),
    2: label_text("HOLD ...", "green", bold="true"),
    3: label_text("MAN BOTH DESKS", "red", bold="true"),
    4: label_text("RESTORED: TAKE AN ARC ROD", "aqua", bold="true"),
}
YAW = {"south": 0, "west": 90, "north": 180, "east": -90}


def summons(dome: Dome = DOME) -> list[str]:
    """the commands that summon the room's entities: the labels, the
    panel's words and the recall button's click"""
    fr = frame(dome)
    out = [
        fittings.display(tags, pos, 0, text, scale, "center")
        for tags, pos, text, scale in labels_of(dome)
    ]
    # the panel's words face the way in, just off its face
    back = fr.facing(-1, 0)
    yaw = YAW[back]
    dx, dz = fittings.STEP[back]

    def on_panel(r: float, h: float, out: float = 0.55) -> tuple[float, float, float]:
        x, y, z = fr.at(PANEL_F, 0, 0)
        return (
            x + 0.5 + r * fr.right[0] + out * dx,
            y + h,
            z + 0.5 + r * fr.right[1] + out * dz,
        )

    out.append(
        fittings.display(
            (ENTITY_TAG,),
            on_panel(0, PANEL_H + 0.2),
            yaw,
            label_text("TARGET", "black", bold="true"),
            1.8,
        )
    )
    for i, r in enumerate(WANT_R, 1):
        text = label_text(str(i), "white", bold="true")
        out.append(
            fittings.display((ENTITY_TAG,), on_panel(r, 4.25, 1.55), yaw, text, 1.4)
        )
    out.append(
        fittings.display(
            (ENTITY_TAG, STATUS_TAG), on_panel(0, 2.2), yaw, MESSAGES[0], 1.0
        )
    )
    out.append(fittings.summon_recall(fr, *RECALL, tags=(ENTITY_TAG, RECALL_TAG)))
    return out


# --------------------------------------------------------------- the build


def build(ctx: Any) -> str:
    """the Switchboard inside its shell: wipes what was inside and leaves
    the room as ``reset`` does"""
    dome = ctx.layout.dome("switchboard")
    if problems := room_problems(dome):
        raise RuntimeError("the Switchboard: " + "; ".join(problems))
    b = room_blocks(dome)
    cells = domes.dome_cells(dome)
    ctx.cmd(f"kill @e[tag={ENTITY_TAG}]")
    ctx.fill_boxes(cells.interior, AIR)
    for part in (b.solid, b.attached):
        for cell, block in sorted(part.items()):
            ctx.setblock(cell, block)
    for command in summons(dome):
        ctx.cmd(command)
    # the pack's own idea of the room, if the pack is installed
    ctx.function(f"dome/{INDEX}/reset")
    ctx.advance(10)
    ctx.cmd(f"kill @e[type=minecraft:item,{domes.sphere(dome)}]")
    return (
        f"{dome.name}: {len(b.everything())} blocks: the board "
        f"({len(circuit())} parts: {len(LEVERS)} levers, {len(LAMPS)} lamps), "
        "the TARGET panel, the plaque, the logbook, the recall button, "
        "2 rod racks"
    )


# ----------------------------------------------------------- the functions


def _s(name: str) -> str:
    return f"#sw.{name} {OBJ}"


def _set(name: str, value: int) -> str:
    return f"scoreboard players set {_s(name)} {value}"


def _is(name: str, what: int | str) -> str:
    return f"score {_s(name)} matches {what}"


def _xyz(cell: Cell) -> str:
    return f"{cell[0]} {cell[1]} {cell[2]}"


def _setblock(cell: Cell, block: str) -> str:
    return f"setblock {_xyz(cell)} {block}"


def functions(pack: dp.Pack) -> None:
    """add the Switchboard's functions and the arc rod's to the pack"""
    dome = DOME
    fr = frame(dome)
    n = INDEX
    base = f"dome/{n}"
    here = game.in_dome(n)

    def fid(name: str) -> str:
        return pack.id(f"{base}/{name}")

    pack.objectives(
        {
            OBJ: "dummy",
            ROD_RUN: "dummy",
            ROD_CHARGES: "dummy",
            ROD_CLOCK: "dummy",
            ROD_USE: f"minecraft.used:{ROD_ITEM.replace(':', '.')}",
        }
    )
    pack.constants(OBJ, 20)

    def sound(name: str, volume: float = 1, pitch: float = 1) -> str:
        where = middle(fr.at(PANEL_F - 1, 0, 2))
        return f"playsound minecraft:{name} block {here} {where} {volume} {pitch}"

    # -- the lamps read, and compared with the target
    pack.function(
        f"{base}/read",
        [
            f"execute store success score {_s(f'lit{i}')} "
            f"if block {_xyz(cell)} {LAMP}[lit=true]"
            for i, cell in enumerate(lamp_cells(fr), 1)
        ],
    )
    pack.function(
        f"{base}/match",
        [
            _set("ok", 1),
            *(
                f"execute if {_is(f'want{i}', '0..')} unless score "
                f"{_s(f'want{i}')} = {_s(f'lit{i}')} run {_set('ok', 0)}"
                for i in range(1, 5)
            ),
        ],
    )

    # -- the panel
    show = []
    for i, cell in enumerate(want_cells(fr), 1):
        for want, block in ((1, WANT_LIT), (0, WANT_DARK), (-1, WANT_ANY)):
            show.append(
                f"execute if {_is(f'want{i}', want)} run {_setblock(cell, block)}"
            )
    pack.function(f"{base}/show", show)
    pack.function(
        f"{base}/say",
        [
            f"scoreboard players operation {_s('said')} = {_s('msg')}",
            *(
                f"execute if {_is('msg', k)} run " + text_line(STATUS_TAG, text)
                for k, text in MESSAGES.items()
            ),
        ],
    )
    hide = "execute as @e[type=minecraft:text_display,tag={}] run data modify entity @s text set value {}"
    pack.function(
        f"{base}/names",
        [
            *(
                f"execute if {_is('hide', 0)} run "
                + hide.format(f"{GATE_TAG}.{kind}", text)
                for kind, text in GATE_TEXT.items()
            ),
            f"execute if {_is('hide', 1)} run "
            + hide.format(GATE_TAG, label_text("?", "gray")),
        ],
    )

    # -- a target drawn: a random setting of the levers, its lamps
    rows = sorted(set(table()))
    for row in rows:
        code = "".join(str(int(lit)) for lit in row)
        pack.function(
            f"{base}/draw/p{code}",
            [_set(f"want{i}", int(lit)) for i, lit in enumerate(row, 1)],
        )
    pick = [f"execute store result score {_s('c')} run random value 0..63"]
    for row in rows:
        code = "".join(str(int(lit)) for lit in row)
        for k in [k for k, r in enumerate(table()) if r == row]:
            pick.append(f"execute if {_is('c', k)} run function {fid(f'draw/p{code}')}")
    pick += [
        f"execute if {_is('mask', '..2')} run {_set('want3', -1)}",
        f"execute if {_is('mask', '..3')} run {_set('want4', -1)}",
        f"function {fid('match')}",
        f"scoreboard players add {_s('try')} 1",
        # the lamps show it already: another (64 tries: at levels 1-2, 40
        # of the 64 settings show the same two lamps, so 16 were too few)
        f"execute if {_is('ok', 1)} if {_is('try', '..63')} "
        f"run return run function {fid('draw/pick')}",
        f"function {fid('show')}",
    ]
    pack.function(f"{base}/draw/pick", pick)
    pack.function(
        f"{base}/draw",
        [
            _set("try", 0),
            _set("hold", 0),
            f"scoreboard players operation {_s('clock')} = {_s('limit')}",
            f"execute if {_is('limit', '1..')} if {_is('form', '..1')} "
            f"run scoreboard players add {_s('clock')} {WALK * 20}",
            f"function {fid('read')}",
            f"function {fid('draw/pick')}",
        ],
    )

    # -- the level's values
    level = []
    for lvl in game.LEVELS:
        at = f"execute if score #active {OBJ} matches {lvl} run "
        values = scaled(lvl)
        level += [
            at + _set("rounds", values["rounds"]),
            at + _set("mask", values["mask"]),
            at + _set("hide", values["hide"]),
            at + _set("limit", values["limit"] * 20),
        ]
    level += [
        f"scoreboard players operation {_s('lvl')} = #active {OBJ}",
        f"function {fid('names')}",
    ]
    pack.function(f"{base}/level", level)
    pack.function(
        f"{base}/arm",
        [
            _set("st", 1),
            _set("round", 1),
            _set("msg", 1),
            f"function {fid('level')}",
            f"function {fid('draw')}",
            f"function {fid('say')}",
        ],
    )
    # another level, for the first into an empty room: its values and a
    # new target; the rounds won are kept, and solve it if they are enough
    pack.function(
        f"{base}/relevel",
        [
            f"function {fid('level')}",
            f"execute if score {_s('round')} > {_s('rounds')} "
            f"run return run function {fid('done')}",
            f"function {fid('draw')}",
        ],
    )

    # -- the hooks
    pack.function(
        f"{base}/enter",
        [
            f"execute if score #d{n} {OBJ} matches 1 unless {_is('st', '1..')} "
            f"run function {fid('arm')}",
            f"execute if {_is('st', 1)} if score #first {OBJ} matches 1 "
            f"unless score {_s('lvl')} = #active {OBJ} run function {fid('relevel')}",
            f"execute if {_is('st', 2)} if entity @s[type=minecraft:player] "
            f"unless score @s {ROD_RUN} = #runid {OBJ} "
            f"run function {fid('prize')}",
        ],
    )
    pack.function(f"{base}/solo", [_set("form", 1)])
    pack.function(f"{base}/duo", [_set("form", 2)])
    port, starboard = (dp.box_selector(a, b) for a, b in desk_boxes(fr))
    pack.function(
        f"{base}/step",
        [
            f"function {fid('match')}",
            _set("man", 1),
            f"execute if {_is('form', 2)} unless entity @e[tag=st.in,{port}] "
            f"run {_set('man', 0)}",
            f"execute if {_is('form', 2)} unless entity @e[tag=st.in,{starboard}] "
            f"run {_set('man', 0)}",
            f"scoreboard players add {_s('hold')} 1",
            f"execute if {_is('ok', 0)} run {_set('hold', 0)}",
            f"execute if {_is('man', 0)} run {_set('hold', 0)}",
            _set("msg", 1),
            f"execute if {_is('ok', 1)} run {_set('msg', 3)}",
            f"execute if {_is('hold', '1..')} run {_set('msg', 2)}",
            f"execute if {_is('hold', f'{HOLD}..')} "
            f"run return run function {fid('won')}",
            f"execute unless score {_s('said')} = {_s('msg')} "
            f"run function {fid('say')}",
            # the clock on a target (the highest levels): it drifts
            f"execute unless {_is('limit', '1..')} run return 0",
            f"scoreboard players remove {_s('clock')} 1",
            f"execute if {_is('clock', '..0')} run function {fid('drift')}",
        ],
    )
    pack.function(
        f"{base}/drift",
        [
            sound("block.beacon.deactivate", 1, 1.4),
            f'title {here} actionbar {{text:"The target drifts.",color:"red"}}',
            f"function {fid('draw')}",
        ],
    )
    pack.function(
        f"{base}/won",
        [
            f"scoreboard players add {_s('round')} 1",
            sound("block.note_block.chime", 1, 1.2),
            f"execute if score {_s('round')} > {_s('rounds')} "
            f"run return run function {fid('done')}",
            f'title {here} actionbar {{text:"Line held. A new target.",color:"green"}}',
            f"function {fid('draw')}",
        ],
    )
    pack.function(
        f"{base}/done",
        [
            _set("st", 2),
            _set("msg", 4),
            _set("hold", 0),
            *(_set(f"want{i}", -1) for i in range(1, 5)),
            f"function {fid('show')}",
            f"function {fid('say')}",
            sound("block.beacon.power_select", 1, 1),
            f"function {fid('solved')}",
            f"execute as {here} unless score @s {ROD_RUN} = #runid {OBJ} "
            f"run function {fid('prize')}",
        ],
    )
    pack.function(
        f"{base}/tick",
        [
            f"function {fid('read')}",
            f"execute if {_is('st', 1)} run function {fid('step')}",
        ],
    )
    pack.function(f"{base}/empty", [_set("hold", 0)])
    reset = []
    for name in LEVERS:
        reset += fittings.lever_put_lines(lever_cell(fr, name), lever_block(fr, name))
    names = ("st", "round", "rounds", "mask", "hold", "clock", "limit", "form")
    names += ("hide", "msg", "lvl", "ok", "man", "try")
    reset += [_set(name, 0) for name in names]
    reset += [_set(f"want{i}", -1) for i in range(1, 5)]
    reset += [
        f"function {fid('show')}",
        f"function {fid('say')}",
        f"function {fid('names')}",
        f"function {pack.id('rod/reset')}",
    ]
    pack.function(f"{base}/reset", reset)

    # -- the prize: an arc rod, once a player a run
    pack.function(
        f"{base}/prize",
        [
            f"give @s {ROD}",
            f"scoreboard players operation @s {ROD_RUN} = #runid {OBJ}",
            f"scoreboard players set @s {ROD_CHARGES} {CHARGES}",
            f"scoreboard players set @s {ROD_USE} 0",
            "title @s times 10 70 20",
            'title @s subtitle {text:"right-click to stun the Engine\'s automatons",'
            'color:"white"}',
            'title @s title {text:"An arc rod",color:"aqua"}',
            "playsound minecraft:item.trident.thunder master @s ~ ~ ~ 0.6 1.6",
        ],
    )
    _rod(pack)


def _rod(pack: dp.Pack) -> None:
    """the arc rod's functions (``rod/...``): see the module docstring"""
    run = f"#runid {OBJ}"
    pack.function(
        "rod/tick",
        [
            f"execute as @a[scores={{{ROD_USE}=1..}}] at @s "
            f"run function {pack.id('rod/used')}",
            f"scoreboard players remove @a[scores={{{ROD_CLOCK}=1..}}] {ROD_CLOCK} 1",
            f"scoreboard players remove @e[tag={STUNNED}] {ROD_CLOCK} 1",
            f"execute as @e[tag={STUNNED},scores={{{ROD_CLOCK}=..0}}] "
            f"run function {pack.id('rod/wake')}",
        ],
        tick=True,
    )
    told = 'title @s actionbar {{text:"{}",color:"{}"}}'
    pack.function(
        "rod/used",
        [
            f"scoreboard players set @s {ROD_USE} 0",
            "execute unless entity @s[tag=st.in] run return 0",
            f"execute unless items entity @s weapon.* {ROD_IS} run return 0",
            # a rod of an earlier run is dead, and is taken
            f"execute unless score @s {ROD_RUN} = {run} "
            f"run return run function {pack.id('rod/dead')}",
            f"execute if score @s {ROD_CLOCK} matches 1.. run return 0",
            f"execute unless score @s {ROD_CHARGES} matches 1.. "
            f"run return run function {pack.id('rod/dead')}",
            f"scoreboard players remove @s {ROD_CHARGES} 1",
            f"scoreboard players set @s {ROD_CLOCK} {COOLDOWN}",
            f"function {pack.id('rod/arc')}",
            # (the rest of the list takes the first part's colour)
            f"execute if score @s {ROD_CHARGES} matches 2.. run title @s actionbar "
            f'[{{text:"Arc rod: ",color:"aqua"}},'
            f'{{score:{{name:"@s",objective:"{ROD_CHARGES}"}}}},'
            '{text:" charges left"}]',
            f"execute if score @s {ROD_CHARGES} matches 1 run "
            + told.format("Arc rod: one charge left", "yellow"),
            f"execute if score @s {ROD_CHARGES} matches ..0 "
            f"run function {pack.id('rod/dead')}",
        ],
    )
    pack.function(
        "rod/dead",
        [
            f"clear @s {ROD_IS}",
            told.format("The arc rod is spent.", "gray"),
            "playsound minecraft:block.beacon.deactivate master @s ~ ~ ~ 0.7 1.6",
        ],
    )
    # the arc itself: as the player, at them
    pack.function(
        "rod/arc",
        [
            f"particle minecraft:electric_spark ~ ~1 ~ {RADIUS / 2} 1 {RADIUS / 2} "
            "0.6 300",
            f"playsound minecraft:item.trident.thunder master {game.PLAYERS} "
            "~ ~ ~ 1.5 1.4",
            f"execute as @e[tag={automatons.TAG},distance=..{RADIUS}] at @s "
            f"run function {pack.id('rod/stun')}",
            f"function {pack.id('rod/hooks')}",
        ],
    )
    seconds = STUN // 20
    pack.function(
        "rod/stun",
        [
            "data merge entity @s {NoAI:1b}",
            f"effect give @s minecraft:slowness {seconds} 255 true",
            f"effect give @s minecraft:weakness {seconds} 255 true",
            f"effect give @s minecraft:glowing {seconds} 0 true",
            f"tag @s add {STUNNED}",
            f"scoreboard players set @s {ROD_CLOCK} {STUN}",
            "particle minecraft:electric_spark ~ ~1 ~ 0.3 0.6 0.3 0.2 30",
        ],
    )
    pack.function(
        "rod/wake",
        ["data merge entity @s {NoAI:0b}", f"tag @s remove {STUNNED}"],
    )
    pack.function(
        "rod/reset",
        [
            f"execute as @e[tag={STUNNED}] run function {pack.id('rod/wake')}",
            f"clear @a[scores={{{ROD_RUN}=1..}}] {ROD_IS}",
            f"scoreboard players reset * {ROD_CHARGES}",
            f"scoreboard players reset * {ROD_CLOCK}",
            f"scoreboard players reset * {ROD_USE}",
        ],
    )


# ------------------------------------------------------------------ the check

S1, S2 = "st.s1", "st.s2"


def check(ctx: Any) -> list[str]:
    """
    Work the Switchboard in place over RCON. A player is stood in for by an
    armour stand the core counts; a lever is thrown by setting its block as
    a hand would leave it. Every one of the 64 settings is set on the real
    board and its four real lamps read (the redstone itself, against
    ``table``); then a game is played to the end at level 5 in the solo
    form, with the duo form's rule tried on the way; an arc is fired at a
    stand-in automaton. Leaves the room and its tunnel reset, the scores
    as they were and no stand-in behind.

    What this cannot prove (the play-test): a hand on a lever; that a
    right-click with the rod is counted (``st.sw.use``: a stand-in holds
    nothing and clicks nothing, the arc is called directly), the rod's
    look, and anything aimed at players (titles, sounds, the give).
    """
    game_checks.no_run(ctx)
    dome = ctx.layout.dome("switchboard")
    tunnel = ctx.layout.ALL_TUNNELS[INDEX]
    fr = frame(dome)
    problems: list[str] = []
    base = f"dome/{INDEX}"

    def expect(what: str, got: Any, want: Any) -> None:
        game_checks.expect(problems, what, got, want)

    def get(name: str) -> int:
        return ctx.score(f"#sw.{name}") or 0

    def throw(on: dict[str, bool]) -> None:
        for name, up in on.items():
            cell = lever_cell(fr, name)
            if not ctx.is_block(cell, lever_block(fr, name, up)):
                ctx.setblock(cell, AIR)
                ctx.setblock(cell, lever_block(fr, name, up))
                if up:
                    # a lever set on by command does not tell what its
                    # brass powers (a hand's does; set off, its removal
                    # did): a block put over the repeater and taken away
                    side, v = LEVERS[name]
                    over = board_cell(fr, (side * (EDGE - 1), v), 2)
                    ctx.setblock(over, "minecraft:stone")
                    ctx.setblock(over, AIR)

    def lamps() -> tuple[bool, ...]:
        return tuple(ctx.is_block(c, f"{LAMP}[lit=true]") for c in lamp_cells(fr))

    names = [f"#d{INDEX}", f"#t{INDEX}", "#run"]
    saved = game_checks.scores(ctx, *names)
    entrance = middle(domes.entrance(dome)[:3])
    ctx.function(f"{base}/reset")
    ctx.advance(20)
    # ---- the real board: every setting's lamps
    wrong = []
    for k, on in enumerate(settings()):
        throw(on)
        # (at 16 ticks a setting a few came out wrong live, now and then:
        # the torches flicked that fast misread; at 60 none did)
        ctx.advance(40)
        if lamps() != table()[k]:
            wrong.append((k, lamps(), table()[k]))
    if wrong:
        problems.append(
            f"{len(wrong)} of 64 settings light the wrong lamps, the first "
            f"(setting, lit, expected) {wrong[0]}"
        )
    throw(dict.fromkeys(LEVERS, False))
    ctx.advance(16)
    # ---- a game, solo, at level 5
    ctx.set_score(f"#d{INDEX}", 1)
    game_checks.stand_at(ctx, S1, entrance)
    ctx.advance(game_checks.SCAN)
    expect("armed on entering", (get("st"), get("round")), (1, 1))
    rounds = get("rounds")
    for _ in range(rounds):
        target = tuple(get(f"want{i}") for i in range(1, 5))
        if not (ways := solutions(target)):
            problems.append(f"a target with no solution was drawn: {target}")
            break
        before = get("round")
        throw(ways[0])
        ctx.advance(HOLD + 30)
        expect(f"round {before} won by {target}", get("round"), before + 1)
    expect("restored", (get("st"), ctx.score(f"#d{INDEX}")), (2, 2))
    # ---- the duo rule: held only with both desks manned
    ctx.function(f"{base}/reset")
    ctx.set_score(f"#d{INDEX}", 1)
    ctx.function(f"{base}/arm")
    ctx.set_score("#sw.form", 2)
    target = tuple(get(f"want{i}") for i in range(1, 5))
    throw(solutions(target)[0])
    ctx.advance(HOLD + 20)
    expect("duo, nobody at the desks: the round", (get("round"), get("man")), (1, 0))
    stands = stand_cells(fr)
    # (half a block up: a marker has no height, and one on the floor of a
    # desk's box is not in it; a player is)
    game_checks.stand_at(ctx, S1, middle(stands["A"], 0.5))
    game_checks.stand_at(ctx, S2, middle(stands["F"], 0.5))
    ctx.set_score("#sw.form", 2)
    ctx.advance(HOLD + 20)
    expect(
        "duo, both desks manned: the round, manned",
        (get("round"), get("man")),
        (2, 1),
    )
    # ---- an arc: an automaton stunned, and woken
    spot = middle(fr.at(-4, 0, 1))
    ctx.cmd(
        f"summon minecraft:zombie {spot} "
        f'{{Tags:["{automatons.TAG}","st.sw.chk"],PersistenceRequired:1b}}'
    )
    ctx.cmd(
        f"execute as @e[tag={S1},limit=1] positioned {spot} "
        f"run function {ctx.pack.id('rod/arc')}"
    )
    ctx.advance(2)
    expect("an automaton stunned", ctx.count(f"@e[tag=st.sw.chk,tag={STUNNED}]"), 1)
    expect("its NoAI", "1b" in ctx.data("entity @e[tag=st.sw.chk,limit=1] NoAI"), True)
    ctx.advance(STUN + 5)
    expect("woken", ctx.count(f"@e[tag=st.sw.chk,tag={STUNNED}]"), 0)
    ctx.cmd("kill @e[tag=st.sw.chk]")
    # ---- after
    ctx.cmd(f"kill @e[tag={S1}]")
    ctx.cmd(f"kill @e[tag={S2}]")
    ctx.function(f"tunnel/{INDEX}/reset")
    ctx.advance(game_checks.EMPTY)
    ctx.function(f"{base}/reset")
    for name in names:
        ctx.set_score(name, saved[name] or 0)
    ctx.advance(40)
    expect("the lamps after the reset", lamps(), table()[0])
    for name in LEVERS:
        if not ctx.is_block(lever_cell(fr, name), lever_block(fr, name)):
            problems.append(f"lever {name} is not off after the reset")
    got, want = tunnels.counts(ctx, tunnel), tunnels.expected(tunnel, 0)
    expect("its tunnel left shut and flooded", got, want)
    problems += [f"left: {p}" for p in domes.check_shell(ctx, dome, False)]
    return problems


MODULE = game.Module(
    "switchboard",
    stages={f"dome_{INDEX}_inside": build},
    functions=functions,
    checks={"switchboard": check},
)
