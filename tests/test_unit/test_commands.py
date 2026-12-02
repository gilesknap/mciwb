"""
Unit tests for mciwb.commands: the reliable RCON layer, against the fake
client
"""

from collections.abc import Callable, Iterator

import pytest

from mciwb import commands
from mciwb.builders.placer import MAX_FILL
from mciwb.datapack import PackError
from mciwb.fake import NOT_LOADED, FakeClient, FakeWorld, offline

STONE = "minecraft:stone"
GLASS = "minecraft:glass"


def no_wait(_seconds: float) -> None:
    """the pause of every test: the fake client needs no time"""


class Scripted(FakeClient):
    """a fake client whose replies to some commands are given: each is a
    list of replies, used in turn, the last one for good"""

    def __init__(self, replies: dict[str, list[str]], **kwargs) -> None:
        super().__init__(FakeWorld((0, 0, 0), (47, 15, 47)), **kwargs)
        self.scripted = {command: list(said) for command, said in replies.items()}

    def _answer(self, command: str) -> str:
        said = self.scripted.get(command)
        if said is None:
            return super()._answer(command)
        return said.pop(0) if len(said) > 1 else said[0]


@pytest.fixture()
def fake() -> Iterator[FakeClient]:
    """a fake client with three chunks by three loaded, as this thread's"""
    client = FakeClient(FakeWorld((0, 0, 0), (47, 15, 47)))
    client.run("forceload add 0 0 47 47")
    client.commands.clear()
    client.replies.clear()
    with offline(client):
        yield client


def scripted(replies: dict[str, list[str]], **kwargs) -> Scripted:
    return Scripted(replies, **kwargs)


# ------------------------------------------------------------------------ cmd


def test_cmd_returns_the_reply(fake: FakeClient):
    assert commands.cmd("seed") == "Seed: [0]"
    assert fake.commands == ["seed"]


def test_cmd_refuses_a_long_command(fake: FakeClient):
    longest = "say " + "x" * (commands.MAX_RCON_COMMAND - 4)
    commands.cmd(longest)
    with pytest.raises(ValueError, match="1447 bytes .RCON takes 1446."):
        commands.cmd(longest + "x")
    # the limit is in bytes, not characters
    with pytest.raises(ValueError, match="bytes"):
        commands.cmd("say " + "é" * 800)
    assert fake.commands == [longest]


def test_cmd_expect_sends_again_and_returns_the_whole_reply():
    whole = "[other client] noise\nThe game time is 6000 tick(s)\nmore noise"
    client = scripted({"time query gametime": ["", "garbled", whole]})
    with offline(client):
        reply = commands.cmd("time query gametime", r"\d+ tick")
    # everything the server sent, across lines, not only the match
    assert reply == whole
    assert client.commands == ["time query gametime"] * 3


def test_cmd_expect_gives_up_with_the_last_reply():
    client = scripted({"time query gametime": ["a", "b", "c", "d", "e", "f"]})
    with offline(client):
        assert commands.cmd("time query gametime", "tick") == "e"
    assert len(client.commands) == 5


def test_cmd_without_expect_is_sent_once():
    client = scripted({"say hi": ["", "x"]})
    with offline(client):
        assert commands.cmd("say hi") == ""
    assert client.commands == ["say hi"]


def test_cmd_run_or_run_raw():
    class Split(FakeClient):
        def run(self, command: str, *args: str) -> str:
            return "run"

        def run_raw(self, command: str, *args: str) -> str:
            return "raw"

    with offline(Split(FakeWorld((0, 0, 0), (1, 1, 1)))):
        assert commands.cmd("seed") == "run"
        assert commands.cmd("seed", "r") == "run"
        assert commands.cmd("seed", raw=True) == "raw"
        assert commands.cmd("seed", "r", raw=True) == "raw"


# --------------------------------------------------------------------- blocks


