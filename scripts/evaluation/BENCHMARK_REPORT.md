# Enterprise RAG Knowledge Assistant — Retrieval Benchmark Report

**Project:** Enterprise RAG Knowledge Assistant

**Milestone:** Sprint 5

**Task:** ERAG-34 — Evaluation Benchmarking

**Evaluation Date:** December 4, 2026

**Benchmark Version:** 2.0

**Status:** Completed — Final Post-Security-Hardening Validation Passed

---

## 1. Executive Summary

This report presents a quantitative evaluation of the retrieval pipeline implemented in the Enterprise RAG Knowledge Assistant, including its final validation following Sprint 5 security hardening.

Four retrieval strategies were evaluated:

1. BM25 keyword retrieval.
2. Dense semantic retrieval.
3. Hybrid retrieval using Reciprocal Rank Fusion (RRF).
4. Hybrid retrieval followed by Cross-Encoder reranking.

The benchmark consisted of eight documents, 146 indexed chunks, 30 evaluation questions, and 40 manually annotated evidence labels.

Two full benchmark runs were completed: a pre-security-fix baseline and a final post-security-fix benchmark. Each run evaluated 120 question-strategy combinations, with 600 measured retrieval calls and 12 additional warm-up calls.

Hybrid retrieval with Cross-Encoder reranking achieved the strongest overall retrieval quality in both experiments.

The final post-security-fix benchmark achieved:

| Metric | Result |
|---|---:|
| Recall@5 | 100.00% |
| MRR@10 | 91.11% |
| Evidence Recall@5 | 100.00% |
| Complete Evidence Rate@5 | 100.00% |
| Mean Retrieval Latency | 94.558 ms |
| P50 Retrieval Latency | 92.768 ms |
| P95 Retrieval Latency | 104.571 ms |
| Ranking Stability | 100.00% |

The final retrieval pipeline exceeded the predefined project target of MRR@10 >= 0.70.

Following the introduction of cross-store authorization metadata consistency checks, all five retrieval quality metrics remained unchanged across all 120 question-strategy combinations.

Independent verification successfully recalculated retrieval quality metrics from 1,200 measured samples across both benchmark reports. The final implementation also passed 81 automated regression tests, including 17 RBAC security tests and six document lifecycle tests.

The observed mean retrieval latency of the hybrid reranked strategy increased from 88.845 ms to 94.558 ms, representing an increase of approximately 6.43%. This is an observed difference between two local benchmark runs rather than an isolated causal measurement of security overhead.

The results support the use of hybrid retrieval with Cross-Encoder reranking as the default retrieval strategy for the conversational RAG pipeline within the evaluated environment.

However, limitations remain regarding distractor documents, dataset scale, cross-run chunk identity verification, production deployment performance, and the distinction between retrieval quality and generated answer accuracy.

## 2. Evaluation Objectives

The evaluation was designed to address the following research questions:

- RQ1: How do keyword and semantic retrieval compare in retrieval quality and computational performance?
- RQ2: Does combining keyword and semantic retrieval improve overall ranking quality?
- RQ3: Does Cross-Encoder reranking provide additional improvements beyond Reciprocal Rank Fusion?
- RQ4: Can the retrieval pipeline recover all annotated evidence required to answer multi-evidence questions?
- RQ5: What additional computational cost is introduced by hybrid retrieval and reranking?
- RQ6: How effectively do the retrieval strategies distinguish relevant documents from intentionally included distractor documents?
- RQ7: Does the implemented retrieval pipeline satisfy the predefined project success criterion?

## 3. Evaluation Dataset

### 3.1 Document Collection

The benchmark includes eight documents representing enterprise policies, project documentation, employee handbooks, and administrative information.

| Document | Format | Department | Permission | Chunks |
|---|---|---|---|---:|
| Project Charter | PDF | Engineering | L2 | 18 |
| University of Indianapolis Staff Handbook | PDF | HR | L1 | 89 |
| Regular Employee Travel Policy | DOCX | General | L2 | 5 |
| Procurement Policy | DOCX | Finance | L2 | 6 |
| IT Security Policy | Markdown | IT | L2 | 6 |
| Employee Benefits | TXT | Global | L1 | 1 |
| Executive Travel Policy | DOCX | Executive | L3 | 6 |
| Sample Staff Handbook | PDF | HR | L1 | 15 |
| Total | | | | 146 |

The Executive Travel Policy and Sample Staff Handbook were intentionally included as distractor documents.

These documents contain information that is semantically or lexically similar to the target documents, allowing the benchmark to examine retrieval behavior when multiple documents discuss related topics.

### 3.2 Question Categories

The benchmark contains 30 questions distributed across five categories.

| Category | Questions | Percentage |
|---|---:|---:|
| Direct Fact | 10 | 33.33% |
| Semantic Paraphrase | 8 | 26.67% |
| Multi-evidence | 5 | 16.67% |
| Distractor Disambiguation | 4 | 13.33% |
| Table Lookup | 3 | 10.00% |
| Total | 30 | 100.00% |

Direct fact questions evaluate retrieval of explicitly stated information.

Semantic paraphrase questions evaluate retrieval when the wording of a question differs from the terminology used in the source document.

Multi-evidence questions require multiple pieces of information to construct a complete answer.

Distractor disambiguation questions evaluate retrieval when similar information appears in documents with different contexts or applicability.

Table lookup questions evaluate retrieval of information preserved from structured document tables.

### 3.3 Ground Truth Construction

Each evaluation question contains an expected answer and one or more manually annotated evidence labels.

Evidence annotations identify the expected source document and supporting text. PDF evidence may additionally include an expected page number.

After document ingestion, the evidence mapping module identifies indexed chunks containing the exact annotated evidence text within the expected source document.

Multiple matching chunks are retained when overlapping chunks contain the same evidence.

For evidence with an expected PDF page, at least one matching chunk must contain the expected page metadata.

