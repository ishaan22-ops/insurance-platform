"""Operator CLI for staff accounts (BR-CUS-05).

    python -m app.cli create-staff --email ... --full-name ... --role ADJUSTER

The password comes from the STAFF_PASSWORD env var so it never lands in shell history.
"""

import argparse
import os
import sys
from datetime import UTC, datetime

from app.config import Settings, get_settings
from app.database import Base
from app.repository import SqlCustomerRepository
from app.service import CustomerService, SecurityPolicy
from insurance_common.auth import Role
from insurance_common.bus import publisher_for
from insurance_common.db import make_engine, make_session_factory
from insurance_common.errors import DomainError


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(prog="customer-service")
    sub = parser.add_subparsers(dest="command", required=True)
    staff = sub.add_parser("create-staff")
    staff.add_argument("--email", required=True)
    staff.add_argument("--full-name", required=True)
    staff.add_argument("--role", required=True, choices=[Role.ADJUSTER.value, Role.ADMIN.value])
    args = parser.parse_args(argv)

    password = os.environ.get("STAFF_PASSWORD")
    if not password:
        print("STAFF_PASSWORD environment variable is required", file=sys.stderr)
        return 2

    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with make_session_factory(engine)() as session:
        service = CustomerService(
            repo=SqlCustomerRepository(session),
            publisher=publisher_for(settings),
            jwt_settings=settings.jwt,
            policy=SecurityPolicy(hash_iterations=settings.password_hash_iterations),
            clock=lambda: datetime.now(UTC),
        )
        try:
            account = service.create_staff(args.email, args.full_name, Role(args.role), password)
        except DomainError as exc:
            print(f"{exc.code}: {exc.message}", file=sys.stderr)
            return 1
    print(f"created {account.role} account {account.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
