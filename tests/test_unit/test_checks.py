"""
Unit tests for mciwb.checks: the check harness, and the checks of a
datapack and of a build's commands
"""

import json
from contextlib import contextmanager

import pytest

from mciwb import checks, commands, datapack
from mciwb.fake import FakeClient, FakeWorld, offline
from mciwb.item import MINECRAFT_VERSION


def small_pack() -> datapack.Pack:
    pack = datapack.Pack("demo", stamp="s1")
    pack.objectives({"demo": "dummy"})
    pack.function("tick", ["function demo:door/open"], tick=True)
    pack.function(
        "door/open",
        ["# opens the door", "setblock 1 2 3 minecraft:air", "function #demo:all"],
    )
    return pack


# ---------------------------------------------------------------- the harness


def test_expect():
    problems: list[str] = []
    checks.expect(problems, "the score", 3, 3)
    checks.expect(problems, "the scores", {"a": 1}, {"a": 1})
    assert problems == []
    checks.expect(problems, "the score", 2, 3)
    checks.expect(problems, "the pair", (0, True), (1, True))
    assert problems == [
        "the score: read 2, expected 3",
        "the pair: read (0, True), expected (1, True)",
    ]


def test_todo_and_todos():
    later = checks.todo("the doors open and shut")
    assert later.todo == "the doors open and shut"  # type: ignore[attr-defined]
    with pytest.raises(NotImplementedError):
        later()
    with pytest.raises(NotImplementedError):
        later("a context")
    all_checks = {"sums": lambda: [], "doors": later, "lamps": checks.todo("lamps")}
    assert checks.todos(all_checks) == {
        "doors": "the doors open and shut",
        "lamps": "lamps",
    }
    assert checks.todos(all_checks, ["sums", "lamps"]) == {"lamps": "lamps"}
    assert checks.todos(all_checks, []) == {}


def test_selected(monkeypatch: pytest.MonkeyPatch):
    known = ["layout", "names", "tunnel_0", "tunnel_1"]
    monkeypatch.delenv("CHECKS", raising=False)
    assert checks.selected(known) is None
    monkeypatch.setenv("CHECKS", "")
    assert checks.selected(known) is None
    monkeypatch.setenv("CHECKS", "names,layout")
    assert checks.selected(known) == ["names", "layout"]
    assert checks.selected() == ["names", "layout"]

    # another variable, and a name that stands for several checks
    monkeypatch.setenv("ONLY", "tunnels,names")
    groups = {"tunnels": ["tunnel_0", "tunnel_1"]}
    assert checks.selected(known, "ONLY", groups) == ["tunnel_0", "tunnel_1", "names"]

    monkeypatch.setenv("CHECKS", "names,nonsense")
    with pytest.raises(SystemExit) as stop:
        checks.selected(known)
    assert "unknown checks ['nonsense']" in str(stop.value)
    assert "tunnel_1" in str(stop.value)
    # with no names to check against, anything goes
    assert checks.selected() == ["names", "nonsense"]


def test_run_checks_in_order_with_arguments():
    seen = []

    def first(ctx, more):
        seen.append(("first", ctx, more))
        return []

    def second(ctx, more):
        seen.append(("second", ctx, more))
        return ["a problem", "another"]

    all_checks = {"first": first, "later": checks.todo("later"), "second": second}
    results = checks.run_checks(all_checks, "ctx", 2)
    assert results == {"first": [], "second": ["a problem", "another"]}
    assert list(results) == ["first", "second"]
    assert seen == [("first", "ctx", 2), ("second", "ctx", 2)]

    assert checks.run_checks(all_checks, "ctx", 2, wanted=["second"]) == {
        "second": ["a problem", "another"]
    }
    # a name that is not a check, or is one not written yet, runs nothing
    assert checks.run_checks(all_checks, "ctx", 2, wanted=["later", "x"]) == {}


