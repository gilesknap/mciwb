Interactive
===========

These classes let a Python script react to what happens in the world while
people play: a function that is called again and again in the background, a
lever that calls a function, and the position of a player. The script must
stay connected, with ``mciwb run`` or ``mciwb shell``. See
`interactive_worlds` for how to use them and when a datapack is the better
tool, and the :doc:`tutorials </tutorials>` for worked examples.

.. autosummary::
    :nosignatures:

    ~mciwb.Player
    ~mciwb.Monitor
    ~mciwb.Switch
    ~mciwb.Wall
    ~mciwb.entity.Entity
    ~mciwb.parse_nbt

The classes for building by hand are here too. They are frozen:

.. autosummary::
    :nosignatures:

    ~mciwb.Signs
    ~mciwb.CopyPaste
    ~mciwb.WallMaker

Players
-------

.. autoclass:: mciwb.Player
    :members:

.. autoexception:: mciwb.PlayerNotInWorldError

Background threads
------------------

.. autoclass:: mciwb.Monitor
    :members:

Each thread has its own RCON client: see :func:`~mciwb.get_client` and
:func:`~mciwb.new_thread`.

Switches
--------

.. autoclass:: mciwb.Switch
    :members:

.. autodata:: mciwb.switch.item_types

Entities
--------

:meth:`world.entities() <mciwb.Iwb.entities>` lists the entities that match
a selector.

.. autoclass:: mciwb.entity.Entity
    :members:

NBT text
--------

.. autofunction:: mciwb.parse_nbt

Signs
-----

.. note::

    ``Signs`` is **frozen**. It works and it is tested, but it is no longer
    being developed: a build script is quicker, and can be run again.

.. autoclass:: mciwb.Signs
    :members:

Copy and paste
--------------

.. note::

    ``CopyPaste`` is **frozen**, like ``Signs``, which drives it. In a
    script use :class:`~mciwb.builders.Schematic`.

.. autoclass:: mciwb.CopyPaste
    :members:

Walls
-----

.. note::

    ``WallMaker``, which draws walls between signs that a player places,
    is **frozen**. ``Wall`` itself still works in a script.

.. autoclass:: mciwb.Wall
    :members:

.. autoclass:: mciwb.WallMaker
    :members:
