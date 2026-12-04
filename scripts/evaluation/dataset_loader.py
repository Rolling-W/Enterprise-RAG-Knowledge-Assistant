
"""Load and index the labeled retrieval benchmark dataset.

All documents are uploaded through the existing application API
inside an active, isolated EvaluationEnvironment.

The caller owns the environment lifecycle.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.evaluation.environment import EvaluationEnvironment


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_BENCHMARK_PATH = (
    PROJECT_ROOT / "scripts" / "evaluation" / "benchmark.json"
)


@dataclass
class IndexedDocument:
    """A benchmark document and its actual indexed chunks."""

    benchmark_id: str
    document_id: str
    path: Path
    department: str
    permission_level: int
    distractor: bool
    chunks: list[dict[str, Any]]

    @property
    def chunk_count(self) -> int:
        return len(self.chunks)


@dataclass
class IndexedDataset:
    """The benchmark definition and its indexed documents."""

    benchmark: dict[str, Any]
    documents: dict[str, IndexedDocument]

    @property
    def document_id_map(self) -> dict[str, str]:
        return {
            benchmark_id: document.document_id
            for benchmark_id, document in self.documents.items()
        }

    @property
    def total_chunks(self) -> int:
        return sum(
            document.chunk_count
            for document in self.documents.values()
        )


def load_benchmark(
    path: Path = DEFAULT_BENCHMARK_PATH,
) -> dict[str, Any]:
    """Load and validate the benchmark definition."""

    with Path(path).open("r", encoding="utf-8") as source:
        benchmark = json.load(source)

    required_keys = {
        "dataset_name",
        "version",
        "configuration",
        "documents",
        "questions",
    }

    missing = required_keys - benchmark.keys()

    if missing:
        raise ValueError(
            f"Missing benchmark fields: {sorted(missing)}"
        )

    if not benchmark["documents"]:
        raise ValueError("Benchmark contains no documents")

    if not benchmark["questions"]:
        raise ValueError("Benchmark contains no questions")

    document_ids = set()
    document_sources = {}

    required_document_fields = {
        "id",
        "path",
        "department",
        "permission_level",
        "content_type",
    }

    for document in benchmark["documents"]:
        missing = required_document_fields - document.keys()

        if missing:
            raise ValueError(
                f"Missing document fields: {sorted(missing)}"
            )

        benchmark_id = document["id"]

        if benchmark_id in document_ids:
            raise ValueError(
                f"Duplicate benchmark document ID: {benchmark_id}"
            )

        document_ids.add(benchmark_id)

        document_path = (
            PROJECT_ROOT / document["path"]
        ).resolve()

        if not document_path.is_file():
            raise FileNotFoundError(document_path)

        document_sources[benchmark_id] = document_path.name

        if (
            type(document["permission_level"]) is not int
            or document["permission_level"] not in (1, 2, 3)
        ):
            raise ValueError(
                f"Invalid permission level: {benchmark_id}"
            )

    question_ids = set()

    for question in benchmark["questions"]:
        question_id = question["id"]

        if question_id in question_ids:
            raise ValueError(
                f"Duplicate question ID: {question_id}"
            )

        question_ids.add(question_id)

        if not question["query"].strip():
            raise ValueError(
                f"Empty query: {question_id}"
            )

        if not question["expected_evidence"]:
            raise ValueError(
                f"Missing expected evidence: {question_id}"
            )

        for evidence in question["expected_evidence"]:
            evidence_document = evidence["document"]

            if evidence_document not in document_ids:
                raise ValueError(
                    f"Unknown evidence document in "
                    f"{question_id}: {evidence_document}"
                )

            if (
                evidence["source"]
                != document_sources[evidence_document]
            ):
                raise ValueError(
                    f"Evidence source mismatch: {question_id}"
                )

            if not evidence["text"].strip():
                raise ValueError(
                    f"Empty evidence text: {question_id}"
                )

    return benchmark


def index_dataset(
    environment: EvaluationEnvironment,
    benchmark: dict[str, Any],
) -> IndexedDataset:
    """Index all benchmark documents in an active environment."""

    if environment.client is None:
        raise RuntimeError(
            "Evaluation environment must be initialized first"
        )

    # Resolve and verify every file before uploading anything.
    for document in benchmark["documents"]:
        path = (PROJECT_ROOT / document["path"]).resolve()

        if not path.is_file():
            raise FileNotFoundError(path)

    headers = environment.login()

    indexed_documents = {}
    system_document_ids = set()
    point_ids = set()

    for document in benchmark["documents"]:
        benchmark_id = document["id"]

        path = (PROJECT_ROOT / document["path"]).resolve()

        upload_definition = {
            **document,
            "path": str(path),
        }

        print(
            f"\nIndexing: {benchmark_id} "
            f"({path.name})"
        )

        result = environment.upload_document(
            upload_definition,
            headers,
        )

        document_id = result["document_id"]

        if document_id in system_document_ids:
            raise RuntimeError(
                f"Duplicate system document ID: {document_id}"
            )

        system_document_ids.add(document_id)

        chunks = environment.get_chunks(document_id)

        if not chunks:
            raise RuntimeError(
                f"No indexed chunks: {benchmark_id}"
            )


        required_chunk_fields = {
            "point_id",
            "chunk_id",
            "document_id",
            "content",
            "content_type",
            "department_id",
            "permission_level",
            "page",
            "line_start",
            "line_end",
            "title",
        }

        for chunk in chunks:
            missing = required_chunk_fields - chunk.keys()

            if missing:
                raise RuntimeError(
                    f"Missing chunk fields in {benchmark_id}: "
                    f"{sorted(missing)}"
                )

            if chunk["document_id"] != document_id:
                raise RuntimeError(
                    f"Chunk document ID mismatch: {benchmark_id}"
                )

            if chunk["department_id"] != document["department"]:
                raise RuntimeError(
                    f"Chunk department mismatch: {benchmark_id}"
                )

            if (
                chunk["permission_level"]
                != document["permission_level"]
            ):
                raise RuntimeError(
                    f"Chunk permission mismatch: {benchmark_id}"
                )

            if (
                not isinstance(chunk["content"], str)
                or not chunk["content"].strip()
            ):
                raise RuntimeError(
                    f"Empty or invalid chunk content: {benchmark_id}"
                )

            point_id = chunk["point_id"]

            if point_id in point_ids:
                raise RuntimeError(
                    f"Duplicate chunk point ID: {point_id}"
                )

            point_ids.add(point_id)

        indexed_document = IndexedDocument(
            benchmark_id=benchmark_id,
            document_id=document_id,
            path=path,
            department=document["department"],
            permission_level=document["permission_level"],
            distractor=document.get("distractor", False),
            chunks=chunks,
        )

        indexed_documents[benchmark_id] = indexed_document

        print(f"  Document ID: {document_id}")
        print(f"  Department: {indexed_document.department}")
        print(f"  Permission: L{indexed_document.permission_level}")
        print(f"  Distractor: {indexed_document.distractor}")
        print(f"  Indexed chunks: {indexed_document.chunk_count}")
        print("  Chunk metadata validation: PASS")
        print("  Result: PASS")

    return IndexedDataset(
        benchmark=benchmark,
        documents=indexed_documents,
    )


def print_summary(dataset: IndexedDataset) -> None:
    """Print a concise dataset indexing summary."""

    questions = dataset.benchmark["questions"]

    evidence_count = sum(
        len(question["expected_evidence"])
        for question in questions
    )

    distractor_count = sum(
        document.distractor
        for document in dataset.documents.values()
    )

    print("\n===== DATASET INDEXING SUMMARY =====")

    print(f"Dataset: {dataset.benchmark['dataset_name']}")
    print(f"Version: {dataset.benchmark['version']}")
    print(f"Documents: {len(dataset.documents)}")
    print(f"Distractor documents: {distractor_count}")
    print(f"Questions: {len(questions)}")
    print(f"Evidence labels: {evidence_count}")
    print(f"Total indexed chunks: {dataset.total_chunks}")

    print("\n===== DOCUMENT ID MAPPING =====")

    for benchmark_id, document_id in (
        dataset.document_id_map.items()
    ):
        print(f"{benchmark_id}: {document_id}")

    print("\n===== CHUNK PAYLOAD SCHEMA =====")

    for benchmark_id, document in dataset.documents.items():
        first_chunk = document.chunks[0]

        print(f"\nDocument: {benchmark_id}")
        print(f"Payload keys: {sorted(first_chunk.keys())}")


def main() -> None:
    """Run standalone dataset indexing validation."""

    benchmark = load_benchmark()

    print("===== BENCHMARK DEFINITION VALIDATED =====")

    with EvaluationEnvironment() as environment:
        print("\n===== ENVIRONMENT INITIALIZED =====")

        dataset = index_dataset(
            environment,
            benchmark,
        )

        print_summary(dataset)

    print("\n===== ENVIRONMENT CLOSED =====")
    print("All dataset indexing checks passed.")


if __name__ == "__main__":
    main()
