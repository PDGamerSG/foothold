"""`python -m foothold`, for environments where the console script is not on PATH."""

import sys

from foothold.cli import main

sys.exit(main())
