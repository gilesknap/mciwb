"""
The Gearworks (dome 2) of The Drowned Station: the building puzzle. Its
build stage (``dome_2_inside``), its datapack functions (``dome/2/...``)
and its live check (``gearworks``).

**The puzzle.** Adventure mode becomes building. The steam main has been
torn off its track: lay it again from the steam chest to the pump by the
far door. A player is lent *pipe* (a copper bulb that sticks only to the
rough track, ``can_place_on``) and a *wrench* (a pickaxe that breaks only
that pipe, ``can_break``). Steam creeps out of the chest along laid pipe,
a length every ``STEP`` ticks, lighting each length as it fills it, and
reaches ``n`` lengths from the chest and no further (the gentle rule:
*a length is lit if it is within n lengths of the chest along laid pipe*,
so pipe that leads nowhere costs nothing and the wrench is an eraser).
The way round the gallery is longer than ``n``; the short way crosses the
Great Gear, whose own track lies across the line until the clutch on the
catwalk is thrown. When steam reaches the pump's intake its three lamps
count up, and at the third the dome is solved.

- Some of the main is *surviving pipe*, built in (``BUILT``, which the
  wrench cannot break), lit like the rest: the run to the pump always,
  and what the layout leaves standing.
- *The layouts.* The main is not torn the same way twice running: one of
  ``LAYOUTS`` is drawn when the room is first set up after a reset
  (``layout/draw``: never the one of the run before; ``force`` draws a
  given one, for the check), and kept until the next reset. Each is a
  different short way of ``ROUTES`` lengths, of which a player lays
  ``TO_LAYS``; the steam's reach is the layout's short way and the
  level's ``slack``. A ``Length`` says what each layout makes of it
  (``kinds``: to lay, surviving, or not there), and ``layout_blocks``
  what stands in its cell and its track's then.

  0. *The gallery main* (the room as built): up riser 1, the ring, the
     back bridge, the Great Gear, the front bridge, the ring, down riser
     2. Both risers survive.
  1. *The torn riser*: riser 1 is off its pillar below the elbow, and
     its five lengths are laid upright, each gripping the pillar's rough
     face, from the floor and from the ladder up the pillar's cage.
     Riser 2 is gone: a drop pipe survives at the front bridge's rail,
     and a run is laid across the floor from its foot to the pump's pipe.
  2. *The dip*: the back bridge's span is down. The old main leaves the
     bridge, drops to the floor by a standpipe at its rail, runs under
     the gap and climbs again. The standpipes and the floor run survive
     (they cost steam, not work); the two lengths across the deck that
     join them to the bridge are laid. So the steam goes floor to gallery
     twice. The front as in layout 1.

  In layouts 1 and 2 the way round the gallery is out of the steam's
  reach at every level; in layout 0 it is the gentle answer at levels 1
  and 2, as it always was.
- *Solo:* the pipe sticks to both metals of the track.
- *Duo:* each player's pipe sticks to one metal (rough brass, or rough
  copper), and the short way changes metal every few lengths, so the two
  work along it together. A bay each at the pipe store changes a player's
  kind. Nothing is held and nothing is timed.

**The two rules.** Laid pipe is kept when the room is left: ``empty``
only lets the steam out (it creeps again when someone comes back), and
only ``reset`` takes pipe up. The clutch latches once thrown. A change of
form is taken up at the next second's beat (``form/take``), between two
lengths, and changes only what the players carry.

**Real inputs, datapack brain.** The clutch is a real lever on brass with
two redstone lamps lit by its own power; the bays are real plates on
brass; the pipe is real blocks placed and broken by hand. The functions
read them. The room's machine to watch is the tappets: a torch clock in a
cage working two plain pistons (``fittings.torch_clock``). Nothing reads
it.

**State** (scores in ``st``, all ``#gear.<name>``): ``c<i>`` 1 while
length i has pipe in it, laid or surviving (read from the blocks:
``scan``); ``d<i>`` its distance from the chest along laid pipe (``BIG``:
not reached); ``m<i>`` scratch; ``lay`` the layout drawn and one (0: none
since the reset), ``last`` that of the draw before, ``force`` the check's
choice, ``route`` the layout's short way; ``n`` how far the steam
reaches, from the layout and the level in force when the room is entered
(``scaled``); ``far`` the furthest length lit and ``spent`` 1 while pipe
lies beyond the steam's reach; ``gear`` 0 across, 1 turning, 2 along;
``turn`` ticks of the turn left; ``sink`` steps the intake has been fed;
``form`` and ``want`` (1 solo, 2 duo); ``live`` 1 while the room is set
up for those in it (a record). Tags ``st.gear.a`` (brass) and
``st.gear.b`` (copper) on players and stand-ins in the duo form.

**Functions** (the core calls the hooks, see game.py):

- ``enter``: the first into the unsolved room sets it up (``arm``: a
  layout drawn if none is (``layout/draw``, which builds it with
  ``layout/<k>``), the level's ``n``, the plaque, the steam let out to
  creep anew), and each who enters is told what the layout has torn;
- ``tick``: the decoration's beat, the clutch (``turn/start``,
  ``turn/step``, ``turn/end``), every ``STEP`` ticks ``step`` (``scan``
  -> ``restart`` if a lit length was taken -> ``relax`` -> ``show`` ->
  ``stats`` -> ``board`` -> ``intake``, which calls ``done``:
  ``station:dome/2/solved`` then ``restored``), every second ``second``
  (the form, the roles, the bays, the kit, the logbook);
- ``solo`` / ``duo``: what the room should become (``want``);
- ``leave``: what was lent taken back, as each player goes;
- ``empty``: the steam let out of an unsolved room; ``reset``:
  everything as built (layout 0, and none drawn), all pipe up.

**Places.** Everything is placed in the dome's own frame, from pure data
(``lengths``, ``room``, ``room_blocks``) that the build, the pack, the
offline checks and the live check share. Three levels: the engine floor
(the aisle from door to door under the Great Gear, the steam chest, the
pipe store, both floor stairs, the tappets, the tanks), the gallery (a
square ring walk six blocks up with four bridges in to the Great Gear, a
toothed wheel eleven across lying on four piers; a fallen cog jammed
through its left side where the track is torn out) and the catwalk
across the dome over the gear, with the clutch in its middle. The
decoration: the running lights in the gear's bearing ring and the two
pinions (stepped by ``decor/step``, slow until the dome is solved and
four times the pace after, when the Great Gear's teeth join in), the
tappets, steam from the chest's chimney. None of it has a lever, button
or plate, a bulb or a block of the track.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING, Any

import datapack as dp
import domes
import fittings
import game
import game_checks
import rooms
import station_layout as layout
import tunnels
from domes import AIR, Cell, middle
from fittings import Frame, frame, snbt

if TYPE_CHECKING:
    from collections.abc import Iterable

    from station_layout import Dome

INDEX = layout.index_of("gearworks")  # the Gearworks' place in the ring
OBJ = game.OBJ

STEP = 2  # ticks between steps of the steam: a length a step
BIG = 9999  # the distance of a length the steam has not reached
#: the layouts of the main, one drawn for each run (``layout/draw``): its
#: name, the lengths of its short way from chest to pump, those of them a
#: player lays, the lengths of its way round the gallery, and the levels at
#: which the way round is within the steam's reach (all checked)
LAYOUTS = ("the gallery main", "the torn riser", "the dip")
ROUTES = (63, 61, 77)
TO_LAYS = (38, 41, 36)
ROUNDS = (77, 97, 97)
EASY_ROUND: tuple[tuple[int, ...], ...] = ((1, 2), (), ())
ROUTE, TO_LAY = ROUTES[0], TO_LAYS[0]  # the room as built: layout 0
LAY, KEPT = "lay", "built"  # what a layout makes of a length ("": not there)
SINK_STEPS = 10  # steps of steam at the intake for each of its lamps
INTAKE_LAMPS = 3
TURN_TICKS = 30  # the Great Gear's quarter turn
DECOR_AT = 12  # the decoration steps when its count reaches this
DECOR_SOLVED = 3  # what a solved room adds to the count a tick (else 1)

# the puzzle's own blocks (``rooms.MEANINGS``: in no other dome)
TRACK = {"brass": "minecraft:raw_gold_block", "copper": "minecraft:raw_copper_block"}
PIPE = "minecraft:waxed_exposed_copper_bulb"  # laid by hand
BUILT = "minecraft:waxed_copper_bulb"  # surviving pipe: the wrench leaves it
WRENCH = "minecraft:iron_pickaxe"

BRASS = "minecraft:gold_block"
COPPER = "minecraft:waxed_copper_block"
CUT = "minecraft:waxed_cut_copper"
CHISELED = "minecraft:waxed_chiseled_copper"
EXPOSED = "minecraft:waxed_exposed_copper"
WEATHERED = "minecraft:waxed_weathered_copper"
OLD = "minecraft:waxed_weathered_cut_copper"  # the fallen cog
OLD_RIM = "minecraft:waxed_oxidized_copper"
TOOTH = ("minecraft:waxed_cut_copper", "minecraft:waxed_oxidized_cut_copper")
GRATE = "minecraft:waxed_copper_grate"
BARS = "minecraft:iron_bars"
ROD = "minecraft:waxed_lightning_rod"
STAIRS = "minecraft:waxed_cut_copper_stairs"
SLAB = "minecraft:waxed_cut_copper_slab"
TIMBER = "minecraft:dark_oak_planks"
STONE = "minecraft:polished_blackstone"
PLATE = "minecraft:polished_blackstone_pressure_plate"
LAMP = "minecraft:redstone_lamp"
GLOW = "minecraft:pearlescent_froglight"  # a running light, lit
INTAKE_LIT = "minecraft:ochre_froglight"
LANTERN = "minecraft:lantern[hanging=true]"
#: what a player would have to hold to open a locked block: nobody does
LOCK = '{lock:{items:"minecraft:barrier"}}'
#: the tappets' bed under their dust: lamps that follow the clock. Not
#: among what the fittings' own check proved: False puts cut copper back
TAPPET_LAMPS = True

ENTITY_TAG = "st.d2"  # everything this module summons
BOARD_TAG = "st.d2.board"
ROLE = {"brass": "st.gear.a", "copper": "st.gear.b"}
#: what is lent, by the key of ``fittings.lent``: the three pipes, the wrench
KEYS = {"both": "gear2", "brass": "gear2a", "copper": "gear2b", "wrench": "gear2w"}

# where things are, in the frame (forward, right; h above the floor)
DECK_H = 6  # the gallery's deck; feet are a block above
WALK_H = 12  # the catwalk's deck
LANE = 12  # the ring's inner lane, which carries the track
KERB_IN, KERB_OUT = LANE - 1, LANE + 3  # the kerbs the rails stand on
GEAR_R2 = 30  # the Great Gear: the cells with f^2 + r^2 no more than this
GEAR_REACH = 5  # its track runs this far each way from the hub
TEETH_R2 = 41
TORN = (3, 4, 5)  # the f of the track torn out of the ring's left side
COG = (4, -10, 5)  # the fallen cog: its plane's f, its middle's r and h
PLAQUE = (-13, 4)
LECTERN = (-14, 7)
RECALL = (-19, 3, -1)
CHEST = (-9, -9)  # the steam chest's middle (3 by 3)
CHEST_FEED = ((-9, -7), (-9, -6), (-9, -5), (-10, -5))
RISERS = ((-11, -5, -1), (11, 5, 1))  # f, r, and the side its pillar is on
DOOR_FEED_R = 5
RISER_LAID = DECK_H - 1  # layout 1: riser 1 is torn off its pillar up to this h
DIP = (-10, -7, 2)  # layout 2: the back bridge's dip: down at f, up at f; r
DIP_TORN = (8, 9)  # ... and the lengths of the back bridge it goes under
DROP = (6, 2)  # layouts 1 and 2: the drop pipe at the front bridge's rail
RUN = ((6, 3), (6, 4), (6, 5), (7, 5), (8, 5), (9, 5), (10, 5))  # its floor run
CAGE = ((-10, -6, 7), (-11, -7, 5), (-12, -6, 4))  # round riser 1's pillar: f, r, top
LADDER_1 = (-10, -5)  # the ladder up the cage, beside riser 1
STORE = (-13, -7)  # the pipe store's rack: its f, its middle's r
BAYS = {"brass": (-14, -6), "copper": (-14, -8)}  # the plates
CLUTCH = (2, 0)  # the console's post, in the catwalk's front rail
TAPPETS = (8, -8)  # the torch clock's block
INTAKE = ((18, 7), (19, 7), (20, 7))
FLOOR_STAIRS = ((-17, 6, 1), (16, -6, -1))  # low f, first r, the way it climbs
CATWALK_STAIR = (-8, -14)  # its foot: it climbs forward along the left side
LADDER = (2, 13)
TANKS = ((-4, 19), (2, 19), (-4, -21), (2, -21))  # low corners (3 by 3)
ACROSS, ALONG = 1, 2  # the Great Gear's two lines


# ---------------------------------------------------------------- the main


@dataclass(frozen=True)
class Length:
    """a length of the main: a cell pipe can be in"""

    part: str  # "chest", "ring", "back" (bridge), "along" (the gear) ...
    cell: Cell
    on: Cell | None  # the track block it grips; None if never laid by hand
    metal: str  # "brass" or "copper"; "" if never laid by hand
    line: int = 0  # ACROSS or ALONG: only while the Great Gear lies so
    #: what each layout makes of it: LAY, KEPT (surviving pipe) or ""
    kinds: tuple[str, ...] = (LAY,) * len(LAYOUTS)
    off: str = "minecraft:waxed_cut_copper"  # its track block where not laid
    gone: str = AIR  # what is in its cell in a layout it has no part in

    def lays(self, layout: int = 0) -> bool:
        """is this a length a player lays in this layout?"""
        return self.kinds[layout] == LAY

    def kept(self, layout: int = 0) -> bool:
        """is this surviving pipe in this layout?"""
        return self.kinds[layout] == KEPT

    @property
    def ever_laid(self) -> bool:
        return LAY in self.kinds

    @property
    def ever_kept(self) -> bool:
        return KEPT in self.kinds

    @property
    def fixed(self) -> bool:
        """surviving pipe in every layout"""
        return set(self.kinds) == {KEPT}

    @property
    def varies(self) -> bool:
        return len(set(self.kinds)) > 1


def ring_lane() -> list[tuple[int, int]]:
    """the ring's inner lane (f, r), from the top of riser 1 round by the
    right side, the front, the left side and back"""
    g = LANE
    lane = [(-g, r) for r in range(RISERS[0][1], g + 1)]
    lane += [(f, g) for f in range(-g + 1, g + 1)]
    lane += [(g, r) for r in range(g - 1, -g - 1, -1)]
    lane += [(f, -g) for f in range(g - 1, -g - 1, -1)]
    lane += [(-g, r) for r in range(-g + 1, RISERS[0][1])]
    return lane


def ring_metal(i: int) -> str:
    """the metal of the ring's track at place i of ``ring_lane``: bands of
    six, set so that the back side from riser 1 is copper and the front
    side to riser 2 brass (each player lays within a few lengths of the
    other on the short way)"""
    half = len(ring_lane()) // 2
    band = (i % half) // 6 % 2
    return ("copper", "brass")[band ^ (i >= half)]


@cache
def lengths(dome: Dome) -> tuple[Length, ...]:
    """every length of the main in any layout, laid or built in: the one
    list the build, the pack and the checks share. A length's place in it
    is its number in the pack's scores"""
    fr = frame(dome)
    out: list[Length] = []
    every, none = (LAY,) * len(LAYOUTS), ("",) * len(LAYOUTS)

    def kinds(**given: str) -> tuple[str, ...]:
        """``l0`` to ``l2``: what a layout makes of a length (default: not there)"""
        return tuple(given.get(f"l{k}", "") for k in range(len(LAYOUTS)))

    def track(
        part: str,
        f: int,
        r: int,
        h: int,
        metal: str,
        line: int = 0,
        kinds: tuple[str, ...] = every,
        off: str = CUT,
    ) -> None:
        """a length on top of a block of track"""
        cell, on = fr.at(f, r, h + 1), fr.at(f, r, h)
        out.append(Length(part, cell, on, metal, line, kinds, off))

    def built(part: str, f: int, r: int, h: int, kinds: tuple[str, ...] = none) -> None:
        """surviving pipe (in every layout, if no kinds are given), with
        the gallery's rail and kerb in its place where it is not there"""
        gone = {DECK_H + 1: BARS, DECK_H: CUT if abs(f) == KERB_IN else TIMBER}
        kinds = kinds if any(kinds) else (KEPT,) * len(LAYOUTS)
        out.append(
            Length(part, fr.at(f, r, h), None, "", 0, kinds, gone=gone.get(h, AIR))
        )

    for f, r in CHEST_FEED:
        track("chest", f, r, 0, "brass")
    # riser 1: surviving pipe, but in layout 1, where it is torn off its
    # pillar below the elbow and its lengths grip the pillar's face
    f, r, side = RISERS[0]
    for h in range(1, DECK_H + 2):
        if h > RISER_LAID:
            built("riser 1", f, r, h)
            continue
        out.append(
            Length(
                "riser 1",
                fr.at(f, r, h),
                fr.at(f, r + side, h),
                "copper" if h <= RISER_LAID // 2 else "brass",
                kinds=kinds(l0=KEPT, l1=LAY, l2=KEPT),
                off=CHISELED if h in (1, DECK_H) else COPPER,
            )
        )
    for i, (f, r) in enumerate(ring_lane()):
        if not (r == -LANE and f in TORN):
            track("ring", f, r, DECK_H, ring_metal(i))
    span = range(GEAR_REACH + 1, LANE)  # a bridge: from the gear to the ring
    for a in span:
        dipped = kinds(l0=LAY, l1=LAY) if a in DIP_TORN else every
        track("back", -a, 0, DECK_H, "brass", kinds=dipped)
        track("front", a, 0, DECK_H, "copper")
        track("left", 0, -a, DECK_H, "copper")
        track("right", 0, a, DECK_H, "brass")
    for a in range(1, span.start):
        track("along", -a, 0, DECK_H, "copper", ALONG)
        track("along", a, 0, DECK_H, "brass", ALONG)
        track("across", 0, -a, DECK_H, "copper", ACROSS)
        track("across", 0, a, DECK_H, "brass", ACROSS)
    built("hub", 0, 0, DECK_H + 1)
    # layout 2's dip: off the back bridge by a length across its deck, down
    # a standpipe at its rail, along the floor, up another and back on:
    # surviving pipe, but the two lengths across the deck
    down, up, r = DIP
    dip = kinds(l2=KEPT)
    track("dip", down, r - 1, DECK_H, "brass", kinds=kinds(l2=LAY), off=GRATE)
    for h in range(DECK_H + 1, 0, -1):
        built("dip", down, r, h, dip)
    for f in range(down + 1, up):
        built("dip", f, r, 1, dip)
    for h in range(1, DECK_H + 2):
        built("dip", up, r, h, dip)
    track("dip", up, r - 1, DECK_H, "brass", kinds=kinds(l2=LAY), off=GRATE)
    # layouts 1 and 2: the drop pipe at the front bridge's rail (surviving)
    # and its run across the floor to the pump's own pipe (to lay)
    low = kinds(l1=LAY, l2=LAY)
    f, r = DROP
    track("drop", f, r - 1, DECK_H, "copper", kinds=low, off=GRATE)
    for h in range(DECK_H + 1, 0, -1):
        built("drop", f, r, h, kinds(l1=KEPT, l2=KEPT))
    for i, (f, r) in enumerate(RUN):
        track("run", f, r, 0, "brass" if i < 4 else "copper", kinds=low)
    # riser 2: surviving pipe in layout 0 only; its foot is the last
    # length of the floor run in the others
    f, r, _ = RISERS[1]
    for h in range(DECK_H + 1, 1, -1):
        built("riser 2", f, r, h, kinds(l0=KEPT))
    out.append(
        Length(
            "riser 2",
            fr.at(f, r, 1),
            fr.at(f, r, 0),
            "copper",
            kinds=kinds(l0=KEPT, l1=LAY, l2=LAY),
        )
    )
    engine = fr_of(fr, tunnels.engine_cells(layout.TUNNELS[dome.index])[1, 0])
    for f in range(RISERS[1][0] + 1, engine[0]):
        built("door", f, DOOR_FEED_R, 1)
    return tuple(out)


