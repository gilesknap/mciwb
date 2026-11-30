"""
Unit tests for mciwb.fake: the fake RCON client and its world of blocks
"""

import threading
from pathlib import Path

import pytest
from mcipc.rcon.enumerations import FillMode

from mciwb import datapack
from mciwb.builders import BuildError, Placer
from mciwb.fake import (
    AIR,
    FORCELOAD_LIMIT,
    NOT_LOADED,
    FakeClient,
    FakeWorld,
    offline,
)
from mciwb.imports import Item, Iwb, Vec3, get_client
from mciwb.threads import thread_local
from tests.mockclient import MockClient

STONE = "minecraft:stone"
GLASS = "minecraft:glass"
WATER = "minecraft:water"


def loaded_client(**kwargs) -> FakeClient:
    return FakeClient(FakeWorld((0, 0, 0), (15, 15, 15)), **kwargs)


def count(world: FakeWorld, block: str) -> int:
    return sum(1 for line in world.dump() if line.endswith(f" {block}"))


def test_world_setblock():
    world = FakeWorld((-4, 60, -4), (3, 67, 3))
    assert world.shape == (8, 8, 8)
    world.setblock((-4, 60, -4), "oak_stairs[facing=east]")
    assert world.at((-4, 60, -4)) == "oak_stairs[facing=east]"
    assert world.name_at((-4, 60, -4)) == "minecraft:oak_stairs"
    # nothing set reads as air, and outside the box there is nothing
    assert world.at((0, 60, 0)) == ""
    assert world.name_at((0, 60, 0)) == AIR
    world.setblock((4, 60, 0), STONE)
    assert world.at((4, 60, 0)) == ""
    assert world.dump() == ["-4 60 -4 oak_stairs[facing=east]"]


def test_world_fill_modes():
    world = FakeWorld((0, 0, 0), (7, 7, 7))
    world.fill((0, 0, 0), (4, 4, 4), STONE)
    assert count(world, STONE) == 125

    # keep: only the cells that are air or unset
    world.setblock((6, 0, 0), AIR)
    world.fill((0, 0, 0), (7, 0, 0), GLASS, "keep")
    assert [world.name_at((x, 0, 0)) for x in (4, 5, 6, 7)] == [STONE, GLASS] + [
        GLASS
    ] * 2

    # outline: the faces only; hollow: air inside too
    world.fill((0, 0, 0), (4, 4, 4), GLASS, FillMode.OUTLINE)
    assert world.at((0, 2, 2)) == GLASS and world.at((2, 2, 2)) == STONE
    world.fill((0, 0, 0), (4, 4, 4), WATER, "hollow")
    assert world.at((0, 2, 2)) == WATER and world.at((2, 2, 2)) == AIR
    assert count(world, AIR) == 27
    # a box too thin to have an inside is all outline
    world.fill((0, 6, 0), (7, 7, 7), STONE, "hollow")
    assert count(world, STONE) == 128

    # replace and destroy set every cell
    world.fill((0, 0, 0), (7, 7, 7), GLASS, "destroy")
    assert count(world, GLASS) == 512
    with pytest.raises(ValueError):
        world.fill((0, 0, 0), (1, 1, 1), STONE, "sideways")

    # the part of a box outside the world is ignored
    world.fill((6, 6, 6), (20, 20, 20), STONE)
    assert count(world, STONE) == 8
    world.fill((20, 20, 20), (30, 30, 30), WATER)
    assert count(world, WATER) == 0


def test_world_fill_filter():
    world = FakeWorld((0, 0, 0), (3, 0, 0))
    world.setblock((0, 0, 0), "water[level=3]")
    world.setblock((1, 0, 0), STONE)
    world.setblock((2, 0, 0), "minecraft:tube_coral_block")
    # a block filter goes by name, whatever the states
    world.fill((0, 0, 0), (3, 0, 0), GLASS, "replace", WATER)
    assert [world.at((x, 0, 0)) for x in range(4)] == [
        GLASS,
        STONE,
        "minecraft:tube_coral_block",
        "",
    ]
    # a tag filter; an unset cell is air, which is replaceable
    world.fill((0, 0, 0), (3, 0, 0), STONE, filter="#minecraft:coral_blocks")
    world.fill((0, 0, 0), (3, 0, 0), WATER, filter="#minecraft:replaceable")
    assert [world.at((x, 0, 0)) for x in range(4)] == [GLASS, STONE, STONE, WATER]
    with pytest.raises(ValueError, match="does not know the tag #minecraft:logs"):
        world.fill((0, 0, 0), (3, 0, 0), STONE, filter="#minecraft:logs")