The reference benchmark achieved the following mapping results:

| Validation | Result |
|---|---:|
| Fully Mapped Questions | 30/30 |
| Matched Evidence Labels | 40/40 |
| Evidence Mapping Coverage | 100% |
| PDF Evidence with Expected Page Match | 14/14 |
| Unmatched Evidence Labels | 0 |
| Unresolved Page Mismatches | 0 |

The resulting ground truth is generated dynamically from the indexed dataset rather than relying on hardcoded runtime chunk identifiers.

## 4. Retrieval Strategies

### 4.1 Keyword Retrieval

Keyword retrieval uses BM25 to rank chunks according to lexical relevance.

This strategy serves as the traditional information retrieval baseline.

It is particularly useful when queries contain exact terminology, policy names, identifiers, or phrases appearing in the source documents.

### 4.2 Semantic Retrieval

Semantic retrieval uses dense vector embeddings to represent queries and indexed document chunks.

Relevant chunks are retrieved according to vector similarity.

This strategy is intended to capture semantic relationships even when the query and source document use different wording.

### 4.3 Hybrid Retrieval with RRF

Hybrid retrieval combines keyword and semantic retrieval rankings using Reciprocal Rank Fusion.

For a candidate chunk, the fusion score is calculated from its positions in the individual retrieval rankings.

The production retrieval implementation uses an RRF constant of 60.

This strategy evaluates the contribution of combining lexical and semantic retrieval without Cross-Encoder reranking.

### 4.4 Hybrid Retrieval with Cross-Encoder Reranking

The final strategy applies Cross-Encoder reranking to the hybrid candidate set.

The Cross-Encoder jointly evaluates the query and candidate chunk content to estimate relevance.

Candidates are reordered according to their reranking scores before the final results are returned.

This strategy represents the retrieval architecture used by the production conversational RAG pipeline.

### 4.5 Implementation Consistency

All four strategies use the existing production retrieval service.

An internal `enable_rerank` parameter allows the benchmark to evaluate RRF independently of Cross-Encoder reranking.

The default production behavior remains unchanged.

No additional public API search modes or frontend modifications were introduced for the benchmark.

## 5. Experimental Methodology

### 5.1 Evaluation Environment

The benchmark was executed locally using an isolated evaluation environment.

| Component | Configuration |
|---|---|
| Hardware | Apple M2 Pro, 16 GB memory |
| Python | 3.11 |
| Relational Database | In-memory SQLite |
| Vector Database | In-memory Qdrant |
| Document Ingestion | Existing FastAPI backend |
| Retrieval | Existing production retrieval service |
| Evaluation Identity | Executive administrator |
| Clearance Level | L3 |

The environment uses the existing document parsing, chunking, embedding, authorization, and retrieval implementations.

The benchmark does not require a separately deployed frontend, PostgreSQL server, or Qdrant server.

### 5.2 Authorization

The evaluation uses an Executive administrator identity to permit retrieval across the complete document collection.

The existing document authorization service determines which document identifiers may be accessed.

Authorization constraints remain active during retrieval.

The benchmark therefore evaluates retrieval quality without bypassing the existing document access-control mechanism.

However, Executive-level retrieval evaluation does not replace dedicated RBAC security testing.

### 5.3 Experimental Configuration

| Parameter | Value |
|---|---:|
| Retrieved Results (Top K) | 10 |
| Hybrid Candidate Limit | 20 |
| RRF Constant | 60 |
| Recall Cutoff | 5 |
| MRR Cutoff | 10 |
| Warm-up Runs per Strategy | 3 |
| Measured Runs per Question and Strategy | 5 |
| Target MRR@10 | 0.70 |

### 5.4 Execution Procedure

The evaluation follows these steps:

1. Initialize an isolated evaluation environment.
2. Index all eight benchmark documents.
3. Validate document and chunk metadata.
4. Map annotated evidence to indexed chunks.
5. Validate ground truth coverage.
6. Execute three warm-up calls per retrieval strategy.
7. Evaluate all 30 questions using all four strategies.
8. Repeat each question-strategy combination five times.
9. Calculate retrieval quality and latency metrics.
10. Validate and export the complete experimental results.
11. Release the evaluation environment.

A deterministic rotating strategy order is used to reduce fixed execution-order bias.

### 5.5 Warm-up and Latency Measurement

Initial model-loading overhead is excluded from formal retrieval latency measurements.

Each retrieval strategy receives three warm-up calls before measured execution begins.

Retrieval latency is measured at the production retrieval service boundary.

SQL authorization latency is recorded separately.

The reported retrieval latency excludes:

- Initial model-loading overhead.
- Document ingestion and indexing.
- HTTP transport and response serialization.
- Authentication and SQL authorization.
- LLM answer generation.

Quality metrics are calculated using the first measured ranking for each question-strategy combination.

Latency statistics are calculated from all individual measured samples.

Repeated rankings are compared to identify ranking instability.

### 5.6 Experimental Scale

| Measurement | Per Strategy | Total |
|---|---:|---:|
| Evaluated Questions | 30 | 120 |
| Measured Retrieval Calls | 150 | 600 |
| Warm-up Calls | 3 | 12 |
| Total Retrieval Calls | 153 | 612 |

## 6. Evaluation Metrics

### 6.1 Recall@5

Recall@5 measures the proportion of annotated relevant chunks retrieved within the first five results.

For each question:

Recall@5 = Number of relevant chunks retrieved in Top 5 / Total number of annotated relevant chunks.

This metric evaluates retrieval completeness at the chunk level.

### 6.2 Mean Reciprocal Rank at 10 (MRR@10)

MRR@10 measures how highly the first relevant chunk is ranked.

The reciprocal rank is calculated as the inverse of the first relevant result's position.

If no relevant chunk appears within the first ten results, the reciprocal rank is zero.

MRR@10 is the mean reciprocal rank across all evaluated questions.

### 6.3 Evidence Recall@5

