"""Tests for mciwb.cuboids: Blocks, get_block and the JSON files of items."""

import json
from pathlib import Path
from typing import cast
from unittest import TestCase

import numpy as np
import pytest
from mcipc.rcon import Client

from mciwb.cuboids import Blocks, get_block, load_items, save_items
from mciwb.geometry import Cuboid, Planes3d, Profile, Row, Vec3
from mciwb.item import Item
from tests.mockclient import MockClient

cubes_dir = Path(__file__).parent / "cubes"


class TestRotation(TestCase):
    """Test the rotate() function."""

    @pytest.fixture(autouse=True)
    def _use_mock_client(self, mock_client: MockClient):
        self.client = mock_client

    def setUp(self):
        self.cube = load_items(cubes_dir / "RGB.cube")
        self.start = Vec3(0, 0, 0)

    def test_xy(self):
        world_cube = Blocks(cast(Client, self.client), self.start, self.cube)
        for rot in range(1, 4):
            world_cube.rotate(Planes3d.XY)
            rotated = load_items(cubes_dir / f"RGBrotateXY{rot}.cube")

            self.assertTrue(self.client.compare(self.start, rotated))

        # 4th rotation returns to original state
        world_cube.rotate(Planes3d.XY)
        self.assertTrue(self.client.compare(self.start, self.cube))

    def test_xz(self):
        world_cube = Blocks(cast(Client, self.client), self.start, self.cube)
        world_cube.rotate(Planes3d.XZ)
        rotated = load_items(cubes_dir / "RGBrotateXZ1.cube")

        self.assertTrue(self.client.compare(self.start, rotated))

    def test_yz(self):
        world_cube = Blocks(cast(Client, self.client), self.start, self.cube)
        world_cube.rotate(Planes3d.YZ)
        rotated = load_items(cubes_dir / "RGBrotateYZ1.cube")

        self.assertTrue(self.client.compare(self.start, rotated))


def test_get_block_modern(mock_client: MockClient):
    client = mock_client
    pos = Vec3(1, 2, 3)
    client.setblock(pos, Item.DEEPSLATE)
    assert get_block(client, pos) is Item.DEEPSLATE  # type: ignore


class _LootClient:
    """Return a canned response to ``loot spawn ... mine ...``."""

    def __init__(self, response: str):
        self.response = response

    @property
    def loot(self):
        response = self.response

        class Spawn:
            def spawn(self, dump):
                assert dump[1] < -128  # below the void kill level

                class Mine:
                    def mine(self, pos):
                        return response

                return Mine()

        return Spawn()


@pytest.mark.parametrize(
    "response, expected",
    [
        # real responses from a Minecraft 26.3 server
        (
            "Dropped 1 [Dirt] from loot table minecraft:blocks/grass_block",
            Item.GRASS_BLOCK,
        ),
        ("Dropped 0 items from loot table minecraft:blocks/glass", Item.GLASS),
        ("Dropped 0 items from loot table minecraft:empty", Item.AIR),
        ("Block Air has no loot table", Item.AIR),
        ("Block Cave Air has no loot table", Item.CAVE_AIR),
        ("Block Water has no loot table", Item.WATER),
        ("Block Bedrock has no loot table", Item.BEDROCK),
        ("Block Jigsaw Block has no loot table", Item.JIGSAW),
    ],
)
def test_get_block_responses(response, expected):
    client = _LootClient(response)
    assert get_block(client, Vec3(0, 0, 0)) is expected  # type: ignore


def test_get_block_not_loaded():
    client = _LootClient("That position is not loaded")
    with pytest.raises(ValueError, match="unexpected response"):
        get_block(client, Vec3(0, 0, 0))  # type: ignore


def test_save_load_round_trip(tmp_path):
    row = [Item.DEEPSLATE, Item.AIR, Item.CHERRY_PLANKS]
    path = tmp_path / "row.json"
    save_items(row, path)
    assert json.loads(path.read_text())[0] == {"__Item__": "minecraft:deepslate"}
    loaded = load_items(path, 1)
    assert loaded == row
    assert all(isinstance(item, Item) for item in loaded)  # type: ignore


def test_load_bare_strings(tmp_path):
    path = tmp_path / "row.json"
    path.write_text('["minecraft:stone", "air"]')
    assert load_items(path, 1) == [Item.STONE, Item.AIR]


