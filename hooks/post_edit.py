#!/usr/bin/env python3
"""
PostToolUse Hook Entry Point for Edit/Write tools.

Logs file edit operations for monitor visibility.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from chaincrew.hooks.post_edit import main

if __name__ == "__main__":
    sys.exit(main())
