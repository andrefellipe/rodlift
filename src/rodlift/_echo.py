"""A value that a caller gave, as a message writes it (internal)."""

from __future__ import annotations

import math
import reprlib
from typing import Final

_MOST_BITS: Final = 2000
"""A whole number of more bits is not written out: Python refuses to write one of over
4300 digits, and can be told to refuse one of over 640 (``sys.set_int_max_str_digits``)."""


class _Echo(reprlib.Repr):
    """``repr`` for a message: short, and of a whole number of any size."""

    def repr_int(self, x: int, level: int) -> str:
        if x.bit_length() > _MOST_BITS:
            sign = "a negative" if x < 0 else "an"
            return f"<{sign} integer of about {round(x.bit_length() * math.log10(2))} digits>"
        return super().repr_int(x, level)


_ECHO: Final = _Echo()
_ECHO.maxstring = _ECHO.maxother = 60
_ECHO.maxlevel = 3
_LONGEST_ECHO: Final = 200
"""No value is written into a message with more characters than this."""


def short(value: object) -> str:
    """``repr(value)`` for a message: short, however large the value is.

    Every message writes a value of the caller with it. ``repr`` itself writes a text or an
    array as long as it is, and fails for a whole number of over 4300 digits: a refusal
    that wrote one raised a ``ValueError`` in the place of its ``InvalidInputError`` (#423).
    """
    text = _ECHO.repr(value)
    if len(text) > _LONGEST_ECHO:  # a mapping in a mapping, each of them shortened
        half = (_LONGEST_ECHO - 3) // 2
        text = f"{text[:half]}...{text[-half:]}"
    return text
