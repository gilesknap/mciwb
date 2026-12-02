.. _undo_howto:

Undo a build
============

A build script can spoil what is already there: a wrong coordinate, and a
``fill`` has gone through the middle of a house. Take a snapshot of the
region before the build, and undo puts it back.

Snapshot, build, undo
---------------------

Give two opposite corners of a region that holds everything the build could
change, X Y Z then X Y Z::

    $ mciwb snapshot 620 60 -1670 645 90 -1645 --name before-tower
    $ mciwb run tower.py
    $ mciwb undo before-tower

``mciwb run`` can take the snapshot itself, just before it runs the script::

    $ mciwb run --snapshot 620 60 -1670 645 90 -1645 tower.py
    $ mciwb undo

Without a name a snapshot is named with the date and time, and ``mciwb
undo`` restores the newest one. ``mciwb snapshots`` lists them, oldest
first, with the region that each one holds::

    $ mciwb snapshots
    before-tower  2026-12-01 10:41:07  (620, 60, -1670) to (645, 90, -1645) (26x31x26)  from world files

A script can do the same with its ``world``:

.. code-block:: python

    a, b = Vec3(620, 60, -1670), Vec3(645, 90, -1645)
    world.snapshot(a, b, "before-tower")
    build_tower()
    ...
    world.undo("before-tower")     # or world.undo() for the newest
    for snap in world.snapshots():
        print(snap)

Snapshots are Sponge schematic files (``.schem``) in ``~/mciwb-snapshots``,
so they are still there after the script has ended and the server has
restarted, and :class:`~mciwb.builders.Schematic` or WorldEdit can load
them. A snapshot is never replaced: taking one with a name that is in use
is an error, because the new one might be of the damage. Undo keeps the
snapshot, and you can undo to an older one by name. Delete the files when
you no longer want them.

Undo reads the region again and only places the blocks that differ from
the snapshot, air included. Blocks that the build did not touch are left
alone. The region must be in loaded chunks: near a player, or loaded with
``forceload add X1 Z1 X2 Z2``.

What a snapshot holds
---------------------

That depends on how mciwb reads the blocks.

From the world's files
    Every block with all of its block states: which way doors, torches and
    furnaces face, open trapdoors, the level of water. This is used when the
    world folder is on this machine. It is found for the server of
    ``mciwb start`` in its default folder. For another folder, give
    ``--folder`` to ``mciwb snapshot`` and ``mciwb undo``, or set
    ``world.world_folder`` in a script. It is fast, and there is no limit
    on the size of the region.

Over RCON
    The blocks, with the states of stairs, slabs, doors, beds, two block
    high plants, and logs and other pillars only: a door comes back whole, facing the way it did, open
    or closed. Every other block comes back in its default state: a lever,
    a trapdoor or a sign does not face the way it did, and a wall torch or
    a wall sign comes back as a standing one, which may then fall off. One
    command is sent for each block, so a region of more than 32768 blocks
    is refused. This is used for a server on another machine.

The line that ``mciwb snapshots`` prints for a snapshot ends with how it was
read.

What it cannot restore
----------------------

- **Block entity data**: the contents of chests, barrels and furnaces, the
  text of signs, the commands of command blocks. A chest that the build
  did not touch keeps its contents, because undo does not place it again.
  One that the build removed or changed comes back empty.
- **Entities**: mobs, villagers, item frames, paintings, armour stands,
  minecarts and boats. Undo neither brings back the ones that were there
  nor removes the ones that the build summoned.
- **Blocks outside the region**: water or lava that the build let out, fire
  that spread, or a ``fill`` that went further than you expected.
- **Other dimensions**: snapshots are of the overworld.

Undo places blocks with ``setblock`` and ``fill``, and the game then
updates their neighbours as usual, so sand may fall and water may flow
again.

For an exact copy of everything, back up the whole world before the build
and restore that: see :ref:`backups`. A restore stops and restarts the
server and puts the whole world back as it was, so use a snapshot for a
quick undo of one site, and a backup before anything that you could not
bear to lose.
