from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep

from typer.testing import CliRunner

from mciwb.__main__ import cli
from mciwb.imports import Item, Vec3
from mciwb.threads import get_client
from tests.conftest import HOST, RCON_P, RCON_PORT


def wait_until(predicate: Callable[[], bool], timeout: float = 10.0) -> bool:
    """Poll predicate until it is True, return False on timeout"""
    deadline = monotonic() + timeout
    while not predicate():
        if monotonic() > deadline:
            return False
        sleep(0.1)
    return True


def is_block(pos: Vec3, block: Item | str) -> bool:
    """Test the block at pos with 'execute if block'"""
    return "Seed" in get_client().execute.if_.block(pos, str(block)).run("seed")


# the options that connect ``mciwb run`` to the test server
SERVER = ["--server", HOST, "--port", str(RCON_PORT), "--password", RCON_P]


def run_script(script: Path) -> str:
    """Run a script against the test server with ``mciwb run``: its output"""
    result = CliRunner().invoke(cli, ["run", str(script), *SERVER])
    assert result.exit_code == 0, (result.output, result.exception)
    return result.output
