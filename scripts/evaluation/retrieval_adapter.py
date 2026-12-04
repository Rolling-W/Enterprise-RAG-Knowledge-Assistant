
"""Evaluation adapter for the shared production retrieval service.

All strategies reuse the existing document authorization and
retrieval logic. No public API behavior is modified.
"""

from dataclasses import dataclass
from time import perf_counter
from typing import Literal
from math import isfinite

from backend.rag_service import search
from backend.services.document_service import (
    list_searchable_documents,
)

from scripts.evaluation.environment import (
    EvaluationEnvironment,
)


RetrievalStrategy = Literal[
    "keyword",
    "semantic",
    "hybrid_rrf",
    "hybrid_reranked",
]


STRATEGY_CONFIG = {
    "keyword": ("keyword", True),
    "semantic": ("semantic", True),
    "hybrid_rrf": ("hybrid", False),
    "hybrid_reranked": ("hybrid", True),
}


@dataclass(frozen=True)
class EvaluationIdentity:
    role: str
    department_id: str
    clearance_level: int

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @classmethod
    def from_config(cls, config):
        identity = cls(
            role=config["role"],
            department_id=config["department"],
            clearance_level=config["clearance_level"],
        )

        # This benchmark is explicitly scoped to Executive.
        # Do not silently accept a different evaluation identity.
        if (
            identity.role != "admin"
            or identity.department_id != "Executive"
            or identity.clearance_level != 3
        ):
            raise ValueError(
                "Benchmark requires the Executive L3 identity"
            )

        return identity


@dataclass(frozen=True)
class RetrievalResult:
    strategy: str
    query: str
    ranked_chunk_ids: list[str]
    ranked_scores: list[float]
    authorization_latency_ms: float
    retrieval_latency_ms: float
    authorized_document_count: int


class RetrievalAdapter:
    """Execute evaluation strategies in an isolated environment."""

    def __init__(
        self,
        environment: EvaluationEnvironment,
        identity: EvaluationIdentity,
        *,
        top_k: int,
        candidate_limit: int,
    ):
        if (
            environment.client is None
            or environment.store is None
            or environment.session_factory is None
        ):
            raise RuntimeError(
                "Evaluation environment is not initialized"
            )

        if top_k <= 0:
            raise ValueError(
                "top_k must be greater than zero"
            )

        # Match the existing production hybrid candidate limit.
        # Fail explicitly if benchmark configuration diverges.
        if candidate_limit != max(20, top_k):
            raise ValueError(
                "Benchmark candidate_limit does not match "
                "the production retrieval service"
            )

        self.environment = environment
        self.identity = identity
        self.top_k = top_k
        self.candidate_limit = candidate_limit

    def retrieve(
        self,
        query: str,
        strategy: RetrievalStrategy,
    ) -> RetrievalResult:

        if strategy not in STRATEGY_CONFIG:
            raise ValueError(
                f"Unsupported strategy: {strategy}"
            )

        if not isinstance(query, str) or not query.strip():
            raise ValueError(
                "Query must be a non-empty string"
            )

        if len(query) > 500:
            raise ValueError(
                "Query exceeds the production search limit"
            )

        mode, enable_rerank = STRATEGY_CONFIG[strategy]

        # 1. Reuse production SQL authorization.
        authorization_start = perf_counter()

        with self.environment.session_factory() as db:
            authorized_documents = (
                list_searchable_documents(
                    db,
                    clearance_level=(
                        self.identity.clearance_level
                    ),
                    department_id=(
                        self.identity.department_id
                    ),
                    is_admin=self.identity.is_admin,
                )
            )

        authorization_latency_ms = (
            perf_counter() - authorization_start
        ) * 1000

        # 2. Execute the existing retrieval service.
        retrieval_start = perf_counter()

        points = search(
            self.environment.store,
            query=query,
            top_k=self.top_k,
            mode=mode,
            clearance_level=(
                self.identity.clearance_level
            ),
            department_id=(
                self.identity.department_id
            ),
            is_executive=self.identity.is_admin,
            authorized_documents=authorized_documents,
            enable_rerank=enable_rerank,
        )

        retrieval_latency_ms = (
            perf_counter() - retrieval_start
        ) * 1000

        # 3. Validate the returned retrieval results.
        ranked_chunk_ids = []
        ranked_scores = []
        allowed_ids = set(authorized_documents)

        for point in points:
            payload = point.payload or {}

            document_id = payload.get("document_id")
            chunk_id = payload.get("chunk_id")

            if document_id not in allowed_ids:
                raise RuntimeError(
                    "Retrieval returned an unauthorized document: "
                    f"{document_id}"
                )

            if (
                not isinstance(chunk_id, str)
                or not chunk_id.strip()
            ):
                raise RuntimeError(
                    "Missing or invalid chunk identifier"
                )

            score = float(point.score)

            if not isfinite(score):
                raise RuntimeError(
                    "Retrieval returned a non-finite score"
                )

            ranked_chunk_ids.append(chunk_id)
            ranked_scores.append(score)

        if len(ranked_chunk_ids) > self.top_k:
            raise RuntimeError(
                "Retrieval exceeded top_k"
            )

        if len(ranked_chunk_ids) != len(
            set(ranked_chunk_ids)
        ):
            raise RuntimeError(
                "Duplicate chunk identifiers"
            )

        return RetrievalResult(
            strategy=strategy,
            query=query,
            ranked_chunk_ids=ranked_chunk_ids,
            ranked_scores=ranked_scores,
            authorization_latency_ms=(
                authorization_latency_ms
            ),
            retrieval_latency_ms=(
                retrieval_latency_ms
            ),
            authorized_document_count=len(
                authorized_documents
            ),
        )
