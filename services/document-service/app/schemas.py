"""Response contract. Mirrors specs/api-spec.md."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel

from app.models import Document


class DocumentType(StrEnum):
    FIR = "FIR"
    VEHICLE_PHOTO = "VEHICLE_PHOTO"
    REPAIR_ESTIMATE = "REPAIR_ESTIMATE"
    DRIVING_LICENCE = "DRIVING_LICENCE"
    RC_COPY = "RC_COPY"
    OTHER = "OTHER"


class ValidationOut(BaseModel):
    status: str
    detected_type: str | None
    issues: list[str]
    confidence: float | None
    source: str | None
    validated_at: datetime | None


class DocumentResponse(BaseModel):
    id: str
    claim_id: str
    customer_id: str
    document_type: DocumentType
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    validation: ValidationOut
    duplicate_count: int
    uploaded_at: datetime

    @classmethod
    def of(cls, d: Document) -> "DocumentResponse":
        return cls(
            id=d.id,
            claim_id=d.claim_id,
            customer_id=d.customer_id,
            document_type=DocumentType(d.document_type),
            original_filename=d.original_filename,
            content_type=d.content_type,
            size_bytes=d.size_bytes,
            sha256=d.sha256,
            validation=ValidationOut(
                status=d.validation_status,
                detected_type=d.detected_type,
                issues=d.issues or [],
                confidence=d.confidence,
                source=d.validation_source,
                validated_at=d.validated_at,
            ),
            duplicate_count=d.duplicate_count,
            uploaded_at=d.uploaded_at,
        )


class DocumentList(BaseModel):
    items: list[DocumentResponse]
