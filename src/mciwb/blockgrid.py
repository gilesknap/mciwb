"""
A compact 3D array of the blocks in a cuboid region of a Minecraft world.

:class:`~mciwb.BlockGrid` is what the readers return
(:func:`~mciwb.anvil.read_world_blocks` reads the world's region files,
:func:`~mciwb.blockgrid.grab_blocks` asks the server over RCON) and what
:func:`mciwb.render.render` draws.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from time import monotonic

import numpy as np

from mciwb.cuboids import grab
from mciwb.geometry import Vec3, Volume
from mciwb.logging import log
from mciwb.threads import Client

AIR = "minecraft:air"


def block_name(name: object) -> str:
    """
    Normalise a block name to its namespaced id, without block states.

    Args:
        name: A block, as an :class:`~mciwb.item.Item` or as text. Any block
            states (``[...]``) or NBT data (``{...}``) after the name are
            dropped.

    Returns:
        The block id with its namespace. ``minecraft:`` is added to a name
        that has none.

    >>> from mciwb.imports import Item
    >>> block_name(Item.STONE)
    'minecraft:stone'
    >>> block_name("stone")
    'minecraft:stone'
    >>> block_name("minecraft:oak_stairs[facing=east]")
    'minecraft:oak_stairs'
    """
    text = str(name).split("[", 1)[0].split("{", 1)[0].strip()
    return text if ":" in text else f"minecraft:{text}"


@dataclass
class BlockGrid:
    """
    The blocks of a cuboid region of the world.

    Each block is stored as an index into a list of block names, which keeps
    large regions small and makes per-block lookups (such as colours) cheap.
    Only block names are held, not block states: stairs do not know which
    way they face.

    A grid usually comes from :meth:`~mciwb.Iwb.scan` or
    :func:`mciwb.render.scan`. To make one directly, pass the three fields
    below in order, or use :meth:`~mciwb.BlockGrid.from_blocks`.

    Index a grid with a world position to get the name of the block there:
    ``grid[Vec3(10, 64, 21)]``. A position outside the region raises
    :exc:`IndexError`.

    Raises:
        ValueError: If *ids* is not a 3 dimensional array.

    >>> from mciwb.imports import BlockGrid, Vec3
    >>> grid = BlockGrid.from_blocks([[["stone", "air"]]], Vec3(10, 64, 20))
    >>> grid[Vec3(10, 64, 21)]
    'minecraft:air'
    >>> grid.end
    Vec3(x=10, y=64, z=21)
    >>> grid.counts()
    {'minecraft:stone': 1}
    """

    #: The world position of the block at index ``[0][0][0]``, which is the
    #: lowest (north west bottom) corner of the region. It is rounded down
    #: to whole blocks.
    origin: Vec3
    #: An integer array of shape (size x, size y, size z), indexed
    #: ``ids[x][y][z]`` like a :data:`~mciwb.geometry.Cuboid`. Each value
    #: is an index
    #: into :attr:`~mciwb.BlockGrid.names`.
    ids: np.ndarray
    #: The namespaced block id for each index in :attr:`~mciwb.BlockGrid.ids`, for
    #: example ``"minecraft:stone"``.
    names: list[str]

    def __post_init__(self):
        self.origin = Vec3(*self.origin).with_ints()
        if self.ids.ndim != 3:
            raise ValueError(f"ids must be 3 dimensional, not {self.ids.shape}")

    @classmethod
    def from_blocks(cls, blocks: Iterable, origin: Vec3) -> BlockGrid:
        """
        Make a grid from a 3D array of blocks.

        Args:
            blocks: A nested list or numpy array, indexed ``[x][y][z]``, of
                block names or :class:`~mciwb.item.Item`: for example the
                cuboid that :func:`~mciwb.cuboids.grab` returns. Each entry is
                normalised with :func:`~mciwb.blockgrid.block_name`.
            origin: The world position of ``blocks[0][0][0]``.

        Returns:
            The new grid.

        Raises:
            ValueError: If *blocks* is not 3 dimensional, for example
                because its rows differ in length.

        Example::

            from mciwb.imports import BlockGrid, Item, Vec3

            # one block wide (x), two high (y), one deep (z)
            column = [[[Item.STONE], [Item.OAK_PLANKS]]]
            grid = BlockGrid.from_blocks(column, Vec3(0, 64, 0))
        """
        array = np.array(blocks, dtype=object)
        if array.ndim != 3:
            raise ValueError(f"blocks must be a 3D array, not shape {array.shape}")
        index: dict[str, int] = {}
        ids = np.empty(array.shape, dtype=np.int32)
        for pos, block in np.ndenumerate(array):
            ids[pos] = index.setdefault(block_name(block), len(index))
        return cls(origin, ids, list(index))

    @property
    def size(self) -> Vec3:
        """The size of the region in blocks, as (x, y, z)."""
        return Vec3(*self.ids.shape)

    @property
    def end(self) -> Vec3:
        """The world position of the highest (south east top) corner block."""
        return self.origin + self.size - 1

    @property
    def volume(self) -> Volume:
        """The region as a :class:`~mciwb.geometry.Volume`."""
        return Volume.from_corners(self.origin, self.end)

    def __getitem__(self, pos: Vec3) -> str:
        """
        Return the name of the block at a world position.

        Args:
            pos: A world position inside the region, as in
                ``grid[Vec3(1, 2, 3)]``. It is rounded down to whole blocks.

        Returns:
            The namespaced block id, for example ``"minecraft:stone"``.

        Raises:
            IndexError: If *pos* is outside the region.
        """
        local = Vec3(*pos).with_ints() - self.origin
        if not all(0 <= c < s for c, s in zip(local, self.ids.shape, strict=True)):
            raise IndexError(f"{pos} is outside {self.origin} to {self.end}")
        return self.names[self.ids[local.i_tuple]]

    def counts(self, include_air: bool = False) -> dict[str, int]:
        """
        Count the blocks of each type.

        This is a quick way to check that a build contains what it should.

        Args:
            include_air: Also count air. By default every block whose name
                ends in ``air`` (air, cave air and void air) is left out.

        Returns:
            The number of blocks for each namespaced block id that is in
            the region, most common first.

        Example::

            grid = world.scan(Vec3(0, 64, 0), Vec3(9, 70, 9))
            print(grid.counts())  # {'minecraft:stone_bricks': 240, ...}
        """
        totals = np.bincount(self.ids.ravel(), minlength=len(self.names))
        counter = Counter(
            {
                name: int(total)
                for name, total in zip(self.names, totals, strict=True)
                if total and (include_air or not name.endswith("air"))
            }
        )
        return dict(counter.most_common())

    def to_names(self) -> np.ndarray:
        """
        Expand the grid into an array of block names.

        Returns:
            A 3D numpy array of namespaced block ids, indexed ``[x][y][z]``
            and the same shape as :attr:`~mciwb.BlockGrid.ids`.
        """
        return np.array(self.names, dtype=object)[self.ids]


def grab_blocks(client: Client, vol: Volume) -> BlockGrid:
    """
    Read a region of the world one block at a time over RCON.

    This works with any server, local or remote, but makes one RCON command
    per block: use :func:`~mciwb.anvil.read_world_blocks` for regions of
    more than a few thousand blocks when the world's files are on this
    machine. :func:`mciwb.render.scan` chooses between the two for you.

    Args:
        client: An RCON client for the current thread, see
            :func:`~mciwb.get_client`.
        vol: The region to read.

    Returns:
        The blocks of the region, with *vol*'s start as the origin.

    Example::

        from mciwb.blockgrid import grab_blocks
        from mciwb.imports import Vec3, Volume, get_client

        vol = Volume.from_corners(Vec3(0, 64, 0), Vec3(4, 68, 4))
        grid = grab_blocks(get_client(), vol)
    """
    start = monotonic()
    grid = BlockGrid.from_blocks(grab(client, vol), vol.start)
    elapsed = monotonic() - start
    log.debug(f"read {vol.size.volume} blocks over RCON in {elapsed:.1f}s")
    return grid
