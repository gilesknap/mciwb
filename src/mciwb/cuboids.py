"""
Cuboids: 3D arrays of :class:`~mciwb.item.Item`, read from the world and
placed in it one block at a time.

.. note::

    This module is **frozen**. It works and it is tested, but it is no
    longer being developed. A cuboid holds block types only, not block
    states, so stairs lose their facing. For new work use
    :class:`~mciwb.builders.Schematic`, which keeps block states and reads
    and writes ``.schem`` files, and :func:`mciwb.render.scan` to read a
    region quickly.

A cuboid (:data:`~mciwb.geometry.Cuboid`) is indexed ``cuboid[x][y][z]``.
:func:`~mciwb.cuboids.grab` reads one from the world,
:class:`~mciwb.cuboids.Blocks` places one, and
:func:`~mciwb.cuboids.save_items` and :func:`~mciwb.cuboids.load_items`
keep one in a JSON file.
"""

import json
import re
import typing
from pathlib import Path
from typing import Any

import numpy as np
from mcipc.rcon.je import Client

from mciwb.geometry import Anchor3, Cuboid, Items, Planes3d, Vec3, Volume
from mciwb.item import MINECRAFT_VERSION, Item
from mciwb.shapes import validate

__all__ = ["Blocks", "get_block", "grab", "load_items", "save_items"]

# loot spawn drops its items here: far enough below the bottom of any vanilla
# dimension (the overworld starts at y=-64) that the server discards them on
# the next tick instead of letting them pile up on the bedrock floor
_dump_y = -1000
_extract_item = re.compile(r".*minecraft\:(?:blocks\/)?(.+)$")
# blocks with no loot table (air, water, bedrock, ...) make loot fail with this
# message, which contains the English display name of the block
_no_loot_table = re.compile(r"^Block (.+) has no loot table$")
# display names that do not convert to the block id by the default rule
_display_name_ids = {"jigsaw_block": "jigsaw"}


def _block_id_from_display_name(display_name: str) -> str:
    block_id = display_name.lower().replace(" ", "_")
    return _display_name_ids.get(block_id, block_id)


def get_block(client: Client, pos: Vec3) -> Item:
    """
    Get the type of the block at a position, over RCON.

    This sends ``loot spawn <dump> mine <pos>``, which reports the loot
    table of the block: ``minecraft:blocks/<id>``. A block without a loot
    table, such as air, water or bedrock, is identified from the error
    message instead.

    Some blocks share the loot table of a related block: a wall torch reads
    back as a torch, and a wall sign as a sign.

    Args:
        client: The RCON client, from :func:`~mciwb.get_client`.
        pos: The position of the block.

    Returns:
        The type of the block.

    Raises:
        ValueError: If the position is not loaded, or the server reports a
            block that is not in :class:`~mciwb.item.Item`: one added after
            :data:`~mciwb.item.MINECRAFT_VERSION`.
    """

    # loot.spawn creates an item entity - drop it into the void below pos so
    # that it is discarded and does not need a separate loaded chunk
    dump = (pos.x, _dump_y, pos.z)

    output = client.loot.spawn(dump).mine(pos)  # type: ignore
    if match := _no_loot_table.search(output):
        name = _block_id_from_display_name(match.group(1))
    elif match := _extract_item.search(output):
        name = match.group(1)
    else:
        raise ValueError(f"unexpected response from loot spawn: {output}")
    if name == "empty":
        name = "air"

    try:
        return Item(name)
    except ValueError as e:
        raise ValueError(
            f"unknown block '{name}': Item is generated from Minecraft "
            f"{MINECRAFT_VERSION}, regenerate it with scripts/generate_items.py"
        ) from e


#: The key that marks an :class:`~mciwb.item.Item` in a saved JSON file.
ITEM_KEY = "__Item__"


def _to_json(items: Any) -> Any:
    """Recursively wrap each Item in a ``{"__Item__": id}`` object.

    This is done explicitly because ``Item`` is a ``str`` subclass, so the
    json module would otherwise write it as a bare string and never call a
    ``default`` hook.
    """
    if isinstance(items, list):
        return [_to_json(item) for item in items]
    return {ITEM_KEY: Item(items).value}


def _from_json(items: Any) -> Any:
    """Recursively convert loaded JSON back into Items.

    Accepts both ``{"__Item__": id}`` objects and bare identifier strings.
    """
    if isinstance(items, list):
        return [_from_json(item) for item in items]
    if isinstance(items, dict):
        return Item(items.get(ITEM_KEY))
    return Item(items)


