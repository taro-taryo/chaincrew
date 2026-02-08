#!/usr/bin/env python3
"""
SessionStart Hook Entry Point

Configure this in Claude Code's settings:
{
    "hooks": {
        "SessionStart": [
            {"matcher": ".*", "command": "python3 hooks/session_start.py"}
        ]
    }
}
"""
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from chaincrew.hooks.session_start import main

if __name__ == "__main__":
    main()
