
"""Compare production and debug retrieval rankings.

This diagnostic does not modify the production retrieval pipeline.
"""

from collections import Counter
from math import isfinite

from scripts.evaluation.environment import EvaluationEnvironment
from scripts.evaluation.dataset_loader import (
    load_benchmark,
    index_dataset,
)


def request_search(
    environment,
    headers,
    query,
    mode,
    top_k,
    *,
    debug=False,
    candidate_limit=20,
):
    endpoint = (
        "/api/v1/search/debug"
        if debug
        else "/api/v1/search"
    )

    payload = {
        "query": query,
        "search_mode": mode,
        "top_k": top_k,
    }

    if debug:
        payload["candidate_limit"] = candidate_limit

    response = environment.client.post(
        endpoint,
        json=payload,
        headers=headers,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"{endpoint} failed: "
            f"{response.status_code} {response.text}"
        )

    return response.json()


def extract_production_ids(response):
    return [
        item["chunk_id"]
        for item in response["results"]
    ]


def extract_debug_ids(response, top_k):
    ranked = sorted(
        response["candidates"],
        key=lambda item: item["final_rank"],
    )

    return [
        item["chunk_id"]
        for item in ranked[:top_k]
    ]


def extract_rrf_ids(response, top_k):
    candidates = response["candidates"]

    for candidate in candidates:
        score = candidate["scores"]["fusion"]

        if score is None or not isfinite(score):
            raise RuntimeError(
                "Invalid RRF fusion score"
            )

    ranked = sorted(
        candidates,
        key=lambda item: (
            -item["scores"]["fusion"],
            item["chunk_id"],
        ),
    )

    return [
        item["chunk_id"]
        for item in ranked[:top_k]
    ]


def validate_ids(ids, known_ids, top_k):
    if len(ids) > top_k:
        raise RuntimeError(
            "Retrieval exceeded top_k"
        )

    if len(ids) != len(set(ids)):
        raise RuntimeError(
            "Duplicate retrieval identifiers"
        )

    unknown = set(ids) - known_ids

    if unknown:
        raise RuntimeError(
            f"Unknown chunk IDs: {unknown}"
        )


def compare_rankings(production_ids, debug_ids):
    if production_ids == debug_ids:
        return "EXACT"

    if set(production_ids) == set(debug_ids):
        return "ORDER_ONLY"

    return "DIFFERENT_SET"


def main():
    benchmark = load_benchmark()
    config = benchmark["configuration"]

    top_k = config["top_k"]
    candidate_limit = config["candidate_limit"]

    modes = ("keyword", "semantic", "hybrid")

    statistics = {
        mode: Counter()
        for mode in modes
    }

    rrf_validated = 0
    rrf_changed_by_reranking = 0

    with EvaluationEnvironment() as environment:
        dataset = index_dataset(
            environment,
            benchmark,
        )

        headers = environment.login()

        all_chunk_ids = [
            chunk["chunk_id"]
            for document in dataset.documents.values()
            for chunk in document.chunks
        ]

        known_ids = set(all_chunk_ids)

        if len(all_chunk_ids) != len(known_ids):
            raise RuntimeError(
                "Chunk IDs are not globally unique"
            )

        print("\n===== RETRIEVAL PARITY CHECK =====")
        print(f"Known chunks: {len(known_ids)}")
        print(f"Top K: {top_k}")
        print(f"Candidate limit: {candidate_limit}")

        for question in benchmark["questions"]:
            question_id = question["id"]
            query = question["query"]

            print(f"\nQuestion: {question_id}")

            for mode in modes:
                production = request_search(
                    environment,
                    headers,
                    query,
                    mode,
                    top_k,
                )

                debug = request_search(
                    environment,
                    headers,
                    query,
                    mode,
                    top_k,
                    debug=True,
                    candidate_limit=candidate_limit,
                )

                production_ids = extract_production_ids(
                    production
                )

                debug_ids = extract_debug_ids(
                    debug,
                    top_k,
                )

                validate_ids(
                    production_ids,
                    known_ids,
                    top_k,
                )

                validate_ids(
                    debug_ids,
                    known_ids,
                    top_k,
                )

                status = compare_rankings(
                    production_ids,
                    debug_ids,
                )

                statistics[mode][status] += 1

                print(
                    f"  {mode}: {status}"
                    f" | production={len(production_ids)}"
                    f" | debug={len(debug_ids)}"
                )

                if status != "EXACT":
                    print(
                        f"    Production IDs: {production_ids}"
                    )
                    print(
                        f"    Debug IDs:      {debug_ids}"
                    )

                    print(
                        "    Production only:",
                        sorted(
                            set(production_ids)
                            - set(debug_ids)
                        ),
                    )

                    print(
                        "    Debug only:",
                        sorted(
                            set(debug_ids)
                            - set(production_ids)
                        ),
                    )

                if mode == "hybrid":
                    rrf_ids = extract_rrf_ids(
                        debug,
                        top_k,
                    )

                    validate_ids(
                        rrf_ids,
                        known_ids,
                        top_k,
                    )

                    rrf_validated += 1

                    changed = rrf_ids != debug_ids

                    if changed:
                        rrf_changed_by_reranking += 1

                    print(
                        "    RRF reconstruction: PASS"
                    )

                    print(
                        "    Ranking changed by reranking:",
                        changed,
                    )

                    print(
                        "    Debug stages:",
                        debug["stages"],
                    )

        print("\n===== PARITY SUMMARY =====")

        total_questions = len(
            benchmark["questions"]
        )

        for mode in modes:
            counts = statistics[mode]

            print(f"\nMode: {mode}")
            print(
                f"  Exact matches: "
                f"{counts['EXACT']}/{total_questions}"
            )
            print(
                f"  Order-only differences: "
                f"{counts['ORDER_ONLY']}"
            )
            print(
                f"  Different result sets: "
                f"{counts['DIFFERENT_SET']}"
            )

        print("\n===== RRF VALIDATION SUMMARY =====")

        print(
            f"RRF rankings validated: "
            f"{rrf_validated}/{total_questions}"
        )

        print(
            f"Rankings changed by reranking: "
            f"{rrf_changed_by_reranking}/{total_questions}"
        )

        all_exact = all(
            statistics[mode]["EXACT"] == total_questions
            for mode in modes
        )

        print("\n===== DIAGNOSTIC RESULT =====")

        if all_exact:
            print(
                "Production/debug ranking parity: PASS"
            )
        else:
            print(
                "Production/debug ranking parity: "
                "DIFFERENCES DETECTED"
            )

        print(
            "All retrieval identifier checks passed."
        )

    print("\n===== ENVIRONMENT CLOSED =====")


if __name__ == "__main__":
    main()