def fr_of(fr: Frame, cell: Cell) -> tuple[int, int]:
    """a cell's place in a frame: forward and right of the middle"""
    dx, dz = cell[0] - fr.origin[0], cell[2] - fr.origin[2]
    return (
        dx * fr.forward[0] + dz * fr.forward[1],
        dx * fr.right[0] + dz * fr.right[1],
    )


@cache
def neighbours(dome: Dome) -> tuple[tuple[int, ...], ...]:
    """for each length, the lengths it touches (face to face)"""
    at = {ln.cell: i for i, ln in enumerate(lengths(dome))}
    return tuple(
        tuple(
            at[x + dx, y + dy, z + dz]
            for dx, dy, dz in rooms.FACES
            if (x + dx, y + dy, z + dz) in at
        )
        for x, y, z in (ln.cell for ln in lengths(dome))
    )


def part(dome: Dome, *names: str) -> list[int]:
    """the numbers of the lengths of these parts, in the list's order"""
    return [i for i, ln in enumerate(lengths(dome)) if ln.part in names]


def source(dome: Dome) -> int:
    """the length at the chest's outlet, where the steam starts"""
    return part(dome, "chest")[0]


def sink(dome: Dome) -> int:
    """the length against the pump engine: its intake"""
    return part(dome, "door")[-1]


def steam(
    dome: Dome, laid: Iterable[int], along: bool, layout: int = 0
) -> dict[int, int]:
    """
    The rule of steam, as the pack works it out: the distance from the
    chest of every length that steam can come to through laid pipe.
    ``laid``: the lengths with pipe in them (a layout's surviving ones
    always have); ``along``: how the Great Gear lies; ``layout``: which
    of the main's layouts is drawn. A length is lit if its distance is no
    more than ``n``.
    """
    all_lengths = lengths(dome)
    line = ALONG if along else ACROSS
    laid = set(laid)
    there = {
        i
        for i, ln in enumerate(all_lengths)
        if (ln.kept(layout) or (ln.lays(layout) and i in laid)) and ln.line in (0, line)
    }
    start = source(dome)
    if start not in there:
        return {}
    found, edge = {start: 1}, deque([start])
    while edge:
        i = edge.popleft()
        for j in neighbours(dome)[i]:
            if j in there and j not in found:
                found[j] = found[i] + 1
                edge.append(j)
    return found


def line_to_pump(dome: Dome, along: bool, layout: int = 0) -> list[int]:
    """the shortest line from the chest to the pump with every length of
    a layout laid: the short way over the Great Gear (``along``), or the
    way round the gallery. In order from the chest; empty if there is
    none"""
    everything = range(len(lengths(dome)))
    found = steam(dome, everything, along, layout)
    at = sink(dome)
    if at not in found:
        return []
    line = [at]
    while found[line[-1]] > 1:
        line.append(
            next(
                j
                for j in neighbours(dome)[line[-1]]
                if found.get(j) == found[line[-1]] - 1
            )
        )
    return line[::-1]


def slack(level: int) -> int:
    """the lengths of steam to spare over the short way at a level: at
    the tuned level 4; none at the top"""
    timer = game.scaled(level)["#diff.timer"]
    spare = (timer - 50) // 10 - 1
    if timer > 100:
        spare = (timer - 100) * 35 // 100 + 4
    return max(spare, 0)


def scaled(level: int, layout: int = 0) -> dict[str, int]:
    """the room's value at a level, as the function ``scale`` works it
    out: how many lengths the steam reaches, which is the layout's short
    way and the level's ``slack``. In layout 0 that is enough at levels 1
    and 2 for the way round the gallery, and the clutch is a short cut;
    in the others the way round is never within reach"""
    return {"n": ROUTES[layout] + slack(level)}


def layout_blocks(dome: Dome, layout: int) -> dict[Cell, str]:
    """what a layout makes of the cells that differ between layouts, as
    the function ``layout/<k>`` sets them: cell -> block (air too), with
    no pipe laid"""
    out: dict[Cell, str] = {}
    for ln in lengths(dome):
        if not ln.varies:
            continue
        kind = ln.kinds[layout]
        out[ln.cell] = f"{BUILT}[lit=false]" if kind == KEPT else AIR
        if not kind:
            out[ln.cell] = ln.gone
        if ln.on is not None:
            out[ln.on] = TRACK[ln.metal] if kind == LAY else ln.off
    return out


# ---------------------------------------------------------------- the room


@dataclass(frozen=True)
class Room:
    """where the Gearworks' working parts are"""

    frame: Frame
    post: fittings.Post  # the clutch console
    lever: Cell
    lever_off: str
    clutch_lamps: tuple[Cell, Cell]
    gear_track: dict[int, tuple[tuple[Cell, str], ...]]  # line -> (cell, track)
    intake: tuple[Cell, ...]  # its lamps, in the floor
    lectern: Cell
    bays: dict[str, Cell]  # the plates, by metal
    recall: tuple[int, int, int]  # the recall post: f, r, side
    board: Cell  # the steam board (a text display) is in this cell
    plaque_sign: Cell  # the plaque's third sign, which names ``n``
    chimney: Cell  # where the chest's steam rises
    # the decoration (no part of the puzzle)
    lights: tuple[Cell, ...]  # the running lights, in order round the ring
    teeth: tuple[tuple[Cell, ...], tuple[Cell, ...]]  # the gear's, in two sets
    pinions: tuple[tuple[Cell, ...], tuple[Cell, ...]]
    tappets: fittings.Machine


def gear_cells() -> set[tuple[int, int]]:
    """the Great Gear's disc (f, r)"""
    span = range(-LANE, LANE + 1)
    return {(f, r) for f in span for r in span if f * f + r * r <= GEAR_R2}


def tooth_cells() -> list[tuple[int, int]]:
    """the Great Gear's teeth (f, r), in order round it: the cells just
    outside the disc, clear of the four bridges"""
    span = range(-LANE, LANE + 1)
    found = [
        (f, r)
        for f in span
        for r in span
        if GEAR_R2 < f * f + r * r <= TEETH_R2 and min(abs(f), abs(r)) >= 3
    ]
    return sorted(found, key=_angle)


def _angle(cell: tuple[int, int]) -> float:
    return math.atan2(cell[1], cell[0])


def light_cells() -> list[tuple[int, int]]:
    """the running lights (f, r), in order round the bearing ring: the
    sixteen cells of the ring under the gear beside the four spokes"""
    a = GEAR_REACH
    found = [(s * a, t * k) for s in (-1, 1) for t in (-1, 1) for k in (1, 2)]
    found += [(t * k, s * a) for s in (-1, 1) for t in (-1, 1) for k in (1, 2)]
    return sorted(found, key=_angle)


def pinion_cells(side: int) -> tuple[list[tuple[int, int, int]], ...]:
    """a pinion (f, r, h) in two sets of cells that swap colours: an
    upright wheel between the piers on one side, a hub, a rim and four
    tips"""
    r = side * 5
    cells = [(df, r, 3 + dh) for df in (-1, 0, 1) for dh in (-1, 0, 1) if df or dh]
    cells += [(2, r, 3), (-2, r, 3), (0, r, 1), (0, r, 5)]
    return (
        [c for c in cells if (c[0] + c[2]) % 2 == 0],
        [c for c in cells if (c[0] + c[2]) % 2],
    )


def lever_block(fr: Frame, on: bool = False) -> str:
    return fittings.lever(fr.facing(-1, 0), on)


CLUTCH_SIGN = ("CLUTCH", "Great Gear", "Pull to put", "it in line.")


@cache
def room(dome: Dome) -> Room:
    fr = frame(dome)
    cf, cr = CLUTCH
    post = fittings.input_post(
        fr.at(cf, cr, WALK_H + 1),
        fr.facing(-1, 0),
        lever_block(fr),
        CLUTCH_SIGN,
        "CLUTCH",
        (ENTITY_TAG,),
    )
    gear_track: dict[int, list[tuple[Cell, str]]] = {ACROSS: [], ALONG: []}
    for ln in lengths(dome):
        if ln.line and ln.on:
            gear_track[ln.line].append((ln.on, TRACK[ln.metal]))
    pf, pr = PLAQUE
    hf, hr = CHEST
    teeth = [fr.at(f, r, DECK_H) for f, r in tooth_cells()]
    sets = [pinion_cells(side) for side in (-1, 1)]
    return Room(
        frame=fr,
        post=post,
        lever=post.input,
        lever_off=lever_block(fr),
        clutch_lamps=(fr.at(cf, cr - 1, WALK_H + 2), fr.at(cf, cr + 1, WALK_H + 2)),
        gear_track={line: tuple(cells) for line, cells in gear_track.items()},
        intake=tuple(fr.at(f, r, 0) for f, r in INTAKE),
        lectern=fr.at(*LECTERN, 1),
        bays={metal: fr.at(f, r, 1) for metal, (f, r) in BAYS.items()},
        recall=RECALL,
        board=fr.at(hf, hr, WALK_H - 1),
        plaque_sign=fr.at(pf - 1, pr + 1, 2),
        chimney=fr.at(hf, hr, WALK_H - 2),
        lights=tuple(fr.at(f, r, DECK_H - 1) for f, r in light_cells()),
        teeth=(tuple(teeth[0::2]), tuple(teeth[1::2])),
        pinions=(
            tuple(fr.at(*c) for one in sets for c in one[0]),
            tuple(fr.at(*c) for one in sets for c in one[1]),
        ),
        tappets=fittings.torch_clock(fr, *TAPPETS, h=1, side=1, pistons=True),
    )


def plaque_signs(n: int) -> tuple[tuple[str, ...], ...]:
    """the plaque's three signs; the third names how far the steam reaches"""
    return (
        ("GEARWORKS", "Steam Main", "", "Mend the main."),
        ("Lay pipe on", "the track from", "the steam chest", "to the pump."),
        ("Steam reaches", f"{n} lengths.", "Find the", "short way."),
    )


#: a line of chat for whoever comes in: what the layout drawn has done
DAMAGE = (
    "The main is off its track from the chest to the pump. Both risers still stand.",
    "The riser by the steam chest is torn off its pillar below the elbow: "
    "its pipe grips the pillar's rough face. A ladder goes up beside it. "
    "The riser by the far door is gone.",
    "The back bridge's span is down: the old main dips to the floor there "
    "and climbs again, and the steam must follow it. The riser by the far "
    "door is gone.",
)

LOG_TITLE, LOG_AUTHOR = "Gearworks log", "O. Finch"
LOG_PAGES = [
    "Gearworks log\nO. Finch, Chief Engineer\n\nThis room was my answer to the "
    "Engine. Every pump takes its speed from the Great Gear, and the Great "
    "Gear takes it from me. That was the idea.",
    "Last night it pulled its own clutch. The gear swung out of line and tore "
    "the main off the track.\n\nThen a cog came down through the gallery. "
    "Marsh had been standing there a minute before. It waited until he had "
    "stepped clear. I did not see that then.",
    "To mend the main:\n\n1. Pipe and a wrench from the rack. The pipe grips "
    "the rough track and nothing else.\n\n2. Chest to pump, the short way. "
    "Steam only reaches so far.\n\n3. The clutch is on the catwalk. Put the "
    "gear back in line.",
    "With a mate: one takes brass pipe, one copper.\n\nI have sent Marsh up in "
    "the lift. I am going on to the Cargo Hold while the tunnel is dry.\n\n"
    "It did not break the track. It only took the pipe. I think it wants us "
    "to follow.\n\nO. F.",
]


