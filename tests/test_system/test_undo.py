"""
Snapshot a small build on the test server, wreck it and undo: once reading
the blocks over RCON, and once from the server's world files
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from mciwb.blockgrid import grab_blocks
from mciwb.imports import Item, Vec3, Volume
from mciwb.server import MinecraftServer
from mciwb.threads import Client
from mciwb.undo import FROM_FILES, FROM_RCON, find, snapshot, undo
from tests.test_system.helpers import is_block

# a patch of the flat world that no other test uses (x 30..44, z 30..44),
# inside the chunks that the test server keeps loaded. LOW is in the ground
LOW, HIGH = Vec3(32, -61, 32), Vec3(40, -54, 40)
SITE = Volume.from_corners(LOW, HIGH)
FLOOR = LOW + Vec3(0, 1, 0)

STAIRS = "minecraft:oak_stairs[facing=east,half=top]"
LOG = "minecraft:oak_log[axis=x]"
DOOR = "minecraft:oak_door[facing=east,hinge=right,open=true,half={}]"
BED = "minecraft:red_bed[facing=east,part={}]"
TORCH = "minecraft:wall_torch[facing=south]"
LEVER = "minecraft:lever[face=wall,facing=north,powered=true]"
CHEST = FLOOR + Vec3(7, 0, 7)


@pytest.fixture()
def site(minecraft_client: Client) -> Iterator[None]:
    """A clear site: lime concrete at y -61 (grass would turn to dirt)"""

    def clear():
        minecraft_client.fill(FLOOR, HIGH, Item.AIR)
        minecraft_client.fill(LOW, Vec3(HIGH.x, LOW.y, HIGH.z), Item.GRASS_BLOCK)

    clear()
    minecraft_client.fill(LOW, Vec3(HIGH.x, LOW.y, HIGH.z), Item.LIME_CONCRETE)
    yield
    clear()


def build(client: Client, all_states: bool) -> None:
    """
    A stone brick wall with things on it whose block states matter. With
    *all_states*, a wall torch too, which reads back over RCON as a torch
    """
    client.fill(FLOOR, FLOOR + Vec3(6, 3, 0), Item.STONE_BRICKS)
    client.setblock(FLOOR + Vec3(1, 4, 0), STAIRS)
    client.setblock(FLOOR + Vec3(2, 4, 0), LOG)
    client.setblock(FLOOR + Vec3(3, 0, 2), DOOR.format("lower"))
    client.setblock(FLOOR + Vec3(3, 1, 2), DOOR.format("upper"))
    client.setblock(FLOOR + Vec3(1, 0, 4), BED.format("foot"))
    client.setblock(FLOOR + Vec3(2, 0, 4), BED.format("head"))
    if all_states:
        client.setblock(FLOOR + Vec3(4, 2, 1), TORCH)
    client.setblock(FLOOR + Vec3(5, 2, 6), Item.STONE_BRICKS)
    client.setblock(FLOOR + Vec3(5, 2, 5), LEVER)
    # in a corner that the wreck spares
    client.setblock(CHEST, 'minecraft:chest{Items:[{Slot:0b,id:"apple",count:3}]}')


def wreck(client: Client) -> None:
    """Replace the build with netherrack, and dig a hole in the ground"""
    client.fill(FLOOR, FLOOR + Vec3(6, 5, 6), Item.NETHERRACK)
    client.fill(LOW, LOW + Vec3(3, 0, 3), Item.AIR)


@pytest.mark.parametrize("source", [FROM_RCON, FROM_FILES])
def test_snapshot_undo(
    source: str,
    site: None,
    minecraft_container: MinecraftServer,
    minecraft_client: Client,
    tmp_path: Path,
):
    client = minecraft_client
    world_folder = minecraft_container.world if source == FROM_FILES else None
    build(client, all_states=source == FROM_FILES)
    before = grab_blocks(client, SITE)
    assert before.counts()["minecraft:stone_bricks"] == 29

    snapshot(SITE, "before", tmp_path, world_folder)
    assert find("before", tmp_path).source == source

    wreck(client)
    wrecked = grab_blocks(client, SITE)
    assert wrecked.counts()["minecraft:netherrack"] == 7 * 6 * 7
    assert wrecked[LOW] == "minecraft:air"

    volume = undo("before", tmp_path, world_folder)
    assert (volume.start, volume.end) == (LOW, HIGH)

    # every block is back, and the air and the ground
    after = grab_blocks(client, SITE)
    assert (after.to_names() == before.to_names()).all()
    # stairs, logs, doors and beds keep their states either way
    assert is_block(FLOOR + Vec3(1, 4, 0), STAIRS)
    assert is_block(FLOOR + Vec3(2, 4, 0), LOG)
    assert is_block(FLOOR + Vec3(3, 0, 2), DOOR.format("lower"))
    assert is_block(FLOOR + Vec3(3, 1, 2), DOOR.format("upper"))
    assert is_block(FLOOR + Vec3(1, 0, 4), BED.format("foot"))
    assert is_block(FLOOR + Vec3(2, 0, 4), BED.format("head"))
    # the chest was not wrecked, so it was not placed again: it is still full
    assert "apple" in client.data.get(block=CHEST)

    if source == FROM_FILES:
        # every other block state is back too
        assert is_block(FLOOR + Vec3(4, 2, 1), TORCH)
        assert is_block(FLOOR + Vec3(5, 2, 5), LEVER)
        # and a second undo finds nothing to do
        client.setblock(FLOOR + Vec3(0, 5, 0), Item.GOLD_BLOCK)
        undo("before", tmp_path, world_folder)
        assert is_block(FLOOR + Vec3(0, 5, 0), Item.AIR)
