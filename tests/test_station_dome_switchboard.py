"""
The offline tests of the Switchboard (examples/station/dome_switchboard.py),
the station's spur: the layout's spur and what the core makes of it, the
room's plan, the logic board (its model against its truth table, and every
target met), its stage built against the fake client, and its functions
and the arc rod's driven by a small interpreter of the generated lines,
since the fake client runs none. No server is needed. As in
test_station_example.py, each test runs in a Python of its own, in the
example's folder.
"""

import os
import subprocess
import sys
from pathlib import Path

STATION = Path(__file__).parents[1] / "examples" / "station"
# what the example reads from the environment
SETTINGS = ("STAGES", "CHECKS", "FORCE", "STATION_DATAPACKS_DIR", "ANY_SEED")

# An interpreter of the function lines: scores, blocks, calls, and a few
# entities (players and mobs with tags, scores, a place, what they hold).
# The lamps are not blocks here but the board's own model, worked from the
# levers' blocks (``D.simulate``). What is only seen or heard is noted.
SIM = '''
import random
import re

import build_station as B
import dome_switchboard as D
import game
import station_layout as L
from fittings import frame

N = D.INDEX
FR = frame(D.DOME)


class Thing:
    def __init__(self, kind, pos=(0, 0, 0), tags=(), holds=()):
        self.kind, self.pos, self.tags = kind, pos, set(tags)
        self.scores, self.holds, self.effects, self.nbt = {}, set(holds), [], {}
        self.given, self.hurt, self.told = [], 0, []


class Sim:
    def __init__(self, pack):
        self.f = pack.functions
        self.scores = {}
        self.things = []
        self.rng = random.Random(3)
        self.levers = dict.fromkeys(D.LEVERS, False)
        self.blocks = {}
        self.words = None
        self.ran = []
        for line in pack.setup_lines():
            if line.startswith("scoreboard players set"):
                self.command(line, None, None)

    # -- scores
    def get(self, name, obj="st", who=None):
        if name == "@s":
            return who.scores.get(obj)
        return self.scores.get((name, obj))

    def put(self, name, obj, value, who=None):
        if name == "@s":
            who.scores[obj] = value
        else:
            self.scores[name, obj] = value

    def sw(self, *names):
        got = [self.get(f"#sw.{n}") for n in names]
        return got[0] if len(got) == 1 else got

    @staticmethod
    def within(value, rng):
        if value is None:
            return False
        lo, _, hi = rng.partition("..") if ".." in rng else (rng, "", rng)
        return (lo == "" or value >= int(lo)) and (hi == "" or value <= int(hi))

    # -- blocks: the lamps are the model's
    def lamps(self):
        return D.simulate(self.levers)["lamps"]

    def is_block(self, cell, want):
        lamps = D.lamp_cells(FR)
        if cell in lamps:
            return want.startswith(D.LAMP) and ("lit=true" in want) == self.lamps()[
                lamps.index(cell)
            ]
        return self.blocks.get(cell, "minecraft:air").startswith(want)

    # -- selectors
    def select(self, sel, who, at):
        if sel == "@s":
            return [who] if who else []
        m = re.fullmatch(r"@([aes])(?:\\[(.*)\\])?", sel)
        assert m, sel
        found = [t for t in self.things if m[1] == "e" or t.kind == "player"]
        if m[1] == "s":
            found = [who] if who else []
        args = m[2] or ""
        box = {}
        for part in re.findall(r"[a-z_]+=(?:\\{[^}]*\\}|[^,]*)", args):
            key, _, value = part.partition("=")
            if key == "tag":
                no = value.startswith("!")
                found = [t for t in found if (value.lstrip("!") in t.tags) != no]
            elif key == "type":
                kind = "player" if value == "minecraft:player" else None
                if kind:
                    found = [t for t in found if t.kind == kind]
                elif value.startswith("minecraft:text_display"):
                    found = []
            elif key == "scores":
                for item in value.strip("{}").split(","):
                    obj, _, rng = item.partition("=")
                    found = [t for t in found if self.within(t.scores.get(obj), rng)]
            elif key == "distance":
                reach = float(value.lstrip("."))
                found = [
                    t for t in found
                    if sum((a - b) ** 2 for a, b in zip(t.pos, at)) <= reach**2
                ]
            elif key == "limit":
                found = found[: int(value)]
            elif key in ("x", "y", "z", "dx", "dy", "dz"):
                box[key] = float(value)
            else:
                raise AssertionError(part)
        if box:
            found = [
                t for t in found
                if all(
                    box[k] <= t.pos[i] <= box[k] + box["d" + k] + 1
                    for i, k in enumerate("xyz")
                )
            ]
        return found

    # -- running
    def run(self, path, who=None, at=None):
        self.ran.append(path)
        for line in self.f[path]:
            if self.line(line, who, at) == "return":
                return

    def line(self, line, who, at):
        """a line with its ``execute`` parts; "return" if it returned"""
        whos = [(who, at)]
        if line.startswith("execute "):
            rest = line[len("execute "):]
            while not rest.startswith("run "):
                word, _, rest = rest.partition(" ")
                if word in ("if", "unless"):
                    kind, _, rest = rest.partition(" ")
                    if kind == "score":
                        a, obj, op, rest = rest.split(" ", 3)
                        if op == "matches":
                            rng, _, rest = rest.partition(" ")
                            test = lambda w: self.within(self.get(a, obj, w), rng)
                        else:
                            b, obj2, rest = rest.split(" ", 2)
                            def test(w, a=a, obj=obj, b=b, obj2=obj2, op=op):
                                x, y = self.get(a, obj, w), self.get(b, obj2, w)
                                if x is None or y is None:
                                    return False
                                return {"=": x == y, ">": x > y, "<": x < y,
                                        ">=": x >= y, "<=": x <= y}[op]
                    elif kind == "block":
                        x, y, z, block, rest = (rest + " ").split(" ", 4)
                        cell = (int(x), int(y), int(z))
                        test = lambda w: self.is_block(cell, block)
                    elif kind == "entity":
                        sel, _, rest = rest.partition(" ")
                        test = None
                    elif kind == "items":
                        _, sel, _, what, rest = rest.split(" ", 4)
                        test = lambda w: "rod" in w.holds
                    else:
                        raise AssertionError(line)
                    if kind == "entity":
                        whos = [
                            (w, a) for w, a in whos
                            if bool(self.select(sel, w, a)) == (word == "if")
                        ]
                    else:
                        whos = [(w, a) for w, a in whos if test(w) == (word == "if")]
                    rest = rest.lstrip()
                elif word == "as":
                    sel, _, rest = rest.partition(" ")
                    whos = [(t, a) for w, a in whos for t in self.select(sel, w, a)]
                elif word == "at":
                    sel, _, rest = rest.partition(" ")
                    whos = [(w, w.pos) for w, a in whos]
                elif word == "store":
                    how, _, name, obj, rest = rest.split(" ", 4)
                    assert rest.startswith("run ") or rest.startswith("if "), line
                    if rest.startswith("if block"):
                        _, _, x, y, z, block = rest.split(" ", 5)
                        got = self.is_block((int(x), int(y), int(z)), block)
                        self.put(name, obj, int(got))
                        return None
                    value = self.command(rest[4:], who, at)
                    self.put(name, obj, value)
                    return None
                else:
                    raise AssertionError(line)
                if not whos:
                    return None
            line = rest[4:]
        for w, a in whos:
            if self.command(line, w, a) == "return":
                return "return"
        return None

    def command(self, line, who, at):
        words = line.split(" ")
        if words[0] == "execute":
            return self.line(line, who, at)
        if line.startswith("return run "):
            self.line(line[len("return run "):], who, at)
            return "return"
        if words[0] == "return":
            return "return"
        if words[0] == "function":
            path = words[1].partition(":")[2]
            mine = path.startswith((f"dome/{N}/", "rod/")) or "/arc" in path
            if path in self.f and mine:
                if path != f"dome/{N}/solved":
                    self.run(path, who, at)
                    return None
            self.ran.append(path)
            return None
        if words[0] == "random":
            lo, _, hi = words[2].partition("..")
            return self.rng.randint(int(lo), int(hi))
        if words[:2] == ["scoreboard", "players"]:
            verb, name, obj = words[2:5]
            if name.startswith("@") and name != "@s":
                targets = self.select(name, who, at)
            else:
                targets = [who]
            for t in targets:
                if verb == "set":
                    self.put(name if name[0] == "#" else "@s", obj, int(words[5]), t)
                elif verb in ("add", "remove"):
                    sign = 1 if verb == "add" else -1
                    key = name if name[0] == "#" else "@s"
                    now = self.get(key, obj, t) or 0
                    self.put(key, obj, now + sign * int(words[5]), t)
                elif verb == "operation":
                    op, other, obj2 = words[5:8]
                    key = name if name[0] == "#" else "@s"
                    x = self.get(key, obj, t) or 0
                    y = self.get(other, obj2, t) or 0
                    self.put(key, obj, {"=": y, "+=": x + y, "-=": x - y}[op], t)
                elif verb == "reset":
                    if name == "*":
                        for thing in self.things:
                            thing.scores.pop(obj, None)
                    else:
                        t.scores.pop(obj, None)
            return None
        if words[0] == "setblock":
            cell = tuple(int(v) for v in words[1:4])
            self.blocks[cell] = words[4]
            for name in D.LEVERS:
                if cell == D.lever_cell(FR, name):
                    self.levers[name] = "powered=true" in words[4]
            return None
        if words[0] == "give":
            who.given.append(line)
            who.holds.add("rod")
        elif words[0] == "clear":
            for t in self.select(words[1], who, at):
                t.holds.discard("rod")
        elif words[0] == "tag":
            for t in self.select(words[1], who, at):
                (t.tags.add if words[2] == "add" else t.tags.discard)(words[3])
        elif words[0] == "effect":
            for t in self.select(words[2], who, at):
                t.effects.append(words[3])
        elif words[0] == "damage":
            who.hurt += int(words[2])
        elif words[:3] == ["data", "merge", "entity"]:
            who.nbt["NoAI"] = "NoAI:1b" in line
        elif words[:3] == ["data", "modify", "entity"]:
            if D.STATUS_TAG in line:
                self.words = line
        elif words[0] == "title" and who is not None and words[1] == "@s":
            who.told.append(line)
        else:
            assert words[0] in ("title", "playsound", "particle", "tellraw"), line
        return None


PACK = B.new_pack("t")
sim = Sim(PACK)


def reset():
    sim.run(f"dome/{N}/reset")


def throw(on):
    sim.levers.update(on)


def enter(who=None, first=1, active=5):
    sim.put("#active", "st", active)
    sim.put("#first", "st", first)
    sim.run(f"dome/{N}/enter", who, who.pos if who else None)


def tick(n=1):
    for _ in range(n):
        sim.run(f"dome/{N}/tick")
        sim.run("rod/tick")


def want():
    return tuple(sim.sw(f"want{i}") for i in range(1, 5))


def play_round():
    """meet the target as it stands, and hold it"""
    ways = D.solutions(want())
    assert ways, want()
    throw(ways[0])
    tick(D.HOLD + 1)
'''


