# Authorization and Document Visibility

This document is the authorization source of truth for the demo roles. The API
derives the caller's identity and permissions from the authenticated session.
Frontend controls are presentation only; every protected operation is checked
by the server.

## Terms and independent access dimensions

- `clearance_level` belongs to the authenticated user. It is the highest
  document permission level that user may read.
- `permission_level` belongs to a document. It classifies that document's
  sensitivity and is stored with its catalog record and indexed chunks.
- The server compares the user's `clearance_level` with the document's
  `permission_level`. Do not put both values on one entity or use one as a
  synonym for the other.
- `department_id` belongs to a document. It identifies the department scope
  assigned to that document; it is separate from sensitivity level.

The level comparison is necessary but does not by itself grant visibility.
Department policy is an independent visibility condition. A document is
readable only when both the level comparison and the department rule pass.

## Role mapping and permission matrix

Use the business role names below in product documentation. The API continues
to use the stable `admin`, `staff`, and `user` role identifiers shown in the
second column.

| Level | Classification |
| ---: | --- |
| 1 | General internal material for users with clearance 1 or higher |
| 2 | Restricted material for users with clearance 2 or higher |
| 3 | Highly restricted material for users with clearance 3 |

| Business role | API role | User clearance | Readable levels | Upload levels |
| --- | --- | ---: | --- | --- |
| Executive | `admin` | 3 | 1–3 | 1–3 |
| Department Manager | `staff` | 2 | 1–2 | 1 only |
| Standard Staff | `user` | 1 | 1 only | Not allowed |

These are document sensitivity permissions. Department visibility remains a
separate condition and does not increase a role's readable permission levels.

Document listing, metadata, details, search results, and citation content all
use the same effective visibility rule; a metadata-only response does not
bypass either access dimension.

Only `admin` may change a document's permission level or department, re-index
or delete a document, or inspect per-candidate scoring diagnostics. `staff`
and `user` cannot gain higher clearance by submitting a role, clearance,
permission, or department value in a request.

## Department visibility

The existing demo rule is retained until the team explicitly changes it:

- `admin` may read documents from every department.
- `staff` and `user` may read documents assigned to their own department or
  the `Global` department, subject to their clearance level. The demo Finance
  Manager (`finance.manager@enterprise.local`) may also read `General`
  department documents.
- Department filters may narrow the caller's authorized results; they may
  never widen them.
- A document's department must be assigned explicitly and consistently in
  catalog metadata and every indexed chunk. Upload must not silently infer
  document ownership from the uploader's department.

### Implemented upload department rules

The current backend requires an explicit `department_id` when uploading a
document. Department assignments are validated against a server-side allowlist.

The supported department identifiers are:

`Global`, `General`, `Executive`, `HR`, `Finance`, `Legal`, `Engineering`,
`Operations`, `IT`, `Sales`, and `Marketing`.

| API role | Allowed upload departments | Allowed permission levels |
| --- | --- | --- |
| `admin` | Any department in the server-side allowlist | 1–3 |
| `staff` | The caller's own department only | 1 |
| `user` | None | None |

Department Managers cannot upload documents to `Global` or another department
under the current implementation.

Missing or invalid department assignments are rejected. Unauthorized
assignments are rejected before document ingestion.

The selected department and permission level are persisted in the document
catalog and copied to every indexed chunk.

These rules describe the implemented demo behavior. Changes to organizational
department assignment or sharing policy require explicit team agreement.

## Enforcement requirements

- Validate the bearer token and operation permission on every protected route.
  Return `401` for missing or invalid credentials and `403` for a caller who
  lacks permission to perform the operation.
- Apply both the clearance and department conditions before retrieval ranking,
  snippets, citations, candidate diagnostics, counts, and pagination. Repeat
  the checks for direct document detail and citation-chunk requests.
- Effective level rule: `1 <= document.permission_level <= user.clearance_level`.
  Document permission levels must be valid integers within the supported
  classification range of 1–3. The role matrix determines the user's
  clearance; caller-supplied filters can only narrow the server-authorized set.
- Return the same `404` for an absent and an inaccessible document. Do not
  reveal its existence, title, creator, counts, citation, content, or the
  reason an access check failed.
- Store `permission_level` and `department_id` in the document catalog and
  copy both to every indexed chunk. Missing or inconsistent metadata fails
  closed until the document is repaired or re-indexed.
- Only `admin` may assign permission levels 2 or 3, change a level or a
  document department, re-index, delete, or inspect scoring diagnostics.
  Department changes use the server-side allowlist and update both catalog
  metadata and every indexed chunk. `staff` uploads are limited to level 1;
  `user` cannot upload.
