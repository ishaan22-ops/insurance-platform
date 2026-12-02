from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Document


class DocumentRepository(Protocol):
    def get(self, document_id: str) -> Document | None: ...
    def for_claim(self, claim_id: str) -> list[Document]: ...
    def count_for_claim(self, claim_id: str) -> int: ...
    def exists_on_claim(self, claim_id: str, sha256: str) -> bool: ...
    def count_elsewhere(self, sha256: str, claim_id: str) -> int: ...
    def add(self, document: Document) -> Document: ...
    def commit(self) -> None: ...


class SqlDocumentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, document_id: str) -> Document | None:
        return self.session.get(Document, document_id)

    def for_claim(self, claim_id: str) -> list[Document]:
        stmt = (
            select(Document)
            .where(Document.claim_id == claim_id)
            .order_by(Document.uploaded_at, Document.id)
        )
        return list(self.session.scalars(stmt))

    def count_for_claim(self, claim_id: str) -> int:
        stmt = select(func.count()).select_from(Document).where(Document.claim_id == claim_id)
        return self.session.scalar(stmt) or 0

    def exists_on_claim(self, claim_id: str, sha256: str) -> bool:
        stmt = select(Document.id).where(Document.claim_id == claim_id, Document.sha256 == sha256)
        return self.session.scalar(stmt) is not None

    def count_elsewhere(self, sha256: str, claim_id: str) -> int:
        stmt = select(func.count(func.distinct(Document.claim_id))).where(
            Document.sha256 == sha256, Document.claim_id != claim_id
        )
        return self.session.scalar(stmt) or 0

    def add(self, document: Document) -> Document:
        self.session.add(document)
        self.session.commit()
        return document

    def commit(self) -> None:
        self.session.commit()