def run(code: str, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in SETTINGS}
    result = subprocess.run(
        [sys.executable, "-c", code, *args],
        cwd=STATION,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_switchboard_spur_layout():
    run(
        """
import build_station as B
import domes
import dome_signal
import game
import rooms
import station_layout as L
import tunnels
import verify_station as V

spur = L.dome("switchboard")
signal = L.dome("signal")
# a spur: numbered on from the ring, which is as it was
assert len(L.DOMES) == 10 and L.DOMES[-1].key == "boss"
assert spur.index == len(L.DOMES) and L.is_spur(spur) and not L.is_spur(signal)
assert L.ALL_DOMES == L.DOMES + (spur,) and L.parent(spur) is signal
assert L.spurs_of(signal) == (spur,) and L.spurs_of(L.DOMES[0]) == ()
branch = L.ALL_TUNNELS[spur.index]
assert (branch.start, branch.end) == (signal.index, spur.index)
assert L.tunnel_into(spur) is branch and L.tunnel_into(signal) is L.TUNNELS[6]
assert L.tunnels_from(signal) == (L.TUNNELS[signal.index], branch)
assert L.tunnels_from(spur) == ()
assert L.TUNNEL_MIN <= branch.length <= L.TUNNEL_MAX
# outside the ring's rectangle, on a side of the Signal Room no ring tunnel uses
zs = [d.centre[1] for d in L.DOMES]
assert not min(zs) <= spur.centre[1] <= max(zs)
assert branch.a not in [t.a for t in L.TUNNELS] + [t.b for t in L.TUNNELS]
assert L.check_layout() == [] and L.check_site() == []
# the box grew to hold it, whole chunks, and the ring's own box did not move
(x1, _, z1), (x2, _, z2) = L.BOUNDS
assert L.in_station(*spur.floor_centre)
assert z1 % 16 == 0 and z1 <= spur.centre[1] - spur.radius - L.MARGIN
assert L.RING_BOUNDS[0][2] > z1 and L.RING_BOUNDS[1] == L.BOUNDS[1]
# the tunnel climbs to it by stairs, and both ends have a mouth
cells = tunnels.tunnel_cells(branch)
assert branch.rise == spur.floor_y - signal.floor_y > 0
assert len(cells.stairs) == 5 * branch.rise
assert set(domes.openings(signal)) == {6, 7, spur.index}
assert set(domes.openings(spur)) == {spur.index}
# the Signal Room keeps its plan: the side door's way in and the second
# engine are reserved, and nothing of the room stands in them
assert tunnels.engines_in(signal) > set(tunnels.engine_cells(L.TUNNELS[7]).values())
assert tunnels.engines_in(spur) == set()
assert dome_signal.room_problems(signal) == []
assert tunnels.lever_problems(branch) == []
assert V.geometry_problems() == [] and V.stage_problems() == []
# its stages and checks, by its own number
for name in ("dome_10", "dome_10_inside", "tunnel_10"):
    assert name in B.written(), name
for name in ("shell_10", "tunnel_10", "switchboard"):
    assert name in V.LIVE and name not in V.todos(), name
assert B.site_chunks() == V.recorded().forceloaded
"""
    )


def test_switchboard_core():
    run(
        """
import build_station as B
import game
import station_layout as L
import tunnels

pack = B.new_pack("t")
f = pack.functions
n, p = L.dome("switchboard").index, L.dome("signal").index
# optional: the ring's count and its last dome are what they were
assert any('" of 9, "' in line for line in f["game/second"])
assert "function station:run/win" in f[f"dome/{L.DOMES[-1].index}/solved"]
solved = f[f"dome/{n}/solved"]
assert not any("#solved" in line or "run/win" in line or "spawnpoint" in line
               or "tunnel/" in line for line in solved)
assert f"scoreboard players set #d{n} st 2" in solved
# it opens with the Signal Room: its pump wakes, and it is marked open
parent = f[f"dome/{p}/solved"]
assert f"function station:tunnel/{n}/ready" in parent
assert any(f"#d{n} st matches 0" in line and f"#d{n} st 1" in line for line in parent)
assert parent.index(f"function station:tunnel/{p}/ready") < parent.index(
    f"function station:tunnel/{n}/ready")
# its pump's lever is read like any other's, and is not counted in #pumps
tick = f["tunnel/tick"]
assert sum(f"#t{n}.ready" in line for line in tick) == 1
assert sum(f"#t{p}.ready" in line for line in tick) == 2
assert n in tunnels.LEVERED and n in tunnels.BRANCHES
# its own occupancy and form, its hooks called, reset with the rest
scan = "\\n".join(f["players/scan"])
assert f"#occ{n} st 0" in scan and f"#form{n}" in scan
for hook in ("enter", "tick", "solo", "duo", "empty", "reset"):
    assert f"dome/{n}/{hook}" in f, hook
assert f"function station:dome/{n}/enter" in f[f"dome/{n}/entered"]
reset = f["reset/all"]
assert f"function station:dome/{n}/reset" in reset
assert f"function station:tunnel/{n}/reset" in reset
assert f"scoreboard players set #d{n} st 0" in reset
load = f["game/load"]
assert f"scoreboard players add #d{n} st 0" in load
assert f"scoreboard players add #t{n} st 0" in load
# entering it gives no kit that the ring has not yet given by the Signal Room
entered = "\\n".join(f[f"dome/{n}/entered"])
assert "kit/foundry" in entered and "kit/boss" not in entered
assert "kit/boss" in "\\n".join(f[f"dome/{L.DOMES[-1].index}/entered"])
# the arc hook: the Engine's, by the dome the player is in
boss = L.DOMES[-1].index
assert f["rod/hooks"] == [
    f"execute if score @s st.dome matches {boss} run function station:dome/{boss}/arc"
]
assert B.pack_problems() == []
"""
    )


def test_switchboard_board():
    run(
        """
import dome_switchboard as D

# the board as built works out what it is meant to, for every setting
assert D.circuit_problems() == []
table = D.table()
assert len(table) == 64
for on, row in zip(D.settings(), table):
    a, b, c, d, e, f = (on[k] for k in "ABCDEF")
    assert row == (a and d, b or not d, (not b) and e, c or not (e or f)), on
# real gates of all three kinds, and nothing else decides a lamp
kinds = [D._kind(p) for p in D.circuit().values()]
assert kinds.count("gold") == 6 and kinds.count("lamp") == 4
assert kinds.count("torch") == 9  # 2 ANDs of three NOTs, and three NOTs
ands = [p for p in D.circuit().values() if p == ("block", D.AND_BODY)]
nots = [p for p in D.circuit().values() if p == ("block", D.NOT_BODY)]
assert (len(ands), len(nots)) == (6, 3)
# the levers are split between the desks, three each, and every lamp
# hangs on a lever of each desk
sides = {name: side for name, (side, _) in D.LEVERS.items()}
assert sorted(sides.values()) == [-1, -1, -1, 1, 1, 1]
for i in range(4):
    depends = set()
    for on in D.settings():
        for name in D.LEVERS:
            other = dict(on, **{name: not on[name]})
            if D.simulate(other)["lamps"][i] != D.simulate(on)["lamps"][i]:
                depends.add(name)
    assert {sides[name] for name in depends} == {-1, 1}, (i, depends)
# no wire is too long for its repeater, with any setting
assert min(D.simulate(on)["weak"] for on in D.settings()) >= 2
# a broken board is found out: a NOT's torch taken away
broken = dict(D.circuit())
torch = next(p for p, part in broken.items() if D._kind(part) == "torch")
del broken[torch]
assert any(D.simulate(on, broken)["lamps"] != D.truth(on) for on in D.settings())
# every target that can be drawn at every level can be met, and harder
# levels name more lamps and ask more rounds
for level in range(1, 11):
    for target in D.targets(level):
        assert D.solutions(target), (level, target)
        mask = D.scaled(level)["mask"]
        assert [w >= 0 for w in target] == [i < mask for i in range(4)]
assert [D.scaled(v)["rounds"] for v in (1, 5, 10)] == [2, 3, 4]
assert [D.scaled(v)["mask"] for v in (1, 5, 10)] == [2, 3, 4]
assert [D.scaled(v)["hide"] for v in (6, 7)] == [0, 1]
assert [D.scaled(v)["limit"] for v in (7, 8, 10)] == [0, 60, 30]
assert len(D.targets(10)) == 14 and len(D.targets(1)) == 4
"""
    )


def test_switchboard_room_and_build():
    run(
        """
import build_station as B
import dome_switchboard as D
import domes
import rooms
import tunnels
from fittings import frame

dome = D.DOME
fr = frame(dome)
assert D.room_problems(dome) == []
b = D.room_blocks(dome)
blocks = b.everything()
# every lever on brass, its repeater beside the brass, its sign by it
for name in D.LEVERS:
    x, y, z = D.lever_cell(fr, name)
    assert "lever[face=floor" in blocks[x, y, z]
    assert blocks[x, y - 1, z] == D.BRASS
assert len(D.inputs(dome)) == 7 and len(D.worked(dome)) == 6
# a walk proof that can fail: the entrance walled in
x, y, z, _ = domes.entrance(dome)
wall = {(x + i, y + h, z + j) for i in (-1, 0, 1) for j in (-1, 0, 1)
        for h in (0, 1) if (i, j) != (0, 0)}
assert rooms.walk_problems(dome, set(b.solid) | wall, D.walks(dome))
# nothing in the way in or on the entrance spot; no trap: every free cell
# of the floor a player can reach from the entrance leads back to it
reserved = tunnels.reserved_cells(dome)
assert not reserved & set(blocks)
reach = rooms.reach(dome, (x, y, z), set(b.solid))
for cell in list(reach)[::7]:
    assert (x, y, z) in rooms.reach(dome, cell, set(b.solid)), cell
# the desks' strips hold their own levers' places and not the other's
port, star = D.desk_boxes(fr)
for name, cell in D.stand_cells(fr).items():
    inside = [all(a[i] <= cell[i] <= c[i] for i in range(3)) for a, c in (port, star)]
    assert inside == [D.LEVERS[name][0] < 0, D.LEVERS[name][0] > 0], name
# the stage, against the fake client: the blocks as planned, short commands
rec = B.offline_build(stages=["dome_10", "dome_10_inside", "tunnel_10"])
assert max(len(c.encode()) for c in rec.commands) <= B.MAX_COMMAND
for cell, block in blocks.items():
    name = block.partition("{")[0].partition("[")[0]
    assert rec.world.at(cell).startswith(name), cell
summoned = [c for c in rec.commands if c.startswith("summon")]
assert sum("text_display" in c for c in summoned) == len(D.labels_of(dome)) + 6
assert sum("interaction" in c for c in summoned) == 1
# built twice it is the same
again = B.offline_build(stages=["dome_10", "dome_10_inside", "tunnel_10"])
assert again.world.dump() == rec.world.dump()
"""
    )


def test_switchboard_game():
    run(
        SIM
        + """
f = PACK.functions
reset()
assert sim.sw("st") == 0 and want() == (-1, -1, -1, -1)
assert sim.lamps() == (False, True, False, True)  # the NOTs show at rest
# a locked room is not armed
sim.put(f"#d{N}", "st", 0)
enter()
assert sim.sw("st") == 0
# open: armed at level 5: three rounds, three lamps named
sim.put(f"#d{N}", "st", 1)
sim.put("#runid", "st", 4)
sim.run(f"dome/{N}/solo")
enter()
assert sim.sw("st", "round", "rounds", "mask") == [1, 1, 3, 3]
assert want()[3] == -1 and want() in D.targets(5)
# the target drawn is never what the lamps show already
tick()
assert sim.sw("ok") == 0
# a wrong setting holds nothing; the right one must be held
wrong = next(on for on in D.settings() if on not in D.solutions(want()))
throw(wrong)
tick(D.HOLD + 5)
assert sim.sw("round", "hold") == [1, 0]
throw(D.solutions(want())[0])
tick(D.HOLD - 1)
assert sim.sw("round") == 1 and sim.sw("hold") == D.HOLD - 1 and "HOLD" in sim.words
throw(wrong)
tick()
assert sim.sw("hold") == 0  # let go: the hold is lost, and no more
# leaving costs the hold only
throw(D.solutions(want())[0])
tick(5)
sim.run(f"dome/{N}/empty")
assert sim.sw("round", "hold") == [1, 0]
enter(first=1)
assert sim.sw("round") == 1
# three rounds restore it, once
for r in (1, 2, 3):
    assert sim.sw("round") == r and f"dome/{N}/solved" not in sim.ran
    old = want()
    play_round()
    assert want() != old
assert sim.sw("st") == 2 and sim.ran.count(f"dome/{N}/solved") == 1
assert want() == (-1, -1, -1, -1) and "RESTORED" in sim.words
tick(100)
assert sim.ran.count(f"dome/{N}/solved") == 1

# the duo form: a round locks only with both desks manned
reset()
sim.put(f"#d{N}", "st", 1)
stands = D.stand_cells(FR)
one = Thing("player", stands["A"], {"st.in"})
two = Thing("player", D.board_cell(FR, (0, -9)), {"st.in"})
sim.things = [one, two]
enter(one)
sim.run(f"dome/{N}/duo")
throw(D.solutions(want())[0])
tick(D.HOLD + 10)
assert sim.sw("round", "man") == [1, 0] and "MAN BOTH DESKS" in sim.words
two.pos = stands["F"]
tick(D.HOLD + 1)
assert sim.sw("round") == 2
# back to solo: one is enough
sim.run(f"dome/{N}/solo")
two.pos = (0, 0, 0)
play_round()
assert sim.sw("round") == 3

# the levels: rounds, lamps named, names hidden, the clock and its drift
for level in range(1, 11):
    reset()
    sim.put(f"#d{N}", "st", 1)
    sim.run(f"dome/{N}/solo")
    enter(active=level)
    values = D.scaled(level)
    keys = ("rounds", "mask", "hide")
    assert sim.sw(*keys) == [values[k] for k in keys]
    assert want() in D.targets(level)
    assert sim.sw("clock") == (values["limit"] + D.WALK) * 20 * bool(values["limit"])
    for _ in range(values["rounds"]):
        play_round()
    assert sim.sw("st") == 2, level
reset()
sim.put(f"#d{N}", "st", 1)
sim.run(f"dome/{N}/duo")
enter(active=10)
sim.things = []
assert sim.sw("clock") == 30 * 20
throw(next(on for on in D.settings() if on not in D.solutions(want())))
tick(30 * 20 - 1)
assert f"dome/{N}/drift" not in sim.ran
tick(2)
assert f"dome/{N}/drift" in sim.ran and sim.sw("round") == 1
# another level for the first into an empty room: its values, the rounds kept
reset()
sim.put(f"#d{N}", "st", 1)
enter(active=10)
play_round()
enter(first=1, active=1)  # one won of two: on to the second, a new target
assert sim.sw("st", "round", "rounds", "mask") == [1, 2, 2, 2]
reset()
sim.put(f"#d{N}", "st", 1)
enter(active=10)
play_round(); play_round(); play_round()
assert sim.sw("round", "rounds") == [4, 4]
enter(first=0, active=1)
assert sim.sw("rounds") == 4  # not the first in: nothing changes
enter(first=1, active=1)  # three won, two asked: solved
assert sim.sw("st", "rounds") == [2, 2]
# the reset puts the levers back
throw(dict.fromkeys(D.LEVERS, True))
reset()
assert sim.levers == dict.fromkeys(D.LEVERS, False) and sim.sw("st") == 0
"""
    )


def test_switchboard_arc_rod():
    run(
        SIM
        + """
import automatons
import dome_boss

f = PACK.functions
BOSS = L.DOMES[-1].index
reset()
sim.put("#runid", "st", 7)
sim.put(f"#d{N}", "st", 1)
a = Thing("player", (0, 0, 0), {"st.in"})
b = Thing("player", (50, 0, 0), {"st.in"})
late = Thing("player", (0, 0, 0), {"st.in"})
for t in (a, b, late):
    t.scores["st.dome"] = N
late.scores["st.dome"] = 3
sim.things = [a, b, late]
enter(a)
assert not a.given
# restored: a rod for each player in the dome, once
for _ in range(sim.sw("rounds")):
    play_round()
assert sim.sw("st") == 2
assert len(a.given) == len(b.given) == 1 and not late.given
assert "carrot_on_a_stick" in a.given[0] and "st_rod:1b" in a.given[0]
assert a.scores[D.ROD_RUN] == 7 and a.scores[D.ROD_CHARGES] == D.CHARGES
# a later arrival collects one there; nobody gets a second
late.scores["st.dome"] = N
enter(late, first=0)
enter(a, first=0)
assert len(late.given) == 1 and len(a.given) == 1
# a stand-in (not a player) is given none
stand = Thing("stand", (0, 0, 0), {"st.in"})
enter(stand, first=0)
assert not stand.given

# a right-click: the automatons round the player are stunned, no others
near = Thing("mob", (5, 0, 0), {automatons.TAG})
far = Thing("mob", (D.RADIUS + 3, 0, 0), {automatons.TAG})
sim.things += [near, far]
a.scores[D.ROD_USE] = 1
tick()
assert a.scores[D.ROD_USE] == 0 and a.scores[D.ROD_CHARGES] == D.CHARGES - 1
assert near.nbt == {"NoAI": True} and D.STUNNED in near.tags
assert {"minecraft:slowness", "minecraft:weakness"} <= set(near.effects)
assert far.nbt == {} and not far.effects
assert b.scores[D.ROD_CHARGES] == D.CHARGES  # the other player's is their own
# what is left is said, as the player's own score
assert D.CHARGES - 1 >= 2
said = a.told[-1]
assert said.startswith('title @s actionbar [{text:"Arc rod: ",color:"aqua"},'), said
assert f'{{score:{{name:"@s",objective:"{D.ROD_CHARGES}"}}}}' in said, said
assert said.endswith('{text:" charges left"}]'), said
# held down: nothing more until the cooldown is over
a.scores[D.ROD_USE] = 1
tick()
assert a.scores[D.ROD_CHARGES] == D.CHARGES - 1
# the stun wears off by itself
tick(D.STUN)
assert near.nbt == {"NoAI": False} and D.STUNNED not in near.tags
# not holding the rod: a carrot on a stick of another kind does nothing
a.holds.discard("rod")
a.scores[D.ROD_USE] = 1
tick()
assert a.scores[D.ROD_CHARGES] == D.CHARGES - 1
a.holds.add("rod")

# in the Engine: the Master and Old Grinder are staggered and hurt a little
a.scores["st.dome"] = BOSS
master = Thing("mob", (4, 0, 0), {dome_boss.BOSS, dome_boss.RIDER})
grinder = Thing("mob", (4, 0, 0), {dome_boss.BOSS, dome_boss.RAVAGER})
away = Thing("mob", (dome_boss.ARC_REACH + 5, 0, 0), {dome_boss.BOSS})
sim.things += [master, grinder, away]
a.scores[D.ROD_USE] = 1
tick()
for boss in (master, grinder):
    assert boss.hurt == dome_boss.ARC_HURT and "minecraft:slowness" in boss.effects
    assert boss.nbt == {}  # staggered, not stunned: he fights on
assert away.hurt == 0 and near.nbt == {"NoAI": True}
# it does not trivialise: three charges are well short of the pair's health
full = dome_boss.RAVAGER_HP + dome_boss.MASTER_HP
assert D.CHARGES * 2 * dome_boss.ARC_HURT < full / 2
# the last charge: the rod is taken
tick(D.COOLDOWN)
a.scores[D.ROD_USE] = 1
tick()
assert a.scores[D.ROD_CHARGES] == 0 and "rod" not in a.holds
a.holds.add("rod")  # (kept somehow): spent is spent
tick(D.COOLDOWN)
a.scores[D.ROD_USE] = 1
tick()
assert "rod" not in a.holds and master.hurt == 2 * dome_boss.ARC_HURT

# a rod from an earlier run is dead, and is taken at its first use
sim.put("#runid", "st", 8)
before = grinder.hurt
b.scores["st.dome"] = BOSS
b.pos = (0, 0, 0)
b.scores[D.ROD_USE] = 1
tick()
assert grinder.hurt == before and "rod" not in b.holds
# outside the game it does nothing
late.tags.discard("st.in")
late.scores[D.ROD_RUN] = 8
late.scores[D.ROD_USE] = 1
tick()
assert late.scores[D.ROD_CHARGES] == D.CHARGES
# the game's reset takes the rods and wakes whatever is stunned
late.tags.add("st.in")
near.tags.add(D.STUNNED)
reset()
assert "rod" not in late.holds and D.STUNNED not in near.tags
assert D.ROD_CHARGES not in late.scores
# the Engine's log says where to find one
assert "Switchboard" in dome_boss.log_pages(L.DOMES[-1])[-1]
"""
    )
