"""
Snapshots and undo (mciwb.undo), over RCON with the mock world and from
world files, and through Iwb and the command line
"""

import os
import threading
from pathlib import Path

import pytest
from typer.testing import CliRunner

import mciwb.iwb
from mciwb import undo as undo_module
from mciwb.__main__ import LOCK_ENV, cli
from mciwb.builders import BuildError, Schematic
from mciwb.imports import Item, Iwb, Vec3, Volume
from mciwb.lock import run_lock
from mciwb.undo import FROM_FILES, FROM_RCON, find, snapshot, snapshots, undo
from tests.anvil_writer import write_world
from tests.mockclient import MockClient

runner = CliRunner()

START, END = Vec3(2, 3, 4), Vec3(6, 6, 8)
SITE = Volume.from_corners(START, END)
STAIRS = "minecraft:oak_stairs[facing=east,half=top,shape=straight]"
CHEST = START + Vec3(4, 0, 4)
DOOR = "minecraft:oak_door[facing=south,half=lower,hinge=right,open=true]"
BED = "minecraft:red_bed[facing=east,part={}]"


def build(client: MockClient):
    """A small build with air in it: a slab of stone, stairs and a chest"""
    client.fill(START, Vec3(END.x, START.y, END.z), Item.STONE)
    client.setblock(START + Vec3(1, 1, 1), STAIRS)
    client.setblock(START + Vec3(2, 1, 1), "minecraft:oak_log[axis=x]")
    for i, half in enumerate(("lower", "upper")):
        client.setblock(START + Vec3(3, 1 + i, 3), DOOR.replace("lower", half))
    for i, part in enumerate(("foot", "head")):
        client.setblock(START + Vec3(1 + i, 1, 3), BED.format(part))
    client.setblock(CHEST, 'minecraft:chest{Items:[{Slot:0b,id:"apple"}]}')


def wreck(client: MockClient):
    """Fill most of the site with TNT and dig a hole, sparing the chest"""
    client.fill(START + Vec3(0, 1, 0), END, Item.TNT)
    client.fill(START, START + Vec3(2, 0, 2), Item.AIR)


def corners(volume: Volume) -> tuple[Vec3, Vec3]:
    return volume.start, volume.end


def state(client: MockClient) -> list[str]:
    cells = Volume.from_corners(START - 1, END + 1).size.i_tuple
    return [
        client.state_at(START - 1 + Vec3(x, y, z))
        for x in range(cells[0])
        for y in range(cells[1])
        for z in range(cells[2])
    ]


