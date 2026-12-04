
"""Unit tests for retrieval evaluation metrics.

Uses synthetic ground truth without loading models,
indexing documents, or calling retrieval APIs.
"""

import unittest

from scripts.evaluation.evidence_mapper import (
    ChunkMatch,
    EvidenceMapping,
    QuestionMapping,
)

from scripts.evaluation.metrics import (
    aggregate_by_category,
    aggregate_metrics,
    evaluate_question,
    evidence_recall_at_k,
    percentile,
    recall_at_k,
    reciprocal_rank_at_k,
)


def make_question(
    question_id,
    category,
    evidence_groups,
):
    """Create synthetic question-to-evidence mappings."""

    evidence_mappings = []

    for index, group in enumerate(
        evidence_groups,
        start=1,
    ):
        chunks = [
            ChunkMatch(
                chunk_id=chunk_id,
                point_id=f"point-{chunk_id}",
                document_id="test-document",
                page=None,
            )
            for chunk_id in group
        ]

        evidence_mappings.append(
            EvidenceMapping(
                evidence_id=f"{question_id}-E{index}",
                benchmark_document_id="test-document",
                expected_text=f"Evidence {index}",
                expected_page=None,
                matched_chunks=chunks,
            )
        )

    return QuestionMapping(
        question_id=question_id,
        query="Synthetic benchmark question",
        category=category,
        evidence_mappings=evidence_mappings,
    )