def logbook(fr: Frame) -> str:
    return fittings.lectern_with_book(
        fr.facing(-1, 0), LOG_TITLE, LOG_AUTHOR, LOG_PAGES
    )


def board_text(n: int, far: int = 0, spent: bool = False) -> str:
    """the steam board's text (a list of components), as ``board`` writes it"""
    if spent:
        return (
            f'[{{text:"STEAM SPENT AT {n} LENGTHS\\n",color:"red"}},'
            '{text:"the pump not reached",color:"red"}]'
        )
    return (
        f'[{{text:"STEAM REACHES {n} LENGTHS\\n",color:"gold"}},'
        f'{{text:"filled {far}",color:"yellow"}}]'
    )


def pipe_item(kind: str) -> str:
    """the pipe a player is lent: ``both`` metals (solo), or one of them.
    What it sticks to is left in its tooltip: it is a hint"""
    metals = TRACK.values() if kind == "both" else (TRACK[kind],)
    listed = ",".join(f'"{m}"' for m in metals)
    names = {"both": "Steam pipe", "brass": "Brass-flange pipe"}
    name = names.get(kind, "Copper-flange pipe")
    item = (
        f"{PIPE}[minecraft:can_place_on={{blocks:[{listed}]}},"
        f"minecraft:custom_name={snbt(name)}]"
    )
    return fittings.lent(item, KEYS[kind])


def wrench_item() -> str:
    """the wrench: it breaks pipe laid by hand and nothing else"""
    item = (
        f'{WRENCH}[minecraft:can_break={{blocks:"{PIPE}"}},minecraft:unbreakable={{}},'
        f"minecraft:custom_name={snbt('Pipe wrench')}]"
    )
    return fittings.lent(item, KEYS["wrench"])


# -------------------------------------------------------------- the blocks


@dataclass
class Blocks:
    """every block the room is made of, as built and as ``reset`` leaves it"""

    floor: dict[Cell, str] = field(default_factory=dict)  # relaid floor
    solid: dict[Cell, str] = field(default_factory=dict)
    attached: dict[Cell, str] = field(default_factory=dict)  # need a support
    clear: set[Cell] = field(default_factory=set)  # air, to be kept so
    #: cells whose block's state changes by itself (a clock's dust, its
    #: repeaters, its lamps): the same block always, in whatever state
    moving: set[Cell] = field(default_factory=set)
    #: cells the decoration steps between two blocks: cell -> the two
    either: dict[Cell, tuple[str, str]] = field(default_factory=dict)
    #: cells a moving part passes through (a piston's head)
    swept: set[Cell] = field(default_factory=set)
    #: the cells of the puzzle: what play reads or changes, and the fittings
    puzzle: set[Cell] = field(default_factory=set)

    def everything(self) -> dict[Cell, str]:
        return {**self.floor, **self.solid, **self.attached}

    def used(self) -> set[Cell]:
        return set(self.everything()) | self.clear | self.swept

    def put(self, cell: Cell, block: str, attached: bool = False) -> None:
        """a block where there must be none yet"""
        if cell in self.used():
            raise ValueError(f"cell {cell} given two blocks")
        (self.attached if attached else self.solid)[cell] = block

    def fit(self, cell: Cell, block: str, attached: bool = False) -> None:
        """a block of a run (a deck, a kerb, a rail) wherever something
        that was put before it has not taken the cell"""
        if cell not in self.used():
            (self.attached if attached else self.solid)[cell] = block


def name(block: str) -> str:
    """a block without its states and NBT"""
    return rooms.name(block)


def rod(way: str) -> str:
    return f"{ROD}[facing={way}]"


def cog_cells() -> list[tuple[int, int, int, bool]]:
    """the fallen cog (f, r, h, on its rim): a wheel on edge, jammed
    through the left side of the gallery"""
    f, mid, high = COG
    return [
        (f, mid + dr, high + dh, dr * dr + dh * dh >= 8)
        for dr in range(-3, 4)
        for dh in range(-3, 4)
        if dr * dr + dh * dh <= 10
    ]


def _puzzle(b: Blocks, dome: Dome) -> None:
    """the blocks play reads or changes, and the room's fittings"""
    place = room(dome)
    fr = place.frame
    back = fr.facing(-1, 0)

    # the main as layout 0 has it: the track where pipe is to be laid, air
    # over it; the surviving pipe, dark; of the other layouts' lengths the
    # bed and the room for them (the gallery's own rail and kerb stand
    # where a standpipe will come through: ``Length.gone``)
    for ln in lengths(dome):
        if ln.kept():
            b.put(ln.cell, f"{BUILT}[lit=false]")
        elif ln.lays() or ln.gone == AIR:
            b.clear.add(ln.cell)
        if ln.on is None:
            continue
        block = TRACK[ln.metal] if ln.lays() else ln.off
        if ln.line == ALONG:
            block = CUT  # as found: across
        if ln.on[1] == dome.floor_y:
            b.floor[ln.on] = block
        else:
            b.put(ln.on, block)
    # a pillar behind each riser, the floor under the run to the pump
    for f, r, side in RISERS:
        for h in range(1, DECK_H + 2):
            if (cell := fr.at(f, r + side, h)) not in b.used():
                b.put(cell, CHISELED if h in (1, DECK_H) else COPPER)
    for i in part(dome, "door"):
        x, y, z = lengths(dome)[i].cell
        b.floor[x, y - 1, z] = CUT
    # riser 1's pillar in a cage of grating, which closes the pillar's
    # other faces (layout 1 makes track of it), and a ladder up the cage
    # beside the riser (grating, not copper: the steam board is seen
    # through it from the riser's foot); a timber under each length of
    # track across a bridge's deck
    for f, r, top in CAGE:
        for h in range(1, top + 1):
            b.put(fr.at(f, r, h), GRATE)
    f, r = LADDER_1
    for h in range(2, DECK_H + 2):
        b.put(fr.at(f, r, h), f"minecraft:ladder[facing={fr.facing(0, 1)}]", True)
    for ln in lengths(dome):
        if ln.on is not None and ln.off == GRATE:
            b.put((ln.on[0], ln.on[1] - 1, ln.on[2]), TIMBER)
    b.put(fr.at(0, 0, DECK_H), CHISELED)  # the hub's seat

    # the intake's lamps, in the floor beside the pump engine
    for cell in place.intake:
        b.floor[cell] = CHISELED

    # the clutch console, in the catwalk's front rail
    for cell, block in place.post.solid.items():
        b.put(cell, block)
    for cell, block in place.post.attached.items():
        b.put(cell, block, attached=True)
    for cell in place.clutch_lamps:
        b.put(cell, f"{LAMP}[lit=false]")

    # the plaque, the logbook, the recall button
    solid, attached = fittings.plaque_blocks(
        fr, *PLAQUE, signs=plaque_signs(scaled(game.DEFAULT_LEVEL)["n"])
    )
    for cell, block in solid.items():
        b.put(cell, block)
    for cell, block in attached.items():
        b.put(cell, block, attached=True)
    b.put(place.lectern, logbook(fr))
    solid, attached = fittings.recall_post_blocks(fr, *place.recall)
    for cell, block in solid.items():
        b.put(cell, block)
    for cell, block in attached.items():
        b.put(cell, block, attached=True)

    # the pipe store: a rack with a bay each side of its sign (the plates
    # are worked in the duo form only)
    f, mid = STORE
    for dr in (-2, -1, 0, 1, 2):
        ends = abs(dr) == 2
        b.put(fr.at(f, mid + dr, 1), CUT)
        b.put(fr.at(f, mid + dr, 2), rod(fr.facing(0, 1)) if ends else CUT)
        b.put(fr.at(f, mid + dr, 3), GRATE if ends or not dr else CUT)
    b.put(
        fr.at(f - 1, mid, 2),
        fittings.wall_sign(
            back, "PIPE STORE", "Pipe grips the", "rough track", "only."
        ),
        attached=True,
    )
    for metal, cell in place.bays.items():
        x, y, z = cell
        b.floor[x, y - 1, z] = BRASS
        b.put(cell, PLATE, attached=True)
        b.put(
            (x, y + 2, z),
            fittings.wall_sign(
                back, metal.upper(), "pipe bay", "Two engineers:", "one each."
            ),
            attached=True,
        )
    b.puzzle = b.used() | set(b.floor)


def _gear(b: Blocks, dome: Dome) -> None:
    """the Great Gear on its piers, the bearing ring and its running
    lights, the pinions"""
    place = room(dome)
    fr = place.frame
    # the spokes under the gear's two lines (they also close the underside
    # of its track), then the disc and its teeth
    reach = GEAR_REACH
    for a in range(-reach, reach + 1):
        b.fit(fr.at(a, 0, DECK_H - 1), CUT)
        if abs(a) < reach:  # (a pinion's tip closes the end of the other)
            b.fit(fr.at(0, a, DECK_H - 1), CUT)
    for f, r in gear_cells():
        b.fit(fr.at(f, r, DECK_H), CUT)
    for i, cells in enumerate(place.teeth):
        for cell in cells:
            b.put(cell, TOOTH[i])
            b.either[cell] = TOOTH
    # four piers, and the bearing ring they carry
    for sf in (-1, 1):
        for sr in (-1, 1):
            for f in (3, 4):
                for r in (3, 4):
                    for h in range(1, DECK_H):
                        top = h == DECK_H - 1
                        b.put(fr.at(sf * f, sr * r, h), CHISELED if top else CUT)
    for cell in place.lights:
        b.put(cell, CUT)
        b.either[cell] = (CUT, GLOW)
    # the pinions, upright between the side piers
    for i, cells in enumerate(place.pinions):
        for cell in cells:
            b.put(cell, TOOTH[i])
            b.either[cell] = TOOTH
    for side in (-1, 1):
        b.put(fr.at(0, side * 5, 3), CHISELED)
    for f, r in gear_cells():
        if 20 <= f * f + r * r:
            b.fit(fr.at(f, r, DECK_H - 1), EXPOSED)


def _gallery(b: Blocks, dome: Dome) -> None:
    """the gallery: the fallen cog, the ring walk and its four bridges,
    the stairs up to it and the columns under it"""
    fr = room(dome).frame
    right, left = fr.facing(0, 1), fr.facing(0, -1)
    # the fallen cog first: it has taken a piece out of the ring
    for f, r, h, rim in cog_cells():
        if h >= 1:
            cell = fr.at(f, r, h)
            if cell in b.clear:  # (never: the track is torn out here)
                raise ValueError(f"the fallen cog is on the main at {cell}")
            b.put(cell, OLD_RIM if rim else OLD)
    # the two stairs from the floor, a landing each outside the ring
    for f0, r0, way in FLOOR_STAIRS:
        up = right if way > 0 else left
        last = r0 + way * (DECK_H - 1)
        for f in (f0, f0 + 1):
            for i in range(DECK_H):
                b.put(
                    fr.at(f, r0 + way * i, 1 + i), f"{STAIRS}[facing={up},half=bottom]"
                )
            for k in (1, 2):
                b.put(fr.at(f, last + way * k, DECK_H), GRATE)
            b.put(fr.at(f, last + way * 3, DECK_H + 1), BARS)
        outer = f0 - 1 if f0 < 0 else f0 + 2
        for k in (1, 2):
            b.put(fr.at(outer, last + way * k, DECK_H + 1), BARS)
    # at the back bridge's gear end, where the steam first stops: the clutch
    b.put(
        fr.at(-GEAR_REACH - 1, 2, DECK_H + 1),
        fittings.standing_sign(
            fr.facing(-1, 0), "GREAT GEAR", "out of line.", "CLUTCH:", "catwalk above."
        ),
        attached=True,
    )
    # the bridges: a deck three wide with the track down its middle, a
    # timber under the track, a kerb and a rail each side
    span = range(GEAR_REACH + 1, LANE)
    for a in span:
        for sign in (-1, 1):
            for swap in (False, True):
                for w in (-2, -1, 0, 1, 2):
                    f, r = (w, sign * a) if swap else (sign * a, w)
                    if abs(w) == 2 and a < KERB_IN:
                        b.fit(fr.at(f, r, DECK_H), TIMBER)
                        b.fit(fr.at(f, r, DECK_H + 1), BARS)
                    elif abs(w) == 1:
                        b.fit(fr.at(f, r, DECK_H), GRATE)
                    elif w == 0:
                        b.fit(fr.at(f, r, DECK_H - 1), TIMBER)
    # the ring: three lanes of grating, the inner one the track's; a
    # timber under the track; a kerb and a rail inside and out
    gaps = set()  # where the outer rail lets a stair's landing in
    for f0, r0, way in FLOOR_STAIRS:
        edge = -KERB_OUT if f0 < 0 else KERB_OUT
        last = r0 + way * (DECK_H - 1)
        gaps |= {(edge, last + way), (edge, last + 2 * way)}
    for f in range(-KERB_OUT, KERB_OUT + 1):
        for r in range(-KERB_OUT, KERB_OUT + 1):
            lane = max(abs(f), abs(r))
            if lane == KERB_IN:
                on_bridge = min(abs(f), abs(r)) <= 1
                b.fit(fr.at(f, r, DECK_H), CUT)
                if not on_bridge:
                    b.fit(fr.at(f, r, DECK_H + 1), BARS)
            elif lane == LANE:
                b.fit(fr.at(f, r, DECK_H), CUT)  # (where the track is torn out)
                b.fit(fr.at(f, r, DECK_H - 1), TIMBER)
            elif LANE < lane < KERB_OUT:
                b.fit(fr.at(f, r, DECK_H), GRATE)
            elif lane == KERB_OUT:
                b.fit(fr.at(f, r, DECK_H), TIMBER)
                if (f, r) not in gaps:
                    b.fit(fr.at(f, r, DECK_H + 1), BARS)
    # columns under the middle lane, lanterns under the outer kerb
    mid = LANE + 1
    for a, c in ((mid, mid), (mid, 10), (10, mid)):
        for sf in (-1, 1):
            for sr in (-1, 1):
                for h in range(1, DECK_H):
                    b.put(fr.at(sf * a, sr * c, h), rod("up"))
    for a, c in ((KERB_OUT, 8), (8, KERB_OUT), (KERB_IN, 8), (8, KERB_IN)):
        for sf in (-1, 1):
            for sr in (-1, 1):
                b.fit(fr.at(sf * a, sr * c, DECK_H - 1), LANTERN, attached=True)


