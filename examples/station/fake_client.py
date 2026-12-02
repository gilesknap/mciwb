"""
The fake RCON client for station builds: ``mciwb.fake`` under the station's
names.

The fake client itself is mciwb's (see its reference page and
``src/mciwb/fake.py``, which says what it simulates and what it does not):
`Recorder` records every command and simulates the ones a build needs
without a server, and `World`
holds the simulated blocks of a box. build_station.py runs the whole build
against it (``offline_build``), so the unit test and the offline checks
need no server, and two builds can be compared by their commands and
blocks. What is the station's own: a `Recorder` answers ``seed`` with the
station's world seed.

A cell nothing has set reads as air: there is no sea and no sea bed here,
so this checks the build's logic, not the terrain.
"""

from __future__ import annotations

from pathlib import Path

import station_layout

from mciwb.fake import (  # noqa: F401  (given again for the station's modules)
    AIR,
    FILLBIOME_LIMIT,
    FORCELOAD_LIMIT,
    NOT_LOADED,
    TAGS,
    FakeClient,
    FakeWorld,
)

World = FakeWorld


class Recorder(FakeClient):
    """mciwb's ``FakeClient`` in the station's own world: ``seed`` gives
    ``station_layout.WORLD_SEED``"""

    def __init__(
        self,
        world: World,
        players: tuple[str, ...] = (),
        everything_loaded: bool = False,
        datapacks_dir: Path | str | None = None,
    ) -> None:
        super().__init__(
            world,
            players,
            everything_loaded,
            datapacks_dir,
            seed=station_layout.WORLD_SEED,
        )