class TestRetrievalMetrics(unittest.TestCase):

    def test_perfect_retrieval(self):
        question = make_question(
            "Q01",
            "direct_fact",
            [{"a"}],
        )

        result = evaluate_question(
            question,
            ["a", "x", "y"],
            latency_ms=10.0,
            identifier_type="chunk_id",
        )

        self.assertEqual(result.recall_at_5, 1.0)
        self.assertEqual(result.reciprocal_rank_at_10, 1.0)
        self.assertEqual(result.evidence_recall_at_5, 1.0)
        self.assertEqual(result.hit_at_5, 1.0)
        self.assertEqual(result.complete_evidence_at_5, 1.0)
        self.assertEqual(result.first_relevant_rank, 1)

    def test_no_relevant_results(self):
        question = make_question(
            "Q02",
            "direct_fact",
            [{"a"}],
        )

        result = evaluate_question(
            question,
            ["x", "y", "z"],
            latency_ms=20.0,
            identifier_type="chunk_id",
        )

        self.assertEqual(result.recall_at_5, 0.0)
        self.assertEqual(result.reciprocal_rank_at_10, 0.0)
        self.assertEqual(result.evidence_recall_at_5, 0.0)
        self.assertEqual(result.hit_at_5, 0.0)
        self.assertEqual(result.complete_evidence_at_5, 0.0)
        self.assertIsNone(result.first_relevant_rank)

    def test_empty_retrieval_results(self):
        question = make_question(
            "Q03",
            "direct_fact",
            [{"a"}],
        )

        result = evaluate_question(
            question,
            [],
            latency_ms=5.0,
            identifier_type="chunk_id",
        )

        self.assertEqual(result.recall_at_5, 0.0)
        self.assertEqual(result.reciprocal_rank_at_10, 0.0)
        self.assertEqual(result.evidence_recall_at_5, 0.0)
        self.assertEqual(result.retrieved_chunk_count, 0)

    def test_relevant_result_at_rank_three(self):
        self.assertAlmostEqual(
            reciprocal_rank_at_k(
                ["x", "y", "a"],
                {"a"},
                k=10,
            ),
            1 / 3,
        )

    def test_relevant_result_outside_top_five(self):
        ranked = ["x1", "x2", "x3", "x4", "x5", "a"]

        self.assertEqual(
            recall_at_k(ranked, {"a"}, k=5),
            0.0,
        )

        self.assertAlmostEqual(
            reciprocal_rank_at_k(ranked, {"a"}, k=10),
            1 / 6,
        )

    def test_relevant_result_outside_top_ten(self):
        ranked = [
            f"x{i}" for i in range(10)
        ] + ["a"]

        self.assertEqual(
            reciprocal_rank_at_k(ranked, {"a"}, k=10),
            0.0,
        )

    def test_one_evidence_multiple_chunks(self):
        # H04-style ground truth.
        question = make_question(
            "Q04",
            "direct_fact",
            [{"a", "b"}],
        )

        result = evaluate_question(
            question,
            ["x", "a"],
            latency_ms=15.0,
            identifier_type="chunk_id",
        )

        self.assertEqual(result.recall_at_5, 0.5)
        self.assertEqual(result.evidence_recall_at_5, 1.0)
        self.assertEqual(result.complete_evidence_at_5, 1.0)

    def test_multiple_evidence_one_chunk(self):
        # C02-style ground truth.
        question = make_question(
            "Q05",
            "multi_evidence",
            [{"a"}, {"a"}, {"a"}, {"a"}],
        )

        result = evaluate_question(
            question,
            ["a"],
            latency_ms=15.0,
            identifier_type="chunk_id",
        )

        self.assertEqual(result.relevant_chunk_count, 1)
        self.assertEqual(result.total_evidence_count, 4)
        self.assertEqual(
            result.covered_evidence_count_at_5,
            4,
        )
        self.assertEqual(result.evidence_recall_at_5, 1.0)

    def test_partial_multi_evidence_retrieval(self):
        # T03/P05/IT05-style ground truth.
        question = make_question(
            "Q06",
            "multi_evidence",
            [{"a"}, {"b"}],
        )

        result = evaluate_question(
            question,
            ["a", "x"],
            latency_ms=15.0,
            identifier_type="chunk_id",
        )

        self.assertEqual(result.recall_at_5, 0.5)
        self.assertEqual(result.evidence_recall_at_5, 0.5)
        self.assertEqual(result.hit_at_5, 1.0)
        self.assertEqual(result.complete_evidence_at_5, 0.0)

    def test_point_id_evaluation(self):
        question = make_question(
            "Q07",
            "direct_fact",
            [{"a"}],
        )

        result = evaluate_question(
            question,
            ["point-a"],
            latency_ms=10.0,
            identifier_type="point_id",
        )

        self.assertEqual(result.recall_at_5, 1.0)

    def test_duplicate_retrieval_ids_rejected(self):
        question = make_question(
            "Q08",
            "direct_fact",
            [{"a"}],
        )

        with self.assertRaises(ValueError):
            evaluate_question(
                question,
                ["a", "a"],
                latency_ms=10.0,
                identifier_type="chunk_id",
            )

    def test_empty_ground_truth_rejected(self):
        with self.assertRaises(ValueError):
            recall_at_k(["a"], set(), k=5)

        with self.assertRaises(ValueError):
            evidence_recall_at_k(
                ["a"],
                [set()],
                k=5,
            )

    def test_invalid_cutoff_rejected(self):
        with self.assertRaises(ValueError):
            recall_at_k(["a"], {"a"}, k=0)

    def test_invalid_latency_rejected(self):
        question = make_question(
            "Q09",
            "direct_fact",
            [{"a"}],
        )

        for latency in (-1, float("nan"), float("inf")):
            with self.subTest(latency=latency):
                with self.assertRaises(ValueError):
                    evaluate_question(
                        question,
                        ["a"],
                        latency_ms=latency,
                        identifier_type="chunk_id",
                    )

    def test_percentile_calculation(self):
        values = [10, 20, 30, 40, 50]

        self.assertAlmostEqual(
            percentile(values, 50),
            30.0,
        )

        self.assertAlmostEqual(
            percentile(values, 95),
            48.0,
        )

        self.assertEqual(
            percentile([10], 95),
            10.0,
        )

    def test_aggregate_metrics(self):
        q1 = make_question(
            "A01",
            "direct_fact",
            [{"a"}],
        )

        q2 = make_question(
            "A02",
            "multi_evidence",
            [{"b"}, {"c"}],
        )

        results = [
            evaluate_question(
                q1,
                ["a"],
                latency_ms=10.0,
                identifier_type="chunk_id",
            ),
            evaluate_question(
                q2,
                ["x", "b"],
                latency_ms=30.0,
                identifier_type="chunk_id",
            ),
        ]

        summary = aggregate_metrics(results)

        self.assertEqual(summary.question_count, 2)
        self.assertAlmostEqual(summary.recall_at_5, 0.75)
        self.assertAlmostEqual(summary.mrr_at_10, 0.75)
        self.assertAlmostEqual(
            summary.evidence_recall_at_5,
            0.75,
        )
        self.assertEqual(summary.hit_rate_at_5, 1.0)
        self.assertEqual(
            summary.complete_evidence_rate_at_5,
            0.5,
        )
        self.assertEqual(summary.mean_latency_ms, 20.0)
        self.assertEqual(summary.p50_latency_ms, 20.0)
        self.assertAlmostEqual(summary.p95_latency_ms, 29.0)

        categories = aggregate_by_category(results)

        self.assertEqual(len(categories), 2)
        self.assertEqual(
            categories["direct_fact"].recall_at_5,
            1.0,
        )
        self.assertEqual(
            categories["multi_evidence"].recall_at_5,
            0.5,
        )

    def test_empty_aggregation_rejected(self):
        with self.assertRaises(ValueError):
            aggregate_metrics([])

    def test_duplicate_questions_rejected(self):
        question = make_question(
            "Q10",
            "direct_fact",
            [{"a"}],
        )

        result = evaluate_question(
            question,
            ["a"],
            latency_ms=10.0,
            identifier_type="chunk_id",
        )

        with self.assertRaises(ValueError):
            aggregate_metrics([result, result])


if __name__ == "__main__":
    unittest.main(verbosity=2)
