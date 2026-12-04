
"""Map labeled benchmark evidence to actual indexed chunks.

Ground-truth relevance is determined independently of retrieval
strategies using source-document filtering and exact text matching.

Page metadata is retained for citation validation but does not
exclude otherwise valid exact-text matches.
"""

from dataclasses import dataclass
from typing import Any

from scripts.evaluation.dataset_loader import (
    IndexedDataset,
    load_benchmark,
    index_dataset,
)
from scripts.evaluation.environment import EvaluationEnvironment


@dataclass
class ChunkMatch:
    """An indexed chunk containing the expected evidence."""

    chunk_id: str
    point_id: str
    document_id: str
    page: int | None


@dataclass
class EvidenceMapping:
    """Map one ground-truth evidence label to indexed chunks."""

    evidence_id: str
    benchmark_document_id: str
    expected_text: str
    expected_page: int | None
    matched_chunks: list[ChunkMatch]

    @property
    def is_matched(self) -> bool:
        return bool(self.matched_chunks)

    @property
    def has_multiple_matches(self) -> bool:
        return len(self.matched_chunks) > 1

    @property
    def has_expected_page_match(self) -> bool:
        if self.expected_page is None:
            return True

        return any(
            chunk.page == self.expected_page
            for chunk in self.matched_chunks
        )

    @property
    def relevant_chunk_ids(self) -> set[str]:
        return {
            chunk.chunk_id
            for chunk in self.matched_chunks
        }

    @property
    def relevant_point_ids(self) -> set[str]:
        return {
            chunk.point_id
            for chunk in self.matched_chunks
        }


@dataclass
class QuestionMapping:
    """Ground-truth chunk mappings for one benchmark question."""

    question_id: str
    query: str
    category: str
    evidence_mappings: list[EvidenceMapping]

    @property
    def relevant_chunk_ids(self) -> set[str]:
        return {
            chunk_id
            for evidence in self.evidence_mappings
            for chunk_id in evidence.relevant_chunk_ids
        }

    @property
    def relevant_point_ids(self) -> set[str]:
        return {
            point_id
            for evidence in self.evidence_mappings
            for point_id in evidence.relevant_point_ids
        }

    @property
    def is_fully_mapped(self) -> bool:
        return bool(self.evidence_mappings) and all(
            evidence.is_matched
            for evidence in self.evidence_mappings
        )


@dataclass
class MappedBenchmark:
    """Complete ground-truth mapping for an indexed benchmark."""

    questions: dict[str, QuestionMapping]

    @property
    def all_evidence(self) -> list[EvidenceMapping]:
        return [
            evidence
            for question in self.questions.values()
            for evidence in question.evidence_mappings
        ]

    @property
    def total_evidence(self) -> int:
        return len(self.all_evidence)

    @property
    def matched_evidence(self) -> int:
        return sum(
            evidence.is_matched
            for evidence in self.all_evidence
        )

    @property
    def mapping_coverage(self) -> float:
        if self.total_evidence == 0:
            return 0.0

        return self.matched_evidence / self.total_evidence

    @property
    def fully_mapped_questions(self) -> int:
        return sum(
            question.is_fully_mapped
            for question in self.questions.values()
        )

    @property
    def multiple_match_evidence(self) -> list[EvidenceMapping]:
        return [
            evidence
            for evidence in self.all_evidence
            if evidence.has_multiple_matches
        ]

    @property
    def unmatched_evidence(self) -> list[EvidenceMapping]:
        return [
            evidence
            for evidence in self.all_evidence
            if not evidence.is_matched
        ]

    @property
    def page_mismatches(self) -> list[EvidenceMapping]:
        return [
            evidence
            for evidence in self.all_evidence
            if evidence.is_matched
            and not evidence.has_expected_page_match
        ]


def map_evidence(
    dataset: IndexedDataset,
    question_id: str,
    evidence_index: int,
    evidence: dict[str, Any],
) -> EvidenceMapping:
    """Resolve one evidence label using exact text matching."""

    benchmark_document_id = evidence["document"]
    document = dataset.documents[benchmark_document_id]

    expected_text = evidence["text"]
    expected_page = evidence.get("page")

    if not expected_text.strip():
        raise ValueError(
            f"Empty evidence text: "
            f"{question_id}-E{evidence_index}"
        )

    matched_chunks = []

    for chunk in document.chunks:
        if expected_text not in chunk["content"]:
            continue

        matched_chunks.append(
            ChunkMatch(
                chunk_id=chunk["chunk_id"],
                point_id=chunk["point_id"],
                document_id=chunk["document_id"],
                page=chunk.get("page"),
            )
        )

    # Qdrant scroll order is not document order.
    # Sort matches for consistent diagnostic output.
    matched_chunks.sort(
        key=lambda chunk: (
            chunk.page is None,
            chunk.page if chunk.page is not None else 0,
            chunk.chunk_id,
        )
    )

    return EvidenceMapping(
        evidence_id=f"{question_id}-E{evidence_index}",
        benchmark_document_id=benchmark_document_id,
        expected_text=expected_text,
        expected_page=expected_page,
        matched_chunks=matched_chunks,
    )


