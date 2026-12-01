API
===

.. automodule:: mciwb
    :no-members:

.. toctree::
    :hidden:
    :maxdepth: 1

    imports
    world
    geometry
    item
    shapes
    builders
    render
    datapack
    commands
    checks
    fake
    lock
    server
    interactive
    cuboids

Where each name is documented
-----------------------------

Import names from :mod:`mciwb.imports`. Each name is documented once, under
the package that defines it, on the pages below. The names of
:mod:`mciwb.datapack`, :mod:`mciwb.commands`, :mod:`mciwb.checks`,
:mod:`mciwb.fake` and :mod:`mciwb.lock` are not in :mod:`mciwb.imports`:
import them from their own modules.

.. list-table::
    :header-rows: 1
    :widths: 30 70

    * - Page
      - What is there
    * - :doc:`imports`
      - Every name that ``mciwb.imports`` provides, with a link to its
        documentation, including the two names that come from mcipc.
    * - :doc:`world`
      - :class:`~mciwb.Iwb`, the connection to a world, snapshots of a
        region to undo a build, and the RCON client of each thread.
    * - :doc:`geometry`
      - :class:`~mciwb.geometry.Vec3`, :class:`~mciwb.geometry.Direction`,
        :class:`~mciwb.geometry.Volume` and the anchors.
    * - :doc:`item`
      - :class:`~mciwb.item.Item`: every block and item of the Minecraft
        release that mciwb supports.
    * - :doc:`shapes`
      - :func:`~mciwb.shapes.polygon`.
    * - :doc:`builders`
      - :class:`~mciwb.builders.Placer`, roofs, arches, columns, stairways,
        roads, foundations, block states and schematics.
    * - :doc:`render`
      - Reading the blocks of a region and drawing them, to check a build.
    * - :doc:`datapack`
      - :class:`~mciwb.datapack.Pack`: a datapack built from Python, and
        :func:`~mciwb.datapack.install` to load it into a world.
    * - :doc:`commands`
      - Commands for a long build: sent again when the reply is garbled,
        refused when too long for RCON, with forceloading and the game's
        clock.
    * - :doc:`checks`
      - A harness for a build's checks, and the checks of a datapack's
        functions and of the block names in commands.
    * - :doc:`fake`
      - :class:`~mciwb.fake.FakeClient`, a fake RCON client for running a
        build with no server.
    * - :doc:`lock`
      - :func:`~mciwb.lock.run_lock`, a lock file so that one run at a
        time changes a world. It is what ``mciwb run --lock`` holds.
    * - :doc:`server`
      - Running a Minecraft server in a container, and world backups.
    * - :doc:`interactive`
      - :class:`~mciwb.Monitor`, :class:`~mciwb.Switch` and
        :class:`~mciwb.Player`, for Python that reacts to players. Also
        the frozen classes for building by hand.
    * - :doc:`cuboids`
      - :class:`~mciwb.cuboids.Blocks`, :func:`~mciwb.cuboids.grab` and
        the JSON files of items. They are frozen:
        :class:`~mciwb.builders.Schematic` is their successor.
