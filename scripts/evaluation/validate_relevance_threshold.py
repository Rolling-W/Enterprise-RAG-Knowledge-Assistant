
"""Supplemental validation of conversational relevance thresholds.

Reuse the production retrieval pipeline in an isolated environment.
Do not modify the official retrieval benchmark or production behavior.
"""

from statistics import mean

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


TOP_K = 5

THRESHOLDS = [
    None,
    -8.0,
    -6.0,
    -5.0,
    -4.0,
    0.0,
]

ANSWERABLE = [
    (
        "A01",
        "What is the maximum amount of unused annual leave "
        "an employee can carry into the next year?",
        "benefits",
        ["maximum of 5 days"],
    ),
    (
        "A02",
        "How long must a new employee work before becoming "
        "eligible for corporate health insurance?",
        "benefits",
        ["30 calendar days of employment"],
    ),
    (
        "A03",
        "Can employees reuse their corporate passwords "
        "for personal accounts?",
        "it_security",
        [
            "Passwords must not be reused across "
            "corporate and personal accounts."
        ],
    ),
    (
        "A04",
        "How quickly must corporate system access be revoked "
        "after an employee's official termination?",
        "it_security",
        ["within 4 hours"],
    ),
    (
        "A05",
        "Who approves executive business trips, and how far "
        "in advance must approval be obtained?",
        "executive_travel",
        [
            "Chief Executive Officer",
            "two business days before departure",
        ],
    ),
    (
        "A06",
        "What is the deadline for submitting an executive "
        "expense report after returning from a trip?",
        "executive_travel",
        ["21 calendar days"],
    ),
    (
        "A07",
        "Within what period must standard supplier invoices "
        "be paid after invoice approval?",
        "procurement",
        ["30 calendar days of invoice approval"],
    ),
    (
        "A08",
        "What is the standard purchasing limit for a monitor, "
        "and who is responsible for approving it?",
        "procurement",
        ["Monitor", "$450", "Department Manager"],
    ),
    (
        "A09",
        "At what expense amount are employees required "
        "to provide original receipts?",
        "travel",
        ["expenses exceeding $25"],
    ),
    (
        "A10",
        "Which currency must employees use when converting "
        "international travel expenses?",
        "travel",
        ["converted to USD"],
    ),
]

NO_ANSWER_CANDIDATES = [
    ("N01", "What is the orbital period of Jupiter?"),
    ("N02", "How does photosynthesis produce oxygen?"),
    ("N03", "What is the elevation of Mount Everest?"),
    ("N04", "How do I prepare a sourdough starter?"),
    ("N05", "What caused the extinction of non-avian dinosaurs?"),
    (
        "N06",
        "What is the company's employee stock option "
        "vesting schedule?",
    ),
    (
        "N07",
        "How are corporate patent royalties distributed "
        "to employees?",
    ),
    (
        "N08",
        "What is the employee electric vehicle purchase subsidy?",
    ),
    (
        "N09",
        "What is the annual corporate childcare "
        "reimbursement allowance?",
    ),
    (
        "N10",
        "What is the company's employee relocation allowance?",
    ),
    (
        "N11",
        "What is the reimbursement limit for private jet travel?",
    ),
    (
        "N12",
        "What is the standard purchasing limit for smartphones?",
    ),
    (
        "N13",
        "How frequently must employees change their passwords?",
    ),
    (
        "N14",
        "What is the maximum reimbursable international airfare?",
    ),
    (
        "N15",
        "What is the executive daily laundry reimbursement limit?",
    ),
]


def normalize(text):
    return " ".join(text.casefold().split())


def retained_ids(result, threshold):
    return [
        chunk_id
        for chunk_id, score in zip(
            result.ranked_chunk_ids,
            result.ranked_scores,
        )
        if threshold is None or score >= threshold
    ]


def build_catalog(dataset):
    """Build a lookup catalog from indexed chunk metadata."""

    catalog = {}

    for benchmark_id, document in dataset.documents.items():
        for chunk in document.chunks:
            chunk_id = chunk["chunk_id"]

            if chunk_id in catalog:
                raise RuntimeError(
                    f"Duplicate chunk ID: {chunk_id}"
                )

            catalog[chunk_id] = {
                "document": benchmark_id,
                "content": chunk["content"],
                "page": chunk.get("page"),
            }

    return catalog


def map_answerable(catalog):
    mapped = []

    for question_id, query, document, evidence in ANSWERABLE:
        evidence_sets = []

        for expected in evidence:
            matching = {
                chunk_id
                for chunk_id, item in catalog.items()
                if item["document"] == document
                and normalize(expected)
                in normalize(item["content"])
            }

            if not matching:
                raise RuntimeError(
                    f"{question_id}: unmapped evidence: "
                    f"{expected}"
                )

            evidence_sets.append(matching)

        mapped.append(
            (question_id, query, evidence_sets)
        )

    return mapped


def evidence_coverage(ids, evidence_sets):
    selected = set(ids)

    return sum(
        bool(selected & matching)
        for matching in evidence_sets
    ) / len(evidence_sets)


