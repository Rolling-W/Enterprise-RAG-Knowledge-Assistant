# Enterprise RAG Retrieval Evaluation

## 1. Overview

This evaluation framework measures the retrieval quality, evidence coverage, ranking stability, and computational performance of the Enterprise RAG Knowledge Assistant.

It was developed as part of Sprint 5 (ERAG-34: Evaluation Benchmarking) to provide a reproducible and quantitative assessment of the system's retrieval pipeline.

The framework evaluates four retrieval strategies:

| Strategy | Description |
|---|---|
| `keyword` | BM25-based keyword retrieval |
| `semantic` | Dense vector retrieval |
| `hybrid_rrf` | BM25 and dense retrieval combined using Reciprocal Rank Fusion |
| `hybrid_reranked` | Hybrid retrieval followed by Cross-Encoder reranking |

All four strategies use the existing production retrieval service. The evaluation framework does not introduce additional public API search modes or require frontend modifications.

## 2. Directory Structure

```text
scripts/evaluation/
├── README.md
├── BENCHMARK_REPORT.md
├── benchmark.json
├── environment.py
├── dataset_loader.py
├── evidence_mapper.py
├── metrics.py
├── retrieval_adapter.py
├── benchmark_runner.py
├── check_retrieval_parity.py
├── test_metrics.py
├── test_retrieval_adapter.py
├── documents/
└── results/
```

| Component | Responsibility |
|---|---|
| `benchmark.json` | Dataset definitions, evaluation questions, expected evidence, and benchmark configuration |
| `environment.py` | Isolated evaluation environment and resource lifecycle management |
| `dataset_loader.py` | Document ingestion, indexing, and chunk metadata validation |
| `evidence_mapper.py` | Deterministic mapping of expected evidence to indexed chunks |
| `metrics.py` | Retrieval quality metrics and statistical aggregation |
| `retrieval_adapter.py` | Authorized access to the four retrieval strategies |
| `benchmark_runner.py` | Warm-up, benchmark execution, validation, and JSON result export |
| `check_retrieval_parity.py` | Diagnostic comparison of production and debug retrieval behavior |
| `test_metrics.py` | Unit tests for evaluation metrics |
| `test_retrieval_adapter.py` | Retrieval strategy and authorization regression tests |
| `documents/` | Additional benchmark source documents |
| `results/` | Generated benchmark result files |

## 3. Evaluation Dataset

The benchmark contains eight source documents, including two intentionally selected distractor documents.

The reference benchmark run produced 146 indexed chunks.

| Document | Department | Permission | Distractor |
|---|---|---|---|
| Project Charter | Engineering | L2 | No |
| University of Indianapolis Staff Handbook | HR | L1 | No |
| Regular Employee Travel Policy | General | L2 | No |
| Procurement Policy | Finance | L2 | No |
| IT Security Policy | IT | L2 | No |
| Employee Benefits | Global | L1 | No |
| Executive Travel Policy | Executive | L3 | Yes |
| Sample Staff Handbook | HR | L1 | Yes |

The dataset contains 30 evaluation questions and 40 manually annotated evidence labels.

Questions are divided into five categories:

| Category | Questions |
|---|---:|
| Direct Fact | 10 |
| Semantic Paraphrase | 8 |
| Multi-evidence | 5 |
| Distractor Disambiguation | 4 |
| Table Lookup | 3 |
| Total | 30 |

The dataset includes PDF, DOCX, Markdown, and plain-text documents to evaluate retrieval across multiple supported document formats.

## 4. Environment Setup

Run all commands from the project root directory.

Python 3.11 and the project's backend dependencies are required.

