"""
Run the offline checks of examples/castle2 (which imports examples/castle),
so that a change that breaks the examples fails the unit tests: no server
is needed. The examples change sys.path and set defaults in os.environ when
they are imported, and their module names are short (``play``, ``people``,
``village``), so the checks run in a Python of their own.
"""

import os
import subprocess
import sys
from pathlib import Path

CASTLE2 = Path(__file__).parents[1] / "examples" / "castle2"
# the variables that move or resize the castle (castle_layout, castle2_layout)
SITE = ("ORIGIN", "SPAWN", "NAME", "BANNER", "BAILEY_DEPTH")
CHECKS = """
import build_castle2  # puts castle on sys.path; play and protect plan the bank
import castle2_layout
import cmdblocks
import dressing
import fake_client
import house_rig
import weathering

from mciwb.imports import Vec3

# castle's layout, the village and the command bank's box
assert castle2_layout.castle2_problems() == [], castle2_layout.castle2_problems()
# the bank as planned, with the reset's forceload order
assert len(cmdblocks.plan().blocks) > 100
assert cmdblocks.layout_problems() == [], cmdblocks.layout_problems()
# every variant of the house, as house_rig.py checks them offline
which = list(range(len(house_rig.VARIANTS)))
houses = house_rig.build_row(Vec3(0, 100, 0), which)
assert house_rig.report(houses, house_rig.VARIANTS)
# every look a house can have is in the rig, and the village uses them all
import house
for option, values in (
    ("infill", house.INFILLS),
    ("wood", house.WOODS),
    ("chimney_block", house.CHIMNEYS),
):
    default = next(iter(values))
    for rows in (house_rig.VARIANTS, [h[6] for h in castle2_layout.HOUSES]):
        assert {r.get(option, default) for r in rows} == set(values), option
assert {v.get("door") for v in house_rig.VARIANTS} > {None}
boxes = sum(h[6]["window_boxes"] for h in castle2_layout.HOUSES)
assert 12 <= boxes <= 20, boxes
# the towers' styles name real towers, and the arms are on the castle's colour
assert set(castle2_layout.TOWER_STYLE) <= set(castle2_layout.TOWER_LEVELS)
assert castle2_layout.BANNER in castle2_layout.ARMS
assert len(castle2_layout.tower_pennants()) >= 10
assert all(g[0] != castle2_layout.BANNER for g in castle2_layout.GUILDS.values())
# the dressing stage's plan: every part there, the same from a second dry
# build, nothing in weathering's excluded volume, nothing that falls or
# spreads, never the caches' block, and no walkable cell that was lit left dark
scene = dressing.Scene()
dressed = dressing.make_plan(scene)
assert dressing.problems(dressed, scene) == [], dressing.problems(dressed, scene)[:10]
assert len(dressed.swaps) > 500 and len(dressed.adds) > 1000, dressed.summary()
assert dressed.light["left darker than allowed"] == 0, dressed.light
assert dressed.light["dark after"] <= dressed.light["dark before"], dressed.light
second = dressing.plan()  # (from a second dry build; the stage uses it)
assert (second.swaps, second.adds, second.removes, second.fish) == (
    dressed.swaps,
    dressed.adds,
    dressed.removes,
    dressed.fish,
)
sent = fake_client.dry_run(dressing.dressing).commands
assert len(sent) > 1000 and not any(weathering.FORBIDDEN in c for c in sent)
assert not any("gravel" in c.split(" replace ")[0] or "sand " in c for c in sent)
assert sum(c.startswith("summon") for c in sent) == sum(dressing.FISH.values())
# the weathering stage's plan (made with the dressing in its dry build):
# some patches, the same from a second dry build, nothing beside a mechanism
# or a fitting, never the caches' block
faces = weathering.Faces()
plan = weathering.make_plan(faces)
assert len(plan.changes) > 1000 and plan.growth, plan.summary()
assert weathering.problems(plan, faces) == [], weathering.problems(plan, faces)[:10]
again = weathering.plan()  # (from a second dry build; the stage uses it)
assert (again.changes, again.growth) == (plan.changes, plan.growth)
commands = fake_client.dry_run(weathering.weathering).commands
assert len(commands) > 1000 and not any(weathering.FORBIDDEN in c for c in commands)
"""


def test_castle2_offline_checks():
    env = {k: v for k, v in os.environ.items() if k not in SITE}
    result = subprocess.run(
        [sys.executable, "-c", CHECKS],
        cwd=CASTLE2,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
