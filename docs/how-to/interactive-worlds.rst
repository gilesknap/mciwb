.. _interactive_worlds:

Interactive worlds
==================

There are two ways to make a world do something when a player acts. They
suit different jobs.

.. list-table::
    :header-rows: 1
    :widths: 20 40 40

    * -
      - Live Python
      - Datapack
    * - Where it runs
      - In an mciwb script, connected to the server over RCON
      - Inside the server
    * - What it needs
      - The script running for as long as people play
      - Nothing: it is part of the world
    * - Sharing the world
      - The behaviour stays behind
      - The behaviour goes with the world
    * - How fast it reacts
      - It polls a few times a second
      - Every game tick, 20 times a second
    * - What it can use
      - All of Python: variables, maths, files, the network
      - Minecraft commands and scoreboards

**Live Python** is quick to write and great fun, for your own server and
the people on it. The :doc:`tutorials </tutorials>` have three examples:
exploding snowballs, a lever that builds a tower and a bridge that follows
a player.

**A datapack** is the tool for a world that is to be shared or published,
because the world then works with nothing attached. A build script can
write the datapack's files as it builds. `The Drowned Station
<https://github.com/gilesknap/mciwb/tree/main/examples/station>`_ is made
this way: it has no Python behind it when it is played.

The rest of this page is about live Python.

Keep the script running
-----------------------

:py:class:`~mciwb.Monitor` calls a function again and again in a background
thread. :py:class:`~mciwb.Switch` is a lever, button or pressure plate that
calls a function when it is used: it has a monitor of its own. Their
threads do not keep Python running, and ``mciwb run`` stops every monitor
when the script ends. So the script waits::

    from time import sleep

    from mciwb.imports import Monitor

    monitor = Monitor(watch, name="watcher")
    try:
        while monitor.poll_thread:  # None once the monitor has stopped
            sleep(1)
    except KeyboardInterrupt:
        pass

``mciwb run`` (or ``mciwb shell``, below) must stay connected for as long
as people play.

One client per thread
---------------------

A client is one RCON connection, and each thread has its own. A monitor's
thread opens one when it starts. :py:func:`~mciwb.get_client` returns the
client of the thread that calls it, and everything in mciwb that sends a
command (``world.set_block``, ``player.pos`` and the rest) uses it. So:

- in a function that a monitor or switch calls, call ``get_client()``
  inside the function, each time;
- do not use a ``client`` variable that the main script made, and do not
  pass one to a monitored function.

::

    def light_up():
        client = get_client()  # the monitor thread's own client
        client.setblock(player.pos, Item.TORCH)

A plain ``threading.Thread`` has no client: start threads with
:py:func:`~mciwb.new_thread`, or a ``Monitor`` with ``once=True`` to run
one task in the background.

Stopping monitors
-----------------

- ``monitor.stop()``, or ``Monitor.stop_named("watcher")``, asks a monitor
  to stop. It finishes the call that it is in, and does not wait.
- ``Monitor.stop_all()`` stops every monitor and waits for their threads.
  :py:meth:`world.stop() <mciwb.Iwb.stop>` does the same, and ``mciwb
  run`` and ``mciwb shell`` call it as they exit.
- ``switch.remove()``, or ``Switch.remove_named(name)``, stops a switch
  and takes its block out of the world. ``Switch.stop()`` stops every
  switch and leaves the blocks.
- Ctrl-C ends a script that ``mciwb run`` is running, which stops its
  monitors.

An exception in a monitored function does not stop the monitor. It is
logged, and the function is called again.

Polling cost and latency
------------------------

A monitor calls its functions, sleeps for ``poll_rate`` seconds (0.2
unless you set it), and repeats. So:

- The script learns of a change up to one sleep after it happens, plus the
  time that its commands take. Anything that comes and goes between two
  polls is missed.
- Every poll sends at least one command, whether or not anything has
  changed. A ``Switch`` sends one, five times a second. Ten switches send
  fifty commands a second.
- The commands of one script are sent one at a time, whichever thread they
  come from, so a build that sends many commands slows the script's
  monitors down.
