"""
Build a datapack in memory from Python, write it to a folder and install it
in a running world.

A build script can only place blocks and run commands while it runs. For
anything that must go on happening in the game afterwards (a timer, a door
that opens when a lever is pulled, a score that counts), the script writes
a datapack: a folder of functions (lists of commands) that the server runs
itself, on load and on every tick, with no Python running.

Nothing here talks to the server until :func:`~mciwb.datapack.install` or
:func:`~mciwb.datapack.uninstall` is called with a world: anything with
``cmd(command) -> str``, such as :class:`~mciwb.Iwb`. Import the module by
name, as none of it is in :mod:`mciwb.imports`::

    from mciwb import datapack

    pack = datapack.Pack("timer")
    pack.objectives({"timer": "dummy"})
    pack.function("tick", ["scoreboard players add #ticks timer 1"], tick=True)
    datapack.install(world, pack, "/path/to/server/world/datapacks")

The formats are those of Minecraft Java 26.3 (data pack format 121):

- ``pack.mcmeta`` takes ``min_format`` and ``max_format``. With the old
  ``pack_format`` alone the pack still loads, but each scan of the folder
  logs a warning and a stack trace.
- Functions are in ``data/<namespace>/function/`` and the tags that run
  them in ``data/minecraft/tags/function/{load,tick}.json``. Both folder
  names are singular: the plural folders are ignored, silently.
- A new folder in the world's ``datapacks`` is found and enabled by
  ``reload``, and nothing else is needed. ``reload`` takes effect at once,
  even on a server with nobody online.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Protocol

from mciwb.builders.placer import MAX_FILL

__all__ = [
    "MAX_COMMANDS",
    "MAX_FILL",
    "MAX_LINE",
    "PACK_FORMAT",
    "CommandRunner",
    "Pack",
    "PackError",
    "box_selector",
    "check_line",
    "enabled_packs",
    "fill",
    "fill_volume",
    "install",
    "load_errors",
    "mmss_lines",
    "pack_folder",
    "remove_folder",
    "server_log",
    "uninstall",
]

#: The data pack format of Minecraft 26.3 (``pack_version.data_major`` in the
#: server jar's ``version.json``).
PACK_FORMAT = 121

#: The longest line that a function may have here. It is the longest command
#: that the game takes anywhere else (a command block's limit). A function
#: line has no limit of its own, but a longer one is almost certainly a
#: mistake in the code that made it.
MAX_LINE = 32500

#: The most commands that one function may have here. It is the default of
#: the ``max_command_sequence_length`` game rule: a function that runs more
#: commands than this in one tick is cut short, silently.
MAX_COMMANDS = 65536

# scoreboard objective names are safe with these characters
_OBJECTIVE = re.compile(r"^[A-Za-z0-9_.+-]{1,40}$")
# a name or path part, but not one of only dots, such as ".." (it would
# reach outside the pack's folder)
_PART = r"(?!\.+(?:/|$))[a-z0-9_.-]+"
_NAMESPACE = re.compile(rf"^{_PART}$")
_PATH = re.compile(rf"^{_PART}(/{_PART})*$")
_MACRO = re.compile(r"\$\([A-Za-z0-9_]+\)")

Cell = tuple[int, int, int]


class PackError(ValueError):
    """
    A pack that the game would refuse, or would load only part of.

    Raised while a :class:`~mciwb.datapack.Pack` is being built, for a
    function line, a name or a ``fill`` that the game would not take, and
    by :func:`~mciwb.datapack.install` when the server did not load the
    whole pack.
    """


class CommandRunner(Protocol):
    """
    Anything that runs a server command and returns the reply as text.

    :class:`~mciwb.Iwb` is one, and so is :class:`~mciwb.fake.FakeClient`.
    :func:`~mciwb.datapack.install` and :func:`~mciwb.datapack.uninstall`
    take one as their world.
    """

    def cmd(self, cmd: str, /) -> str:
        """
        Run a command.

        Args:
            cmd: The command, without the leading slash.

        Returns:
            The whole of the server's reply.
        """
        ...


def check_line(line: str, where: str = "") -> None:
    """
    Check that a string is one good line of a function.

    This finds the mistakes that the game would only report in the server's
    log, leaving the function out of the pack: a line break in the command,
    an empty line, spaces round the command, a leading ``/``, a line longer
    than :data:`~mciwb.datapack.MAX_LINE`, a trailing backslash (which joins
    the next line on), and a macro ``$(name)`` in a line that does not start
    with ``$`` (or a ``$`` line with no macro). It does not check that the
    command itself is one the game knows.

    Args:
        line: The line: a command, a macro line or a ``#`` comment.
        where: Where the line is, to start the error message with.

    Raises:
        PackError: If the line is not a good one.
    """
    at = f"{where}: " if where else ""
    if "\n" in line or "\r" in line:
        raise PackError(f"{at}a line break inside a command: {line[:60]!r}")
    if not line.strip():
        raise PackError(f"{at}an empty command")
    if line != line.strip():
        raise PackError(f"{at}space round a command: {line[:60]!r}")
    if line.startswith("/"):
        raise PackError(f"{at}function commands have no leading /: {line[:60]!r}")
    if len(line) > MAX_LINE:
        raise PackError(f"{at}a command of {len(line)} characters (max {MAX_LINE})")
    if line.endswith("\\"):
        raise PackError(f"{at}a trailing backslash joins the next line on")
    if line.startswith("$"):
        if not _MACRO.search(line):
            raise PackError(f"{at}a macro line with no $(name): {line[:60]!r}")
    elif not line.startswith("#") and _MACRO.search(line):
        raise PackError(f"{at}$(name) in a line that does not start with $")


def fill_volume(a: Cell, b: Cell) -> int:
    """
    Count the blocks in a box.

    Args:
        a: One corner of the box, as (x, y, z).
        b: The opposite corner. Both corners are in the box.

    Returns:
        The number of blocks in the box.
    """
    return (abs(a[0] - b[0]) + 1) * (abs(a[1] - b[1]) + 1) * (abs(a[2] - b[2]) + 1)


def fill(a: Cell, b: Cell, block: str, how: str = "") -> str:
    """
    Make a ``fill`` command for a function, and refuse a box that is too big.

    The game refuses a ``fill`` of more than
    :data:`~mciwb.datapack.MAX_FILL` blocks, and in a function that only
    shows as blocks that are missing.

    Args:
        a: One corner of the box, as (x, y, z).
        b: The opposite corner. Both corners are in the box.
        block: The block to fill with, with any states and NBT.
        how: The rest of the command, for example
            ``"replace minecraft:water"``.

    Returns:
        The command, with the lower corner first.

    Raises:
        PackError: If the box holds more blocks than the game's limit.
    """
    volume = fill_volume(a, b)
    if volume > MAX_FILL:
        raise PackError(f"fill of {volume} blocks (max {MAX_FILL}): {a} to {b}")
    lo = tuple(min(p, q) for p, q in zip(a, b, strict=True))
    hi = tuple(max(p, q) for p, q in zip(a, b, strict=True))
    text = f"fill {lo[0]} {lo[1]} {lo[2]} {hi[0]} {hi[1]} {hi[2]} {block}"
    return f"{text} {how}" if how else text


def box_selector(a: Cell, b: Cell) -> str:
    """
    Make the selector arguments for the entities in a box of blocks.

    The arguments select the entities whose hitbox touches the box. Put
    them inside a selector: ``f"@a[{box_selector(a, b)}]"``. ``dx=0`` still
    means one block wide.

    Args:
        a: One corner of the box, as (x, y, z).
        b: The opposite corner. Both corners are in the box.

    Returns:
        The arguments, as ``x=..,y=..,z=..,dx=..,dy=..,dz=..``.
    """
    lo = [min(p, q) for p, q in zip(a, b, strict=True)]
    hi = [max(p, q) for p, q in zip(a, b, strict=True)]
    return (
        f"x={lo[0]},y={lo[1]},z={lo[2]},"
        f"dx={hi[0] - lo[0]},dy={hi[1] - lo[1]},dz={hi[2] - lo[2]}"
    )


def mmss_lines(source: str, objective: str, storage: str, path: str) -> list[str]:
    """
    Make the commands that turn a score in seconds into minutes and seconds.

    The commands write the compound ``{m, t, o}`` at *path* in *storage*:
    the minutes, and the tens and the ones of the seconds. A macro line can
    then show the time, such as ``$title @a actionbar "$(m):$(t)$(o)"``.

    The objective must hold the constants ``#60`` and ``#10`` (see
    :meth:`~mciwb.datapack.Pack.constants`). The commands use the fake
    players ``#mm.m``, ``#mm.s``, ``#mm.t`` and ``#mm.o`` in it.

    Args:
        source: The score holder whose score is the number of seconds.
        objective: The objective of that score.
        storage: The command storage to write to, such as ``"timer:pack"``.
        path: The path of the compound in the storage.

    Returns:
        The commands, in the order to run them.
    """
    o = objective
    store = f"execute store result storage {storage} {path}"
    return [
        f"scoreboard players operation #mm.m {o} = {source} {o}",
        f"scoreboard players operation #mm.m {o} /= #60 {o}",
        f"scoreboard players operation #mm.s {o} = {source} {o}",
        f"scoreboard players operation #mm.s {o} %= #60 {o}",
        f"scoreboard players operation #mm.t {o} = #mm.s {o}",
        f"scoreboard players operation #mm.t {o} /= #10 {o}",
        f"scoreboard players operation #mm.o {o} = #mm.s {o}",
        f"scoreboard players operation #mm.o {o} %= #10 {o}",
        f"{store}.m int 1 run scoreboard players get #mm.m {o}",
        f"{store}.t int 1 run scoreboard players get #mm.t {o}",
        f"{store}.o int 1 run scoreboard players get #mm.o {o}",
    ]


class Pack:
    """
    A datapack being built.

    It holds functions, the tags that run them on load and on every tick,
    loot tables, other tags, and the scoreboard objectives that its own
    load function makes. :meth:`~mciwb.datapack.Pack.files` gives the
    pack's files as text, :meth:`~mciwb.datapack.Pack.write` writes them,
    and :func:`~mciwb.datapack.install` writes them and loads them into a
    world.

    The pack has a load function of its own, ``<namespace>:_load``, which
    makes the objectives, sets the constants and writes the pack's stamp to
    the command storage :attr:`~mciwb.datapack.Pack.storage`.

    Args:
        name: The pack's folder in the world's ``datapacks`` folder. The
            game calls the pack ``file/<name>``.
        namespace: The namespace of the pack's functions and loot tables.
            Defaults to *name*.
        description: The description in ``pack.mcmeta``, which
            ``datapack list`` shows.
        stamp: A text that tells this build of the pack from any other.
            Defaults to the time now.

    Raises:
        PackError: If the name or the namespace has a character that the
            game does not allow (it allows ``a-z``, ``0-9``, ``_``, ``.``
            and ``-``).

    Example::

        from mciwb import datapack

        pack = datapack.Pack("lamps")
        pack.objectives({"lamps": "dummy"})
        on = pack.function("on", [datapack.fill((0, 70, 0), (4, 70, 4), "glowstone")])
        print(on)                          # lamps:on
        pack.write("/path/to/server/world/datapacks")
    """

    def __init__(
        self,
        name: str,
        namespace: str | None = None,
        description: str = "",
        stamp: str | None = None,
    ) -> None:
        namespace = name if namespace is None else namespace
        if not _NAMESPACE.match(name) or not _NAMESPACE.match(namespace):
            raise PackError(f"bad pack name or namespace: {name!r}, {namespace!r}")
        #: The pack's folder in the world's ``datapacks`` folder.
        self.name = name
        #: The namespace of the pack's functions and loot tables.
        self.namespace = namespace
        #: The description in ``pack.mcmeta``.
        self.description = description
        #: The text that the pack's load function writes to
        #: :attr:`~mciwb.datapack.Pack.storage`, so that
        #: :func:`~mciwb.datapack.install` can see that this build of the
        #: pack, and not an older one, loaded.
        self.stamp = stamp if stamp is not None else f"{time.time():.3f}"
        #: The lines of each function, by its path in the namespace.
        self.functions: dict[str, list[str]] = {}
        #: Each loot table, by its path in the namespace.
        self.loot_tables: dict[str, dict] = {}
        #: The values of each tag, by (registry, name).
        self.tags: dict[tuple[str, str], list[str]] = {}
        self._load: list[str] = []
        self._tick: list[str] = []
        self._objectives: dict[str, str] = {}
        self._constants: dict[str, set[int]] = {}

    # -- names ------------------------------------------------------------

    def id(self, path: str) -> str:
        """
        Get the full name of one of this pack's functions.

        Args:
            path: The function's path in the namespace, such as
                ``"door/open"``.

        Returns:
            The name, as ``<namespace>:<path>``, to use after ``function``.

        Raises:
            PackError: If the path has a character that the game does not
                allow.
        """
        if not _PATH.match(path):
            raise PackError(f"bad function name: {path!r}")
        return f"{self.namespace}:{path}"

    @property
    def storage(self) -> str:
        """
        The command storage that the pack's load function stamps:
        ``<namespace>:pack``.
        """
        return f"{self.namespace}:pack"

    # -- content ----------------------------------------------------------

    def function(
        self,
        path: str,
        lines: Iterable[str],
        *,
        load: bool = False,
        tick: bool = False,
    ) -> str:
        """
        Add a function.

        Each line is checked with :func:`~mciwb.datapack.check_line`.

        Args:
            path: The function's path in the namespace, such as
                ``"door/open"``.
            lines: The function's lines: commands with no leading slash,
                macro lines and ``#`` comments.
            load: Run the function on every ``reload`` and at server
                start, after the pack's own load function and the load
                functions added before it.
            tick: Run the function on every game tick, after the tick
                functions added before it.

        Returns:
            The function's full name, as ``<namespace>:<path>``.

        Raises:
            PackError: If a line or the path is bad, the function is
                already in the pack, it is called ``_load`` (the pack's
                own load function), or it has more than
                :data:`~mciwb.datapack.MAX_COMMANDS` commands.
        """
        name = self.id(path)
        if path in self.functions:
            raise PackError(f"function {name} defined twice")
        if path == "_load":
            raise PackError("_load is the pack's own load function")
        lines = list(lines)
        for n, line in enumerate(lines, 1):
            check_line(line, f"{name} line {n}")
        commands = sum(1 for line in lines if not line.startswith("#"))
        if commands > MAX_COMMANDS:
            raise PackError(f"{name} has {commands} commands (max {MAX_COMMANDS})")
        self.functions[path] = lines
        if load:
            self._load.append(name)
        if tick:
            self._tick.append(name)
        return name

    def loot_table(self, path: str, table: dict) -> str:
        """
        Add a loot table.

        It is written as ``data/<namespace>/loot_table/<path>.json``. The
        folder name is singular, as the function folder is.

        Args:
            path: The table's path in the namespace.
            table: The table, as the JSON that the game reads.

        Returns:
            The table's full name, as ``<namespace>:<path>``.

        Raises:
            PackError: If the path has a character that the game does not
                allow.
        """
        name = self.id(path)
        self.loot_tables[path] = table
        return name

    def tag(self, registry: str, name: str, values: Iterable[str]) -> str:
        """
        Add values to a tag of any namespace, the game's own included.

        The pack adds to the tag and replaces nothing in it. Calling this
        again for the same tag adds more values.

        Args:
            registry: The folder under ``tags`` that the tag is in, such
                as ``"entity_type"`` or ``"block"``. Not ``"function"``:
                the pack writes the load and tick tags itself.
            name: The tag's full name, such as ``"minecraft:raiders"``.
            values: The names to add to the tag.

        Returns:
            The tag as a command names it, such as ``"#minecraft:raiders"``.

        Raises:
            PackError: If the name or the registry is bad.
        """
        namespace, _, path = name.partition(":")
        if not _NAMESPACE.match(namespace) or not _PATH.match(path):
            raise PackError(f"bad tag name: {name!r}")
        if not _PATH.match(registry) or registry == "function":
            raise PackError(f"bad tag registry: {registry!r}")
        have = self.tags.setdefault((registry, name), [])
        have += [v for v in values if v not in have]
        return f"#{name}"

    def objectives(self, objectives: dict[str, str]) -> None:
        """
        Add scoreboard objectives for the pack's load function to make.

        Adding an objective that the world already has is harmless: the
        command fails and the objective keeps its scores.

        Args:
            objectives: The criterion of each objective, by its name. The
                criterion is usually ``"dummy"``.

        Raises:
            PackError: If a name is bad, or an objective already in the
                pack is given another criterion.
        """
        for name, criterion in objectives.items():
            if not _OBJECTIVE.match(name):
                raise PackError(f"bad objective name: {name!r}")
            if self._objectives.get(name, criterion) != criterion:
                raise PackError(f"objective {name} given two criteria")
            self._objectives[name] = criterion

    def constants(self, objective: str, *values: int) -> None:
        """
        Add constants for the pack's load function to set.

        ``scoreboard players operation`` takes no literal numbers, so each
        constant is the score of a fake player called ``#<value>``.

        Args:
            objective: The objective to hold the constants, which must
                already be in the pack.
            *values: The numbers.

        Raises:
            PackError: If the objective is not in the pack.
        """
        if objective not in self._objectives:
            raise PackError(f"constants in an unknown objective: {objective}")
        self._constants.setdefault(objective, set()).update(values)

    def setup_lines(self) -> list[str]:
        """
        Get the lines of the pack's own load function.

        Returns:
            The commands that make the objectives, set the constants and
            write the stamp.
        """
        lines = [
            f"scoreboard objectives add {name} {criterion}"
            for name, criterion in self._objectives.items()
        ]
        for objective, values in self._constants.items():
            lines += [
                f"scoreboard players set #{v} {objective} {v}" for v in sorted(values)
            ]
        stamp = json.dumps(self.stamp)
        lines.append(f"data modify storage {self.storage} stamp set value {stamp}")
        return lines

    def teardown_lines(self) -> list[str]:
        """
        Get the commands that remove what the pack's load function made.

        They remove the objectives, with every score in them, and the
        stamp. Run them over RCON or from a function.

        Returns:
            The commands.
        """
        lines = [f"scoreboard objectives remove {name}" for name in self._objectives]
        lines.append(f"data remove storage {self.storage} stamp")
        return lines

    # -- output -----------------------------------------------------------

    def files(self) -> dict[str, str]:
        """
        Get the files of the pack.

        The files are in a fixed order: ``pack.mcmeta``, the pack's own
        load function, the functions, the loot tables and the tags in the
        order they were added, then the load tag and (if any function
        ticks) the tick tag.

        Returns:
            The text of each file, by its path in the pack's folder.
        """
        meta = {
            "pack": {
                "description": self.description,
                "min_format": PACK_FORMAT,
                "max_format": PACK_FORMAT,
            }
        }
        out = {"pack.mcmeta": json.dumps(meta, indent=2) + "\n"}
        base = f"data/{self.namespace}/function"
        out[f"{base}/_load.mcfunction"] = "\n".join(self.setup_lines()) + "\n"
        for path, lines in self.functions.items():
            out[f"{base}/{path}.mcfunction"] = "\n".join(lines) + "\n"
        for path, table in self.loot_tables.items():
            out[f"data/{self.namespace}/loot_table/{path}.json"] = (
                json.dumps(table, indent=2) + "\n"
            )
        for (registry, name), values in self.tags.items():
            namespace, _, path = name.partition(":")
            out[f"data/{namespace}/tags/{registry}/{path}.json"] = (
                json.dumps({"replace": False, "values": values}, indent=2) + "\n"
            )
        tags = "data/minecraft/tags/function"
        load = [self.id("_load"), *self._load]
        out[f"{tags}/load.json"] = json.dumps({"values": load}, indent=2) + "\n"
        if self._tick:
            out[f"{tags}/tick.json"] = (
                json.dumps({"values": self._tick}, indent=2) + "\n"
            )
        return out

    def write(self, datapacks_dir: str | Path) -> Path:
        """
        Write the pack as ``<datapacks_dir>/<name>``.

        An older copy of this pack is replaced. Nothing else in the folder
        is touched.

        Args:
            datapacks_dir: The world's ``datapacks`` folder, which must
                exist.

        Returns:
            The pack's folder.

        Raises:
            PackError: If *datapacks_dir* is not a folder, or the pack's
                folder is there already and is not a datapack (see
                :func:`~mciwb.datapack.remove_folder`).
        """
        folder = pack_folder(datapacks_dir, self.name)
        remove_folder(folder)
        for path, text in self.files().items():
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")
        return folder


def pack_folder(datapacks_dir: str | Path, name: str) -> Path:
    """
    Get the folder of a pack in a world's ``datapacks`` folder.

    Args:
        datapacks_dir: The world's ``datapacks`` folder.
        name: The pack's name.

    Returns:
        The pack's folder, which need not exist.

    Raises:
        PackError: If *datapacks_dir* is not a folder, or the name is bad.
    """
    root = Path(datapacks_dir)
    if not root.is_dir():
        raise PackError(f"no such datapacks folder: {root}")
    if not _NAMESPACE.match(name):
        raise PackError(f"bad pack name: {name!r}")
    return root / name


def remove_folder(folder: Path) -> bool:
    """
    Delete a pack's folder, if it is there.

    Anything that is not a datapack's folder is refused, so that a wrong
    path cannot delete something else.

    Args:
        folder: The pack's folder.

    Returns:
        True if there was a folder to delete.

    Raises:
        PackError: If the folder is a symbolic link, or has no
            ``pack.mcmeta`` file. It is left alone.
    """
    if folder.is_symlink() or not folder.exists():
        if folder.is_symlink():
            raise PackError(f"{folder} is a link, not a pack folder")
        return False
    if not (folder / "pack.mcmeta").is_file():
        raise PackError(f"{folder} is not a datapack (no pack.mcmeta): left alone")
    shutil.rmtree(folder)
    return True


def _wait(world: CommandRunner, done: Callable[[], bool], tries: int = 40) -> bool:
    """poll ``done()``; the server may be paused with nobody online, and
    then finishes a reload only when made to tick"""
    for n in range(tries):
        if done():
            return True
        if n % 4 == 3:
            world.cmd("tick sprint 2")
        time.sleep(0.25)
    return done()


def enabled_packs(world: CommandRunner) -> list[str]:
    """
    List the data packs that are enabled in a world.

    Args:
        world: The world to ask, such as an :class:`~mciwb.Iwb`.

    Returns:
        The names of the enabled packs, as the game gives them: a pack in
        the world's ``datapacks`` folder is ``file/<name>``.
    """
    reply = world.cmd("datapack list enabled")
    return re.findall(r"\[([^\]\s]+)(?: \([^)]*\))?\]", reply)


def server_log(datapacks_dir: str | Path) -> Path | None:
    """
    Find the server's log from a world's ``datapacks`` folder.

    Args:
        datapacks_dir: The world's ``datapacks`` folder.

    Returns:
        The log, if it is where a plain server keeps it:
        ``logs/latest.log`` beside the world folder that holds
        *datapacks_dir*. Otherwise None.
    """
    log = Path(datapacks_dir).resolve().parent.parent / "logs" / "latest.log"
    return log if log.is_file() else None


def install(
    world: CommandRunner,
    pack: Pack,
    datapacks_dir: str | Path,
    log_file: str | Path | None = None,
) -> Path:
    """
    Write a pack into a world's ``datapacks`` folder and load it.

    The pack is written (replacing an older copy of it), the world is told
    to ``reload``, and the reload is checked: the game must have enabled
    the pack and run this build's load function, which is seen by the
    pack's stamp. That is polled for up to about 10 seconds. A pack that
    was disabled by hand is enabled, and given as long again.

    The game loads what it can of a pack and says nothing over RCON about
    the rest: a function with a bad line is left out, and the whole load or
    tick tag with it if the tag names it. Only the server's log tells, so
    it is read too, and any error in it that names this pack raises
    :exc:`~mciwb.datapack.PackError`.

    Args:
        world: The world to load the pack into, such as an
            :class:`~mciwb.Iwb`.
        pack: The pack.
        datapacks_dir: The world's ``datapacks`` folder. It must be a
            folder that this process can write, so the script runs where
            the world's files are.
        log_file: The server's log. By default it is found with
            :func:`~mciwb.datapack.server_log`. If there is no log, only
            the stamp is checked.

    Returns:
        The pack's folder.

    Raises:
        PackError: If the pack did not load whole. The message has the
            lines of the server's log that say why. The pack's folder
            stays in place.

    Example::

        from mciwb import datapack

        pack = datapack.Pack("hello")
        pack.function("hi", ["say hello"])
        datapack.install(world, pack, world.world_folder / "datapacks")
        world.cmd(f"function {pack.id('hi')}")
    """
    log = Path(log_file) if log_file else server_log(datapacks_dir)
    size = log.stat().st_size if log else 0
    folder = pack.write(datapacks_dir)
    world.cmd("reload")
    wanted = f'"{pack.stamp}"'

    def loaded() -> bool:
        return wanted in world.cmd(f"data get storage {pack.storage} stamp")

    ok = _wait(world, loaded)
    if not ok and f"file/{pack.name}" not in enabled_packs(world):
        # a new pack is enabled by reload; one disabled by hand is not
        world.cmd(f'datapack enable "file/{pack.name}"')
        ok = _wait(world, loaded)
    errors = []
    if log:
        marks = (f"{pack.namespace}:", f"file/{pack.name}")
        errors = [e for e in load_errors(log, size) if any(m in e for m in marks)]
    if errors or not ok:
        raise PackError(
            f"datapack {pack.name} did not load whole:\n  "
            + "\n  ".join(errors or ["its load function did not run: see the log"])
        )
    return folder


def uninstall(world: CommandRunner, pack: Pack, datapacks_dir: str | Path) -> bool:
    """
    Remove a pack from a world.

    The pack's objectives (with their scores) and its stamp are removed,
    its folder is deleted, and the world is told to ``reload``, so that
    its functions stop.

    Args:
        world: The world, such as an :class:`~mciwb.Iwb`.
        pack: The pack. It needs the same name, namespace and objectives
            as the one that was installed, but not its functions.
        datapacks_dir: The world's ``datapacks`` folder.

    Returns:
        True if there was a folder to delete.

    Raises:
        PackError: If *datapacks_dir* is not a folder, or the pack's
            folder is not a datapack (see
            :func:`~mciwb.datapack.remove_folder`).
    """
    for line in pack.teardown_lines():
        world.cmd(line)
    removed = remove_folder(pack_folder(datapacks_dir, pack.name))
    world.cmd("reload")

    def gone() -> bool:
        return f"file/{pack.name}" not in world.cmd("datapack list")

    _wait(world, gone)
    return removed


def load_errors(log_file: str | Path, since: int = 0) -> list[str]:
    """
    Find the data pack problems that a server's log reports.

    These are a function that did not parse, and a tag that names a
    function that is missing. Every line at the ``ERROR`` level counts,
    whatever it is about.

    Args:
        log_file: The server's log.
        since: The byte of the log to read from. Take the log's size
            before the ``reload``, to see only what that reload reported.

    Returns:
        The lines of the log that report a problem.
    """
    with open(log_file, "rb") as f:
        f.seek(since)
        text = f.read().decode("utf-8", "replace")
    marks = ("Failed to load function", "Couldn't load tag", "Failed to load")
    return [
        line
        for line in text.splitlines()
        if "/ERROR]" in line or any(m in line for m in marks)
    ]