def _catwalk(b: Blocks, dome: Dome) -> None:
    """the catwalk across the dome over the gear, the stair up to it from
    the gallery's left side and the ladder from its right"""
    fr = room(dome).frame
    ahead = fr.facing(1, 0)
    sf, sr = CATWALK_STAIR
    rise = WALK_H - DECK_H
    # the stair, in the ring's outer lane, a rail beside its upper steps
    for i in range(rise):
        b.put(
            fr.at(sf + i, sr, DECK_H + 1 + i), f"{STAIRS}[facing={ahead},half=bottom]"
        )
        b.put(fr.at(sf + i, sr - 1, DECK_H + 2 + i), BARS)  # (the dome's side)
        if i >= 2:
            b.put(fr.at(sf + i, sr + 1, DECK_H + 2 + i), BARS)
    top = sf + rise  # the landing, in the line of the catwalk's back rail
    b.put(fr.at(top, sr, WALK_H), GRATE)
    b.clear |= {fr.at(top, sr, WALK_H + 1), fr.at(top, sr, WALK_H + 2)}
    # the ladder up a mast to a gap in the front rail
    lf, lr = LADDER
    for h in range(DECK_H + 1, WALK_H + 1):
        b.put(fr.at(lf, lr + 1, h), CUT)
        b.put(fr.at(lf, lr, h), f"minecraft:ladder[facing={fr.facing(0, -1)}]", True)
    b.clear |= {fr.at(lf, lr, WALK_H + 1), fr.at(lf, lr, WALK_H + 2)}
    # the deck three wide, a timber and a rail each side and across each end
    end = KERB_OUT
    for r in range(-end, end + 1):
        for f in (-2, -1, 0, 1, 2):
            edge = abs(f) == 2 or abs(r) == end
            b.fit(fr.at(f, r, WALK_H), TIMBER if edge else GRATE)
            if edge:
                b.fit(fr.at(f, r, WALK_H + 1), BARS)
    # masts from the gallery's outer lane to its four corners
    for f, r in ((-2, LANE + 2), (2, -LANE - 2), (-2, -LANE - 2)):
        for h in range(DECK_H + 1, WALK_H):
            b.fit(fr.at(f, r, h), rod("up"))


def _floor(b: Blocks, dome: Dome) -> None:
    """the engine floor: the aisle, the steam chest, the tappets in their
    cage, the tanks"""
    place = room(dome)
    fr = place.frame
    back = fr.facing(-1, 0)
    cells = domes.dome_cells(dome)
    lights = domes.light_cells(dome)[0]
    # (the mouths' sills are the doors' copper frames, laid by the tunnels)
    sills = {c for t in domes.touching(dome) for c in domes.frame_cells(dome, t)}
    # the aisle from door to door: blackstone, a line of copper down it
    for f in range(-dome.radius, dome.radius + 1):
        for r in (-2, -1, 0, 1, 2):
            cell = fr.at(f, r, 0)
            if cell in cells.floor and cell not in lights and cell not in sills:
                b.floor.setdefault(cell, CUT if r == 0 else STONE)
    # the steam chest: a tank with two fires in its face, an outlet
    # towards the track, a chimney up through the court
    f, r = CHEST
    for df in (-1, 0, 1):
        for dr in (-1, 0, 1):
            for h in (1, 2, 3, 4):
                corner = df and dr
                b.put(fr.at(f + df, r + dr, h), CUT if corner or h == 4 else COPPER)
    for dr in (-1, 0):
        b.solid[fr.at(f - 1, r + dr, 1)] = (
            f"minecraft:furnace[facing={back},lit=true]{LOCK}"
        )
    b.solid[fr.at(f, r + 1, 1)] = CHISELED
    for h in range(5, WALK_H - 2):
        b.put(fr.at(f, r, h), CUT)
    b.put(place.chimney, GRATE)
    b.clear.add(place.board)
    # the tappets: a torch clock that works two plain pistons, lamps under
    # its dust, in a cage with a grating lid
    machine = place.tappets
    b.floor |= machine.bed
    for cell, block in machine.solid.items():
        b.put(cell, block)
    for cell, block in machine.attached.items():
        b.put(cell, block, attached=True)
        if TAPPET_LAMPS and "redstone_wire" in block:
            under = (cell[0], cell[1] - 1, cell[2])
            b.floor[under] = f"{LAMP}[lit=false]"
            b.moving.add(under)
    b.swept |= machine.moving - b.used()
    b.moving |= set(machine.attached) | set(machine.pistons)
    tf, tr = TAPPETS
    for f in range(tf - 3, tf + 4):
        for r in range(tr - 2, tr + 3):
            if f in (tf - 3, tf + 3) or r in (tr - 2, tr + 2):
                for h in (1, 2):
                    b.put(fr.at(f, r, h), BARS)
            b.put(fr.at(f, r, 3), GRATE)
    # the tanks against the glass, a pipe from each to the gallery's kerb
    for f, r in TANKS:
        side = 1 if r > 0 else -1
        for df in (0, 1, 2):
            for dr in (0, 1, 2):
                for h in range(1, 7):
                    b.put(fr.at(f + df, r + dr, h), CUT if h in (1, 6) else WEATHERED)
                b.put(fr.at(f + df, r + dr, 7), f"{SLAB}[type=bottom]")
        near = r - 1 if side > 0 else r + 3
        for pr in range(near, side * KERB_OUT, -side):
            b.put(fr.at(f + 1, pr, DECK_H), rod(fr.facing(0, side)))


@cache
def room_blocks(dome: Dome) -> Blocks:
    """the Gearworks' blocks as built and as ``reset`` leaves them: no pipe
    laid, the Great Gear across, the clutch out. (Cached: do not change
    what it gives.)"""
    b = Blocks()
    _puzzle(b, dome)
    _gear(b, dome)
    _gallery(b, dome)
    _catwalk(b, dome)
    _floor(b, dome)
    return b


def dressing(dome: Dome) -> dict[Cell, str]:
    """the blocks that are no part of the puzzle"""
    b = room_blocks(dome)
    return {c: block for c, block in b.everything().items() if c not in b.puzzle}


# -------------------------------------------------------- the offline checks

#: what stands on or hangs from a block and is still in the way
IN_THE_WAY = ("minecraft:lantern",)


def walks(dome: Dome) -> dict[str, Cell]:
    """where a player must be able to walk to from the entrance, by name:
    the cell their feet are in"""
    place = room(dome)
    fr = place.frame
    up, top = DECK_H + 1, WALK_H + 1
    lx, ly, lz = place.lever
    targets = {
        "the way out": fr.at(dome.radius - 3, 0, 1),
        "the plaque": fr.at(PLAQUE[0] - 2, PLAQUE[1], 1),
        "the logbook": fr.at(LECTERN[0] - 1, LECTERN[1], 1),
        "the pipe store": fr.at(STORE[0] - 2, STORE[1], 1),
        "the steam chest's outlet": fr.at(CHEST_FEED[0][0] + 1, CHEST_FEED[0][1], 1),
        "the foot of riser 1": fr.at(CHEST_FEED[-1][0], CHEST_FEED[-1][1] + 1, 1),
        "the tappets": fr.at(TAPPETS[0], TAPPETS[1] + 3, 1),
        "the intake": fr.at(INTAKE[1][0], INTAKE[1][1] + 1, 1),
        "the run to the pump": fr.at(16, DOOR_FEED_R - 1, 1),
        "the gallery, back": fr.at(-LANE - 1, -2, up),
        "the gallery, right": fr.at(0, LANE + 1, up),
        "the gallery, front": fr.at(LANE + 1, 2, up),
        "the gallery, left": fr.at(0, -LANE - 1, up),
        "past the fallen cog": fr.at(COG[0], -LANE - 2, up),
        "the back bridge": fr.at(-8, 1, up),
        "the front bridge": fr.at(8, -1, up),
        "the left bridge": fr.at(1, -8, up),
        "the right bridge": fr.at(-1, 8, up),
        "the Great Gear": fr.at(-2, 2, up),
        "the head of stair 1": fr.at(FLOOR_STAIRS[0][0], LANE + 1, up),
        "the head of stair 2": fr.at(FLOOR_STAIRS[1][0], -LANE - 1, up),
        "the clutch": (lx, ly - 1, lz),
        "the catwalk's right end": fr.at(0, LANE + 2, top),
    }
    for metal, cell in place.bays.items():
        targets[f"the {metal} bay"] = cell
    return targets


def blocks_in(dome: Dome, layout: int = 0) -> dict[Cell, str]:
    """every block above the floor as a layout has the room, no pipe laid"""
    b = room_blocks(dome)
    out = {**b.solid, **b.attached}
    for cell, block in layout_blocks(dome, layout).items():
        if cell in b.floor:
            continue
        if block == AIR:
            out.pop(cell, None)
        else:
            out[cell] = block
    return out


def solid_in(dome: Dome, layout: int = 0) -> set[Cell]:
    """the cells of a layout's blocks a player can stand on"""
    return set(blocks_in(dome, layout)) - set(room_blocks(dome).attached)


def blocked_in(dome: Dome, layout: int = 0) -> set[Cell]:
    """the cells a player cannot be in, in a layout with no pipe laid"""
    b = room_blocks(dome)
    blocked = solid_in(dome, layout) | b.swept
    return blocked | {c for c, block in b.attached.items() if name(block) in IN_THE_WAY}


def ladders(dome: Dome) -> dict[Cell, str]:
    """the room's ladders: cell -> the way each faces (off its wall)"""
    return {
        c: block.partition("facing=")[2].partition("]")[0]
        for c, block in room_blocks(dome).attached.items()
        if name(block) == "minecraft:ladder"
    }


def pipe_states(dome: Dome, layout: int = 0) -> dict[str, set[int]]:
    """the states of the main a walk is checked in: none laid, and every
    length of the layout laid with the Great Gear each way"""
    every = lengths(dome)
    return {
        "no pipe laid": set(),
        "all pipe laid, the gear across": {
            i for i, ln in enumerate(every) if ln.lays(layout) and ln.line != ALONG
        },
        "all pipe laid, the gear along": {
            i for i, ln in enumerate(every) if ln.lays(layout) and ln.line != ACROSS
        },
    }


def walk_problems(dome: Dome, more: Iterable[Cell] = (), layout: int = 0) -> list[str]:
    """
    Every place of ``walks`` can be walked to from the entrance, in a
    layout with no pipe laid and with all of it laid (pipe is a block a
    player steps over): feet and head in free cells with something to
    stand on, a step level or one up or down. The two forms are the same
    room block for block. The ladders are left out: a player who cannot
    use them has the stairs. ``more``: cells to take as full as well (for
    trying the check).
    """
    solid = solid_in(dome, layout) | set(more)
    blocked = blocked_in(dome, layout) | set(more)
    problems = []
    for state, laid in pipe_states(dome, layout).items():
        pipe = {lengths(dome)[i].cell for i in laid}
        problems += [
            f"{LAYOUTS[layout]}, {state}: {p}"
            for p in rooms.walk_problems(
                dome, solid | pipe, walks(dome), blocked | pipe
            )
        ]
    return problems


def sights(dome: Dome) -> tuple[dict[str, Cell], dict[str, Cell]]:
    """what the puzzle wants seen (eyes, targets): the steam board from
    where pipe is laid and from the clutch"""
    spots = walks(dome)
    names = ("the foot of riser 1", "the gallery, back", "the back bridge")
    names += ("the Great Gear", "the front bridge", "the gallery, front", "the clutch")
    return {n: spots[n] for n in names}, {"the steam board": room(dome).board}


def sight_problems(dome: Dome, more: Iterable[Cell] = ()) -> list[str]:
    """the steam board is in sight from where the main is laid, the Great
    Gear's hub from the clutch, and the far door's window from the
    entrance (grating, bars and pipes count as clear)"""
    b = room_blocks(dome)
    blocks = {**b.solid, **dict.fromkeys(more, COPPER)}
    eyes, targets = sights(dome)
    problems = rooms.sight_problems(blocks, eyes, targets)
    hub = lengths(dome)[part(dome, "hub")[0]].cell
    problems += rooms.sight_problems(
        blocks, {"the clutch": eyes["the clutch"]}, {"the Great Gear's hub": hub}
    )
    return problems + rooms.window_problems(dome, blocks)


def stray_cells(dome: Dome, layout: int | None = None) -> set[Cell]:
    """the cells pipe could be stuck in that are no length of the main
    (or a length of the other metal: in the duo form a face of brass
    would take brass pipe): the open faces of a block of track other than
    into a length the layout lays on that metal, with the Great Gear
    either way, in one layout or in all. There must be none (the room
    closes every such face), so no function has to clear them"""
    every = lengths(dome)
    cells = domes.dome_cells(dome)  # (under the floor is ground)
    found = set()
    for k in range(len(LAYOUTS)) if layout is None else (layout,):
        full = set(blocks_in(dome, k)) | set(cells.floor)
        for line in (ACROSS, ALONG):
            mine = {ln.cell: ln for ln in every if ln.lays(k) and ln.line in (0, line)}
            for ln in mine.values():
                x, y, z = ln.on or ln.cell
                for dx, dy, dz in rooms.FACES:
                    at = (x + dx, y + dy, z + dz)
                    if at in full or at not in cells.interior:
                        continue
                    if at not in mine or mine[at].metal != ln.metal:
                        found.add(at)
    return found


def main_problems(dome: Dome) -> list[str]:
    """the main's own data, layout by layout: the short way and the way
    round as long as the plan says, every level's reach, no open face of
    the track, the layouts' blocks; the left side torn, redstone clear of
    the pipe"""
    problems = []
    every = lengths(dome)
    b = room_blocks(dome)
    for k, title in enumerate(LAYOUTS):
        short, round_ = line_to_pump(dome, True, k), line_to_pump(dome, False, k)
        if len(short) != ROUTES[k]:
            problems.append(f"{title}: the short way is {len(short)} lengths")
        if (count := sum(every[i].lays(k) for i in short)) != TO_LAYS[k]:
            problems.append(f"{title}: the short way has {count} lengths to lay")
        if not any(every[i].line == ALONG for i in short):
            problems.append(f"{title}: the short way does not cross the Great Gear")
        if len(round_) != ROUNDS[k] or any(every[i].line for i in round_):
            problems.append(f"{title}: the way round is {len(round_)} lengths")
        easy = []
        for level in game.LEVELS:
            n = scaled(level, k)["n"]
            if n < ROUTES[k]:
                problems.append(f"{title}, level {level}: {n} does not reach the pump")
            if round_ and n >= len(round_):
                easy.append(level)
        if tuple(easy) != EASY_ROUND[k]:
            problems.append(f"{title}: the way round works at levels {easy}")
        if stray := stray_cells(dome, k):
            problems.append(f"{title}: {len(stray)} open faces of track: {min(stray)}")
        # every length the layout lays has its own block of track
        on = [ln.on for ln in every if ln.lays(k)]
        if None in on or len(set(on)) != len(on):
            problems.append(f"{title}: a length to lay without its own track")
    # the room as built is layout 0
    for cell, block in layout_blocks(dome, 0).items():
        if name(b.everything().get(cell, AIR)) != name(block):
            problems.append(f"the room as built is not layout 0 at {cell}")
    if len({ln.cell for ln in every}) != len(every):
        problems.append("two lengths in one cell")
    # a bulb beside redstone is turned over by it: none within two blocks
    words = ("redstone", "repeater", "lever", "piston", "pressure_plate", "button")
    live = [c for c, block in b.everything().items() if any(w in block for w in words)]
    for ln in every:
        near = [
            c
            for c in live
            if max(abs(p - q) for p, q in zip(c, ln.cell, strict=True)) <= 2
        ]
        if near:
            problems.append(f"redstone at {near[0]} by the length at {ln.cell}")
            break
    return problems


REACH = 4.0  # how far a hand is taken to reach from the eye (the game: 4.5)
EYE = 1.62
FALL = 12  # a fall a player may take (for where pipe lets one get to)
#: the points of a block's face a hand is aimed at: across it, from its middle
AIMS = (0.0, -0.3, 0.3)


def _open_line(a: tuple, b: tuple, full: set[Cell], rungs: dict[Cell, str]) -> bool:
    """is the line from a to b clear of every block (a ladder is the thin
    slab against its wall; everything else, bars and signs too, is taken
    as a whole cube)?"""
    steps = int(math.dist(a, b) * 32) + 1
    for i in range(steps + 1):
        p = [a[k] + (b[k] - a[k]) * i / steps for k in range(3)]
        cell = (math.floor(p[0]), math.floor(p[1]), math.floor(p[2]))
        if cell in full:
            return False
        if cell in rungs:
            dx, dz = next(s for s, n in domes.COMPASS.items() if n == rungs[cell])
            off = (p[0] - cell[0]) * dx + (p[2] - cell[2]) * dz + (dx + dz < 0)
            if off <= 0.2:  # (the ladder is 3/16 thick)
                return False
    return True


