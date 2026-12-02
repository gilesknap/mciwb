Datapacks
=========

.. automodule:: mciwb.datapack
    :no-members:

.. py:currentmodule:: None

.. autosummary::
    :nosignatures:

    mciwb.datapack.Pack
    mciwb.datapack.install
    mciwb.datapack.uninstall
    mciwb.datapack.enabled_packs
    mciwb.datapack.load_errors
    mciwb.datapack.server_log
    mciwb.datapack.check_line
    mciwb.datapack.fill
    mciwb.datapack.fill_volume
    mciwb.datapack.box_selector
    mciwb.datapack.mmss_lines
    mciwb.datapack.pack_folder
    mciwb.datapack.remove_folder

Building a pack
---------------

.. autoclass:: mciwb.datapack.Pack
    :members:

.. autoexception:: mciwb.datapack.PackError

Installing a pack
-----------------

.. autofunction:: mciwb.datapack.install

.. autofunction:: mciwb.datapack.uninstall

.. autofunction:: mciwb.datapack.enabled_packs

.. autofunction:: mciwb.datapack.load_errors

.. autofunction:: mciwb.datapack.server_log

.. autoclass:: mciwb.datapack.CommandRunner
    :members:

Writing function lines
----------------------

.. autofunction:: mciwb.datapack.check_line

.. autofunction:: mciwb.datapack.fill

.. autofunction:: mciwb.datapack.fill_volume

.. autofunction:: mciwb.datapack.box_selector

.. autofunction:: mciwb.datapack.mmss_lines

Pack folders
------------

.. autofunction:: mciwb.datapack.pack_folder

.. autofunction:: mciwb.datapack.remove_folder

Limits
------

.. autodata:: mciwb.datapack.PACK_FORMAT

.. autodata:: mciwb.datapack.MAX_LINE

.. autodata:: mciwb.datapack.MAX_COMMANDS

.. py:data:: mciwb.datapack.MAX_FILL
    :value: 32768

    The most blocks that one ``fill`` command may change (the default of
    the ``max_block_modifications`` game rule). ``clone`` has the same
    limit. It is the limit that :class:`~mciwb.builders.Placer` splits its
    fills by.