Evidence Recall@5 measures the proportion of required evidence labels covered by at least one matching chunk within the first five results.

Unlike chunk-level recall, this metric does not require retrieval of every redundant chunk containing the same evidence.

It is particularly useful for RAG systems because answer generation depends on obtaining the required information rather than retrieving every overlapping representation of that information.

### 6.4 Hit Rate@5

Hit Rate@5 measures the proportion of questions with at least one relevant chunk retrieved within the first five results.

### 6.5 Complete Evidence Rate@5

Complete Evidence Rate@5 measures the proportion of questions for which every required evidence label is covered within the first five results.

### 6.6 Retrieval Latency

Retrieval latency is reported using the mean, median (P50), 95th percentile (P95), minimum, and maximum of measured retrieval durations.

Each strategy contributes 150 individual latency samples.

### 6.7 Ranking Stability

Ranking stability measures the proportion of questions for which repeated retrieval calls produce identical ordered chunk identifiers.

All retrieval quality metrics are macro-averaged across questions.

## 7. Overall Experimental Results

> **Experimental scope:** Sections 7–11 describe the original pre-security-fix reference benchmark. These results are retained as the historical baseline for the retrieval strategy comparison, ablation study, category-level analysis, representative case studies, and distractor analysis. The final post-security-fix results and independent before/after comparison are presented in Section 12.1.

### 7.1 Retrieval Quality

| Strategy | Recall@5 | MRR@10 | Evidence Recall@5 |
|---|---:|---:|---:|
| Keyword | 0.9333 | 0.7676 | 0.9333 |
| Semantic | 0.9167 | 0.8437 | 0.9333 |
| Hybrid RRF | 0.9333 | 0.8917 | 0.9500 |
| Hybrid Reranked | **1.0000** | **0.9111** | **1.0000** |

Hybrid retrieval with Cross-Encoder reranking achieved the highest overall score across all three primary retrieval quality metrics.

The final strategy recovered all annotated relevant chunks and covered all required evidence labels within the first five results for every benchmark question.

### 7.2 Project Success Criterion

The predefined project success criterion was MRR@10 ≥ 0.70.

| Strategy | MRR@10 | Target Achieved |
|---|---:|---|
| Keyword | 0.7676 | Yes |
| Semantic | 0.8437 | Yes |
| Hybrid RRF | 0.8917 | Yes |
| Hybrid Reranked | 0.9111 | Yes |

All four retrieval strategies exceeded the predefined target.

The production hybrid reranked strategy exceeded the target by 0.2111, equivalent to 21.11 percentage points.

### 7.3 Retrieval Latency

All latency values are reported in milliseconds.

| Strategy | Mean | P50 | P95 |
|---|---:|---:|---:|
| Keyword | 22.560 | 22.434 | 24.304 |
| Semantic | 6.534 | 6.009 | 8.150 |
| Hybrid RRF | 28.892 | 28.499 | 30.627 |
| Hybrid Reranked | 88.845 | 87.804 | 100.799 |

Semantic retrieval achieved the lowest measured retrieval latency.

Hybrid retrieval introduced additional computational cost because both keyword and semantic retrieval were executed.

Cross-Encoder reranking introduced a further increase in latency while improving overall retrieval quality.

### 7.4 Ranking Stability

All four retrieval strategies achieved 100% ranking stability within the reference benchmark run.

For each question-strategy combination, the five repeated retrieval calls returned identical ordered chunk identifiers.

This demonstrates ranking consistency within the evaluated environment but does not establish reproducibility across different hardware, software versions, or model versions.

## 8. Ablation Study

The four-strategy comparison enables separate examination of hybrid fusion and Cross-Encoder reranking.

### 8.1 Contribution of Hybrid Fusion

| Metric | Keyword | Semantic | Hybrid RRF |
|---|---:|---:|---:|
| Recall@5 | 0.9333 | 0.9167 | 0.9333 |
| MRR@10 | 0.7676 | 0.8437 | 0.8917 |
| Evidence Recall@5 | 0.9333 | 0.9333 | 0.9500 |

Compared with keyword retrieval, hybrid RRF improved MRR@10 by approximately 12.41 percentage points.

Compared with semantic retrieval, hybrid RRF improved MRR@10 by approximately 4.80 percentage points.

The results indicate that combining lexical and semantic rankings improves overall ranking quality on the evaluated dataset.

However, hybrid fusion does not improve every individual question.

### 8.2 Contribution of Cross-Encoder Reranking

| Metric | Hybrid RRF | Hybrid Reranked | Change |
|---|---:|---:|---:|
| Recall@5 | 93.33% | 100.00% | +6.67 pp |
| MRR@10 | 89.17% | 91.11% | +1.94 pp |
| Evidence Recall@5 | 95.00% | 100.00% | +5.00 pp |
| Mean Latency | 28.892 ms | 88.845 ms | +59.953 ms |

Percentage-point differences are calculated from the reported rounded values.

Cross-Encoder reranking improved all three primary retrieval quality metrics.

Its largest observed contribution was improved retrieval completeness and evidence coverage.

The additional computational cost was approximately 60 milliseconds per retrieval request in the evaluated environment.

### 8.3 Quality–Latency Trade-off

Cross-Encoder reranking increased mean retrieval latency by approximately 3.08 times relative to hybrid RRF.

Despite this relative increase, the absolute mean retrieval latency remained below 100 milliseconds.

The results support the use of hybrid retrieval with reranking for conversational RAG workloads where evidence completeness is prioritized over minimum retrieval latency.

Semantic retrieval remains a useful alternative when low retrieval latency is the primary objective.

These conclusions apply to the evaluated dataset and local execution environment.

## 9. Category-level Analysis

The benchmark evaluates retrieval across five question categories with different information requirements.

The results demonstrate that retrieval strategies have different strengths depending on the query type.

### 9.1 Direct Fact Questions

