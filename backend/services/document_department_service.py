"""Coordinate document department updates across PostgreSQL and Qdrant."""

import logging

from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from backend.database.models import Document
from backend.rag_service import (
    update_document_department,
    verify_document_department,
)
from backend.services.document_service import (
    claim_document_for_department_update,
    finish_document_department_update,
    restore_document_after_department_update,
)

logger = logging.getLogger(__name__)


class DocumentNotClaimableError(RuntimeError):
    """The document does not exist or is not available for updating."""


def change_document_department(
    db: Session,
    client: QdrantClient,
    *,
    document_id: str,
    new_department_id: str,
) -> Document:
    """Synchronize a document's department in the catalog and vector index."""

    if not document_id:
        raise ValueError("document_id cannot be empty")
    if not new_department_id or not new_department_id.strip():
        raise ValueError("department_id cannot be empty")

    if not claim_document_for_department_update(db, document_id=document_id):
        raise DocumentNotClaimableError(
            f"Document {document_id} cannot be updated"
        )

    original_department_id = None
    original_count = None

    try:
        document = db.get(Document, document_id)
        if document is None:
            raise RuntimeError("Claimed document was not found")
        db.refresh(document)

        if document.status != "processing":
            raise RuntimeError("Document is not in processing state")

        original_department_id = document.department_id
        original_count = verify_document_department(
            client,
            document_id=document_id,
            department_id=original_department_id,
        )

        if new_department_id != original_department_id:
            update_document_department(
                client,
                document_id=document_id,
                department_id=new_department_id,
            )

        updated_count = verify_document_department(
            client,
            document_id=document_id,
            department_id=new_department_id,
        )
        if updated_count != original_count:
            raise RuntimeError("Document chunk count changed during update")

        updated_document = finish_document_department_update(
            db,
            document_id=document_id,
            expected_department_id=original_department_id,
            new_department_id=new_department_id,
        )
        if updated_document is None:
            raise RuntimeError("PostgreSQL department finalization failed")

        return updated_document

    except Exception:
        db.rollback()

        if original_department_id is not None:
            try:
                current = db.get(Document, document_id)
                if current is not None:
                    db.refresh(current)

                if (
                    current is not None
                    and current.status == "processing"
                    and current.department_id == original_department_id
                    and current.permission_update_target is None
                ):
                    if original_count is None:
                        verify_document_department(
                            client,
                            document_id=document_id,
                            department_id=original_department_id,
                        )
                    else:
                        update_document_department(
                            client,
                            document_id=document_id,
                            department_id=original_department_id,
                        )
                        restored_count = verify_document_department(
                            client,
                            document_id=document_id,
                            department_id=original_department_id,
                        )
                        if restored_count != original_count:
                            raise RuntimeError(
                                "Chunk count mismatch during recovery"
                            )

                    restored = restore_document_after_department_update(
                        db,
                        document_id=document_id,
                        department_id=original_department_id,
                    )
                    if restored is None:
                        raise RuntimeError(
                            "PostgreSQL department recovery failed"
                        )
                else:
                    logger.error(
                        "Department recovery requires state reconciliation: %s",
                        document_id,
                    )
            except Exception:
                logger.exception(
                    "Automatic department recovery failed: %s",
                    document_id,
                )

        raise
