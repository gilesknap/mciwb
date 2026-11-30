"""
The datapack generator for The Drowned Station: ``mciwb.datapack`` with the
station's names as its defaults.

The generator itself is mciwb's (see its reference page and
``src/mciwb/datapack.py``): build a datapack in memory from Python, write
it to a folder, and install it in a running world. Everything of it is
given again here, so the station's modules go on saying ``import datapack
as dp``. What is the station's own:

- ``Pack()`` with no arguments is the station's pack: the folder and the
  namespace ``station``, and its description.
- ``DATAPACKS_ENV`` names the environment variable that holds the world's
  ``datapacks`` folder.

    pack = Pack()
    pack.objectives({"st.timer": "dummy"})
    pack.function("tick", ["scoreboard players add #ticks st.timer 1"], tick=True)
    install(world, pack, datapacks_dir)     # write, reload, check it loaded

The formats (Minecraft Java 26.3, data pack format 121) were found by
asking the server: ``rig_mechanisms.py`` proves each of them.
"""

from __future__ import annotations

from mciwb import datapack as _datapack
from mciwb.datapack import (  # noqa: F401  (given again for the station's modules)
    MAX_COMMANDS,
    MAX_FILL,
    MAX_LINE,
    PACK_FORMAT,
    PackError,
    box_selector,
    check_line,
    enabled_packs,
    fill,
    fill_volume,
    install,
    load_errors,
    mmss_lines,
    pack_folder,
    remove_folder,
    server_log,
    uninstall,
)

#: the namespace of the game's functions, storage and bossbars
NAMESPACE = "station"

#: the environment variable naming the world's ``datapacks`` folder
DATAPACKS_ENV = "STATION_DATAPACKS_DIR"


class Pack(_datapack.Pack):
    """mciwb's ``Pack`` with the station's name, namespace and description
    as the defaults"""

    def __init__(
        self,
        name: str = NAMESPACE,
        namespace: str = NAMESPACE,
        description: str = "The Drowned Station",
        stamp: str | None = None,
    ) -> None:
        super().__init__(name, namespace, description, stamp)
