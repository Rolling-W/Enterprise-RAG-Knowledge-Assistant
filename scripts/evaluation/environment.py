"""Isolated API environment for the retrieval evaluation benchmark.

Uses the existing FastAPI application, real ingestion and retrieval
logic, an in-memory SQLite catalog, and an in-memory Qdrant store.

No production database or external Qdrant server is modified.
"""

from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from qdrant_client import QdrantClient, models
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import main
from backend.database.models import Base
from backend.qdrant_schema import COLLECTION_NAME


class EvaluationEnvironment:
    """Manage an isolated environment for benchmark execution."""

    def __init__(self):
        self._stack = None
        self.engine = None
        self.store = None
        self.client = None
        self.session_factory = None

    def __enter__(self):
        if self._stack is not None:
            raise RuntimeError("Evaluation environment is already active")

        self._stack = ExitStack()

        try:
            # 1. Isolated SQLite catalog.
            self.engine = create_engine(
                "sqlite+pysqlite:///:memory:",
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
            )

            self._stack.callback(self.engine.dispose)

            @event.listens_for(self.engine, "connect")
            def enable_foreign_keys(connection, connection_record):
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

            Base.metadata.create_all(bind=self.engine)

            self.session_factory = sessionmaker(
                bind=self.engine,
                autoflush=False,
                autocommit=False,
            )

            def override_get_db():
                db = self.session_factory()
                try:
                    yield db
                finally:
                    db.close()

            self._stack.enter_context(
                patch.dict(
                    main.app.dependency_overrides,
                    {main.get_db: override_get_db},
                )
            )

            # 2. Isolated Qdrant vector store.
            self.store = QdrantClient(":memory:")

            # Register the original close method before patching it.
            self._stack.callback(self.store.close)

            # API requests may close their client after each request.
            # Keep the shared evaluation store alive until teardown.
            self._stack.enter_context(
                patch.object(
                    self.store,
                    "close",
                    return_value=None,
                )
            )

            self._stack.enter_context(
                patch.object(
                    main,
                    "create_client",
                    return_value=self.store,
                )
            )

            # 3. Prevent background reindex jobs from accessing
            # external database connections.
            self._stack.enter_context(
                patch.object(
                    main,
                    "run_document_reindex",
                    return_value=None,
                )
            )

            # 4. Existing FastAPI application.
            # Match the existing integration test setup.
            self.client = TestClient(main.app)
            self._stack.callback(self.client.close)

            return self

        except BaseException:
            self._stack.close()
            self._stack = None
            raise

    def __exit__(self, exc_type, exc_value, traceback):
        if self._stack is not None:
            try:
                self._stack.close()
            finally:
                self._stack = None

        return False

    def login(self, username="executive@enterprise.local"):
        """Authenticate using the existing development login API."""

        response = self.client.post(
            "/api/v1/auth/login",
            json={
                "username": username,
                "password": "demo123",
            },
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"Login failed for {username}: "
                f"{response.status_code} {response.text}"
            )

        return {
            "Authorization": (
                f"Bearer {response.json()['access_token']}"
            )
        }

    def upload_document(self, document, headers):
        """Index a benchmark document through the real upload API."""

        path = Path(document["path"])

        if not path.is_file():
            raise FileNotFoundError(path)

        with path.open("rb") as source:
            response = self.client.post(
                "/api/v1/upload",
                headers=headers,
                data={
                    "department_id": document["department"],
                    "permission_level": str(
                        document["permission_level"]
                    ),
                },
                files={
                    "file": (
                        path.name,
                        source,
                        document["content_type"],
                    )
                },
            )

        if response.status_code != 202:
            raise RuntimeError(
                f"Upload failed for {path.name}: "
                f"{response.status_code} {response.text}"
            )

        result = response.json()

        if result["status"] != "indexed":
            raise RuntimeError(
                f"Document was not indexed: {path.name}"
            )

        if (
            result["department_id"] != document["department"]
            or result["permission_level"]
            != document["permission_level"]
        ):
            raise RuntimeError(
                f"Unexpected document metadata: {path.name}"
            )

        return result

    def get_chunks(self, document_id):
        """Read all indexed chunks for one evaluation document.

        This is an offline ground-truth inspection helper, not
        a user-facing retrieval or authorization endpoint.
        """

        query_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id",
                    match=models.MatchValue(value=document_id),
                )
            ]
        )

        chunks = []
        offset = None

        while True:
            points, next_offset = self.store.scroll(
                collection_name=COLLECTION_NAME,
                scroll_filter=query_filter,
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )

            for point in points:
                payload = point.payload or {}

                chunks.append({
                    "point_id": str(point.id),
                    **payload,
                })

            if next_offset is None:
                break

            offset = next_offset

        return chunks
