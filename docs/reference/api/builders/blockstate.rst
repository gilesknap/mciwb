Block states
============

.. automodule:: mciwb.builders.blockstate
    :no-members:

.. autoclass:: mciwb.builders.BlockState
    :members:

..
    Block and DATA_VERSION are written out here because autodoc cannot find
    the documentation of a variable through the mciwb.builders re-export.

.. py:currentmodule:: mciwb.builders

.. py:data:: Block
    :type: ~mciwb.item.Item | str | BlockState

    The type of an argument that takes a block: an :class:`~mciwb.item.Item`, a
    block state string such as ``"minecraft:stone"`` or
    ``"oak_stairs[facing=east]"``, or a :class:`~mciwb.builders.BlockState`.

.. autofunction:: mciwb.builders.facing_name

.. autofunction:: mciwb.builders.stair_shapes

.. autofunction:: mciwb.builders.slab_of

.. autofunction:: mciwb.builders.full_block_of
