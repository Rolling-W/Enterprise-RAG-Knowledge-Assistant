
"""Analyze relevance thresholds for conversational RAG.

This experiment reuses production retrieval without modifying
search behavior or the official retrieval benchmark artifacts.
"""

from statistics import mean

from scripts.evaluation.environment import (
    EvaluationEnvironment,
)
from scripts.evaluation.dataset_loader import (
    load_benchmark,
    index_dataset,
)
from scripts.evaluation.evidence_mapper import (
    map_benchmark,
    validate_mapping,
)
from scripts.evaluation.retrieval_adapter import (
    EvaluationIdentity,
    RetrievalAdapter,
)
from scripts.evaluation.metrics import (
    evaluate_question,
    reciprocal_rank_at_k,
)


TOP_K = 5

THRESHOLDS = [
    None,
    -10.0,
    -8.0,
    -6.0,
    -5.0,
    -4.0,
    -3.0,
    -2.0,
    -1.0,
    0.0,
    1.0,
    2.0,
    3.0,
    4.0,
    5.0,
    6.0,
]


def retain_chunks(result, threshold):
    """Preserve ranking while removing low-score chunks."""

    if len(result.ranked_chunk_ids) != len(
        result.ranked_scores
    ):
        raise RuntimeError(
            "Chunk identifiers and scores are misaligned"
        )

    return [
        chunk_id
        for chunk_id, score in zip(
            result.ranked_chunk_ids,
            result.ranked_scores,
        )
        if threshold is None or score >= threshold
    ]


def evaluate_threshold(records, threshold):
    """Evaluate a threshold using previously retrieved scores."""

    metrics = []
    reciprocal_ranks = []
    evidence_loss_ids = []
    recall_loss_ids = []
    zero_result_ids = []

    retained_count = 0
    baseline_count = 0
    labeled_hits = 0

    for question, result in records:
        baseline_ids = result.ranked_chunk_ids

        retained_ids = retain_chunks(
            result,
            threshold,
        )

        baseline = evaluate_question(
            question,
            baseline_ids,
            result.retrieval_latency_ms,
            identifier_type="chunk_id",
        )

        current = evaluate_question(
            question,
            retained_ids,
            result.retrieval_latency_ms,
            identifier_type="chunk_id",
        )

        metrics.append(current)

        reciprocal_ranks.append(
            reciprocal_rank_at_k(
                retained_ids,
                question.relevant_chunk_ids,
                k=TOP_K,
            )
        )

        baseline_count += len(baseline_ids)
        retained_count += len(retained_ids)

        labeled_hits += len(
            set(retained_ids)
            & question.relevant_chunk_ids
        )

        if (
            current.evidence_recall_at_5
            < baseline.evidence_recall_at_5
        ):
            evidence_loss_ids.append(
                question.question_id
            )

        if current.recall_at_5 < baseline.recall_at_5:
            recall_loss_ids.append(
                question.question_id
            )

        if not retained_ids:
            zero_result_ids.append(
                question.question_id
            )

    return {
        "threshold": threshold,
        "recall_at_5": mean(
            item.recall_at_5
            for item in metrics
        ),
        "mrr_at_5": mean(reciprocal_ranks),
        "evidence_recall_at_5": mean(
            item.evidence_recall_at_5
            for item in metrics
        ),
        "complete_evidence_at_5": mean(
            item.complete_evidence_at_5
            for item in metrics
        ),
        "average_retained": (
            retained_count / len(records)
        ),
        "context_reduction": (
            1 - retained_count / baseline_count
            if baseline_count else 0.0
        ),
        "labeled_precision": (
            labeled_hits / retained_count
            if retained_count else None
        ),
        "zero_result_count": len(zero_result_ids),
        "evidence_loss_ids": evidence_loss_ids,
        "recall_loss_ids": recall_loss_ids,
        "zero_result_ids": zero_result_ids,
    }


