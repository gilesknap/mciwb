"""
The mciwb command line interface
"""

import importlib
import re
import runpy
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Annotated

import typer
from IPython.terminal.embed import InteractiveShellEmbed
from mcipc.rcon.errors import check_result
from mcipc.rcon.exceptions import CommandError
from rcon.exceptions import WrongPassword

from mciwb import __version__, commands, imports
from mciwb import undo as undo_module
from mciwb.backup import Backup
from mciwb.builders import BuildError
from mciwb.geometry import Vec3, Volume

# these are imported only for use in iPython without needing a manual import
# so I allow import * here to avoid repetition of imports.py
from mciwb.imports import *  # noqa: F401, F403
from mciwb.iwb import Iwb
from mciwb.lock import LockError, run_lock
from mciwb.logging import exception_handler, init_logging, log
from mciwb.render import VIEWS, render, scan
from mciwb.server import (
    HOST,
    MINECRAFT_VERSION,
    PASSWORD_ENV,
    MinecraftServer,
    PodmanNotAvailableError,
    backup_folder_default,
    def_pass,
    def_port,
    def_world_type,
    default_password,
    default_server_folder,
    server_name,
)
from mciwb.threads import Client, set_client

cli = typer.Typer(add_completion=False)

PasswordOption = Annotated[
    str | None,
    typer.Option(
        "--password",
        "--passwd",
        help=(
            "the RCON password, which other users can see with ps: prefer "
            f"--password-file or ${PASSWORD_ENV} "
            f"[default: ${PASSWORD_ENV}, else {def_pass}]"
        ),
        show_default=False,
    ),
]
PasswordFileOption = Annotated[
    Path | None,
    typer.Option(
        "--password-file",
        "--passwd-file",
        help=(
            "a file holding the RCON password on its first line; "
            "make it private with chmod 600"
        ),
        show_default=False,
        # _password reports a file that it cannot read
        readable=False,
    ),
]

#: the environment variable that holds the default of --lock
LOCK_ENV = "MCIWB_LOCK"

LockOption = Annotated[
    Path | None,
    typer.Option(
        "--lock",
        envvar=LOCK_ENV,
        help=(
            "a lock file to hold for the whole command, waiting until it is "
            "free, so that one run at a time changes the world. It only "
            "serialises runs from this machine"
        ),
        show_default=False,
    ),
]


def _hold_lock(stack: ExitStack, lock: Path | None) -> None:
    """
    Hold the lock file, if one was given, until *stack* closes: wait for
    another run that holds it, or exit with an error if it cannot be locked
    """
    if lock is None:
        return
    try:
        stack.enter_context(run_lock(lock))
    except LockError as e:
        log.error(e)
        raise typer.Exit(1) from None


def _password(password: str | None, password_file: Path | None) -> str:
    """
    The RCON password from, in order: --password, --password-file, the
    MCIWB_PASSWORD environment variable, or the default. Exit with an error if
    the file cannot be read. The password itself is never logged.
    """
    if password is not None:
        if password_file is not None:
            log.warning("--password overrides --password-file")
        return password
    if password_file is not None:
        try:
            text = password_file.read_text(encoding="utf-8-sig")  # drop a BOM
        except OSError as e:
            log.error(f"cannot read the password file {password_file}: {e.strerror}")
            raise typer.Exit(1) from None
        except UnicodeDecodeError:
            log.error(f"the password file {password_file} is not UTF-8 text")
            raise typer.Exit(1) from None
        lines = text.splitlines()
        if not lines or not lines[0]:
            log.error(f"the password file {password_file} has no password")
            raise typer.Exit(1)
        return lines[0]
    return default_password()


def version_callback(value: bool):
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@cli.callback()
def main(
    version: bool | None = typer.Option(
        None,
        "--version",
        callback=version_callback,
        is_eager=True,
        help="Print the version of mciwb and exit",
    ),
):
    """Minecraft Interactive World Builder"""


@cli.command()
def shell(
    server: str = HOST,
    port: int = def_port,
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    player: str = "",
    debug: bool = False,
    test: bool = False,
):
    """
    Start an interactive iPython shell with a predefined world object
    connected to your Minecraft server.
    """
    init_logging(debug)

    sys.path.append(".")

    world = _connect(server, port, _password(password, password_file), player)

    log.info("######### Starting Interactive Session ##########\n")

    shell = InteractiveShellEmbed.instance()
    # Prepare IPython shell with auto-reload so user code edits work immediately
    shell.run_line_magic("load_ext", "autoreload")
    shell.run_line_magic("autoreload", "2")
    # Also suppress traceback to avoid intimidating novice programmers
    ipython = shell.get_ipython()
    # monkey patch IPython's private traceback hook
    ipython._showtraceback = exception_handler  # type: ignore # noqa: SLF001

    if test:
        # for testing just report the world object state
        print(world)
    else:
        # enter iPython shell until users exits
        shell(colors="neutral")

    # Terminate all threads after interactive session exits
    world.stop()


