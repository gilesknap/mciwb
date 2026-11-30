Scan and render
===============

.. automodule:: mciwb.render
    :no-members:

.. py:currentmodule:: None

.. autosummary::
    :nosignatures:

    mciwb.render.scan
    mciwb.render.render
    mciwb.render.render_view
    mciwb.render.auto_scale
    ~mciwb.BlockGrid
    ~mciwb.Palette
    ~mciwb.palette.set_colour

Reading and drawing
-------------------

.. autofunction:: mciwb.render.scan

.. autofunction:: mciwb.render.render

.. autofunction:: mciwb.render.render_view

.. autofunction:: mciwb.render.auto_scale

.. autodata:: mciwb.render.VIEWS

.. autodata:: mciwb.render.MAX_RCON_BLOCKS

Block grids
-----------

.. automodule:: mciwb.blockgrid
    :no-members:

.. autoclass:: mciwb.BlockGrid
    :members:

.. autofunction:: mciwb.blockgrid.grab_blocks

.. autofunction:: mciwb.blockgrid.block_name

Colours
-------

.. automodule:: mciwb.palette
    :no-members:

.. autoclass:: mciwb.Palette
    :members:

.. autofunction:: mciwb.palette.set_colour

.. autodata:: mciwb.palette.default_palette
    :no-value:

.. autodata:: mciwb.palette.BLOCK_COLOURS
    :no-value:

World files
-----------

.. automodule:: mciwb.anvil
    :no-members:

.. autofunction:: mciwb.anvil.read_world_blocks

.. autofunction:: mciwb.anvil.region_folder

.. autoclass:: mciwb.anvil.RegionFile
    :members:

.. autofunction:: mciwb.anvil.read_nbt