def _aims(cell: Cell, face: tuple[int, int, int], out: float) -> list[tuple]:
    """points over the face of a cell (``face``: the way out of it), a
    little way off it"""
    mid = [cell[k] + 0.5 + face[k] * (0.5 + out) for k in range(3)]
    u, v = (k for k in range(3) if not face[k])
    points = []
    for du in AIMS:
        for dv in AIMS:
            p = list(mid)
            p[u] += du
            p[v] += dv
            points.append(tuple(p))
    return points


def hand_problems(dome: Dome, layout: int) -> list[str]:
    """
    Every length a layout lays can be laid and taken up by hand, with
    every other length of the layout already laid (so in any order): from
    a cell a player can get to then (``rooms.reach`` from the entrance,
    the ladders climbed, pipe stood on), standing in its middle, there is
    a clear line within ``REACH`` from the eye to the face of the track
    the length grips, through the length's own cell (to place it: the
    track is what must be clicked); and one to a face of the pipe itself
    (for the wrench). Lengths on the Great Gear are tried with it lying
    their way.
    """
    every = lengths(dome)
    cells = domes.dome_cells(dome)
    rungs = ladders(dome)
    start = domes.entrance(dome)[:3]
    walls = (set(blocks_in(dome, layout)) - set(rungs)) | set(cells.floor)
    walls |= set(cells.shell)
    solid, blocked = solid_in(dome, layout), blocked_in(dome, layout)
    problems = []

    def hand(ln: Length, spots: set[Cell], full: set[Cell]) -> tuple[bool, bool]:
        """can the length be laid, and taken up, from one of these cells?"""
        x, y, z = ln.cell
        eyes = sorted(
            (math.dist((sx, sy + 1, sz), ln.cell), (sx + 0.5, sy + EYE, sz + 0.5))
            for sx, sy, sz in spots
            if (sx, sz) != (x, z) or sy not in (y - 1, y)
            if math.dist((sx, sy + 1, sz), ln.cell) <= REACH + 1
        )
        grip = (ln.on[0] - x, ln.on[1] - y, ln.on[2] - z) if ln.on else (0, -1, 0)
        placed = any(
            math.dist(eye, aim) <= REACH and _open_line(eye, aim, full, rungs)
            for _, eye in eyes
            for aim in _aims(ln.cell, grip, -0.02)
        )
        shown = [f for f in rooms.FACES if (x + f[0], y + f[1], z + f[2]) not in full]
        there = full | {ln.cell}
        taken = any(
            math.dist(eye, aim) <= REACH and _open_line(eye, aim, there, rungs)
            for _, eye in eyes
            for face in shown
            for aim in _aims(ln.cell, face, 0.02)
        )
        return placed, taken

    for line in (ALONG, ACROSS):
        there = [i for i, ln in enumerate(every) if ln.line in (0, line)]
        pipe = {every[i].cell for i in there if every[i].lays(layout)}
        # first from where a player gets to without standing on pipe at
        # all (which taking a length out cannot spoil); failing that, from
        # wherever they get to with that one length out
        tops = {(x, y + 1, z) for x, y, z in pipe}
        aside = rooms.reach(dome, start, solid | pipe, blocked | pipe | tops, rungs)
        for i in there:
            ln = every[i]
            if not ln.lays(layout):
                continue
            if line == ACROSS and ln.line != ACROSS:
                continue  # (tried with the gear along)
            others = pipe - {ln.cell}
            placed, taken = hand(ln, aside, walls | others)
            if not (placed and taken):
                spots = rooms.reach(
                    dome, start, solid | others, blocked | others, rungs
                )
                placed, taken = hand(ln, spots, walls | others)
            if not (placed and taken):
                x, y, z = ln.cell
                what = "taken up" if placed else "laid"
                problems.append(
                    f"{LAYOUTS[layout]}: the length of {ln.part} at "
                    f"{fr_of(frame(dome), ln.cell)}, h {y - dome.floor_y}, "
                    f"cannot be {what}"
                )
    return problems


def _ways_back(dome: Dome, goal: Cell, solid: set[Cell], blocked: set[Cell]) -> set:
    """the cells of a state a player can get to from ``goal`` and back
    from. (Cells joined by steps of one up or down are one place, walked
    both ways: one cell of each place is tried.)"""
    rungs = set(ladders(dome))
    left = rooms.reach(dome, goal, solid, blocked, rungs, drop=FALL)
    good: set[Cell] = set()
    while left:
        cell = min(left)
        place = rooms.reach(dome, cell, solid, blocked, rungs, drop=1)
        if goal in rooms.reach(dome, cell, solid, blocked, rungs, drop=FALL):
            good |= place
        left -= place
    return good


def climb_problems(dome: Dome, layout: int) -> list[str]:
    """
    Laid pipe is a block a player can stand on. With all of a layout's
    pipe laid (the Great Gear either way) and a jump, the ladders and any
    fall allowed: a player gets nowhere they could not get to with none
    laid, but onto the pipe itself; and from everywhere they can get to
    they can get back to the entrance, as with none laid (no pit that
    pipe makes or opens).
    """
    every = lengths(dome)
    start = domes.entrance(dome)[:3]
    rungs = set(ladders(dome))
    solid, blocked = solid_in(dome, layout), blocked_in(dome, layout)
    problems = []
    found: dict[str, tuple[set, set]] = {}
    for state, laid in pipe_states(dome, layout).items():
        pipe = {every[i].cell for i in laid}
        seen = rooms.reach(dome, start, solid | pipe, blocked | pipe, rungs, drop=FALL)
        back = _ways_back(dome, start, solid | pipe, blocked | pipe)
        found[state] = (seen, seen - back)
        if not laid:
            continue
        before, pits = found["no pipe laid"]
        on_pipe = {(x, y + 1, z) for x, y, z in pipe}
        if new := seen - before - on_pipe:
            problems.append(
                f"{LAYOUTS[layout]}, {state}: pipe lets a player get to "
                f"{len(new)} new cells: {min(new)}"
            )
        if trap := (seen - back) - pits:
            problems.append(
                f"{LAYOUTS[layout]}, {state}: no way back from {len(trap)} "
                f"cells: {min(trap)}"
            )
    return problems


def layout_problems(dome: Dome) -> list[str]:
    """every layout's own proofs: the walks, a hand for every length, no
    climbing by pipe"""
    problems = []
    for k in range(1, len(LAYOUTS)):
        problems += walk_problems(dome, layout=k)
    for k in range(len(LAYOUTS)):
        problems += hand_problems(dome, k) + climb_problems(dome, k)
    return problems


def inputs(dome: Dome) -> set[Cell]:
    """the room's real inputs: the clutch, the two bays' plates, the recall
    button"""
    place = room(dome)
    b = room_blocks(dome)
    button = {c for c, block in b.attached.items() if "_button" in block}
    return {place.lever, *place.bays.values()} | button


def room_problems(dome: Dome) -> list[str]:
    """the whole plan against the dome, with no server: every cell inside
    it and off the cells the tunnels reserve, the main as the plan says,
    the inputs on brass with their signs and nothing else to work, the
    decoration free of the puzzle's blocks, the walks and the sights"""
    try:
        b = room_blocks(dome)
    except ValueError as e:
        return [str(e)]
    above = {**b.solid, **b.attached}
    more = b.clear | b.swept
    problems = rooms.room_problems(dome, above, b.floor, more)
    problems += fittings.placement_problems(dome, set(above) | more)
    if set(b.solid) & set(b.attached) or set(b.floor) & set(above):
        problems.append("a cell is given two blocks")
    problems += rooms.input_problems(
        above, inputs(dome), room(dome).clutch_lamps, b.floor
    )
    mine = (*TRACK.values(), PIPE, BUILT, "lever", "_button", "pressure_plate")
    problems += [
        f"{name(block)} at {cell} in the dressing"
        for cell, block in dressing(dome).items()
        if any(word in block for word in mine)
    ]
    problems += main_problems(dome)
    return problems + walk_problems(dome) + sight_problems(dome)


# --------------------------------------------------------------- the build


def summons(dome: Dome) -> list[str]:
    """the commands that summon the room's entities: the recall button's
    interaction, the clutch's label, the steam board"""
    place = room(dome)
    x, y, z = place.board
    n = scaled(game.DEFAULT_LEVEL)["n"]
    return [
        fittings.summon_recall(place.frame, *place.recall, tags=(ENTITY_TAG,)),
        *place.post.summons,
        fittings.display(
            (ENTITY_TAG, BOARD_TAG),
            (x + 0.5, y, z + 0.5),
            0,
            board_text(n),
            2.0,
            "center",
        ),
    ]


def build(ctx: Any) -> str:
    """the Gearworks inside its shell; takes the stub's BYPASS away, wipes
    what was inside but the pump engine, and leaves the room as ``reset``
    does"""
    dome = ctx.layout.DOMES[INDEX]
    if problems := room_problems(dome):
        raise RuntimeError("the Gearworks: " + "; ".join(problems))
    b = room_blocks(dome)
    cells = domes.dome_cells(dome)
    engine = set(tunnels.engine_cells(ctx.layout.TUNNELS[INDEX]).values())
    for command in game.clear_stub_commands(dome):
        ctx.cmd(command)
    ctx.cmd(f"kill @e[tag={ENTITY_TAG}]")
    ctx.fill_boxes(cells.interior - engine, AIR)
    for blocks in (b.floor, b.solid, b.attached):
        for cell, block in sorted(blocks.items()):
            ctx.setblock(cell, block)
    for command in summons(dome):
        ctx.cmd(command)
    # the pack's own idea of the room, if the pack is installed
    ctx.function(f"dome/{INDEX}/reset")
    ctx.advance(10)
    ctx.cmd(f"kill @e[type=minecraft:item,{domes.sphere(dome)}]")
    laid = sum(ln.lays() for ln in lengths(dome))
    kept = sum(ln.kept() for ln in lengths(dome))
    return (
        f"{dome.name}: {len(b.everything())} blocks: the main's track as layout 0 "
        f"of {len(LAYOUTS)} has it ({laid} lengths to lay on, {kept} built in), the "
        "steam chest, the pipe store, the clutch, plaque, logbook, recall "
        "button; the Great Gear on its piers, the gallery and its bridges, "
        "the catwalk, 2 floor stairs, the fallen cog, tappets, 4 tanks"
    )


# ----------------------------------------------------------- the functions


def _s(score: str) -> str:
    return f"#gear.{score} {OBJ}"


def _set(score: str, value: int) -> str:
    return f"scoreboard players set {_s(score)} {value}"


def _op(score: str, op: str, other: str) -> str:
    return f"scoreboard players operation {_s(score)} {op} {other} {OBJ}"


def _xyz(cell: Cell) -> str:
    return f"{cell[0]} {cell[1]} {cell[2]}"


def _setblock(cell: Cell, block: str) -> str:
    return f"setblock {_xyz(cell)} {block}"


