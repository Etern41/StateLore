"""Allow `python -m statelore`."""

from __future__ import annotations

import sys

from statelore.entrypoint import main

if __name__ == "__main__":
    sys.exit(main())
