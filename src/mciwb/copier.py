"""
Copy and paste of a selected box of blocks, as used by the command signs.
"""

from mcipc.rcon.enumerations import CloneMode, MaskMode

from mciwb.geometry import Vec3, Volume
from mciwb.item import Item
from mciwb.logging import log
from mciwb.threads import get_client

zero = Vec3(0, 0, 0)


class CopyPaste:
    """
    Select a box of blocks in the world, then copy, fill or clear it.

    A CopyPaste holds two things:

    - the **selection**: a box of blocks with opposite corners
      :attr:`~mciwb.CopyPaste.start_pos` and
      :attr:`~mciwb.CopyPaste.stop_pos`. Nothing is read from the world
      when it is set: the blocks are copied by the server at the time of
      each paste.
    - the **paste point**, :attr:`~mciwb.CopyPaste.paste_pos`: where the
      copy of the start corner last went. Selecting moves it back to the
      start corner.

    Set the selection with two calls of :meth:`~mciwb.CopyPaste.select`
    (one for each corner) or with :meth:`~mciwb.CopyPaste.apply_volume`,
    and change it with :meth:`~mciwb.CopyPaste.expand` and
    :meth:`~mciwb.CopyPaste.expand_to`. Then
    :meth:`~mciwb.CopyPaste.paste` copies it somewhere else, any number of
    times. :meth:`~mciwb.CopyPaste.fill` and
    :meth:`~mciwb.CopyPaste.clear` work on the box at the paste point:
    the selection itself until something is pasted, and the latest pasted
    copy after that.

    The other methods fail until a selection has been made.

    The ``select``, ``paste``, ``expand`` and ``clear`` command signs of
    :class:`~mciwb.Signs` call the methods of its CopyPaste, which is
    ``world.copier`` for the player added with
    :meth:`~mciwb.Iwb.add_player`.

    Example::

        from mciwb.imports import CopyPaste, Vec3

        copier = CopyPaste()
        copier.select(Vec3(4, 68, 4))
        copier.select(Vec3(0, 64, 0))  # the start corner
        # two copies, each with its copy of the start corner at the point
        copier.paste(Vec3(10, 64, 0))
        copier.paste(Vec3(20, 64, 0))
        copier.clear()  # removes the second copy
    """

    def __init__(self):
        #: The corner of the selection that was selected last, or None
        #: before the first select. Pasting puts the copy of this corner at
        #: the paste point.
        self.start_pos: Vec3 = None  # type: ignore
        #: The opposite corner of the selection. It is the point selected
        #: before :attr:`~mciwb.CopyPaste.start_pos`, or None before the
        #: first select.
        self.stop_pos: Vec3 = None  # type: ignore
        #: The paste point. It is where the last paste put the copy of the
        #: start corner, or the start corner itself since the last select.
        #: None before the first select.
        self.paste_pos: Vec3 = None  # type: ignore
        self._clone_dest = zero
        #: The vector from the start corner to the stop corner of the
        #: selection. Each part is one less than the number of blocks along
        #: that axis, and is negative where the stop corner is the lower.
        self.size = zero

    def to_volume(self) -> Volume:
        """
        Get the selection as a volume.

        Returns:
            The :class:`~mciwb.geometry.Volume` with the selection's two corners as
            its opposite corners.
        """
        v = Volume.from_corners(self.start_pos, self.stop_pos)
        return v

    def apply_volume(self, vol: Volume):
        """
        Set the selection from a volume.

        The start corner of the selection, and the paste point, are set to
        the start of the volume (its lowest corner), and the stop corner to
        its end.

        Args:
            vol: The volume to select.
        """
        self.select(vol.end)
        self.select(vol.start)

    def get_commands(self):
        """
        Get the command signs for copy and paste, with the method for each.

        :class:`~mciwb.Signs` uses this for its first set of signs.

        Returns:
            A dictionary of sign text to the method that the sign calls
            with the position it points at: ``"select"`` to
            :meth:`~mciwb.CopyPaste.select`, ``"paste"`` to
            :meth:`~mciwb.CopyPaste.paste`, ``"expand"`` to
            :meth:`~mciwb.CopyPaste.expand_to` and ``"clear"`` to
            :meth:`~mciwb.CopyPaste.clear`.
        """
        return {
            "select": self.select,
            "paste": self.paste,
            "expand": self.expand_to,
            "clear": self.clear,
        }

    def select(self, pos: Vec3):
        """
        Select a corner of the box of blocks to copy.

        *pos* becomes the start corner, and the previous start corner
        becomes the stop corner, so the selection is always the box between
        the last two points selected. After the first call it is the single
        block at *pos*. The paste point moves to *pos* as well.

        Args:
            pos: The new start corner. Its coordinates are rounded down to
                whole numbers for the start corner. On the first call the
                stop corner is *pos* as it was given, not rounded, so pass
                whole numbers to select exactly one block.
        """
        self.stop_pos = self.start_pos or pos  # init both to the same for first time
        self.start_pos = pos.with_ints()
        self.size = self.stop_pos - self.start_pos
        self._set_paste(Vec3(self.start_pos.x, self.start_pos.y, self.start_pos.z))

    def _set_paste(self, pos: Vec3):
        """
        Set the paste point to the specified position
        """
        self.paste_pos = pos
        # adjust clone dest so the paste corner matches the start paste buffer
        self._clone_dest = self.paste_pos
        x_off = self.size.x if self.size.x < 0 else 0
        y_off = self.size.y if self.size.y < 0 else 0
        z_off = self.size.z if self.size.z < 0 else 0
        self._clone_dest += Vec3(x_off, y_off, z_off)

    def paste(self, pos: Vec3, force=True):
        """
        Copy the blocks of the selection to another place.

        The copy is placed so that the copy of the start corner (the
        corner selected last) is at *pos*, and it extends from there in
        the same directions as the selection does. Every block is copied,
        air included, with the ``clone`` command. *pos* becomes the paste
        point. The server's reply is logged.

        Args:
            pos: Where to put the copy of the start corner.
            force: If True (the default), the copy may overlap the
                selection. If False, the server refuses to make a copy
                that would overlap.
        """
        client = get_client()
        self._set_paste(pos)
        mode = CloneMode.FORCE if force else CloneMode.NORMAL
        result = client.clone(
            self.start_pos,
            self.stop_pos,
            self._clone_dest,
            mask_mode=MaskMode.REPLACE,
            clone_mode=mode,
        )
        log.info(result)

    def paste_safe(self, pos: Vec3):
        """
        Copy the blocks of the selection, unless the copy would overlap it.

        The same as :meth:`~mciwb.CopyPaste.paste` with ``force=False``:
        the server refuses to make a copy that overlaps the selection. The
        paste point still moves to *pos*.

        Args:
            pos: Where to put the copy of the start corner.
        """
        self.paste(pos, force=False)

    def fill(self, pos: Vec3 = zero, item: Item = Item.AIR):
        """
        Fill the box at the paste point with one kind of block.

        The box has the size of the selection and its start corner at the
        paste point. So after a paste it is the copy just made, and after a
        select (with no paste since) it is the selection itself. The
        server's reply is logged.

        Args:
            pos: An offset to move the filled box by, from the paste
                point. The default is no offset.
            item: The block to fill with. The default is air, which
                clears the box.
        """
        client = get_client()

        offset = pos
        end = self.paste_pos + self.size + offset
        result = client.fill(self.paste_pos + offset, end, item.value)
        log.info(result)

    def clear(self, _: Vec3 = zero):
        """
        Clear the box at the paste point, by filling it with air.

        This is :meth:`~mciwb.CopyPaste.fill` with its defaults. After a
        paste it removes the copy just made, not the selection. After a
        select (with no paste since) it empties the selection itself.

        Args:
            _: Ignored. It is there so that this method can be the
                callback of the ``clear`` command sign, which is called
                with a position.
        """
        self.fill()

    def expand_to(self, pos: Vec3):
        """
        Grow the selection so that it includes a point.

        On each axis where *pos* is outside the selection, the nearer face
        of the selection moves outwards to *pos*. The selection never
        shrinks. The paste point moves back to the start corner.

        Args:
            pos: The point to include in the selection.
        """
        # use mutable start and stop here to make the code more readable
        start = self.start_pos._asdict()
        stop = self.stop_pos._asdict()

        for dim in ["x", "y", "z"]:
            if start[dim] <= stop[dim]:
                if pos[dim] > stop[dim]:
                    stop[dim] = pos[dim]
                elif pos[dim] < start[dim]:
                    start[dim] = pos[dim]
            elif start[dim] >= stop[dim]:
                if pos[dim] < stop[dim]:
                    stop[dim] = pos[dim]
                elif pos[dim] > start[dim]:
                    start[dim] = pos[dim]

        self.select(Vec3(**stop))
        self.select(Vec3(**start))

    def expand(self, x=0, y=0, z=0):
        """
        Grow the selection by a number of blocks along each axis.

        The sign of each argument chooses the face that moves: a positive
        number moves the face at the higher coordinate that many blocks
        further up the axis, and a negative number moves the face at the
        lower coordinate that many blocks further down it. The paste point
        moves back to the start corner.

        Args:
            x: Blocks to grow by along x: positive to the east, negative
                to the west.
            y: Blocks to grow by along y: positive upwards, negative
                downwards.
            z: Blocks to grow by along z: positive to the south, negative
                to the north.

        Example::

            copier.expand(y=3)   # three blocks taller
            copier.expand(x=-2)  # two blocks further west
        """
        expander = Vec3(x, y, z)
        # use mutable start and stop here to make the code more readable
        start = self.start_pos._asdict()
        stop = self.stop_pos._asdict()

        for dim in ["x", "y", "z"]:
            if expander[dim] > 0:
                if start[dim] > stop[dim]:
                    start[dim] += expander[dim]
                else:
                    stop[dim] += expander[dim]
            elif expander[dim] < 0:
                if start[dim] < stop[dim]:
                    start[dim] += expander[dim]
                else:
                    stop[dim] += expander[dim]

        self.select(Vec3(**stop))
        self.select(Vec3(**start))
