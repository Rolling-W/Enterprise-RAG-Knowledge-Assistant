
"""Run the enterprise RAG retrieval evaluation benchmark."""

import argparse
import json
import platform

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from time import perf_counter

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
    aggregate_metrics,
    aggregate_by_category,
    percentile,
)


WARMUP_QUERY = (
    "What are the company's internal policies?"
)

WARMUP_RUNS = 3

RESULTS_DIR = (
    Path(__file__).resolve().parent / "results"
)


def validate_configuration(config):
    expected_strategies = {
        "keyword",
        "semantic",
        "hybrid_rrf",
        "hybrid_reranked",
    }

    strategies = config["strategies"]

    if (
        len(strategies) != 4
        or set(strategies) != expected_strategies
    ):
        raise ValueError(
            "Expected exactly four retrieval strategies"
        )

    if config["recall_k"] != 5:
        raise ValueError(
            "Metrics implementation requires recall_k=5"
        )

    if config["mrr_k"] != 10:
        raise ValueError(
            "Metrics implementation requires mrr_k=10"
        )

    if config["top_k"] < config["mrr_k"]:
        raise ValueError(
            "top_k must cover the MRR cutoff"
        )

    if config["latency_runs"] <= 0:
        raise ValueError(
            "latency_runs must be greater than zero"
        )


def rotate_strategies(strategies, offset):
    offset %= len(strategies)

    return (
        strategies[offset:]
        + strategies[:offset]
    )


def warm_up(adapter, strategies):
    print("\n===== WARM-UP =====")

    warmup_results = {
        strategy: []
        for strategy in strategies
    }

    for run_index in range(WARMUP_RUNS):
        order = rotate_strategies(
            strategies,
            run_index,
        )

        for strategy in order:
            result = adapter.retrieve(
                WARMUP_QUERY,
                strategy,
            )

            latency = result.retrieval_latency_ms

            warmup_results[strategy].append(
                latency
            )

            print(
                f"  Run {run_index + 1}"
                f" | {strategy}"
                f" | {latency:.3f} ms"
            )

    print("Warm-up completed.")

    return warmup_results


def summarize_latency(samples):
    if not samples:
        raise ValueError(
            "No latency samples available"
        )

    return {
        "sample_count": len(samples),
        "mean_latency_ms": mean(samples),
        "p50_latency_ms": percentile(samples, 50),
        "p95_latency_ms": percentile(samples, 95),
        "min_latency_ms": min(samples),
        "max_latency_ms": max(samples),
    }


def run_evaluation(
    adapter,
    questions,
    mapped,
    config,
    known_chunk_ids,
    expected_document_count,
):
    strategies = config["strategies"]
    latency_runs = config["latency_runs"]

    question_metrics = {
        strategy: []
        for strategy in strategies
    }

    raw_results = {
        strategy: []
        for strategy in strategies
    }

    print("\n===== BENCHMARK EXECUTION =====")

    for question_index, question in enumerate(
        questions
    ):
        question_id = question["id"]
        query = question["query"]

        ground_truth = mapped.questions[
            question_id
        ]

        print(
            f"\n[{question_index + 1}"
            f"/{len(questions)}] "
            f"{question_id}: {query}"
        )

        samples = {
            strategy: []
            for strategy in strategies
        }

        for run_index in range(latency_runs):
            order = rotate_strategies(
                strategies,
                question_index + run_index,
            )

            for strategy in order:
                result = adapter.retrieve(
                    query,
                    strategy,
                )

                if (
                    result.authorized_document_count
                    != expected_document_count
                ):
                    raise RuntimeError(
                        "Unexpected authorization scope: "
                        f"{question_id}/{strategy}"
                    )

                unknown_ids = (
                    set(result.ranked_chunk_ids)
                    - known_chunk_ids
                )

                if unknown_ids:
                    raise RuntimeError(
                        f"Unknown chunk IDs: {unknown_ids}"
                    )

                samples[strategy].append({
                    "run": run_index + 1,
                    "ranked_chunk_ids": (
                        result.ranked_chunk_ids
                    ),
                    "retrieval_latency_ms": (
                        result.retrieval_latency_ms
                    ),
                    "authorization_latency_ms": (
                        result.authorization_latency_ms
                    ),
                    "authorized_document_count": (
                        result.authorized_document_count
                    ),
                })

        for strategy in strategies:
            strategy_samples = samples[strategy]

            first_ranking = (
                strategy_samples[0]["ranked_chunk_ids"]
            )

            latencies = [
                sample["retrieval_latency_ms"]
                for sample in strategy_samples
            ]

            ranking_stable = all(
                sample["ranked_chunk_ids"]
                == first_ranking
                for sample in strategy_samples
            )

            metrics = evaluate_question(
                ground_truth,
                first_ranking,
                mean(latencies),
                identifier_type="chunk_id",
            )

            question_metrics[strategy].append(
                metrics
            )

            raw_results[strategy].append({
                "question_id": question_id,
                "category": question["category"],
                "query": query,
                "relevant_chunk_ids": sorted(
                    ground_truth.relevant_chunk_ids
                ),
                "evidence_groups": [
                    {
                        "evidence_id": evidence.evidence_id,
                        "relevant_chunk_ids": sorted(
                            evidence.relevant_chunk_ids
                        ),
                    }
                    for evidence in (
                        ground_truth.evidence_mappings
                    )
                ],
                "ranking_stable": ranking_stable,
                "metrics": asdict(metrics),
                "samples": strategy_samples,
            })

            print(
                f"  {strategy:<17}"
                f" Recall@5={metrics.recall_at_5:.3f}"
                f" RR@10="
                f"{metrics.reciprocal_rank_at_10:.3f}"
                f" Evidence@5="
                f"{metrics.evidence_recall_at_5:.3f}"
                f" Mean={mean(latencies):.2f} ms"
                f" Stable={ranking_stable}"
            )

    return question_metrics, raw_results


