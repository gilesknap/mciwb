"""
Unit tests for mciwb.datapack: building a pack, writing it, and installing
it in a fake world
"""

import json
from pathlib import Path

import pytest

from mciwb import datapack
from mciwb.builders.placer import MAX_FILL
from mciwb.datapack import Pack, PackError
from mciwb.fake import FakeClient, FakeWorld


def small_pack() -> Pack:
    pack = Pack("demo", description="A demo", stamp="s1")
    pack.objectives({"demo": "dummy"})
    pack.constants("demo", 60, 10)
    pack.function("tick", ["scoreboard players add #t demo 1"], tick=True)
    pack.function("door/open", ["# opens the door", "say open"], load=True)
    pack.loot_table("key", {"pools": []})
    pack.tag("entity_type", "minecraft:raiders", ["minecraft:husk"])
    return pack


def fake_world(datapacks: Path | None = None) -> FakeClient:
    return FakeClient(FakeWorld((0, 0, 0), (15, 15, 15)), datapacks_dir=datapacks)


@pytest.mark.parametrize(
    "line, fault",
    [
        ("say a\nsay b", "line break"),
        ("  ", "empty command"),
        (" say hi", "space round"),
        ("/say hi", "no leading /"),
        ("say " + "x" * datapack.MAX_LINE, "characters"),
        ("say hi\\", "trailing backslash"),
        ("$say hi", "macro line with no"),
        ("say $(name)", "does not start with"),
    ],
)
def test_check_line_faults(line: str, fault: str):
    with pytest.raises(PackError, match=f"here: .*{fault}"):
        datapack.check_line(line, "here")


def test_check_line_good():
    for line in ("say hi", "# a comment with $(name)", "$say $(name)"):
        datapack.check_line(line)


def test_fill():
    assert datapack.MAX_FILL is MAX_FILL
    assert datapack.fill_volume((0, 0, 0), (31, 31, 31)) == MAX_FILL
    # the lower corner comes first, whichever way round they are given
    command = datapack.fill((3, 9, -1), (1, 2, -4), "minecraft:stone")
    assert command == "fill 1 2 -4 3 9 -1 minecraft:stone"
    command = datapack.fill((0, 0, 0), (31, 31, 31), "air", "replace minecraft:water")
    assert command == "fill 0 0 0 31 31 31 air replace minecraft:water"


def test_fill_limit():
    with pytest.raises(PackError, match=f"fill of 33792 blocks .max {MAX_FILL}"):
        datapack.fill((0, 0, 0), (32, 31, 31), "minecraft:stone")


def test_box_selector():
    assert datapack.box_selector((5, 9, 3), (1, 2, 3)) == "x=1,y=2,z=3,dx=4,dy=7,dz=0"


def test_mmss_lines():
    lines = datapack.mmss_lines("#left", "demo", "demo:pack", "clock")
    assert len(lines) == 11
    assert lines[0] == "scoreboard players operation #mm.m demo = #left demo"
    assert lines[-1] == (
        "execute store result storage demo:pack clock.o int 1 "
        "run scoreboard players get #mm.o demo"
    )
    for line in lines:
        datapack.check_line(line)


def test_pack_names():
    pack = Pack("demo")
    assert (pack.name, pack.namespace, pack.description) == ("demo", "demo", "")
    assert pack.storage == "demo:pack"
    assert pack.id("door/open") == "demo:door/open"
    assert float(pack.stamp) > 0  # the time, when no stamp is given
    assert Pack("demo", "other").id("a") == "other:a"
    for name, namespace in (("Demo", None), ("demo", "a b"), ("", None), ("..", None)):
        with pytest.raises(PackError, match="bad pack name or namespace"):
            Pack(name, namespace)
    for path in ("Door", "../../outside", "door/./open", "door/.."):
        with pytest.raises(PackError, match="bad function name"):
            pack.id(path)
    assert pack.id("door/.open") == "demo:door/.open"


def test_pack_refuses():
    pack = small_pack()
    with pytest.raises(PackError, match="demo:tick defined twice"):
        pack.function("tick", ["say again"])
    with pytest.raises(PackError, match="_load is the pack's own"):
        pack.function("_load", ["say mine"])
    with pytest.raises(PackError, match="demo:bad line 2: .*no leading /"):
        pack.function("bad", ["say ok", "/say no"])
    with pytest.raises(PackError, match="bad objective name"):
        pack.objectives({"has space": "dummy"})
    with pytest.raises(PackError, match="given two criteria"):
        pack.objectives({"demo": "deathCount"})
    with pytest.raises(PackError, match="unknown objective"):
        pack.constants("other", 1)
    with pytest.raises(PackError, match="bad tag name"):
        pack.tag("block", "no_namespace", [])
    with pytest.raises(PackError, match="bad tag registry"):
        pack.tag("function", "minecraft:tick", [])
    assert "bad" not in pack.functions


def test_pack_too_many_commands():
    lines = ["say hi"] * (datapack.MAX_COMMANDS + 1)
    with pytest.raises(PackError, match="65537 commands"):
        Pack("demo").function("long", lines)
    # comments are not commands
    Pack("demo").function("long", ["# note", *lines[1:]])


