"""
Block states: a block id with its properties and block entity data.

A block state is written as Minecraft's ``setblock`` command takes it: the
block id, then any properties in square brackets, then any block entity
data in braces. For example
``minecraft:oak_stairs[facing=east,half=bottom,shape=straight]``, or
``minecraft:oak_sign[rotation=4]{front_text:{messages:["Hi","","",""]}}``.

Every builder takes its blocks as a :data:`~mciwb.builders.Block`: an
:class:`~mciwb.item.Item`, a string in this form (``minecraft:`` may be left
out), or a :class:`~mciwb.builders.BlockState`.
:class:`~mciwb.builders.BlockState` parses and formats these strings,
changes their properties, and rotates and mirrors them about the y axis,
which is how a :class:`~mciwb.builders.Schematic` is turned.

The functions here help with stairs. :func:`~mciwb.builders.facing_name`
gives the property value for a direction,
:func:`~mciwb.builders.slab_of` and :func:`~mciwb.builders.full_block_of`
find the slab and the full block of the same material, and
:func:`~mciwb.builders.stair_shapes` works out the ``shape`` that Minecraft
gives each block in a layer of stairs, so that a builder can send the
states that the server would settle on anyway.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from mciwb.geometry import Direction, Vec3
from mciwb.item import Item

__all__ = [
    "Block",
    "BlockState",
    "facing_name",
    "full_block_of",
    "slab_of",
    "stair_shapes",
]

# the four horizontal directions in clockwise order, viewed from above
_CLOCKWISE = ["north", "east", "south", "west"]
_VECTORS = {
    "north": Direction.NORTH,
    "east": Direction.EAST,
    "south": Direction.SOUTH,
    "west": Direction.WEST,
    "up": Direction.UP,
    "down": Direction.DOWN,
}
_MIRRORS = {
    "x": {"east": "west", "west": "east"},
    "z": {"north": "south", "south": "north"},
}
# canonical order of the direction words in a rail shape e.g. south_east
_RAIL_ORDER = ["north", "south", "east", "west"]
_RAIL_WORDS = {*_RAIL_ORDER, "ascending"}
_HANDED = {"left": "right", "right": "left"}


def facing_name(direction: Vec3) -> str:
    """
    Give the block state name of a direction.

    This is the value that properties such as ``facing`` take.

    Args:
        direction: One of the six values of :class:`~mciwb.geometry.Direction`, or a
            :class:`~mciwb.geometry.Vec3` equal to one.

    Returns:
        ``"north"``, ``"east"``, ``"south"``, ``"west"``, ``"up"`` or
        ``"down"``.

    Raises:
        ValueError: If *direction* is not one of the six directions.

    Example:
        >>> facing_name(Direction.EAST)
        'east'
    """
    for name, vector in _VECTORS.items():
        if tuple(vector) == tuple(direction):
            return name
    raise ValueError(f"{direction} is not a Direction")


#: a property value for `BlockState.of` and `BlockState.with_props`
PropValue = str | bool | int | Vec3


def _prop_value(value: PropValue) -> str:
    """The block state text of a property value"""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int):
        return str(value)
    return facing_name(value)


def _block_id(name: str) -> str:
    name = name.strip()
    return name if ":" in name else f"minecraft:{name}"


_CLOSERS = {"{": "}", "[": "]"}


def _snbt_end(text: str, start: int) -> int:
    """
    The index just after the SNBT compound ``{...}`` that starts at
    *text[start]*. Skips quoted strings (``"..."`` or ``'...'``, with
    backslash escapes), so brackets and braces inside them do not count.

    Raises:
        ValueError: If the compound is not closed, or its brackets do not
            match.
    """
    if text[start : start + 1] != "{":
        raise ValueError("block entity data must start with '{'")
    stack: list[str] = []
    quote = ""
    i = start
    while i < len(text):
        char = text[i]
        if quote:
            if char == "\\":
                i += 1  # skip the escaped character
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char in _CLOSERS:
            stack.append(_CLOSERS[char])
        elif char in "]}":
            if not stack or stack.pop() != char:
                raise ValueError(f"unmatched '{char}' in block entity data")
            if not stack:
                return i + 1
        i += 1
    raise ValueError("unclosed block entity data")


def _check_nbt(nbt: str) -> str:
    """*nbt* stripped, after checking that it is one SNBT compound or empty"""
    nbt = nbt.strip()
    if nbt and _snbt_end(nbt, 0) != len(nbt):
        raise ValueError(f"unexpected text after block entity data '{nbt}'")
    return nbt


@dataclass(frozen=True)
class BlockState:
    """
    A block id, its block state properties and its block entity data.

    Make one with :meth:`~mciwb.builders.BlockState.parse` or
    :meth:`~mciwb.builders.BlockState.of`, which add ``minecraft:`` to a
    bare block id and check the block entity data. The constructor itself
    stores what it is given, unchecked. A state cannot be changed:
    :meth:`~mciwb.builders.BlockState.with_props`,
    :meth:`~mciwb.builders.BlockState.with_nbt`,
    :meth:`~mciwb.builders.BlockState.rotate` and
    :meth:`~mciwb.builders.BlockState.mirror` return a new one.

    States are equal when their id, properties and block entity data are
    equal, whatever the order of the properties, and they can be used as
    dictionary keys.

    ``str(state)`` gives the form that ``setblock`` and ``fill`` accept, and
    that Sponge schematic palettes use, with the properties in alphabetical
    order::

        >>> state = BlockState.of(Item.OAK_STAIRS, facing="east", half="bottom")
        >>> str(state)
        'minecraft:oak_stairs[facing=east,half=bottom]'
        >>> str(state.rotate(1))
        'minecraft:oak_stairs[facing=south,half=bottom]'
        >>> BlockState.parse("stone").name
        'minecraft:stone'
        >>> sign = BlockState.parse("oak_sign[rotation=4]{front_text:{}}")
        >>> sign.nbt
        '{front_text:{}}'
    """

    #: The namespaced block id, for example ``"minecraft:oak_stairs"``.
    name: str
    #: The block state properties, for example ``{"facing": "east"}``.
    #: Properties that are not given take the block's default value when
    #: the block is placed.
    props: Mapping[str, str] = field(default_factory=dict)
    #: The block entity data (the contents of a chest, the text of a sign)
    #: as SNBT text, including its braces, for example
    #: ``'{Items:[{Slot:0b,id:"minecraft:apple",count:3}]}'``, or ``""`` for
    #: none. ``setblock`` and ``fill`` give it to every block they place.
    #: It is compared as text, so states that differ only in the spacing or
    #: order of their NBT are not equal.
    nbt: str = ""

    @classmethod
    def parse(cls, block: Block) -> BlockState:
        """
        Make a block state from any kind of block.

        Args:
            block: An :class:`~mciwb.item.Item`, a block state string, or a
                :class:`~mciwb.builders.BlockState`, which is returned as it
                is. A string may leave out ``minecraft:``, and may end with
                block entity data in SNBT, as ``setblock`` takes it:
                ``"chest[facing=west]{Items:[...]}"``.

        Returns:
            The block state. Whether the block and its properties exist is
            not checked: the server does that when the block is placed.

        Raises:
            ValueError: If a string is not in the form of a block state: no
                block id, a property without ``=``, brackets or braces that
                do not match, or text after the block entity data.

        Example:
            >>> BlockState.parse("oak_stairs[facing=east]").props
            {'facing': 'east'}
        """
        if isinstance(block, BlockState):
            return block
        if isinstance(block, Item):
            return cls(block.value)
        text = str(block).strip()
        end = len(text)
        for i, char in enumerate(text):
            if char in "[{":
                end = i
                break
        name, rest = text[:end], text[end:]
        if not name.strip():
            raise ValueError(f"invalid block state '{block}': no block id")
        props: dict[str, str] = {}
        if rest.startswith("["):
            close = rest.find("]")
            if close < 0:
                raise ValueError(f"invalid block state '{block}'")
            for pair in rest[1:close].split(","):
                if pair.strip():
                    key, sep, value = pair.partition("=")
                    if not sep:
                        raise ValueError(f"invalid block state '{block}'")
                    props[key.strip()] = value.strip()
            rest = rest[close + 1 :]
        if rest and not rest.startswith("{"):
            raise ValueError(f"invalid block state '{block}'")
        try:
            nbt = _check_nbt(rest)
        except ValueError as error:
            raise ValueError(f"invalid block state '{block}': {error}") from None
        return cls(_block_id(name), props, nbt)

    @classmethod
    def of(cls, block: Block, **props: PropValue) -> BlockState:
        """
        Make a block state from a block and extra properties.

        Args:
            block: The block, as for
                :meth:`~mciwb.builders.BlockState.parse`. Its block entity
                data is kept.
            **props: The properties to set, replacing any that the block
                already has. A value may be a string, a
                :class:`~mciwb.geometry.Direction` (converted to its name, as by
                :func:`~mciwb.builders.facing_name`), a bool (``true`` or
                ``false``) or an int (its digits).

        Returns:
            The block state.

        Raises:
            ValueError: If *block* is a string that is not a valid block
                state, or a value is a :class:`~mciwb.geometry.Vec3` that is not a
                direction.

        Example:
            >>> str(BlockState.of(Item.OAK_STAIRS, facing=Direction.EAST))
            'minecraft:oak_stairs[facing=east]'
            >>> str(BlockState.of(Item.SNOW, layers=3))
            'minecraft:snow[layers=3]'
        """
        return cls.parse(block).with_props(**props)

    def with_props(self, **props: PropValue) -> BlockState:
        """
        Make a copy of this state with some properties added or replaced.

        Args:
            **props: The properties to set. A value may be a string, a
                :class:`~mciwb.geometry.Direction` (converted to its name), a bool
                (``true`` or ``false``) or an int (its digits).

        Returns:
            The new block state. The other properties and the block entity
            data are kept.

        Raises:
            ValueError: If a value is a :class:`~mciwb.geometry.Vec3` that is not a
                direction.

        Example:
            >>> slab = BlockState.parse("oak_slab[type=bottom]")
            >>> str(slab.with_props(type="top", waterlogged=True))
            'minecraft:oak_slab[type=top,waterlogged=true]'
        """
        new = dict(self.props)
        for key, value in props.items():
            new[key] = _prop_value(value)
        return replace(self, props=new)

    def with_nbt(self, nbt: str | None) -> BlockState:
        """
        Make a copy of this state with its block entity data replaced.

        Args:
            nbt: The block entity data as SNBT text, one compound in braces.
                ``None`` or ``""`` removes the data.

        Returns:
            The new block state.

        Raises:
            ValueError: If *nbt* is not one SNBT compound ``{...}``.

        Example:
            >>> apple = '{Items:[{Slot:0b,id:"minecraft:apple",count:3}]}'
            >>> chest = BlockState.parse("chest[facing=west]").with_nbt(apple)
            >>> str(chest.with_nbt(None))
            'minecraft:chest[facing=west]'
        """
        return replace(self, nbt=_check_nbt(nbt or ""))

    def __hash__(self) -> int:
        return hash((self.name, tuple(sorted(self.props.items())), self.nbt))

    @property
    def item(self) -> Item:
        """
        The :class:`~mciwb.item.Item` for this block, without its properties.

        Raises:
            ValueError: If the block is not in :class:`~mciwb.item.Item`, such as
                a block from a mod or from a newer Minecraft release.
        """
        return Item(self.name)

    @property
    def is_air(self) -> bool:
        """Whether this is ``air``, ``cave_air`` or ``void_air``."""
        return self.name in (
            "minecraft:air",
            "minecraft:cave_air",
            "minecraft:void_air",
        )

    def __str__(self) -> str:
        if not self.props:
            return self.name + self.nbt
        props = ",".join(f"{key}={value}" for key, value in sorted(self.props.items()))
        return f"{self.name}[{props}]{self.nbt}"

    def _map_directions(self, turn: dict[str, str], handed: bool) -> BlockState:
        """
        Apply a mapping of horizontal direction names to the properties that
        hold directions: facing, rotation-like names, axis, connection
        properties named after directions (fences, walls, redstone ...) and
        rail shapes. If *handed* the mapping is a reflection, so left and
        right swap too.
        """
        props: dict[str, str] = {}
        for key, value in self.props.items():
            new_key = turn.get(key, key)
            if key in ("facing", "horizontal_facing", "orientation"):
                parts = value.split("_")
                value = "_".join(turn.get(part, part) for part in parts)
            elif key == "shape" and value.split("_")[0] in ("inner", "outer"):
                if handed:
                    kind, side = value.split("_")
                    value = f"{kind}_{_HANDED[side]}"
            elif key == "shape" and set(value.split("_")) <= _RAIL_WORDS:
                # rail shapes e.g. north_south, ascending_east, south_west
                parts = [turn.get(part, part) for part in value.split("_")]
                if "ascending" not in parts:
                    parts.sort(key=_RAIL_ORDER.index)
                value = "_".join(parts)
            elif key in ("hinge", "type") and value in _HANDED and handed:
                value = _HANDED[value]
            props[new_key] = value
        return replace(self, props=props)

    def rotate(self, steps: int = 1) -> BlockState:
        """
        Make a copy of this state turned about the y axis.

        Updates ``facing``, ``axis``, ``rotation`` (signs, banners, heads),
        the connections named after directions (fences, walls, panes,
        redstone) and the ``shape`` of rails. Block entity data is kept
        unchanged.

        Args:
            steps: The number of quarter turns clockwise, viewed from above,
                so that north becomes east. Negative numbers turn
                anticlockwise.

        Returns:
            The turned block state: this one itself after a whole number of
            full turns.

        Example:
            >>> str(BlockState.parse("oak_fence[east=true]").rotate(1))
            'minecraft:oak_fence[south=true]'
        """
        steps %= 4
        if steps == 0:
            return self
        turn = {name: _CLOCKWISE[(i + steps) % 4] for i, name in enumerate(_CLOCKWISE)}
        state = self._map_directions(turn, handed=False)
        props = dict(state.props)
        if steps % 2 and props.get("axis") in ("x", "z"):
            props["axis"] = "z" if props["axis"] == "x" else "x"
        if "rotation" in props:
            props["rotation"] = str((int(props["rotation"]) + 4 * steps) % 16)
        return replace(self, props=props)

    def mirror(self, axis: str) -> BlockState:
        """
        Make a mirror image copy of this state.

        Updates the same properties as
        :meth:`~mciwb.builders.BlockState.rotate`, and also swaps left and
        right: the corner ``shape`` of stairs (``outer_left`` becomes
        ``outer_right``), the ``hinge`` of a door and the ``type`` of a
        double chest. Block entity data is kept unchanged.

        Args:
            axis: The axis to mirror along: ``"x"`` swaps east and west,
                ``"z"`` swaps north and south.

        Returns:
            The mirrored block state.

        Raises:
            ValueError: If *axis* is not ``"x"`` or ``"z"``.

        Example:
            >>> str(BlockState.parse("oak_door[facing=east,hinge=left]").mirror("x"))
            'minecraft:oak_door[facing=west,hinge=right]'
        """
        if axis not in _MIRRORS:
            raise ValueError("axis must be 'x' or 'z'")
        state = self._map_directions(_MIRRORS[axis], handed=True)
        props = dict(state.props)
        if "rotation" in props:
            # rotation 0 is south, counting sixteenths of a turn clockwise
            centre = 16 if axis == "x" else 8
            props["rotation"] = str((centre - int(props["rotation"])) % 16)
        return replace(self, props=props)


Block = Item | str | BlockState
"""A block: an ``Item``, a block state string such as ``"minecraft:stone"``
or ``"oak_stairs[facing=east]"``, or a `BlockState`"""


def _turn(name: str, quarter_turns: int) -> str:
    return _CLOCKWISE[(_CLOCKWISE.index(name) + quarter_turns) % 4]


def stair_shapes(stairs: Mapping[tuple[int, int], str]) -> dict[tuple[int, int], str]:
    """
    Work out the ``shape`` that Minecraft gives each block in a layer of stairs.

    The layer is one horizontal layer of stairs that all have the same
    ``half``. Nothing is sent to the server.

    A stairs block's ``facing`` is the side of its full height step, so
    people walking up it travel in that direction. A corner forms when the
    stairs in front of (or behind) it face across it: ``outer_left`` has its
    high corner on the ``facing`` side and the side anticlockwise from it,
    ``outer_right`` on the clockwise side. This follows
    ``StairBlock.getStairsShape`` in Minecraft.

    Args:
        stairs: The ``facing`` of each stairs block (``"north"``,
            ``"east"``, ``"south"`` or ``"west"``), keyed by ``(x, z)``.

    Returns:
        The ``shape`` of each stairs block, keyed by ``(x, z)``:
        ``"straight"``, ``"inner_left"``, ``"inner_right"``,
        ``"outer_left"`` or ``"outer_right"``.

    Example:
        The north west corner of a ring of stairs that face inwards, as in
        a hip roof:

        >>> stair_shapes({(0, 0): "south", (1, 0): "south", (0, 1): "east"})
        {(0, 0): 'outer_left', (1, 0): 'straight', (0, 1): 'straight'}
    """

    def neighbour(pos: tuple[int, int], name: str) -> str | None:
        vector = _VECTORS[name]
        return stairs.get((pos[0] + int(vector.x), pos[1] + int(vector.z)))

    def can_take_shape(pos: tuple[int, int], facing: str, side: str) -> bool:
        return neighbour(pos, side) != facing

    shapes = {}
    for pos, facing in stairs.items():
        shape = "straight"
        front = neighbour(pos, facing)
        back = neighbour(pos, _turn(facing, 2))
        if (
            front is not None
            and front not in (facing, _turn(facing, 2))
            and can_take_shape(pos, facing, _turn(front, 2))
        ):
            side = "left" if front == _turn(facing, -1) else "right"
            shape = f"outer_{side}"
        elif (
            back is not None
            and back not in (facing, _turn(facing, 2))
            and can_take_shape(pos, facing, back)
        ):
            side = "left" if back == _turn(facing, -1) else "right"
            shape = f"inner_{side}"
        shapes[pos] = shape
    return shapes


def _stairs_base(stairs: Block) -> str:
    name = BlockState.parse(stairs).name
    if not name.endswith("_stairs"):
        raise ValueError(f"{name} is not a stairs block")
    return name.removeprefix("minecraft:").removesuffix("_stairs")


def slab_of(stairs: Block) -> Item:
    """
    Find the slab made of the same material as a stairs block.

    Args:
        stairs: A stairs block. Its properties are ignored.

    Returns:
        The slab, for example ``Item.OAK_SLAB`` for ``Item.OAK_STAIRS``.

    Raises:
        ValueError: If *stairs* is not a stairs block, or there is no
            matching slab in :class:`~mciwb.item.Item`.

    Example:
        >>> slab_of(Item.OAK_STAIRS)
        <Item.OAK_SLAB: 'minecraft:oak_slab'>
    """
    base = _stairs_base(stairs)
    try:
        return Item(f"{base}_slab")
    except ValueError:
        raise ValueError(f"no slab matches {stairs}, give one explicitly") from None


def full_block_of(stairs: Block) -> Item:
    """
    Find the full block made of the same material as a stairs block.

    The block is found by its name: for ``<name>_stairs`` it is the first
    of ``<name>_planks``, ``<name>s``, ``<name>_block`` and ``<name>`` that
    is in :class:`~mciwb.item.Item`.

    Args:
        stairs: A stairs block. Its properties are ignored.

    Returns:
        The full block, for example ``Item.OAK_PLANKS`` for
        ``Item.OAK_STAIRS``.

    Raises:
        ValueError: If *stairs* is not a stairs block, or no block matches.

    Example:
        >>> full_block_of(Item.OAK_STAIRS)
        <Item.OAK_PLANKS: 'minecraft:oak_planks'>
        >>> full_block_of("stone_brick_stairs")
        <Item.STONE_BRICKS: 'minecraft:stone_bricks'>
    """
    base = _stairs_base(stairs)
    for name in (f"{base}_planks", f"{base}s", f"{base}_block", base):
        try:
            return Item(name)
        except ValueError:
            continue
    raise ValueError(f"no full block matches {stairs}, give one explicitly")