@pytest.fixture()
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use a temporary folder as the default snapshots folder"""
    folder = tmp_path / "snapshots"
    monkeypatch.setattr(undo_module, "snapshot_folder_default", folder)
    return folder


@pytest.fixture()
def world(mock_client: MockClient, monkeypatch: pytest.MonkeyPatch, folder: Path):
    monkeypatch.setattr(mciwb.iwb, "Client", MockClient)
    world = Iwb(mock_client.host, mock_client.port, "pass")
    yield world
    world.stop()


# over RCON ###################################################################


def test_snapshot_undo(mock_client: MockClient, folder: Path):
    build(mock_client)
    before = state(mock_client)

    path = snapshot(SITE, "before")
    assert path == folder / "before.schem"
    # an ordinary schematic, which other tools can load
    assert Schematic.load(path).size == SITE.size

    wreck(mock_client)
    assert state(mock_client) != before
    mock_client.block_commands.clear()

    assert corners(undo("before")) == (START, END)
    assert state(mock_client) == before
    # the stairs face the way they did, and the air is back
    assert mock_client.state_at(START + Vec3(1, 1, 1)) == STAIRS
    assert mock_client.getblock(END) == Item.AIR
    # both halves of the door, and of the bed: two lower halves, or two
    # feet, would break each other
    upper = DOOR.replace("lower", "upper")
    assert mock_client.state_at(START + Vec3(3, 2, 3)) == upper
    assert mock_client.state_at(START + Vec3(2, 1, 3)) == BED.format("head")
    # the chest was not touched by the wreck, so it is not placed again
    # and keeps its contents
    assert "chest" not in " ".join(mock_client.block_commands)
    assert "apple" in mock_client.block_nbt[CHEST.i_tuple]

    # nothing differs now, so a second undo places nothing
    mock_client.block_commands.clear()
    undo("before")
    assert mock_client.block_commands == []


def test_undo_newest_by_default(mock_client: MockClient, folder: Path):
    first = snapshot(SITE)
    build(mock_client)
    second = snapshot(SITE)
    # a copied or restored file has a new modification time: the newest
    # snapshot is the one that was made last
    os.utime(first, (2**31, 2**31))
    # default names are the date and time, and never clash
    assert first.parent == folder and first != second
    assert [s.path for s in snapshots()] == [first, second]

    wreck(mock_client)
    undo()
    assert mock_client.state_at(START + Vec3(1, 1, 1)) == STAIRS
    # an older snapshot is still there to go back to: an empty site
    undo(first.stem)
    assert mock_client.getblock(START) == Item.AIR


def test_listing(mock_client: MockClient, folder: Path, tmp_path: Path):
    assert snapshots() == []  # no folder yet
    snapshot(SITE, "one")
    # a schematic that is not a snapshot is not listed
    Schematic.from_cuboid([[[Item.STONE]]]).save(folder / "other.schem")
    (folder / "junk.schem").write_text("not nbt")

    (info,) = snapshots()
    assert info.name == "one"
    assert corners(info.volume) == (START, END)
    assert info.source == FROM_RCON
    assert str(info).startswith("one  20")
    assert "(2, 3, 4) to (6, 6, 8) (5x4x5)  from RCON" in str(info)

    # another folder
    snapshot(SITE, "two", folder=tmp_path / "elsewhere")
    assert [s.name for s in snapshots(tmp_path / "elsewhere")] == ["two"]
    assert find("two.schem", tmp_path / "elsewhere").name == "two"


def test_names_and_errors(mock_client: MockClient, folder: Path):
    assert snapshot(SITE, "my build/1").name == "my_build_1.schem"
    # a snapshot is never replaced: the second one could be of the damage
    with pytest.raises(ValueError, match="already exists"):
        snapshot(SITE, "my build/1")

    with pytest.raises(ValueError, match="missing.schem not found"):
        undo("missing")
    Schematic.from_cuboid([[[Item.STONE]]]).save(folder / "other.schem")
    with pytest.raises(ValueError, match="not a snapshot"):
        undo("other")
    with pytest.raises(ValueError, match="no snapshots found"):
        undo(folder=folder / "empty")

    big = Volume.from_corners(Vec3(0, 0, 0), Vec3(32, 31, 31))
    with pytest.raises(ValueError, match="too many to read over RCON"):
        snapshot(big, "big")
    assert not (folder / "big.schem").exists()


# from world files ############################################################

BEFORE = {
    (2, 3, 4): "minecraft:stone",
    (3, 3, 4): DOOR,
    (4, 3, 4): "minecraft:chest[facing=west]",
    (5, 3, 4): "minecraft:oak_stairs",
}
# the door is turned, the stairs are gone and there is a new block
AFTER = {
    (2, 3, 4): "minecraft:stone",
    (3, 3, 4): DOOR.replace("south", "north"),
    (4, 3, 4): "minecraft:chest[facing=west]",
    (6, 3, 4): "minecraft:tnt",
}
ROW = Volume.from_corners(Vec3(2, 3, 4), Vec3(6, 3, 4))


def test_world_files(mock_client: MockClient, folder: Path, tmp_path: Path):
    """from world files a snapshot holds every block state"""
    world_folder = write_world(tmp_path / "world", BEFORE)
    path = snapshot(ROW, "row", world_folder=world_folder)
    # the server was asked to write its changes to the files first
    assert mock_client.commands == ["save-all flush"]
    assert find("row").source == FROM_FILES
    assert [str(b) for b in Schematic.load(path).blocks[:, 0, 0]] == [
        *BEFORE.values(),
        "minecraft:air",
    ]

    write_world(tmp_path / "world", AFTER)
    undo("row", world_folder=world_folder)
    # only what changed is placed, with its whole state. (The mock world
    # does not write the files, so the second look places them again.)
    assert mock_client.block_commands == 2 * [
        f"setblock 3 3 4 {DOOR}",
        "setblock 5 3 4 minecraft:oak_stairs",
        "setblock 6 3 4 minecraft:air",
    ]

    # with the files as they were, there is nothing to do
    write_world(tmp_path / "world", BEFORE)
    mock_client.block_commands.clear()
    undo("row", world_folder=world_folder)
    assert mock_client.block_commands == []


def test_mixed_sources(mock_client: MockClient, folder: Path, tmp_path: Path):
    world_folder = write_world(tmp_path / "world", BEFORE)

    # saved over RCON (few states), undone with the world files: a block of
    # the same name counts as unchanged, as its state was never known
    for pos, block in BEFORE.items():
        mock_client.setblock(Vec3(*pos), block)
    snapshot(ROW, "rcon")
    mock_client.block_commands.clear()
    undo("rcon", world_folder=world_folder)
    # only the stairs, whose state was read, and differs from the default
    assert mock_client.block_commands == 2 * [
        "setblock 5 3 4 minecraft:oak_stairs[facing=west,half=top,shape=inner_right]"
    ]

    # a wall torch reads over RCON as a torch (get_block), and from the
    # world files as itself: it is the same block, and is left alone
    wall_torch = {(2, 3, 4): "minecraft:wall_torch[facing=south]"}
    write_world(tmp_path / "world", BEFORE | wall_torch)
    mock_client.setblock(Vec3(2, 3, 4), "minecraft:torch")
    snapshot(ROW, "torch")
    mock_client.block_commands.clear()
    undo("torch", world_folder=world_folder)
    assert "torch" not in " ".join(mock_client.block_commands)
    write_world(tmp_path / "world", BEFORE)

    # saved from the world files, undone without them: everything is placed
    snapshot(ROW, "files", world_folder=world_folder)
    mock_client.block_commands.clear()
    undo("files")
    assert len(mock_client.block_commands) == 5


def test_undo_unloaded(mock_client: MockClient, folder: Path, monkeypatch):
    snapshot(SITE, "before")
    wreck(mock_client)
    monkeypatch.setattr(
        MockClient, "fill", lambda *args, **kwargs: "That position is not loaded"
    )
    with pytest.raises(BuildError, match="not loaded"):
        undo("before")


# Iwb and the command line ####################################################


def test_iwb(world: Iwb, mock_client: MockClient, folder: Path):
    build(mock_client)
    before = state(mock_client)
    path = world.snapshot(END, START)  # corners in any order
    assert path.parent == folder
    wreck(mock_client)
    assert corners(world.undo()) == (START, END)
    assert state(mock_client) == before
    assert [s.path for s in world.snapshots()] == [path]


def test_iwb_world_folder(world: Iwb, folder: Path, tmp_path: Path):
    world.world_folder = write_world(tmp_path / "world", BEFORE)
    world.snapshot(ROW.start, ROW.end, "row")
    assert world.snapshots()[0].source == FROM_FILES


ARGS = ["--server", "localhost", "--port", "20400"]


def test_cli(world: Iwb, mock_client: MockClient, folder: Path, tmp_path: Path):
    # a site with negative coordinates
    offset = Vec3(-10, 0, -20)
    corners = [str(n) for n in (*(START + offset), *(END + offset))]
    mock_client.setblock(START + offset, Item.GOLD_BLOCK)

    result = runner.invoke(cli, ["snapshot", *corners, "--name", "gold", *ARGS])
    assert result.exit_code == 0, (result.output, result.exception)
    result = runner.invoke(cli, ["snapshot", *corners, "--name", "gold", *ARGS])
    assert result.exit_code == 1  # it exists
    result = runner.invoke(cli, ["snapshot", *corners[:5], *ARGS])
    assert result.exit_code == 1  # not two corners

    result = runner.invoke(cli, ["snapshots"])
    assert result.exit_code == 0, (result.output, result.exception)
    assert result.output.startswith("gold  20")
    assert "(-8, 3, -16) to (-4, 6, -12)" in result.output

    mock_client.setblock(START + offset, Item.TNT)
    result = runner.invoke(cli, ["undo", *ARGS])
    assert result.exit_code == 0, (result.output, result.exception)
    assert mock_client.getblock(START + offset) == Item.GOLD_BLOCK

    mock_client.setblock(START + offset, Item.TNT)
    result = runner.invoke(cli, ["undo", "gold", *ARGS])
    assert result.exit_code == 0, (result.output, result.exception)
    assert mock_client.getblock(START + offset) == Item.GOLD_BLOCK

    result = runner.invoke(cli, ["undo", "missing", *ARGS])
    assert result.exit_code == 1

    # --folder gives the world files
    server = tmp_path / "server"
    write_world(server / "world", {(-8, 3, -16): "minecraft:lever[powered=true]"})
    result = runner.invoke(
        cli, ["snapshot", *corners, "--name", "files", "--folder", str(server), *ARGS]
    )
    assert result.exit_code == 0, (result.output, result.exception)
    assert find("files").source == FROM_FILES
    palette = Schematic.load(find("files").path).palette
    assert "minecraft:lever[powered=true]" in [str(state) for state in palette]


def test_cli_lock(world: Iwb, mock_client: MockClient, folder: Path, tmp_path: Path):
    """snapshot and undo hold the lock file of --lock, or of $MCIWB_LOCK"""
    corners = [str(n) for n in (*START, *END)]
    lock, env_lock = tmp_path / "world.lock", tmp_path / "env.lock"

    with run_lock(lock):
        # the lock is held by another run, so the snapshot would wait
        args = ["snapshot", *corners, "--name", "locked", *ARGS]
        thread = threading.Thread(
            target=runner.invoke, args=(cli, [*args, "--lock", str(lock)])
        )
        thread.start()
        thread.join(0.3)
        assert thread.is_alive()
        assert snapshots() == []
    thread.join(10)
    assert [s.name for s in snapshots()] == ["locked"]

    result = runner.invoke(cli, ["undo", *ARGS], env={LOCK_ENV: str(env_lock)})
    assert result.exit_code == 0, (result.output, result.exception)
    assert env_lock.exists()
    # the lock is free again afterwards
    with run_lock(lock, wait=False), run_lock(env_lock, wait=False):
        pass


def test_cli_run_snapshot(
    world: Iwb, mock_client: MockClient, folder: Path, tmp_path: Path
):
    """mciwb run --snapshot saves the region before the script changes it"""
    mock_client.setblock(Vec3(-1, 2, -3), Item.GOLD_BLOCK)
    script = tmp_path / "build.py"
    script.write_text("world.set_block(Vec3(-1, 2, -3), Item.TNT)\n")
    args = ["run", "--snapshot", "-2", "0", "-4", "1", "3", "0", str(script), *ARGS]
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, (result.output, result.exception)
    assert mock_client.getblock(Vec3(-1, 2, -3)) == Item.TNT

    (info,) = snapshots()
    assert corners(info.volume) == (Vec3(-2, 0, -4), Vec3(1, 3, 0))
    assert info.source == FROM_RCON
    undo()
    assert mock_client.getblock(Vec3(-1, 2, -3)) == Item.GOLD_BLOCK

    # --folder gives --snapshot the world files
    server = tmp_path / "server"
    write_world(server / "world", {(-1, 2, -3): "minecraft:lever[powered=true]"})
    result = runner.invoke(cli, [*args, "--folder", str(server)])
    assert result.exit_code == 0, (result.output, result.exception)
    assert snapshots()[-1].source == FROM_FILES

    # a region that cannot be read stops the run before the script
    script.write_text("world.set_block(Vec3(0, 9, 0), Item.TNT)\n")
    args[2:8] = ["0", "0", "0", "40", "40", "40"]
    result = runner.invoke(cli, args)
    assert result.exit_code == 1
    assert mock_client.getblock(Vec3(0, 9, 0)) == Item.AIR