def test_pack_tag_adds():
    pack = Pack("demo")
    assert pack.tag("block", "demo:soft", ["minecraft:sand"]) == "#demo:soft"
    pack.tag("block", "demo:soft", ["minecraft:sand", "minecraft:gravel"])
    assert pack.tags["block", "demo:soft"] == ["minecraft:sand", "minecraft:gravel"]


def test_pack_teardown_lines():
    assert small_pack().teardown_lines() == [
        "scoreboard objectives remove demo",
        "data remove storage demo:pack stamp",
    ]


def test_pack_files_golden():
    """the files of a small pack, text and order: both are load-bearing"""
    mcmeta = (
        '{\n  "pack": {\n    "description": "A demo",\n'
        '    "min_format": 121,\n    "max_format": 121\n  }\n}\n'
    )
    assert list(small_pack().files().items()) == [
        ("pack.mcmeta", mcmeta),
        (
            "data/demo/function/_load.mcfunction",
            "scoreboard objectives add demo dummy\n"
            "scoreboard players set #10 demo 10\n"
            "scoreboard players set #60 demo 60\n"
            'data modify storage demo:pack stamp set value "s1"\n',
        ),
        ("data/demo/function/tick.mcfunction", "scoreboard players add #t demo 1\n"),
        ("data/demo/function/door/open.mcfunction", "# opens the door\nsay open\n"),
        ("data/demo/loot_table/key.json", '{\n  "pools": []\n}\n'),
        (
            "data/minecraft/tags/entity_type/raiders.json",
            '{\n  "replace": false,\n  "values": [\n    "minecraft:husk"\n  ]\n}\n',
        ),
        (
            "data/minecraft/tags/function/load.json",
            '{\n  "values": [\n    "demo:_load",\n    "demo:door/open"\n  ]\n}\n',
        ),
        (
            "data/minecraft/tags/function/tick.json",
            '{\n  "values": [\n    "demo:tick"\n  ]\n}\n',
        ),
    ]


def test_pack_files_no_tick_tag():
    files = Pack("demo", stamp="s").files()
    assert list(files) == [
        "pack.mcmeta",
        "data/demo/function/_load.mcfunction",
        "data/minecraft/tags/function/load.json",
    ]


def test_write(tmp_path: Path):
    pack = small_pack()
    other = tmp_path / "other"
    other.mkdir()
    folder = pack.write(tmp_path)
    assert folder == tmp_path / "demo"
    written = {
        str(p.relative_to(folder)): p.read_text()
        for p in folder.rglob("*")
        if p.is_file()
    }
    assert written == pack.files()

    # an older copy is replaced whole, and nothing else is touched
    (folder / "data/demo/function/stale.mcfunction").write_text("say old\n")
    pack.write(tmp_path)
    assert not (folder / "data/demo/function/stale.mcfunction").exists()
    assert other.is_dir()


def test_write_refuses_a_folder_that_is_not_a_pack(tmp_path: Path):
    pack = small_pack()
    precious = tmp_path / "demo"
    precious.mkdir()
    (precious / "keep.txt").write_text("keep me")
    with pytest.raises(PackError, match="not a datapack"):
        pack.write(tmp_path)
    with pytest.raises(PackError, match="not a datapack"):
        datapack.remove_folder(precious)
    with pytest.raises(PackError, match="not a datapack"):
        datapack.uninstall(fake_world(), pack, tmp_path)
    assert (precious / "keep.txt").read_text() == "keep me"


def test_remove_folder(tmp_path: Path):
    assert datapack.remove_folder(tmp_path / "absent") is False
    target = small_pack().write(tmp_path)
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(PackError, match="is a link"):
        datapack.remove_folder(link)
    assert datapack.remove_folder(target) is True
    assert not target.exists()


def test_pack_folder(tmp_path: Path):
    assert datapack.pack_folder(tmp_path, "demo") == tmp_path / "demo"
    with pytest.raises(PackError, match="no such datapacks folder"):
        datapack.pack_folder(tmp_path / "absent", "demo")
    with pytest.raises(PackError, match="bad pack name"):
        datapack.pack_folder(tmp_path, "../demo")


def server_folder(tmp_path: Path) -> tuple[Path, Path]:
    """a server's folder as a plain server lays it out: datapacks and log"""
    datapacks = tmp_path / "world" / "datapacks"
    datapacks.mkdir(parents=True)
    log = tmp_path / "logs" / "latest.log"
    log.parent.mkdir()
    log.write_text("[10:00:00] [Server thread/ERROR]: an old error of demo:tick\n")
    return datapacks, log