If a virtual environment has not already been created:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
```

The document parsing and machine learning dependencies required by the backend must also be available.

The initial execution may download pretrained embedding and Cross-Encoder models. Internet access may therefore be required for the first run.

A Hugging Face token is optional for public model downloads but may improve download rate limits.

## 5. Isolated Evaluation Environment

The evaluation framework uses:

- In-memory SQLite for relational data and document authorization.
- In-memory Qdrant for vector storage.
- FastAPI TestClient for authentication and document ingestion.
- The existing backend document parsing, chunking, embedding, and retrieval implementations.

The benchmark creates a temporary evaluation environment, indexes the source documents, performs retrieval evaluation, and releases its resources after execution.

The environment does not require a running PostgreSQL server, a running Qdrant server, or a separately launched frontend.

The benchmark does not evaluate LLM-generated answers and does not require LLM generation requests.

## 6. Authorization

The retrieval quality benchmark uses the following evaluation identity:

| Attribute | Value |
|---|---|
| Role | `admin` |
| Department | `Executive` |
| Clearance Level | 3 |

This identity allows the benchmark to evaluate retrieval across the complete document collection, including the distractor documents.

The retrieval adapter uses the existing relational database document authorization service to obtain authorized document metadata before executing retrieval.

The authorization mapping associates each authorized document ID with its authoritative department and permission level.

The production retrieval service enforces:

- User clearance and department visibility constraints.
- Relational database document authorization.
- Exact document, department, and permission metadata consistency filters in Qdrant.
- Strict payload metadata validation before retrieved content is accepted.
- Fail-closed behavior when authorization metadata is missing, invalid, or inconsistent.

These requirements apply to keyword, semantic, hybrid RRF, and hybrid reranked retrieval.

Authorization filters remain active throughout the evaluation. The evaluation adapter does not bypass production authorization requirements.

The Executive-level benchmark measures retrieval quality across the full corpus. It is not a substitute for dedicated RBAC security testing.

Dedicated authorization and metadata consistency tests are implemented in `backend/tests/test_rbac_security.py`.

For the complete authorization architecture, refer to `docs/rbac-security.md`.

## 7. Running the Evaluation

### 7.1 Dataset Indexing Validation

```bash
python -m scripts.evaluation.dataset_loader
```

This command validates:

- Benchmark dataset definitions.
- Source document availability.
- Document ingestion and indexing.
- Document identifiers.
- Chunk metadata.
- Department and permission assignments.

### 7.2 Evidence Mapping Validation

```bash
python -m scripts.evaluation.evidence_mapper
```

This command maps manually annotated evidence to the indexed chunks using deterministic exact-text matching within the expected source document.

For evidence with an expected PDF page, at least one matching chunk must have the expected page metadata.

Multiple matching chunks are retained when overlapping chunks contain the same evidence.

The reference dataset achieved complete mapping coverage for all 40 evidence labels.

### 7.3 Smoke Benchmark

```bash
python -m scripts.evaluation.benchmark_runner --smoke
```

The smoke benchmark evaluates three representative questions using all four retrieval strategies.

Each question-strategy combination is measured twice, resulting in:

- 12 question-strategy evaluations.
- 24 measured retrieval calls.
- 12 warm-up retrieval calls.

Use this mode to verify the evaluation pipeline before executing the complete benchmark.

### 7.4 Full Benchmark

```bash
python -m scripts.evaluation.benchmark_runner
```

The full benchmark evaluates all 30 questions using all four retrieval strategies.

Each question-strategy combination is measured five times, resulting in:

- 120 question-strategy evaluations.
- 600 measured retrieval calls.
- 12 warm-up retrieval calls.

### 7.5 Command-line Help

```bash
python -m scripts.evaluation.benchmark_runner --help
```

## 8. Evaluation Configuration

The benchmark configuration is defined in `benchmark.json`.

| Parameter | Value |
|---|---:|
| Top K | 10 |
| Hybrid Candidate Limit | 20 |
| Recall Cutoff | 5 |
| MRR Cutoff | 10 |
| Measured Runs per Question and Strategy | 5 |
| Target MRR@10 | 0.70 |

The hybrid candidate limit is validated against the existing production retrieval implementation.

The evaluation-only `hybrid_rrf` strategy disables Cross-Encoder reranking through an internal retrieval service parameter.

The production default remains unchanged, with reranking enabled for hybrid retrieval.

## 9. Evaluation Metrics

### Recall@5

The proportion of annotated relevant chunks retrieved within the first five results.

### MRR@10

The mean reciprocal rank of the first relevant chunk within the first ten results.

Questions without a relevant chunk in the first ten results receive a reciprocal rank of zero.

### Evidence Recall@5

The proportion of required evidence labels covered by at least one matching chunk within the first five results.

This metric distinguishes missing information from missing redundant chunks that contain overlapping evidence.

### Hit Rate@5

The proportion of questions with at least one relevant chunk in the first five results.

### Complete Evidence Rate@5

The proportion of questions for which every required evidence label is covered within the first five results.

### Retrieval Latency

Retrieval latency is measured at the production retrieval service boundary.

Reported statistics include:

- Mean latency.
- Median latency (P50).
- 95th-percentile latency (P95).
- Minimum and maximum latency.

SQL authorization latency is measured separately.

### Ranking Stability

Ranking stability measures whether repeated retrieval calls for the same question and strategy produce identical ordered chunk identifiers.

## 10. Measurement Methodology

Each strategy receives three warm-up calls before formal measurement.

Warm-up samples are excluded from reported retrieval latency statistics to avoid including initial model-loading overhead.

Strategies are executed in a deterministic rotating order to reduce fixed execution-order bias.

Retrieval quality is calculated using the first measured ranking for each question-strategy combination.

Quality metrics are macro-averaged across questions.

Latency statistics are calculated from all individual measured retrieval samples, rather than from question-level averages.

Repeated rankings are compared to identify ranking instability.

The measured retrieval latency excludes HTTP transport, authentication, SQL authorization, document ingestion, and LLM generation.

## 11. Automated Tests

### Metric Unit Tests

```bash
python -m unittest scripts.evaluation.test_metrics -v
```

The 18 metric unit tests validate retrieval metric calculations, evidence coverage, aggregation, percentile calculations, and invalid input handling.

### Retrieval Adapter Regression Tests

```bash
python -m unittest scripts.evaluation.test_retrieval_adapter -v
```

The eight retrieval adapter tests verify:

- Authorization constraints across retrieval strategies.
- Rejection of missing authorization metadata.
- Empty authorization handling.
- RRF execution without Cross-Encoder invocation.
- Cross-Encoder invocation for reranked retrieval.
- Preservation of default hybrid retrieval behavior.
- Unchanged keyword and semantic retrieval behavior.

### RBAC Security Tests

```bash
python -m unittest backend.tests.test_rbac_security -v
```

The 17 RBAC security tests cover:

- Authentication and role-based access boundaries.
- Department and clearance restrictions.
- Document upload, listing, retrieval, and citation authorization.
- Conversation ownership and isolation.
- Authorization of retrieved content supplied to the LLM.
- Citation availability following document permission changes.
- Cross-store authorization metadata consistency.

The suite includes 74 metadata fault injection subcases across production retrieval, debug retrieval, citation preview, and LLM context construction.

### Document Lifecycle Tests

```bash
python -m unittest backend.tests.test_document_lifecycle -v
```

The six document lifecycle tests cover:

- Permission updates across all document chunks.
- Permission update rollback after a simulated failure.
- Fail-closed behavior when permission rollback fails.
- Preservation of current authorization metadata during reindexing.
- Reindex failure and retry.
- Partial vector deletion failure and retry.

### Complete Backend Regression Suite

```bash
python -m unittest discover -s backend/tests -p "test_*.py" -v
```

### Complete Evaluation Regression Suite

```bash
python -m unittest discover -s scripts/evaluation -p "test_*.py" -v
```

### Final Regression Results

The final Sprint 5 implementation passed all 81 automated tests.

| Test Suite | Passed |
|---|---:|
| Existing Backend Regression Tests | 32/32 |
| RBAC Security Tests | 17/17 |
| Document Lifecycle Tests | 6/6 |
| Metric Unit Tests | 18/18 |
| Retrieval Adapter Regression Tests | 8/8 |
| **Total** | **81/81** |

The backend and evaluation suites contain 55 and 26 tests respectively.

All 81 tests also passed when executed together in a single Python process.

The 74 metadata fault injection subcases are included within the RBAC security suite and are not additional standalone tests.

Some failure recovery tests intentionally trigger backend exceptions. Expected exception logs do not indicate test failure when the corresponding assertions pass.

### Production and Debug Retrieval Diagnostics

```bash
python -m scripts.evaluation.check_retrieval_parity
```

This diagnostic compares production and debug retrieval rankings.

The two implementations may produce different rankings. The formal benchmark therefore uses the production retrieval service rather than reconstructing retrieval results from the debug endpoint.

Exact production and debug ranking parity is not a requirement for the completed retrieval benchmark.

## 12. Result Export

Benchmark results are automatically exported to:

```text
scripts/evaluation/results/
```

Full benchmark files use the following naming convention:

```text
benchmark_<UTC timestamp>.json
```

Smoke benchmark files use:

```text
smoke_<UTC timestamp>.json
```

Each report contains:

- Benchmark configuration.
- Execution environment.
- Dataset statistics.
- Document ID mappings and chunk catalog.
- Evaluation methodology.
- Warm-up measurements.
- Overall metrics.
- Category-level metrics.
- Per-question metrics.
- Ground truth chunk identifiers and evidence groups.
- Raw retrieval rankings and latency samples.
- Execution timing.

Document and chunk identifiers may change when the dataset is re-indexed. Ground truth mappings are therefore generated dynamically for each benchmark run.

### Official Benchmark Artifacts

Two official benchmark reports are retained in version control:

| Report | File |
|---|---|
| Pre-security-fix Baseline | `results/benchmark_20261204T000215873424Z.json` |
| Final Post-security-fix Benchmark | `results/benchmark_20261204T115547500876Z.json` |

The baseline report preserves the original experimental results.

The final report represents the evaluated retrieval implementation following Sprint 5 security hardening.

The repository's `.gitignore` excludes generated benchmark JSON files by default, with explicit exceptions for these two official reports.

Temporary smoke reports and subsequent local benchmark outputs should remain untracked unless intentionally selected as official evaluation artifacts.

Do not overwrite the official reports when conducting new experiments.

## 13. Reference Benchmark Results

The baseline and final post-security-fix full benchmarks were completed on December 4, 2026.

Both experiments used the same benchmark configuration, eight documents, 146 indexed chunks, 30 evaluation questions, and 40 evidence labels.

The following table presents the final post-security-fix results.

| Strategy | Recall@5 | MRR@10 | Evidence Recall@5 | Mean Latency (ms) | P95 Latency (ms) |
|---|---:|---:|---:|---:|---:|
| Keyword | 0.9333 | 0.7676 | 0.9333 | 24.824 | 26.487 |
| Semantic | 0.9167 | 0.8437 | 0.9333 | 8.792 | 10.574 |
| Hybrid RRF | 0.9333 | 0.8917 | 0.9500 | 33.574 | 35.174 |
| Hybrid Reranked | 1.0000 | 0.9111 | 1.0000 | 94.558 | 104.571 |

Hybrid retrieval with Cross-Encoder reranking achieved the highest overall MRR@10 and complete annotated evidence coverage within the first five results.

The measured MRR@10 of 0.9111 exceeded the project target of 0.70.

### Security Hardening Re-validation

Independent verification recalculated retrieval quality metrics from all 1,200 measured retrieval samples across the baseline and final benchmark reports.

| Validation | Result |
|---|---|
| Baseline Retrieval Samples | 600/600 verified |
| Final Retrieval Samples | 600/600 verified |
| Per-question Quality Metric Consistency | 120/120 |
| Evidence Metadata Profile Consistency | 120/120 |
| Within-run Ranking Stability | 100% in both runs |
| Observed Retrieval Quality Regression | None |
| Exact Cross-run Chunk Ranking Identity | Not verified |

All five retrieval quality metrics remained unchanged across all 120 question-strategy combinations.

The final hybrid reranked mean retrieval latency increased from 88.845 ms to 94.558 ms, an observed difference of approximately 6.43%.

This difference does not establish the isolated causal performance cost of the security changes.

For detailed findings, baseline case studies, security hardening comparisons, and limitations, refer to `BENCHMARK_REPORT.md`.

## 14. Limitations

- The benchmark represents a limited collection of enterprise-style documents and manually annotated questions.
- Ground truth identifies known relevant evidence rather than exhaustively labeling every potentially relevant chunk.
- Retrieval quality does not directly measure generated answer correctness.
- Local in-memory latency measurements do not represent production deployment performance.
- Executive-level retrieval evaluation does not replace dedicated access-control testing.
- Ranking stability within one benchmark run does not guarantee reproducibility across different hardware, software versions, or model versions.
- Production and debug retrieval rankings are not guaranteed to be identical.
- Exact cross-run chunk ranking identity was not verified because exported source metadata signatures were not unique.
- Matching evidence metadata profiles do not establish identical chunk content across independent indexing runs.
- Before/after latency differences do not isolate the causal performance overhead of individual security mechanisms.
- Isolated security and lifecycle tests do not establish production database concurrency guarantees, crash recovery, or production identity provider security.
- Historical conversation answers are not retroactively redacted when document permissions change.


## 15. Maintenance Guidelines

When extending the benchmark:

- Preserve the existing production retrieval and authorization behavior.
- Add source documents and evidence annotations to the benchmark definition.
- Validate document indexing and evidence mapping before executing the full benchmark.
- Avoid hardcoding runtime document or chunk identifiers.
- Preserve raw measurements for independent result verification.
- Document changes to the dataset, model configuration, retrieval parameters, and execution environment.
- Avoid tuning retrieval parameters exclusively against the existing evaluation questions.
- Preserve authoritative document metadata authorization and strict cross-store consistency validation.
- Do not introduce evaluation-only authorization bypasses.
- Re-run security and lifecycle regression tests when modifying document authorization, retrieval filters, citation access, or document lifecycle behavior.
- Retain official baseline and final benchmark artifacts without overwriting historical results.
- Document benchmark configuration changes before comparing results across experiments.
- Consider exporting stable content fingerprints in future benchmark versions to support exact cross-run chunk comparisons.

The benchmark should remain an evaluation framework rather than an alternative production retrieval implementation.

## 16. Conversation Relevance Filtering

### 16.1 Filtering Policy

Conversation answer generation applies a relevance filter after authorized hybrid retrieval and cross-encoder reranking.

The current configuration is:

| Parameter | Value |
|---|---|
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Maximum retrieved context chunks | 5 |
| Minimum relevance score | -5.0 |
| Threshold comparison | Inclusive |
| Non-finite scores | Excluded |
| Minimum retained context chunks | 0 |
| Filtering scope | Conversation answer generation only |

Only results with finite scores greater than or equal to -5.0 are retained.

The filter preserves retrieval ordering and constructs both LLM context and citations from the same retained results.

If no results qualify, the application skips LLM generation and persists an insufficient-evidence assistant message with an empty citation list.

Search-only retrieval, debug retrieval, document authorization, and the four benchmark retrieval strategies remain unchanged.

### 16.2 Threshold Calibration

Run the threshold analysis from the repository root:

```bash
python -m scripts.evaluation.analyze_relevance_threshold
```

The analysis evaluates candidate thresholds against the original 30-question benchmark using hybrid retrieval with cross-encoder reranking and a maximum of five retrieved chunks per question.

The reported metrics include chunk recall, reciprocal rank, evidence coverage, complete evidence coverage, retained context size, labeled precision, and queries returning no results.

### 16.3 Supplemental Validation

Run the supplemental validation:

```bash
python -m scripts.evaluation.validate_relevance_threshold
```

This validation evaluates 10 additional answerable questions and 15 provisional no-answer candidates using the same isolated document collection.

Both scripts use the existing authorized retrieval pipeline and isolated evaluation environment. They do not modify the production document collection or overwrite the official benchmark JSON artifacts.

### 16.4 Final Threshold Validation Results

| Metric | Result at threshold -5.0 |
|---|---:|
| Original benchmark questions | 30 |
| Supplemental answerable questions | 10 |
| Original benchmark evidence recall | 100% |
| Supplemental evidence coverage | 100% |
| Answerable questions with evidence loss | 0/40 |
| Original benchmark context reduction | 27.33% |
| Supplemental context reduction | 22.00% |
| Combined retained chunks | 148/200 |
| Combined context reduction | 26.00% |
| Average retained chunks per answerable question | 3.70 |
| No-answer candidates returning no context | 8/15 |

The selected threshold achieved the largest context reduction among the tested calibration thresholds that preserved all labeled relevant chunks and evidence without producing empty results for answerable benchmark questions.

### 16.5 Regression Tests

Run the dedicated conversation relevance tests:

```bash
python -m unittest discover -s backend/tests -p "test_conversation_relevance.py" -v
```

The six dedicated tests cover threshold boundaries, non-finite scores, context and citation consistency, insufficient-evidence handling, persistence, and preservation of search-only behavior.

The retrieval adapter regression suite additionally verifies preservation of ranked retrieval scores.

The final enhancement validation completed:

| Test suite | Result |
|---|---:|
| Backend | 61/61 passed |
| Evaluation | 27/27 passed |
| Unified Python regression | 88/88 passed |
| Frontend | 67/67 passed |
| Total automated tests | 155/155 passed |
| Metadata security subcases | 74/74 passed |

The metadata security subcases are included within the backend tests and are not counted as additional standalone tests.

### 16.6 Interpretation and Maintenance

- The threshold is calibrated for the current cross-encoder model and its raw output scores. These scores are not calibrated relevance probabilities.
- Negative scores do not necessarily indicate irrelevant evidence.
- Evidence retention is an observed result within the evaluated dataset, not a general guarantee.
- Unlabeled chunks are not necessarily irrelevant.
- Context reduction measures chunk counts rather than token usage, generation latency, or API cost.
- The supplemental questions are not a strictly independent held-out dataset.
- No-answer candidate rejection measures empty retained context, not comprehensive answerability classification.
- Review of retrieved excerpts does not establish the absence of an answer throughout the entire document collection.
- The insufficient-evidence fallback is currently written in English.
- Recalibrate the threshold when changing the reranker, score activation, chunking strategy, retrieval configuration, or document distribution.

See the conversation relevance filtering addendum in `BENCHMARK_REPORT.md` for the detailed experimental findings.