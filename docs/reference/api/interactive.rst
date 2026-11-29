Interactive (frozen)
====================

These classes are for building by hand: a player in the game works together
with an IPython session started by ``mciwb shell``. They place signs and
levers that run Python functions, follow a player around, and copy and
paste regions that the player marks out.

.. note::

    This side of mciwb is **frozen**. It works and it is tested, but it is
    no longer being developed, and scripts run with ``mciwb run`` are now
    the main way to use mciwb. For new work use :class:`~mciwb.Iwb` and the
    :doc:`builders <builders>`.

.. autosummary::
    :nosignatures:

    ~mciwb.Player
    ~mciwb.Monitor
    ~mciwb.Switch
    ~mciwb.Signs
    ~mciwb.CopyPaste
    ~mciwb.Wall
    ~mciwb.WallMaker
    ~mciwb.parse_nbt

Players
-------

.. autoclass:: mciwb.Player
    :members:

.. autoexception:: mciwb.PlayerNotInWorldError

Background threads
------------------

.. autoclass:: mciwb.Monitor
    :members:

Switches
--------

.. autoclass:: mciwb.Switch
    :members:

.. autodata:: mciwb.switch.item_types

Signs
-----

.. autoclass:: mciwb.Signs
    :members:

Copy and paste
--------------

.. autoclass:: mciwb.CopyPaste
    :members:

Walls
-----

.. autoclass:: mciwb.Wall
    :members:

.. autoclass:: mciwb.WallMaker
    :members:

NBT text
--------

.. autofunction:: mciwb.parse_nbt
