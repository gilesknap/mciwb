"""
Read and write binary NBT files, the format of Sponge schematics.

NBT is the format of Minecraft's data files, described at
https://minecraft.wiki/w/NBT_format. This module reads and writes whole
files in Java Edition's big-endian form, gzip compressed or not, and is
what :class:`~mciwb.builders.Schematic` loads and saves with. Its names are
not in :mod:`mciwb.imports`: import them from ``mciwb.builders.nbtfile``.

Tags map to Python types as follows. Reading always gives the typed
wrappers, so that a file that is read and written again keeps its tag
types. Writing also accepts the plain Python types in the last column.

===========  ==========================================  ============
NBT tag      Read as                                     Also written
===========  ==========================================  ============
Byte         :class:`~mciwb.builders.nbtfile.Byte`
Short        :class:`~mciwb.builders.nbtfile.Short`
Int          :class:`~mciwb.builders.nbtfile.Int`        int, bool
Long         :class:`~mciwb.builders.nbtfile.Long`
Float        :class:`~mciwb.builders.nbtfile.Float`
Double       :class:`~mciwb.builders.nbtfile.Double`     float
Byte Array   :class:`~mciwb.builders.nbtfile.ByteArray`  bytes
String       str
List         :class:`~mciwb.builders.nbtfile.TagList`    list
Compound     dict
Int Array    :class:`~mciwb.builders.nbtfile.IntArray`
Long Array   :class:`~mciwb.builders.nbtfile.LongArray`
===========  ==========================================  ============

:func:`mciwb.anvil.read_nbt` is a different function with the same name: it
decodes uncompressed NBT from a world's region files into a plain
dictionary, with arrays as numpy arrays, for reading only.
:func:`~mciwb.builders.nbtfile.read_nbt` here also returns the name of the
root tag, and keeps the tag types so that the data can be written back.
"""

from __future__ import annotations

import gzip
import struct
from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO

__all__ = [
    "Byte",
    "ByteArray",
    "Double",
    "Float",
    "Int",
    "IntArray",
    "Long",
    "LongArray",
    "Short",
    "TagList",
    "load_nbt",
    "read_nbt",
    "save_nbt",
    "write_nbt",
]


class Byte(int):
    """An NBT Byte: a whole number from -128 to 127 (tag type 1)."""


class Short(int):
    """An NBT Short: a whole number from -32768 to 32767 (tag type 2)."""


class Int(int):
    """An NBT Int: a 32 bit signed whole number (tag type 3)."""


class Long(int):
    """An NBT Long: a 64 bit signed whole number (tag type 4)."""


class Float(float):
    """An NBT Float: a 32 bit floating point number (tag type 5)."""


class Double(float):
    """An NBT Double: a 64 bit floating point number (tag type 6)."""


class ByteArray(bytes):
    """An NBT Byte Array, as ``bytes`` (tag type 7)."""


class IntArray(list):
    """An NBT Int Array: a list of 32 bit signed whole numbers (tag type 11)."""


class LongArray(list):
    """An NBT Long Array: a list of 64 bit signed whole numbers (tag type 12)."""


class TagList(list):
    """
    An NBT List: a list whose items all have the same tag type (tag type 9).

    When a list is written, its items are all written with the tag type of
    its first item. A plain ``list`` is written in the same way.

    Args:
        items: The items of the list.
        tag_type: The tag type number of the items. It only matters for an
            empty list, which is written with this type (or with type 0,
            End, if it is ``None``), so that an empty list that was read is
            written back with the type it had.
    """

    def __init__(self, items=(), tag_type: int | None = None):
        super().__init__(items)
        #: The tag type number of the items as read from a file, or
        #: ``None``. Only used when writing an empty list.
        self.tag_type = tag_type


_END, _COMPOUND, _LIST = 0, 10, 9
_SCALARS: dict[int, tuple[type, str]] = {
    1: (Byte, ">b"),
    2: (Short, ">h"),
    3: (Int, ">i"),
    4: (Long, ">q"),
    5: (Float, ">f"),
    6: (Double, ">d"),
}
_ARRAYS: dict[int, tuple[type, str, int]] = {
    7: (ByteArray, ">b", 1),
    11: (IntArray, ">i", 4),
    12: (LongArray, ">q", 8),
}
_STRING = 8