Keyword retrieval remains competitive for questions involving explicitly stated facts and exact terminology.

This demonstrates the continued value of lexical retrieval within the hybrid architecture.

### 9.2 Semantic Paraphrase Questions

Semantic retrieval and hybrid retrieval improve performance on questions whose wording differs from the source document terminology.

Hybrid reranking achieved an MRR@10 of 1.0 for this category.

### 9.3 Multi-evidence Questions

Multi-evidence questions demonstrate the importance of evaluating information completeness in addition to the rank of the first relevant result.

A strategy may achieve a high reciprocal rank while failing to retrieve all evidence required for a complete answer.

Cross-Encoder reranking achieved complete annotated evidence coverage for this category.

### 9.4 Distractor Disambiguation Questions

The retrieval strategies successfully recovered the annotated target evidence for many questions involving similar documents.

However, distractor chunks remained present among highly ranked results.

This indicates that retrieving relevant evidence and excluding contextually inappropriate evidence are separate evaluation objectives.

### 9.5 Table Lookup Questions

Semantic retrieval, hybrid RRF, and hybrid reranked retrieval achieved an MRR@10 of 1.0 for the three table lookup questions.

These results indicate that the existing document parsing and retrieval pipeline preserved and recovered the annotated information required by the evaluated table questions.

The small number of questions in this category limits broader conclusions about table understanding.

Complete numerical category-level results are available in the reference JSON report.

## 10. Representative Case Studies

### 10.1 H03 — Semantic Retrieval and Paraphrased Queries

Question:

> Can I smoke in my car while parked on the University of Indianapolis campus?

| Strategy | First Relevant Rank |
|---|---:|
| Keyword | 9 |
| Semantic | 1 |
| Hybrid RRF | 1 |
| Hybrid Reranked | 1 |

Keyword retrieval ranked the relevant chunk outside the first five results.

Semantic retrieval successfully ranked the relevant chunk first.

This case illustrates how semantic retrieval can recover relevant information when lexical retrieval produces a weaker ranking.

### 10.2 H04 — Overlapping Evidence and Chunk Recall

The annotated evidence for H04 appears in two overlapping chunks.

| Strategy | Relevant Chunk Ranks |
|---|---|
| Keyword | 1, 2 |
| Semantic | 2 |
| Hybrid RRF | 1, 10 |
| Hybrid Reranked | 1, 2 |

Semantic retrieval achieved a chunk Recall@5 of 0.5 but an Evidence Recall@5 of 1.0.

Although only one of the two relevant chunks was retrieved, that chunk contained the required evidence.

This case demonstrates that chunk-level recall can underestimate actual information coverage when multiple chunks contain redundant evidence.

### 10.3 C03 — Contribution of Cross-Encoder Reranking

Question:

> What development methodology does the Enterprise RAG Knowledge Assistant project follow?

| Strategy | First Relevant Rank |
|---|---|
| Keyword | 3 |
| Semantic | Not in Top 10 |
| Hybrid RRF | 6 |
| Hybrid Reranked | 3 |

Hybrid RRF ranked the relevant chunk sixth, outside the Recall@5 evaluation cutoff.

Cross-Encoder reranking moved the relevant chunk to third position.

This case demonstrates how reranking can improve the final candidate ordering after hybrid fusion.

### 10.4 T03 — Multi-evidence Retrieval

Question:

> How far in advance must a regular employee obtain travel approval, and when must the expense report be submitted after returning?

The question requires two distinct pieces of evidence.

| Strategy | Relevant Chunk Ranks | Evidence Recall@5 |
|---|---|---:|
| Keyword | 6 | 0.0 |
| Semantic | 1, 3 | 1.0 |
| Hybrid RRF | 1, 10 | 0.5 |
| Hybrid Reranked | 1, 4 | 1.0 |

Hybrid RRF achieved a reciprocal rank of 1.0 because one relevant chunk appeared first.

However, the second required evidence chunk appeared tenth, resulting in incomplete evidence coverage within the first five results.

Cross-Encoder reranking moved the second relevant chunk to fourth position.

This case demonstrates why MRR alone is insufficient for evaluating retrieval quality in multi-evidence RAG applications.

## 11. Distractor Document Analysis

### 11.1 Distractor Retrieval Frequency

The benchmark includes two intentionally selected distractor documents.

The following table counts distractor chunks appearing within the first five results across the 30 question rankings used for quality evaluation.

| Strategy | Executive Travel | Sample Handbook | Total |
|---|---:|---:|---:|
| Keyword | 3 | 3 | 6 |
| Semantic | 15 | 7 | 22 |
| Hybrid RRF | 9 | 4 | 13 |
| Hybrid Reranked | 12 | 1 | 13 |

Cross-Encoder reranking reduced the number of retrieved Sample Handbook chunks but increased the number of retrieved Executive Travel Policy chunks relative to hybrid RRF.

Consequently, the total number of distractor chunks remained unchanged between the two hybrid strategies.

These counts measure retrieval of designated distractor documents rather than exhaustive retrieval precision.

### 11.2 T01 — Contextual Applicability

Question:

> What is the international accommodation reimbursement limit for non-executive employees?

The hybrid reranked strategy retrieved the correct Regular Employee Travel Policy evidence at rank two.

However, a chunk from the Executive Travel Policy appeared at rank one.

This demonstrates that a retrieval strategy can achieve complete evidence coverage while still returning highly ranked information with an inappropriate policy context.

The generation stage must therefore distinguish between policies that apply to different employee groups.

### 11.3 Security Interpretation

The retrieval of Executive Travel Policy chunks does not constitute an authorization violation in this benchmark.

The evaluation identity has Executive-level access and is authorized to retrieve those documents.

The observed issue concerns contextual relevance and policy applicability rather than access-control enforcement.

Dedicated RBAC tests are required to verify that users without the appropriate clearance cannot retrieve restricted documents.

## 12. Result Validation and Reliability

