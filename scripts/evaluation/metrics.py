
"""Retrieval quality and latency metrics for benchmark evaluation.

All metrics are calculated independently of the retrieval pipeline.
Both chunk-level relevance and evidence-level coverage are supported.
"""

from dataclasses import dataclass
from math import ceil, floor, isfinite
from statistics import mean
from typing import Literal, Sequence

from scripts.evaluation.evidence_mapper import QuestionMapping


IdentifierType = Literal["chunk_id", "point_id"]


@dataclass(frozen=True)
class QuestionMetrics:
    """Evaluation metrics for a single retrieval query."""

    question_id: str
    category: str

    recall_at_5: float
    reciprocal_rank_at_10: float
    evidence_recall_at_5: float
    hit_at_5: float
    complete_evidence_at_5: float

    relevant_chunk_count: int
    retrieved_chunk_count: int
    relevant_hits_at_5: int

    total_evidence_count: int
    covered_evidence_count_at_5: int

    first_relevant_rank: int | None
    latency_ms: float


@dataclass(frozen=True)
class AggregateMetrics:
    """Aggregated metrics across multiple benchmark questions."""

    question_count: int

    recall_at_5: float
    mrr_at_10: float
    evidence_recall_at_5: float
    hit_rate_at_5: float
    complete_evidence_rate_at_5: float

    mean_latency_ms: float
    p50_latency_ms: float
    p95_latency_ms: float


def validate_k(k: int) -> None:
    """Ensure the ranking cutoff is valid."""

    if k <= 0:
        raise ValueError("k must be greater than zero")


def validate_ranked_ids(
    ranked_ids: Sequence[str],
) -> None:
    """Reject malformed or duplicated retrieval identifiers."""

    if any(
        not isinstance(item, str) or not item.strip()
        for item in ranked_ids
    ):
        raise ValueError(
            "Retrieved identifiers must be non-empty strings"
        )

    if len(ranked_ids) != len(set(ranked_ids)):
        raise ValueError(
            "Duplicate identifiers in retrieval results"
        )


def recall_at_k(
    ranked_ids: Sequence[str],
    relevant_ids: set[str],
    k: int,
) -> float:
    """Calculate chunk-level Recall@K."""

    validate_k(k)

    if not relevant_ids:
        raise ValueError("Relevant IDs must not be empty")

    retrieved = set(ranked_ids[:k])

    return len(
        retrieved & relevant_ids
    ) / len(relevant_ids)


def first_relevant_rank(
    ranked_ids: Sequence[str],
    relevant_ids: set[str],
) -> int | None:
    """Return the one-based rank of the first relevant result."""

    for rank, item_id in enumerate(ranked_ids, start=1):
        if item_id in relevant_ids:
            return rank

    return None


def reciprocal_rank_at_k(
    ranked_ids: Sequence[str],
    relevant_ids: set[str],
    k: int,
) -> float:
    """Calculate Reciprocal Rank@K for one question."""

    validate_k(k)

    if not relevant_ids:
        raise ValueError("Relevant IDs must not be empty")

    rank = first_relevant_rank(
        ranked_ids[:k],
        relevant_ids,
    )

    return 1.0 / rank if rank is not None else 0.0


def covered_evidence_count_at_k(
    ranked_ids: Sequence[str],
    evidence_groups: Sequence[set[str]],
    k: int,
) -> int:
    """Count evidence labels covered by at least one result."""

    validate_k(k)

    if not evidence_groups:
        raise ValueError("Evidence groups must not be empty")

    if any(not group for group in evidence_groups):
        raise ValueError(
            "Every evidence group must contain relevant IDs"
        )

    retrieved = set(ranked_ids[:k])

    return sum(
        bool(retrieved & group)
        for group in evidence_groups
    )


def evidence_recall_at_k(
    ranked_ids: Sequence[str],
    evidence_groups: Sequence[set[str]],
    k: int,
) -> float:
    """Calculate evidence-level Recall@K."""

    covered = covered_evidence_count_at_k(
        ranked_ids,
        evidence_groups,
        k,
    )

    return covered / len(evidence_groups)