def test_world_grid():
    world = FakeWorld((10, 60, 10), (13, 63, 13))
    world.setblock((11, 61, 12), "oak_stairs[facing=east]")
    grid = world.grid()
    assert grid.origin == Vec3(10, 60, 10)
    assert grid[Vec3(11, 61, 12)] == "minecraft:oak_stairs"
    assert grid[Vec3(10, 60, 10)] == AIR
    part = world.grid((11, 61, 12), (12, 62, 13))
    assert part.origin == Vec3(11, 61, 12)
    assert part[Vec3(11, 61, 12)] == "minecraft:oak_stairs"


def test_client_block_commands():
    fake = loaded_client(everything_loaded=True)
    assert fake.setblock(Vec3(1, 2, 3), STONE) == "Changed the block at 1, 2, 3"
    assert fake.run("setblock 2 2 3 glass[a=b]") == "Changed the block at 2, 2, 3"
    assert fake.fill((0, 5, 0), (3, 5, 3), WATER) == "Successfully filled 1 block(s)"
    fake.fill((0, 5, 0), (3, 5, 3), GLASS, FillMode.KEEP)
    fake.fill((0, 5, 0), (3, 5, 3), STONE, mode="replace", filter=WATER)
    assert fake.run("fill", "0 6 0 3 6 3", STONE, "hollow").startswith("Successfully")
    fake.run(f"fill 0 6 0 3 6 3 {GLASS} replace {STONE}")
    assert fake.commands == [
        f"setblock 1 2 3 {STONE}",
        "setblock 2 2 3 glass[a=b]",
        f"fill 0 5 0 3 5 3 {WATER}",
        f"fill 0 5 0 3 5 3 {GLASS} keep",
        f"fill 0 5 0 3 5 3 {STONE} replace {WATER}",
        f"fill 0 6 0 3 6 3 {STONE} hollow",
        f"fill 0 6 0 3 6 3 {GLASS} replace {STONE}",
    ]
    assert len(fake.replies) == len(fake.commands)
    assert fake.world.at((2, 2, 3)) == "glass[a=b]"
    assert fake.world.at((1, 5, 1)) == STONE
    assert fake.world.at((1, 6, 1)) == GLASS

    assert fake.run(f"execute if block 1 2 3 {STONE}") == "Test passed"
    assert fake.run("execute if block 2 2 3 glass") == "Test passed"
    assert fake.run(f"execute if block 9 9 9 {STONE}") == "Test failed"
    # a command the fake does not know is recorded, with an empty reply
    assert fake.run("say hello") == ""
    assert fake.commands[-1] == "say hello" and fake.replies[-1] == ""


def test_client_forceload():
    fake = loaded_client()
    none = "No force loaded chunks were found in minecraft:overworld"
    assert fake.run("forceload query") == none
    # nothing is loaded until it is forceloaded
    assert fake.setblock((1, 2, 3), STONE) == NOT_LOADED
    assert fake.fill((0, 0, 0), (1, 1, 1), STONE) == NOT_LOADED
    assert fake.run(f"execute if block 1 2 3 {STONE}") == NOT_LOADED
    assert fake.world.dump() == []

    # at most 256 chunks a command: 17 x 16 is refused, 16 x 16 taken
    assert FORCELOAD_LIMIT == 256
    refused = fake.run("forceload add 0 0 271 255")
    assert (
        refused == "Too many chunks in the specified area (maximum 256, specified 272)"
    )
    assert not fake.forceloaded
    marked = "Marked 256 chunks in minecraft:overworld to be force loaded"
    assert fake.run("forceload add 0 0 255 255") == marked
    fake.run("forceload remove all")

    assert fake.run("forceload add 0 0").startswith("Marked 1 chunks")
    assert fake.run("forceload query") == (
        "A force loaded chunk was found in minecraft:overworld at: [0, 0]"
    )
    assert fake.loaded((15, 0, 15)) and not fake.loaded((16, 0, 0))
    assert fake.setblock((1, 2, 3), STONE).startswith("Changed")
    # a box must have every chunk loaded
    assert not fake.loaded((0, 0, 0), (16, 0, 0))
    assert fake.run("forceload add -1 -1 16 0").startswith("Marked 6 chunks")
    assert fake.run("forceload query") == (
        "6 force loaded chunks were found in minecraft:overworld at: "
        "[-1, -1], [-1, 0], [0, -1], [0, 0], [1, -1], [1, 0]"
    )
    assert fake.run("forceload remove 16 0").startswith("Unmarked 1 chunks")
    assert len(fake.forceloaded) == 5
    assert fake.run("forceload remove all").startswith("Unmarked all")
    assert fake.run("forceload query") == none
    assert fake.run("forceload add 0") == ""


def test_client_fillbiome():
    fake = loaded_client()
    assert fake.run("fillbiome 0 0 0 3 3 3 minecraft:warm_ocean") == NOT_LOADED
    fake.run("forceload add 0 0 63 63")
    reply = fake.run("fillbiome 0 0 0 31 31 31 minecraft:warm_ocean")
    assert reply.startswith("512 biome entries set")
    assert fake.biomes == [((0, 0, 0), (31, 31, 31), "minecraft:warm_ocean")]
    assert "Too many blocks" in fake.run("fillbiome 0 0 0 32 31 31 minecraft:plains")
    assert len(fake.biomes) == 1


