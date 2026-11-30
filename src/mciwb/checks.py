"""
A small harness for the checks of a large build, and the checks that any
build with a datapack needs.

A check is a function that returns a list of the problems it found, each a
line of text: an empty list is a pass. Checks are kept in a dict, by name,
in the order to run them. :func:`~mciwb.checks.run_checks` runs them and
:func:`~mciwb.checks.report` prints a ``PASS`` or ``FAIL`` line for each.
Import the module by name, as none of it is in :mod:`mciwb.imports`::

    import sys

    from mciwb import checks, datapack

    pack = datapack.Pack("demo")
    pack.function("tick", ["setblock 0 64 0 minecraft:stone"], tick=True)
    files = pack.files()

    CHECKS = {
        "functions": lambda: checks.function_problems(files),
        "names": lambda: checks.name_problems(checks.pack_functions(files)),
        "doors": checks.todo("the doors open and shut"),
    }

    wanted = checks.selected(CHECKS)        # CHECKS=functions,names
    results = checks.run_checks(CHECKS, wanted=wanted)
    if not checks.report(results, checks.todos(CHECKS, wanted)):
        sys.exit(1)

There are two kinds of check, and :func:`~mciwb.checks.run_checks` serves
both:

- An offline check needs no server. It looks at the datapack's files, or
  at the commands of a build that ran against :class:`~mciwb.fake.FakeClient`.
  The pack checks here are of this kind.
- A live check works something in the world over RCON, with
  :mod:`mciwb.commands`, and reads what happened.
  :func:`~mciwb.checks.expect` records a reading that is not what it
  should be.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from typing import Any

from mciwb.commands import MAX_RCON_COMMAND
from mciwb.datapack import PackError, check_line
from mciwb.item import MINECRAFT_VERSION, Item

__all__ = [
    "Check",
    "expect",
    "function_problems",
    "line_problems",
    "long_commands",
    "name_problems",
    "names_in",
    "pack_functions",
    "report",
    "run_checks",
    "selected",
    "todo",
    "todos",
]

#: The type of a check. It is a function that returns the problems it found,
#: each a line of text, and an empty list is a pass. A check takes whatever
#: arguments :func:`~mciwb.checks.run_checks` is given for it.
Check = Callable[..., list[str]]


# ---------------------------------------------------------------- the harness


def expect(problems: list[str], what: str, got: Any, want: Any) -> None:
    """
    Record a problem if a reading is not what it should be.

    Args:
        problems: The list of problems that the check will return. A line
            is added to it if *got* is not equal to *want*.
        what: What was read, to start the line.
        got: The value that was read.
        want: The value that it should be.

    >>> from mciwb.checks import expect
    >>> problems = []
    >>> expect(problems, "the door's score", 1, 1)
    >>> expect(problems, "the lamp's score", 0, 1)
    >>> problems
    ["the lamp's score: read 0, expected 1"]
    """
    if got != want:
        problems.append(f"{what}: read {got}, expected {want}")


def todo(what: str) -> Check:
    """
    Make a place-holder for a check that is not written yet.

    :func:`~mciwb.checks.run_checks` does not run it, and
    :func:`~mciwb.checks.report` lists it as ``TODO``: neither a pass nor
    a failure.

    Args:
        what: What the check will check, for the ``TODO`` line.

    Returns:
        A check with *what* as its ``todo`` attribute. It raises
        NotImplementedError if it is called.
    """

    def check(*args: Any) -> list[str]:
        raise NotImplementedError(what)

    check.todo = what  # type: ignore[attr-defined]
    return check


def todos(
    checks: Mapping[str, Check], wanted: Iterable[str] | None = None
) -> dict[str, str]:
    """
    Find the checks that are not written yet.

    Args:
        checks: The checks, by name.
        wanted: The names to look at, or None for all of them.

    Returns:
        What each place-holder made by :func:`~mciwb.checks.todo` will
        check, by name.
    """
    names = None if wanted is None else set(wanted)
    return {
        name: check.todo  # type: ignore[attr-defined]
        for name, check in checks.items()
        if hasattr(check, "todo") and (names is None or name in names)
    }


def selected(
    known: Iterable[str] | None = None,
    env: str = "CHECKS",
    groups: Mapping[str, Iterable[str]] | None = None,
) -> list[str] | None:
    """
    Read the names of the checks to run from an environment variable.

    The variable holds names with commas between them, as in
    ``CHECKS=layout,names python verify.py``.

    Args:
        known: The names of every check there is. A name in the variable
            that is not one of them stops the program.
        env: The name of the environment variable.
        groups: Names that stand for several checks: each is replaced by
            its checks' names.

    Returns:
        The names, or None if the variable is not set or is empty: run
        every check.

    Raises:
        SystemExit: If *known* is given and a name is not in it. The
            message lists the names there are.
    """
    named = os.environ.get(env)
    if not named:
        return None
    wanted: list[str] = []
    for name in named.split(","):
        wanted += list(groups[name]) if groups and name in groups else [name]
    if known is not None:
        known = list(known)
        if unknown := [name for name in wanted if name not in known]:
            raise SystemExit(f"unknown checks {unknown}: choose from {known}")
    return wanted


def _failed(error: BaseException) -> str:
    return f"the check failed to run: {error!r}"


def run_checks(
    checks: Mapping[str, Check],
    *args: Any,
    wanted: Iterable[str] | None = None,
    catch: type[BaseException] | tuple[type[BaseException], ...] = Exception,
    failed: Callable[[BaseException], str] = _failed,
    around: Callable[[], AbstractContextManager[Any]] | None = None,
    announce: bool = False,
) -> dict[str, list[str]]:
    """
    Run checks, and collect the problems that each one found.

    A check that raises an exception of the *catch* types has failed, with
    one problem that says so, and the rest still run. The place-holders
    made by :func:`~mciwb.checks.todo` are not run.

    Args:
        checks: The checks, by name. They run in the dict's order.
        *args: The arguments that every check is called with. Live checks
            usually take one, the object that holds the build's state.
        wanted: The names of the checks to run, or None for all of them
            (see :func:`~mciwb.checks.selected`).
        catch: The exceptions that make a check a failure. Any other
            exception stops the run. Use ``SystemExit`` for checks that
            run a build which may refuse to start.
        failed: Makes the problem line from a caught exception.
        around: Called for each check, to make a context manager that the
            check runs inside. Use it to put back, after each check, what
            the check may have changed. An exception from it counts as
            the check's.
        announce: Print ``-- name`` before each check, for checks that
            print as they go or take a long time.

    Returns:
        The problems of each check that ran, by name. An empty list is a
        pass.

    >>> from mciwb.checks import run_checks
    >>> def broken():
    ...     raise ValueError("no")
    >>> run_checks({"sums": lambda: [], "broken": broken})
    {'sums': [], 'broken': ["the check failed to run: ValueError('no')"]}
    """
    names = None if wanted is None else set(wanted)
    results: dict[str, list[str]] = {}
    for name, check in checks.items():
        if hasattr(check, "todo") or (names is not None and name not in names):
            continue
        if announce:
            print(f"-- {name}", flush=True)
        try:
            if around is None:
                results[name] = check(*args)
            else:
                with around():
                    results[name] = check(*args)
        except catch as e:
            results[name] = [failed(e)]
    return results


def report(
    results: Mapping[str, list[str]], todos: Mapping[str, str] | None = None
) -> bool:
    """
    Print the result of each check, and how many passed.

    Each check has a ``PASS`` or ``FAIL`` line, with its problems under a
    ``FAIL``. Then each check not written yet has a ``TODO`` line, and the
    last line is the count, such as ``3/4 checks passed``. A ``TODO`` is
    not counted.

    Args:
        results: The problems of each check, by name, from
            :func:`~mciwb.checks.run_checks`.
        todos: What each check not written yet will check, by name, from
            :func:`~mciwb.checks.todos`.

    Returns:
        True if every check passed.
    """
    for name, problems in results.items():
        print(("FAIL " if problems else "PASS ") + name)
        for problem in problems:
            print(f"     {problem}")
    for name, what in (todos or {}).items():
        print(f"TODO {name}: {what}")
    passed = sum(not problems for problems in results.values())
    print(f"{passed}/{len(results)} checks passed")
    return passed == len(results)


# ------------------------------------------------------------ checks of a pack


def pack_functions(files: Mapping[str, str]) -> dict[str, list[str]]:
    """
    Find the functions in a datapack's files.

    Args:
        files: The pack's files, as path in the pack -> text: what
            :meth:`mciwb.datapack.Pack.files` returns.

    Returns:
        The command lines of each function, by its id
        (``namespace:path``). Empty lines and comments are left out.
    """
    found = {}
    for path, text in files.items():
        if m := re.fullmatch(r"data/([^/]+)/function/(.+)\.mcfunction", path):
            found[f"{m.group(1)}:{m.group(2)}"] = [
                line.strip()
                for line in text.splitlines()
                if line.strip() and not line.lstrip().startswith("#")
            ]
    return found


def line_problems(files: Mapping[str, str]) -> list[str]:
    """
    Check every line of every function of a datapack.

    The game leaves out a whole function that has one line it cannot
    read, and says so only in the server's log.

    Args:
        files: The pack's files, as path in the pack -> text.

    Returns:
        What :func:`mciwb.datapack.check_line` found wrong, with the file
        and the line number of each.
    """
    problems = []
    for path, text in files.items():
        if path.endswith(".mcfunction"):
            for n, line in enumerate(text.splitlines(), 1):
                try:
                    check_line(line, f"{path} line {n}")
                except PackError as e:
                    problems.append(str(e))
    return problems


def function_problems(files: Mapping[str, str]) -> list[str]:
    """
    Check that a datapack's files read, and that its function names resolve.

    The pack must have a ``pack.mcmeta`` that is JSON with a ``pack``
    entry, and at least one function. Every function tag must be JSON
    whose ``values`` name functions of the pack. Every function that a
    line calls with ``function`` must be in the pack. A call of a tag
    (``function #name``) is not followed.

    Args:
        files: The pack's files, as path in the pack -> text.

    Returns:
        The problems found.
    """
    problems = []
    try:
        json.loads(files["pack.mcmeta"])["pack"]
    except (KeyError, ValueError) as e:
        problems.append(f"pack.mcmeta: {e!r}")
    funcs = pack_functions(files)
    if not funcs:
        problems.append("no functions")
    for path, text in files.items():
        if not re.fullmatch(r"data/[^/]+/tags/function/.+\.json", path):
            continue
        try:
            values = json.loads(text)["values"]
        except (KeyError, ValueError) as e:
            problems.append(f"{path}: {e!r}")
            continue
        for value in values:
            name = value if isinstance(value, str) else value.get("id")
            if name not in funcs:
                problems.append(f"{path}: no function {name}")
    for name, lines in funcs.items():
        for n, line in enumerate(lines, 1):
            for called in re.findall(
                r"\bfunction (#?[a-z0-9_.-]+:[a-z0-9_./-]+)", line
            ):
                if not called.startswith("#") and called not in funcs:
                    problems.append(f"{name} line {n}: no function {called}")
    return problems


# where a command names a block or an item: the argument after these
_NAMED = (
    re.compile(r"\bsetblock(?: \S+){3} (\S+)"),
    re.compile(r"\bfill(?: \S+){6} (\S+)"),
    re.compile(r"\bfill(?: \S+){6} \S.* replace (\S+)"),
    re.compile(r"\b(?:if|unless) block(?: \S+){3} (\S+)"),
    re.compile(r"(?<!effect )\bgive (?:@\w(?:\[[^\]]*\])?|\w+) (\S+)"),
)


def names_in(command: str) -> set[str]:
    """
    Find the blocks and items that a command names.

    It looks at ``setblock``, ``fill`` (and what it replaces), ``if
    block``, ``unless block`` and ``give``, anywhere in the command.
    Block states and NBT are taken off, and tags (``#minecraft:stairs``)
    are left out.

    Args:
        command: The command.

    Returns:
        The names, each with its namespace, as :class:`~mciwb.item.Item`
        has them.

    >>> from mciwb.checks import names_in
    >>> sorted(names_in("execute if block 1 2 3 chest run setblock 1 3 3 torch"))
    ['minecraft:chest', 'minecraft:torch']
    """
    found = set()
    for pattern in _NAMED:
        for arg in pattern.findall(command):
            name = arg.partition("[")[0].partition("{")[0]
            if name and not name.startswith("#"):
                found.add(name if ":" in name else f"minecraft:{name}")
    return found


def name_problems(commands: Mapping[str, Iterable[str]]) -> list[str]:
    """
    Check that every block and item that some commands name exists.

    A name is good if :class:`~mciwb.item.Item` has it: the blocks and
    items of the Minecraft release that mciwb supports. The game refuses
    a command with any other name, and in a function that leaves the
    whole function out.

    Args:
        commands: The commands, as where they are from -> the commands,
            for example the result of
            :func:`~mciwb.checks.pack_functions`, with the commands that a
            build sent under a name such as ``"the build"``.

    Returns:
        A problem for each unknown name, which says the first place it was
        found in.
    """
    known = {str(item.value) for item in Item}
    unknown: dict[str, str] = {}
    for source, lines in commands.items():
        for line in lines:
            for name in names_in(line) - known:
                unknown.setdefault(name, source)
    return [
        f"{name} (in {source}) is not in Minecraft {MINECRAFT_VERSION}"
        for name, source in sorted(unknown.items())
    ]


def long_commands(commands: Iterable[str], limit: int = MAX_RCON_COMMAND) -> list[str]:
    """
    Check that no command is too long to send over RCON.

    Run it on the commands that a build sent to a
    :class:`~mciwb.fake.FakeClient` (its ``commands``): commands sent with
    the client's own methods are not stopped by the length check of
    :func:`mciwb.commands.cmd`.

    Args:
        commands: The commands.
        limit: The longest command allowed, in bytes.

    Returns:
        A problem for each command that is longer, with its length and how
        it starts.
    """
    return [
        f"command of {len(c.encode())} bytes: {c[:60]}..."
        for c in commands
        if len(c.encode()) > limit
    ]
