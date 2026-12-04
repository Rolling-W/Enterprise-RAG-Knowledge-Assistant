
"""Regression tests for evaluation-only retrieval strategies."""

import unittest
from unittest.mock import patch

from backend import rag_service
from backend.services.document_service import (
    list_searchable_documents,
)

from scripts.evaluation.environment import (
    EvaluationEnvironment,
)
from scripts.evaluation.dataset_loader import (
    load_benchmark,
    index_dataset,
)
from scripts.evaluation.retrieval_adapter import (
    EvaluationIdentity,
    RetrievalAdapter,
)


class RetrievalAdapterTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.benchmark = load_benchmark()
        cls.config = cls.benchmark["configuration"]

        cls.environment = EvaluationEnvironment()
        cls.environment.__enter__()

        cls.addClassCleanup(
            cls.environment.__exit__,
            None,
            None,
            None,
        )

        cls.dataset = index_dataset(
            cls.environment,
            cls.benchmark,
        )

        cls.identity = EvaluationIdentity.from_config(
            cls.config["evaluation_role"]
        )

        cls.adapter = RetrievalAdapter(
            cls.environment,
            cls.identity,
            top_k=cls.config["top_k"],
            candidate_limit=cls.config["candidate_limit"],
        )

        cls.query = cls.benchmark["questions"][0]["query"]

        with cls.environment.session_factory() as db:
            cls.authorized_documents = (
                list_searchable_documents(
                    db,
                    clearance_level=3,
                    department_id="Executive",
                    is_admin=True,
                )
            )

    def search_kwargs(self, mode="hybrid"):
        return {
            "query": self.query,
            "top_k": self.config["top_k"],
            "mode": mode,
            "clearance_level": 3,
            "department_id": "Executive",
            "is_executive": True,
            "authorized_documents": (
                self.authorized_documents
            ),
        }

    @staticmethod
    def chunk_ids(points):
        return [
            point.payload["chunk_id"]
            for point in points
        ]

    def test_rrf_does_not_call_cross_encoder(self):
        with patch.object(
            rag_service,
            "_reranker_model",
            side_effect=AssertionError(
                "Cross-Encoder must not be called"
            ),
        ) as reranker:

            result = self.adapter.retrieve(
                self.query,
                "hybrid_rrf",
            )

            reranker.assert_not_called()

        self.assertTrue(result.ranked_chunk_ids)

    def test_reranked_strategy_calls_cross_encoder(self):
        with patch.object(
            rag_service,
            "_reranker_model",
            wraps=rag_service._reranker_model,
        ) as reranker:

            result = self.adapter.retrieve(
                self.query,
                "hybrid_reranked",
            )

            reranker.assert_called_once()

        self.assertTrue(result.ranked_chunk_ids)

    def test_default_hybrid_matches_explicit_true(self):
        kwargs = self.search_kwargs()

        default_results = rag_service.search(
            self.environment.store,
            **kwargs,
        )

        explicit_results = rag_service.search(
            self.environment.store,
            **kwargs,
            enable_rerank=True,
        )

        self.assertTrue(default_results)

        self.assertEqual(
            self.chunk_ids(default_results),
            self.chunk_ids(explicit_results),
        )

        for default, explicit in zip(
            default_results,
            explicit_results,
        ):
            self.assertAlmostEqual(
                default.score,
                explicit.score,
                places=5,
            )

    def test_keyword_unaffected_by_rerank_flag(self):
        kwargs = self.search_kwargs(mode="keyword")

        with patch.object(
            rag_service,
            "_reranker_model",
            side_effect=AssertionError(
                "Keyword must not call Cross-Encoder"
            ),
        ):
            enabled = rag_service.search(
                self.environment.store,
                **kwargs,
                enable_rerank=True,
            )

            disabled = rag_service.search(
                self.environment.store,
                **kwargs,
                enable_rerank=False,
            )

        self.assertTrue(enabled)

        self.assertEqual(
            self.chunk_ids(enabled),
            self.chunk_ids(disabled),
        )

    def test_semantic_unaffected_by_rerank_flag(self):
        kwargs = self.search_kwargs(mode="semantic")

        with patch.object(
            rag_service,
            "_reranker_model",
            side_effect=AssertionError(
                "Semantic must not call Cross-Encoder"
            ),
        ):
            enabled = rag_service.search(
                self.environment.store,
                **kwargs,
                enable_rerank=True,
            )

            disabled = rag_service.search(
                self.environment.store,
                **kwargs,
                enable_rerank=False,
            )

        self.assertTrue(enabled)

        self.assertEqual(
            self.chunk_ids(enabled),
            self.chunk_ids(disabled),
        )

    def test_missing_authorization_is_rejected(self):
        kwargs = self.search_kwargs()
        kwargs["authorized_documents"] = None

        with self.assertRaises(ValueError):
            rag_service.search(
                self.environment.store,
                **kwargs,
                enable_rerank=False,
            )

    def test_empty_authorization_returns_no_results(self):
        for mode in ("keyword", "semantic", "hybrid"):
            for enabled in (True, False):
                with self.subTest(
                    mode=mode,
                    enable_rerank=enabled,
                ):
                    kwargs = self.search_kwargs(mode)
                    kwargs["authorized_documents"] = {}

                    results = rag_service.search(
                        self.environment.store,
                        **kwargs,
                        enable_rerank=enabled,
                    )

                    self.assertEqual(results, [])

    def test_all_strategies_respect_authorized_documents(self):
        allowed_id = (
            self.dataset.documents["benefits"].document_id
        )

        expected_ids = {
            chunk["chunk_id"]
            for chunk in (
                self.dataset.documents["benefits"].chunks
            )
        }

        restricted_authorization = {
            allowed_id: self.authorized_documents[allowed_id]
        }

        with patch(
            "scripts.evaluation.retrieval_adapter."
            "list_searchable_documents",
            return_value=restricted_authorization,
        ):
            for strategy in self.config["strategies"]:
                with self.subTest(strategy=strategy):
                    result = self.adapter.retrieve(
                        "employee benefits",
                        strategy,
                    )

                    self.assertEqual(
                        result.authorized_document_count,
                        1,
                    )

                    self.assertTrue(
                        result.ranked_chunk_ids
                    )

                    self.assertTrue(
                        set(result.ranked_chunk_ids)
                        <= expected_ids
                    )

    def test_adapter_preserves_ranked_scores(self):
        expected = rag_service.search(
            self.environment.store,
            **self.search_kwargs(),
        )

        result = self.adapter.retrieve(
            self.query,
            "hybrid_reranked",
        )

        self.assertTrue(result.ranked_chunk_ids)

        self.assertEqual(
            result.ranked_chunk_ids,
            self.chunk_ids(expected),
        )

        self.assertEqual(
            len(result.ranked_scores),
            len(result.ranked_chunk_ids),
        )

        for actual_score, point in zip(
            result.ranked_scores,
            expected,
        ):
            self.assertAlmostEqual(
                actual_score,
                float(point.score),
                places=5,
            )

        self.assertEqual(
            result.ranked_scores,
            sorted(
                result.ranked_scores,
                reverse=True,
            ),
        )


if __name__ == "__main__":
    unittest.main()
