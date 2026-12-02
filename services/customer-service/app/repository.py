from typing import Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain import EmailAlreadyRegistered
from app.models import Customer


class CustomerRepository(Protocol):
    def get(self, customer_id: str) -> Customer | None: ...
    def get_by_email(self, email: str) -> Customer | None: ...
    def add(self, customer: Customer) -> Customer: ...
    def save(self, customer: Customer) -> Customer: ...


class SqlCustomerRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, customer_id: str) -> Customer | None:
        return self.session.get(Customer, customer_id)

    def get_by_email(self, email: str) -> Customer | None:
        return self.session.scalar(select(Customer).where(Customer.email == email))

    def add(self, customer: Customer) -> Customer:
        self.session.add(customer)
        try:
            self.session.commit()
        except IntegrityError as exc:
            # Concurrent registration raced past the pre-check; the unique index is the backstop.
            self.session.rollback()
            raise EmailAlreadyRegistered() from exc
        return customer

    def save(self, customer: Customer) -> Customer:
        self.session.add(customer)
        self.session.commit()
        return customer