def test_fill_and_setblock(fake: FakeClient):
    assert "Successfully filled" in commands.fill((1, 1, 1), (0, 0, 0), STONE)
    assert fake.commands == [f"fill 0 0 0 1 1 1 {STONE}"]
    assert fake.world.name_at((1, 1, 1)) == STONE
    commands.fill((0, 0, 0), (1, 1, 1), GLASS, f"replace {STONE}")
    assert fake.commands[-1] == f"fill 0 0 0 1 1 1 {GLASS} replace {STONE}"
    assert fake.world.name_at((0, 0, 0)) == GLASS

    assert commands.setblock((5, 6, 7), STONE) == "Changed the block at 5, 6, 7"
    assert fake.commands[-1] == f"setblock 5 6 7 {STONE}"
    # outside the loaded chunks nothing is placed, and the reply says so
    assert commands.setblock((100, 6, 7), STONE) == NOT_LOADED
    assert commands.fill((100, 0, 0), (101, 0, 0), STONE) == NOT_LOADED


def test_fill_refuses_too_many_blocks(fake: FakeClient):
    with pytest.raises(PackError, match="max 32768"):
        commands.fill((0, 0, 0), (32, 31, 31), STONE)
    assert fake.commands == []


def test_fill_cells_and_fill_boxes(fake: FakeClient):
    cells = {(x, y, z) for x in range(4) for y in range(2) for z in range(3)}
    cells.add((6, 0, 0))
    commands.fill_cells(cells, STONE)
    assert len(fake.commands) == 7  # six rows, and the cell on its own
    assert fake.commands[0] == f"fill 0 0 0 3 0 0 {STONE}"
    assert fake.commands[1] == f"fill 6 0 0 6 0 0 {STONE}"

    fake.commands.clear()
    commands.fill_boxes(cells, GLASS, "keep")
    assert fake.commands == [
        f"fill 0 0 0 3 1 2 {GLASS} keep",
        f"fill 6 0 0 6 0 0 {GLASS} keep",
    ]