def save_items(items: Items, filename: Path | str) -> None:
    """
    Save a cuboid, a profile (a 2D list) or a row (a list) of
    :class:`~mciwb.item.Item` to a JSON file.

    Args:
        items: The items to save.
        filename: The file to write.

    Raises:
        ValueError: If *items* is not a regular 1D, 2D or 3D array of
            items. The file is then not written.
    """

    if isinstance(items, np.ndarray):
        items = items.tolist()  # type: ignore

    if validate(items) == 0:
        raise ValueError("items is not a valid Row, Profile or Cuboid")

    # convert before opening the file, so that a bad item leaves it as it was
    converted = _to_json(items)
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(converted, file, separators=(",", ":"), indent=4)


def load_items(filename: Path | str, dimensions: int | None = None) -> Items:
    """
    Load the items that :func:`~mciwb.cuboids.save_items` saved.

    Args:
        filename: The file to read.
        dimensions: If given, the number of dimensions (1, 2 or 3) that the
            file must hold.

    Returns:
        The row, profile or cuboid of :class:`~mciwb.item.Item`.

    Raises:
        ValueError: If the file does not hold items, or holds a different
            number of dimensions from *dimensions*.
    """

    with open(filename, encoding="utf-8") as file:
        result = _from_json(json.load(file))
    valid_dims = validate(result)

    if valid_dims == 0:
        raise ValueError(f"file {filename} contains invalid JSON")

    if dimensions is not None and valid_dims != dimensions:
        raise ValueError(
            f"file {filename} contains {valid_dims} dimension Items "
            f"but {dimensions} dimensions was requested"
        )

    return result


def grab(client: Client, vol: Volume) -> Cuboid:
    """
    Read the blocks of a region of the world, one block at a time.

    Args:
        client: The RCON client, from :func:`~mciwb.get_client`.
        vol: The region to read.

    Returns:
        A cuboid of :class:`~mciwb.item.Item`, as nested lists. Block
        states such as the facing of stairs are not read: for those use
        :meth:`Schematic.from_world() <mciwb.builders.Schematic.from_world>`.

    Raises:
        ValueError: If a block can not be read (see :func:`get_block`).
    """
    cube: np.ndarray = np.ndarray(vol.size.i_tuple, dtype=Item)

    for idx, _ in np.ndenumerate(cube):
        cube[idx] = get_block(client, vol.start + Vec3(*idx))

    result = cube.tolist()
    return result  # type: ignore


# Vec3 components are typed as Number (float | int) so numpy's slice index
# typing rejects them; they are always ints in practice.
@typing.no_type_check
def shift(arr: np.ndarray, vec: Vec3, fill: Item = Item.AIR) -> np.ndarray:
    """
    Shift a 3D array of Item by *vec*. The cells that are shifted out are
    dropped, and the new space is filled with *fill*.
    """

    # this is the fastest approach in python, see 1d Benchmark at
    # https://stackoverflow.com/questions/30399534/shift-elements-in-a-numpy-array
    result: np.ndarray = np.array(np.full_like(arr, fill), dtype=Item)
    # the cells that stay in the array: where they come from and go to
    source, target = [], []
    for distance in (vec.x, vec.y, vec.z):
        if distance > 0:
            source.append(slice(None, -distance))
            target.append(slice(distance, None))
        elif distance < 0:
            source.append(slice(-distance, None))
            target.append(slice(None, distance))
        else:
            source.append(slice(None))
            target.append(slice(None))
    result[tuple(target)] = arr[tuple(source)]

    return result