ROW: Row = [Item.OAK_PLANKS, Item.AIR, Item.TORCH]
PROFILE: Profile = [
    [Item.GLASS, Item.AIR],
    [Item.OBSIDIAN, Item.GLASS],
    [Item.AIR, Item.AIR],
]
CUBOID: Cuboid = [
    [[Item.MOSS_BLOCK, Item.AIR], [Item.MUD, Item.CLAY]],
    [[Item.AIR, Item.CALCITE], [Item.TUFF, Item.MUD]],
]


@pytest.mark.parametrize(
    "items, dimensions",
    [(ROW, 1), (PROFILE, 2), (CUBOID, 3)],
    ids=["row", "profile", "cuboid"],
)
def test_items_survive_a_save_and_load(tmp_path, items, dimensions):
    path = tmp_path / "items.json"

    save_items(items, path)

    assert load_items(path, dimensions=dimensions) == items
    # the number of dimensions is optional
    assert load_items(path) == items


def test_load_items_checks_the_dimensions(tmp_path):
    path = tmp_path / "cuboid.json"
    save_items(CUBOID, path)

    with pytest.raises(ValueError, match="contains 3 dimension Items but 2 dimensions"):
        load_items(path, dimensions=2)
    # 0 is a request too, not "no check"
    with pytest.raises(ValueError, match="but 0 dimensions was requested"):
        load_items(path, dimensions=0)

    assert load_items(path) == CUBOID


def test_blocks_keeps_a_numpy_cube_and_converts_lists(mock_client: MockClient):
    client = cast(Client, mock_client)
    array = np.array(CUBOID, dtype=object)

    assert Blocks(client, Vec3(0, 0, 0), array, render=False).ncube is array

    from_lists = Blocks(client, Vec3(0, 0, 0), CUBOID, render=False).ncube
    assert from_lists.shape == (2, 2, 2)
    assert from_lists.dtype == object
    assert from_lists[1][0][1] is Item.CALCITE

    with pytest.raises(ValueError, match="invalid cube specification"):
        Blocks(client, Vec3(0, 0, 0), PROFILE, render=False)


def stone_at(client: MockClient, start: Vec3, size: Vec3) -> set[tuple[int, ...]]:
    """the offsets from start, within size, of the blocks that are stone"""
    return {
        idx
        for idx in np.ndindex(*size.i_tuple)
        if client.getblock(start + Vec3(*idx)) == Item.STONE
    }


def test_move_to_keeps_the_blocks_where_old_and_new_overlap(mock_client: MockClient):
    row: Cuboid = [[[Item.STONE]], [[Item.STONE]]]
    blocks = Blocks(cast(Client, mock_client), Vec3(0, 0, 0), row)

    blocks.move_to(Vec3(1, 0, 0))

    assert stone_at(mock_client, Vec3(0, 0, 0), Vec3(4, 1, 1)) == {(1, 0, 0), (2, 0, 0)}


def test_move_along_two_axes_clears_all_that_is_left_behind(mock_client: MockClient):
    square = np.full((2, 2, 1), Item.STONE, dtype=object)
    blocks = Blocks(cast(Client, mock_client), Vec3(5, 5, 5), square)

    blocks.move(Vec3(1, 1, 0))

    assert stone_at(mock_client, Vec3(5, 5, 5), Vec3(3, 3, 1)) == {
        (1, 1, 0),
        (2, 1, 0),
        (1, 2, 0),
        (2, 2, 0),
    }


def test_load_blocks_places_them_where_the_blocks_have_moved_to(
    mock_client: MockClient, tmp_path
):
    path = tmp_path / "cube.json"
    save_items([[[Item.STONE]]], path)
    blocks = Blocks(cast(Client, mock_client), Vec3(0, 0, 0), [[[Item.GLASS]]])
    blocks.move(Vec3(3, 0, 0))

    blocks.load_blocks(path)

    assert stone_at(mock_client, Vec3(0, 0, 0), Vec3(5, 1, 1)) == {(3, 0, 0)}
    assert blocks.volume.start == Vec3(3, 0, 0)


def test_save_items_keeps_the_file_when_an_item_is_bad(tmp_path):
    path = tmp_path / "row.json"
    save_items(ROW, path)

    with pytest.raises(ValueError, match="not a valid Item"):
        save_items([Item.STONE, "not_a_block"], path)  # type: ignore

    assert load_items(path) == ROW


def test_load_items_rejects_an_object_that_is_not_an_item(tmp_path):
    path = tmp_path / "row.json"
    path.write_text("[{}]")

    with pytest.raises(ValueError, match="not a valid Item"):
        load_items(path)