def print_answerable_summary(records):
    print("\n===== ANSWERABLE VALIDATION =====")

    print(
        f"{'Threshold':>10} "
        f"{'Evidence':>10} "
        f"{'Complete':>10} "
        f"{'Avg kept':>10} "
        f"{'Empty':>7} "
        "Evidence loss IDs"
    )

    for threshold in THRESHOLDS:
        coverage = []
        counts = []
        loss_ids = []
        empty_count = 0

        for question_id, evidence_sets, result in records:
            baseline = evidence_coverage(
                result.ranked_chunk_ids,
                evidence_sets,
            )

            ids = retained_ids(result, threshold)

            current = evidence_coverage(
                ids,
                evidence_sets,
            )

            coverage.append(current)
            counts.append(len(ids))

            if current < baseline:
                loss_ids.append(question_id)

            if not ids:
                empty_count += 1

        label = (
            "Baseline"
            if threshold is None
            else f"{threshold:+.1f}"
        )

        complete = mean(
            value == 1.0 for value in coverage
        )

        print(
            f"{label:>10} "
            f"{mean(coverage):10.4f} "
            f"{complete:10.4f} "
            f"{mean(counts):10.2f} "
            f"{empty_count:7d} "
            f"{loss_ids or 'None'}"
        )


def print_no_answer_summary(records):
    print("\n===== NO-ANSWER CANDIDATE VALIDATION =====")

    print(
        f"{'Threshold':>10} "
        f"{'Rejected':>10} "
        f"{'Rate':>10} "
        "Queries retaining context"
    )

    for threshold in THRESHOLDS:
        accepted = [
            question_id
            for question_id, _, result in records
            if retained_ids(result, threshold)
        ]

        rejected = len(records) - len(accepted)

        label = (
            "Baseline"
            if threshold is None
            else f"{threshold:+.1f}"
        )

        print(
            f"{label:>10} "
            f"{rejected:3d}/{len(records):<6d} "
            f"{rejected / len(records):10.2%} "
            f"{accepted or 'None'}"
        )

    print(
        "\nRates are provisional until candidate "
        "unanswerability is manually verified."
    )


def main():
    benchmark = load_benchmark()
    config = benchmark["configuration"]

    existing_queries = {
        normalize(item["query"])
        for item in benchmark["questions"]
    }

    print("\n===== EXACT QUERY OVERLAP CHECK =====")

    for question_id, query, _, _ in ANSWERABLE:
        if normalize(query) in existing_queries:
            print(f"WARNING: {question_id} duplicates a query")

    with EvaluationEnvironment() as environment:
        dataset = index_dataset(
            environment,
            benchmark,
        )

        catalog = build_catalog(dataset)
        mapped = map_answerable(catalog)

        adapter = RetrievalAdapter(
            environment,
            EvaluationIdentity.from_config(
                config["evaluation_role"]
            ),
            top_k=TOP_K,
            candidate_limit=config["candidate_limit"],
        )

        print("\n===== VALIDATION CONFIGURATION =====")
        print("Documents:", len(dataset.documents))
        print("Chunks:", len(catalog))
        print("Answerable queries:", len(mapped))
        print("No-answer candidates:", len(NO_ANSWER_CANDIDATES))

        answerable_records = []

        print("\n===== ANSWERABLE PER-QUERY RESULTS =====")

        for question_id, query, evidence_sets in mapped:
            result = adapter.retrieve(
                query,
                "hybrid_reranked",
            )

            answerable_records.append(
                (question_id, evidence_sets, result)
            )

            relevant = set().union(*evidence_sets)

            scores = [
                f"{score:+.4f}"
                f"({'R' if chunk_id in relevant else 'U'})"
                for chunk_id, score in zip(
                    result.ranked_chunk_ids,
                    result.ranked_scores,
                )
            ]

            print(
                f"{question_id} | "
                + "  ".join(scores)
            )

        print_answerable_summary(answerable_records)

        no_answer_records = []

        print("\n===== NO-ANSWER PER-QUERY RESULTS =====")

        for question_id, query in NO_ANSWER_CANDIDATES:
            result = adapter.retrieve(
                query,
                "hybrid_reranked",
            )

            no_answer_records.append(
                (question_id, query, result)
            )

            print(
                f"{question_id} | "
                + "  ".join(
                    f"{score:+.4f}"
                    for score in result.ranked_scores
                )
            )

        print_no_answer_summary(no_answer_records)

        print("\n===== NO-ANSWER CANDIDATE SOURCE REVIEW =====")

        for question_id, query, result in no_answer_records:
            print("\n" + "=" * 70)
            print(question_id, query)

            for chunk_id, score in zip(
                result.ranked_chunk_ids,
                result.ranked_scores,
            ):
                if score < -6.0:
                    continue

                item = catalog[chunk_id]

                print(
                    f"\nScore: {score:+.4f} | "
                    f"Document: {item['document']} | "
                    f"Page: {item['page']}"
                )

                print(item["content"])

    print("\n===== SUPPLEMENTAL VALIDATION COMPLETED =====")


if __name__ == "__main__":
    main()
