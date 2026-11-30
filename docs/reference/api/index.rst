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
    server
    interactive
    cuboids

Where each name is documented
-----------------------------

Import names from :mod:`mciwb.imports`. Each name is documented once, under
the package that defines it, on the pages below.

.. list-table::
    :header-rows: 1
    :widths: 30 70

    * - Page
      - What is there
    * - :doc:`imports`
      - Every name that ``mciwb.imports`` provides, with a link to its
        documentation, including the two names that come from mcipc.
    * - :doc:`world`
      - :class:`~mciwb.Iwb`, the connection to a world, and the RCON client
        of each thread.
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
    * - :doc:`server`
      - Running a Minecraft server in a container, and world backups.
    * - :doc:`interactive`
      - The classes for building by hand from ``mciwb shell``. They are
        frozen.
    * - :doc:`cuboids`
      - :class:`~mciwb.cuboids.Blocks`, :func:`~mciwb.cuboids.grab` and
        the JSON files of items. They are frozen:
        :class:`~mciwb.builders.Schematic` is their successor.