The evaluation framework validates document indexing, chunk metadata, evidence mappings, retrieval identifiers, question coverage, latency sample counts, and metric ranges.

The final implementation was validated through automated regression testing, security fault injection, document lifecycle failure recovery testing, and independent benchmark result verification.

### Automated Regression Testing

All 81 automated tests passed in a single Python process, with no failures or errors.

| Test Suite | Result |
|---|---:|
| Existing Backend Regression Tests | 32/32 passed |
| RBAC Security Tests | 17/17 passed |
| Document Lifecycle Tests | 6/6 passed |
| Evaluation Metric Unit Tests | 18/18 passed |
| Retrieval Adapter Regression Tests | 8/8 passed |
| **Total Automated Tests** | **81/81 passed** |

The RBAC security tests additionally covered 74 metadata fault injection subcases across production retrieval, debug retrieval, citation preview, and LLM context construction.

These subcases are included within the automated test suite and are not counted as additional standalone tests.

### 12.1 Security Hardening and Benchmark Re-validation

Following the original reference benchmark, the Sprint 5 security audit identified a cross-store authorization metadata consistency issue.

The retrieval pipeline was strengthened to use authoritative relational database document metadata, grouped Qdrant metadata consistency filters, and strict payload validation before retrieved content is accepted.

The same consistency requirements were applied to citation preview and the retrieval path used for LLM context construction.

The retrieval algorithms, evaluation dataset, benchmark configuration, and evaluation identity remained unchanged.

A second full benchmark was executed to evaluate whether the security changes introduced retrieval quality regression.

#### Final Post-Security-Fix Retrieval Quality

| Strategy | Recall@5 | MRR@10 | Evidence Recall@5 | Hit Rate@5 | Complete Evidence Rate@5 |
|---|---:|---:|---:|---:|---:|
| Keyword | 0.9333 | 0.7676 | 0.9333 | 0.9333 | 0.9333 |
| Semantic | 0.9167 | 0.8437 | 0.9333 | 0.9333 | 0.9333 |
| Hybrid RRF | 0.9333 | 0.8917 | 0.9500 | 0.9667 | 0.9333 |
| Hybrid + Reranking | 1.0000 | 0.9111 | 1.0000 | 1.0000 | 1.0000 |

All four retrieval strategies continued to exceed the predefined MRR@10 target of 0.70.

All five quality metrics remained unchanged across all 120 question-strategy combinations, within the numerical tolerance used for independent verification.

#### Before and After Latency Comparison

All latency values are reported in milliseconds.

| Strategy | Baseline Mean | Final Mean | Mean Difference | Relative Difference |
|---|---:|---:|---:|---:|
| Keyword | 22.560 | 24.824 | +2.264 | +10.04% |
| Semantic | 6.534 | 8.792 | +2.258 | +34.56% |
| Hybrid RRF | 28.892 | 33.574 | +4.682 | +16.20% |
| Hybrid + Reranking | 88.845 | 94.558 | +5.713 | +6.43% |

| Strategy | Baseline P50 | Final P50 | Baseline P95 | Final P95 |
|---|---:|---:|---:|---:|
| Keyword | 22.434 | 24.760 | 24.304 | 26.487 |
| Semantic | 6.009 | 8.335 | 8.150 | 10.574 |
| Hybrid RRF | 28.499 | 33.293 | 30.627 | 35.174 |
| Hybrid + Reranking | 87.804 | 92.768 | 100.799 | 104.571 |

The final hybrid reranked strategy retained the strongest retrieval quality while maintaining a mean retrieval latency below 100 ms in the isolated evaluation environment.

The observed latency increases are consistent with additional authorization and metadata validation work. However, the experiment does not isolate the causal performance cost of individual security mechanisms from normal runtime variation.

These measurements exclude LLM answer generation latency and should not be interpreted as production end-to-end response times.

#### Final Hybrid Reranked Performance by Category

| Category | Questions | Recall@5 | MRR@10 | Evidence Recall@5 |
|---|---:|---:|---:|---:|
| Direct Fact | 10 | 1.0000 | 0.8583 | 1.0000 |
| Semantic Paraphrase | 8 | 1.0000 | 1.0000 | 1.0000 |
| Multi-evidence | 5 | 1.0000 | 0.8500 | 1.0000 |
| Distractor Disambiguation | 4 | 1.0000 | 0.8750 | 1.0000 |
| Table Lookup | 3 | 1.0000 | 1.0000 | 1.0000 |
| **Overall** | **30** | **1.0000** | **0.9111** | **1.0000** |

### 12.2 Independent Before/After Result Verification

Both exported benchmark reports were independently verified using their stored retrieval rankings, ground truth evidence groups, and raw latency samples.

The verification recalculated Recall@5, reciprocal rank at 10, Evidence Recall@5, Hit Rate@5, and Complete Evidence Rate@5 for every measured retrieval sample.

Overall quality metrics and mean, P50, and P95 retrieval latency were also independently recalculated for each strategy.

| Validation | Result |
|---|---|
| Identical Benchmark Configuration | Passed |
| Identical Dataset Counts and Mapping Coverage | Passed |
| Identical Chunk Source Metadata Inventory | Passed |
| Baseline Samples Independently Verified | 600/600 |
| Final Samples Independently Verified | 600/600 |
| Total Samples Independently Verified | 1,200/1,200 |
| Per-question Quality Metric Consistency | 120/120 |
| Evidence Metadata Profile Consistency | 120/120 |
| Within-run Ranking Stability | 100% in both runs |
| Aggregate Metric Recalculation | Passed |
| Latency Statistic Recalculation | Passed |
| Exact Cross-run Chunk Ranking Identity | Not verified |

Cross-run chunk identity could not be established uniquely using the exported source metadata. Both reports contained 146 chunks but only 101 distinct source metadata signatures.

The comparison therefore verified evidence metadata profiles and retrieval quality metrics without assuming that matching source metadata uniquely identifies individual chunks.

