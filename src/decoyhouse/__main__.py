# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""Run Decoyhouse with `python -m decoyhouse`, same as the `decoyhouse` command."""

import sys

from decoyhouse.cli import main

if __name__ == "__main__":
    sys.exit(main())