def functions(pack: dp.Pack) -> None:
    """the Gearworks' functions (see the module docstring)"""
    dome = layout.DOMES[INDEX]
    place = room(dome)
    fr = place.frame
    every = lengths(dome)
    touch = neighbours(dome)
    base = f"dome/{INDEX}"
    here = game.in_dome(INDEX)
    #: the players alive in the dome and the checks' stand-ins
    bodies = f"@e[tag=st.in,scores={{st.dome={INDEX}}}"
    open_dome = f"#d{INDEX} {OBJ}"
    unsolved = f"if score {open_dome} matches 1"
    store = f"{pack.namespace}:dome{INDEX}"
    pack.constants(OBJ, 10, 35, 100)

    def fid(path: str) -> str:
        return pack.id(f"{base}/{path}")

    def sound(what: str, cell: Cell, volume: float = 1, pitch: float = 1) -> str:
        return f"playsound minecraft:{what} block {here} {_xyz(cell)} {volume} {pitch}"

    def say(text: str, colour: str = "yellow", who: str = here) -> str:
        return f'tellraw {who} {{text:{snbt(text)},color:"{colour}"}}'

    def bulbs(ln: Length) -> list[str]:
        """the pipe a length can be: laid by hand, surviving, or (from
        one layout to another) either"""
        return [PIPE] * ln.ever_laid + [BUILT] * ln.ever_kept

    hub = every[part(dome, "hub")[0]].cell
    chest = every[source(dome)].cell

    # -- the level's value: how far the steam reaches (``scaled``)
    pack.function(
        f"{base}/scale",
        [
            _op("slack", "=", "#diff.timer"),
            f"scoreboard players remove {_s('slack')} 50",
            _op("slack", "/=", "#10"),
            f"scoreboard players remove {_s('slack')} 1",
            _op("t", "=", "#diff.timer"),
            f"scoreboard players remove {_s('t')} 100",
            _op("t", "*=", "#35"),
            _op("t", "/=", "#100"),
            f"scoreboard players add {_s('t')} 4",
            f"execute if score #diff.timer {OBJ} matches 101.. "
            f"run {_op('slack', '=', '#gear.t')}",
            f"execute if score {_s('slack')} matches ..-1 run {_set('slack', 0)}",
            _op("n", "=", "#gear.route"),
            _op("n", "+=", "#gear.slack"),
        ],
    )

    # -- the steam. ``scan``: which lengths have pipe in them; one that
    # was reached and is gone lets the steam out beyond it (``restart``)
    scan = [_set("cut", BIG)]
    for i, ln in enumerate(every):
        if ln.fixed:
            continue  # (surviving pipe in every layout: ``c`` is always 1)
        at = _xyz(ln.cell)
        kept = f"unless block {at} {BUILT} " if ln.ever_kept else ""
        if ln.ever_laid:
            scan.append(
                f"execute if score {_s(f'c{i}')} matches 1 unless block {at} {PIPE} "
                f"{kept}run {_op('cut', '<', f'#gear.d{i}')}"
            )
        scan.append(
            f"execute store success score {_s(f'c{i}')} "
            f"if block {at} {PIPE if ln.ever_laid else BUILT}"
        )
        if ln.ever_laid and ln.ever_kept:
            scan.append(f"execute if block {at} {BUILT} run {_set(f'c{i}', 1)}")
    pack.function(f"{base}/scan", scan)
    pack.function(
        f"{base}/restart",
        [
            *(
                f"execute if score {_s(f'd{i}')} > {_s('cut')} run {_set(f'd{i}', BIG)}"
                for i in range(len(every))
            ),
            *(
                f"execute if score {_s(f'c{i}')} matches 0 run {_set(f'd{i}', BIG)}"
                for i, ln in enumerate(every)
                if not ln.fixed
            ),
            sound("block.fire.extinguish", chest, 1, 1.4),
        ],
    )
    # ``relax``: every length one more than the nearest length it touches,
    # all worked out from the last step's distances, so the steam creeps a
    # length a step; a distance only ever falls here
    relax = []
    for i in range(len(every)):
        first = "="
        if i == source(dome):
            relax.append(_set(f"m{i}", 0))
            first = "<"
        for k, j in enumerate(touch[i]):
            relax.append(_op(f"m{i}", first if k == 0 else "<", f"#gear.d{j}"))
        relax.append(f"scoreboard players add {_s(f'm{i}')} 1")
    for i, ln in enumerate(every):
        fall = _op(f"d{i}", "<", f"#gear.m{i}")
        relax.append(
            fall if ln.fixed else f"execute if score {_s(f'c{i}')} matches 1 run {fall}"
        )
    pack.function(f"{base}/relax", relax)
    # ``show``: a length within reach lit, the rest dark
    show = []
    for i, ln in enumerate(every):
        at, d = _xyz(ln.cell), _s(f"d{i}")
        for bulb in bulbs(ln):
            show += [
                f"execute if score {d} <= {_s('n')} if block {at} {bulb}[lit=false] "
                f"run setblock {at} {bulb}[lit=true]",
                f"execute if score {d} > {_s('n')} if block {at} {bulb}[lit=true] "
                f"run setblock {at} {bulb}[lit=false]",
            ]
    pack.function(f"{base}/show", show)
    stats = [_set("far", 0), _set("spent", 0)]
    for i in range(len(every)):
        d = _s(f"d{i}")
        stats += [
            f"execute if score {d} <= {_s('n')} run {_op('far', '>', f'#gear.d{i}')}",
            f"execute if score {d} > {_s('n')} if score {d} matches ..{BIG - 1} "
            f"run {_set('spent', 1)}",
        ]
    pack.function(f"{base}/stats", stats)
    # the steam let out: every length unreached and dark
    pack.function(
        f"{base}/dark",
        [
            *(_set(f"d{i}", BIG) for i in range(len(every))),
            *(
                f"execute unless score {_s(f'c{i}')} matches 0..1 run {_set(f'c{i}', 0)}"
                for i, ln in enumerate(every)
                if not ln.fixed
            ),
            f"function {fid('show')}",
            f"function {fid('stats')}",
            _set("sink", 0),
            f"function {fid('lamps')}",
            f"function {fid('board')}",
        ],
    )

    # -- the steam board: a text display, written when what it says changes
    board = fittings.display_selector(BOARD_TAG)
    pack.function(
        f"{base}/board/steam",
        [
            f"$data modify entity {board} text set value "
            '[{text:"STEAM REACHES $(n) LENGTHS\\n",color:"gold"},'
            '{text:"filled $(far)",color:"yellow"}]'
        ],
    )
    pack.function(
        f"{base}/board/spent",
        [
            f"$data modify entity {board} text set value "
            '[{text:"STEAM SPENT AT $(n) LENGTHS\\n",color:"red"},'
            '{text:"the pump not reached",color:"red"}]'
        ],
    )
    pack.function(
        f"{base}/board",
        [
            f"execute store result storage {store} n int 1 "
            f"run scoreboard players get {_s('n')}",
            f"execute store result storage {store} far int 1 "
            f"run scoreboard players get {_s('far')}",
            f"execute if score {_s('spent')} matches 0 "
            f"run function {fid('board/steam')} with storage {store}",
            f"execute if score {_s('spent')} matches 1 "
            f"run function {fid('board/spent')} with storage {store}",
            _op("far.shown", "=", "#gear.far"),
            _op("spent.shown", "=", "#gear.spent"),
        ],
    )

    # -- the intake: steam at the pump counts its three lamps up
    at_pump = f"score {_s(f'd{sink(dome)}')} <= {_s('n')}"
    pack.function(
        f"{base}/lamps",
        fittings.gauge_lines(
            place.intake, _s("sink"), SINK_STEPS, INTAKE_LIT, CHISELED
        ),
    )
    pack.function(
        f"{base}/intake",
        [
            f"execute if {at_pump} run scoreboard players add {_s('sink')} 1",
            f"execute unless {at_pump} run {_set('sink', 0)}",
            f"function {fid('lamps')}",
            *(
                f"execute if score {_s('sink')} matches {k * SINK_STEPS} run "
                + sound(
                    "block.note_block.bell", place.intake[k - 1], 2, (8 + 2 * k) / 10
                )
                for k in range(1, INTAKE_LAMPS + 1)
            ),
            f"execute if score {_s('sink')} matches {INTAKE_LAMPS * SINK_STEPS}.. "
            f"run function {fid('done')}",
        ],
    )
    pack.function(
        f"{base}/done",
        [
            f"function {pack.id(f'dome/{INDEX}/solved')}",
            f"function {fid('restored')}",
        ],
    )
    lever_on = lever_block(fr, True)
    lamps_lit = [_setblock(c, f"{LAMP}[lit=true]") for c in place.clutch_lamps]
    # the room once solved: steady, the pipe lit as it lies, nothing lent
    pack.function(
        f"{base}/restored",
        [
            _set("sink", INTAKE_LAMPS * SINK_STEPS),
            f"function {fid('lamps')}",
            f"execute as {bodies}] run function {fid('leave')}",
            fittings.text_line(
                BOARD_TAG, fittings.label_text("THE MAIN IS UP", "green")
            ),
            _set("live", 0),
        ],
    )

    # -- the Great Gear and its clutch
    def teeth(first: int) -> list[str]:
        """the gear's teeth in one of their two states"""
        return [
            _setblock(cell, TOOTH[(i + first) % 2])
            for i, cells in enumerate(place.teeth)
            for cell in cells
        ]

    for k in (0, 1):
        pack.function(f"{base}/turn/teeth_{k}", teeth(k))
    across, along = place.gear_track[ACROSS], place.gear_track[ALONG]
    off_the_gear = [
        f"execute if block {_xyz(ln.cell)} {PIPE} run {_setblock(ln.cell, AIR)}"
        for ln in every
        if ln.line == ACROSS
    ]
    pack.function(
        f"{base}/turn/start",
        [
            _set("gear", 1),
            _set("turn", TURN_TICKS),
            # whatever pipe lies on the gear is thrown off, its track taken up
            *off_the_gear,
            *(_setblock(cell, CUT) for cell, _ in across),
            *lamps_lit,
            sound("block.bell.use", place.lever, 2, 0.7),
            sound("block.piston.extend", hub, 2, 0.5),
            say("The clutch bites. The Great Gear begins to turn."),
        ],
    )
    pack.function(
        f"{base}/turn/step",
        [
            f"scoreboard players remove {_s('turn')} 1",
            f"execute if score {_s('turn')} matches {TURN_TICKS * 2 // 3} "
            f"run function {fid('turn/teeth_1')}",
            f"execute if score {_s('turn')} matches {TURN_TICKS // 3} "
            f"run function {fid('turn/teeth_0')}",
            f"execute if score {_s('turn')} matches ..0 run function {fid('turn/end')}",
        ],
    )
    pack.function(
        f"{base}/turn/end",
        [
            _set("turn", 0),
            _set("gear", 2),
            *(_setblock(cell, block) for cell, block in along),
            f"function {fid('turn/teeth_1')}",
            sound("block.anvil.land", hub, 1, 0.6),
            say("The Great Gear is in line: its track runs fore and aft."),
        ],
    )
    clutch = [
        f"execute if score {_s('gear')} matches 0 "
        f"if block {_xyz(place.lever)} minecraft:lever[powered=true] "
        f"run function {fid('turn/start')}",
        f"execute if score {_s('turn')} matches 1.. run function {fid('turn/step')}",
    ]

    # -- the decoration (no part of the puzzle: nothing above reads it)
    count = len(place.lights) // 2
    for k in range(count):
        on = (place.lights[k], place.lights[k + count])
        off = (place.lights[k - 1], place.lights[k - 1 + count])
        pack.function(
            f"{base}/decor/lights_{k}",
            [*(_setblock(c, CUT) for c in off), *(_setblock(c, GLOW) for c in on)],
        )
    for k in (0, 1):
        pack.function(
            f"{base}/decor/pinions_{k}",
            [
                _setblock(cell, TOOTH[(i + k) % 2])
                for i, cells in enumerate(place.pinions)
                for cell in cells
            ],
        )
    frame_no = _s("frame")
    solved_dome = f"if score {open_dome} matches 2"
    pack.function(
        f"{base}/decor/step",
        [
            f"scoreboard players remove {_s('beat')} {DECOR_AT}",
            f"scoreboard players add {frame_no} 1",
            f"execute if score {frame_no} matches {count}.. run {_set('frame', 0)}",
            *(
                f"execute if score {frame_no} matches {k} "
                f"run function {fid(f'decor/lights_{k}')}"
                for k in range(count)
            ),
            *(
                f"execute if score {frame_no} matches {k} "
                f"run function {fid(f'decor/pinions_{k // 2 % 2}')}"
                for k in range(0, count, 2)
            ),
            # the works awake: the Great Gear's own teeth join in
            *(
                f"execute {solved_dome} if score {frame_no} matches {k} "
                f"run function {fid(f'turn/teeth_{k % 2}')}"
                for k in range(count)
            ),
            f"execute if score {frame_no} matches 0 run "
            + sound("block.note_block.hat", hub, 0.6, 0.8),
            f"execute if score {frame_no} matches {count // 2} run "
            + sound("block.note_block.hat", hub, 0.6, 1.2),
            f"particle minecraft:cloud {middle(place.chimney, 1.2)} 0.2 0.4 0.2 0.01 2",
        ],
    )
    pack.function(
        f"{base}/decor/beat",
        [
            f"scoreboard players add {_s('beat')} 1",
            f"execute {solved_dome} run scoreboard players add {_s('beat')} "
            f"{DECOR_SOLVED}",
            f"execute if score {_s('beat')} matches {DECOR_AT}.. "
            f"run function {fid('decor/step')}",
        ],
    )

    # -- hints: a line of chat each, once per arming
    hints = {
        "start": fittings.hint(
            pack,
            INDEX,
            "start",
            "The pipe grips only the rough track. The track starts at the "
            "steam chest, on the left.",
            45,
        ),
        "short": fittings.hint(
            pack,
            INDEX,
            "short",
            "The steam gives out before the pump. There is a shorter way: "
            "look at the Great Gear.",
            30,
        ),
        "gear": fittings.hint(
            pack,
            INDEX,
            "gear",
            "The Great Gear lies out of line. Its clutch is on the catwalk, "
            "up the stair on the gallery's left side.",
            30,
        ),
    }
    edge = part(dome, "back")[0]  # the back bridge's length next to the gear
    waits = {
        "start": f"score {_s('far')} matches 0",
        "short": f"score {_s('spent')} matches 1",
        "gear": f"score {_s(f'd{edge}')} <= {_s('n')}",
    }
    held = [
        f"execute unless {waits[key]} run {hint.progress}"
        for key, hint in hints.items()
    ]
    # (the gear's hint only while the gear still lies across)
    held.append(
        f"execute unless score {_s('gear')} matches 0 run {hints['gear'].progress}"
    )

    # -- a step of the steam
    changed = (
        f"execute unless score {_s('far')} = {_s('far.shown')} "
        f"run function {fid('board')}",
        f"execute unless score {_s('spent')} = {_s('spent.shown')} "
        f"run function {fid('board')}",
    )
    pack.function(
        f"{base}/step",
        [
            _set("tick", 0),
            f"function {fid('scan')}",
            f"execute if score {_s('cut')} matches ..{BIG - 1} "
            f"run function {fid('restart')}",
            f"function {fid('relax')}",
            f"function {fid('show')}",
            f"function {fid('stats')}",
            *changed,
            *held,
            f"function {fid('intake')}",
        ],
    )

    # -- what is lent, and to whom (every second)
    def lend(kind: str, item: str, count: int) -> str:
        have = fittings.lent_predicate(KEYS[kind])
        return (
            f"execute unless items entity @s container.* {have} "
            f"unless items entity @s weapon.* {have} run give @s {item} {count}"
        )

    for kind in ("both", "brass", "copper"):
        others = [k for k in ("both", "brass", "copper") if k != kind]
        pack.function(
            f"{base}/kit/{kind}",
            [
                *(fittings.take_back_line(KEYS[k]) for k in others),
                lend(kind, pipe_item(kind), 64),
            ],
        )
    a, b_ = ROLE["brass"], ROLE["copper"]
    pack.function(
        f"{base}/kit",
        [
            f"execute if score {_s('form')} matches 1 run function {fid('kit/both')}",
            f"execute if score {_s('form')} matches 2 if entity @s[tag={a}] "
            f"run function {fid('kit/brass')}",
            f"execute if score {_s('form')} matches 2 if entity @s[tag={b_}] "
            f"run function {fid('kit/copper')}",
            lend("wrench", wrench_item(), 1),
        ],
    )
    # a role for one who has none: whichever kind fewer hold, brass first
    pack.function(
        f"{base}/role",
        [
            f"execute store result score {_s('na')} if entity {bodies},tag={a}]",
            f"execute store result score {_s('nb')} if entity {bodies},tag={b_}]",
            f"execute if score {_s('na')} <= {_s('nb')} run tag @s add {a}",
            f"execute if score {_s('na')} > {_s('nb')} run tag @s add {b_}",
        ],
    )
    for metal, other in (("brass", "copper"), ("copper", "brass")):
        pack.function(
            f"{base}/bay/{metal}",
            [
                f"tag @s remove {ROLE[other]}",
                f"execute unless entity @s[tag={ROLE[metal]}] run "
                + say(f"You take the {metal}-flange pipe.", "gray", "@s"),
                f"tag @s add {ROLE[metal]}",
            ],
        )
    # the form taken up: between two lengths, and only in what is carried
    pack.function(
        f"{base}/form/take",
        [
            _op("form", "=", "#gear.want"),
            f"execute if score {_s('form')} matches 1 run "
            + say("One engineer: your pipe grips both metals of the track."),
            f"execute if score {_s('form')} matches 2 run "
            + say(
                "Two engineers: one of you has brass pipe, one copper. Each "
                "grips its own metal. Change at the pipe store's bays."
            ),
        ],
    )
    pack.function(f"{base}/book", [_setblock(place.lectern, logbook(fr))])
    bays = [
        f"execute if score {_s('form')} matches 2 "
        f"if block {_xyz(cell)} {PLATE}[powered=true] "
        f"as @e[tag=st.in,{dp.box_selector(cell, cell)}] "
        f"run function {fid(f'bay/{metal}')}"
        for metal, cell in place.bays.items()
    ]
    pack.function(
        f"{base}/second",
        [
            _set("sec", 0),
            f"execute unless score {_s('want')} matches 1..2 run {_set('want', 1)}",
            f"execute unless score {_s('form')} = {_s('want')} "
            f"run function {fid('form/take')}",
            *(
                f"execute if score {_s('form')} matches 1 run tag {bodies}] remove {tag}"
                for tag in ROLE.values()
            ),
            f"execute if score {_s('form')} matches 2 as {bodies},tag=!{a},tag=!{b_}] "
            f"run function {fid('role')}",
            f"execute as {here} run function {fid('kit')}",
        ],
    )

    # -- the hooks
    pack.function(
        f"{base}/tick",
        [
            # the decoration, whether or not there is a puzzle
            f"function {fid('decor/beat')}",
            # the clutch, once thrown, latches: the gear is never turned
            # back under laid pipe
            fittings.lever_hold_line(
                place.lever, lever_on, f"if score {_s('gear')} matches 1.."
            ),
            # the logbook put back, solved or not
            f"execute if block {_xyz(place.lectern)} minecraft:lectern[has_book=false] "
            f"run function {fid('book')}",
            f"execute unless score {open_dome} matches 1 run return 0",
            # a room never set up has no reach: no steam at all
            f"execute unless score {_s('n')} matches 1.. run function {fid('arm')}",
            *clutch,
            *(hint.tick for hint in hints.values()),
            f"scoreboard players add {_s('tick')} 1",
            f"execute if score {_s('tick')} matches {STEP}.. "
            f"run function {fid('step')}",
            # a step that solved the room lends nothing more
            f"execute unless score {open_dome} matches 1 run return 0",
            # a bay is read every tick: one walked over is taken up
            *bays,
            f"scoreboard players add {_s('sec')} 1",
            f"execute if score {_s('sec')} matches 20.. run function {fid('second')}",
        ],
    )
    sign = _xyz(place.plaque_sign)
    reaches = sorted(
        {scaled(level, k)["n"] for level in game.LEVELS for k in range(len(LAYOUTS))}
    )
    # -- the layouts: one drawn for a run when the room is first set up
    # after a reset (never the one of the run before), and kept until the
    # next reset; ``force`` (1 to 3) draws that one: for the check only.
    # ``lay`` is the layout drawn and one (0: none yet)
    drawn = len(LAYOUTS)
    for k in range(drawn):
        pack.function(
            f"{base}/layout/{k}",
            [
                *(_setblock(c, block) for c, block in layout_blocks(dome, k).items()),
                _set("route", ROUTES[k]),
            ],
        )
    was = f"if score {_s('last')} matches 1..{drawn}"
    pack.function(
        f"{base}/layout/draw",
        [
            f"execute store result score {_s('lay')} run random value 1..{drawn}",
            f"execute {was} store result score {_s('lay')} "
            f"run random value 1..{drawn - 1}",
            f"execute {was} if score {_s('lay')} >= {_s('last')} "
            f"run scoreboard players add {_s('lay')} 1",
            f"execute if score {_s('force')} matches 1..{drawn} "
            f"run {_op('lay', '=', '#gear.force')}",
            _op("last", "=", "#gear.lay"),
            *(
                f"execute if score {_s('lay')} matches {k + 1} "
                f"run function {fid(f'layout/{k}')}"
                for k in range(drawn)
            ),
        ],
    )
    pack.function(
        f"{base}/arm",
        [
            # a layout of the main for this run, if none is drawn yet
            f"execute unless score {_s('lay')} matches 1..{len(LAYOUTS)} "
            f"run function {fid('layout/draw')}",
            f"function {fid('scale')}",
            *(
                f"execute if score {_s('n')} matches {n} run data merge block {sign} "
                f"{{{fittings.sign_text(plaque_signs(n)[2])}}}"
                for n in reaches
            ),
            # (a score never set matches nothing: the gear as found)
            *(
                f"execute unless score {_s(score)} matches 0.. run {_set(score, 0)}"
                for score in ("gear", "turn")
            ),
            # the steam starts from the chest: what is laid fills again
            f"function {fid('dark')}",
            *(hint.arm for hint in hints.values()),
            _set("live", 1),
        ],
    )
    pack.function(
        f"{base}/enter",
        [
            # the core's signal: the first into an empty room
            f"execute {unsolved} if score #first {OBJ} matches 1 "
            f"run function {fid('arm')}",
            f"execute {unsolved} run tellraw @s "
            '{text:"You take a wrench and a bundle of pipe from the rack.",'
            'color:"gray",italic:true}',
            # what this run's layout has done to the main
            *(
                f"execute {unsolved} if score {_s('lay')} matches {k + 1} run "
                + say(text, "gray", "@s")
                for k, text in enumerate(DAMAGE)
            ),
        ],
    )
    pack.function(f"{base}/solo", [_set("want", 1)])
    pack.function(f"{base}/duo", [_set("want", 2)])
    pack.function(
        f"{base}/leave",
        [
            *(fittings.take_back_line(key) for key in KEYS.values()),
            *(f"tag @s remove {tag}" for tag in ROLE.values()),
        ],
    )
    pack.function(
        f"{base}/empty",
        [
            # the pipe stays where it was laid; the steam is let out of it
            f"execute {unsolved} run function {fid('dark')}",
            _set("live", 0),
        ],
    )
    # everything as built: all pipe up (and any pipe anywhere in the dome)
    lo, hi = domes.box(dome)
    mid_y = (lo[1] + hi[1]) // 2
    zeroed = ("far", "spent", "sink", "gear", "turn", "tick", "sec", "live", "cut")
    pack.function(
        f"{base}/reset",
        [
            # (nothing broken drops: block_drops is off; this is kit thrown
            # down and left lying)
            *(
                f"kill @e[type=minecraft:item,{domes.sphere(dome)},"
                f'nbt={{Item:{{id:"{item}"}}}}]'
                for item in (PIPE, WRENCH)
            ),
            dp.fill(lo, (hi[0], mid_y, hi[2]), AIR, f"replace {PIPE}"),
            dp.fill((lo[0], mid_y + 1, lo[2]), hi, AIR, f"replace {PIPE}"),
            # the main as layout 0 has it, and no layout drawn
            f"function {fid('layout/0')}",
            _set("lay", 0),
            *(_set(f"c{i}", int(ln.kept())) for i, ln in enumerate(every)),
            *(_set(score, 0) for score in zeroed),
            _set("far.shown", -1),
            _set("form", 1),
            _set("want", 1),
            # the Great Gear across, the clutch out and its lamps dark
            *(_setblock(cell, CUT) for cell, _ in along),
            *(_setblock(cell, block) for cell, block in across),
            f"function {fid('turn/teeth_0')}",
            *fittings.lever_put_lines(place.lever, place.lever_off),
            *(_setblock(c, f"{LAMP}[lit=false]") for c in place.clutch_lamps),
            f"function {fid('scale')}",
            f"data merge block {sign} "
            f"{{{fittings.sign_text(plaque_signs(scaled(game.DEFAULT_LEVEL)['n'])[2])}}}",
            f"function {fid('dark')}",
            *(f"tag @e[tag={tag}] remove {tag}" for tag in ROLE.values()),
            *(fittings.take_back_line(key, game.PLAYERS) for key in KEYS.values()),
            f"function {fid('book')}",
        ],
    )


