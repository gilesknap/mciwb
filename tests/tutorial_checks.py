"""
What the scripts of the tutorials (docs/tutorials/scripts) print and build,
and how to run the ones that keep running. tests/test_system runs them
against the test server, and tests/test_unit against the mock world
"""

import threading
from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep

from typer.testing import CliRunner, Result

from mciwb.__main__ import cli
from mciwb.blockgrid import BlockGrid
from mciwb.imports import Monitor, Vec3

SCRIPTS = Path(__file__).parents[1] / "docs" / "tutorials" / "scripts"
# the line of a script that the tests change, to move its build
ORIGIN_LINE = "ORIGIN = Vec3(632, 73, -1658)"

Check = Callable[[Vec3, str, BlockGrid, Path], None]


def edit_script(script: Path, target: Path, old: str, new: str) -> Path:
    """Copy a script to target, with its line *old* changed to *new*"""
    text = script.read_text()
    assert f"\n{old}\n" in text, f"{script} has no line {old!r}"
    target.write_text(text.replace(old, new))
    return target


def move_script(script: Path, site: Vec3, target: Path) -> Path:
    """Copy a script to target, with its ORIGIN line changed to site"""
    new = f"ORIGIN = Vec3({site.x}, {site.y}, {site.z})"
    return edit_script(script, target, ORIGIN_LINE, new)


class LiveScript:
    """
    A script of the "Python integration" tutorials, running under ``mciwb
    run`` in a background thread as it would in a reader's terminal. These
    scripts run until their monitor stops, or Ctrl-C.

    Running it in this process, not a new one, means that its commands and
    the test's go one at a time (see mciwb.threads), so neither can garble
    the other's replies. Use it as a context manager::

        with LiveScript(script, "--port", "20400", monitor="snowballs") as live:
            ...  # the script's monitor is running
            out = live.stop()

    :param script: the script to run
    :param options: more arguments for ``mciwb run``, e.g. the server
    :param monitor: the name of the Monitor whose thread the script waits on
    """

    def __init__(self, script: Path, *options: str, monitor: str) -> None:
        self.monitor = monitor
        self.result: Result | None = None
        self._args = ["run", str(script), *options]
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        self.result = CliRunner().invoke(cli, self._args)

    def _report(self) -> object:
        return self.result and (self.result.output, self.result.exception)

    def __enter__(self) -> "LiveScript":
        self._thread.start()
        deadline = monotonic() + 30
        while not any(m.name == self.monitor for m in Monitor.monitors):
            started = self._thread.is_alive() and monotonic() < deadline
            assert started, f"no monitor {self.monitor}: {self._report()}"
            sleep(0.05)
        return self

    def stop(self) -> str:
        """
        Stop the script's monitor, which ends the script, and wait for it:
        what it printed
        """
        Monitor.stop_named(self.monitor)
        self._thread.join(30)
        assert not self._thread.is_alive(), "the script did not end"
        assert self.result is not None
        assert self.result.exit_code == 0, self._report()
        return self.result.output

    def __exit__(self, *exc_info: object) -> None:
        # after a failed test too, never leave the script running
        Monitor.stop_named(self.monitor)
        self._thread.join(30)


def check_first_build(site: Vec3, out: str, grid: BlockGrid, folder: Path) -> None:
    """
    :param site: the ORIGIN that the script ran with
    :param out: what the script printed
    :param grid: the blocks of the site, at least
    :param folder: the folder that the script is in
    """

    def block(x: int, y: int, z: int) -> str:
        return grid[site + Vec3(x, y, z)].removeprefix("minecraft:")

    end = site + Vec3(10, 7, 12)
    assert f"built from {tuple(site)} to {tuple(end)}" in out
    assert "the centre is minecraft:gold_block" in out
    assert "the door is minecraft:oak_door" in out

    # the paving, and the gold block in the middle of the tower
    assert block(0, 0, 0) == block(10, 0, 12) == "stone_bricks"
    assert block(5, 1, 5) == "gold_block"
    # the tower is 9 across and 5 high, with a door in its south side
    assert block(1, 1, 5) == block(9, 5, 5) == block(5, 5, 1) == "stone_bricks"
    assert block(0, 1, 5) == block(5, 6, 1) == block(4, 1, 5) == "air"
    assert block(5, 1, 9) == block(5, 2, 9) == "oak_door"
    assert block(5, 3, 9) == "stone_bricks"
    # the gateway: two posts, a lintel, and a lantern hanging from it
    assert block(3, 1, 12) == block(7, 4, 12) == block(5, 5, 12) == "obsidian"
    assert block(5, 4, 12) == "lantern"
    assert block(5, 1, 12) == "air"


def check_house(site: Vec3, out: str, grid: BlockGrid, folder: Path) -> None:
    """As `check_first_build`; grid also has the layer under the site"""

    def block(x: int, y: int, z: int) -> str:
        return grid[site + Vec3(x, y, z)].removeprefix("minecraft:")

    assert f"walls 9 x 9, roof up to y = {site.y + 12}" in out
    # the script read the roof's lowest stairs back from the world
    assert "eaves face east and west" in out
    assert (folder / "house.png").is_file()

    # the platform is 3 high, and one block in from the edge of the site
    assert block(1, 0, 1) == block(11, 2, 13) == "cobblestone"
    assert block(0, 0, 0) == block(11, 0, 14) == "air"
    # the walls: logs at the corners, a window in the west and east walls
    assert block(2, 3, 2) == block(10, 6, 10) == "oak_log"
    assert block(3, 3, 2) == block(2, 3, 6) == "bricks"
    assert block(2, 4, 6) == block(10, 5, 6) == "glass_pane"
    assert block(6, 3, 6) == "air"
    # the arched doorway is 3 wide, and 3 high in the middle
    assert block(4, 3, 10) == block(6, 6, 10) == "stone_bricks"
    assert block(5, 3, 10) == block(7, 4, 10) == block(6, 5, 10) == "air"
    # a real server reads a wall sign back as a sign: grab_blocks names a
    # block by its loot table, which the two share
    assert block(9, 4, 11) in ("oak_wall_sign", "oak_sign")
    # the roof: eaves beyond the walls, gables, and a ridge of slabs
    assert block(1, 7, 5) == block(11, 7, 11) == "dark_oak_stairs"
    assert block(6, 8, 2) == block(6, 8, 10) == "dark_oak_planks"
    assert block(6, 12, 6) == "dark_oak_slab"
    # the columns on the porch
    assert block(2, 3, 12) == block(10, 6, 12) == "smooth_quartz"
    assert block(2, 4, 12) == block(10, 5, 12) == "quartz_pillar"
    # the steps down from the porch on their support, and the path from them
    assert block(6, 2, 14) == block(5, 0, 16) == "stone_brick_stairs"
    assert block(6, -1, 17) == "stone_bricks"
    assert block(6, 0, 15) == block(6, 1, 14) == "cobblestone"
    assert block(5, -1, 18) == block(7, -1, 21) == "gravel"
    assert block(6, -1, 22) == "grass_block"


#: each tutorial's script, the size of its site (x, y, z) and its check
TUTORIALS: list[tuple[str, Vec3, Check]] = [
    ("first_build.py", Vec3(11, 8, 13), check_first_build),
    ("house.py", Vec3(13, 13, 22), check_house),
]