def print_score_distribution(records):
    """Print labeled and unlabeled candidate scores."""

    labeled_scores = []
    unlabeled_scores = []

    print("\n===== PER-QUESTION SCORES =====")

    for question, result in records:
        entries = []

        for chunk_id, score in zip(
            result.ranked_chunk_ids,
            result.ranked_scores,
        ):
            relevant = (
                chunk_id in question.relevant_chunk_ids
            )

            if relevant:
                labeled_scores.append(score)
            else:
                unlabeled_scores.append(score)

            marker = "R" if relevant else "U"

            entries.append(
                f"{score:+.4f}({marker})"
            )

        print(
            f"{question.question_id:5s} | "
            + "  ".join(entries)
        )

    print("\nR = labeled relevant")
    print("U = unlabeled; not necessarily irrelevant")

    print("\n===== SCORE DISTRIBUTION =====")

    for label, scores in (
        ("Labeled relevant", labeled_scores),
        ("Unlabeled", unlabeled_scores),
    ):
        if not scores:
            print(f"{label}: no results")
            continue

        print(
            f"{label:18s} | "
            f"count={len(scores):3d} | "
            f"min={min(scores):+.4f} | "
            f"mean={mean(scores):+.4f} | "
            f"max={max(scores):+.4f}"
        )


def print_threshold_results(results):
    """Print threshold comparison and affected questions."""

    print("\n===== THRESHOLD COMPARISON =====")

    print(
        f"{'Threshold':>10} "
        f"{'Recall@5':>9} "
        f"{'MRR@5':>8} "
        f"{'Evidence':>9} "
        f"{'Complete':>9} "
        f"{'Avg kept':>9} "
        f"{'Reduction':>10} "
        f"{'L.Prec.':>8} "
        f"{'Empty':>6}"
    )

    for item in results:
        threshold = item["threshold"]

        label = (
            "Baseline"
            if threshold is None
            else f"{threshold:+.1f}"
        )

        precision = item["labeled_precision"]

        precision_text = (
            f"{precision:.4f}"
            if precision is not None
            else "N/A"
        )

        print(
            f"{label:>10} "
            f"{item['recall_at_5']:9.4f} "
            f"{item['mrr_at_5']:8.4f} "
            f"{item['evidence_recall_at_5']:9.4f} "
            f"{item['complete_evidence_at_5']:9.4f} "
            f"{item['average_retained']:9.2f} "
            f"{item['context_reduction']:10.2%} "
            f"{precision_text:>8} "
            f"{item['zero_result_count']:6d}"
        )

    print("\n===== QUESTION-LEVEL IMPACT =====")

    for item in results:
        if item["threshold"] is None:
            continue

        print(
            f"\nThreshold {item['threshold']:+.1f}"
        )

        print(
            "  Evidence loss:",
            item["evidence_loss_ids"] or "None",
        )

        print(
            "  Chunk recall loss:",
            item["recall_loss_ids"] or "None",
        )

        print(
            "  Zero results:",
            item["zero_result_ids"] or "None",
        )

    print("\n===== LOSSLESS CANDIDATE THRESHOLDS =====")

    candidates = [
        item
        for item in results
        if item["threshold"] is not None
        and not item["evidence_loss_ids"]
        and not item["recall_loss_ids"]
        and not item["zero_result_ids"]
    ]

    if not candidates:
        print("No lossless threshold in tested grid.")
        return

    for item in candidates:
        print(
            f"Threshold {item['threshold']:+.1f} | "
            f"reduction={item['context_reduction']:.2%}"
        )

    best = max(
        candidates,
        key=lambda item: (
            item["context_reduction"],
            -item["threshold"],
        ),
    )

    print(
        "\nBest calibration candidate:",
        best["threshold"],
    )

    print(
        "This is not an approved production threshold."
    )


def main():
    benchmark = load_benchmark()
    config = benchmark["configuration"]

    with EvaluationEnvironment() as environment:
        dataset = index_dataset(
            environment,
            benchmark,
        )

        mapped = map_benchmark(dataset)
        validate_mapping(mapped)

        identity = EvaluationIdentity.from_config(
            config["evaluation_role"]
        )

        adapter = RetrievalAdapter(
            environment,
            identity,
            top_k=TOP_K,
            candidate_limit=config["candidate_limit"],
        )

        records = []

        print("\n===== CALIBRATION CONFIGURATION =====")
        print("Documents:", len(dataset.documents))
        print("Chunks:", dataset.total_chunks)
        print("Questions:", len(mapped.questions))
        print("Evidence labels:", mapped.total_evidence)
        print("Top K:", TOP_K)
        print("Strategy: hybrid_reranked")

        for question in mapped.questions.values():
            result = adapter.retrieve(
                question.query,
                "hybrid_reranked",
            )

            records.append((question, result))

        print_score_distribution(records)

        results = [
            evaluate_threshold(records, threshold)
            for threshold in THRESHOLDS
        ]

        print_threshold_results(results)

    print("\n===== ANALYSIS COMPLETED =====")


if __name__ == "__main__":
    main()
