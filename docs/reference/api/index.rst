API
===

.. automodule:: mciwb
    :no-members:

.. toctree::
    :hidden:
    :maxdepth: 1

    imports
    world
    builders
    render
    server
    interactive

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
        documentation, including the names that come from mcwb and mcipc.
    * - :doc:`world`
      - :class:`~mciwb.Iwb`, the connection to a world, and the RCON client
        of each thread.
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
