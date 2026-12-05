"""
Turn the SNBT text that the server prints for block and entity data into
Python objects.
"""

import json
import re

from mciwb.logging import log

# extract preamble from string responses to commands (benign for raw SNBT)
preamble_re = re.compile(r"[^\[{]*(.*)")
# extract list type identifiers
list_types_re = re.compile(r"[LBI];")
# regex to extract all unquoted items
unquoted_re = re.compile(r'([-._A-Za-z0-9]+)(?=([^"]*"[^"]*")*[^"]*$)')
# regex to extract numeric values
integers_re = re.compile(r'"(-?\d+)[bsl]?"')
no_decimal_floats_re = re.compile(r'"(-?[0-9]+)[fd]"')
floats_re = re.compile(r'"(-?\d+\.\d+)[fd]?"')
booleans_re = re.compile(r'"(true|false)"')


def parse_nbt(s_nbt_text: str) -> object:
    """
    Convert SNBT text, such as the reply to ``data get``, to Python objects.

    SNBT is the text form of Minecraft's NBT data: see
    https://minecraft.wiki/w/NBT_format. Any text before the first ``[`` or
    ``{`` is dropped, so the whole reply to a ``data get`` command can be
    passed in. Compounds become dictionaries, and lists and typed arrays
    become lists.

    This is a simple conversion made with regular expressions and
    :func:`json.loads`, not a full SNBT parser. It only goes one way, since
    these details are lost:

    - the difference between byte, short, int and long (the suffixes
      ``b``, ``s``, none and ``l``): all become ``int``
    - the difference between float and double (the suffixes ``f`` and
      ``d``): both become ``float``
    - the difference between SNBT and raw JSON held in a single quoted
      string: the JSON is parsed into objects too
    - the difference between a number or a boolean and a string that
      holds one: ``"5"`` becomes ``5`` and ``"true"`` becomes ``True``

    ``true`` and ``false`` become ``True`` and ``False``. Numbers with an
    upper case suffix or an exponent are left as strings, as in ``"10L"``.

    Args:
        s_nbt_text: The SNBT text, with or without the words that the
            server puts before it.

    Returns:
        The data as dictionaries, lists, strings, ints, floats and
        booleans. If the text can not be converted (for example an error
        message from the server with no data in it), an error is logged
        and the result is None: no exception is raised.

    >>> from mciwb.nbt import parse_nbt
    >>> parse_nbt('Steve has the following entity data: [0.5d, 64.0d, -3.5d]')
    [0.5, 64.0, -3.5]
    >>> parse_nbt('{Slot: 0b, id: "minecraft:oak_sign", count: 16}')
    {'Slot': 0, 'id': 'minecraft:oak_sign', 'count': 16}
    """
    try:
        text = preamble_re.sub(r"\1", s_nbt_text)
        text = list_types_re.sub(r"", text)
        text = unquoted_re.sub(r'"\1"', text).replace("'", "")
        text = no_decimal_floats_re.sub(r"\1.0", text)
        text = floats_re.sub(r"\1", text)
        text = integers_re.sub(r"\1", text)
        text = booleans_re.sub(r"\1", text)

        return json.loads(text)
    except Exception as e:
        log.error(f"Error parsing NBT text: {s_nbt_text} \n\n ERROR: {e}")
        return None
