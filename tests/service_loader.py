"""Load one service's FastAPI app in-process for cross-service tests.

Every service ships a top-level package called `app`, so loading a service purges any
previously imported `app.*` modules and puts that service's directory first on sys.path.
"""

import sys
from pathlib import Path

SERVICES = Path(__file__).resolve().parents[1] / "services"


def load_service(name: str):
    """Returns the service's `app.main` module."""
    service_dir = str(SERVICES / name)
    for module in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[module]
    if service_dir in sys.path:
        sys.path.remove(service_dir)
    sys.path.insert(0, service_dir)
    import app.main

    return app.main