def _tag_type(value: Any) -> int:
    for tag, (cls, _) in _SCALARS.items():
        if isinstance(value, cls):
            return tag
    for tag, (cls, _, _) in _ARRAYS.items():
        if isinstance(value, cls):
            return tag
    if isinstance(value, bool | int):
        return 3  # Int
    if isinstance(value, float):
        return 6  # Double
    if isinstance(value, bytes):
        return 7
    if isinstance(value, str):
        return _STRING
    if isinstance(value, list):
        return _LIST
    if isinstance(value, dict):
        return _COMPOUND
    raise TypeError(f"cannot write {type(value).__name__} as NBT")


def _encode_string(text: str) -> bytes:
    """Java's modified UTF-8: NUL is two bytes, and astral characters are
    encoded as a pair of surrogates"""
    data = bytearray()
    for char in text:
        code = ord(char)
        if code == 0:
            data += b"\xc0\x80"
        elif code > 0xFFFF:
            pair = char.encode("utf-16-be")
            for i in (0, 2):
                surrogate = int.from_bytes(pair[i : i + 2], "big")
                data += chr(surrogate).encode("utf-8", "surrogatepass")
        else:
            data += char.encode("utf-8", "surrogatepass")
    return bytes(data)


def _decode_string(data: bytes) -> str:
    text = data.replace(b"\xc0\x80", b"\x00").decode("utf-8", "surrogatepass")
    # join surrogate pairs into single characters
    return text.encode("utf-16-be", "surrogatepass").decode("utf-16-be")


class _Reader:
    def __init__(self, stream: BinaryIO):
        self.stream = stream

    def read(self, size: int) -> bytes:
        data = self.stream.read(size)
        if len(data) != size:
            raise ValueError("unexpected end of NBT data")
        return data

    def unpack(self, fmt: str) -> Any:
        return struct.unpack(fmt, self.read(struct.calcsize(fmt)))[0]

    def string(self) -> str:
        return _decode_string(self.read(self.unpack(">H")))

    def payload(self, tag: int) -> Any:
        if tag in _SCALARS:
            cls, fmt = _SCALARS[tag]
            return cls(self.unpack(fmt))
        if tag in _ARRAYS:
            cls, fmt, size = _ARRAYS[tag]
            count = self.unpack(">i")
            if cls is ByteArray:
                return ByteArray(self.read(count))
            return cls(struct.unpack(f">{count}{fmt[1]}", self.read(count * size)))
        if tag == _STRING:
            return self.string()
        if tag == _LIST:
            item_tag = self.unpack(">b")
            count = self.unpack(">i")
            return TagList((self.payload(item_tag) for _ in range(count)), item_tag)
        if tag == _COMPOUND:
            result = {}
            while (child := self.unpack(">b")) != _END:
                name = self.string()
                result[name] = self.payload(child)
            return result
        raise ValueError(f"unknown NBT tag type {tag}")


class _Writer:
    def __init__(self, stream: BinaryIO):
        self.stream = stream

    def pack(self, fmt: str, value: Any) -> None:
        self.stream.write(struct.pack(fmt, value))

    def string(self, text: str) -> None:
        data = _encode_string(text)
        self.pack(">H", len(data))
        self.stream.write(data)

    def payload(self, tag: int, value: Any) -> None:
        if tag in _SCALARS:
            self.pack(_SCALARS[tag][1], value)
        elif tag in _ARRAYS:
            fmt = _ARRAYS[tag][1]
            self.pack(">i", len(value))
            if tag == 7:
                self.stream.write(bytes(value))
            else:
                self.stream.write(struct.pack(f">{len(value)}{fmt[1]}", *value))
        elif tag == _STRING:
            self.string(value)
        elif tag == _LIST:
            item_tag = getattr(value, "tag_type", None)
            if value:
                item_tag = _tag_type(value[0])
            elif item_tag is None:
                item_tag = _END
            self.pack(">b", item_tag)
            self.pack(">i", len(value))
            for item in value:
                self.payload(item_tag, item)
        elif tag == _COMPOUND:
            for name, child in value.items():
                child_tag = _tag_type(child)
                self.pack(">b", child_tag)
                self.string(name)
                self.payload(child_tag, child)
            self.pack(">b", _END)


