"""
Switches in the world (levers, buttons, pressure plates and tripwire hooks)
that call a Python function when they are used.
"""

from collections.abc import Callable

from mcipc.rcon.enumerations import SetblockMode

from mciwb.geometry import Direction, Vec3
from mciwb.item import Item
from mciwb.logging import log
from mciwb.monitor import Monitor
from mciwb.threads import get_client

SwitchCallback = Callable[["Switch"], None]


item_types = {
    "BUTTON": "[face={face}, facing={facing}]",
    "LEVER": "[face={face}, facing={facing}]",
    "TRIPWIRE_HOOK": "[facing={facing}]",
    "PRESSURE_PLATE": "",
}
"""
supported switch types and the properties to set on them. ``{face}`` and
``{facing}`` stand for the *face* and *facing* of the :class:`~mciwb.Switch`
"""


class Switch:
    """
    A lever, button, pressure plate or tripwire hook that calls a function.

    Creating a Switch places the block in the world, replacing whatever is
    at *position*, and starts a :class:`~mciwb.Monitor` thread that reads
    the block's ``powered`` state about five times a second. Each time the
    state changes, *callback* is called in that thread with the Switch as
    its only argument, and :attr:`~mciwb.Switch.powered` holds the new
    state. A lever calls it once for on and once for off. A button or a
    pressure plate calls it when pressed and again when it springs back.

    The switch only works while the script that made it is running (see
    :class:`~mciwb.Monitor`), and it is not read while *callback* runs: a
    change that comes and goes in that time is missed. The callback is in
    the monitor's thread, so it gets its client from
    :func:`~mciwb.get_client`, as everything in mciwb does.

    The block is placed with the properties in
    :data:`~mciwb.switch.item_types`. By default a lever or button sits on
    top of the block below it, facing north: *face* and *facing* put it on
    a wall or a ceiling, or turn it.

    Args:
        position: Where to place the switch.
        item: The kind of switch. Its name must contain one of the keys of
            :data:`~mciwb.switch.item_types`, so ``Item.LEVER``,
            ``Item.STONE_BUTTON`` and ``Item.OAK_PRESSURE_PLATE`` are all
            accepted.
        callback: The function to call, with this Switch, when the state
            of the switch changes.
        name: A name for the switch and its monitor thread, for
            :meth:`~mciwb.Switch.remove_named`. Defaults to ``"switch"``
            followed by :attr:`~mciwb.Switch.id`.
        face: Where a lever or button is attached: ``"floor"`` (on top of
            the block below), ``"wall"`` or ``"ceiling"``. Other switches
            ignore it.
        facing: The ``facing`` state of a lever, button or tripwire hook:
            one of the horizontal :class:`~mciwb.geometry.Direction`
            values. On a wall, the block points this way, away from the
            wall that it is on. On a floor or ceiling, it turns the block.
            A pressure plate ignores it.

    Raises:
        ValueError: If *item* is not a supported kind of switch. Nothing
            is placed in the world.

    Example::

        from mciwb.imports import Item, Switch, Vec3, get_world

        world = get_world()

        def lamp(switch: Switch) -> None:
            block = Item.GLOWSTONE if switch.powered else Item.STONE
            world.set_block(switch.pos + Vec3(0, 3, 0), block)

        Switch(Vec3(10, 64, 10), Item.LEVER, lamp, name="lamp")
        ...
        Switch.remove_named("lamp")
    """

    #: The switches made by this process that have not been removed, in the
    #: order they were made. Switches made by another script, or in an
    #: earlier run, are not in it.
    switches: list["Switch"] = []

    next_id: int = 0

    def __init__(
        self,
        position: Vec3,
        item: Item,
        callback: SwitchCallback,
        name: str = "",
        face: str = "floor",
        facing: Vec3 = Direction.NORTH,
    ) -> None:
        #: The position of the switch in the world.
        self.pos = position
        #: The function called with this Switch when its state changes.
        self.callback = callback
        Switch.next_id += 1
        #: The number of the switch. It is 1 for the first one made by this
        #: process, 2 for the next and so on.
        self.id = Switch.next_id
        #: The name of the switch, which is also the name of its monitor.
        self.name = name if name else f"switch{self.id}"
        #: The state of the switch when it was last read. True if it is on
        #: (powered), and False until the monitor first sees it on.
        self.powered = False

        for key, val in item_types.items():
            if key in str(item).upper():
                properties = val
                break
        else:
            raise ValueError(f"{item} is not a supported type of switch")

        #: The block state of the switch when on, such as
        #: ``minecraft:lever[powered=true]``, for
        #: :meth:`~mciwb.Switch.check_state`.
        self.on = str(item) + "[powered=true]"
        #: The block state of the switch when off, such as
        #: ``minecraft:lever[powered=false]``.
        self.off = str(item) + "[powered=false]"

        full_item = str(item) + properties.format(
            face=face, facing=Direction.name(facing)
        )
        res = get_client().setblock(position, full_item, mode=SetblockMode.REPLACE)
        if "Changed the block" not in res:
            log.warning(res)
        log.info(f"Created switch {self.name}, id {self.id} at {position}")

        #: The :class:`~mciwb.Monitor` whose thread reads the switch's state.
        self.monitor = Monitor(self._poll, name=self.name)
        Switch.switches.append(self)

    @classmethod
    def remove_named(cls, name: str):
        """
        Remove every switch with the given name from the world.

        Does nothing if there is no such switch in
        :attr:`~mciwb.Switch.switches`.

        Args:
            name: The name given to the switch when it was made.
        """
        for switch in list(cls.switches):
            if switch.name == name:
                switch.remove()
        # fail silently if the switch isn't found

    def remove(self):
        """
        Remove the switch from the world and stop watching it.

        The switch is taken out of :attr:`~mciwb.Switch.switches`, its
        monitor is stopped and its block is replaced with air.
        """
        if self in self.switches:
            self.switches.remove(self)
        self.monitor.stop()
        get_client().setblock(self.pos, str(Item.AIR), mode=SetblockMode.REPLACE)
        log.info(f"Deleted switch {self.id} at {self.pos}")

    @classmethod
    def stop(cls):
        """
        Stop monitoring the state of all switches.

        The switches stay in the world, and in
        :attr:`~mciwb.Switch.switches`, but their callbacks are no longer
        called. Monitoring can not be started again: make new switches
        instead.
        """
        for switch in cls.switches:
            switch.monitor.stop()

    def check_state(self, state: str) -> bool:
        """
        Test whether the switch's block is in a given state.

        Args:
            state: The block and state to test for, as in the ``execute if
                block`` command: normally :attr:`~mciwb.Switch.on` or
                :attr:`~mciwb.Switch.off`.

        Returns:
            True if the block at :attr:`~mciwb.Switch.pos` matches *state*.
        """
        res = get_client().execute.if_.block(self.pos, state).run("seed")
        return "Seed" in res

    def _poll(self):
        if self.powered:
            if self.check_state(self.off):
                self.powered = False
                if self.callback:
                    self.callback(self)
        else:
            if self.check_state(self.on):
                self.powered = True
                if self.callback:
                    self.callback(self)
