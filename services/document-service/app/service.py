"""Use cases and business rules (specs/business-rules.md). No FastAPI or SQL here."""

import hashlib
import logging
import uuid
from collections.abc import Callable
from datetime import datetime

from app import files
from app.agents.document_validation import ClaimContext, DocumentValidationAgent, ValidationInput
from app.clients import ClaimClient, CustomerClient
from app.files import StorageBackend
from app.models import Document
from app.repository import DocumentRepository
from insurance_common.auth import Principal
from insurance_common.errors import BusinessRuleViolation, ConflictError, DomainError, NotFoundError
from insurance_common.events import Event, EventPublisher, publish_safely

logger = logging.getLogger(__name__)

SERVICE_NAME = "document-service"
OPEN_CLAIM_STATUSES = {"SUBMITTED", "IN_REVIEW"}


class DocumentNotFound(NotFoundError):
    def __init__(self) -> None:
        super().__init__("Document not found", "DOCUMENT_NOT_FOUND")


class FileTooLarge(DomainError):
    status_code = 413

    def __init__(self, limit: int) -> None:
        super().__init__(f"File exceeds the {limit // (1024 * 1024)} MB limit", "FILE_TOO_LARGE")


class UnsupportedFileType(DomainError):
    status_code = 415

    def __init__(self) -> None:
        super().__init__("Only JPEG, PNG and PDF files are accepted", "UNSUPPORTED_FILE_TYPE")