def _connect(server: str, port: int, passwd: str, player: str) -> Iwb:
    """Connect to the server and optionally add a player, or exit on failure"""
    world = None
    try:
        world = Iwb(server, port, passwd)

        if player:
            world.add_player(player)
    except ConnectionRefusedError:
        log.error(f"Could not connect to server {server}:{port}")
        raise typer.Exit(1) from None
    except WrongPassword:
        log.error(f"Wrong RCON password for server {server}:{port}")
        raise typer.Exit(1) from None
    except Exception:
        if world:
            world.stop()
        log.error("Failed to start world")
        log.debug("", exc_info=True)
        raise typer.Exit(1) from None
    return world


@cli.command()
def run(
    script: Annotated[
        Path,
        typer.Argument(
            help=(
                "the Python script to run, or MODULE:FUNCTION for a function "
                "with no arguments, e.g. mciwb.demo.snowball:main"
            )
        ),
    ],
    server: str = HOST,
    port: int = def_port,
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    player: str = "",
    lock: LockOption = None,
    debug: bool = False,
    snapshot: Annotated[
        tuple[int, int, int, int, int, int] | None,
        typer.Option(
            help="snapshot the region X1 Y1 Z1 X2 Y2 Z2 first, for mciwb undo",
            show_default=False,
        ),
    ] = None,
    folder: Annotated[
        Path | None,
        typer.Option(
            help=(
                "the server folder, as for mciwb start, for --snapshot to "
                "read the world files; it also sets world.world_folder for "
                "the script (default: ~/mciwb-server, if that is where the "
                "server is)"
            ),
            show_default=False,
        ),
    ] = None,
):
    """
    Run a Python build script against your Minecraft server, then exit.

    The script runs with the same names available as in `mciwb shell`: a
    `world` object connected to the server, plus everything in mciwb.imports
    (Item, Vec3, Direction, polygon ...). Background monitors are stopped
    when the script ends.

    With --lock, the run waits for any other run that holds the same lock
    file, and holds it until the script ends.
    """
    init_logging(debug)

    # not a file: MODULE:FUNCTION names a function to call
    module, _, function = str(script).partition(":")
    is_function = function.isidentifier() and bool(
        re.fullmatch(r"[A-Za-z_][\w.]*", module)
    )
    if not script.is_file() and not is_function:
        log.error(f"{script} not found")
        raise typer.Exit(1)
    # let the script import modules that sit beside it
    sys.path.insert(0, str(script.resolve().parent))

    passwd = _password(password, password_file)
    with ExitStack() as stack:
        # wait for the lock before connecting, not with a connection open
        _hold_lock(stack, lock)
        world = _connect(server, port, passwd, player)
        namespace = {name: getattr(imports, name) for name in imports.__all__}
        namespace["world"] = world
        try:
            if folder is not None:
                world.world_folder = folder / "world"
            if snapshot:
                _snapshot(world, list(snapshot), "")
            if script.is_file():
                runpy.run_path(str(script), init_globals=namespace, run_name="__main__")
            else:
                getattr(importlib.import_module(module), function)()
        finally:
            world.stop()


def _is_error(reply: str) -> bool:
    """Whether a reply is an error message that mciwb recognises"""
    # the server ends every command that it could not parse with this mark
    if reply.rstrip().endswith("<--[HERE]"):
        return True
    try:
        # the errors that Client.run raises an exception for
        check_result(reply)
    except CommandError:
        return True
    return False