def test_run_checks_catches_exceptions():
    def broken():
        raise ValueError("no")

    def refused():
        raise SystemExit("a player is online")

    results = checks.run_checks({"broken": broken, "fine": lambda: []})
    assert results == {
        "broken": ["the check failed to run: ValueError('no')"],
        "fine": [],
    }
    # SystemExit is not an Exception: it stops a live run
    with pytest.raises(SystemExit):
        checks.run_checks({"refused": refused, "fine": lambda: []})
    # the offline runner takes a build that refused to start as a failure
    results = checks.run_checks(
        {"refused": refused, "fine": lambda: []},
        catch=SystemExit,
        failed=lambda e: f"the offline build did not run: {e}",
    )
    assert results == {
        "refused": ["the offline build did not run: a player is online"],
        "fine": [],
    }
    # and then any other exception is not caught
    with pytest.raises(ValueError):
        checks.run_checks({"broken": broken}, catch=SystemExit)


def test_run_checks_around_and_announce(capsys: pytest.CaptureFixture[str]):
    events = []

    @contextmanager
    def kept():
        events.append("in")
        try:
            yield
        finally:
            events.append("out")

    def broken():
        events.append("broken")
        raise ValueError("no")

    def fine():
        events.append("fine")
        return []

    results = checks.run_checks(
        {"broken": broken, "fine": fine}, around=kept, announce=True
    )
    assert events == ["in", "broken", "out", "in", "fine", "out"]
    assert results["fine"] == [] and len(results["broken"]) == 1
    assert capsys.readouterr().out == "-- broken\n-- fine\n"

    @contextmanager
    def cannot_put_back():
        yield
        raise RuntimeError("the level was not put back")

    # what goes wrong in the context manager is the check's failure
    results = checks.run_checks({"fine": fine}, around=cannot_put_back)
    assert "the level was not put back" in results["fine"][0]


def test_report(capsys: pytest.CaptureFixture[str]):
    results = {"layout": [], "names": ["a (in x) is unknown", "b"], "build": []}
    assert checks.report(results, {"doors": "the doors open"}) is False
    assert capsys.readouterr().out.splitlines() == [
        "PASS layout",
        "FAIL names",
        "     a (in x) is unknown",
        "     b",
        "PASS build",
        "TODO doors: the doors open",
        "2/3 checks passed",
    ]
    # a TODO is not a pass, and not a failure either
    assert checks.report({"layout": []}, {"doors": "the doors open"}) is True
    assert capsys.readouterr().out.splitlines()[-1] == "1/1 checks passed"
    assert checks.report({}) is True
    assert capsys.readouterr().out == "0/0 checks passed\n"


# ------------------------------------------------------------ checks of a pack


def test_pack_functions():
    funcs = checks.pack_functions(small_pack().files())
    assert funcs["demo:tick"] == ["function demo:door/open"]
    # comments and empty lines are not commands
    assert funcs["demo:door/open"] == [
        "setblock 1 2 3 minecraft:air",
        "function #demo:all",
    ]
    assert "demo:_load" in funcs
    files = {
        "data/a/function/x.mcfunction": "say 1\n\n  # note\n  say 2  \n",
        "data/a/functions/old.mcfunction": "say no",  # the plural folder
        "data/a/tags/function/x.json": "{}",
    }
    assert checks.pack_functions(files) == {"a:x": ["say 1", "say 2"]}


def test_good_pack_has_no_problems():
    files = small_pack().files()
    assert checks.line_problems(files) == []
    assert checks.function_problems(files) == []
    assert checks.name_problems(checks.pack_functions(files)) == []


def test_line_problems():
    files = small_pack().files()
    files["data/demo/function/bad.mcfunction"] = "say ok\n/say hi\nsay $(name)\n"
    problems = checks.line_problems(files)
    assert len(problems) == 2
    assert "data/demo/function/bad.mcfunction line 2" in problems[0]
    assert "no leading /" in problems[0]
    assert "line 3" in problems[1]


