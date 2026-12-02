"""HTTP layer only: parse, authorise, delegate to DocumentService (specs/api-spec.md)."""

from urllib.parse import quote

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.agents.document_validation import DocumentValidationAgent
from app.repository import SqlDocumentRepository
from app.schemas import DocumentList, DocumentResponse, DocumentType
from app.service import DocumentService, FileTooLarge
from insurance_common.auth import Principal, Role, get_principal, require_roles
from insurance_common.db import get_session

router = APIRouter(prefix="/api/v1", tags=["documents"])

customer_only = require_roles(Role.CUSTOMER)
adjusters = require_roles(Role.ADJUSTER, Role.ADMIN)
_bearer = HTTPBearer(auto_error=False)


def build_service(state, session: Session) -> DocumentService:
    settings = state.settings
    return DocumentService(
        repo=SqlDocumentRepository(session),
        storage=state.storage,
        publisher=state.publisher,
        clock=state.clock,
        agent=DocumentValidationAgent(state.llm, settings),
        claims=state.claim_client,
        customers=state.customer_client,
        max_bytes=settings.max_upload_bytes,
        max_per_claim=settings.max_documents_per_claim,
    )


def get_service(request: Request, session: Session = Depends(get_session)) -> DocumentService:
    return build_service(request.app.state, session)


def raw_token(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    return credentials.credentials if credentials else ""


def validate_in_background(state, document_id: str) -> None:
    """Own session: the request's session is closed by the time this runs."""
    with state.session_factory() as session:
        build_service(state, session).validate(document_id)


@router.post(
    "/claims/{claim_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload(
    claim_id: str,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    document_type: DocumentType = Form(...),
    file: UploadFile = File(...),
    principal: Principal = Depends(customer_only),
    token: str = Depends(raw_token),
    service: DocumentService = Depends(get_service),
) -> DocumentResponse:
    limit = request.app.state.settings.max_upload_bytes
    data = await file.read(limit + 1)  # never buffer more than limit + 1 bytes
    if len(data) > limit:
        raise FileTooLarge(limit)
    document = service.upload(principal, claim_id, document_type.value, file.filename, data, token)
    background.add_task(validate_in_background, request.app.state, document.id)
    response.headers["Location"] = f"/api/v1/documents/{document.id}"
    return DocumentResponse.of(document)


@router.get("/claims/{claim_id}/documents", response_model=DocumentList)
def list_documents(
    claim_id: str,
    principal: Principal = Depends(get_principal),
    service: DocumentService = Depends(get_service),
) -> DocumentList:
    return DocumentList(
        items=[DocumentResponse.of(d) for d in service.list_for_claim(principal, claim_id)]
    )


@router.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str,
    principal: Principal = Depends(get_principal),
    service: DocumentService = Depends(get_service),
) -> DocumentResponse:
    return DocumentResponse.of(service.get(principal, document_id))


@router.get("/documents/{document_id}/content", response_class=Response)
def download(
    document_id: str,
    principal: Principal = Depends(get_principal),
    service: DocumentService = Depends(get_service),
) -> Response:
    document, data = service.content(principal, document_id)
    filename = quote(document.original_filename)
    return Response(
        content=data,
        media_type=document.content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/documents/{document_id}/revalidate", response_model=DocumentResponse)
def revalidate(
    document_id: str,
    principal: Principal = Depends(adjusters),
    service: DocumentService = Depends(get_service),
) -> DocumentResponse:
    service.get(principal, document_id)
    return DocumentResponse.of(service.validate(document_id))