@cli.command("cmd")
def cmd(
    command: Annotated[
        list[str],
        typer.Argument(
            help="a console command with no leading slash; quote each one",
            show_default=False,
        ),
    ],
    server: str = HOST,
    port: int = def_port,
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    lock: LockOption = None,
    debug: bool = False,
):
    """
    Send console commands to your Minecraft server and print each reply.

    Each argument is one command, sent in order over RCON, e.g.
    `mciwb cmd "time set day" "say hello"`. A reply is printed as the server
    sent it, also when it is an error message. A command that is too long
    for RCON is not sent, and stops the rest.

    The exit code is 1 if a reply is an error message that mciwb recognises:
    a command that the server could not parse (an unknown or incomplete
    command, an incorrect argument, an unknown block; these replies end with
    `<--[HERE]`), or "No player was found". The commands after it are still
    sent. Other failures, such as "That position is not loaded", are not
    recognised, and exit with 0: read the replies.
    """
    init_logging(debug)

    passwd = _password(password, password_file)
    with ExitStack() as stack:
        _hold_lock(stack, lock)
        client = Client(server, port, passwd=passwd)
        try:
            client.connect(True)
        except OSError:
            log.error(f"Could not connect to server {server}:{port}")
            raise typer.Exit(1) from None
        except WrongPassword:
            client.close()
            log.error(f"Wrong RCON password for server {server}:{port}")
            raise typer.Exit(1) from None
        stack.callback(client.close)
        set_client(client)
        failed = False
        try:
            for one in command:
                reply = commands.cmd(one, raw=True)
                typer.echo(reply)
                failed = failed or _is_error(reply)
        except ValueError as e:
            log.error(e)
            raise typer.Exit(1) from None
        if failed:
            raise typer.Exit(1)


@cli.command()
def start(
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    world_type: str = def_world_type,
    server_name: str = server_name,
    folder: Path = default_server_folder,
    port: int = def_port,
    minecraft_version: str = MINECRAFT_VERSION,
    debug: bool = False,
):
    """
    Start a minecraft server in the background. Default options automatically
    work with `mciwb shell`.

    The server runs the Minecraft Java Edition release given by
    --minecraft-version. Your Minecraft client must use the same release.

    If the server's container already exists, it is started with the
    settings that it was created with. Run `mciwb stop` first to change them.
    """
    init_logging(debug)
    password = _password(password, password_file)

    if folder.exists():
        if not folder.is_dir():
            log.error(f"{folder} is not a directory")
            raise typer.Exit(1)
        else:
            log.info(f"Launching existing Minecraft server in {folder}")
    else:
        log.info(f"Creating new Minecraft server in {folder}")

    server = MinecraftServer(
        server_name,
        port,
        password,
        folder,
        world_type,
        version=minecraft_version,
    )
    try:
        server.create()
    except PodmanNotAvailableError as e:
        log.error(e)
        raise typer.Exit(1) from e
    except WrongPassword:
        log.error(
            f"Minecraft Server '{server_name}' rejected the RCON password. "
            f"Check rcon.password in {server.server_folder}/server.properties."
        )
        raise typer.Exit(1) from None


@cli.command()
def stop(
    server_name: str = server_name,
    debug: bool = False,
):
    """
    Stop the minecraft server started by `mciwb start` and remove its container.

    The server folder and its world are kept, so `mciwb start` with the same
    --folder brings the world back in a new container.
    """
    init_logging(debug)

    try:
        MinecraftServer.stop_named(server_name)
    except PodmanNotAvailableError as e:
        log.error(e)
        raise typer.Exit(1) from e


@cli.command()
def backup(
    folder: Path = default_server_folder,
    backup_name: str = "",
    backup_folder: Path = backup_folder_default,
    port: int = def_port,
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    debug: bool = False,
):
    """
    Backup the current state of the world.

    If the server is running, it saves the world to disk and pauses saving
    while the backup is made. Use the --port and --password that you gave to
    `mciwb start`.
    """
    init_logging(debug)

    backup = Backup(world_folder=folder / "world", backup_folder=backup_folder)
    client, wrong_password = _rcon_client(port, _password(password, password_file))
    if wrong_password:
        log.warning(
            f"wrong RCON password for {HOST}:{port}: copying the world files "
            "without asking the server to save them first"
        )
    try:
        if client:
            set_client(client)
        backup.backup(running=client is not None, name=backup_name)
    except ValueError as e:
        log.error(e)
        raise typer.Exit(1) from None
    finally:
        if client:
            client.close()


def _rcon_client(port: int, password: str) -> tuple[Client | None, bool]:
    """
    Connect to a running server. Return the client, or None if there is no
    server or the password is wrong, and whether the password was wrong (for
    the caller to report: there is a server, but it was not asked to save)
    """
    client = Client(HOST, port, passwd=password, timeout=10)
    try:
        client.connect(True)
    except WrongPassword:
        client.close()
        return None, True
    except Exception as e:
        log.debug(f"no server on {HOST}:{port}: {e!r}")
    else:
        # the timeout is only for the probe: save-all flush on a large world
        # can take longer, so wait for commands as long as they need (rcon
        # types the timeout as float, but the socket accepts None)
        client.timeout = None  # pyright: ignore[reportAttributeAccessIssue]
        return client, False
    client.close()
    return None, False


