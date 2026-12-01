"""
Schematics: boxes of blocks to copy, turn, paste, save and load.

A :class:`~mciwb.builders.Schematic` holds a box of block states in memory,
indexed ``blocks[x][y][z]`` from its bottom north west corner, like the
cuboids of :class:`~mciwb.item.Item` that ``grab`` returns and
:class:`~mciwb.cuboids.Blocks` renders. It can be read from the world, pasted into
it, converted to and from those cuboids, rotated and mirrored, and loaded
from and saved to files. Unlike a cuboid of :class:`~mciwb.item.Item`, it keeps
block states, so stairs, slabs, doors and logs still face the right way
after a copy or a turn.

The files are Sponge schematics (``.schem``): the format that WorldEdit,
Litematica and most other Minecraft tools exchange structures in. The
specification of the format is at
https://github.com/SpongePowered/Schematic-Specification. Files are written
in version 3, and versions 2 and 3 can be read. They are NBT files, read
and written with :mod:`mciwb.builders.nbtfile`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from mciwb.builders.blockstate import BlockState
from mciwb.builders.nbtfile import (
    ByteArray,
    Int,
    IntArray,
    Short,
    TagList,
    load_nbt,
    save_nbt,
)
from mciwb.builders.placer import Placer
from mciwb.cuboids import get_block
from mciwb.geometry import Vec3, Volume
from mciwb.logging import log
from mciwb.threads import get_client

__all__ = ["DATA_VERSION", "Schematic"]

DATA_VERSION = 5023
"""The data version of Minecraft 26.3, written in saved schematics"""

AIR = BlockState("minecraft:air")
ORIGIN = Vec3(0, 0, 0)

# the block state properties that from_world reads back for some families
# of blocks, with their possible values (most common first)
_STAIRS = [
    ("facing", ["north", "south", "east", "west"]),
    ("half", ["bottom", "top"]),
    ("shape", ["straight", "outer_left", "outer_right", "inner_left", "inner_right"]),
]
_SLAB = [("type", ["bottom", "top", "double"])]
_AXIS = [("axis", ["y", "x", "z"])]
# without its half a door cannot be put back: two lower halves break each
# other, and so do the two parts of a bed
_BED = [("part", ["foot", "head"]), ("facing", ["north", "south", "east", "west"])]
# plants that are two blocks high: like a door, each has a lower and an upper
# half, and two lower halves break each other
_HALF = [("half", ["lower", "upper"])]
_TALL_PLANTS = {
    "large_fern",
    "lilac",
    "peony",
    "pitcher_plant",
    "rose_bush",
    "small_dripleaf",
    "sunflower",
    "tall_grass",
    "tall_seagrass",
}
_DOOR = [
    ("half", ["lower", "upper"]),
    ("facing", ["north", "south", "east", "west"]),
    ("hinge", ["left", "right"]),
    ("open", ["false", "true"]),
]
_AXIS_SUFFIXES = ("_log", "_wood", "_stem", "_hyphae", "_pillar", "_chain")
_AXIS_BLOCKS = {
    "bamboo_block",
    "basalt",
    "bone_block",
    "creaking_heart",
    "deepslate",
    "hay_block",
    "infested_deepslate",
    "muddy_mangrove_roots",
    "ochre_froglight",
    "pearlescent_froglight",
    "polished_basalt",
    "stripped_bamboo_block",
    "verdant_froglight",
}


def _probed_properties(name: str) -> list[tuple[str, list[str]]]:
    short = name.removeprefix("minecraft:")
    if short.endswith("_stairs"):
        return _STAIRS
    if short.endswith("_slab"):
        return _SLAB
    if short.endswith("_door"):
        return _DOOR
    if short.endswith("_bed"):
        return _BED
    if short in _TALL_PLANTS:
        return _HALF
    if short.endswith(_AXIS_SUFFIXES) or short in _AXIS_BLOCKS:
        return _AXIS
    return []


def _read_varints(data: bytes, count: int) -> list[int]:
    values: list[int] = []
    value = shift = 0
    for byte in data:
        value |= (byte & 0x7F) << shift
        if byte & 0x80:
            shift += 7
        else:
            values.append(value)
            value = shift = 0
    if len(values) != count:
        raise ValueError(f"schematic has {len(values)} blocks, expected {count}")
    return values


def _write_varints(values: list[int]) -> bytes:
    data = bytearray()
    for value in values:
        while value >= 0x80:
            data.append(value & 0x7F | 0x80)
            value >>= 7
        data.append(value)
    return bytes(data)


def _unsigned_short(value: int) -> int:
    return value & 0xFFFF


def _signed_short(value: int) -> Short:
    if not 0 < value <= 0xFFFF:
        raise ValueError(f"schematic dimension {value} is out of range")
    return Short(value - 0x10000 if value >= 0x8000 else value)


def _entity_from_v2(entity: dict[str, Any]) -> dict[str, Any]:
    """
    A version 2 block entity in the layout of version 3: the data that
    version 2 keeps beside ``Pos`` and ``Id`` goes into ``Data``
    """
    result = {key: entity[key] for key in ("Pos", "Id") if key in entity}
    data = {key: value for key, value in entity.items() if key not in result}
    if data:
        result["Data"] = data
    return result


class Schematic:
    """
    A box of blocks with their block states.

    Make one with :meth:`~mciwb.builders.Schematic.from_world`,
    :meth:`~mciwb.builders.Schematic.from_cuboid` or
    :meth:`~mciwb.builders.Schematic.load`, or from an array of your own.
    :meth:`~mciwb.builders.Schematic.rotate` and
    :meth:`~mciwb.builders.Schematic.mirror` return a new schematic and
    leave this one as it was.

    Block entity data (the contents of a chest, the text of a sign) can be
    held in two ways, which behave differently. Data in
    :attr:`~mciwb.builders.Schematic.block_entities`, where a file keeps
    it, is saved but not pasted. Data in the
    :attr:`~mciwb.builders.BlockState.nbt` of a block state is pasted, but
    such a schematic cannot be saved.

    Args:
        blocks: A 3D numpy array of :class:`~mciwb.builders.BlockState`,
            indexed ``[x, y, z]``. It is used as it is, not copied.
        block_entities: The block entities, as Sponge BlockEntity
            compounds. Defaults to none.
        offset: The Sponge ``Offset`` to save in a file.
        metadata: The Sponge ``Metadata`` compound. Defaults to empty.
        data_version: The Minecraft data version that the blocks are from.
            Defaults to :data:`~mciwb.builders.DATA_VERSION`.

    Raises:
        ValueError: If *blocks* is not 3 dimensional, or one of its sides
            has no blocks.

    Example::

        from mciwb.imports import Schematic, Vec3, Volume

        # copy a building with its stairs and slabs facing the right way,
        # and paste it turned a quarter turn clockwise
        corner1, corner2 = Vec3(0, 64, 0), Vec3(8, 72, 6)
        house = Schematic.from_world(Volume.from_corners(corner1, corner2))
        house.save("house.schem")
        Schematic.load("house.schem").rotate(1).paste(Vec3(100, 64, 0))
    """

    def __init__(
        self,
        blocks: np.ndarray,
        *,
        block_entities: list[dict[str, Any]] | None = None,
        offset: Vec3 = ORIGIN,
        metadata: dict[str, Any] | None = None,
        data_version: int = DATA_VERSION,
    ) -> None:
        if blocks.ndim != 3 or 0 in blocks.shape:
            raise ValueError("blocks must be a 3D array with no empty sides")
        #: The blocks, as a 3D numpy array of
        #: :class:`~mciwb.builders.BlockState` indexed ``[x, y, z]``.
        self.blocks = blocks
        #: The block entities (chests, signs and so on) from a file, as
        #: Sponge BlockEntity compounds: dictionaries with ``Pos`` (the
        #: position in the schematic), ``Id`` and ``Data``. They are kept
        #: when saving and moved by
        #: :meth:`~mciwb.builders.Schematic.rotate` and
        #: :meth:`~mciwb.builders.Schematic.mirror`, but are not pasted
        #: into the world.
        self.block_entities = block_entities or []
        #: The Sponge ``Offset`` of the file, kept when saving, but not
        #: used when pasting.
        self.offset = offset
        #: The Sponge ``Metadata`` compound (``Name``, ``Author`` and so
        #: on), kept when saving.
        self.metadata = metadata or {}
        #: The Minecraft data version that the blocks are from.
        self.data_version = data_version

    @property
    def size(self) -> Vec3:
        """The size of the schematic in blocks, as (width x, height y, length z)."""
        return Vec3(*self.blocks.shape)

    def __repr__(self) -> str:
        size = "x".join(str(n) for n in self.blocks.shape)
        return f"<Schematic {size}, {len(self.palette)} block states>"

    @property
    def palette(self) -> list[BlockState]:
        """
        The different block states in the schematic.

        A new list each time, with each state once, in the order that the
        states first appear in :attr:`~mciwb.builders.Schematic.blocks`
        (x slowest, z fastest).
        """
        return list(dict.fromkeys(self.blocks.ravel()))

    # conversions #############################################################

    @classmethod
    def from_cuboid(cls, cuboid: Sequence[Any] | np.ndarray) -> Schematic:
        """
        Make a schematic from a 3D list or array of blocks.

        Args:
            cuboid: The blocks, indexed ``[x][y][z]``: a ``Cuboid`` from
                ``grab`` or ``load_items``, or any 3D list or numpy array
                of :class:`~mciwb.item.Item`, block state strings or
                :class:`~mciwb.builders.BlockState`.

        Returns:
            The schematic.

        Raises:
            ValueError: If *cuboid* is not 3 dimensional, one of its sides
                has no blocks, or a string in it is not a valid block
                state.

        Example::

            from mciwb.imports import Item, Schematic, Vec3

            # 2 blocks along x, 1 high, 2 along z
            pad = Schematic.from_cuboid(
                [[[Item.STONE, Item.GOLD_BLOCK]], [["oak_slab[type=top]", "air"]]]
            )
            pad.paste(Vec3(0, 70, 0))
        """
        items = np.array(cuboid, dtype=object)
        if items.ndim != 3:
            raise ValueError("cuboid must be 3 dimensional")
        return cls(np.vectorize(BlockState.parse, otypes=[object])(items))

    def to_cuboid(self) -> list:
        """
        Convert the blocks to a 3D list of items, losing their block states.

        Returns:
            The blocks as a 3D list of :class:`~mciwb.item.Item` indexed
            ``[x][y][z]``, for use with :class:`~mciwb.cuboids.Blocks` or
            ``save_items``.

        Raises:
            ValueError: If a block is not in :class:`~mciwb.item.Item`, such as a
                block from a mod or from a newer Minecraft release.
        """
        return np.vectorize(lambda state: state.item, otypes=[object])(
            self.blocks
        ).tolist()

    @classmethod
    def from_world(cls, volume: Volume, states: bool = True) -> Schematic:
        """
        Read the blocks in a box of the world.

        Reading is slow: one RCON command for each block, and when *states*
        is True a few more for each stairs, slab, door, bed, two block high
        plant (such as a sunflower) and log-like block, to find its
        ``facing``, ``half``, ``shape``, ``type``, ``hinge``, ``open``,
        ``part`` or ``axis``. Other block states, such
        as the facing of a torch or a furnace, are not read back, and those
        blocks take their default state. Block entity
        data, such as the contents of a chest, is not read either. Some
        blocks read back as a related block: a wall torch as a torch, and a
        wall sign as a sign.

        Uses the RCON client of the current thread, from
        :func:`~mciwb.get_client`. The box must be in loaded chunks.

        Args:
            volume: The box of the world to read.
            states: Whether to read the block states of stairs, slabs,
                doors, beds and log-like blocks. If False, every block takes its default
                state, which is quicker.

        Returns:
            The schematic, with ``blocks[0][0][0]`` at the bottom north
            west corner of *volume*.

        Raises:
            ValueError: If a position is not in a loaded chunk, or holds a
                block that is not in :class:`~mciwb.item.Item`.

        Example::

            from mciwb.imports import Schematic, Vec3, Volume

            box = Volume.from_corners(Vec3(0, 64, 0), Vec3(8, 72, 6))
            house = Schematic.from_world(box)
        """
        client = get_client()
        blocks = np.empty(volume.size.i_tuple, dtype=object)
        for idx in np.ndindex(blocks.shape):
            pos = volume.start + Vec3(*idx)
            item = get_block(client, pos)
            state = BlockState(item.value)
            if states:
                for prop, values in _probed_properties(state.name):
                    found = values[-1]
                    for value in values[:-1]:
                        test = f"{state.name}[{prop}={value}]"
                        result = client.execute.if_.block(pos, test).run("seed")
                        if "Seed" in result:
                            found = value
                            break
                    state = state.with_props(**{prop: found})
            blocks[idx] = state
        return cls(blocks)

    def paste(self, position: Vec3, air: bool = False) -> Volume:
        """
        Place the blocks in the world.

        The blocks are placed a layer at a time, bottom layer first, with
        :meth:`Placer.layer <mciwb.builders.Placer.layer>`: one command for
        each rectangle of the same block state. A block state that carries
        block entity data (:attr:`~mciwb.builders.BlockState.nbt`) is placed
        with it. The :attr:`~mciwb.builders.Schematic.block_entities` are
        not placed: if there are any, a warning is logged.

        Args:
            position: Where to put the schematic's bottom north west corner
                (``blocks[0][0][0]``). Rounded down to a whole block.
            air: If True, also place the air blocks, clearing whatever is in
                the box. If False, leave the world unchanged where the
                schematic has air.

        Returns:
            The box that the schematic covers in the world, whether or not
            every block in it was placed.

        Raises:
            ~mciwb.builders.BuildError: If the server rejects a command, for
                example for an unknown block or an unloaded chunk. The
                layers below the one that failed stay in the world.

        Example::

            from mciwb.imports import Schematic, Vec3

            house = Schematic.load("house.schem")
            box = house.paste(Vec3(100, 64, 0), air=True)
        """
        position = Vec3(*position).with_ints()
        if self.block_entities:
            log.warning(
                f"the block entity data of {len(self.block_entities)} blocks "
                "is not pasted"
            )
        placer = Placer()
        for y in range(self.blocks.shape[1]):
            layer = {}
            for x, z in np.ndindex(self.blocks.shape[0], self.blocks.shape[2]):
                state: BlockState = self.blocks[x, y, z]
                if air or not state.is_air:
                    layer[(int(position.x) + x, int(position.z) + z)] = state
            placer.layer(int(position.y) + y, layer)
        return Volume.from_corners(position, position + self.size - 1)

    # transforms ##############################################################

    def _transformed(
        self,
        blocks: np.ndarray,
        state_map: Callable[[BlockState], BlockState],
        pos_map: Callable[[Vec3], Vec3],
    ) -> Schematic:
        """A new schematic with the blocks moved and their states changed"""
        cache: dict[BlockState, BlockState] = {}

        def change(state: BlockState) -> BlockState:
            if state not in cache:
                cache[state] = state_map(state)
            return cache[state]

        entities = []
        for entity in self.block_entities:
            moved = dict(entity)
            moved["Pos"] = IntArray(pos_map(Vec3(*entity["Pos"])))
            entities.append(moved)
        return Schematic(
            np.vectorize(change, otypes=[object])(blocks),
            block_entities=entities,
            offset=self.offset,
            metadata=dict(self.metadata),
            data_version=self.data_version,
        )

    def rotate(self, steps: int = 1) -> Schematic:
        """
        Make a copy of the schematic turned about the y axis.

        The blocks move, and each block state turns too: see
        :meth:`BlockState.rotate <mciwb.builders.BlockState.rotate>` for the
        properties that are updated. The ``Pos`` of each of the
        :attr:`~mciwb.builders.Schematic.block_entities` moves with its
        block, but their data is not changed. The
        :attr:`~mciwb.builders.Schematic.offset` is kept as it is.

        Args:
            steps: The number of quarter turns clockwise, viewed from above,
                so that a stairs block facing north faces east after one
                step. Negative numbers turn anticlockwise.

        Returns:
            The turned schematic. After an odd number of steps its x and z
            sizes are swapped. After a whole number of full turns it is
            this schematic itself, not a copy.

        Example::

            from mciwb.imports import Schematic, Vec3

            house = Schematic.load("house.schem")
            house.rotate(2).paste(Vec3(100, 64, 0))   # facing the other way
        """
        steps %= 4
        result = self
        for _ in range(steps):
            width, _, length = result.blocks.shape
            # clockwise: (x, z) moves to (length - 1 - z, x)
            turned = np.transpose(result.blocks, (2, 1, 0))[::-1, :, :]
            result = result._transformed(
                turned,
                lambda state: state.rotate(1),
                lambda pos, length=length: Vec3(length - 1 - pos.z, pos.y, pos.x),
            )
        return result

    def mirror(self, axis: str) -> Schematic:
        """
        Make a mirror image copy of the schematic.

        The blocks move, and each block state is mirrored too: see
        :meth:`BlockState.mirror <mciwb.builders.BlockState.mirror>` for the
        properties that are updated. The ``Pos`` of each of the
        :attr:`~mciwb.builders.Schematic.block_entities` moves with its
        block, but their data is not changed. The
        :attr:`~mciwb.builders.Schematic.offset` is kept as it is.

        Args:
            axis: The axis to mirror along: ``"x"`` swaps east and west,
                ``"z"`` swaps north and south.

        Returns:
            The mirrored schematic.

        Raises:
            ValueError: If *axis* is not ``"x"`` or ``"z"``.

        Example::

            from mciwb.imports import Schematic, Vec3

            wing = Schematic.load("wing.schem")
            wing.paste(Vec3(100, 64, 0))
            wing.mirror("x").paste(Vec3(120, 64, 0))
        """
        if axis not in ("x", "z"):
            raise ValueError("axis must be 'x' or 'z'")
        width, _, length = self.blocks.shape
        if axis == "x":
            flipped = self.blocks[::-1, :, :]

            def pos_map(pos: Vec3) -> Vec3:
                return Vec3(width - 1 - pos.x, pos.y, pos.z)
        else:
            flipped = self.blocks[:, :, ::-1]

            def pos_map(pos: Vec3) -> Vec3:
                return Vec3(pos.x, pos.y, length - 1 - pos.z)

        return self._transformed(flipped, lambda state: state.mirror(axis), pos_map)

    # files ###################################################################

    @classmethod
    def load(cls, filename: Path | str) -> Schematic:
        """
        Load a Sponge schematic file, version 2 or 3.

        Args:
            filename: The file to read, usually a ``.schem`` file. It may
                be gzip compressed (as they normally are) or not.

        Returns:
            The schematic, with the file's block entities, offset, metadata
            and data version. The block entities of a version 2 file are
            changed to the layout of version 3, with their data in ``Data``.

        Raises:
            ValueError: If the file is not NBT, is not a Sponge schematic
                of version 2 or 3, or does not hold as many blocks as its
                size says.
            OSError: If the file cannot be read.

        Example::

            from mciwb.imports import Schematic

            house = Schematic.load("house.schem")
            print(house.size, house.palette)
        """
        _, root = load_nbt(filename)
        if "Schematic" in root:  # version 3 nests everything in 'Schematic'
            root = root["Schematic"]
        version = int(root.get("Version", 0))
        if version == 3:
            container = root.get("Blocks", {})
            palette, data = container.get("Palette", {}), container.get("Data", b"")
            entities = container.get("BlockEntities", [])
        elif version == 2:
            palette, data = root.get("Palette", {}), root.get("BlockData", b"")
            entities = [_entity_from_v2(e) for e in root.get("BlockEntities", [])]
        else:
            raise ValueError(f"{filename} is not a Sponge schematic version 2 or 3")

        size = tuple(
            _unsigned_short(root[key]) for key in ("Width", "Height", "Length")
        )
        width, height, length = size
        by_index = {
            int(index): BlockState.parse(state) for state, index in palette.items()
        }
        if not by_index:
            by_index = {0: AIR}
        indices = _read_varints(bytes(data), width * height * length)
        # the data is ordered x fastest, then z, then y
        ordered = np.array([by_index[i] for i in indices], dtype=object)
        blocks = ordered.reshape((height, length, width)).transpose(2, 0, 1)
        return cls(
            np.ascontiguousarray(blocks),
            block_entities=list(entities),
            offset=Vec3(*root.get("Offset", [0, 0, 0])),
            metadata=dict(root.get("Metadata", {})),
            data_version=int(root.get("DataVersion", DATA_VERSION)),
        )

    def save(self, filename: Path | str) -> None:
        """
        Save as a Sponge schematic version 3 file.

        The file is gzip compressed NBT. An existing file is replaced.

        Args:
            filename: The file to write, usually named ``.schem``.

        Raises:
            ValueError: If a block state carries block entity data
                (:attr:`~mciwb.builders.BlockState.nbt`): a Sponge palette
                holds block states only, and its block entities are NBT
                compounds in
                :attr:`~mciwb.builders.Schematic.block_entities`. Also if a
                side of the schematic is longer than 65535 blocks.
            OSError: If the file cannot be written.

        Example::

            from mciwb.imports import Schematic, Vec3, Volume

            box = Volume.from_corners(Vec3(0, 64, 0), Vec3(8, 72, 6))
            Schematic.from_world(box).save("house.schem")
        """
        palette: dict[BlockState, int] = {}
        ordered = self.blocks.transpose(1, 2, 0).ravel()
        indices = [palette.setdefault(state, len(palette)) for state in ordered]
        with_nbt = [str(state) for state in palette if state.nbt]
        if with_nbt:
            raise ValueError(
                "cannot save block states with block entity data in a "
                f"schematic palette: {with_nbt[0]} ({len(with_nbt)} states). "
                "Remove it with state.with_nbt(None)"
            )
        width, height, length = self.blocks.shape
        blocks: dict[str, Any] = {
            "Palette": {str(state): Int(index) for state, index in palette.items()},
            "Data": ByteArray(_write_varints(indices)),
        }
        if self.block_entities:
            blocks["BlockEntities"] = TagList(self.block_entities)
        schematic: dict[str, Any] = {
            "Version": Int(3),
            "DataVersion": Int(self.data_version),
        }
        if self.metadata:
            schematic["Metadata"] = self.metadata
        schematic.update(
            {
                "Width": _signed_short(width),
                "Height": _signed_short(height),
                "Length": _signed_short(length),
                "Offset": IntArray(int(n) for n in self.offset),
                "Blocks": blocks,
            }
        )
        save_nbt(filename, {"Schematic": schematic})