def collect_samples(
    records,
    field="retrieval_latency_ms",
):
    return [
        sample[field]
        for record in records
        for sample in record["samples"]
    ]


def build_summary(
    question_metrics,
    raw_results,
    strategies,
):
    overall = {}
    by_category = {}

    for strategy in strategies:
        metrics = question_metrics[strategy]
        records = raw_results[strategy]

        aggregate = asdict(
            aggregate_metrics(metrics)
        )

        latency_summary = summarize_latency(
            collect_samples(records)
        )

        # Replace per-question latency aggregates
        # with statistics over all raw latency samples.
        aggregate.update(latency_summary)

        aggregate["authorization_latency"] = (
            summarize_latency(
                collect_samples(
                    records,
                    "authorization_latency_ms",
                )
            )
        )

        aggregate["stable_question_count"] = sum(
            record["ranking_stable"]
            for record in records
        )

        aggregate["unstable_question_count"] = sum(
            not record["ranking_stable"]
            for record in records
        )

        aggregate["ranking_stability_rate"] = (
            aggregate["stable_question_count"]
            / len(records)
        )

        overall[strategy] = aggregate

        category_metrics = aggregate_by_category(
            metrics
        )

        by_category[strategy] = {}

        for category, values in (
            category_metrics.items()
        ):
            category_records = [
                record
                for record in records
                if record["category"] == category
            ]

            category_summary = asdict(values)

            category_summary.update(
                summarize_latency(
                    collect_samples(
                        category_records
                    )
                )
            )

            by_category[strategy][category] = (
                category_summary
            )

    return overall, by_category


def validate_results(
    overall,
    raw_results,
    questions,
    config,
):
    expected_question_count = len(questions)

    expected_samples = (
        expected_question_count
        * config["latency_runs"]
    )

    expected_question_ids = {
        question["id"]
        for question in questions
    }

    for strategy in config["strategies"]:
        summary = overall[strategy]
        records = raw_results[strategy]

        if (
            summary["question_count"]
            != expected_question_count
        ):
            raise RuntimeError(
                f"Question count mismatch: {strategy}"
            )

        if (
            summary["sample_count"]
            != expected_samples
        ):
            raise RuntimeError(
                f"Latency sample mismatch: {strategy}"
            )

        actual_question_ids = {
            record["question_id"]
            for record in records
        }

        if actual_question_ids != expected_question_ids:
            raise RuntimeError(
                f"Question coverage mismatch: {strategy}"
            )

        for record in records:
            if (
                len(record["samples"])
                != config["latency_runs"]
            ):
                raise RuntimeError(
                    "Incomplete latency samples: "
                    f"{strategy}/{record['question_id']}"
                )

        for key in (
            "recall_at_5",
            "mrr_at_10",
            "evidence_recall_at_5",
            "hit_rate_at_5",
            "complete_evidence_rate_at_5",
            "ranking_stability_rate",
        ):
            if not 0 <= summary[key] <= 1:
                raise RuntimeError(
                    f"Invalid metric: {strategy}/{key}"
                )

        if not (
            0
            <= summary["min_latency_ms"]
            <= summary["p50_latency_ms"]
            <= summary["p95_latency_ms"]
            <= summary["max_latency_ms"]
        ):
            raise RuntimeError(
                f"Invalid latency distribution: {strategy}"
            )


