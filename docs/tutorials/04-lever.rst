A lever that runs Python
========================

A :py:class:`~mciwb.Switch` is a lever, button or pressure plate in the
world that calls a Python function when a player uses it. This tutorial
places a lever that builds a tower: each flick adds a ring of concrete in a
colour picked at random.

Like :doc:`03-snowballs`, the script must be running while you play.

The script
----------

Save :download:`lever.py <scripts/lever.py>` in your folder. It builds at
the spawn point, as the first tutorial does: change ``ORIGIN`` to build
somewhere else.

It clears its site first, and places a block for the lever to sit on (a
``Switch`` puts a lever on top of the block below it):

.. literalinclude:: scripts/lever.py
    :start-after: # -- site --
    :end-before: # -- callback --

The function that the lever calls is its callback. It is given the
``Switch``, and ``switch.powered`` says whether the lever is now on. This
one adds a ring whichever way the lever went. The list ``tower`` is
ordinary Python data that lasts from one flick to the next, and this is
what a script can do that is hard with redstone alone: remember, count,
choose at random, read a file.

.. literalinclude:: scripts/lever.py
    :start-after: # -- callback --
    :end-before: # -- run --

A ``Switch`` watches its lever with a :py:class:`~mciwb.Monitor`, which
reads the lever's state about five times a second. The callback runs in
that monitor's thread, so it calls :py:func:`~mciwb.get_client` itself for
the client to give to ``polygon``.

Creating the ``Switch`` places the lever and starts watching it. Then the
script waits, as the snowballs script does. When it stops it takes the
lever away, because a lever with no script behind it does nothing:

.. literalinclude:: scripts/lever.py
    :start-after: # -- run --

Run it
------

::

    $ mciwb run lever.py
    INFO:   Connected to localhost on 20100
    INFO:   Created switch tower, id 1 at Vec3(x=635, y=74, z=-1651)
    Flick the lever. Ctrl-C stops it.

The lever is on a block of stone bricks at the south side of the site.
Flick it a few times::

    lever on: ring 1 is minecraft:lime_concrete
    lever off: ring 2 is minecraft:red_concrete

Stop it
-------

Press Ctrl-C in the terminal::

    ^CINFO:   Deleted switch 1 at Vec3(x=635, y=74, z=-1651)
    The tower has 2 rings.
    INFO:   Monitor tower stopped
    INFO:   Stopped all monitoring threads

:py:meth:`lever.remove() <mciwb.Switch.remove>` stops watching the lever
and removes it. ``Switch.remove_named("tower")`` does the same by name.
The tower stays: it is made of blocks, which are part of the world.

Change it
---------

- Use ``Item.STONE_BUTTON`` or ``Item.OAK_PRESSURE_PLATE`` in place of
  ``Item.LEVER``. Both call the function twice: when pressed, and when they
  spring back.
- Take a ring off when the lever goes off: fill the top ring with
  ``Item.AIR`` and ``tower.pop()``.
- `The gate demo
  <https://github.com/gilesknap/mciwb/blob/main/src/mciwb/demo/gate.py>`_
  raises and lowers a portcullis with a lever.

Next: :doc:`05-bridge`.
