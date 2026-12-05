"""
Snapshots of a region of the world, to undo a build that went wrong.

:func:`~mciwb.undo.snapshot` saves the blocks of a region to a Sponge
schematic file (``.schem``, see :class:`~mciwb.builders.Schematic`) in a
snapshots folder, with the position that they came from.
:func:`~mciwb.undo.undo` puts the blocks of a snapshot back where they were,
air included. :func:`~mciwb.undo.snapshots` lists the snapshots. They are
files, so they are still there after the script, and the server, have
stopped. :meth:`Iwb.snapshot <mciwb.Iwb.snapshot>`,
:meth:`Iwb.undo <mciwb.Iwb.undo>` and
:meth:`Iwb.snapshots <mciwb.Iwb.snapshots>` call these for the world of a
script, and ``mciwb snapshot``, ``mciwb undo`` and ``mciwb snapshots`` from
the command line.

How much a snapshot holds depends on how the blocks are read:

- From the world's files, when the world folder is on this machine: every
  block with all of its block state properties (which way a door, a torch
  or a furnace faces, whether a trapdoor is open, how full a cauldron is).
  A region of any size is read in well under a second.
- Over RCON, otherwise: the block names, plus the ``facing``, ``half`` and
  ``shape`` of stairs, the ``type`` of slabs, the ``axis`` of logs and
  pillars, the ``half``, ``facing``, ``hinge`` and ``open`` of doors, and
  the ``part`` and ``facing`` of beds and the ``half`` of two block high
  plants (see :meth:`Schematic.from_world
  <mciwb.builders.Schematic.from_world>`). Every other block is restored
  in its default state, whichever way it faced, and a wall torch or wall
  sign comes back as a standing one (one that the build did not touch is
  left as it is). One command is sent for each block,
  so regions of more than :data:`~mciwb.render.MAX_RCON_BLOCKS` blocks are
  refused.

Neither way saves block entity data (the contents of a chest, the text of
a sign, the command of a command block) or entities (mobs, item frames,
armour stands, paintings, minecarts). :func:`~mciwb.undo.undo` only places
the blocks that differ from the snapshot, so a chest that the build did not
touch keeps its contents, but one that the build removed comes back empty.
For an exact copy of everything, back up the whole world first:
``mciwb backup`` and ``mciwb restore`` (see :class:`~mciwb.Backup`).

Only the overworld is supported.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from mciwb.anvil import read_world_blocks
from mciwb.backup import Backup
from mciwb.builders.blockstate import BlockState
from mciwb.builders.nbtfile import IntArray, Long, load_nbt
from mciwb.builders.placer import Placer
from mciwb.builders.schematic import Schematic
from mciwb.geometry import Vec3, Volume
from mciwb.logging import log
from mciwb.render import MAX_RCON_BLOCKS
from mciwb.threads import Client, get_client

__all__ = [
    "Snapshot",
    "find",
    "snapshot",
    "snapshot_folder_default",
    "snapshots",
    "undo",
]

snapshot_folder_default = Path.home() / "mciwb-snapshots"
"""The folder that snapshots are saved in, ``~/mciwb-snapshots``"""

FROM_FILES = "world files"
FROM_RCON = "RCON"


@dataclass(frozen=True)
class Snapshot:
    """
    A snapshot file, as listed by :func:`~mciwb.undo.snapshots`.

    ``str(snapshot)`` is a one line description: its name, when it was
    made, the region and how it was read.
    """

    #: The ``.schem`` file of the snapshot.
    path: Path
    #: The region of the world that the snapshot holds.
    volume: Volume
    #: When the snapshot was made.
    time: datetime
    #: How the blocks were read, which is ``"world files"`` (every block
    #: state) or ``"RCON"`` (the states of stairs, slabs, doors, beds and logs only).
    source: str

    @property
    def name(self) -> str:
        """The name of the snapshot, which is its file name without ``.schem``."""
        return self.path.stem

    def __str__(self) -> str:
        start, end = self.volume.start.i_tuple, self.volume.end.i_tuple
        size = "x".join(str(n) for n in self.volume.size.i_tuple)
        return (
            f"{self.name}  {self.time:%Y-%m-%d %H:%M:%S}  "
            f"{start} to {end} ({size})  from {self.source}"
        )


def _folder(folder: Path | str | None) -> Path:
    return snapshot_folder_default if folder is None else Path(folder)


def _file_name(name: str) -> str:
    name = Backup.re_valid_filename.sub("_", name)
    return name if name.endswith(".schem") else name + ".schem"


def _has_world(world_folder: Path | None) -> bool:
    return world_folder is not None and (Path(world_folder) / "level.dat").exists()


def _read(
    volume: Volume, world_folder: Path | None, client: Client
) -> tuple[np.ndarray, str]:
    """The block states of a region as a Schematic's blocks, and their source"""
    if world_folder is not None and _has_world(world_folder):
        # write the server's changes to the region files
        log.debug("save_all: " + client.save_all(flush=True))
        grid = read_world_blocks(Path(world_folder), volume, states=True)
        states = np.empty(len(grid.names), dtype=object)
        states[:] = [BlockState.parse(name) for name in grid.names]
        return states[grid.ids], FROM_FILES

    count = volume.size.volume
    if count > MAX_RCON_BLOCKS:
        raise ValueError(
            f"{volume.size.i_tuple} is {count} blocks: too many to read over RCON "
            f"(max {MAX_RCON_BLOCKS}). Pick a smaller region, or set "
            "world.world_folder (mciwb snapshot --folder) to read the world files"
        )
    log.info(
        f"reading {count} blocks over RCON one at a time, which is slow and "
        "reads few block states: set world.world_folder (--folder) if the "
        "world is on this machine"
    )
    return Schematic.from_world(volume).blocks, FROM_RCON


def snapshot(
    volume: Volume,
    name: str | None = None,
    folder: Path | str | None = None,
    world_folder: Path | None = None,
    client: Client | None = None,
) -> Path:
    """
    Save the blocks of a region, to put back later with :func:`~mciwb.undo.undo`.

    The blocks are read from the world's files if *world_folder* is a world
    (after asking the server to save its changes), otherwise over RCON: see
    :mod:`mciwb.undo` for what each way keeps, and for what no snapshot
    holds (block entity data and entities).

    Args:
        volume: The region to save. Make it large enough to hold everything
            that the build could change.
        name: The name of the snapshot, which becomes its file name:
            ``.schem`` is added, and any character other than a letter, a
            digit, ``-``, ``_`` or ``.`` becomes ``_``. Defaults to the
            current date and time, as ``yy-mm-dd.HH.MM.SS``.
        folder: The folder to save in, created if it does not exist.
            Defaults to ``~/mciwb-snapshots``.
        world_folder: The server's world folder, if it is on this machine.
        client: The RCON client. Defaults to the client of the current
            thread, from :func:`~mciwb.get_client`.

    Returns:
        The path of the snapshot file.

    Raises:
        ValueError: If there is already a snapshot called *name* (a
            snapshot is never replaced, as the new one might be of the
            damage); if the region has more than
            :data:`~mciwb.render.MAX_RCON_BLOCKS` blocks and has to be read
            over RCON; or if it cannot be read (see
            :func:`~mciwb.anvil.read_world_blocks` and
            :meth:`Schematic.from_world <mciwb.builders.Schematic.from_world>`).

    Example::

        from mciwb.imports import Vec3, Volume, get_world
        from mciwb.undo import snapshot, undo

        world = get_world()
        site = Volume.from_corners(Vec3(0, 60, 0), Vec3(30, 90, 30))
        snapshot(site, "before-tower", world_folder=world.world_folder)
        ...  # build
        undo("before-tower", world_folder=world.world_folder)
    """
    client = client or get_client()
    folder = _folder(folder)
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    if name:
        path = folder / _file_name(name)
        if path.exists():
            raise ValueError(
                f"snapshot {path} already exists: choose another name, or delete it"
            )
    else:
        stamp = now.strftime("%y-%m-%d.%H.%M.%S")
        path, n = folder / f"{stamp}.schem", 1
        while path.exists():
            n += 1
            path = folder / f"{stamp}-{n}.schem"

    blocks, source = _read(volume, world_folder, client)
    metadata = {
        "Name": path.stem,
        "Date": Long(int(now.timestamp() * 1000)),
        "Mciwb": {"Start": IntArray(volume.start.i_tuple), "Source": source},
    }
    Schematic(blocks, metadata=metadata).save(path)
    log.info(
        f"saved snapshot {path} of {volume.start.i_tuple} to "
        f"{volume.end.i_tuple} from {source}"
    )
    return path


def _info(path: Path, root: dict) -> Snapshot | None:
    """Describe a schematic file's NBT, or None if it is not a snapshot"""
    root = root.get("Schematic", root)
    try:
        metadata = root["Metadata"]
        start = Vec3(*(int(n) for n in metadata["Mciwb"]["Start"]))
        size = Vec3(*(root[key] & 0xFFFF for key in ("Width", "Height", "Length")))
        time = datetime.fromtimestamp(int(metadata["Date"]) / 1000)
        source = str(metadata["Mciwb"]["Source"])
    except (KeyError, TypeError, ValueError):
        return None
    return Snapshot(path, Volume.from_corners(start, start + size - 1), time, source)


def snapshots(folder: Path | str | None = None) -> list[Snapshot]:
    """
    List the snapshots in a folder.

    Args:
        folder: The snapshots folder. Defaults to ``~/mciwb-snapshots``.

    Returns:
        The snapshots, oldest first, so that the last one is the one that
        :func:`~mciwb.undo.undo` restores by default. The order is that of
        the time each one was made, which is saved in the file, not the
        modification time of the file. Files that
        :func:`~mciwb.undo.snapshot` did not make are left out. A folder
        that does not exist has no snapshots.

    Example::

        from mciwb.undo import snapshots

        for snap in snapshots():
            print(snap)   # name, time, region and how it was read
    """
    found = []
    for path in _folder(folder).glob("*.schem"):
        try:
            info = _info(path, load_nbt(path)[1])
        except (ValueError, OSError):
            info = None
        if info is not None:
            found.append(info)
    # by the time saved in the file: copying a file changes its own time
    return sorted(found, key=lambda info: (info.time.timestamp(), info.path.name))


