"""``python -m rodlift``: the command-line program (``rodlift._cli``)."""

import sys

from rodlift._cli import main

if __name__ == "__main__":
    sys.exit(main())
