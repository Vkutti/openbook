"""Default: do not start the live hub during unit/API tests."""

import os

os.environ.setdefault("ASE_LIVE", "0")