def find(name: str | None = None, folder: Path | str | None = None) -> Snapshot:
    """
    Find a snapshot by name, or the newest one.

    Args:
        name: The name of the snapshot, with or without ``.schem``.
            Defaults to the newest snapshot in the folder.
        folder: The snapshots folder. Defaults to ``~/mciwb-snapshots``.

    Returns:
        The snapshot.

    Raises:
        ValueError: If there is no snapshot of that name, the file is not
            one that :func:`~mciwb.undo.snapshot` made, or the folder has
            no snapshots.
    """
    folder = _folder(folder)
    if not name:
        found = snapshots(folder)
        if not found:
            raise ValueError(f"no snapshots found in {folder}")
        return found[-1]
    path = folder / _file_name(name)
    if not path.exists():
        raise ValueError(f"snapshot {path} not found")
    info = _info(path, load_nbt(path)[1])
    if info is None:
        raise ValueError(f"{path} is not a snapshot: it does not hold its position")
    return info


def _differ(saved: BlockState, current: BlockState) -> bool:
    """
    Whether a block differs from one saved over RCON, where the properties
    that could not be read are missing from the saved state, and a wall
    torch, sign, banner or head was saved as the standing one
    """
    names = (current.name, current.name.replace("wall_", "", 1))
    return not (saved.name in names and saved.props.items() <= current.props.items())


def undo(
    name: str | None = None,
    folder: Path | str | None = None,
    world_folder: Path | None = None,
    client: Client | None = None,
) -> Volume:
    """
    Put the blocks of a snapshot back where they were.

    The region is read again, as :func:`~mciwb.undo.snapshot` read it, and
    only the blocks that differ from the snapshot are placed, bottom layer
    first: air where the snapshot has air. Blocks that the build did not
    change are left alone, with their contents. When the world's files are
    read, the region is then read once more, and anything that still
    differs is placed again (a torch, say, that fell off because its wall
    was put back after it).

    The snapshot file is kept, so undoing twice is harmless. Block entity
    data and entities are not restored: see :mod:`mciwb.undo`.

    Args:
        name: The name of the snapshot, with or without ``.schem``.
            Defaults to the newest snapshot in the folder.
        folder: The snapshots folder. Defaults to ``~/mciwb-snapshots``.
        world_folder: The server's world folder, if it is on this machine.
        client: The RCON client. Defaults to the client of the current
            thread, from :func:`~mciwb.get_client`.

    Returns:
        The region that the snapshot covers.

    Raises:
        ValueError: If the snapshot is not found (see
            :func:`~mciwb.undo.find`), or the region cannot be read (see
            :func:`~mciwb.undo.snapshot`).
        ~mciwb.builders.BuildError: If the server rejects a command, for
            example because the region is not in loaded chunks. The blocks
            placed before it stay: load the chunks
            (``forceload add X1 Z1 X2 Z2``) and undo again.

    Example::

        from mciwb.undo import undo

        undo()                  # the newest snapshot
        undo("before-tower")    # a named one
    """
    client = client or get_client()
    info = find(name, folder)
    saved = Schematic.load(info.path).blocks
    volume = info.volume
    x0, y0, z0 = volume.start.i_tuple
    placer = Placer(client)
    differ = np.frompyfunc(_differ, 2, 1)

    files = _has_world(world_folder)
    if info.source == FROM_FILES and not files:
        log.warning(
            f"{info.name} was read from the world files, which are not "
            "available now: placing every block of it"
        )
    placed = 0
    # with the world files a second look is cheap, and catches blocks that
    # broke because the block that holds them was placed after them
    for _ in range(2 if files else 1):
        if info.source == FROM_RCON:
            current, _ = _read(volume, world_folder, client)
            changed = np.asarray(differ(saved, current), dtype=bool)
        elif files:
            current, _ = _read(volume, world_folder, client)
            changed = np.asarray(np.not_equal(saved, current), dtype=bool)
        else:
            changed = np.ones(saved.shape, dtype=bool)
        if not changed.any():
            break
        placed += int(changed.sum())
        for y in range(saved.shape[1]):
            cells = {
                (x0 + int(x), z0 + int(z)): saved[x, y, z]
                for x, z in np.argwhere(changed[:, y, :])
            }
            placer.layer(y0 + y, cells)

    log.info(
        f"undo: placed {placed} blocks of snapshot {info.name} in "
        f"{volume.start.i_tuple} to {volume.end.i_tuple}"
    )
    return volume
