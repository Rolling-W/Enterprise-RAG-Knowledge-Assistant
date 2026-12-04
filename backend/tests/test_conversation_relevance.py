
"""Regression tests for conversation-only relevance filtering.

Run:
    python -m unittest discover -s backend/tests \
        -p "test_conversation_relevance.py" -v
"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from backend import main
from scripts.evaluation.environment import EvaluationEnvironment


class TestConversationRelevance(unittest.TestCase):
    """Verify relevance filtering and conversation persistence."""

    QUESTION = "What is the corporate annual leave policy?"
    ANSWER = "Controlled grounded test answer."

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

        cls.headers = cls.environment.login(
            "executive@enterprise.local"
        )

        cls.markers = {}

        # Create five real, authorized, single-chunk documents.
        for index in range(1, 6):
            marker = f"RELEVANCE_FIXTURE_{index:02d}"

            content = (
                "Corporate annual leave policy.\n"
                "Employees receive 23 days of annual leave.\n"
                f"Document marker: {marker}."
            )

            response = cls.client.post(
                "/api/v1/upload",
                headers=cls.headers,
                data={
                    "department_id": "General",
                    "permission_level": "1",
                },
                files={
                    "file": (
                        f"relevance-policy-{index}.txt",
                        content.encode("utf-8"),
                        "text/plain",
                    )
                },
            )

            if response.status_code != 202:
                raise RuntimeError(
                    f"Fixture upload failed: {response.text}"
                )

            body = response.json()

            if body["status"] != "indexed":
                raise RuntimeError(
                    f"Fixture indexing failed: {body}"
                )

            cls.markers[body["document_id"]] = marker

        # Obtain valid SearchResult objects through the real API.
        response = cls.client.post(
            "/api/v1/search",
            headers=cls.headers,
            json={
                "query": cls.QUESTION,
                "search_mode": "hybrid",
                "top_k": 5,
            },
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"Fixture retrieval failed: {response.text}"
            )

        results = response.json()["results"]

        if len(results) != 5:
            raise RuntimeError(
                f"Expected five fixture results, got {len(results)}"
            )

        cls.results = [
            main.SearchResult.model_validate(result)
            for result in results
        ]

        if {
            result.document_id for result in cls.results
        } != set(cls.markers):
            raise RuntimeError(
                "Retrieved documents do not match fixtures"
            )

    def scored_results(self, scores):
        """Copy valid results with deterministic test scores."""

        if len(scores) > len(self.results):
            raise ValueError("Too many fixture scores")

        return [
            result.model_copy(update={"score": score})
            for result, score in zip(self.results, scores)
        ]

    def create_conversation(self):
        response = self.client.post(
            "/api/v1/conversations",
            headers=self.headers,
            json={"title": "Relevance filtering test"},
        )

        self.assertEqual(
            response.status_code, 201, response.text
        )

        conversation_id = response.json()["conversation_id"]

        path = f"/api/v1/conversations/{conversation_id}"

        self.addCleanup(self.delete_conversation, path)

        return path

    def delete_conversation(self, path):
        response = self.client.delete(
            path,
            headers=self.headers,
        )

        self.assertEqual(
            response.status_code, 204, response.text
        )

    def send_message(self, results):
        """Exercise real conversation flow with controlled results."""

        path = self.create_conversation()

        search_response = SimpleNamespace(
            results=results,
        )

        with patch.object(
            main,
            "search",
            return_value=search_response,
        ) as mock_search, patch.object(
            main,
            "generate_answer",
            return_value=self.ANSWER,
        ) as mock_generation:

            response = self.client.post(
                f"{path}/messages",
                headers=self.headers,
                json={"content": self.QUESTION},
            )

        self.assertEqual(
            response.status_code, 201, response.text
        )

        self.assertEqual(response.json()["role"], "user")
        self.assertEqual(
            response.json()["content"], self.QUESTION
        )

        mock_search.assert_called_once()

        request = mock_search.call_args.kwargs["payload"]

        self.assertEqual(request.query, self.QUESTION)
        self.assertEqual(request.search_mode, "hybrid")
        self.assertEqual(request.top_k, 5)

        # Reload the actual persisted conversation.
        response = self.client.get(
            path,
            headers=self.headers,
        )

        self.assertEqual(
            response.status_code, 200, response.text
        )

        messages = response.json()["messages"]

        self.assertEqual(len(messages), 2)

        self.assertEqual(messages[0]["role"], "user")
        self.assertEqual(messages[0]["sequence"], 1)
        self.assertEqual(
            messages[0]["content"], self.QUESTION
        )

        self.assertEqual(messages[1]["role"], "assistant")
        self.assertEqual(messages[1]["sequence"], 2)

        return messages[1], mock_generation

    def assert_retained_results(
        self,
        message,
        mock_generation,
        expected_results,
    ):
        mock_generation.assert_called_once()

        arguments = mock_generation.call_args.kwargs

        self.assertEqual(
            arguments["question"], self.QUESTION
        )

        # Verify exact context content and contiguous source numbering.
        expected_context = "\n\n---\n\n".join(
            (
                f"[Source {index}]\n"
                f"Document: {result.title}\n"
                f"Content:\n{result.content}"
            )
            for index, result in enumerate(
                expected_results,
                start=1,
            )
        )

        self.assertEqual(
            arguments["context"],
            expected_context,
        )

        self.assertEqual(message["content"], self.ANSWER)

        citations = message["citations"]

        self.assertEqual(
            len(citations),
            len(expected_results),
        )

        # Verify exact citation ordering, identity and score.
        for citation, result in zip(
            citations,
            expected_results,
        ):
            self.assertEqual(
                citation["document_id"],
                result.document_id,
            )

            self.assertEqual(
                citation["chunk_id"],
                result.chunk_id,
            )

            self.assertEqual(
                citation["title"],
                result.title,
            )

            self.assertEqual(
                citation["permission_level"],
                result.permission_level,
            )

            self.assertAlmostEqual(
                citation["score"],
                result.score,
                places=5,
            )

            self.assertFalse(citation["unavailable"])

        expected_ids = {
            result.document_id
            for result in expected_results
        }

        # Explicitly reject every excluded document marker.
        for document_id, marker in self.markers.items():
            if document_id not in expected_ids:
                self.assertNotIn(
                    marker,
                    arguments["context"],
                )

    def assert_insufficient_evidence(
        self,
        message,
        mock_generation,
    ):
        mock_generation.assert_not_called()

        self.assertEqual(
            message["content"],
            main.INSUFFICIENT_EVIDENCE_MESSAGE,
        )

        self.assertEqual(message["citations"], [])

    def test_mixed_scores_preserve_context_and_citations(self):
        results = self.scored_results(
            [8.0, 1.5, -5.0, -5.0001, -10.0]
        )

        message, mock_generation = self.send_message(
            results
        )

        self.assert_retained_results(
            message,
            mock_generation,
            results[:3],
        )

    def test_non_finite_scores_are_excluded(self):
        results = self.scored_results(
            [
                float("inf"),
                4.0,
                float("nan"),
                -5.0,
                float("-inf"),
            ]
        )

        message, mock_generation = self.send_message(
            results
        )

        self.assert_retained_results(
            message,
            mock_generation,
            [results[1], results[3]],
        )

    def test_all_scores_below_threshold(self):
        results = self.scored_results(
            [-5.0001, -6.0, -7.0, -8.0, -10.0]
        )

        message, mock_generation = self.send_message(
            results
        )

        self.assert_insufficient_evidence(
            message,
            mock_generation,
        )

    def test_empty_retrieval_results(self):
        message, mock_generation = self.send_message([])

        self.assert_insufficient_evidence(
            message,
            mock_generation,
        )

    def test_all_scores_qualify(self):
        results = self.scored_results(
            [9.0, 5.0, 0.0, -2.0, -5.0]
        )

        message, mock_generation = self.send_message(
            results
        )

        self.assert_retained_results(
            message,
            mock_generation,
            results,
        )

    def test_search_only_preserves_low_scores(self):
        original_retrieve = main.retrieve

        scores = [8.0, 1.5, -5.0, -5.0001, -10.0]

        def retrieve_with_controlled_scores(*args, **kwargs):
            points = original_retrieve(*args, **kwargs)

            self.assertEqual(len(points), len(scores))

            for point, score in zip(points, scores):
                point.score = score

            return points

        with patch.object(
            main,
            "retrieve",
            side_effect=retrieve_with_controlled_scores,
        ) as mock_retrieve, patch.object(
            main,
            "generate_answer",
        ) as mock_generation:

            response = self.client.post(
                "/api/v1/search",
                headers=self.headers,
                json={
                    "query": self.QUESTION,
                    "search_mode": "hybrid",
                    "top_k": 5,
                },
            )

        self.assertEqual(
            response.status_code, 200, response.text
        )

        mock_retrieve.assert_called_once()
        mock_generation.assert_not_called()

        body = response.json()

        self.assertEqual(body["search_mode"], "hybrid")
        self.assertEqual(body["total"], 5)
        self.assertEqual(len(body["results"]), 5)

        for result, expected_score in zip(
            body["results"],
            scores,
        ):
            self.assertAlmostEqual(
                result["score"],
                expected_score,
                places=5,
            )


if __name__ == "__main__":
    unittest.main()
