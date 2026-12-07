"""Qdrant collection schema and server-side RBAC filter definitions."""

import os

from qdrant_client import QdrantClient, models

COLLECTION_NAME = os.getenv(
    "QDRANT_COLLECTION",
    "enterprise_documents",
)
VECTOR_SIZE = 384
VECTOR_DISTANCE = models.Distance.COSINE
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))

PAYLOAD_SCHEMA = {
    "document_id": models.PayloadSchemaType.KEYWORD,
    "chunk_id": models.PayloadSchemaType.KEYWORD,
    "department_id": models.PayloadSchemaType.KEYWORD,
    "permission_level": models.PayloadSchemaType.INTEGER,
    "content_type": models.PayloadSchemaType.KEYWORD,
    "title": models.PayloadSchemaType.KEYWORD,
    "content": models.PayloadSchemaType.TEXT,
    "page": models.PayloadSchemaType.INTEGER,
    "line_start": models.PayloadSchemaType.INTEGER,
    "line_end": models.PayloadSchemaType.INTEGER,
}


def access_filter(
    *,
    clearance_level: int,
    department_id: str,
    is_executive: bool = False,
    visible_departments: set[str] | None = None,
) -> models.Filter:
    """Return the payload filter that must run before vector search/ranking."""
    clearance_condition = models.FieldCondition(
        key="permission_level",
        range=models.Range(
            gte=1,
            lte=clearance_level,
        ),
    )
    if is_executive:
        return models.Filter(must=[clearance_condition])

    department_scope = visible_departments or {department_id, "Global"}
    return models.Filter(
        must=[clearance_condition],
        should=[
            models.FieldCondition(
                key="department_id",
                match=models.MatchValue(value=visible_department),
            )
            for visible_department in sorted(department_scope)
        ],
    )


def metadata_consistency_filter(
    authorized_documents: dict[str, tuple[str, int]],
) -> models.Filter:
    """
    Require Qdrant access metadata to match the
    authorized SQL document catalog.

    Documents sharing the same department and
    permission level are grouped into one condition.
    """

    if not authorized_documents:
        raise ValueError(
            "Authorized document metadata is required"
        )

    grouped_documents: dict[
        tuple[str, int], list[str]
    ] = {}

    for document_id, metadata in (
        authorized_documents.items()
    ):
        department_id, permission_level = metadata

        if (
            not isinstance(document_id, str)
            or not document_id.strip()
            or not isinstance(department_id, str)
            or not department_id.strip()
            or type(permission_level) is not int
            or permission_level not in (1, 2, 3)
        ):
            raise ValueError(
                "Invalid authorized document metadata"
            )

        group_key = (
            department_id,
            permission_level,
        )

        grouped_documents.setdefault(
            group_key, []
        ).append(document_id)

    groups = []

    for (
        department_id,
        permission_level,
    ), document_ids in grouped_documents.items():

        groups.append(
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="document_id",
                        match=models.MatchAny(
                            any=document_ids
                        ),
                    ),
                    models.FieldCondition(
                        key="department_id",
                        match=models.MatchValue(
                            value=department_id
                        ),
                    ),
                    models.FieldCondition(
                        key="permission_level",
                        match=models.MatchValue(
                            value=permission_level
                        ),
                    ),
                ]
            )
        )

    return models.Filter(should=groups)


def payload_matches_document_metadata(
    payload: dict | None,
    authorized_documents: dict[str, tuple[str, int]],
) -> bool:
    """Validate exact scalar access metadata against SQL."""

    if not isinstance(payload, dict):
        return False

    document_id = payload.get("document_id")
    department_id = payload.get("department_id")
    permission_level = payload.get("permission_level")

    if (
        not isinstance(document_id, str)
        or not document_id.strip()
        or not isinstance(department_id, str)
        or not department_id.strip()
        or type(permission_level) is not int
        or permission_level not in (1, 2, 3)
    ):
        return False

    return authorized_documents.get(document_id) == (
        department_id,
        permission_level,
    )


def create_client() -> QdrantClient:
    """Create a client using the configured local Qdrant endpoint."""
    return QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)


def ensure_collection(client: QdrantClient) -> None:
    """Create the collection and payload indexes when they do not exist."""
    collections = client.get_collections().collections
    if not any(collection.name == COLLECTION_NAME for collection in collections):
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=models.VectorParams(
                size=VECTOR_SIZE,
                distance=VECTOR_DISTANCE,
            ),
        )

    for field_name, field_schema in PAYLOAD_SCHEMA.items():
        client.create_payload_index(
            collection_name=COLLECTION_NAME,
            field_name=field_name,
            field_schema=field_schema,
        )
