
"""Document lifecycle and failure recovery integration tests."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from qdrant_client import models
from sqlalchemy import select

from backend import main
from backend.database.models import Document, DocumentSource
from backend.qdrant_schema import COLLECTION_NAME
from backend.services import (
    document_delete_service,
    document_permission_service,
    document_reindex_service,
)
from scripts.evaluation.environment import EvaluationEnvironment


class TestDocumentLifecycle(unittest.TestCase):

    QUERY = "project charter"

    FIXTURE_PATH = (
        Path(__file__).resolve().parents[2]
        / "sample_data"
        / "project_charter.pdf"
    )

    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)

        # 1. Create an isolated environment for each test.
        self.environment = self.stack.enter_context(
            EvaluationEnvironment()
        )

        self.client = self.environment.client
        self.store = self.environment.store

        # 2. Redirect lifecycle services to the isolated databases.
        self.stack.enter_context(
            patch.object(
                document_delete_service,
                "create_client",
                return_value=self.store,
            )
        )

        self.stack.enter_context(
            patch.object(
                document_reindex_service,
                "create_client",
                return_value=self.store,
            )
        )

        self.stack.enter_context(
            patch.object(
                document_reindex_service,
                "SessionLocal",
                self.environment.session_factory,
            )
        )

        # 3. Restore the real background reindex implementation.
        # EvaluationEnvironment normally replaces this with a mock.
        self.stack.enter_context(
            patch.object(
                main,
                "run_document_reindex",
                document_reindex_service.run_document_reindex,
            )
        )

        # 4. Authenticate test identities.
        self.admin_headers = self.environment.login(
            "executive@enterprise.local"
        )

        self.user_headers = self.environment.login(
            "lifecycle-audit-user@enterprise.local"
        )

        # 5. Index a real multi-chunk document.
        uploaded = self.environment.upload_document(
            {
                "path": self.FIXTURE_PATH,
                "department": "General",
                "permission_level": 1,
                "content_type": "application/pdf",
            },
            self.admin_headers,
        )

        self.document_id = uploaded["document_id"]

        self.document_path = (
            f"/api/v1/documents/{self.document_id}"
        )

        self.original_chunks = self.environment.get_chunks(
            self.document_id
        )

        self.assertGreaterEqual(
            len(self.original_chunks),
            2,
            "Lifecycle tests require a multi-chunk document",
        )

        self.original_point_ids = {
            chunk["point_id"]
            for chunk in self.original_chunks
        }

        self.original_chunk_ids = {
            chunk["chunk_id"]
            for chunk in self.original_chunks
        }

        self.assert_document_state(
            status="indexed",
            permission_level=1,
        )

        self.assert_chunk_permissions(
            permission_level=1,
            expected_count=len(self.original_chunks),
        )

    # ---------------------------------------------------------
    # Shared inspection and API helpers
    # ---------------------------------------------------------

    def get_document_state(self):
        """Read the current catalog state using a fresh session."""

        with self.environment.session_factory() as db:
            document = db.get(Document, self.document_id)

            if document is None:
                return None

            return {
                "document_id": document.document_id,
                "status": document.status,
                "department_id": document.department_id,
                "permission_level": document.permission_level,
                "permission_update_target": (
                    document.permission_update_target
                ),
            }

    def source_exists(self):
        """Check whether the original source is still stored."""

        with self.environment.session_factory() as db:
            source = db.execute(
                select(DocumentSource).where(
                    DocumentSource.document_id
                    == self.document_id
                )
            ).scalar_one_or_none()

            return source is not None

    def assert_document_state(
        self,
        *,
        status,
        permission_level,
        permission_update_target=None,
    ):
        state = self.get_document_state()

        self.assertIsNotNone(state)

        self.assertEqual(
            state["status"],
            status,
        )

        self.assertEqual(
            state["permission_level"],
            permission_level,
        )

        self.assertEqual(
            state["department_id"],
            "General",
        )

        self.assertEqual(
            state["permission_update_target"],
            permission_update_target,
        )

    def assert_chunk_permissions(
        self,
        *,
        permission_level,
        expected_count=None,
    ):
        chunks = self.environment.get_chunks(
            self.document_id
        )

        self.assertTrue(chunks)

        if expected_count is not None:
            self.assertEqual(
                len(chunks),
                expected_count,
            )

        for chunk in chunks:
            self.assertEqual(
                chunk["document_id"],
                self.document_id,
            )

            self.assertEqual(
                chunk["department_id"],
                "General",
            )

            self.assertEqual(
                chunk["permission_level"],
                permission_level,
            )

        return chunks

    def change_permission(self, permission_level):
        return self.client.patch(
            f"{self.document_path}/permissions",
            headers=self.admin_headers,
            json={
                "permission_level": permission_level,
            },
        )

    def request_reindex(self):
        return self.client.post(
            f"{self.document_path}/reindex",
            headers=self.admin_headers,
        )

    def request_delete(self):
        return self.client.delete(
            self.document_path,
            headers=self.admin_headers,
        )

    def search(self, headers, mode="keyword"):
        response = self.client.post(
            "/api/v1/search",
            headers=headers,
            json={
                "query": self.QUERY,
                "search_mode": mode,
                "top_k": 20,
            },
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text,
        )

        return response.json()["results"]

    def assert_search_visible(self, headers):
        results = self.search(headers)

        self.assertTrue(
            any(
                result["document_id"] == self.document_id
                for result in results
            )
        )

    def assert_search_hidden(self, headers):
        for mode in ("keyword", "semantic", "hybrid"):
            with self.subTest(search_mode=mode):
                results = self.search(headers, mode)

                self.assertNotIn(
                    self.document_id,
                    {
                        result["document_id"]
                        for result in results
                    },
                )

    def assert_citation_hidden(self, headers):
        chunk_id = self.original_chunks[0]["chunk_id"]

        response = self.client.get(
            f"{self.document_path}/chunks/{chunk_id}",
            headers=headers,
        )

        self.assertEqual(
            response.status_code,
            404,
            response.text,
        )

        self.assertEqual(
            response.json()["detail"],
            "Source not found",
        )

    # ---------------------------------------------------------
    # Permission update tests
    # ---------------------------------------------------------

    def test_permission_update_all_chunks(self):
        self.assert_search_visible(self.user_headers)

        # Upgrade the document from L1 to L3.
        response = self.change_permission(3)

        self.assertEqual(
            response.status_code,
            200,
            response.text,
        )

        self.assert_document_state(
            status="indexed",
            permission_level=3,
        )

        chunks = self.assert_chunk_permissions(
            permission_level=3,
            expected_count=len(self.original_chunks),
        )

        self.assertEqual(
            {chunk["point_id"] for chunk in chunks},
            self.original_point_ids,
        )

        self.assertTrue(self.source_exists())

        self.assert_search_hidden(self.user_headers)
        self.assert_citation_hidden(self.user_headers)
        self.assert_search_visible(self.admin_headers)

        # Restore the original permission level.
        response = self.change_permission(1)

        self.assertEqual(
            response.status_code,
            200,
            response.text,
        )

        self.assert_document_state(
            status="indexed",
            permission_level=1,
        )

        self.assert_chunk_permissions(
            permission_level=1,
            expected_count=len(self.original_chunks),
        )

        self.assert_search_visible(self.user_headers)

        print(
            "Lifecycle permission update: "
            "L1 -> L3 -> L1: PASS"
        )

    def test_permission_update_failure_rolls_back(self):
        real_update = (
            document_permission_service
            .update_document_permission
        )

        calls = 0

        def fail_after_first_write(*args, **kwargs):
            nonlocal calls
            calls += 1

            result = real_update(*args, **kwargs)

            if calls == 1:
                raise RuntimeError(
                    "Simulated failure after permission write"
                )

            return result

        with patch.object(
            document_permission_service,
            "update_document_permission",
            side_effect=fail_after_first_write,
        ):
            response = self.change_permission(3)

        self.assertEqual(
            response.status_code,
            503,
            response.text,
        )

        # The second call must restore the original permission.
        self.assertEqual(calls, 2)

        self.assert_document_state(
            status="indexed",
            permission_level=1,
        )

        chunks = self.assert_chunk_permissions(
            permission_level=1,
            expected_count=len(self.original_chunks),
        )

        self.assertEqual(
            {chunk["point_id"] for chunk in chunks},
            self.original_point_ids,
        )

        self.assertTrue(self.source_exists())
        self.assert_search_visible(self.user_headers)

        print(
            "Lifecycle permission failure: "
            "rollback restored original state: PASS"
        )

    def test_permission_rollback_failure_is_fail_closed(self):
        real_update = (
            document_permission_service
            .update_document_permission
        )

        calls = 0

        def fail_update_and_rollback(*args, **kwargs):
            nonlocal calls
            calls += 1

            if calls == 1:
                real_update(*args, **kwargs)

                raise RuntimeError(
                    "Simulated failure after permission write"
                )

            raise RuntimeError(
                "Simulated permission rollback failure"
            )

        with patch.object(
            document_permission_service,
            "update_document_permission",
            side_effect=fail_update_and_rollback,
        ):
            response = self.change_permission(3)

        self.assertEqual(
            response.status_code,
            503,
            response.text,
        )

        self.assertEqual(calls, 2)

        # SQL must not claim that the document is indexed
        # while its permission update remains incomplete.
        self.assert_document_state(
            status="processing",
            permission_level=1,
            permission_update_target=3,
        )

        # The vector store still contains the new permission.
        self.assert_chunk_permissions(
            permission_level=3,
            expected_count=len(self.original_chunks),
        )

        self.assertTrue(self.source_exists())

        # Even the administrator must not retrieve this document.
        self.assert_search_hidden(self.user_headers)
        self.assert_search_hidden(self.admin_headers)

        self.assert_citation_hidden(self.user_headers)
        self.assert_citation_hidden(self.admin_headers)

        print(
            "Lifecycle rollback failure: "
            "inconsistent document remains hidden: PASS"
        )

    # ---------------------------------------------------------
    # Reindex tests
    # ---------------------------------------------------------


    def test_reindex_preserves_current_permissions(self):
        # Upgrade the document before reindexing.
        response = self.change_permission(3)

        self.assertEqual(
            response.status_code,
            200,
            response.text,
        )

        self.assert_document_state(
            status="indexed",
            permission_level=3,
        )

        self.assert_chunk_permissions(
            permission_level=3,
            expected_count=len(self.original_chunks),
        )

        # Preserve the real ingestion implementation.
        real_ingest = document_reindex_service.ingest

        observed_pre_ingestion = []

        def inspect_then_ingest(*args, **kwargs):
            # Observe the actual state immediately before
            # rebuilding the document's vector index.
            observed_pre_ingestion.append(
                {
                    "chunks": self.environment.get_chunks(
                        self.document_id
                    ),
                    "permission_level": kwargs.get(
                        "permission_level"
                    ),
                    "department_id": kwargs.get(
                        "department_id"
                    ),
                    "document_id": kwargs.get(
                        "document_id"
                    ),
                }
            )

            return real_ingest(*args, **kwargs)

        with patch.object(
            document_reindex_service,
            "ingest",
            side_effect=inspect_then_ingest,
        ) as observed_ingest:
            response = self.request_reindex()

        self.assertEqual(
            response.status_code,
            202,
            response.text,
        )

        observed_ingest.assert_called_once()

        # Verify that all old points were removed before
        # real ingestion started, regardless of ID reuse.
        self.assertEqual(
            len(observed_pre_ingestion),
            1,
        )

        observation = observed_pre_ingestion[0]

        self.assertEqual(
            observation["chunks"],
            [],
            "Old points must be removed before re-ingestion",
        )

        self.assertEqual(
            observation["permission_level"],
            3,
        )

        self.assertEqual(
            observation["department_id"],
            "General",
        )

        self.assertEqual(
            observation["document_id"],
            self.document_id,
        )

        # TestClient waits for the background task to finish.
        self.assert_document_state(
            status="indexed",
            permission_level=3,
        )

        chunks = self.assert_chunk_permissions(
            permission_level=3,
        )

        self.assertGreaterEqual(len(chunks), 2)

        self.assertTrue(self.source_exists())

        self.assert_search_hidden(self.user_headers)
        self.assert_citation_hidden(self.user_headers)
        self.assert_search_visible(self.admin_headers)

        print(
            "Lifecycle reindex: "
            "old points removed before ingestion: PASS"
        )

        print(
            "Lifecycle reindex: "
            "rebuilt chunks preserve current L3 permission: PASS"
        )


    def test_reindex_failure_and_retry(self):
        # Fail ingestion after the real reindex operation
        # has started and removed the old vector points.
        with patch.object(
            document_reindex_service,
            "ingest",
            side_effect=RuntimeError(
                "Simulated reindex ingestion failure"
            ),
        ) as failing_ingest:
            response = self.request_reindex()

            self.assertEqual(
                response.status_code,
                202,
                response.text,
            )

            failing_ingest.assert_called_once()

        self.assert_document_state(
            status="failed",
            permission_level=1,
        )

        self.assertEqual(
            self.environment.get_chunks(self.document_id),
            [],
        )

        self.assertTrue(self.source_exists())

        self.assert_search_hidden(self.user_headers)
        self.assert_search_hidden(self.admin_headers)

        self.assert_citation_hidden(self.user_headers)
        self.assert_citation_hidden(self.admin_headers)

        # Retry with the real ingestion implementation.
        response = self.request_reindex()

        self.assertEqual(
            response.status_code,
            202,
            response.text,
        )

        self.assert_document_state(
            status="indexed",
            permission_level=1,
        )

        chunks = self.assert_chunk_permissions(
            permission_level=1,
        )

        self.assertGreaterEqual(len(chunks), 2)
        self.assertTrue(self.source_exists())

        self.assert_search_visible(self.user_headers)

        print(
            "Lifecycle reindex failure: "
            "failed state and successful retry: PASS"
        )

    # ---------------------------------------------------------
    # Deletion tests
    # ---------------------------------------------------------

    def test_delete_failure_and_retry(self):
        point_id = self.original_chunks[0]["point_id"]

        def partially_delete_then_fail(*args, **kwargs):
            # Delete one actual point before simulating failure.
            self.store.delete(
                collection_name=COLLECTION_NAME,
                points_selector=models.PointIdsList(
                    points=[point_id],
                ),
                wait=True,
            )

            raise RuntimeError(
                "Simulated partial vector deletion failure"
            )

        with patch.object(
            document_delete_service,
            "delete_document_points",
            side_effect=partially_delete_then_fail,
        ) as failing_delete:
            response = self.request_delete()

            self.assertEqual(
                response.status_code,
                503,
                response.text,
            )

            failing_delete.assert_called_once()

        self.assert_document_state(
            status="deleting",
            permission_level=1,
        )

        remaining_chunks = self.environment.get_chunks(
            self.document_id
        )

        self.assertEqual(
            len(remaining_chunks),
            len(self.original_chunks) - 1,
        )

        self.assertNotIn(
            point_id,
            {
                chunk["point_id"]
                for chunk in remaining_chunks
            },
        )

        self.assertTrue(self.source_exists())

        self.assert_search_hidden(self.user_headers)
        self.assert_search_hidden(self.admin_headers)

        # Verify a surviving chunk is also inaccessible.
        surviving_chunk_id = remaining_chunks[0]["chunk_id"]

        for headers in (
            self.user_headers,
            self.admin_headers,
        ):
            response = self.client.get(
                f"{self.document_path}/chunks/"
                f"{surviving_chunk_id}",
                headers=headers,
            )

            self.assertEqual(
                response.status_code,
                404,
                response.text,
            )

            self.assertEqual(
                response.json()["detail"],
                "Source not found",
            )

        # Retry deletion using the real implementation.
        response = self.request_delete()

        self.assertEqual(
            response.status_code,
            204,
            response.text,
        )

        self.assertIsNone(self.get_document_state())
        self.assertFalse(self.source_exists())

        self.assertEqual(
            self.environment.get_chunks(self.document_id),
            [],
        )

        self.assert_search_hidden(self.user_headers)
        self.assert_search_hidden(self.admin_headers)

        response = self.client.get(
            self.document_path,
            headers=self.admin_headers,
        )

        self.assertEqual(
            response.status_code,
            404,
            response.text,
        )

        print(
            "Lifecycle deletion failure: "
            "partial deletion hidden and retry completed: PASS"
        )


if __name__ == "__main__":
    unittest.main()