def test_client_answers():
    fake = loaded_client(players=("Alex", "Steve"), seed=-42)
    assert fake.run("list") == "There are 2 of a max of 20 players online: Alex, Steve"
    assert fake.run("seed") == "Seed: [-42]"
    assert loaded_client().run("seed") == "Seed: [0]"
    assert fake.run("time query gametime") == "The game time is 0 tick(s)"
    assert fake.run("tick sprint 20") == "Sprinting 20 ticks"
    assert fake.run("time", "query", "gametime") == "The game time is 20 tick(s)"
    assert fake.run("tick query") == "The game is running normally"
    assert fake.run("gamerule spawn_mobs false") == (
        "Game rule spawn_mobs is now set to: false"
    )
    assert fake.run("data get storage a:b c") == "Found no elements matching c"
    assert fake.run("data modify storage a:b c set value 7") == "Modified storage a:b"
    assert fake.run("data get storage a:b c") == (
        "Storage a:b has the following contents: 7"
    )
    # run_raw and cmd are run by other names
    assert fake.run_raw("seed") == fake.cmd("seed") == "Seed: [-42]"
    assert fake.commands[-2:] == ["seed", "seed"]
    fake.connect()
    assert (fake.host, fake.port, fake.passwd) == ("fake", 0, "")


def test_reload_runs_the_load_tags(tmp_path: Path):
    fake = loaded_client(everything_loaded=True, datapacks_dir=tmp_path)
    for name in ("b_pack", "a_pack"):
        pack = datapack.Pack(name, stamp=f"stamp of {name}")
        pack.function("build", [f"# {name}", "setblock 1 1 1 stone"], load=True)
        pack.function("shared", [f"setblock 2 2 2 {name}"], load=True)
        pack.function("tick", ["setblock 3 3 3 stone"], tick=True)
        pack.function("idle", ["setblock 4 4 4 stone"])
        pack.write(tmp_path)

    assert fake.run("reload") == "Reloading!"

    # each pack's own load function, then its load functions in order
    assert fake.storage == {
        ("a_pack:pack", "stamp"): '"stamp of a_pack"',
        ("b_pack:pack", "stamp"): '"stamp of b_pack"',
    }
    assert fake.world.at((1, 1, 1)) == "stone"
    # the packs load in the order of their names
    assert fake.world.at((2, 2, 2)) == "b_pack"
    # nothing ticks, and a function that no tag names does not run
    assert fake.world.at((3, 3, 3)) == "" and fake.world.at((4, 4, 4)) == ""
    # what the functions ran is not recorded as commands
    assert fake.commands == ["reload"]

    # with no datapacks folder, reload loads nothing
    assert loaded_client().run("reload") == "Reloading!"


def test_offline_restores_the_client(mock_client: MockClient):
    fake = loaded_client()
    with offline(fake) as client:
        assert client is fake
        assert get_client() is fake
    assert get_client() is mock_client

    with pytest.raises(RuntimeError, match="in the block"), offline(fake):
        raise RuntimeError("in the block")
    assert get_client() is mock_client


def test_offline_with_no_client_before():
    seen: list[object] = []

    def work():
        fake = loaded_client()
        with offline(fake):
            seen.append(get_client())
        seen.append(hasattr(thread_local, "client"))

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    assert isinstance(seen[0], FakeClient) and seen[1] is False


def test_placer_and_iwb_work_offline(mock_client: MockClient):
    fake = loaded_client(everything_loaded=True)
    world = Iwb.__new__(Iwb)  # (an Iwb that has not connected to a server)
    with offline(fake):
        placer = Placer()
        placer.setblock(Vec3(1, 2, 3), "oak_stairs[half=top]")
        placer.fill(Vec3(0, 0, 0), Vec3(3, 0, 3), Item.STONE)
        assert world.cmd("seed") == "Seed: [0]"
        assert world.cmd("tick sprint 5", expect=r"Sprinting \d+ ticks") == (
            "Sprinting 5 ticks"
        )
        assert world.set_block(Vec3(5, 5, 5), Item.GLASS)
    assert fake.commands == [
        "setblock 1 2 3 minecraft:oak_stairs[half=top]",
        "fill 0 0 0 3 0 3 minecraft:stone",
        "seed",
        "tick sprint 5",
        "setblock 5 5 5 minecraft:glass[]",
    ]
    assert fake.world.name_at((2, 0, 2)) == STONE
    assert fake.world.name_at((5, 5, 5)) == GLASS
    assert placer.volume.start == Vec3(0, 0, 0)

    # the Placer sees a refusal as the server gives it
    with offline(loaded_client()), pytest.raises(BuildError, match="not loaded"):
        Placer().setblock(Vec3(1, 2, 3), Item.STONE)
