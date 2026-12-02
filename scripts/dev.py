"""Run the whole platform locally without Docker or RabbitMQ.

    python scripts/dev.py            # start 6 APIs + 3 consumers, Ctrl+C stops everything
    python scripts/dev.py --reset    # same, after wiping local data in .dev/

Services share a SQLite event bus (EVENT_BUS=sqlite, ADR-011) and a dev JWT secret. Data,
uploaded files and logs live in .dev/. A demo adjuster is created on first start:
    adjuster@insurer.example / Adjuster123
Then start the UI:  cd frontend && npm run dev   ->  http://localhost:5173

Settings (including Azure / Foundry credentials) can be put in a git-ignored `.env` file at
the repository root; variables already set in the shell win. See `.env.example`.
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / ".dev"
SECRET = "local-dev-secret-not-for-production-0123456789"  # noqa: S105 - dev only
ADJUSTER = ("adjuster@insurer.example", "Adjuster123", "Demo Adjuster")

APIS = {
    "customer-service": 8001,
    "policy-service": 8002,
    "claim-service": 8003,
    "document-service": 8004,
    "fraud-service": 8005,
    "notification-service": 8006,
}
CONSUMERS = ["claim-service", "fraud-service", "notification-service"]


def env_for(service: str) -> dict[str, str]:
    name = service.removesuffix("-service")
    env = os.environ.copy()
    env.update(
        ENV="dev",
        LOG_LEVEL=os.environ.get("LOG_LEVEL", "INFO"),
        JWT_SECRET=SECRET,
        EVENT_BUS="sqlite",
        EVENT_STORE_PATH=str(DEV / "events.db"),
        DATABASE_URL=f"sqlite:///{(DEV / f'{name}.db').as_posix()}",
        POLICY_SERVICE_URL="http://127.0.0.1:8002",
        CLAIM_SERVICE_URL="http://127.0.0.1:8003",
        CUSTOMER_SERVICE_URL="http://127.0.0.1:8001",
        STORAGE_ROOT=str(DEV / "files"),
        # Similar-claim retrieval stays off unless RAG_ENABLED=true is exported; the local
        # narrative store keeps the index beside the other dev data.
        NARRATIVE_STORE_PATH=str(DEV / "narratives"),
        PYTHONUNBUFFERED="1",
    )
    return env


def start(service: str, args: list[str], log_name: str) -> subprocess.Popen:
    log = open(DEV / "logs" / f"{log_name}.log", "ab")  # noqa: SIM115 - lives as long as the child
    return subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        [sys.executable, *args],
        cwd=ROOT / "services" / service,
        env=env_for(service),
        stdout=log,
        stderr=subprocess.STDOUT,
    )


def wait_healthy(port: int, timeout: float = 30) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(0.3)
    return False


def ensure_adjuster() -> None:
    email, password, name = ADJUSTER
    env = env_for("customer-service") | {"STAFF_PASSWORD": password}
    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "app.cli",
            "create-staff",
            "--email",
            email,
            "--full-name",
            name,
            "--role",
            "ADJUSTER",
        ],
        cwd=ROOT / "services" / "customer-service",
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        print(f"  created demo adjuster {email} / {password}")
    elif "EMAIL_ALREADY_REGISTERED" in result.stderr:
        print(f"  demo adjuster: {email} / {password}")
    else:
        print(f"  could not create demo adjuster: {result.stderr.strip()}")


def load_dotenv(path: Path) -> list[str]:
    """KEY=VALUE lines into os.environ without overriding the shell. Returns the keys set."""
    loaded = []
    if not path.is_file():
        return loaded
    for raw in path.read_text("utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded


def describe_azure() -> list[str]:
    """Status lines that name where data and model calls go, never secret values."""
    env = os.environ.get
    lines = []
    if env("STORAGE_BACKEND", "local") == "blob":
        auth = "connection string" if env("AZURE_STORAGE_CONNECTION_STRING") else "Entra ID"
        lines.append(
            f"document files: Azure Blob ({auth}), container "
            f"{env('DOCUMENTS_CONTAINER', 'claim-documents')}"
        )
    else:
        lines.append("document files: local disk")
    if env("RAG_ENABLED", "").lower() == "true":
        store = env("NARRATIVE_STORE", "local")
        where = (
            f"Azure Blob container {env('NARRATIVE_CONTAINER', 'fraud-narratives')}"
            if store == "blob"
            else "local disk"
        )
        lines.append(f"similar-claim retrieval: on, index on {where}")
    else:
        lines.append("similar-claim retrieval: off")
    if env("LLM_ENABLED", "").lower() == "true":
        provider = env("LLM_PROVIDER", "anthropic")
        auth = "key" if env("LLM_API_KEY") else "Entra ID"
        lines.append(
            f"LLM: {provider}, model {env('LLM_MODEL', 'claude-opus-5-5')}"
            + (f" ({auth})" if provider.startswith("foundry") else "")
        )
    else:
        lines.append("LLM: off (rules only)")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="delete .dev/ data first")
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # show progress when piped
    if args.reset and DEV.exists():
        shutil.rmtree(DEV)
    (DEV / "logs").mkdir(parents=True, exist_ok=True)
    loaded = load_dotenv(ROOT / ".env")
    if loaded:
        print(f"  loaded {len(loaded)} settings from .env")

    procs: list[tuple[str, subprocess.Popen]] = []
    try:
        for service, port in APIS.items():
            procs.append(
                (
                    service,
                    start(
                        service,
                        [
                            "-m",
                            "uvicorn",
                            "app.main:app",
                            "--host",
                            "127.0.0.1",
                            "--port",
                            str(port),
                        ],
                        service,
                    ),
                )
            )
        for service, port in APIS.items():
            ok = wait_healthy(port)
            state = "up" if ok else "FAILED (see .dev/logs)"
            print(f"  {service:22} http://127.0.0.1:{port}  {state}")
            if not ok:
                return 1
        for service in CONSUMERS:
            procs.append(
                (
                    f"{service} consumer",
                    start(service, ["-m", "app.consumer"], f"{service}-consumer"),
                )
            )
        # Narrative index for similar-claim retrieval; idles unless RAG_ENABLED=true (ADR-015).
        procs.append(
            (
                "fraud-service index consumer",
                start("fraud-service", ["-m", "app.index_consumer"], "fraud-service-index"),
            )
        )
        print(f"  consumers: {', '.join(CONSUMERS)}  (logs in {DEV / 'logs'})")
        for line in describe_azure():
            print(f"  {line}")
        ensure_adjuster()
        print("\nPlatform running. Start the UI with: cd frontend && npm run dev\nCtrl+C to stop.")
        while True:
            for name, proc in procs:
                if proc.poll() is not None:
                    print(f"{name} exited with code {proc.returncode}; see .dev/logs")
                    return 1
            time.sleep(1)
    except KeyboardInterrupt:
        return 0
    finally:
        for _, proc in procs:
            proc.terminate()
        for _, proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