- A deletion is complete only when catalog metadata, source content, vectors,
  and related search-index records are removed. Partial failure must be
  visible and retryable, never reported as success.

## Cross-store authorization metadata consistency

The relational document catalog is the authoritative source of document
authorization metadata. Vector payload metadata must not independently grant
access to document content.

### Authorization mapping

Before executing retrieval, the backend obtains an authoritative mapping of
authorized document IDs to their department and permission level:

```python
{
    document_id: (department_id, permission_level)
}
```

The mapping includes only documents that satisfy the caller's clearance,
department visibility, optional department filter, and searchable lifecycle
state.

Documents must be indexed and must not have a pending permission update.

Missing authorization metadata is rejected. An empty authorized mapping
produces no retrieval results.

### Retrieval enforcement

Authorization is enforced at multiple stages:

1. Relational database authorization determines the permitted document set
   and authoritative metadata.
2. Qdrant access filters enforce clearance and department visibility.
3. Grouped metadata consistency filters require matching document IDs,
   departments, and permission levels.
4. Strict application-level payload validation rejects missing, malformed,
   or inconsistent authorization metadata before retrieved content is accepted.

The application-level validation also rejects array-valued authorization
fields where scalar document IDs, department identifiers, and integer
permission levels are required.

These checks apply to keyword, semantic, hybrid RRF, hybrid reranked, and
debug retrieval paths.

Keyword candidates are validated before BM25 ranking. Dense candidates are
validated before being accepted into retrieval results, fusion, or reranking.

Rejected candidates must not be included in returned content, scoring
diagnostics, citations, or LLM context.

### Citation and conversational retrieval

Direct citation preview requests validate document access against the
relational catalog and require the requested chunk's authorization metadata
to match the authoritative document metadata.

Missing or inconsistent chunk metadata causes the citation source to be
treated as unavailable.

Conversational RAG uses the protected production retrieval path. Retrieved
content must satisfy the same authorization and metadata consistency
requirements before being supplied to the LLM.

Conversation access is restricted to the conversation owner, including
access by users with administrative document permissions.

When document access is revoked, restored historical citations are marked
unavailable according to the caller's current document authorization.

Previously generated answer text is retained. Current authorization checks
do not retroactively redact historical conversation content.

### Implementation references

| Component | Responsibility |
| --- | --- |
| `backend/services/document_service.py` | Authoritative document authorization mapping |
| `backend/qdrant_schema.py` | Access filters and metadata consistency validation |
| `backend/rag_service.py` | Protected retrieval and citation content access |
| `backend/main.py` | API authorization and conversational retrieval integration |
| `scripts/evaluation/retrieval_adapter.py` | Evaluation using production authorization requirements |

## Document lifecycle and failure recovery

Document lifecycle operations must preserve authorization consistency across
the relational catalog, stored source content, and vector payloads.

### Permission changes

A document is temporarily excluded from retrieval while its permission
update is in progress.

Successful permission updates require consistent permission metadata across
the catalog and all indexed chunks.

If a permission update fails, the backend attempts to restore the original
permission metadata.

If rollback also fails, the document remains in a non-searchable processing
state with a pending permission update. Its content remains unavailable
until the inconsistency is resolved.

### Department changes

A document is temporarily excluded from retrieval while its department is
being changed. The update is admin-only and accepts only department IDs from
the server-side allowlist.

Successful department changes require consistent department metadata across
the catalog and all indexed chunks. If the vector update fails, the backend
attempts to restore the original department metadata. If rollback also fails,
the document remains in a non-searchable processing state until repaired or
re-indexed.

### Reindexing

Reindexing uses the current authoritative department and permission metadata
from the document catalog.

Existing vector points are removed before the document is ingested again.

A failed reindex operation leaves the document unavailable for retrieval.
The stored source content is retained to support a subsequent retry.

### Deletion

Documents undergoing deletion are excluded from retrieval.

Deletion is reported as successful only after vector removal and relational
catalog/source cleanup have completed.

A partial deletion failure leaves the document in a non-searchable deleting
state and permits a subsequent deletion retry.

These lifecycle guarantees have been tested using controlled failure
injection. They do not establish atomic transactions across independent
production database services.

## Identity and audit

The authenticated identity supplies a stable user ID, product role, user
clearance, department membership, issuer, and expiry. Never trust identity or
authorization fields supplied by the client. Audit document creation,
permission changes, re-indexing, and deletion with actor, document, relevant
old/new values, timestamp, and outcome.

### Current implementation status

The current demo role-to-clearance mapping matches the documented role
matrix.

The user-side clearance field remains named `clearance` in the existing
implementation. It represents the canonical `clearance_level` concept and
must remain distinct from document `permission_level`.