def evaluate_question(
    question: QuestionMapping,
    ranked_ids: Sequence[str],
    latency_ms: float,
    *,
    identifier_type: IdentifierType,
) -> QuestionMetrics:
    """Evaluate ranked retrieval results against ground truth."""

    if not question.is_fully_mapped:
        raise ValueError(
            f"Incomplete ground truth: {question.question_id}"
        )

    validate_ranked_ids(ranked_ids)

    if not isfinite(latency_ms) or latency_ms < 0:
        raise ValueError(
            "Latency must be finite and non-negative"
        )

    if identifier_type == "chunk_id":
        relevant_ids = question.relevant_chunk_ids

        evidence_groups = [
            evidence.relevant_chunk_ids
            for evidence in question.evidence_mappings
        ]

    elif identifier_type == "point_id":
        relevant_ids = question.relevant_point_ids

        evidence_groups = [
            evidence.relevant_point_ids
            for evidence in question.evidence_mappings
        ]

    else:
        raise ValueError(
            f"Unsupported identifier type: {identifier_type}"
        )

    relevant_hits = len(
        set(ranked_ids[:5]) & relevant_ids
    )

    covered_evidence = covered_evidence_count_at_k(
        ranked_ids,
        evidence_groups,
        k=5,
    )

    total_evidence = len(evidence_groups)

    return QuestionMetrics(
        question_id=question.question_id,
        category=question.category,

        recall_at_5=recall_at_k(
            ranked_ids,
            relevant_ids,
            k=5,
        ),

        reciprocal_rank_at_10=reciprocal_rank_at_k(
            ranked_ids,
            relevant_ids,
            k=10,
        ),

        evidence_recall_at_5=(
            covered_evidence / total_evidence
        ),

        hit_at_5=float(relevant_hits > 0),

        complete_evidence_at_5=float(
            covered_evidence == total_evidence
        ),

        relevant_chunk_count=len(relevant_ids),
        retrieved_chunk_count=len(ranked_ids),
        relevant_hits_at_5=relevant_hits,

        total_evidence_count=total_evidence,
        covered_evidence_count_at_5=covered_evidence,

        first_relevant_rank=first_relevant_rank(
            ranked_ids,
            relevant_ids,
        ),

        latency_ms=latency_ms,
    )


def percentile(
    values: Sequence[float],
    p: float,
) -> float:
    """Calculate a percentile using linear interpolation."""

    if not values:
        raise ValueError("Values must not be empty")

    if not 0 <= p <= 100:
        raise ValueError(
            "Percentile must be between 0 and 100"
        )

    if any(not isfinite(value) for value in values):
        raise ValueError("Values must be finite")

    ordered = sorted(values)

    position = (len(ordered) - 1) * p / 100

    lower = floor(position)
    upper = ceil(position)

    if lower == upper:
        return float(ordered[lower])

    fraction = position - lower

    return (
        ordered[lower]
        + fraction * (
            ordered[upper] - ordered[lower]
        )
    )


def aggregate_metrics(
    results: Sequence[QuestionMetrics],
) -> AggregateMetrics:
    """Calculate macro-averaged quality and latency metrics."""

    if not results:
        raise ValueError(
            "Cannot aggregate empty evaluation results"
        )

    question_ids = [
        result.question_id
        for result in results
    ]

    if len(question_ids) != len(set(question_ids)):
        raise ValueError(
            "Duplicate questions in evaluation results"
        )

    latencies = [
        result.latency_ms
        for result in results
    ]

    return AggregateMetrics(
        question_count=len(results),

        recall_at_5=mean(
            result.recall_at_5
            for result in results
        ),

        mrr_at_10=mean(
            result.reciprocal_rank_at_10
            for result in results
        ),

        evidence_recall_at_5=mean(
            result.evidence_recall_at_5
            for result in results
        ),

        hit_rate_at_5=mean(
            result.hit_at_5
            for result in results
        ),

        complete_evidence_rate_at_5=mean(
            result.complete_evidence_at_5
            for result in results
        ),

        mean_latency_ms=mean(latencies),

        p50_latency_ms=percentile(
            latencies,
            50,
        ),

        p95_latency_ms=percentile(
            latencies,
            95,
        ),
    )


def aggregate_by_category(
    results: Sequence[QuestionMetrics],
) -> dict[str, AggregateMetrics]:
    """Calculate separate metrics for each question category."""

    grouped: dict[str, list[QuestionMetrics]] = {}

    for result in results:
        grouped.setdefault(
            result.category,
            [],
        ).append(result)

    return {
        category: aggregate_metrics(items)
        for category, items in sorted(grouped.items())
    }