def print_summary(overall, by_category):
    print("\n===== OVERALL BENCHMARK RESULTS =====")

    print(
        f"{'Strategy':<18}"
        f"{'Recall@5':>11}"
        f"{'MRR@10':>10}"
        f"{'Evidence@5':>13}"
        f"{'Mean ms':>12}"
        f"{'P50 ms':>12}"
        f"{'P95 ms':>12}"
    )

    print("-" * 88)

    for strategy, values in overall.items():
        print(
            f"{strategy:<18}"
            f"{values['recall_at_5']:>11.4f}"
            f"{values['mrr_at_10']:>10.4f}"
            f"{values['evidence_recall_at_5']:>13.4f}"
            f"{values['mean_latency_ms']:>12.3f}"
            f"{values['p50_latency_ms']:>12.3f}"
            f"{values['p95_latency_ms']:>12.3f}"
        )

    print("\n===== ADDITIONAL QUALITY METRICS =====")

    for strategy, values in overall.items():
        print(f"\n{strategy}")
        print(
            f"  Hit Rate@5: "
            f"{values['hit_rate_at_5']:.4f}"
        )
        print(
            f"  Complete Evidence@5: "
            f"{values['complete_evidence_rate_at_5']:.4f}"
        )
        print(
            f"  Ranking stability: "
            f"{values['ranking_stability_rate']:.4f}"
        )
        print(
            f"  Latency samples: "
            f"{values['sample_count']}"
        )

    print("\n===== CATEGORY RESULTS =====")

    for strategy, categories in by_category.items():
        print(f"\nStrategy: {strategy}")

        for category, values in categories.items():
            print(
                f"  {category:<26}"
                f" n={values['question_count']:<3}"
                f" Recall@5="
                f"{values['recall_at_5']:.4f}"
                f" MRR@10="
                f"{values['mrr_at_10']:.4f}"
                f" Evidence@5="
                f"{values['evidence_recall_at_5']:.4f}"
            )