def test_function_problems():
    files = small_pack().files()
    files["data/demo/function/caller.mcfunction"] = (
        "say hi\n"
        "execute as @a run function demo:missing\n"
        "function demo:tick\n"
        "function #demo:any_tag\n"
    )
    tick_tag = "data/minecraft/tags/function/tick.json"
    values = json.loads(files[tick_tag])["values"]
    files[tick_tag] = json.dumps({"values": [*values, {"id": "demo:gone"}]})
    files["data/demo/tags/function/broken.json"] = "{not json"
    files["data/demo/tags/function/empty.json"] = "{}"
    problems = checks.function_problems(files)
    assert "demo:caller line 2: no function demo:missing" in problems
    assert f"{tick_tag}: no function demo:gone" in problems
    assert sum("broken.json" in p for p in problems) == 1
    assert sum("empty.json: KeyError" in p for p in problems) == 1
    assert len(problems) == 4

    assert checks.function_problems({}) == [
        "pack.mcmeta: KeyError('pack.mcmeta')",
        "no functions",
    ]
    assert "pack.mcmeta" in checks.function_problems({"pack.mcmeta": "{}"})[0]


@pytest.mark.parametrize(
    "command, names",
    [
        ("setblock 1 2 3 stone", {"minecraft:stone"}),
        ("setblock ~ ~1 ~ minecraft:oak_stairs[facing=east]", {"minecraft:oak_stairs"}),
        (
            'setblock 1 2 3 chest{Items:[{id:"minecraft:nonsense"}]}',
            {"minecraft:chest"},
        ),
        (
            "fill 0 0 0 1 1 1 minecraft:glass replace minecraft:water",
            {"minecraft:glass", "minecraft:water"},
        ),
        ("fill 0 0 0 1 1 1 air replace #minecraft:leaves", {"minecraft:air"}),
        (
            "execute if block 1 2 3 lever[powered=true] unless block 1 3 3 tnt run "
            "setblock 1 4 3 torch",
            {"minecraft:lever", "minecraft:tnt", "minecraft:torch"},
        ),
        ("give @a[tag=x] minecraft:diamond 3", {"minecraft:diamond"}),
        ("give Steve other:thing", {"other:thing"}),
        ("effect give @a minecraft:speed 5", set()),
        ("say setblock is a command", set()),
    ],
)
def test_names_in(command: str, names: set[str]):
    assert checks.names_in(command) == names


def test_name_problems():
    commands_by_source = {
        "demo:tick": ["setblock 1 2 3 minecraft:stone", "give @a minecraft:nonsense"],
        "demo:door": ["give @a minecraft:nonsense", "setblock 1 2 3 air"],
        "the build": ["fill 0 0 0 1 1 1 minecraft:grass_path"],
    }
    assert checks.name_problems(commands_by_source) == [
        f"minecraft:grass_path (in the build) is not in Minecraft {MINECRAFT_VERSION}",
        f"minecraft:nonsense (in demo:tick) is not in Minecraft {MINECRAFT_VERSION}",
    ]


def test_long_commands():
    limit = commands.MAX_RCON_COMMAND
    good = "say " + "x" * (limit - 4)
    assert checks.long_commands(["say hi", good]) == []
    problems = checks.long_commands(["say hi", good + "x", "say " + "é" * 800])
    assert problems == [
        f"command of {limit + 1} bytes: {(good + 'x')[:60]}...",
        f"command of 1604 bytes: {('say ' + 'é' * 800)[:60]}...",
    ]
    assert checks.long_commands(["say hi", "say hello"], limit=6) == [
        "command of 9 bytes: say hello..."
    ]


def test_checks_of_a_build_against_the_fake_client():
    """the whole of it, as a build's own verify script would use it"""
    fake = FakeClient(FakeWorld((0, 0, 0), (15, 15, 15)), everything_loaded=True)
    with offline(fake):
        commands.fill((0, 0, 0), (3, 0, 3), "minecraft:stone")
        commands.setblock((1, 1, 1), "minecraft:lantern")
        fake.run("setblock 2 1 2 minecraft:lantren" + " " * 1500)
    files = small_pack().files()
    all_checks = {
        "functions": lambda: checks.function_problems(files),
        "names": lambda: checks.name_problems(
            {**checks.pack_functions(files), "the build": fake.commands}
        ),
        "lengths": lambda: checks.long_commands(fake.commands),
        "play": checks.todo("a game played through"),
    }
    results = checks.run_checks(all_checks)
    assert results["functions"] == []
    assert results["names"] == [
        f"minecraft:lantren (in the build) is not in Minecraft {MINECRAFT_VERSION}"
    ]
    assert len(results["lengths"]) == 1
    assert "play" not in results
