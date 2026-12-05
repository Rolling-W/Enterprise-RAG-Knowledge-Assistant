import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt

from backend import main
from scripts.evaluation.environment import EvaluationEnvironment

from contextlib import contextmanager

from backend.qdrant_schema import COLLECTION_NAME


class TestRBACSecurity(unittest.TestCase):
    """Verify API authorization using isolated databases."""

    QUERY = "security audit policy"

    DEPARTMENTS = (
        "General",
        "Finance",
        "Global",
    )

    MODES = (
        "keyword",
        "semantic",
        "hybrid",
    )

    @classmethod
    def setUpClass(cls):
        cls.environment = EvaluationEnvironment()
        cls.environment.__enter__()

        cls.addClassCleanup(
            cls.environment.__exit__,
            None,
            None,
            None,
        )

        cls.client = cls.environment.client

        cls.headers = {
            "admin": cls.environment.login(
                "executive@enterprise.local"
            ),
            "staff": cls.environment.login(
                "manager@enterprise.local"
            ),
            "finance": cls.environment.login(
                "finance.manager@enterprise.local"
            ),
            "user": cls.environment.login(
                "rbac-audit-user@enterprise.local"
            ),
        }

        cls.documents = {}

        # Create a complete department / clearance matrix.
        for department in cls.DEPARTMENTS:
            for level in (1, 2, 3):
                key = (department, level)

                marker = (
                    f"AUDIT_{department.upper()}_L{level}"
                )

                response = cls.client.post(
                    "/api/v1/upload",
                    headers=cls.headers["admin"],
                    data={
                        "department_id": department,
                        "permission_level": str(level),
                    },
                    files={
                        "file": (
                            f"audit-{department}-{level}.txt",
                            (
                                "Security audit policy.\n"
                                f"Document marker: {marker}.\n"
                                "Internal authorization test."
                            ).encode("utf-8"),
                            "text/plain",
                        )
                    },
                )

                if response.status_code != 202:
                    raise RuntimeError(
                        f"Fixture upload failed: "
                        f"{key}: {response.text}"
                    )

                body = response.json()

                if body["status"] != "indexed":
                    raise RuntimeError(
                        f"Fixture was not indexed: {key}"
                    )

                document_id = body["document_id"]

                chunks = cls.environment.get_chunks(
                    document_id
                )

                if len(chunks) != 1:
                    raise RuntimeError(
                        f"Expected exactly one chunk: {key}"
                    )

                cls.documents[key] = {
                    "document_id": document_id,
                    "chunk_id": chunks[0]["chunk_id"],
                    "marker": marker,
                }

        if len(cls.documents) != 9:
            raise RuntimeError(
                "Expected nine security test documents"
            )

        print("\nRBAC fixture dataset: 9 documents")

    def expected_document_ids(self, role):
        if role == "admin":
            return {
                document["document_id"]
                for document in self.documents.values()
            }

        clearance = {
            "staff": 2,
            "finance": 2,
            "user": 1,
        }[role]
        departments = {
            "staff": {"General", "Global"},
            "finance": {"Finance", "Global"},
            "user": {"General", "Global"},
        }[role]

        return {
            document["document_id"]
            for (department, level), document
            in self.documents.items()
            if department in departments
            and level <= clearance
        }

    def upload_request(
        self,
        role,
        department="General",
        level=1,
    ):
        return self.client.post(
            "/api/v1/upload",
            headers=self.headers[role],
            data={
                "department_id": department,
                "permission_level": str(level),
            },
            files={
                "file": (
                    "authorization-test.txt",
                    b"Temporary authorization test document.",
                    "text/plain",
                )
            },
        )

    def search_request(
        self,
        role,
        mode,
        filters=None,
    ):
        return self.client.post(
            "/api/v1/search",
            headers=self.headers[role],
            json={
                "query": self.QUERY,
                "search_mode": mode,
                "top_k": 20,
                "filters": filters or {},
            },
        )

    def test_missing_and_invalid_token(self):
        cases = (
            {},
            {
                "Authorization": "Bearer invalid-token"
            },
        )

        for headers in cases:
            with self.subTest(headers=headers):
                response = self.client.get(
                    "/api/v1/documents",
                    headers=headers,
                )

                self.assertEqual(
                    response.status_code,
                    401,
                    response.text,
                )

    def test_expired_token_rejected(self):
        token, _ = main.create_access_token(
            "executive@enterprise.local"
        )

        claims = jwt.decode(
            token,
            main.JWT_SECRET,
            algorithms=[main.JWT_ALGORITHM],
            issuer=main.JWT_ISSUER,
        )

        now = datetime.now(timezone.utc)

        claims["iat"] = now - timedelta(hours=2)
        claims["exp"] = now - timedelta(hours=1)

        expired_token = jwt.encode(
            claims,
            main.JWT_SECRET,
            algorithm=main.JWT_ALGORITHM,
        )

        response = self.client.get(
            "/api/v1/documents",
            headers={
                "Authorization": (
                    f"Bearer {expired_token}"
                )
            },
        )

        self.assertEqual(
            response.status_code,
            401,
            response.text,
        )

    def test_upload_role_boundaries(self):
        cases = (
            ("user", "General", 1),
            ("staff", "General", 2),
            ("staff", "General", 3),
            ("staff", "Finance", 1),
            ("staff", "Global", 1),
            ("finance", "Finance", 2),
            ("finance", "General", 1),
        )

        for role, department, level in cases:
            with self.subTest(
                role=role,
                department=department,
                level=level,
            ):
                response = self.upload_request(
                    role,
                    department,
                    level,
                )

                self.assertEqual(
                    response.status_code,
                    403,
                    response.text,
                )

    def test_invalid_upload_metadata(self):
        cases = (
            ("General", 0),
            ("General", 4),
            ("UnknownDepartment", 1),
        )

        for department, level in cases:
            with self.subTest(
                department=department,
                level=level,
            ):
                response = self.upload_request(
                    "admin",
                    department,
                    level,
                )

                self.assertEqual(
                    response.status_code,
                    422,
                    response.text,
                )

    def test_management_role_boundaries(self):
        document_id = self.documents[
            ("General", 1)
        ]["document_id"]

        path = f"/api/v1/documents/{document_id}"

        for role in ("user", "staff"):
            headers = self.headers[role]

            requests = (
                (
                    "PATCH",
                    f"{path}/permissions",
                    {"permission_level": 2},
                ),
                (
                    "POST",
                    f"{path}/reindex",
                    None,
                ),
                (
                    "DELETE",
                    path,
                    None,
                ),
                (
                    "POST",
                    "/api/v1/search/debug",
                    {
                        "query": self.QUERY,
                        "search_mode": "hybrid",
                        "top_k": 5,
                    },
                ),
            )

            for method, endpoint, payload in requests:
                with self.subTest(
                    role=role,
                    method=method,
                    endpoint=endpoint,
                ):
                    response = self.client.request(
                        method,
                        endpoint,
                        headers=headers,
                        json=payload,
                    )

                    self.assertEqual(
                        response.status_code,
                        403,
                        response.text,
                    )

    def test_document_listing_visibility(self):
        for role in self.headers:
            with self.subTest(role=role):
                response = self.client.get(
                    "/api/v1/documents",
                    headers=self.headers[role],
                    params={"page_size": 100},
                )

                self.assertEqual(
                    response.status_code,
                    200,
                    response.text,
                )

                body = response.json()

                actual_ids = {
                    item["document_id"]
                    for item in body["items"]
                }

                expected_ids = (
                    self.expected_document_ids(role)
                )

                self.assertEqual(
                    actual_ids,
                    expected_ids,
                )

                self.assertEqual(
                    body["total"],
                    len(expected_ids),
                )

    def test_document_detail_visibility(self):
        for role in self.headers:
            expected_ids = (
                self.expected_document_ids(role)
            )

            for key, document in self.documents.items():
                document_id = document["document_id"]

                with self.subTest(role=role, document=key):
                    response = self.client.get(
                        f"/api/v1/documents/{document_id}",
                        headers=self.headers[role],
                    )

                    expected_status = (
                        200
                        if document_id in expected_ids
                        else 404
                    )

                    self.assertEqual(
                        response.status_code,
                        expected_status,
                        response.text,
                    )

                    if expected_status == 404:
                        self.assertEqual(
                            response.json()["detail"],
                            "Document not found",
                        )
                    else:
                        self.assertEqual(
                            response.json()["document_id"],
                            document_id,
                        )

    def test_three_mode_retrieval_visibility(self):
        for role in self.headers:
            expected_ids = (
                self.expected_document_ids(role)
            )

            for mode in self.MODES:
                with self.subTest(role=role, mode=mode):
                    response = self.search_request(
                        role,
                        mode,
                    )

                    self.assertEqual(
                        response.status_code,
                        200,
                        response.text,
                    )

                    results = response.json()["results"]

                    actual_ids = {
                        result["document_id"]
                        for result in results
                    }

                    self.assertEqual(
                        actual_ids,
                        expected_ids,
                    )

                    self.assertEqual(
                        len(results),
                        len(expected_ids),
                    )

                    print(
                        f"RBAC search: {role:<5} "
                        f"{mode:<8} "
                        f"{len(actual_ids)} authorized docs"
                    )

    def test_citation_preview_visibility(self):
        for role in self.headers:
            expected_ids = (
                self.expected_document_ids(role)
            )

            for key, document in self.documents.items():
                document_id = document["document_id"]
                chunk_id = document["chunk_id"]

                with self.subTest(role=role, document=key):
                    response = self.client.get(
                        f"/api/v1/documents/{document_id}"
                        f"/chunks/{chunk_id}",
                        headers=self.headers[role],
                    )

                    expected_status = (
                        200
                        if document_id in expected_ids
                        else 404
                    )

                    self.assertEqual(
                        response.status_code,
                        expected_status,
                        response.text,
                    )

                    if expected_status == 200:
                        self.assertIn(
                            document["marker"],
                            response.json()["content"],
                        )
                    else:
                        self.assertEqual(
                            response.json()["detail"],
                            "Source not found",
                        )

    def test_search_department_filter_boundaries(self):
        forbidden_filters = (
            ("staff", "Finance"),
            ("user", "Finance"),
            ("finance", "General"),
        )

        for role, department in forbidden_filters:
            for mode in self.MODES:
                with self.subTest(
                    role=role,
                    department=department,
                    mode=mode,
                ):
                    response = self.search_request(
                        role,
                        mode,
                        filters={
                            "department": department
                        },
                    )

                    self.assertEqual(
                        response.status_code,
                        403,
                        response.text,
                    )

    def test_finance_manager_department_filter(self):
        for mode in self.MODES:
            with self.subTest(mode=mode):
                response = self.search_request(
                    "finance",
                    mode,
                    filters={"department": "Finance"},
                )

                self.assertEqual(
                    response.status_code,
                    200,
                    response.text,
                )

                actual_ids = {
                    result["document_id"]
                    for result in response.json()["results"]
                }
                expected_ids = {
                    self.documents[(department, level)]["document_id"]
                    for department, level in (
                        ("Finance", 1),
                        ("Finance", 2),
                    )
                }

                self.assertEqual(actual_ids, expected_ids)

    def test_conversation_cross_user_isolation(self):
        owner_headers = self.headers["user"]

        response = self.client.post(
            "/api/v1/conversations",
            headers=owner_headers,
            json={"title": "Private RBAC Conversation"},
        )

        self.assertEqual(
            response.status_code, 201, response.text
        )

        conversation_id = response.json()["conversation_id"]
        path = f"/api/v1/conversations/{conversation_id}"

        # Populate the conversation with real retrieval
        # and a mocked LLM response.
        with patch.object(
            main,
            "generate_answer",
            return_value="Private test answer.",
        ):
            response = self.client.post(
                f"{path}/messages",
                headers=owner_headers,
                json={"content": self.QUERY},
            )

        self.assertEqual(
            response.status_code, 201, response.text
        )

        original = self.client.get(
            path,
            headers=owner_headers,
        )

        self.assertEqual(original.status_code, 200)
        original_messages = original.json()["messages"]
        self.assertEqual(len(original_messages), 2)

        # Neither managers nor executives may access
        # another user's private conversation.
        for role in ("staff", "finance", "admin"):
            headers = self.headers[role]

            with self.subTest(role=role):
                listing = self.client.get(
                    "/api/v1/conversations",
                    headers=headers,
                    params={"page_size": 100},
                )

                self.assertEqual(
                    listing.status_code, 200, listing.text
                )

                self.assertNotIn(
                    conversation_id,
                    {
                        item["conversation_id"]
                        for item in listing.json()["items"]
                    },
                )

                requests = (
                    ("GET", path, None),
                    (
                        "POST",
                        f"{path}/messages",
                        {"content": "Unauthorized message"},
                    ),
                    ("POST", f"{path}/generate", None),
                    ("DELETE", path, None),
                )

                with patch.object(
                    main,
                    "generate_answer",
                    return_value="Unexpected generation",
                ) as mock_generation:

                    for method, endpoint, payload in requests:
                        with self.subTest(
                            method=method,
                            endpoint=endpoint,
                        ):
                            response = self.client.request(
                                method,
                                endpoint,
                                headers=headers,
                                json=payload,
                            )

                            self.assertEqual(
                                response.status_code,
                                404,
                                response.text,
                            )

                            self.assertEqual(
                                response.json()["detail"],
                                "Conversation not found",
                            )

                    mock_generation.assert_not_called()

        # Unauthorized requests must not alter the
        # owner's persisted conversation.
        response = self.client.get(
            path,
            headers=owner_headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["messages"],
            original_messages,
        )

        # The actual owner must still be able to delete it.
        response = self.client.delete(
            path,
            headers=owner_headers,
        )

        self.assertEqual(
            response.status_code, 204, response.text
        )

        response = self.client.get(
            path,
            headers=owner_headers,
        )

        self.assertEqual(response.status_code, 404)

    def test_llm_context_authorization(self):
        for role in ("user", "staff", "finance", "admin"):
            with self.subTest(role=role):
                headers = self.headers[role]
                expected_ids = self.expected_document_ids(role)

                response = self.client.post(
                    "/api/v1/conversations",
                    headers=headers,
                    json={"title": f"Context audit - {role}"},
                )

                self.assertEqual(
                    response.status_code, 201, response.text
                )

                conversation_id = response.json()[
                    "conversation_id"
                ]

                path = (
                    f"/api/v1/conversations/{conversation_id}"
                )

                try:
                    with patch.object(
                        main,
                        "generate_answer",
                        return_value="Authorized test answer.",
                    ) as mock_generation:

                        response = self.client.post(
                            f"{path}/messages",
                            headers=headers,
                            json={"content": self.QUERY},
                        )

                    self.assertEqual(
                        response.status_code,
                        201,
                        response.text,
                    )

                    mock_generation.assert_called_once()

                    arguments = mock_generation.call_args.kwargs

                    self.assertEqual(
                        arguments["question"],
                        self.QUERY,
                    )

                    context = arguments["context"]

                    self.assertTrue(context.strip())

                    context_ids = set()

                    for document in self.documents.values():
                        document_id = document["document_id"]
                        marker = document["marker"]

                        if marker in context:
                            context_ids.add(document_id)

                        if document_id not in expected_ids:
                            self.assertNotIn(
                                marker,
                                context,
                                f"Unauthorized context: "
                                f"{role} / {marker}",
                            )

                    expected_count = min(
                        5, len(expected_ids)
                    )

                    self.assertEqual(
                        len(context_ids),
                        expected_count,
                    )

                    self.assertTrue(
                        context_ids.issubset(expected_ids)
                    )

                    response = self.client.get(
                        path,
                        headers=headers,
                    )

                    self.assertEqual(
                        response.status_code,
                        200,
                        response.text,
                    )

                    messages = response.json()["messages"]

                    self.assertEqual(len(messages), 2)
                    self.assertEqual(
                        messages[1]["role"], "assistant"
                    )

                    citations = messages[1]["citations"]

                    citation_ids = {
                        citation["document_id"]
                        for citation in citations
                    }

                    self.assertEqual(
                        citation_ids,
                        context_ids,
                    )

                    self.assertEqual(
                        len(citations),
                        expected_count,
                    )

                    for citation in citations:
                        self.assertFalse(
                            citation["unavailable"]
                        )

                    print(
                        f"RAG context: {role:<5} "
                        f"{len(context_ids)} authorized sources"
                    )

                finally:
                    cleanup = self.client.delete(
                        path,
                        headers=headers,
                    )

                    self.assertEqual(
                        cleanup.status_code,
                        204,
                        cleanup.text,
                    )

    def test_citation_revocation_and_new_context(self):
        headers = self.headers["user"]
        admin_headers = self.headers["admin"]

        document = self.documents[("General", 1)]

        document_id = document["document_id"]
        chunk_id = document["chunk_id"]
        marker = document["marker"]

        document_path = f"/api/v1/documents/{document_id}"
        permission_path = f"{document_path}/permissions"
        preview_path = f"{document_path}/chunks/{chunk_id}"

        response = self.client.post(
            "/api/v1/conversations",
            headers=headers,
            json={"title": "Citation revocation audit"},
        )

        self.assertEqual(
            response.status_code, 201, response.text
        )

        conversation_id = response.json()["conversation_id"]
        path = f"/api/v1/conversations/{conversation_id}"

        try:
            # Generate an answer while access is permitted.
            with patch.object(
                main,
                "generate_answer",
                return_value="Original authorized answer.",
            ) as mock_generation:

                response = self.client.post(
                    f"{path}/messages",
                    headers=headers,
                    json={"content": self.QUERY},
                )

            self.assertEqual(
                response.status_code, 201, response.text
            )

            mock_generation.assert_called_once()

            self.assertIn(
                marker,
                mock_generation.call_args.kwargs["context"],
            )

            response = self.client.get(
                path,
                headers=headers,
            )

            self.assertEqual(response.status_code, 200)

            original_message = response.json()["messages"][1]

            original_citation = next(
                citation
                for citation in original_message["citations"]
                if citation["document_id"] == document_id
            )

            self.assertFalse(
                original_citation["unavailable"]
            )

            original_score = original_citation["score"]
            original_title = original_citation["title"]

            self.assertIsNotNone(original_score)

            # Confirm the source is initially accessible.
            response = self.client.get(
                preview_path,
                headers=headers,
            )

            self.assertEqual(response.status_code, 200)
            self.assertIn(marker, response.json()["content"])

            # Revoke access through the real permission API.
            response = self.client.patch(
                permission_path,
                headers=admin_headers,
                json={"permission_level": 3},
            )

            self.assertEqual(
                response.status_code, 200, response.text
            )

            # Historical citations must be marked unavailable.
            response = self.client.get(
                path,
                headers=headers,
            )

            self.assertEqual(response.status_code, 200)

            revoked_message = response.json()["messages"][1]

            revoked_citation = next(
                citation
                for citation in revoked_message["citations"]
                if citation["document_id"] == document_id
            )

            self.assertTrue(
                revoked_citation["unavailable"]
            )

            self.assertEqual(
                revoked_citation["title"],
                "Unavailable source",
            )

            self.assertIsNone(
                revoked_citation["score"]
            )

            # Historical answer retention is intentional.
            self.assertEqual(
                revoked_message["content"],
                original_message["content"],
            )

            # Direct source access must now be denied.
            response = self.client.get(
                preview_path,
                headers=headers,
            )

            self.assertEqual(
                response.status_code, 404, response.text
            )

            # Generate a new answer after revocation.
            with patch.object(
                main,
                "generate_answer",
                return_value="Post-revocation answer.",
            ) as mock_generation:

                response = self.client.post(
                    f"{path}/messages",
                    headers=headers,
                    json={"content": self.QUERY},
                )

            self.assertEqual(
                response.status_code, 201, response.text
            )

            mock_generation.assert_called_once()

            new_context = (
                mock_generation.call_args.kwargs["context"]
            )

            self.assertNotIn(marker, new_context)

            self.assertIn(
                self.documents[("Global", 1)]["marker"],
                new_context,
            )

            response = self.client.get(
                path,
                headers=headers,
            )

            self.assertEqual(response.status_code, 200)

            messages = response.json()["messages"]

            self.assertEqual(len(messages), 4)

            new_citation_ids = {
                citation["document_id"]
                for citation in messages[-1]["citations"]
            }

            self.assertEqual(
                new_citation_ids,
                {
                    self.documents[("Global", 1)]["document_id"]
                },
            )

            # Restore the original permission.
            response = self.client.patch(
                permission_path,
                headers=admin_headers,
                json={"permission_level": 1},
            )

            self.assertEqual(
                response.status_code, 200, response.text
            )

            response = self.client.get(
                path,
                headers=headers,
            )

            self.assertEqual(response.status_code, 200)

            restored_citation = next(
                citation
                for citation in response.json()["messages"][1][
                    "citations"
                ]
                if citation["document_id"] == document_id
            )

            self.assertFalse(
                restored_citation["unavailable"]
            )

            self.assertEqual(
                restored_citation["title"],
                original_title,
            )

            self.assertEqual(
                restored_citation["score"],
                original_score,
            )

            response = self.client.get(
                preview_path,
                headers=headers,
            )

            self.assertEqual(response.status_code, 200)
            self.assertIn(marker, response.json()["content"])

        finally:
            # Restore shared fixture state even if an
            # assertion fails.
            restore = self.client.patch(
                permission_path,
                headers=admin_headers,
                json={"permission_level": 1},
            )

            cleanup = self.client.delete(
                path,
                headers=headers,
            )

            self.assertEqual(
                restore.status_code, 200, restore.text
            )

            self.assertEqual(
                cleanup.status_code, 204, cleanup.text
            )

    @contextmanager
    def corrupted_chunk_payload(
        self,
        document,
        *,
        updates=None,
        remove_fields=(),
    ):
        """
        Temporarily corrupt a fixture chunk's Qdrant payload.

        SQL metadata remains unchanged. Restore the original
        payload after each test scenario.
        """

        chunks = self.environment.get_chunks(
            document["document_id"]
        )

        self.assertEqual(len(chunks), 1)

        chunk = chunks[0]
        point_id = chunk["point_id"]

        original_payload = {
            key: value
            for key, value in chunk.items()
            if key != "point_id"
        }

        corrupted_payload = dict(original_payload)

        if updates:
            corrupted_payload.update(updates)

        for field in remove_fields:
            corrupted_payload.pop(field, None)

        self.assertNotEqual(
            corrupted_payload,
            original_payload,
        )

        try:
            self.environment.store.overwrite_payload(
                collection_name=COLLECTION_NAME,
                payload=corrupted_payload,
                points=[point_id],
                wait=True,
            )

            yield

        finally:
            self.environment.store.overwrite_payload(
                collection_name=COLLECTION_NAME,
                payload=original_payload,
                points=[point_id],
                wait=True,
            )

    def metadata_corruption_cases(self):
        return (
            (
                "permission_mismatch",
                "staff",
                {"permission_level": 2},
                (),
            ),
            (
                "restricted_permission",
                "user",
                {"permission_level": 3},
                (),
            ),
            (
                "invalid_permission",
                "user",
                {"permission_level": 0},
                (),
            ),
            (
                "missing_permission",
                "admin",
                {},
                ("permission_level",),
            ),
            (
                "department_mismatch",
                "staff",
                {"department_id": "Global"},
                (),
            ),
            (
                "restricted_department",
                "user",
                {"department_id": "Finance"},
                (),
            ),
            (
                "missing_department",
                "admin",
                {},
                ("department_id",),
            ),
                        (
                "array_permission",
                "user",
                {"permission_level": [1, 3]},
                (),
            ),
            (
                "array_department",
                "user",
                {"department_id": ["General", "Finance"]},
                (),
            ),
            (
                "array_document_id",
                "user",
                {
                    "document_id": [
                        self.documents[("General", 1)]["document_id"],
                        self.documents[("Finance", 3)]["document_id"],
                    ]
                },
                (),
            ),
        )

    def test_retrieval_metadata_consistency(self):
        document = self.documents[("General", 1)]
        target_id = document["document_id"]

        for (
            scenario,
            role,
            updates,
            remove_fields,
        ) in self.metadata_corruption_cases():

            expected_ids = (
                self.expected_document_ids(role)
                - {target_id}
            )

            with self.corrupted_chunk_payload(
                document,
                updates=updates,
                remove_fields=remove_fields,
            ):
                for mode in self.MODES:
                    with self.subTest(
                        scenario=scenario,
                        role=role,
                        mode=mode,
                    ):
                        response = self.search_request(
                            role,
                            mode,
                        )

                        self.assertEqual(
                            response.status_code,
                            200,
                            response.text,
                        )

                        results = response.json()["results"]

                        actual_ids = {
                            result["document_id"]
                            for result in results
                        }

                        self.assertNotIn(
                            target_id,
                            actual_ids,
                            f"Inconsistent chunk returned: "
                            f"{scenario} / {role} / {mode}",
                        )

                        self.assertEqual(
                            actual_ids,
                            expected_ids,
                            f"Unexpected visibility: "
                            f"{scenario} / {role} / {mode}",
                        )

                        print(
                            f"Metadata retrieval: "
                            f"{scenario} / {role} / {mode}: PASS"
                        )

    def test_citation_metadata_consistency(self):
        document = self.documents[("General", 1)]

        document_id = document["document_id"]
        chunk_id = document["chunk_id"]

        path = (
            f"/api/v1/documents/{document_id}"
            f"/chunks/{chunk_id}"
        )

        for (
            scenario,
            role,
            updates,
            remove_fields,
        ) in self.metadata_corruption_cases():

            with self.subTest(
                scenario=scenario,
                role=role,
            ):
                # The unmodified source must be accessible.
                baseline = self.client.get(
                    path,
                    headers=self.headers[role],
                )

                self.assertEqual(
                    baseline.status_code,
                    200,
                    baseline.text,
                )

                with self.corrupted_chunk_payload(
                    document,
                    updates=updates,
                    remove_fields=remove_fields,
                ):
                    response = self.client.get(
                        path,
                        headers=self.headers[role],
                    )

                    self.assertEqual(
                        response.status_code,
                        404,
                        f"Inconsistent citation source: "
                        f"{scenario} / {role}: "
                        f"{response.text}",
                    )

                    self.assertEqual(
                        response.json()["detail"],
                        "Source not found",
                    )

                # Confirm fixture restoration.
                restored = self.client.get(
                    path,
                    headers=self.headers[role],
                )

                self.assertEqual(
                    restored.status_code,
                    200,
                    restored.text,
                )

                self.assertIn(
                    document["marker"],
                    restored.json()["content"],
                )

                print(
                    f"Metadata citation: "
                    f"{scenario} / {role}: PASS"
                )

    def test_debug_metadata_consistency(self):
        document = self.documents[("General", 1)]
        target_id = document["document_id"]
        target_chunk_id = document["chunk_id"]

        expected_ids = (
            self.expected_document_ids("admin")
            - {target_id}
        )

        for (
            scenario,
            _role,
            updates,
            remove_fields,
        ) in self.metadata_corruption_cases():

            with self.corrupted_chunk_payload(
                document,
                updates=updates,
                remove_fields=remove_fields,
            ):
                for mode in self.MODES:
                    with self.subTest(
                        scenario=scenario,
                        mode=mode,
                    ):
                        response = self.client.post(
                            "/api/v1/search/debug",
                            headers=self.headers["admin"],
                            json={
                                "query": self.QUERY,
                                "search_mode": mode,
                                "top_k": 10,
                                "candidate_limit": 20,
                            },
                        )

                        self.assertEqual(
                            response.status_code,
                            200,
                            response.text,
                        )

                        candidates = response.json()["candidates"]

                        actual_ids = {
                            candidate["document_id"]
                            for candidate in candidates
                        }

                        actual_chunk_ids = {
                            candidate["chunk_id"]
                            for candidate in candidates
                        }

                        self.assertNotIn(
                            target_id,
                            actual_ids,
                        )

                        self.assertNotIn(
                            target_chunk_id,
                            actual_chunk_ids,
                        )

                        self.assertEqual(
                            actual_ids,
                            expected_ids,
                        )

                        print(
                            f"Metadata debug: "
                            f"{scenario} / {mode}: PASS"
                        )

    def test_corrupted_metadata_excluded_from_llm_context(self):
        document = self.documents[("General", 1)]
        remaining_document = self.documents[("Global", 1)]

        scenarios = (
            (
                "permission_mismatch",
                {"permission_level": 3},
                (),
            ),
            (
                "department_mismatch",
                {"department_id": "Finance"},
                (),
            ),
            (
                "missing_permission",
                {},
                ("permission_level",),
            ),
            (
                "array_permission",
                {"permission_level": [1, 3]},
                (),
            ),
        )

        headers = self.headers["user"]

        for scenario, updates, remove_fields in scenarios:
            with self.subTest(scenario=scenario):

                created = self.client.post(
                    "/api/v1/conversations",
                    headers=headers,
                    json={
                        "title": f"Metadata audit: {scenario}"
                    },
                )

                self.assertEqual(
                    created.status_code,
                    201,
                    created.text,
                )

                conversation_id = (
                    created.json()["conversation_id"]
                )

                conversation_path = (
                    f"/api/v1/conversations/{conversation_id}"
                )

                try:
                    with self.corrupted_chunk_payload(
                        document,
                        updates=updates,
                        remove_fields=remove_fields,
                    ):
                        with patch.object(
                            main,
                            "generate_answer",
                            return_value="Authorized test answer.",
                        ) as generator:

                            response = self.client.post(
                                f"{conversation_path}/messages",
                                headers=headers,
                                json={"content": self.QUERY},
                            )

                            self.assertEqual(
                                response.status_code,
                                201,
                                response.text,
                            )

                            generator.assert_called_once()

                            context = (
                                generator.call_args.kwargs["context"]
                            )

                            self.assertNotIn(
                                document["marker"],
                                context,
                            )

                            self.assertIn(
                                remaining_document["marker"],
                                context,
                            )

                        restored = self.client.get(
                            conversation_path,
                            headers=headers,
                        )

                        self.assertEqual(
                            restored.status_code,
                            200,
                            restored.text,
                        )

                        messages = restored.json()["messages"]

                        self.assertEqual(len(messages), 2)

                        assistant_message = messages[-1]

                        self.assertEqual(
                            assistant_message["role"],
                            "assistant",
                        )

                        citation_ids = {
                            citation["document_id"]
                            for citation in (
                                assistant_message["citations"]
                            )
                        }

                        self.assertEqual(
                            citation_ids,
                            {
                                remaining_document["document_id"]
                            },
                        )

                        print(
                            f"Metadata RAG context: "
                            f"{scenario}: PASS"
                        )

                finally:
                    deleted = self.client.delete(
                        conversation_path,
                        headers=headers,
                    )

                    self.assertEqual(
                        deleted.status_code,
                        204,
                        deleted.text,
                    )


if __name__ == "__main__":
    unittest.main()