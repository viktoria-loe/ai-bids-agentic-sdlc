"""`python -m bids`: the same command as the `bids` console script (#58).

Where endpoint protection blocks uv's launchers, `uv run python -m bids` still runs.
"""

import sys

from bids.cli import main

sys.exit(main())