def read_nbt(data: bytes) -> tuple[str, dict]:
    """
    Decode NBT data that holds a root compound tag.

    This is not :func:`mciwb.anvil.read_nbt`, which returns only a
    dictionary (with numpy arrays) and does not accept compressed data.

    Args:
        data: The whole contents of an NBT file, gzip compressed or not.

    Returns:
        A tuple ``(name, value)``: the name of the root tag (usually
        ``""``), and its value as a dictionary of the typed wrappers of
        this module. Anything after the root tag is ignored.

    Raises:
        ValueError: If the data does not start with a compound tag, ends
            too soon, or holds an unknown tag type.

    Example:
        >>> data = write_nbt({"Version": Int(3), "Name": "house"})
        >>> read_nbt(data)
        ('', {'Version': 3, 'Name': 'house'})
    """
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    reader = _Reader(BytesIO(data))
    if reader.unpack(">b") != _COMPOUND:
        raise ValueError("NBT data must start with a compound tag")
    name = reader.string()
    return name, reader.payload(_COMPOUND)


def write_nbt(value: dict, name: str = "", compress: bool = True) -> bytes:
    """
    Encode a root compound tag as NBT data.

    Args:
        value: The contents of the root tag. The values may be the typed
            wrappers of this module, ``str``, ``dict``, or the plain types
            that have a default tag: ``int`` and ``bool`` (written as Int),
            ``float`` (Double), ``bytes`` (Byte Array) and ``list`` (List).
        name: The name of the root tag.
        compress: Whether to gzip compress the data, as Minecraft and
            schematic files are.

    Returns:
        The NBT data. The same *value* always gives the same bytes.

    Raises:
        TypeError: If a value has a type that cannot be written, such as
            ``None`` or a tuple.
        struct.error: If a number does not fit in its tag, or an item of a
            list does not suit the tag type of the first item.

    Example:
        >>> data = write_nbt({"Width": Short(5), "Tags": ["a", "b"]}, compress=False)
        >>> read_nbt(data)
        ('', {'Width': 5, 'Tags': ['a', 'b']})
    """
    stream = BytesIO()
    writer = _Writer(stream)
    writer.pack(">b", _COMPOUND)
    writer.string(name)
    writer.payload(_COMPOUND, value)
    data = stream.getvalue()
    return gzip.compress(data, mtime=0) if compress else data


def load_nbt(filename: Path | str) -> tuple[str, dict]:
    """
    Read an NBT file.

    Args:
        filename: The file to read, gzip compressed or not.

    Returns:
        A tuple ``(name, value)``: the name of the root tag and its value,
        as from :func:`~mciwb.builders.nbtfile.read_nbt`.

    Raises:
        ValueError: If the file is not NBT with a root compound tag.
        OSError: If the file cannot be read.

    Example::

        from mciwb.builders.nbtfile import load_nbt

        name, root = load_nbt("house.schem")
        print(root["Schematic"]["Version"])
    """
    return read_nbt(Path(filename).read_bytes())


def save_nbt(filename: Path | str, value: dict, name: str = "") -> None:
    """
    Write a gzip compressed NBT file.

    Args:
        filename: The file to write. An existing file is replaced.
        value: The contents of the root tag, as for
            :func:`~mciwb.builders.nbtfile.write_nbt`.
        name: The name of the root tag.

    Raises:
        TypeError: If a value has a type that cannot be written.
        struct.error: If a number does not fit in its tag.
        OSError: If the file cannot be written.

    Example::

        from mciwb.builders.nbtfile import Byte, save_nbt

        save_nbt("data.nbt", {"Count": Byte(3), "Name": "apple"})
    """
    Path(filename).write_bytes(write_nbt(value, name))