@cli.command()
def restore(
    backup_name: str = typer.Argument("", help="defaults to the latest backup"),
    debug: bool = False,
    folder: Path = default_server_folder,
    backup_folder: Path = backup_folder_default,
    server_name: str = server_name,
    port: int = def_port,
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    world_type: str = def_world_type,
    minecraft_version: str = MINECRAFT_VERSION,
    keep_old: bool = typer.Option(
        False, help="keep the replaced world folder as <folder>/world-old"
    ),
):
    """
    Restore the world from a backup, stopping and restarting the server.

    Use the same options that you gave to `mciwb start`.
    """
    init_logging(debug)
    password = _password(password, password_file)

    backup = Backup(world_folder=folder / "world", backup_folder=backup_folder)
    # check the backup exists before taking the server down
    try:
        rfile = backup.find(backup_name)
    except ValueError as e:
        log.error(e)
        raise typer.Exit(1) from None

    stop(server_name=server_name, debug=debug)
    backup.restore(name=rfile.name, backup=keep_old)
    start(
        password=password,
        world_type=world_type,
        server_name=server_name,
        folder=folder,
        port=port,
        minecraft_version=minecraft_version,
        debug=debug,
    )


@cli.command(
    "render",
    # let corners have negative coordinates, e.g. 632 73 -1658
    context_settings={"ignore_unknown_options": True},
)
def render_cmd(
    corners: Annotated[
        list[int] | None,
        typer.Argument(
            help="two opposite corners of the region: X1 Y1 Z1 X2 Y2 Z2",
            show_default=False,
        ),
    ] = None,
    centre: Annotated[
        tuple[int, int, int] | None,
        typer.Option(help="the centre of the region, with --size", show_default=False),
    ] = None,
    size: Annotated[
        tuple[int, int, int] | None,
        typer.Option(help="the size of the region in blocks, with --centre"),
    ] = None,
    view: Annotated[
        list[str] | None,
        typer.Option(help=f"repeat for several views: {', '.join(VIEWS)}"),
    ] = None,
    output: Annotated[Path, typer.Option(help="the PNG file to write")] = Path(
        "render.png"
    ),
    scale: Annotated[
        int | None, typer.Option(help="pixels per block (default: automatic)")
    ] = None,
    labels: Annotated[
        bool, typer.Option(help="add titles and world coordinate labels")
    ] = True,
    folder: Annotated[
        Path, typer.Option(help="the server folder, as for mciwb start")
    ] = default_server_folder,
    rcon: Annotated[
        bool, typer.Option(help="read blocks over RCON, not from the world files")
    ] = False,
    port: int = def_port,
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    debug: bool = False,
):
    """
    Render a region of the world to a PNG image, to see what you built.

    Give the region as two corners, or as --centre and --size. Blocks are
    read from the world files in --folder (after asking a running server to
    save), or over RCON one block at a time (with --rcon, or when --folder
    has no world): use the --port and --password that you gave to
    `mciwb start`.
    """
    init_logging(debug)

    try:
        vol = _region(corners, centre, size)
        views = view or ["top", "iso"]
        unknown = [v for v in views if v not in VIEWS]
        if unknown:
            raise ValueError(f"unknown view {unknown[0]}, use {', '.join(VIEWS)}")
    except ValueError as e:
        log.error(e)
        raise typer.Exit(1) from None

    client, wrong_password = _rcon_client(port, _password(password, password_file))
    world_folder = None if rcon else folder / "world"
    if client is None and world_folder and (world_folder / "level.dat").exists():
        # unlike backup, render expects a running server: without one the
        # world files may be minutes behind what was just built
        if wrong_password:
            problem, options = "wrong RCON password for", "--password"
        else:
            problem, options = "no server on", "--port/--password"
        log.warning(
            f"{problem} {HOST}:{port}: reading the world files without "
            "asking the server to save, so recent changes may be missing; "
            f"pass the {options} of mciwb start"
        )
    elif wrong_password:
        log.warning(f"wrong RCON password for {HOST}:{port}")
    try:
        grid = scan(vol, world_folder, client)
    except ValueError as e:
        log.error(e)
        raise typer.Exit(1) from None
    finally:
        if client:
            client.close()

    render(grid, views, scale, labels).save(output)
    log.info(f"rendered {', '.join(views)} of {vol.start} to {vol.end} to {output}")


