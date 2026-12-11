"""Type aliases of the numbers of rodlift, for the annotations of your own code.

A function of rodlift that takes a number or an array returns a ``float`` for numbers
and an array of floats for an array, to a type checker as at run time: its own
signature says :data:`FloatOrArray`, and its two overloads say which of the two. A record
of properties is generic in the same way: ``FluidProperties[float]`` holds floats and
``FluidProperties[FloatArray]`` arrays.

Examples
--------
The protocol :class:`~rodlift.inflow.InflowPerformance` has one signature, so a
function that takes any inflow curve gets a :data:`FloatOrArray` from it:

>>> from rodlift.inflow import InflowPerformance, VogelIPR
>>> from rodlift.typing import FloatOrArray
>>> def rate_at(curve: InflowPerformance, pressure: float) -> FloatOrArray:
...     return curve.rate(pressure)
>>> curve = VogelIPR(reservoir_pressure=2.0e7, max_rate_undamaged=1.0e-3)
>>> round(rate_at(curve, 1.0e7) * 86400, 2)  # m³/d
60.48
"""

from __future__ import annotations

from typing import TypeAlias

import numpy as np
import numpy.typing as npt

__all__ = ["FloatArray", "FloatOrArray"]

FloatArray: TypeAlias = npt.NDArray[np.float64]
"""An array of floats, ``numpy.typing.NDArray[numpy.float64]``.

What a function of rodlift returns for an array, and what the fields of a record of
arrays hold.
"""

FloatOrArray: TypeAlias = float | FloatArray
"""A ``float``, or an array of floats (:data:`FloatArray`).

What a function of rodlift returns in its own signature, of which its two overloads say
which: a ``float`` when every argument that may be an array is a number, and an array
otherwise. A value that a type checker does not know to be a number is taken for an
array. The protocol :class:`~rodlift.inflow.InflowPerformance` returns it, with no
overloads, so that a curve of your own needs one signature.
"""