def test_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(datapack.time, "sleep", lambda _s: None)
    datapacks, log = server_folder(tmp_path)
    assert datapack.server_log(datapacks) == log
    world = fake_world(datapacks)
    pack = small_pack()

    folder = datapack.install(world, pack, datapacks)

    assert folder == datapacks / "demo"
    assert json.loads((folder / "pack.mcmeta").read_text())["pack"]["max_format"] == 121
    # the fake ran the load tag's functions on reload, so the stamp is there
    assert world.storage["demo:pack", "stamp"] == '"s1"'
    assert world.commands == ["reload", "data get storage demo:pack stamp"]

    assert datapack.uninstall(world, pack, datapacks) is True
    assert not folder.exists()
    assert world.commands[2:] == [
        "scoreboard objectives remove demo",
        "data remove storage demo:pack stamp",
        "reload",
        "datapack list",
    ]
    assert datapack.uninstall(world, pack, datapacks) is False


def test_install_polls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """a pack that never loads is polled 41 times, the server made to tick
    on every fourth, with a quarter of a second between"""
    sleeps: list[float] = []
    monkeypatch.setattr(datapack.time, "sleep", sleeps.append)
    datapacks, _ = server_folder(tmp_path)
    world = fake_world()  # with no datapacks folder, its reload loads nothing

    def cmd(command: str) -> str:
        if command == "datapack list enabled":
            return "There are 2 data pack(s) enabled: [vanilla (built-in)], [file/demo]"
        return FakeClient.cmd(world, command)

    world.cmd = cmd  # type: ignore[method-assign]
    with pytest.raises(PackError, match="its load function did not run"):
        datapack.install(world, small_pack(), datapacks)

    assert sleeps == [0.25] * 40
    assert world.commands.count("data get storage demo:pack stamp") == 41
    assert world.commands.count("tick sprint 2") == 10
    assert world.commands[1:6] == [*["data get storage demo:pack stamp"] * 4] + [
        "tick sprint 2"
    ]
    assert 'datapack enable "file/demo"' not in world.commands
    # the pack's folder stays, to look at
    assert (datapacks / "demo" / "pack.mcmeta").is_file()


def test_install_enables_a_disabled_pack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(datapack.time, "sleep", lambda _s: None)
    datapacks, _ = server_folder(tmp_path)
    world = fake_world()
    with pytest.raises(PackError, match="did not load whole"):
        datapack.install(world, small_pack(), datapacks)
    # the fake's "datapack list enabled" is empty, so the pack is enabled
    # by hand and given as long again
    assert world.commands.count('datapack enable "file/demo"') == 1
    assert world.commands.count("data get storage demo:pack stamp") == 82


def test_install_reads_the_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(datapack.time, "sleep", lambda _s: None)
    datapacks, log = server_folder(tmp_path)
    world = fake_world(datapacks)
    reload = FakeClient.cmd
    logs = [log]

    def cmd(command: str) -> str:
        if command == "reload":
            with logs[-1].open("a") as f:
                f.write(
                    "[10:01:00] [Worker-Main-1/ERROR]: Failed to load function"
                    " demo:tick\n"
                    "[10:01:00] [Worker-Main-1/ERROR]: Failed to load function"
                    " elsewhere:tick\n"
                    "[10:01:00] [Server thread/INFO]: Couldn't load tag"
                    " minecraft:tick as it is missing following references:"
                    " demo:tick (from file/demo)\n"
                    "[10:01:00] [Server thread/INFO]: demo: nothing wrong here\n"
                )
        return reload(world, command)

    world.cmd = cmd  # type: ignore[method-assign]
    with pytest.raises(PackError) as error:
        datapack.install(world, small_pack(), datapacks)
    # only what the log says after the reload, and only about this pack
    lines = str(error.value).splitlines()
    assert lines[0] == "datapack demo did not load whole:"
    assert len(lines) == 3
    assert "Failed to load function demo:tick" in lines[1]
    assert "Couldn't load tag minecraft:tick" in lines[2]

    # a log given by name is read in the same way
    elsewhere = tmp_path / "server.log"
    log.rename(elsewhere)
    logs.append(elsewhere)
    assert datapack.server_log(datapacks) is None
    with pytest.raises(PackError, match="Failed to load function demo:tick"):
        datapack.install(world, small_pack(), datapacks, log_file=elsewhere)


def test_load_errors(tmp_path: Path):
    log = tmp_path / "latest.log"
    before = "[10:00:00] [Server thread/ERROR]: before\n"
    log.write_text(
        before
        + "[10:00:01] [Server thread/INFO]: Done\n"
        + "[10:00:02] [Server thread/ERROR]: after\n"
        + "[10:00:03] [Server thread/WARN]: Failed to load something\n"
    )
    assert len(datapack.load_errors(log)) == 3
    after = datapack.load_errors(log, len(before.encode()))
    assert [line.rpartition(": ")[2] for line in after] == [
        "after",
        "Failed to load something",
    ]


def test_enabled_packs():
    class World:
        def cmd(self, cmd: str, /) -> str:
            assert cmd == "datapack list enabled"
            return (
                "There are 3 data pack(s) enabled: [vanilla (built-in)], "
                "[file/demo (world)], [file/other]"
            )

    assert datapack.enabled_packs(World()) == ["vanilla", "file/demo", "file/other"]
