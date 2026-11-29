"""Glue that allows running the command using `python -m mismiy`."""

import sys

from .command import main

if __name__ == "__main__":
    sys.exit(main())