class Blocks:
    """
    A cuboid of blocks placed in the world, which can then be moved and
    rotated.

    Air in the cuboid is not placed: the blocks already in the world show
    through it. Each other block is placed with one ``setblock`` command.

    Args:
        client: The RCON client, from :func:`~mciwb.get_client`.
        position: Where to put the blocks.
        cube: The blocks: a 3D array of :class:`~mciwb.item.Item`, indexed
            ``cube[x][y][z]``.
        anchor: Which point of the cuboid goes at *position*.
        render: False to make the object without placing its blocks.

    Raises:
        ValueError: If *cube* is not a regular 3D array.

    Example::

        from mciwb.imports import Blocks, Item, Planes3d, Vec3, get_client

        S, G = Item.STONE, Item.GLASS
        cube = [[[S, G], [S, G]], [[S, S], [S, S]]]
        blocks = Blocks(get_client(), Vec3(0, 64, 0), cube)
        blocks.move(Vec3(5, 0, 0))
        blocks.rotate(Planes3d.XZ)
    """

    def __init__(
        self,
        client: Client,
        position: Vec3,
        cube: Items | np.ndarray,
        anchor: Anchor3 = Anchor3.BOTTOM_NW,
        render: bool = True,
    ) -> None:
        self._client = client
        self.anchor = anchor
        self.position = position

        if isinstance(cube, np.ndarray):
            # the caller's own array: changes to it show in this object
            self.ncube = cube
        else:
            self.ncube = np.array(cube, dtype=Item)

        self._create()

        if render:
            self._render()

    def _create(self) -> None:
        if self.ncube.ndim != 3:
            raise ValueError("invalid cube specification")

        self.volume = Volume.from_anchor(
            self.position, Vec3(*self.ncube.shape), self.anchor
        )
        self._solid: Any = self.ncube != Item.AIR

    @classmethod
    def from_volume(cls, client: Client, volume: Volume) -> "Blocks":
        """
        Make a Blocks object from the blocks that are in a region of the
        world.

        Args:
            client: The RCON client, from :func:`~mciwb.get_client`.
            volume: The region to read.

        Returns:
            The Blocks object. Its anchor is the bottom north west corner,
            at the ``position`` of *volume*.
        """
        cuboid = grab(client, volume)
        return cls(client, volume.position, cuboid)

    def _render(self) -> None:
        """Place the blocks in the world."""
        for idx, block in np.ndenumerate(self.ncube):
            if self._solid[idx]:
                self._client.setblock(self.volume.start + Vec3(*idx), block)

    def _unrender(self, vector: Vec3, old_start: Vec3) -> None:
        """Clear the blocks that the previous move left uncovered."""
        moved = shift(self.ncube, vector * 1)

        mask: Any = (moved == Item.AIR) & (self.ncube != Item.AIR)

        for idx, _block in np.ndenumerate(self.ncube):
            if mask[idx]:
                self._client.setblock(old_start + Vec3(*idx), Item.AIR.value)

    def rotate(self, plane: Planes3d, steps: int = 1, clear=True) -> None:
        """
        Turn the blocks by quarter turns, and place them again.

        Args:
            plane: The plane to turn them in.
            steps: The number of quarter turns.
            clear: Fill the region that the blocks were in with air first.
        """
        self.ncube = np.rot90(self.ncube, k=steps, axes=plane.value)

        if clear:  # TODO implement unrender for rotated blocks (challenging?)
            self.volume.fill(self._client)

        self._solid = self.ncube != Item.AIR
        self.volume = Volume.from_anchor(
            self.volume.position, Vec3(*self.ncube.shape), self.anchor
        )

        self._render()

    def move(self, vector: Vec3, clear: bool = True) -> None:
        """
        Move the blocks, and place them again.

        Args:
            vector: How far to move them along x, y and z.
            clear: Set the blocks that are left behind to air.
        """
        old_start = self.volume.start
        self.volume = Volume.from_anchor(
            self.volume.position + vector, Vec3(*self.ncube.shape), self.anchor
        )

        self._render()

        if clear:
            self._unrender(vector, old_start)

    def move_to(self, position: Vec3, clear: bool = True) -> None:
        """
        Move the blocks to a new position, and place them again.

        Args:
            position: The new position of the anchor point.
            clear: Fill the region that the blocks were in with air
                first.
        """
        if clear:
            self.volume.fill(self._client)

        self.volume = Volume.from_anchor(position, Vec3(*self.ncube.shape), self.anchor)

        self._render()

    def to_cuboid(self) -> Cuboid:
        """
        Returns:
            The blocks, as nested lists indexed ``[x][y][z]``.
        """
        return self.ncube.tolist()  # type: ignore

    def save_blocks(self, file: Path) -> None:
        """
        Save the blocks to a JSON file, with :func:`save_items`.

        Args:
            file: The file to write.
        """
        save_items(self.ncube, file)

    def load_blocks(self, file: Path) -> None:
        """
        Replace the blocks with those in a JSON file, and place them where
        the blocks are now. The blocks that were there before are not
        cleared.

        Args:
            file: The file to read, as saved by :func:`save_items`.

        Raises:
            ValueError: If the file does not hold a cuboid.
        """
        cube = load_items(file)
        self.ncube = np.array(cube, dtype=Item)
        # where the blocks are now, which is not where they were made if
        # they have been moved
        self.position = self.volume.position
        self._create()
        self._render()
