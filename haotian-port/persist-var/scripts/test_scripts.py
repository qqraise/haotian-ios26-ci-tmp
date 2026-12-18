#!/usr/bin/env python3
"""Each command line tool here must at least build its argument parser (catches undefined names)."""
from pathlib import Path
import subprocess
import sys

for script in sorted(Path(__file__).resolve().parent.glob('*.py')):
    if script.name != Path(__file__).name:
        subprocess.run([sys.executable, str(script), '--help'], check=True, stdout=subprocess.DEVNULL)
        print('PASS --help', script.name)