No observed retrieval quality regression was identified within the evaluated dataset.

### 12.3 Final Validation Summary

| Validation Activity | Result |
|---|---|
| Unified Automated Regression Suite | 81/81 passed |
| Metadata Fault Injection Subcases | 74/74 passed |
| Document Lifecycle and Failure Recovery | 6/6 passed |
| Full Dataset Indexing | Passed |
| Evidence Mapping Validation | Passed |
| Benchmark Smoke Test | Passed |
| Pre-security-fix Full Benchmark | Passed |
| Post-security-fix Full Benchmark | Passed |
| Independent Result Verification | Passed |
| JSON Result Export | Passed |

These results provide evidence of implementation correctness and retrieval quality preservation within the tested scope.

They do not establish the absence of all possible defects or security vulnerabilities, nor do they establish production deployment readiness.

## 13. Limitations

### 13.1 Dataset Scale

The benchmark contains only eight documents and 30 questions.

Although the dataset covers multiple document formats and question categories, it does not represent the full diversity or scale of a production enterprise knowledge base.

### 13.2 Ground Truth Completeness

The ground truth identifies manually annotated supporting evidence.

It does not exhaustively classify every indexed chunk as relevant or irrelevant.

Consequently, the evaluation focuses on recall, ranking, and evidence coverage rather than exhaustive precision.

### 13.3 Retrieval versus Generation

The benchmark evaluates retrieval quality rather than generated answer correctness.

Complete evidence coverage does not guarantee that an LLM will interpret the evidence correctly, generate a complete answer, or avoid hallucinations.

### 13.4 Local Performance Measurements

Latency measurements were collected using in-memory SQLite and Qdrant on local hardware.

The results do not account for production database access, network communication, concurrent users, larger document collections, or LLM generation latency.

### 13.5 Authorization Scope

The benchmark uses an Executive administrator identity to evaluate the complete document collection.

The results do not replace dedicated security testing across different roles, departments, and permission levels.

### 13.6 Distractor Documents

The final retrieval strategy does not completely eliminate contextually inappropriate distractor chunks.

Further evaluation is needed to determine how these chunks affect generated answers.

### 13.7 Reproducibility

Repeated retrieval calls produced stable rankings within both the baseline and final benchmark runs.

The two runs also produced identical per-question retrieval quality metrics and evidence metadata profiles.

However, exact cross-run chunk ranking identity was not verified because the exported document, page, line, and title metadata did not uniquely identify every chunk.

Both reports contained 45 duplicate signature occurrences beyond the number of distinct source metadata signatures.

Future evaluations could export stable content fingerprints or other deterministic chunk identifiers to support more precise cross-run ranking comparisons.

Reproducibility across different hardware configurations, software versions, dependency versions, and model revisions has not been established.

### 13.8 Production and Debug Retrieval Differences

Diagnostic testing identified ranking differences between the production and debug retrieval implementations.

The formal benchmark uses the production retrieval service directly to avoid relying on reconstructed debug rankings.

Aligning the two implementations remains a potential future improvement.

### 13.9 Statistical Generalization

The reported results are descriptive measurements from a limited benchmark dataset.

No statistical significance testing or independent held-out dataset evaluation was performed.

The observed improvements should therefore not be interpreted as universally guaranteed performance gains.

### 13.10 Security Validation Scope

Security regression tests exercised authorization boundaries, cross-store metadata inconsistencies, citation access, LLM context construction, and document lifecycle failure recovery.

These tests used isolated relational and vector database environments and controlled fault injection.

The results do not establish transaction isolation under concurrent production requests, recovery after process termination, or the security of a deployed identity provider.

The current demo authentication mechanism is not intended to provide production-grade identity verification.

Historical conversation answers may retain information retrieved before a subsequent document permission change. Current citation availability checks do not retroactively redact previously generated answer content.

These limitations should be addressed according to production deployment requirements and organizational information retention policies.

## 14. Future Work

Potential future improvements include:

- Expanding the document collection and evaluation question set.
- Introducing independent held-out evaluation datasets.
- Evaluating generated answer correctness, completeness, faithfulness, and citation accuracy.
- Improving contextual disambiguation between similar policies.
- Measuring retrieval precision using more comprehensive relevance annotations.
- Evaluating retrieval under different roles, departments, and clearance levels.
- Measuring performance using deployed PostgreSQL and Qdrant services.
- Conducting concurrent-user and large-corpus performance testing.
- Improving consistency between production and debug retrieval implementations.
- Recording exact dependency and model versions to improve experimental reproducibility.
- Exporting stable chunk content fingerprints for exact cross-run retrieval comparisons.
- Repeating controlled performance experiments to isolate authorization and metadata validation overhead.
- Validating authorization and document lifecycle behavior under concurrent production database transactions and process interruption.
- Integrating production-grade identity verification and defining historical conversation retention and redaction policies.

These improvements are recommended as future evaluation and development activities rather than prerequisites for the completed retrieval benchmark.

## 15. Conclusion

The Enterprise RAG Knowledge Assistant retrieval benchmark successfully evaluated four retrieval strategies using a shared production retrieval implementation and an isolated evaluation environment.

Hybrid retrieval improved overall ranking quality relative to the individual keyword and semantic retrieval baselines.

Cross-Encoder reranking provided additional improvements in retrieval completeness and evidence coverage.

Following Sprint 5 security hardening, the final hybrid reranked strategy achieved:

- Recall@5 of 1.0000.
- MRR@10 of 0.9111.
- Evidence Recall@5 of 1.0000.
- Complete Evidence Rate@5 of 1.0000.
- Mean retrieval latency of 94.558 milliseconds.
- P95 retrieval latency of 104.571 milliseconds.
- Complete within-run ranking stability across repeated measurements.

The achieved MRR@10 exceeded the predefined project target of 0.70.

The final implementation passed all 81 automated regression tests, including security authorization and document lifecycle validation.

