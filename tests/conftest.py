import sys
from pathlib import Path

# Make `tests/service_loader.py` importable regardless of the invocation directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