def _region(
    corners: list[int] | None,
    centre: tuple[int, int, int] | None,
    size: tuple[int, int, int] | None,
) -> Volume:
    """the region given to mciwb render, as corners or centre and size"""
    if corners:
        if len(corners) != 6 or centre or size:
            raise ValueError(
                "give two corners X1 Y1 Z1 X2 Y2 Z2, or --centre and --size"
            )
        return Volume.from_corners(Vec3(*corners[:3]), Vec3(*corners[3:]))
    if centre is None or size is None:
        raise ValueError("give two corners X1 Y1 Z1 X2 Y2 Z2, or --centre and --size")
    if min(size) < 1:
        raise ValueError(f"--size must be at least 1 in each direction, not {size}")
    start = Vec3(*centre) - Vec3(*size) // 2
    return Volume.from_corners(start, start + Vec3(*size) - 1)


def _snapshot(world: Iwb, corners: list[int], name: str) -> None:
    """Snapshot the region between two corners, or exit with the error"""
    try:
        if len(corners) != 6:
            raise ValueError("give two corners X1 Y1 Z1 X2 Y2 Z2")
        world.snapshot(Vec3(*corners[:3]), Vec3(*corners[3:]), name or None)
    except ValueError as e:
        log.error(e)
        raise typer.Exit(1) from None


FolderOption = Annotated[
    Path | None,
    typer.Option(
        help=(
            "the server folder, as for mciwb start, to read the world files "
            "(default: ~/mciwb-server, if that is where the server is)"
        ),
        show_default=False,
    ),
]


def _connect_world(server: str, port: int, passwd: str, folder: Path | None) -> Iwb:
    """Connect for a snapshot or an undo, with the world files of --folder"""
    world = _connect(server, port, passwd, "")
    if folder is not None:
        world.world_folder = folder / "world"
    return world


@cli.command(
    "snapshot",
    # let corners have negative coordinates, e.g. 632 73 -1658
    context_settings={"ignore_unknown_options": True},
)
def snapshot_cmd(
    corners: Annotated[
        list[int],
        typer.Argument(
            help="two opposite corners of the region: X1 Y1 Z1 X2 Y2 Z2",
            show_default=False,
        ),
    ],
    name: Annotated[
        str, typer.Option(help="a name for the snapshot (default: the date and time)")
    ] = "",
    folder: FolderOption = None,
    server: str = HOST,
    port: int = def_port,
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    lock: LockOption = None,
    debug: bool = False,
):
    """
    Save a region of the world to ~/mciwb-snapshots, for `mciwb undo`.

    Do this before a build that could spoil the region. With the world files
    on this machine (see --folder) every block state is saved; otherwise the
    blocks are read over RCON, at most 32768 of them, with the states of
    stairs, slabs, doors, beds and logs only. The contents of chests, the text of signs
    and entities are never saved: use `mciwb backup` for an exact copy.
    """
    init_logging(debug)
    passwd = _password(password, password_file)
    with ExitStack() as stack:
        _hold_lock(stack, lock)
        world = _connect_world(server, port, passwd, folder)
        try:
            _snapshot(world, corners, name)
        finally:
            world.stop()


@cli.command("undo")
def undo_cmd(
    name: str = typer.Argument("", help="defaults to the newest snapshot"),
    folder: FolderOption = None,
    server: str = HOST,
    port: int = def_port,
    password: PasswordOption = None,
    password_file: PasswordFileOption = None,
    lock: LockOption = None,
    debug: bool = False,
):
    """
    Put back the blocks of a snapshot made by `mciwb snapshot`.

    Only the blocks that differ from the snapshot are placed. The contents
    of chests, the text of signs and entities are not restored: for those,
    use `mciwb restore` with a backup.
    """
    init_logging(debug)
    passwd = _password(password, password_file)
    with ExitStack() as stack:
        _hold_lock(stack, lock)
        world = _connect_world(server, port, passwd, folder)
        try:
            world.undo(name or None)
        except (ValueError, BuildError) as e:
            log.error(e)
            raise typer.Exit(1) from None
        finally:
            world.stop()


@cli.command("snapshots")
def snapshots_cmd():
    """
    List the snapshots in ~/mciwb-snapshots, oldest first.
    """
    for snap in undo_module.snapshots():
        typer.echo(snap)


if __name__ == "__main__":
    cli()