# --------------------------------------------------------------- the check

S1, S2, S3 = "st.g1", "st.g2", "st.g3"


def check(ctx: Any) -> list[str]:
    """
    Work the Gearworks in place over RCON. A player is stood in for by an
    armour stand that the core counts (``game.STANDIN``): it is put at the
    entrance to come in and, with a body, on a bay's plate; pipe is laid
    and taken up by ``setblock`` as a hand would leave it, the clutch
    thrown by setting the lever. Leaves the room and its tunnel reset,
    dome 2 as it was found and no stand-in behind.

    The first part is all layout 0, forced; the other layouts are then
    forced in turn (their blocks, their reach, the way round falling
    short, the short way solving), and three runs drawn freely.

    What stand-ins cannot prove, and this does not: that the pipe in a
    real adventure-mode hand sticks to the track and to nothing else, each
    duo kind to its own metal; that a hand reaches every length of layout
    1's upright run from the floor and the ladder, and the wrench with it
    (``hand_problems`` shows it offline, for a player standing in the
    middle of a cell); that a draw is fair (only that it is one of the
    three and never the last one); that the wrench breaks pipe and nothing
    else; anything about the kit (``give``, ``clear`` and the item tests
    are aimed at players: a stand-in has no inventory, so only their
    loading is known); a real weight on a bay's plate; a hand on the
    lever (its lamps are lit by the function here, since a lever set by
    command tells nothing round it); standing on the Great Gear as its track
    is swapped; titles, chat, sounds, particles, the board and the signs
    as a player reads them; the recall's teleport.

    The layout it forces (``#gear.force``) is let go however it ends: left
    forced, every later run would draw that layout. The layout of the run
    before (``#gear.last``) is put back too, so the next run's draw still
    leaves that one out.
    """
    last = ctx.score("#gear.last") or 0
    try:
        return _check(ctx)
    finally:
        ctx.set_score("#gear.force", 0)
        ctx.set_score("#gear.last", last)