def test_runs():
    assert commands.runs([]) == []
    cells = [(3, 0, 0), (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
    assert commands.runs(cells) == [
        ((0, 0, 0), (1, 0, 0)),
        ((3, 0, 0), (3, 0, 0)),
        ((0, 0, 1), (0, 0, 1)),
        ((0, 1, 0), (0, 1, 0)),
    ]


def test_boxes():
    assert commands.boxes([]) == []
    block = {(x, y, z) for x in range(5) for y in range(3) for z in range(4)}
    assert commands.boxes(block) == [((0, 0, 0), (4, 2, 3))]
    # an L: two boxes, and every cell in just one of them
    ell = {(x, 0, z) for x in range(4) for z in range(2)} | {(0, 0, 2), (0, 0, 3)}
    found = commands.boxes(ell)
    assert found == [((0, 0, 0), (3, 0, 1)), ((0, 0, 2), (0, 0, 3))]
    # no box is bigger than a fill takes: 64 x 32 x 32 is two fills' worth
    big = {(x, y, z) for x in range(64) for y in range(32) for z in range(32)}
    found = commands.boxes(big)
    assert len(found) > 1
    volumes = [
        (b[0] - a[0] + 1) * (b[1] - a[1] + 1) * (b[2] - a[2] + 1) for a, b in found
    ]
    assert max(volumes) <= MAX_FILL
    assert sum(volumes) == len(big)


# -------------------------------------------------------------------- reading


def test_test_and_is_block(fake: FakeClient):
    commands.setblock((1, 2, 3), "minecraft:oak_stairs[facing=east]")
    assert commands.is_block((1, 2, 3), "minecraft:oak_stairs")
    assert not commands.is_block((1, 2, 3), STONE)
    assert fake.commands[-1] == f"execute if block 1 2 3 {STONE}"
    assert commands.test("execute if block 1 2 3 minecraft:oak_stairs")
    # a chunk that is not loaded is not a pass, and is not asked again
    sent = len(fake.commands)
    assert not commands.is_block((100, 2, 3), STONE)
    assert len(fake.commands) == sent + 1


@pytest.mark.parametrize(
    "reply, found",
    [
        ("Test passed, Count: 3", 3),
        ("Test passed, Count: 12", 12),
        ("Test passed", 1),
        ("Test failed", 0),
    ],
)
def test_count(reply: str, found: int):
    command = "execute if entity @e[tag=mine]"
    client = scripted({command: [reply]})
    with offline(client):
        assert commands.count("@e[tag=mine]") == found
    assert client.commands == [command]


@pytest.mark.parametrize(
    "reply, value",
    [
        ("#ticks has 42 [demo]", 42),
        ("#ticks has -7 [demo]", -7),
        ("Can't get value of demo for #ticks; none is set", None),
        ("Unknown scoreboard objective 'demo'", None),
    ],
)
def test_score(reply: str, value: int | None):
    command = "scoreboard players get #ticks demo"
    client = scripted({command: ["", reply]})
    with offline(client):
        assert commands.score("#ticks", "demo") == value
    assert client.commands == [command, command]


def test_set_score():
    command = "scoreboard players set #ticks demo 5"
    client = scripted({command: ["Set [demo] for #ticks to 5"]})
    with offline(client):
        commands.set_score("#ticks", 5, "demo")
    assert client.commands == [command]


def test_data(fake: FakeClient):
    commands.cmd('data modify storage demo:state door set value {open:1b,by:"me"}')
    assert commands.data("storage demo:state door") == '{open:1b,by:"me"}'
    assert commands.data("storage demo:state window") == ""
    assert fake.commands[-1] == "data get storage demo:state window"


def test_data_of_an_entity():
    command = "data get entity @e[tag=mine,limit=1] Pos"
    said = "Armor Stand has the following entity data: [1.5d, 64.0d, 2.5d]"
    with offline(scripted({command: [said]})):
        assert commands.data("entity @e[tag=mine,limit=1] Pos") == "[1.5d, 64.0d, 2.5d]"
    with offline(scripted({command: ["No entity was found"]})):
        assert commands.data("entity @e[tag=mine,limit=1] Pos") == ""


def test_players_online():
    client = FakeClient(FakeWorld((0, 0, 0), (1, 1, 1)))
    with offline(client):
        assert commands.players_online() == []
        client.players = ["Steve", "Alex"]
        assert commands.players_online() == ["Steve", "Alex"]
    assert client.commands == ["list", "list"]


def test_players_online_reads_past_a_garbled_reply():
    good = "There are 1 of a max of 20 players online: Steve"
    client = scripted({"list": ["", f"noise{good}"]})
    with offline(client):
        assert commands.players_online() == ["Steve"]
    # players online and no names: not "nobody"
    with offline(scripted({"list": ["There are 2 of a max of 20 players online:"]})):
        assert commands.players_online() == ["?"]
    with offline(scripted({"list": ["nonsense"]})):
        with pytest.raises(RuntimeError, match="cannot tell who is online"):
            commands.players_online()


def test_world_seed():
    with offline(FakeClient(FakeWorld((0, 0, 0), (1, 1, 1)), seed=-123)) as client:
        assert commands.world_seed() == -123
    assert client.commands == ["seed"]
    with offline(scripted({"seed": ["Unknown or incomplete command"]})):
        with pytest.raises(RuntimeError, match="cannot read the world's seed"):
            commands.world_seed()


# ----------------------------------------------------------------------- time


def test_gametime(fake: FakeClient):
    assert commands.gametime() == 0
    fake.gametime = 1234
    assert commands.gametime() == 1234
    with offline(scripted({"time query gametime": ["nonsense"]})):
        assert commands.gametime() is None


def test_tick_sprints_with_nobody_online(fake: FakeClient):
    waits: list[float] = []
    commands.tick(40, waits.append)
    assert fake.commands == ["list", "tick sprint 40"]
    assert waits == [0.55]
    commands.tick(4000, waits.append)
    assert waits[-1] == 3  # never a long wait for a sprint


def test_tick_waits_with_a_player_online(fake: FakeClient):
    fake.players = ["Steve"]
    waits: list[float] = []
    commands.tick(40, waits.append)
    assert fake.commands == ["list"]  # no sprint in somebody's game
    assert waits == [2.5]


def test_advance_sprints_in_steps(fake: FakeClient):
    commands.advance(400, no_wait)
    assert fake.gametime == 400
    sprints = [c for c in fake.commands if c.startswith("tick sprint")]
    assert sprints == ["tick sprint 150", "tick sprint 150", "tick sprint 100"]


def test_advance_waits_for_each_sprint_to_end():
    class Slow(FakeClient):
        """a server whose sprints are still going for the next two asks"""

        asked = 0

        def _answer(self, command: str) -> str:
            if command == "tick query":
                self.asked += 1
                if self.asked % 3:
                    return "The game is sprinting"
            return super()._answer(command)

    waits: list[float] = []
    with offline(Slow(FakeWorld((0, 0, 0), (1, 1, 1)))) as client:
        commands.advance(10, waits.append)
    assert client.commands.count("tick sprint 10") == 1
    assert client.commands.count("tick query") == 3
    assert waits == [0.05] * 3


def test_advance_with_a_player_online_only_waits(fake: FakeClient):
    fake.players = ["Steve"]
    waits: list[float] = []
    commands.advance(40, waits.append)
    assert not [c for c in fake.commands if c.startswith("tick sprint")]
    assert waits == [2.5]


def test_advance_gives_up_on_a_stopped_clock(monkeypatch: pytest.MonkeyPatch):
    clock = iter(range(0, 100000, 20))
    monkeypatch.setattr(commands.time, "time", lambda: next(clock))
    stopped = scripted({"tick sprint 10": ["Sprinting 10 ticks"]})
    stopped.scripted["time query gametime"] = ["The game time is 5 tick(s)"]
    with offline(stopped):
        with pytest.raises(RuntimeError, match="did not advance 10 ticks"):
            commands.advance(10, no_wait)


# ------------------------------------------------------------------ forceload


def test_chunk_pieces():
    assert commands.chunk_pieces(5, 5, 6, 6) == [(0, 0, 15, 15)]
    assert commands.chunk_pieces(-1, -1, 0, 0) == [(-16, -16, 15, 15)]
    # 20 x 20 chunks is more than one command takes: 20 columns by 12 rows
    pieces = commands.chunk_pieces(0, 0, 319, 319)
    assert pieces == [(0, 0, 319, 191), (0, 192, 319, 319)]
    # wider than the limit: columns of the limit, a row each
    pieces = commands.chunk_pieces(0, 0, 16 * 300 - 1, 31)
    assert len(pieces) == 4
    for limit in (1, 7, 256):
        pieces = commands.chunk_pieces(-40, 3, 200, 90, limit)
        chunks = [
            (cx, cz)
            for x1, z1, x2, z2 in pieces
            for cx in range(x1 // 16, x2 // 16 + 1)
            for cz in range(z1 // 16, z2 // 16 + 1)
        ]
        assert all(
            ((x2 - x1 + 1) // 16) * ((z2 - z1 + 1) // 16) <= limit
            for x1, z1, x2, z2 in pieces
        )
        # every chunk of the box, each once
        assert len(chunks) == len(set(chunks)) == 16 * 6


def loading(after: int) -> Callable[[FakeClient, str], str | None]:
    """a reply for a chunk probe that says "not loaded" the first times"""
    asked = {"n": 0}

    def answer(_client: FakeClient, command: str) -> str | None:
        if command.startswith("execute if block"):
            asked["n"] += 1
            if asked["n"] <= after:
                return NOT_LOADED
        return None

    return answer


class Loading(FakeClient):
    """a fake whose chunks take a few probes to load"""

    def __init__(self, after: int) -> None:
        super().__init__(FakeWorld((0, 0, 0), (47, 15, 47)))
        self.slow = loading(after)

    def _answer(self, command: str) -> str:
        said = self.slow(self, command)
        return super()._answer(command) if said is None else said


def test_forceload_waits_until_loaded():
    waits: list[float] = []
    with offline(Loading(after=12)) as client:
        replies = commands.forceload(3, 3, 40, 20, waits.append)
        assert replies == ["Marked 6 chunks in minecraft:overworld to be force loaded"]
        assert commands.forceloaded() == {(x, z) for x in range(3) for z in range(2)}
        assert commands.unloaded([(0, 0), (100, 0), (40, 20)]) == [(100, 0)]
    assert client.commands[0] == "forceload add 0 0 47 31"
    # the corners, the middles and the centre are asked for, from the first
    assert client.commands[1] == "execute if block 3 0 3 minecraft:air"
    # two rounds that found a chunk not loaded, then a second for the entities
    assert waits == [0.5, 0.5, 0.35]
    assert "tick sprint 20" in client.commands


def test_forceload_gives_up():
    with offline(Loading(after=10**6)):
        with pytest.raises(RuntimeError, match="still not loaded after a minute"):
            commands.forceload(0, 0, 15, 15, no_wait)


def test_forceload_in_pieces_and_unforceload():
    client = FakeClient(FakeWorld((0, 0, 0), (1, 1, 1)))
    with offline(client):
        replies = commands.forceload(0, 0, 319, 319, no_wait)
        assert len(replies) == 2 and all("Marked" in r for r in replies)
        assert len(commands.forceloaded()) == 400
        replies = commands.unforceload(0, 0, 319, 319)
        assert len(replies) == 2 and all("Unmarked" in r for r in replies)
        assert commands.forceloaded() == set()
    assert "forceload remove 0 0 319 191" in client.commands


def test_forceloaded_asks_again():
    one = "A force loaded chunk was found in minecraft:overworld at: [1, -2]"
    two = "2 force loaded chunks were found in minecraft:overworld at: [1, -2], [3, 4]"
    client = scripted({"forceload query": ["", one, two]})
    with offline(client):
        assert commands.forceloaded() == {(1, -2)}
        assert client.commands == ["forceload query"] * 2
        # asked twice, a chunk in either reply counts
        client.scripted["forceload query"] = [one, two]
        assert commands.forceloaded(asks=2) == {(1, -2), (3, 4)}
    with offline(FakeClient(FakeWorld((0, 0, 0), (1, 1, 1)))):
        assert commands.forceloaded() == set()


def test_forceloaded_while_releases_only_what_it_added(fake: FakeClient):
    before = set(fake.forceloaded)
    fake.commands.clear()
    with commands.forceloaded_while({(2, 2), (5, 5), (5, 6)}, no_wait):
        assert fake.forceloaded == before | {(5, 5), (5, 6)}
        inside = list(fake.commands)
    assert fake.forceloaded == before
    assert inside[:4] == [
        "forceload query",
        "forceload query",
        "forceload add 80 80",
        "forceload add 80 96",
    ]
    # each chunk is seen to be loaded, the one that was loaded already too
    assert "execute if block 32 0 32 minecraft:air" in inside
    assert fake.gametime == 10
    assert fake.commands[-2:] == ["forceload remove 80 80", "forceload remove 80 96"]


def test_forceloaded_while_releases_after_an_error(fake: FakeClient):
    before = set(fake.forceloaded)
    with pytest.raises(KeyError):
        with commands.forceloaded_while([(9, 9)], no_wait):
            raise KeyError("the build broke")
    assert fake.forceloaded == before


def test_forceloaded_while_gives_up_and_releases():
    with offline(Loading(after=10**6)) as client:
        with pytest.raises(RuntimeError, match="chunk 9, 9 did not load"):
            with commands.forceloaded_while([(9, 9)], no_wait):
                raise AssertionError("the block ran")
    assert client.forceloaded == set()
