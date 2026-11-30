Exploding snowballs
===================

The scripts of the first two tutorials build something and finish. This one
stays connected to the server and reacts to what happens in the game: every
snowball that a player throws explodes where it lands.

You need the server and the game from :doc:`01-first-build`, and to be in
the game to throw the snowballs.

.. warning::

    The explosions are real, and break blocks. Save the world first with
    ``mciwb backup`` (see `backups`), or throw your snowballs away from
    anything that you want to keep.

How it works
------------

Minecraft does not tell a script that something has happened. The script
has to ask, again and again: this is polling. A
:py:class:`~mciwb.Monitor` does the asking. It calls a function of yours
several times a second, in a background thread.

Save :download:`snowballs.py <scripts/snowballs.py>` in your folder.

A snowball vanishes when it lands, so the script cannot ask where one
landed. It asks where every snowball in flight is, and remembers the
answers. A snowball that was there last time and is not there now has
landed, near the last place that it was seen.

No mciwb function lists the snowballs, so ``find_snowballs`` sends a
Minecraft command: ``data get entity`` for every snowball. The reply
describes each one, and two regular expressions pick out its position and
its UUID, the id that tells it from the others:

.. literalinclude:: scripts/snowballs.py
    :start-after: # -- find --
    :end-before: # -- watch --

It calls :py:func:`~mciwb.get_client` for the client to send the command
with, and does so inside the function, each time it is called. Each thread
has its own connection to the server, and ``get_client()`` returns the one
that belongs to the thread that calls it. So a function that a monitor
calls never keeps a client from the main script in a variable (see
`interactive_worlds`).

``watch_snowballs`` is the function that the monitor calls. It compares
the snowballs with those of the last call, and summons TNT with no fuse
where each missing one was:

.. literalinclude:: scripts/snowballs.py
    :start-after: # -- watch --
    :end-before: # -- run --

The last part starts the monitor, with a name and the time to sleep between
calls. Then it waits. A monitor's thread does not keep a script running,
and ``mciwb run`` stops every monitor when the script ends, so the script
sleeps for as long as the monitor has a thread:

.. literalinclude:: scripts/snowballs.py
    :start-after: # -- run --

Run it
------

::

    $ mciwb run snowballs.py
    INFO:   Connected to localhost on 20100
    Throw a snowball. Ctrl-C stops the explosions.

In the game, take snowballs from the creative inventory and throw them.
Each one prints a line in the terminal as it explodes::

    boom at (641, 72, -1650)

The explosions only happen while the script is running. The world itself
has not changed: the behaviour is in the Python script, not in the world.

Stop it
-------

Press Ctrl-C in the terminal. The script ends, and ``mciwb run`` stops the
monitor::

    ^CNo more explosions.
    INFO:   Monitor snowballs stopped
    INFO:   Stopped all monitoring threads

A script can stop a monitor itself with ``monitor.stop()``, or by name with
``Monitor.stop_named("snowballs")``. :py:meth:`world.stop()
<mciwb.Iwb.stop>` stops every monitor and waits for their threads to
finish.

Change it
---------

- Summon something else: ``"lightning_bolt"``, or ``"chicken"``, with no
  third argument.
- A snowball is last seen up to a tenth of a second before it lands, so a
  fast one explodes a block or two short. A smaller ``poll_rate`` looks
  more often, and sends more commands to the server.
- Make arrows explode too: they do not vanish when they land, so see how
  `the arrows demo
  <https://github.com/gilesknap/mciwb/blob/main/src/mciwb/demo/arrows.py>`_
  finds them.

Next: :doc:`04-lever`.