class DocumentService:
    def __init__(
        self,
        repo: DocumentRepository,
        storage: StorageBackend,
        publisher: EventPublisher,
        clock: Callable[[], datetime],
        agent: DocumentValidationAgent,
        claims: ClaimClient | None = None,
        customers: CustomerClient | None = None,
        max_bytes: int = 10 * 1024 * 1024,
        max_per_claim: int = 20,
    ) -> None:
        self.repo = repo
        self.storage = storage
        self.publisher = publisher
        self.clock = clock
        self.agent = agent
        self.claims = claims
        self.customers = customers
        self.max_bytes = max_bytes
        self.max_per_claim = max_per_claim

    # --- upload --------------------------------------------------------------------------

    def upload(
        self,
        principal: Principal,
        claim_id: str,
        document_type: str,
        filename: str | None,
        data: bytes,
        bearer_token: str,
    ) -> Document:
        if self.claims is None:
            raise RuntimeError("DocumentService.upload requires a claim client")
        # Cheap local checks first, so bad files never cost a remote call.
        if not data:
            raise BusinessRuleViolation("The file is empty", "FILE_EMPTY")
        if len(data) > self.max_bytes:  # BR-DOC-05
            raise FileTooLarge(self.max_bytes)
        detected = files.detect_type(data)
        if detected is None:  # BR-DOC-06
            raise UnsupportedFileType()
        mime, ext = detected
        if document_type == "VEHICLE_PHOTO" and not mime.startswith("image/"):  # BR-DOC-07
            raise BusinessRuleViolation(
                "Vehicle photos must be JPEG or PNG images", "INVALID_FILE_FOR_TYPE"
            )

        claim = self.claims.get_claim(claim_id, bearer_token)  # BR-DOC-01/02
        if claim is None or claim.customer_id != principal.subject:
            raise NotFoundError("Claim not found", "CLAIM_NOT_FOUND")
        if claim.status not in OPEN_CLAIM_STATUSES:  # BR-DOC-03
            raise BusinessRuleViolation(
                f"Documents cannot be added to a {claim.status} claim",
                "CLAIM_CLOSED_FOR_DOCUMENTS",
            )
        if self.repo.count_for_claim(claim.id) >= self.max_per_claim:  # BR-DOC-10
            raise BusinessRuleViolation(
                f"A claim can have at most {self.max_per_claim} documents", "DOCUMENT_LIMIT_REACHED"
            )
        checksum = hashlib.sha256(data).hexdigest()
        if self.repo.exists_on_claim(claim.id, checksum):  # BR-DOC-08
            raise ConflictError("This file is already attached to the claim", "DUPLICATE_DOCUMENT")

        document_id = str(uuid.uuid4())
        relative = self.storage.save(claim.id, document_id, ext, data, mime)  # BR-DOC-11/18
        document = Document(
            id=document_id,
            claim_id=claim.id,
            customer_id=principal.subject,
            document_type=document_type,
            original_filename=files.sanitise_filename(filename),
            content_type=mime,
            size_bytes=len(data),
            sha256=checksum,
            storage_path=relative,
            claim_incident_date=claim.incident_date,
            claim_vehicle_registration=claim.vehicle_registration_number,
            customer_name=self.customers.get_name(bearer_token) if self.customers else None,
            validation_status="PENDING",
            issues=[],
            duplicate_count=self.repo.count_elsewhere(checksum, claim.id),  # BR-DOC-09
            uploaded_at=self.clock(),
        )
        try:
            self.repo.add(document)
        except Exception:
            try:
                self.storage.delete(relative)  # never leave orphan files
            except Exception:
                logger.warning("could not remove orphan file", extra={"document_id": document_id})
            raise
        logger.info(
            "document uploaded",
            extra={"event": "document.uploaded", "document_id": document.id, "claim_id": claim.id},
        )
        self._publish(
            "document.uploaded",
            {"document_id": document.id, "claim_id": claim.id, "document_type": document_type},
        )
        return document

    # --- validation ----------------------------------------------------------------------

    def validate(self, document_id: str) -> Document:
        """BR-DOC-12..15. Runs in the background after upload, or on staff request."""
        document = self.repo.get(document_id)
        if document is None:
            raise DocumentNotFound()
        try:
            data = self.storage.read(document.storage_path)
            text = (
                files.extract_pdf_text(data) if document.content_type == "application/pdf" else ""
            )
            result = self.agent.validate(
                ValidationInput(
                    declared_type=document.document_type,
                    mime_type=document.content_type,
                    extracted_text=text,
                    claim_context=ClaimContext(
                        registration_number=document.claim_vehicle_registration,
                        incident_date=document.claim_incident_date,
                        customer_name=document.customer_name,
                    ),
                    file_bytes=data,
                )
            )
        except Exception:
            logger.exception("document validation failed", extra={"document_id": document.id})
            document.validation_status = "ERROR"
            document.validated_at = self.clock()
            self.repo.commit()
            return document

        document.validation_status = "VALID" if result.is_valid else "INVALID"
        document.detected_type = result.detected_type
        document.issues = list(result.issues)
        document.confidence = result.confidence
        document.validation_source = result.source
        document.validation_explanation = result.explanation[:1000]
        document.validated_at = self.clock()
        self.repo.commit()
        logger.info(
            "document validated",
            extra={
                "event": "document.validated",
                "document_id": document.id,
                "is_valid": result.is_valid,
                "source": result.source,
                "model": result.model,
                "prompt_version": result.meta.get("prompt_version"),
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "cost_usd": result.cost_usd,
                "duration_ms": result.latency_ms,
                "injection_detected": result.injection_detected,
            },
        )
        self._publish(
            "document.validated",
            {
                "document_id": document.id,
                "claim_id": document.claim_id,
                "document_type": document.document_type,
                "is_valid": result.is_valid,
                "issues": document.issues,
                "detected_type": result.detected_type,
                "duplicate_count": document.duplicate_count,
                "source": result.source,
            },
        )
        return document

    # --- read ------------------------------------------------------------------------------

    def get(self, principal: Principal, document_id: str) -> Document:
        document = self.repo.get(document_id)
        # BR-DOC-16: 404 for other customers' documents.
        if document is None or (
            not principal.is_staff() and document.customer_id != principal.subject
        ):
            raise DocumentNotFound()
        return document

    def list_for_claim(self, principal: Principal, claim_id: str) -> list[Document]:
        documents = self.repo.for_claim(claim_id)
        if principal.is_staff():
            return documents
        return [d for d in documents if d.customer_id == principal.subject]

    def content(self, principal: Principal, document_id: str) -> tuple[Document, bytes]:
        document = self.get(principal, document_id)
        return document, self.storage.read(document.storage_path)

    def _publish(self, event_type: str, data: dict) -> None:
        publish_safely(
            self.publisher, Event(event_type=event_type, producer=SERVICE_NAME, data=data)
        )
