import sys
from pathlib import Path
from subprocess import check_output

import pytest
import typer
from PIL import Image
from rcon.exceptions import WrongPassword
from typer.testing import CliRunner

import mciwb.__main__
from mciwb import __version__
from mciwb.__main__ import LOCK_ENV, cli
from mciwb.commands import MAX_RCON_COMMAND
from mciwb.imports import Item, Vec3
from mciwb.lock import run_lock
from mciwb.palette import BLOCK_COLOURS
from mciwb.threads import set_client
from tests.anvil_writer import write_world
from tests.mockclient import MockClient

runner = CliRunner()


def test_cli_version():
    cmd = [sys.executable, "-m", "mciwb", "--version"]
    assert check_output(cmd).decode().strip() == __version__


@pytest.fixture()
def mock_iwb(mock_client: MockClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("mciwb.iwb.Client", MockClient)
    return mock_client


def test_run(mock_iwb: MockClient, tmp_path: Path):
    script = tmp_path / "build.py"
    script.write_text(
        "world.set_block(Vec3(1, 2, 3), Item.GOLD_BLOCK)\n"
        "polygon(get_client(), Vec3(0, 0, 0), height=1, diameter=3)\n"
    )
    result = runner.invoke(
        cli, ["run", str(script), "--server", "localhost", "--port", "20400"]
    )

    assert result.exit_code == 0, (result.output, result.exception)
    assert mock_iwb.getblock(Vec3(1, 2, 3)) == Item.GOLD_BLOCK


def test_run_function(
    mock_iwb: MockClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """gilesknap/mciwb#207: MODULE:FUNCTION runs a function, e.g. a demo's main"""
    (tmp_path / "my_build.py").write_text(
        "from mciwb.imports import Item, Vec3, get_world\n"
        "def gold():\n"
        "    get_world().set_block(Vec3(1, 2, 3), Item.GOLD_BLOCK)\n"
    )
    monkeypatch.chdir(tmp_path)
    args = ["run", "my_build:gold", "--server", "localhost", "--port", "20400"]
    result = runner.invoke(cli, args)

    assert result.exit_code == 0, (result.output, result.exception)
    assert mock_iwb.getblock(Vec3(1, 2, 3)) == Item.GOLD_BLOCK


def test_run_lock(mock_iwb: MockClient, tmp_path: Path):
    """--lock holds the lock file while the script runs, and no longer"""
    lock = tmp_path / "world.lock"
    seen = tmp_path / "seen"
    script = tmp_path / "build.py"
    # the script reports whether it could take the lock itself
    script.write_text(
        "from pathlib import Path\n"
        "from mciwb.lock import LockError, run_lock\n"
        "try:\n"
        f"    with run_lock({str(lock)!r}, wait=False):\n"
        "        state = 'free'\n"
        "except LockError:\n"
        "    state = 'held'\n"
        f"Path({str(seen)!r}).write_text(state)\n"
    )
    args = ["run", str(script), "--port", "20400"]
    result = runner.invoke(cli, [*args, "--lock", str(lock)])

    assert result.exit_code == 0, (result.output, result.exception)
    assert seen.read_text() == "held"
    # the lock is free again after the run
    with run_lock(lock, wait=False):
        pass

    # without --lock or $MCIWB_LOCK, the run holds no lock
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, (result.output, result.exception)
    assert seen.read_text() == "free"


def test_run_lock_env(mock_iwb: MockClient, tmp_path: Path):
    """$MCIWB_LOCK names the lock file, and --lock overrides it"""
    script = tmp_path / "build.py"
    script.write_text("")
    args = ["run", str(script), "--port", "20400"]
    env_lock, option_lock = tmp_path / "env.lock", tmp_path / "option.lock"
    env = {LOCK_ENV: str(env_lock)}

    result = runner.invoke(cli, [*args, "--lock", str(option_lock)], env=env)
    assert result.exit_code == 0, (result.output, result.exception)
    assert option_lock.exists() and not env_lock.exists()

    result = runner.invoke(cli, args, env=env)
    assert result.exit_code == 0, (result.output, result.exception)
    assert env_lock.exists()


@pytest.mark.parametrize("command", ["run", "cmd", "snapshot", "undo"])
def test_lock_error(command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """a lock file that cannot be locked is one error line, before connecting"""
    monkeypatch.setattr(mciwb.__main__, "_connect", None)
    monkeypatch.setattr(mciwb.__main__, "Client", None)
    script = tmp_path / "build.py"
    script.write_text("")
    arguments = {
        "run": [str(script)],
        "cmd": ["seed"],
        "snapshot": ["0", "0", "0", "1", "1", "1"],
        "undo": [],
    }
    args = [command, *arguments[command]]
    lock = tmp_path / "missing" / "world.lock"
    result = runner.invoke(cli, [*args, "--lock", str(lock)])

    assert result.exit_code == 1, (result.output, result.exception)
    assert f"cannot open the lock file {lock}" in result.output


@pytest.fixture()
def mock_cmd(mock_client: MockClient, monkeypatch: pytest.MonkeyPatch):
    """mciwb cmd connects a MockClient, and the test's client is kept"""
    monkeypatch.setattr(mciwb.__main__, "Client", MockClient)
    yield mock_client
    set_client(mock_client)  # type: ignore


def test_cmd(mock_cmd: MockClient, tmp_path: Path):
    """each argument is sent as one command, and each reply is printed"""
    port = ["--port", "20400"]
    args = ["cmd", "time set day", "gamerule keep_inventory true"]
    result = runner.invoke(cli, [*args, *port])

    assert result.exit_code == 0, (result.output, result.exception)
    assert mock_cmd.commands == ["time set day", "gamerule keep_inventory true"]
    assert result.output.splitlines() == [
        "ran time set day",
        "Game rule keep_inventory is now set to true",
    ]

    # a reply that is not a known error message is not an error
    result = runner.invoke(cli, ["cmd", "say No player was found here", *port])
    assert result.exit_code == 0, (result.output, result.exception)

    # --lock takes the lock file
    lock = tmp_path / "world.lock"
    result = runner.invoke(cli, ["cmd", "seed", "--port", "20400", "--lock", str(lock)])
    assert result.exit_code == 0, (result.output, result.exception)
    assert lock.exists()


def test_cmd_server_error(mock_cmd: MockClient):
    """an error message from the server is printed, and the exit code is 1"""
    args = ["cmd", "seed", "gamerule keepInventory", "time set day"]
    result = runner.invoke(cli, [*args, "--port", "20400"])

    assert result.exit_code == 1, (result.output, result.exception)
    # the error is printed like any other reply, and the rest are still sent
    assert mock_cmd.commands == args[1:]
    replies = result.output.splitlines()
    assert replies[1].startswith("Incorrect argument for command")
    assert replies[2] == "ran time set day"


@pytest.mark.parametrize(
    "reply",
    [
        # the wording of Minecraft 26.3, which mcipc's patterns do not match
        "Unknown or incomplete command. See below for errortiem set day<--[HERE]",
        "Unknown or incomplete command. See below for error\ntiem<--[HERE]\n",
        "Unknown block type 'minecraft:stoen'...~ ~ ~ stoen<--[HERE]",
        "Unknown item 'minecraft:appel'...give @p appel<--[HERE]",
        "No player was found",
    ],
)
def test_cmd_error_replies(mock_cmd: MockClient, reply: str):
    mock_cmd.garble("tiem", reply)
    result = runner.invoke(cli, ["cmd", "tiem set day", "--port", "20400"])
    assert result.exit_code == 1, (result.output, result.exception)
    assert result.output.strip() == reply.strip()


def test_cmd_too_long(mock_cmd: MockClient):
    """a command too long for RCON is not sent, nor are those after it"""
    long = "say " + "x" * MAX_RCON_COMMAND
    result = runner.invoke(cli, ["cmd", "seed", long, "seed", "--port", "20400"])

    assert result.exit_code == 1, (result.output, result.exception)
    assert "RCON takes" in result.output
    assert mock_cmd.commands == ["seed"]


def test_cmd_no_server(monkeypatch: pytest.MonkeyPatch):
    class NoServer(MockClient):
        def connect(self, retry=True):
            raise ConnectionRefusedError()

    monkeypatch.setattr(mciwb.__main__, "Client", NoServer)
    result = runner.invoke(cli, ["cmd", "seed", "--port", "20400"])
    assert result.exit_code == 1, (result.output, result.exception)
    assert "Could not connect to server localhost:20400" in result.output


def test_cmd_wrong_password(monkeypatch: pytest.MonkeyPatch):
    class Refuses(MockClient):
        def connect(self, retry=True):
            raise WrongPassword()

    monkeypatch.setattr(mciwb.__main__, "Client", Refuses)
    result = runner.invoke(cli, ["cmd", "seed", "--port", "20400"])
    assert result.exit_code == 1, (result.output, result.exception)
    assert "Wrong RCON password for server localhost:20400" in result.output


@pytest.mark.parametrize("command", ["run", "shell"])
@pytest.mark.parametrize("option", ["--password", "--passwd"])
def test_password_option(
    command: str, option: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """run and shell take --password, like the other commands, or --passwd"""
    seen = {}

    def connect(server, port, passwd, player):
        seen["passwd"] = passwd
        raise typer.Exit(3)

    monkeypatch.setattr(mciwb.__main__, "_connect", connect)
    script = tmp_path / "build.py"
    script.write_text("")
    args = [command, str(script)] if command == "run" else [command]
    result = runner.invoke(cli, [*args, option, "secret"])
    assert result.exit_code == 3, (result.output, result.exception)
    assert seen["passwd"] == "secret"


@pytest.mark.parametrize("script", ["missing.py", "C:\\missing.py", "a b:main"])
def test_run_missing_script(
    script: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog
):
    """A missing file is not a MODULE:FUNCTION, even with a drive letter"""
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(cli, ["run", script])
    assert result.exit_code == 1
    assert f"{script} not found" in caplog.text


def test_run_one_letter_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """x:main names a function in module x, not a missing file"""

    def connect(server, port, passwd, player):
        raise typer.Exit(3)

    monkeypatch.setattr(mciwb.__main__, "_connect", connect)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(cli, ["run", "x:main"])
    assert result.exit_code == 3, (result.output, result.exception)


def test_shell_test_mode(mock_iwb: MockClient):
    args = ["shell", "--test", "--server", "localhost", "--port", "20400"]
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, (result.output, result.exception)
    assert "no players" in result.output

    # a second shell in the same process reuses the IPython instance
    result = runner.invoke(cli, [*args, "--player", "georgeTest"])
    assert result.exit_code == 0, (result.output, result.exception)
    assert "player: georgeTest" in result.output


def test_restore_passes_options(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    calls = {}
    monkeypatch.setattr(mciwb.__main__, "stop", lambda **kw: calls.update(stop=kw))
    monkeypatch.setattr(mciwb.__main__, "start", lambda **kw: calls.update(start=kw))
    restored = []
    monkeypatch.setattr(mciwb.__main__.Backup, "__init__", lambda self, **kw: None)
    monkeypatch.setattr(
        mciwb.__main__.Backup, "find", lambda self, name: Path(f"{name}.zip")
    )
    monkeypatch.setattr(
        mciwb.__main__.Backup,
        "restore",
        lambda self, name, backup: restored.append((name, backup)),
    )

    result = runner.invoke(
        cli,
        ["restore", "b1", "--password", "secret", "--minecraft-version", "26.1"],
    )

    assert result.exit_code == 0, (result.output, result.exception)
    assert restored == [("b1.zip", False)]
    assert calls["start"]["password"] == "secret"
    assert calls["start"]["minecraft_version"] == "26.1"


def test_restore_missing_world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """restore recreates a world folder that has been deleted"""
    monkeypatch.setattr(mciwb.__main__, "stop", lambda **kw: None)
    monkeypatch.setattr(mciwb.__main__, "start", lambda **kw: None)
    world = tmp_path / "server" / "world"
    world.mkdir(parents=True)
    (world / "level.dat").write_text("level")
    backups = tmp_path / "backups"
    mciwb.__main__.Backup(world, backups).backup(name="b1", running=False)
    (world / "level.dat").unlink()

    result = runner.invoke(
        cli,
        ["restore", "b1", "--folder", str(tmp_path / "server")]
        + ["--backup-folder", str(backups)],
    )

    assert result.exit_code == 0, (result.output, result.exception)
    assert (world / "level.dat").read_text() == "level"


@pytest.mark.parametrize("name", ["missing", ""])
def test_restore_missing_backup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
):
    """A missing backup is reported before the server is stopped"""
    calls = []
    monkeypatch.setattr(mciwb.__main__, "stop", lambda **kw: calls.append("stop"))
    monkeypatch.setattr(mciwb.__main__, "start", lambda **kw: calls.append("start"))

    result = runner.invoke(
        cli,
        ["restore", name, "--folder", str(tmp_path / "server")]
        + ["--backup-folder", str(tmp_path / "backups")],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert calls == []


@pytest.fixture()
def world(tmp_path: Path) -> Path:
    world = tmp_path / "server" / "world"
    world.mkdir(parents=True)
    (world / "level.dat").write_text("level")
    return world


def backup_args(tmp_path: Path) -> list[str]:
    return ["backup", "--folder", str(tmp_path / "server")] + [
        "--backup-folder",
        str(tmp_path / "backups"),
        "--backup-name",
        "b1",
    ]


def test_backup_running_server(
    mock_client: MockClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    world: Path,
):
    """A running server saves the world and pauses saving during the backup"""
    monkeypatch.setattr(mciwb.__main__, "Client", MockClient)

    port = str(mock_client.port)
    result = runner.invoke(cli, [*backup_args(tmp_path), "--port", port])

    assert result.exit_code == 0, (result.output, result.exception)
    assert (tmp_path / "backups" / "b1.zip").exists()
    saves = [c for c in mock_client.commands if not c.startswith("say")]
    assert saves == ["save-off", "save-all flush", "save-on"]


@pytest.mark.parametrize("error", [ConnectionRefusedError, WrongPassword])
def test_backup_stopped_server(
    mock_client: MockClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    world: Path,
    error: type,
):
    """With no usable server the world is copied as it is"""

    class Unreachable(MockClient):
        def connect(self, retry=True):
            raise error()

    monkeypatch.setattr(mciwb.__main__, "Client", Unreachable)

    result = runner.invoke(cli, backup_args(tmp_path))

    assert result.exit_code == 0, (result.output, result.exception)
    assert (tmp_path / "backups" / "b1.zip").exists()
    assert mock_client.commands == []


def test_backup_not_a_world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(
        mciwb.__main__, "_rcon_client", lambda port, password: (None, False)
    )

    result = runner.invoke(cli, backup_args(tmp_path))

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)


def test_start_wrong_password(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    def create(self):
        raise WrongPassword()

    monkeypatch.setattr(mciwb.__main__.MinecraftServer, "create", create)

    result = runner.invoke(cli, ["start", "--folder", str(tmp_path / "server")])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)


def render_args(tmp_path: Path, *args: str) -> list[str]:
    output = str(tmp_path / "render.png")
    return ["render", *args, "--folder", str(tmp_path / "server"), "--output", output]


def test_render_world_files(
    mock_client: MockClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """render from the world files, after asking the server to save"""
    monkeypatch.setattr(mciwb.__main__, "Client", MockClient)
    write_world(tmp_path / "server" / "world", {(1, -2, 3): "minecraft:gold_block"})

    args = ["0", "-3", "2", "2", "-1", "4", "--view", "south", "--view", "iso"]
    result = runner.invoke(cli, render_args(tmp_path, *args, "--port", "20400"))

    assert result.exit_code == 0, (result.output, result.exception)
    assert mock_client.commands == ["save-all flush"]
    image = Image.open(tmp_path / "render.png")
    colours = [c for _, c in image.getcolors(100000)]  # type: ignore
    assert BLOCK_COLOURS["gold_block"] in colours


def test_render_rcon(
    mock_client: MockClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """render over RCON, giving the region as centre and size"""
    monkeypatch.setattr(mciwb.__main__, "Client", MockClient)
    mock_client.setblock(Vec3(1, 2, 3), Item.GOLD_BLOCK)

    args = ["--centre", "1", "2", "3", "--size", "3", "3", "3", "--rcon"]
    args += ["--scale", "5", "--no-labels", "--view", "top"]
    result = runner.invoke(cli, render_args(tmp_path, *args, "--port", "20400"))

    assert result.exit_code == 0, (result.output, result.exception)
    image = Image.open(tmp_path / "render.png")
    assert image.size == (15, 15)
    assert image.getpixel((7, 7)) == BLOCK_COLOURS["gold_block"]


@pytest.mark.parametrize(
    "error, problem, options",
    [
        (ConnectionRefusedError, "no server on", "--port/--password"),
        (WrongPassword, "wrong RCON password for", "--password of"),
    ],
)
def test_render_no_server(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    error: type,
    problem: str,
    options: str,
):
    """with no server, render reads the world files but warns they may be stale"""

    class Unreachable(MockClient):
        def connect(self, retry=True):
            raise error()

    monkeypatch.setattr(mciwb.__main__, "Client", Unreachable)
    write_world(tmp_path / "server" / "world", {(1, -2, 3): "minecraft:gold_block"})

    args = ["0", "-3", "2", "2", "-1", "4", "--port", "20499"]
    result = runner.invoke(cli, render_args(tmp_path, *args))

    assert result.exit_code == 0, (result.output, result.exception)
    assert (tmp_path / "render.png").exists()
    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1, warnings
    assert warnings[0].startswith(f"{problem} localhost:20499:")
    assert "recent changes may be missing" in warnings[0]
    assert f"pass the {options}" in warnings[0]


@pytest.mark.parametrize(
    "args",
    [
        ["1", "2", "3"],
        ["1", "2", "3", "4", "5", "6", "--centre", "1", "2", "3"],
        ["--centre", "1", "2", "3"],
        ["--centre", "1", "2", "3", "--size", "0", "1", "1"],
        ["1", "2", "3", "4", "5", "6", "--view", "sideways"],
        # no world and no server
        ["1", "2", "3", "4", "5", "6"],
    ],
)
def test_render_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, args: list[str]
):
    monkeypatch.setattr(
        mciwb.__main__, "_rcon_client", lambda port, password: (None, False)
    )

    result = runner.invoke(cli, render_args(tmp_path, *args))

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert not (tmp_path / "render.png").exists()