- A monitor does nothing else while one of its functions runs: a switch is
  not read until its callback returns. Put a long job in its own
  ``Monitor(job, once=True)``, as `the gateway demo
  <https://github.com/gilesknap/mciwb/blob/main/src/mciwb/demo/gateway.py>`_
  does.
- The server only finds entities in chunks that are loaded, which means
  near a player.

A smaller ``poll_rate`` reacts sooner and sends more commands. For
something that must happen on the exact tick, use a datapack.

Try things in the shell
-----------------------

``mciwb shell`` opens an `IPython <https://ipython.org>`_ prompt connected
to the server. It has what a script run by ``mciwb run`` has: ``world``,
and every name in ``mciwb.imports``. Monitors run in the background while
you type, so it is the place to try live Python a line at a time::

    $ mciwb shell

    In [1]: world.get_block(Vec3(632, 72, -1658))
    Out[1]: <Item.SAND: 'minecraft:sand'>

    In [2]: def lamp(switch):
       ...:     block = Item.GLOWSTONE if switch.powered else Item.STONE
       ...:     world.set_block(switch.pos + Direction.UP * 3, block)

    In [3]: lever = Switch(Vec3(632, 73, -1656), Item.LEVER, lamp, name="lamp")

    In [4]: Switch.remove_named("lamp")

Modules that you import are reloaded when you edit them, and Tab completes
names. Leaving the shell stops every monitor.

``--player NAME`` names a player who is in the game. It makes that player a
server operator in creative mode (they stay one afterwards), sets
``world.player``, a :py:class:`~mciwb.Player`, and gives the player the
action signs for copying and pasting by hand. The signs are frozen: see
:py:class:`~mciwb.Signs`.

More examples
-------------

The demos in `src/mciwb/demo
<https://github.com/gilesknap/mciwb/tree/main/src/mciwb/demo>`_ are older,
and only the six below are tested, but they show more of what live Python
can do. Each is
a function to import from its module (``from mciwb.demo.snowball import
enable_snowballs``) and call, from the shell or from a script.

.. list-table::
    :header-rows: 1
    :widths: 20 45 35

    * - Demo
      - What it does
      - Call
    * - ``snowball``
      - Exploding snowballs, with a thread for each snowball
      - ``enable_snowballs()``
    * - ``arrows``
      - Arrows that explode where they stick
      - ``enable_explosions()``
    * - ``bat``
      - Keeps a bat over the head of ``world.player``: summon a bat first
      - ``enable_bat()``
    * - ``follow``
      - A pyramid of pumpkins that turns to face ``world.player``
      - ``SpookyPyramid(pos).go()``
    * - ``gate``
      - A gate with a portcullis that a lever opens and closes
      - ``make_gate()``
    * - ``gateway``
      - A gateway with a portcullis and a drawbridge on one lever
      - ``make_gate()``

``bat`` and ``follow`` need a player: start with ``--player NAME``.

``mciwb run`` takes a function in place of a script, as
``MODULE:FUNCTION``. ``snowball``, ``arrows`` and ``bat`` each have a
``main`` function that starts the demo and waits, so this runs one until
Ctrl-C::

    $ mciwb run mciwb.demo.arrows:main

To run a demo from a script of your own, call it and then wait, with the
:py:meth:`~mciwb.Monitor.join` of the monitor that it returns. For example,
save this as ``arrows.py`` and run it with ``mciwb run arrows.py``::

    from mciwb.demo.arrows import enable_explosions

    enable_explosions(power=2).join()

Ctrl-C stops it.

Three more demos are small building examples: ``pagoda``
(``build_pagoda(pos, width=20)``), ``walls`` (``make_walls()``) and
``village`` (``make_village()``), which brings the others together. Their
scripts need not wait, though the walls have the gate in them, and its
lever only works while the script runs. ``gate``,
``gateway``, ``walls`` and ``village`` build at fixed places near the spawn
point of the ``mciwb start`` world, and replace what is there: make a
`backup <backups>` first. For example, save this as ``pagoda.py`` and run it
with ``mciwb run pagoda.py``::

    from mciwb.demo.pagoda import build_pagoda
    from mciwb.imports import Vec3

    build_pagoda(Vec3(650, 73, -1650), width=12)