Independent verification of 1,200 measured retrieval samples across the baseline and final benchmark reports confirmed that all five retrieval quality metrics remained unchanged across all 120 question-strategy combinations.

The observed mean latency increase of 5.713 milliseconds for the hybrid reranked strategy represents a measured quality-latency trade-off between the two benchmark runs. The experiment does not establish the isolated causal cost of the security changes.

The results support the architectural decision to use hybrid retrieval with Cross-Encoder reranking as the default conversational RAG retrieval strategy.

Nevertheless, the remaining distractor retrieval behavior, limited evaluation scale, and production security considerations demonstrate the need for continued assessment of contextual relevance, generated answer quality, authorization behavior, and deployment performance.

Within the defined experimental and testing scope, the retrieval evaluation and final security regression validation objectives were successfully achieved.

## Appendix A — Reproducing the Benchmark

Run the following commands from the project root directory.

Dataset validation:

```bash
python -m scripts.evaluation.dataset_loader
```

Evidence mapping validation:

```bash
python -m scripts.evaluation.evidence_mapper
```

Metric unit tests:

```bash
python -m unittest scripts.evaluation.test_metrics -v
```

Retrieval adapter regression tests:

```bash
python -m unittest scripts.evaluation.test_retrieval_adapter -v
```

Backend regression tests, including RBAC security and document lifecycle tests:

```bash
python -m unittest discover -s backend/tests -p "test_*.py" -v
```

Complete evaluation regression tests:

```bash
python -m unittest discover -s scripts/evaluation -p "test_*.py" -v
```

The final validation completed 55 backend tests and 26 evaluation tests. All 81 tests also passed when executed together in a single Python process.

Smoke benchmark:

```bash
python -m scripts.evaluation.benchmark_runner --smoke
```

Full benchmark:

```bash
python -m scripts.evaluation.benchmark_runner
```

Additional setup and maintenance instructions are available in the evaluation `README.md`.

## Appendix B — Reference Artifacts

The following artifacts support the reported experimental results:

| Artifact | Location |
|---|---|
| Benchmark Dataset | `scripts/evaluation/benchmark.json` |
| Evaluation Source Code | `scripts/evaluation/` |
| Evaluation Documentation | `scripts/evaluation/README.md` |
| Pre-security-fix Baseline Results | `scripts/evaluation/results/benchmark_20261204T000215873424Z.json` |
| Final Post-security-fix Results | `scripts/evaluation/results/benchmark_20261204T115547500876Z.json` |
| RBAC Security Regression Tests | `backend/tests/test_rbac_security.py` |
| Document Lifecycle Regression Tests | `backend/tests/test_document_lifecycle.py` |
| Authorization Architecture | `docs/rbac-security.md` |

Both official JSON reports contain the benchmark configuration, execution environment, dataset statistics, chunk catalog, evidence mappings, overall metrics, category-level metrics, per-question results, raw retrieval rankings, and individual latency measurements.

The original baseline is retained to preserve the experimental history and support the before/after comparison.

The post-security-fix benchmark represents the final evaluated retrieval implementation for Sprint 5.

Temporary smoke benchmark outputs and subsequent local benchmark runs are excluded from version control by default.

## Appendix C — Conversation Relevance Filtering Evaluation

**Validation date:** 2026-12-04

### C.1 Motivation and Implementation

The original conversation retrieval pipeline returned up to five reranked chunks, even when some results received substantially lower relevance scores than others.

This behavior could introduce unnecessary context into LLM prompts and display weakly relevant excerpts as citations.

A conversation-specific relevance filter was introduced after authorized hybrid retrieval and cross-encoder reranking.

The implementation retains only finite scores greater than or equal to -5.0, preserves the original ranking order, and constructs LLM context and citations from the same retained results.

When no results qualify, the application skips LLM generation and persists an insufficient-evidence assistant message without citations.

The enhancement does not modify search-only retrieval, debug retrieval, the underlying retrieval strategies, or authorization rules.

### C.2 Experimental Methodology

Threshold calibration used the existing isolated evaluation environment, containing eight documents and 146 indexed chunks.

The original benchmark contains 30 questions and 40 evidence annotations. Hybrid retrieval with cross-encoder reranking was executed with a maximum of five retrieved chunks per question.

The unfiltered baseline contained 150 retrieved chunks, including 34 question-level labeled relevant chunk occurrences and 116 unlabeled occurrences.

Candidate thresholds were evaluated by filtering the ranked results and recalculating retrieval quality and context retention metrics.

Supplemental validation used the same document collection with 10 additional answerable questions and 15 provisional no-answer candidates.

The supplemental answerable queries were checked for exact textual overlap with the original benchmark. No exact overlap was reported, although semantic overlap and shared source evidence remain possible.

### C.3 Cross-Encoder Score Distribution

| Retrieved chunk classification | Count | Minimum | Mean | Maximum |
|---|---:|---:|---:|---:|
| Labeled relevant | 34 | -4.6325 | 4.7759 | 9.7528 |
| Unlabeled | 116 | -10.7762 | -3.0880 | 6.4396 |

The score distributions overlap. Some necessary evidence receives negative scores, while some unlabeled chunks receive positive scores.

Consequently, a zero-score threshold or an assumption that all negative scores indicate irrelevance would remove necessary evidence.

The scores are raw outputs from `cross-encoder/ms-marco-MiniLM-L-6-v2`, not calibrated relevance probabilities.

### C.4 Threshold Calibration Results

