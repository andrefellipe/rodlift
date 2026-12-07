"""Test configuration: Hypothesis profiles.

The default profile draws new random examples on every run and prints the
``@reproduce_failure`` line of a failure, so that it can be replayed. The ``release``
profile (``HYPOTHESIS_PROFILE=release``) uses fixed examples, so that the release build
cannot fail on a case that the pull-request runs never saw. The ``mutation`` profile is
that of ``tests/mutation.py``: fixed examples, so that two runs give the same verdict on a
constant, and no limit of time for an example, because many tests run at once there.
"""

from __future__ import annotations

import os

from hypothesis import settings

settings.register_profile("default", print_blob=True)
settings.register_profile("release", print_blob=True, derandomize=True)
settings.register_profile("mutation", print_blob=True, derandomize=True, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))