def export_results(report, smoke_test):
    RESULTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%dT%H%M%S%fZ")

    prefix = (
        "smoke"
        if smoke_test
        else "benchmark"
    )

    output_path = (
        RESULTS_DIR
        / f"{prefix}_{timestamp}.json"
    )

    with output_path.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            report,
            file,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

    return output_path


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Run the enterprise RAG retrieval benchmark"
        )
    )

    parser.add_argument(
        "--smoke",
        action="store_true",
        help=(
            "Evaluate three representative questions "
            "with two measured runs per strategy"
        ),
    )

    args = parser.parse_args()

    benchmark = load_benchmark()

    config = dict(
        benchmark["configuration"]
    )

    validate_configuration(config)

    questions = benchmark["questions"]

    if args.smoke:
        selected_ids = {
            "H01",
            "C02",
            "T03",
        }

        questions = [
            question
            for question in questions
            if question["id"] in selected_ids
        ]

        if len(questions) != len(selected_ids):
            raise RuntimeError(
                "Smoke-test questions are missing"
            )

        config["latency_runs"] = 2

    strategies = config["strategies"]

    total_measured_calls = (
        len(questions)
        * len(strategies)
        * config["latency_runs"]
    )

    print("===== BENCHMARK CONFIGURATION =====")
    print(
        "Mode:",
        "SMOKE" if args.smoke else "FULL",
    )
    print("Questions:", len(questions))
    print("Strategies:", strategies)
    print("Top K:", config["top_k"])
    print(
        "Candidate limit:",
        config["candidate_limit"],
    )
    print(
        "Latency runs:",
        config["latency_runs"],
    )
    print(
        "Measured retrieval calls:",
        total_measured_calls,
    )
    print(
        "Warm-up retrieval calls:",
        WARMUP_RUNS * len(strategies),
    )

    started_at = datetime.now(
        timezone.utc
    ).isoformat()

    total_start = perf_counter()

    with EvaluationEnvironment() as environment:
        indexing_start = perf_counter()

        dataset = index_dataset(
            environment,
            benchmark,
        )

        indexing_seconds = (
            perf_counter() - indexing_start
        )

        mapped = map_benchmark(dataset)
        validate_mapping(mapped)

        identity = EvaluationIdentity.from_config(
            config["evaluation_role"]
        )

        adapter = RetrievalAdapter(
            environment,
            identity,
            top_k=config["top_k"],
            candidate_limit=config["candidate_limit"],
        )

        all_chunks = [
            chunk
            for document in dataset.documents.values()
            for chunk in document.chunks
        ]

        known_chunk_ids = {
            chunk["chunk_id"]
            for chunk in all_chunks
        }

        if len(known_chunk_ids) != len(all_chunks):
            raise RuntimeError(
                "Chunk identifiers are not globally unique"
            )

        chunk_catalog = {
            chunk["chunk_id"]: {
                "benchmark_document_id": benchmark_id,
                "document_id": document.document_id,
                "point_id": chunk["point_id"],
                "page": chunk.get("page"),
                "line_start": chunk.get("line_start"),
                "line_end": chunk.get("line_end"),
                "title": chunk.get("title"),
            }
            for benchmark_id, document
            in dataset.documents.items()
            for chunk in document.chunks
        }

        warmup_start = perf_counter()

        warmup_results = warm_up(
            adapter,
            strategies,
        )

        warmup_seconds = (
            perf_counter() - warmup_start
        )

        evaluation_start = perf_counter()

        question_metrics, raw_results = (
            run_evaluation(
                adapter,
                questions,
                mapped,
                config,
                known_chunk_ids,
                len(dataset.documents),
            )
        )

        evaluation_seconds = (
            perf_counter() - evaluation_start
        )

        overall, by_category = build_summary(
            question_metrics,
            raw_results,
            strategies,
        )

        validate_results(
            overall,
            raw_results,
            questions,
            config,
        )

        print_summary(
            overall,
            by_category,
        )

        report = {
            "started_at_utc": started_at,
            "benchmark_mode": (
                "smoke"
                if args.smoke
                else "full"
            ),
            "configuration": config,
            "environment": {
                "platform": platform.platform(),
                "machine": platform.machine(),
                "python_version": (
                    platform.python_version()
                ),
                "database": "in-memory SQLite",
                "vector_store": "in-memory Qdrant",
            },
            "dataset": {
                "document_count": len(
                    dataset.documents
                ),
                "chunk_count": len(all_chunks),
                "total_question_count": len(
                    benchmark["questions"]
                ),
                "evaluated_question_count": len(
                    questions
                ),
                "evidence_label_count": (
                    mapped.total_evidence
                ),
                "mapping_coverage": (
                    mapped.mapping_coverage
                ),
                "document_id_map": (
                    dataset.document_id_map
                ),
                "chunk_catalog": chunk_catalog,
            },
            "methodology": {
                "quality_ranking": (
                    "first measured run per question"
                ),
                "quality_aggregation": (
                    "macro average across questions"
                ),
                "latency_scope": (
                    "production retrieval service only"
                ),
                "latency_aggregation": (
                    "all raw measured retrieval samples"
                ),
                "execution_order": (
                    "deterministic rotating strategy order"
                ),
                "warmup_query": WARMUP_QUERY,
                "warmup_runs_per_strategy": (
                    WARMUP_RUNS
                ),
                "identifier_type": "chunk_id",
            },
            "timing": {
                "indexing_seconds": indexing_seconds,
                "warmup_seconds": warmup_seconds,
                "evaluation_seconds": (
                    evaluation_seconds
                ),
            },
            "warmup_results": warmup_results,
            "overall": overall,
            "by_category": by_category,
            "per_question": raw_results,
        }

    report["timing"]["total_seconds"] = (
        perf_counter() - total_start
    )

    report["completed_at_utc"] = datetime.now(
        timezone.utc
    ).isoformat()

    output_path = export_results(
        report,
        args.smoke,
    )

    print("\n===== ENVIRONMENT CLOSED =====")

    print("\n===== BENCHMARK VALIDATION =====")
    print("Result validation: PASS")
    print("Question coverage: PASS")
    print("Latency sample counts: PASS")
    print("Metric ranges: PASS")

    print("\n===== RESULTS EXPORTED =====")
    print("Output:", output_path)
    print(
        "Total execution time:",
        round(
            report["timing"]["total_seconds"],
            3,
        ),
        "seconds",
    )

    print("\nBenchmark completed successfully.")


if __name__ == "__main__":
    main()