def map_benchmark(
    dataset: IndexedDataset,
) -> MappedBenchmark:
    """Resolve all benchmark questions and evidence labels."""

    mapped_questions = {}

    for question in dataset.benchmark["questions"]:
        question_id = question["id"]

        evidence_mappings = [
            map_evidence(
                dataset=dataset,
                question_id=question_id,
                evidence_index=index,
                evidence=evidence,
            )
            for index, evidence in enumerate(
                question["expected_evidence"],
                start=1,
            )
        ]

        mapped_questions[question_id] = QuestionMapping(
            question_id=question_id,
            query=question["query"],
            category=question["category"],
            evidence_mappings=evidence_mappings,
        )

    return MappedBenchmark(
        questions=mapped_questions,
    )


def validate_mapping(
    mapped: MappedBenchmark,
) -> None:
    """Reject incomplete or inconsistent ground-truth mappings."""

    if not mapped.questions:
        raise RuntimeError("No mapped benchmark questions")

    if mapped.total_evidence == 0:
        raise RuntimeError("No mapped evidence labels")

    if mapped.unmatched_evidence:
        evidence_ids = [
            evidence.evidence_id
            for evidence in mapped.unmatched_evidence
        ]

        raise RuntimeError(
            f"Unmatched evidence labels: {evidence_ids}"
        )

    if mapped.page_mismatches:
        evidence_ids = [
            evidence.evidence_id
            for evidence in mapped.page_mismatches
        ]

        raise RuntimeError(
            f"Evidence without expected page match: "
            f"{evidence_ids}"
        )

    for question in mapped.questions.values():
        if not question.is_fully_mapped:
            raise RuntimeError(
                f"Incomplete question mapping: "
                f"{question.question_id}"
            )

        if not question.relevant_chunk_ids:
            raise RuntimeError(
                f"No relevant chunks: {question.question_id}"
            )


def print_mapping_summary(
    mapped: MappedBenchmark,
) -> None:
    """Print detailed evidence mappings and validation statistics."""

    print("\n===== EVIDENCE MAPPING DETAILS =====")

    for question in mapped.questions.values():
        print(
            f"\nQuestion: {question.question_id} "
            f"({question.category})"
        )

        for evidence in question.evidence_mappings:
            status = (
                "MATCH"
                if evidence.is_matched
                else "NO MATCH"
            )

            print(
                f"  {evidence.evidence_id}: {status} | "
                f"chunks={len(evidence.matched_chunks)} | "
                f"expected_page={evidence.expected_page} | "
                f"matched_pages="
                f"{[c.page for c in evidence.matched_chunks]}"
            )

            if not evidence.is_matched:
                print(
                    f"    Evidence: "
                    f"{evidence.expected_text!r}"
                )

        print(
            f"  Unique relevant chunks: "
            f"{len(question.relevant_chunk_ids)}"
        )

    print("\n===== MULTIPLE MATCH DIAGNOSTICS =====")

    if not mapped.multiple_match_evidence:
        print("None")

    for evidence in mapped.multiple_match_evidence:
        print(f"\nEvidence: {evidence.evidence_id}")
        print(f"Expected page: {evidence.expected_page}")

        for chunk in evidence.matched_chunks:
            print(f"  Chunk ID: {chunk.chunk_id}")
            print(f"  Point ID: {chunk.point_id}")
            print(f"  Page: {chunk.page}")

    print("\n===== PAGE CONSISTENCY =====")

    page_labeled = [
        evidence
        for evidence in mapped.all_evidence
        if evidence.expected_page is not None
    ]

    page_matched = sum(
        evidence.has_expected_page_match
        for evidence in page_labeled
    )

    print(f"Page-labeled evidence: {len(page_labeled)}")
    print(f"Expected page matched: {page_matched}")
    print(f"Page mismatches: {len(mapped.page_mismatches)}")

    print("\n===== EVIDENCE MAPPING SUMMARY =====")

    print(f"Questions: {len(mapped.questions)}")
    print(
        f"Fully mapped questions: "
        f"{mapped.fully_mapped_questions}"
    )
    print(f"Evidence labels: {mapped.total_evidence}")
    print(f"Matched evidence: {mapped.matched_evidence}")
    print(
        f"Unmatched evidence: "
        f"{len(mapped.unmatched_evidence)}"
    )
    print(
        f"Multiple-match evidence: "
        f"{len(mapped.multiple_match_evidence)}"
    )
    print(
        f"Mapping coverage: "
        f"{mapped.mapping_coverage:.2%}"
    )


def main() -> None:
    """Run standalone evidence mapping validation."""

    benchmark = load_benchmark()

    with EvaluationEnvironment() as environment:
        dataset = index_dataset(
            environment,
            benchmark,
        )

        mapped = map_benchmark(dataset)

        print_mapping_summary(mapped)
        validate_mapping(mapped)

        print("\n===== MAPPING VALIDATION PASSED =====")

    print("\n===== ENVIRONMENT CLOSED =====")
    print("All evidence mapping checks passed.")


if __name__ == "__main__":
    main()
