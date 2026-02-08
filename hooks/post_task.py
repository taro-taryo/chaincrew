#!/usr/bin/env python3
"""
PostToolUse Hook Entry Point for Task tool.

Logs subagent executions for monitor visibility.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from chaincrew.hooks.post_task import main

if __name__ == "__main__":
    sys.exit(main())