| Threshold | Recall@5 | MRR@5 | Evidence Recall@5 | Complete Evidence Rate@5 | Average retained | Context reduction |
|---|---:|---:|---:|---:|---:|---:|
| Unfiltered | 1.0000 | 0.9111 | 1.0000 | 1.0000 | 5.00 | 0.00% |
| -10.0 | 1.0000 | 0.9111 | 1.0000 | 1.0000 | 4.83 | 3.33% |
| -8.0 | 1.0000 | 0.9111 | 1.0000 | 1.0000 | 4.43 | 11.33% |
| -6.0 | 1.0000 | 0.9111 | 1.0000 | 1.0000 | 3.87 | 22.67% |
| **-5.0** | **1.0000** | **0.9111** | **1.0000** | **1.0000** | **3.63** | **27.33%** |
| -4.0 | 0.9667 | 0.9028 | 0.9667 | 0.9667 | 3.33 | 33.33% |
| 0.0 | 0.9333 | 0.8944 | 0.9333 | 0.9333 | 2.13 | 57.33% |

At the selected threshold, all 34 labeled relevant chunk occurrences were retained.

The number of retrieved chunks decreased from 150 to 109. Labeled precision increased from 0.2267 to 0.3119.

Because the ground truth does not exhaustively label all relevant chunks, this labeled precision measurement must not be interpreted as true retrieval precision.

### C.5 Supplemental Answerable Question Results

| Threshold | Evidence coverage | Complete evidence rate | Average retained | Empty results |
|---|---:|---:|---:|---:|
| Unfiltered | 1.0000 | 1.0000 | 5.00 | 0 |
| -8.0 | 1.0000 | 1.0000 | 5.00 | 0 |
| -6.0 | 1.0000 | 1.0000 | 4.20 | 0 |
| **-5.0** | **1.0000** | **1.0000** | **3.90** | **0** |
| -4.0 | 1.0000 | 1.0000 | 3.10 | 0 |
| 0.0 | 1.0000 | 1.0000 | 1.70 | 0 |

At -5.0, the supplemental answerable queries retained 39 of 50 retrieved chunks without observed evidence loss.

### C.6 No-answer Candidate Validation

| Threshold | Candidates returning no context | Rejection rate |
|---|---:|---:|
| Unfiltered | 0/15 | 0.00% |
| -8.0 | 7/15 | 46.67% |
| -6.0 | 8/15 | 53.33% |
| **-5.0** | **8/15** | **53.33%** |
| -4.0 | 8/15 | 53.33% |
| 0.0 | 11/15 | 73.33% |

At the selected threshold, all five out-of-domain candidates and three of five enterprise-related candidates in the second candidate group returned no retained context.

Seven candidates retained context, including questions about childcare reimbursement, relocation allowances, private jet travel, smartphone purchasing limits, password change frequency, international airfare, and executive laundry reimbursement.

Review of their retrieved excerpts showed that topical relevance does not necessarily establish sufficient evidence for the requested answer.

The existing grounded generation instructions therefore remain necessary when retrieved context is related to a question but does not contain the requested information.

These rejection rates are provisional because corpus-wide unanswerability was not independently established for every candidate.

### C.7 Threshold Selection

The selected threshold is -5.0, inclusive.

It provides the largest observed context reduction among the tested calibration thresholds that preserve all labeled relevant chunks and evidence without empty answerable-query results.

A threshold of -4.0 removes necessary evidence for C01, whose relevant chunk received a score of -4.6325.

A threshold of 0.0 additionally removes necessary evidence for C02.

The combined answerable-query results are:

| Dataset | Questions | Before filtering | After filtering | Reduction |
|---|---:|---:|---:|---:|
| Original benchmark | 30 | 150 | 109 | 27.33% |
| Supplemental answerable queries | 10 | 50 | 39 | 22.00% |
| **Combined** | **40** | **200** | **148** | **26.00%** |

All evaluated answerable questions retained complete labeled evidence at the selected threshold.

The average retained context size decreased from 5.00 to 3.70 chunks per question.

### C.8 Implementation Validation

The enhancement passed six dedicated conversation relevance tests and one additional retrieval adapter score-preservation test.

The complete final regression results were:

| Test suite | Result |
|---|---:|
| Backend | 61/61 passed |
| Evaluation | 27/27 passed |
| Unified Python regression | 88/88 passed |
| Frontend | 67/67 passed |
| Total automated tests | 155/155 passed |
| Metadata security subcases | 74/74 passed |
| Frontend production build | Passed |

The metadata security subcases are included within the backend tests.

Local manual UI acceptance additionally confirmed correct answer generation, citation filtering, source drawer access, insufficient-evidence presentation, empty citation handling, and conversation persistence.

For an international travel reimbursement question, the application correctly returned accommodation, meal, and ground transportation limits of $260 per night, $95 per day, and $70 per day, respectively.

Four citations were displayed with scores of 5.682, -2.857, -3.151, and -3.938. All satisfied the configured threshold.

For an out-of-domain question about Jupiter's orbital period, the application displayed the insufficient-evidence message without citations.

The dedicated automated tests independently verified that LLM generation is skipped when no context qualifies.

### C.9 Limitations

The observed evidence retention applies to the evaluated questions and document collection. It does not establish universal evidence preservation.

The supplemental answerable queries are not a strictly independent held-out dataset.

The selected threshold is model-specific and should be recalibrated following changes to retrieval configuration, chunking, model outputs, or document distribution.

The no-answer candidate experiment measures context rejection rather than complete answerability classification or generated-answer correctness.

The measured 26.00% reduction represents context chunk counts, not token consumption, generation latency, or API cost savings.

The fallback insufficient-evidence message is currently English-only.

The two official retrieval benchmark artifacts remain unchanged. This appendix reports a separate conversation-context filtering experiment and does not replace the original retrieval benchmark or its post-security-fix validation.

### C.10 Reproduction

From the repository root:

```bash
python -m scripts.evaluation.analyze_relevance_threshold
python -m scripts.evaluation.validate_relevance_threshold
```

Dedicated regression tests:

```bash
python -m unittest discover -s backend/tests -p "test_conversation_relevance.py" -v
```

Both threshold evaluation scripts were successfully repeated after implementation and final regression testing. The final observed results reproduced the calibration and supplemental validation findings reported above.