def _check(ctx: Any) -> list[str]:
    """the Gearworks' live check (``check``), which may leave a layout
    forced"""
    game_checks.no_run(ctx)
    dome = ctx.layout.DOMES[INDEX]
    tunnel = ctx.layout.TUNNELS[INDEX]
    place = room(dome)
    fr = place.frame
    every = lengths(dome)
    problems: list[str] = []
    scan = game_checks.SCAN
    base = f"dome/{INDEX}"
    short, round_ = line_to_pump(dome, True), line_to_pump(dome, False)
    lever_on = lever_block(fr, True)

    def expect(what: str, got: Any, want: Any) -> None:
        game_checks.expect(problems, what, got, want)

    def get(score: str) -> int:
        return ctx.score(f"#gear.{score}") or 0

    outside = middle(tunnels.at(ctx.layout.TUNNELS[INDEX - 1], 8, 0, 1))
    entrance = middle(domes.entrance(dome)[:3])

    def stand(tag: str, where: str) -> None:
        """a stand-in with a body and a weight, which presses a plate"""
        game_checks.stand_at(ctx, tag, where, gravity=True)

    def come_in(tag: str = S1) -> None:
        """a stand-in out of the dome and in again: a new entry"""
        stand(tag, outside)
        ctx.advance(game_checks.EMPTY)  # (a dome is empty 3 s after its last player)
        stand(tag, entrance)
        ctx.advance(22)  # a second's beat: the form is taken up

    def lay(numbers: Iterable[int], k: int = 0) -> set[int]:
        """pipe put down as a hand would leave it, where layout k has
        pipe to lay; gives what was laid"""
        laid = {i for i in numbers if every[i].lays(k)}
        for i in sorted(laid):
            ctx.setblock(every[i].cell, f"{PIPE}[lit=false]")
        return laid

    def take_up(numbers: Iterable[int]) -> None:
        for i in numbers:
            ctx.setblock(every[i].cell, AIR)

    def creep(lengths_: int = ROUTE + 20) -> None:
        """long enough for the steam to creep that many lengths"""
        ctx.advance(STEP * lengths_ + 4 * STEP)

    def steam_is(what: str, laid: set[int], along: bool, k: int = 0) -> None:
        """every length of layout k lit or dark as the rule of steam
        says (and the cells of the lengths it has not as it leaves them),
        and the board's numbers with them"""
        n = get("n")
        want = steam(dome, laid, along, k)
        wrong = []
        for i, ln in enumerate(every):
            there = ln.kept(k) or (ln.lays(k) and i in laid)
            if ln.line and ln.line != (ALONG if along else ACROSS):
                there = False
            lit = "true" if want.get(i, BIG) <= n else "false"
            block = name(ln.gone) if not ln.kinds[k] else AIR
            if there:
                block = f"{BUILT if ln.kept(k) else PIPE}[lit={lit}]"
            if not ctx.is_block(ln.cell, block):
                wrong.append((ln.part, ln.cell, block))
        if wrong:
            problems.append(f"{what}: {len(wrong)} lengths wrong: {wrong[:4]}")
        within = [d for d in want.values() if d <= n]
        got = {s: get(s) for s in ("far", "spent")}
        spent = int(any(d > n for d in want.values()))
        expect(
            f"{what}: the board's scores",
            got,
            {"far": max(within, default=0), "spent": spent},
        )

    def intake_lit() -> int:
        return sum(ctx.is_block(c, INTAKE_LIT) for c in place.intake)

    def throw_clutch() -> None:
        """the lever set over, and the turn waited out"""
        ctx.setblock(place.lever, lever_on)
        ctx.advance(TURN_TICKS + 6)

    def as_built(what: str) -> None:
        """every block of the room is as ``reset`` leaves it (a block of
        the tappets, and bars: by name; a block the decoration steps: one
        of its two), and the scores with it"""
        b = room_blocks(dome)
        wrong = []
        for cell, block in b.everything().items():
            if cell in b.either:
                ok = any(ctx.is_block(cell, name(x)) for x in b.either[cell])
            elif cell in b.moving:
                # (a tappet caught in mid stroke reads as a ``moving_piston``)
                ok = ctx.is_block(cell, name(block)) or ctx.is_block(
                    cell, "minecraft:moving_piston"
                )
            elif name(block) == BARS:
                ok = ctx.is_block(cell, name(block))
            else:
                ok = ctx.is_block(cell, block.partition("{")[0])
            if not ok:
                wrong.append(cell)
        # (not ``swept``: the tappets' heads are out half the time)
        wrong += [c for c in b.clear if not ctx.is_block(c, AIR)]
        if wrong:
            problems.append(f"{what}: {len(wrong)} blocks not as built: {wrong[:6]}")
        names = ("far", "spent", "sink", "gear", "turn", "live")
        expect(
            f"{what}: the scores", {s: get(s) for s in names}, dict.fromkeys(names, 0)
        )
        tagged = sum(ctx.count(f"@e[tag={tag}]") for tag in ROLE.values())
        expect(f"{what}: roles left on anyone", tagged, 0)

    def solved() -> bool:
        return ctx.score(f"#d{INDEX}") == 2

    def unsolve() -> None:
        """the room and its tunnel put back, the dome open and unsolved"""
        ctx.function(f"tunnel/{INDEX}/reset")
        ctx.function(f"{base}/reset")
        ctx.set_score(f"#d{INDEX}", 1)
        ctx.set_score(f"#d{INDEX + 1}", saved[f"#d{INDEX + 1}"] or 0)
        ctx.set_score("#solved", saved["#solved"] or 0)

    def tappets_run(what: str) -> None:
        """the tappets, which nothing starts or stops: each piston seen
        out and in over 6 s"""
        seen: list[set[bool]] = [set() for _ in place.tappets.pistons]
        for _ in range(30):
            ctx.advance(4)
            for cell, states in zip(place.tappets.pistons, seen, strict=True):
                states.add(ctx.is_block(cell, "minecraft:piston[extended=true]"))
        if any(states != {True, False} for states in seen):
            problems.append(f"{what}: the tappets' pistons, out or in: {seen}")

    # ---- before: nobody about, the room and its tunnel reset, the dome open
    others = [f"#d{d.index}" for d in ctx.layout.DOMES if d.index != INDEX]
    others += [f"#t{t.index}" for t in ctx.layout.TUNNELS if t.index != INDEX]
    # (``#t2`` is left to the tunnel's reset, which leaves it shut)
    names = (f"#d{INDEX}", f"#d{INDEX + 1}", "#solved")
    saved = game_checks.scores(ctx, *names)
    at_level = game_checks.save_level(ctx)
    elsewhere = game_checks.scores(ctx, *others)
    for tag in (S1, S2, S3):
        ctx.cmd(f"kill @e[tag={tag}]")
    ctx.advance(game.SOLO_AFTER * game.SCAN_TICKS + 2 * scan)
    if (count := ctx.score("#players")) or ctx.score(f"#form{INDEX}"):
        return [f"{count} players or stand-ins of another check are in the game"]
    ctx.set_score("#gear.force", 1)  # layout 0, until the layouts' own part
    unsolve()
    ctx.advance(scan)
    as_built("built")
    tappets_run("nobody in")
    for what, selector, want in (
        ("recall button", f"@e[type=minecraft:interaction,tag={ENTITY_TAG}]", 1),
        ("steam board", f"@e[type=minecraft:text_display,tag={BOARD_TAG}]", 1),
        ("text displays", f"@e[type=minecraft:text_display,tag={ENTITY_TAG}]", 2),
    ):
        expect(f"the room's entities: {what}", ctx.count(selector), want)
    if "Finch" not in ctx.data(f"block {_xyz(place.lectern)} Book"):
        problems.append("the logbook is not on the lectern")
    frames = {get("frame")}
    ctx.advance(3 * DECOR_AT)
    frames.add(get("frame"))
    expect("the decoration with nobody in: its frames", len(frames), 1)

    # ---- solo, the success path: in, the chest's feed, the clutch, the line
    stand(S1, entrance)
    ctx.advance(22)
    got = {s: get(s) for s in ("live", "form", "gear")}
    expect("solo, entered", got, {"live": 1, "form": 1, "gear": 0})
    level = ctx.score("#active") or game.DEFAULT_LEVEL
    expect("the level's reach", get("n"), scaled(level)["n"])
    board = f"entity {fittings.display_selector(BOARD_TAG)} text"
    if str(get("n")) not in ctx.data(board):
        problems.append(f"the steam board does not name the reach: {ctx.data(board)}")
    # the decoration runs while someone is in
    seen = set()
    for _ in range(10):
        ctx.advance(DECOR_AT)
        seen.add(get("frame"))
    expect("the decoration with someone in: frames seen", len(seen) >= 4, True)
    # the chest's feed: it lights, and riser 1 with it
    laid = lay(part(dome, "chest"))
    creep(15)
    steam_is("the chest's feed laid", laid, False)
    # on to the gear, which lies across: the steam stops at its edge
    laid |= lay(i for i in short if every[i].part in ("ring", "back"))
    creep(30)
    steam_is("laid to the gear's edge", laid, False)
    expect("the gear's hint counting", (ctx.score(f"#hint{INDEX}.gear") or 0) > 0, True)
    # pipe on the gear as found is thrown off when the clutch is thrown
    stray = lay(part(dome, "across")[:3])
    ctx.advance(4 * STEP)
    throw_clutch()
    expect("the clutch thrown: the gear", get("gear"), 2)
    gone = [ctx.is_block(every[i].cell, AIR) for i in stray]
    expect("pipe on the gear thrown off by the turn", all(gone), True)
    track = [ctx.is_block(c, b) for c, b in place.gear_track[ALONG]]
    track += [ctx.is_block(c, CUT) for c, _ in place.gear_track[ACROSS]]
    expect("the gear's track along, and taken up across", all(track), True)
    lamps = [ctx.is_block(c, f"{LAMP}[lit=true]") for c in place.clutch_lamps]
    expect("the clutch's lamps", lamps, [True, True])
    # the clutch latches: put back by hand, it is held over
    ctx.setblock(place.lever, place.lever_off)
    ctx.advance(3)
    expect("the lever held over", ctx.is_block(place.lever, lever_on), True)
    expect("the gear after the lever was put back", get("gear"), 2)
    # the rest of the short way: the lamps count, the dome is solved
    laid |= lay(short)
    most = 0
    for _ in range(120):
        most = max(most, intake_lit()) if not solved() else most
        if solved():
            break
        ctx.advance(4)
    expect("solo: solved by the short way", solved(), True)
    expect("the intake's lamps seen counting", most >= 1, True)
    expect("solved: the intake's lamps", intake_lit(), INTAKE_LAMPS)
    expect("solved: the room no longer live", get("live"), 0)
    problems.extend(game_checks.pull_pump(ctx, INDEX))
    expect("tunnel 2 at the solve", ctx.score(f"#t{INDEX}") in (1, 2), True)
    ctx.advance(tunnels.event_ticks(tunnel) + 60)
    got = game_checks.scores(ctx, f"#t{INDEX}", f"#d{INDEX + 1}")
    expect(
        "its tunnel open, the next dome open",
        got,
        {f"#t{INDEX}": 2, f"#d{INDEX + 1}": 1},
    )
    doors = [c for d in tunnels.ends(tunnel) for _, c in domes.door_cells(d, tunnel)]
    expect("door cells open", sum(ctx.is_block(c, AIR) for c in doors), len(doors))
    problems += [f"tunnel open: {p}" for p in domes.check_shell(ctx, dome, False)]
    # the works awake: the Great Gear's teeth seen in both sets
    tooth, sets = place.teeth[0][0], set()
    for _ in range(12):
        ctx.advance(DECOR_AT // (DECOR_SOLVED + 1))
        sets.add(ctx.is_block(tooth, TOOTH[0]))
    expect("solved: the gear's teeth in both sets", sets, {True, False})
    # a second entry leaves a solved room solved, its pipe lit as it lies
    come_in()
    expect("solved, entered again: the dome", ctx.score(f"#d{INDEX}"), 2)
    expect("solved, entered again: set up anew", get("live"), 0)
    lit = sum(
        ctx.is_block(every[i].cell, f"{PIPE}[lit=true]")
        for i in short
        if every[i].lays()
    )
    expect("solved, entered again: the laid pipe lit", lit, TO_LAY)

    # ---- the limit: the way round the gallery falls short at this level
    unsolve()
    come_in()
    expect("unsolved, entered again: set up anew", get("live"), 1)
    n = get("n")
    laid = lay(round_)
    creep(len(round_) + 20)
    steam_is("the way round laid whole", laid, False)
    if n < len(round_):
        expect("the way round: the dome", solved(), False)
        expect("the way round: the intake", intake_lit(), 0)
        expect("the way round: the steam spent", get("spent"), 1)
        expect(
            "the short hint counting", (ctx.score(f"#hint{INDEX}.short") or 0) > 0, True
        )
        if "SPENT" not in ctx.data(board):
            problems.append(
                f"the board does not say the steam is spent: {ctx.data(board)}"
            )
        # the gentle rule: the short way laid as well, the long one left
        # where it lies, and it solves
        throw_clutch()
        laid |= lay(short)
        creep()
        ctx.advance(INTAKE_LAMPS * SINK_STEPS * STEP + 10)
        expect("the short way beside the long one: solved", solved(), True)

    # ---- a lit length taken out: dark beyond it, lit up to it, and back
    # (one length of the front bridge is left out all through, so that the
    # line is never whole before the end of the duo part)
    unsolve()
    come_in()
    throw_clutch()
    gap = next(i for i in short if every[i].part == "front")
    laid = lay(i for i in short if i != gap)
    creep()
    steam_is("the line laid but for one length", laid, True)
    cut = next(i for i in short if every[i].part == "back")
    take_up([cut])
    ctx.advance(3 * STEP)
    steam_is("a lit length taken out", laid - {cut}, True)
    lay([cut])
    creep()
    steam_is("the length put back", laid, True)
    expect("the line with a gap: the dome", solved(), False)

    # ---- leaving: the pipe is kept, the steam let out, and it fills again
    stand(S1, outside)
    ctx.advance(scan)
    stand(S1, entrance)  # out for a moment: nothing changes
    ctx.advance(scan)
    expect("out for a moment: the room", get("live"), 1)
    steam_is("out for a moment: the steam", laid, True)
    stand(S1, outside)
    ctx.advance(game_checks.EMPTY)
    kept = sum(ctx.is_block(every[i].cell, f"{PIPE}[lit=false]") for i in laid)
    expect("left empty: the pipe kept, and dark", kept, len(laid))
    expect("left empty: the gear still along", get("gear"), 2)
    expect("left empty: the scores", (get("live"), get("far")), (0, 0))
    stand(S1, entrance)
    creep()
    steam_is("back in: the steam fills what was laid", laid, True)
    expect("back in: unsolved still", solved(), False)

    # ---- duo: a kind each, the bays, and one leaving
    stand(S2, entrance)
    ctx.advance(scan + 22)
    expect("two in: the dome's form", ctx.score(f"#form{INDEX}"), 2)
    expect("two in: the form taken up", get("form"), 2)
    kinds = {tag: ctx.count(f"@e[tag={tag}]") for tag in ROLE.values()}
    expect("two in: one brass, one copper", kinds, dict.fromkeys(ROLE.values(), 1))
    steam_is("two in: the laid pipe untouched", laid, True)
    brass = S1 if ctx.count(f"@e[tag={S1},tag={ROLE['brass']}]") else S2
    stand(brass, middle(place.bays["copper"]))
    ctx.advance(45)  # the plate goes down within 15 ticks; then a second's beat
    kinds = {tag: ctx.count(f"@e[tag={tag}]") for tag in ROLE.values()}
    expect("a bay: both copper now", kinds, {ROLE["brass"]: 0, ROLE["copper"]: 2})
    stand(brass, middle(place.bays["brass"]))
    ctx.advance(45)
    expect(
        "the other bay: brass again",
        ctx.count(f"@e[tag={brass},tag={ROLE['brass']}]"),
        1,
    )
    stand(S3, entrance)
    ctx.advance(scan + 22)
    tagged = sum(ctx.count(f"@e[tag={tag}]") for tag in ROLE.values())
    expect("three in: all have a kind", tagged, 3)
    ctx.cmd(f"kill @e[tag={S3}]")
    stand(S2, outside)
    roles = sum(ctx.count(f"@e[tag={S2},tag={tag}]") for tag in ROLE.values())
    expect("one gone out: its role taken back", roles, 0)
    ctx.advance(scan)
    expect("within the fall-back time: still duo", get("form"), 2)
    ctx.advance(game.SOLO_AFTER * game.SCAN_TICKS + 2 * scan + 22)
    expect("one left: the dome's form", ctx.score(f"#form{INDEX}"), 1)
    expect("one left: the form", get("form"), 1)
    tagged = sum(ctx.count(f"@e[tag={tag}]") for tag in ROLE.values())
    expect("one left: no roles", tagged, 0)
    # the form changed under a half-laid line, and the one left finishes it
    lay([gap])
    creep()
    ctx.advance(INTAKE_LAMPS * SINK_STEPS * STEP + 10)
    expect("after one left: solved solo", solved(), True)

    # ---- the recall button: a click on it is taken up (by the core)
    click = f"@e[type=minecraft:interaction,tag={ENTITY_TAG},limit=1]"
    ctx.cmd(
        f"data modify entity {click} interaction set value "
        "{player:[I;1,2,3,4],timestamp:0L}"
    )
    ctx.advance(4)
    expect(
        "the recall button's click, 4 ticks on",
        ctx.data(f"entity {click} interaction"),
        "",
    )

    # ---- difficulty: the reach of the level, on a new entry
    for new in (game.LEVELS[0], game.LEVELS[-1]):
        unsolve()
        ctx.set_score("#level", new)
        come_in()
        want = scaled(new)["n"]
        expect(f"level {new}: the reach", get("n"), want)
        text = ctx.data(f"block {_xyz(place.plaque_sign)} front_text")
        if str(want) not in text:
            problems.append(f"level {new}: the plaque does not say {want}: {text}")
        if want >= len(round_):  # the plain way round works at this level
            lay(round_)
            creep(len(round_) + 20)
            ctx.advance(INTAKE_LAMPS * SINK_STEPS * STEP + 10)
            expect(f"level {new}: the way round alone solves", solved(), True)
        else:  # the short way, exact
            throw_clutch()
            lay(short)
            creep()
            ctx.advance(INTAKE_LAMPS * SINK_STEPS * STEP + 10)
            expect(f"level {new}: the short way solves", solved(), True)
    game_checks.restore_level(ctx, at_level)
    ctx.function("difficulty/apply")
    game_checks.restore_level(ctx, at_level)  # (apply lowers #run.level in a run)

    # ---- the other layouts, each drawn by force: its blocks, its reach,
    # its way round falling short, its short way solving; then the draw
    # itself, three runs running
    lamps_up = INTAKE_LAMPS * SINK_STEPS * STEP + 10

    def drawn_is(what: str, k: int) -> None:
        """the cells that differ between layouts are as layout k has them"""
        wrong = [
            c
            for c, block in layout_blocks(dome, k).items()
            if not ctx.is_block(c, name(block) if name(block) == BARS else block)
        ]
        if wrong:
            problems.append(f"{what}: {len(wrong)} blocks wrong: {wrong[:6]}")

    for k in range(1, len(LAYOUTS)):
        title = LAYOUTS[k]
        unsolve()
        ctx.set_score("#gear.force", k + 1)
        come_in()
        expect(f"{title}: drawn", (get("lay"), get("live")), (k + 1, 1))
        level = ctx.score("#active") or game.DEFAULT_LEVEL
        expect(f"{title}: the reach", get("n"), scaled(level, k)["n"])
        drawn_is(title, k)
        # left and entered again, nothing forced: the layout is kept
        ctx.set_score("#gear.force", 0)
        come_in()
        expect(f"{title}: entered again, not drawn anew", get("lay"), k + 1)
        drawn_is(f"{title}, entered again", k)
        way, about = line_to_pump(dome, True, k), line_to_pump(dome, False, k)
        laid = lay(about, k)
        creep(len(about) + 20)
        steam_is(f"{title}: the way round laid whole", laid, False, k)
        got = (solved(), intake_lit(), get("spent"))
        expect(f"{title}: the way round falls short", got, (False, 0, 1))
        throw_clutch()
        half = [i for i in way if every[i].lays(k)][: TO_LAYS[k] // 2]
        laid |= lay(half, k)
        creep(len(way) + 20)
        steam_is(f"{title}: half the short way laid", laid, True, k)
        expect(f"{title}: half laid: the dome", solved(), False)
        laid |= lay(way, k)
        creep(len(way) + 20)
        ctx.advance(lamps_up)
        expect(f"{title}: the short way solves", solved(), True)
        lit = sum(
            ctx.is_block(every[i].cell, f"{PIPE}[lit=true]")
            for i in way
            if every[i].lays(k)
        )
        expect(f"{title}: its laid lengths lit", lit, TO_LAYS[k])
    unsolve()
    ctx.advance(scan)
    as_built("reset after a layout")
    expect("reset after a layout: none drawn", get("lay"), 0)
    ctx.set_score("#gear.force", 0)
    draws = []
    for _ in range(3):
        unsolve()
        come_in()
        draws.append(get("lay"))
    in_range = all(1 <= d <= len(LAYOUTS) for d in draws)
    expect(f"three draws {draws}: each a layout", in_range, True)
    differ = all(a != b for a, b in zip(draws, draws[1:], strict=False))
    expect(f"three draws {draws}: none the one before", differ, True)
    if in_range:
        drawn_is(f"the draw of {LAYOUTS[draws[-1] - 1]}", draws[-1] - 1)
        expect("a draw: its reach", get("n"), scaled(level, draws[-1] - 1)["n"])
    ctx.set_score("#gear.force", 1)

    # ---- reset, from a scrambled state; and only this dome's
    unsolve()
    come_in()
    stand(S2, entrance)
    ctx.advance(scan + 22)
    lay(range(len(every)))  # pipe everywhere
    ctx.setblock(place.lectern, f"minecraft:lectern[facing={fr.facing(-1, 0)}]")
    ctx.advance(22)
    if "Finch" not in ctx.data(f"block {_xyz(place.lectern)} Book"):
        problems.append("a logbook taken from the lectern was not put back")
    stand(S2, middle(place.bays["brass"]))
    ctx.setblock(place.lever, lever_on)
    ctx.advance(TURN_TICKS // 2)  # the gear half way through its turn
    scrambled = (get("gear"), get("form"), get("far") > 0)
    expect("the room scrambled before the reset", scrambled, (1, 2, True))
    ctx.function(f"{base}/reset")
    ctx.set_score(f"#d{INDEX}", 0)  # locked, so that nothing runs after it
    ctx.advance(4)
    as_built("reset from a scrambled state")
    expect(
        "the reset left the other domes and tunnels",
        game_checks.scores(ctx, *others),
        elsewhere,
    )

    # ---- after: nobody, the tunnel shut and flooded, the dome dry
    for tag in (S1, S2, S3):
        ctx.cmd(f"kill @e[tag={tag}]")
    ctx.function(f"tunnel/{INDEX}/reset")
    for score in names:
        ctx.set_score(score, saved[score] or 0)
    ctx.advance(game.SOLO_AFTER * game.SCAN_TICKS + 2 * scan)
    ctx.function(f"{base}/reset")
    ctx.advance(100)
    as_built("left")
    tappets_run("left")
    got, want_counts = tunnels.counts(ctx, tunnel), tunnels.expected(tunnel, 0)
    expect("tunnel 2 left shut and flooded", got, want_counts)
    problems += [f"left: {p}" for p in domes.check_shell(ctx, dome, False)]
    left = sum(ctx.count(f"@e[tag={tag}]") for tag in (S1, S2, S3))
    expect("stand-ins left behind", left, 0)
    return problems


MODULE = game.Module(
    "gearworks",
    stages={f"dome_{INDEX}_inside": build},
    functions=functions,
    checks={"gearworks": check},
)
