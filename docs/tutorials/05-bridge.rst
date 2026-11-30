A bridge that follows you
=========================

A :py:class:`~mciwb.Player` reads where a player is. This tutorial uses one
in a :py:class:`~mciwb.Monitor` to lay a glass bridge under your feet
wherever there is air, so you can walk off a cliff and keep going. The
bridge is 8 blocks long: it melts away behind you.

Like the last two tutorials, the script must be running while you play.

The script
----------

Save :download:`bridge.py <scripts/bridge.py>` in your folder, and change
``PLAYER`` to your player name:

.. literalinclude:: scripts/bridge.py
    :start-at: # the player to follow
    :end-before: # -- follow --

Making a ``Player`` sends nothing to the server. Each time the script reads
``player.pos`` it asks the server for the block that the player's feet are
in. ``lay_bridge`` places glass in the block below that. It uses the
``keep`` mode of ``setblock``, which only replaces air, and the server's
reply says whether the block changed. The ``deque`` remembers the blocks
of the bridge in order, so that the oldest can be taken away:

.. literalinclude:: scripts/bridge.py
    :start-after: # -- follow --
    :end-before: # -- run --

The rest starts the monitor and waits. When the script stops, it takes
away what is left of the bridge. :py:meth:`Monitor.stop_all()
<mciwb.Monitor.stop_all>` waits for the monitor's thread to finish first,
so that no more glass is laid afterwards:

.. literalinclude:: scripts/bridge.py
    :start-after: # -- run --

Run it
------

::

    $ mciwb run bridge.py
    INFO:   Connected to localhost on 20100
    A bridge follows YOUR_NAME. Ctrl-C stops it.

Walk off the edge of something, or out over the sea. Jump to climb: glass
is laid under you at the top of the jump. Flying in creative mode leaves a
trail in the sky.

If the player is not in the game, the monitor logs a warning and looks
again every 5 seconds::

    WARNING:        player YOUR_NAME left, bridge will retry

Stop it
-------

Press Ctrl-C in the terminal, and the bridge goes::

    ^CINFO:   Monitor bridge stopped
    INFO:   Stopped all monitoring threads
    The bridge has gone.
    INFO:   Stopped all monitoring threads

Change it
---------

- A longer ``LENGTH``, or another block: ``Item.ICE``, ``Item.GLOWSTONE``.
- A trail of flowers: place ``Item.POPPY`` in the block the player's feet
  are in, not the one below.
- Follow a mob. A ``Player`` can be any named entity: give a pig a name tag
  and use that name. `The bat demo
  <https://github.com/gilesknap/mciwb/blob/main/src/mciwb/demo/bat.py>`_
  goes the other way, and makes a bat follow the player.

Where next
----------

- `interactive_worlds` explains when to use live Python like this, and when
  a datapack is the better tool. It also lists more examples.
- The :doc:`reference </reference/api/interactive>` describes ``Monitor``,
  ``Switch`` and ``Player`` in full.
