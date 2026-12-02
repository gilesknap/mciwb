"""
System tests for mciwb.datapack: a pack installed in the test server's
world, loaded and seen to run there

The test server's folder is a bind mount whose files belong to the user
running the tests (see MinecraftServer._run), so the world's ``datapacks``
folder can be written from here and the server's log read.
"""

import re
from pathlib import Path

import pytest

from mciwb import datapack
from mciwb.imports import Iwb
from mciwb.server import MinecraftServer
from tests.test_system.helpers import wait_until

NAME = "mciwb_test"
OBJECTIVE = "mciwb_test"


@pytest.fixture()
def datapacks(minecraft_container: MinecraftServer) -> Path:
    folder = minecraft_container.world / "datapacks"
    assert folder.is_dir(), f"the test server's world has no {folder}"
    assert datapack.server_log(folder), "the test server's log is not found"
    return folder


def score(world: Iwb, holder: str) -> int | None:
    """the score of ``holder`` in the test's objective, None if it has none"""
    reply = world.cmd(f"scoreboard players get {holder} {OBJECTIVE}")
    found = re.search(rf"{re.escape(holder)} has (-?\d+) ", reply)
    return int(found.group(1)) if found else None


def small_pack() -> datapack.Pack:
    pack = datapack.Pack(NAME, description="a pack of the mciwb system tests")
    pack.objectives({OBJECTIVE: "dummy"})
    pack.function("hello", [f"scoreboard players set #hello {OBJECTIVE} 42"])
    pack.function("tick", [f"scoreboard players add #ticks {OBJECTIVE} 1"], tick=True)
    return pack


def test_install_and_uninstall(mciwb_world: Iwb, datapacks: Path):
    world = mciwb_world
    pack = small_pack()
    try:
        folder = datapack.install(world, pack, datapacks)

        assert folder == datapacks / NAME
        assert (folder / "pack.mcmeta").is_file()
        assert f"file/{NAME}" in datapack.enabled_packs(world)
        # the pack's own load function ran: the stamp of this build is there
        reply = world.cmd(f"data get storage {pack.storage} stamp")
        assert f'"{pack.stamp}"' in reply

        # a function does what its commands say
        assert score(world, "#hello") is None
        world.cmd(f"function {pack.id('hello')}")
        assert score(world, "#hello") == 42

        # the tick function runs by itself, every tick
        assert wait_until(lambda: score(world, "#ticks") is not None)
        first = score(world, "#ticks")
        assert first is not None
        assert wait_until(lambda: (score(world, "#ticks") or 0) >= first + 10)

        # a rebuilt pack takes the old one's place
        again = small_pack()
        again.stamp = pack.stamp + "b"
        again.functions["hello"] = [f"scoreboard players set #hello {OBJECTIVE} 43"]
        datapack.install(world, again, datapacks)
        world.cmd(f"function {pack.id('hello')}")
        assert score(world, "#hello") == 43
    finally:
        removed = datapack.uninstall(world, pack, datapacks)

    assert removed
    assert not (datapacks / NAME).exists()
    assert f"file/{NAME}" not in world.cmd("datapack list")
    # the objective went with its scores, and the stamp too
    assert score(world, "#hello") is None
    assert f'"{pack.stamp}' not in world.cmd(f"data get storage {pack.storage} stamp")
    assert datapack.uninstall(world, pack, datapacks) is False


def test_broken_pack_raises_from_the_log(mciwb_world: Iwb, datapacks: Path):
    """
    The game loads the rest of a pack with a bad function and says nothing
    over RCON: only install's reading of the server's log catches it
    """
    world = mciwb_world
    broken = datapack.Pack("mciwb_broken", description="broken on purpose")
    broken.function("ticker", ["notacommand 1"], tick=True)
    try:
        with pytest.raises(datapack.PackError) as error:
            datapack.install(world, broken, datapacks)
    finally:
        datapack.uninstall(world, broken, datapacks)

    said = str(error.value)
    assert "datapack mciwb_broken did not load whole" in said
    assert "Failed to load function mciwb_broken:ticker" in said
    assert "minecraft:tick" in said
    assert not (datapacks / "mciwb_broken").exists()
