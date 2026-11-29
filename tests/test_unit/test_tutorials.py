"""
Run the scripts of the two tutorials (docs/tutorials/scripts) against the
mock world with ``mciwb run``. tests/test_system/test_tutorials.py runs them
against a real server
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from mciwb.__main__ import cli
from mciwb.blockgrid import grab_blocks
from mciwb.imports import Item, Vec3, Volume
from tests.mockclient import MockClient
from tests.tutorial_checks import SCRIPTS, TUTORIALS, Check, move_script

SITE = Vec3(20, 1, 20)


@pytest.mark.parametrize("name, size, check", TUTORIALS, ids=[t[0] for t in TUTORIALS])
def test_tutorial(
    name: str,
    size: Vec3,
    check: Check,
    mock_client: MockClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    # a mock server for mciwb run, with no world folder
    monkeypatch.setattr("mciwb.iwb.Client", MockClient)
    monkeypatch.setattr("mciwb.iwb.default_server_folder", tmp_path / "no-server")
    monkeypatch.chdir(tmp_path)
    # flat ground under the site, with something on it for the script to clear
    mock_client.fill(Vec3(0, -3, 0), Vec3(60, 0, 60), Item.GRASS_BLOCK)
    mock_client.fill(SITE, SITE + Vec3(3, 3, 3), Item.STONE)
    script = move_script(SCRIPTS / name, SITE, tmp_path / name)

    result = CliRunner().invoke(
        cli, ["run", str(script), "--server", "localhost", "--port", "20400"]
    )

    assert result.exit_code == 0, (result.output, result.exception)
    volume = Volume.from_corners(SITE - 1, SITE + size)
    check(SITE, result.output, grab_blocks(mock_client, volume), tmp_path)  # type: ignore