The upload API now accepts an explicit `department_id` and validates
department assignment against the implemented server-side rules.

The current development login is not production authentication. Production
identity provisioning, credential verification, secret management, and
persistent audit storage remain deployment work.

## Sprint 5 security validation

**Validation date:** December 4, 2026

**Scope:** Backend authorization, retrieval metadata consistency, and
document lifecycle regression testing.

### Automated test results

| Validation | Result |
| --- | --- |
| RBAC Security Tests | 17/17 passed |
| Metadata Fault Injection Subcases | 74/74 passed |
| Document Lifecycle Tests | 6/6 passed |
| Complete Backend Regression Suite | 55/55 passed |
| Complete Evaluation Regression Suite | 26/26 passed |
| Unified Automated Regression Suite | 81/81 passed |

The 74 metadata fault injection subcases are included within the RBAC
security test suite and are not additional standalone tests.

### Metadata fault injection coverage

| Protected path | Subcases passed |
| --- | ---: |
| Production retrieval across three search modes | 30/30 |
| Debug retrieval across three search modes | 30/30 |
| Direct citation preview | 10/10 |
| LLM context construction | 4/4 |
| **Total** | **74/74** |

The tested scenarios include inconsistent permission levels, inconsistent
department assignments, missing authorization fields, invalid permission
levels, and array-valued authorization metadata.

The document lifecycle tests additionally verify permission propagation,
rollback, failed rollback isolation, reindex metadata preservation,
reindex failure recovery, and partial deletion recovery.

### Retrieval quality preservation

The final post-security-fix benchmark retained the retrieval quality of the
original baseline across all four evaluated retrieval strategies.

Independent verification confirmed identical retrieval quality metrics
across all 120 question-strategy combinations, based on 1,200 measured
retrieval samples across the two benchmark reports.

See `scripts/evaluation/BENCHMARK_REPORT.md` for the complete evaluation
results and limitations.

### Remaining limitations and deployment considerations

- The current authentication mechanism is intended for demonstration and
  development, not production identity verification.
- Security tests use isolated in-memory relational and vector databases.
- Concurrent production requests and cross-store transaction isolation
  have not been comprehensively validated.
- Controlled exception recovery does not establish recovery guarantees
  following abrupt process termination.
- A document with a failed permission rollback may require explicit
  recovery before it becomes searchable again.
- Historical conversation answers are not retroactively redacted after
  document permission changes.
- Historical citation availability checks do not establish that a source
  chunk still exists following reindexing.
- Strict rejection of malformed dense candidates may reduce the number
  of returned results because rejected candidates are not automatically
  replaced.
- Persistent audit storage and production identity provisioning remain
  deployment work.

The completed tests provide evidence of backend authorization correctness
within the tested scope. They do not constitute a production security
certification or a complete full-stack integration sign-off.

## Conversation relevance filtering — Sprint 5 enhancement

Conversation answer generation applies a relevance filter after the existing authorized hybrid retrieval and cross-encoder reranking pipeline.

The processing order is:

1. Authenticate the current user and verify conversation ownership.
2. Apply authoritative document authorization and lifecycle restrictions.
3. Retrieve candidates using access-control and cross-store metadata consistency filters.
4. Validate candidate authorization metadata and perform hybrid ranking and reranking.
5. Retain only results with finite relevance scores greater than or equal to -5.0.
6. Construct LLM context and citations from the same retained results.
7. Generate and persist the assistant response, or persist an insufficient-evidence response without invoking the LLM when no results qualify.

Relevance filtering is a content-selection mechanism, not an authorization mechanism.

It can remove previously authorized results but cannot grant access to additional documents, bypass permission checks, or expand department visibility.

The enhancement does not modify document authorization rules, search-only retrieval, debug retrieval, direct citation authorization, or historical citation availability checks.

Historical assistant answers remain subject to the existing retention behavior and are not retroactively filtered or redacted.

### Post-enhancement security validation

The final regression completed 61 backend tests and 27 evaluation tests, with all 88 Python tests passing in a unified execution.

All 17 RBAC security tests, including 74 metadata fault injection subcases, and all six document lifecycle tests continued to pass.

Six dedicated conversation relevance tests additionally verified filtering behavior, context and citation consistency, insufficient-evidence handling, and preservation of search-only retrieval.

The frontend regression also passed all 67 tests, resulting in 155 successful automated tests across the backend, evaluation, and frontend suites.

These results provide additional evidence that conversation relevance filtering preserves the existing authorization behavior within the tested scope.

The existing production identity, concurrency, recovery, audit, and deployment limitations remain applicable.

For threshold calibration, supplemental validation, and model-specific limitations, see `scripts/evaluation/BENCHMARK_REPORT.md`, Appendix C.
