#!/usr/bin/env python3
"""
PostToolUse Hook Entry Point (UserPromptSubmit)

Configure this in Claude Code's settings.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from chaincrew.hooks.inject_context import main

if __name__ == "__main__":
    sys.exit(main())
