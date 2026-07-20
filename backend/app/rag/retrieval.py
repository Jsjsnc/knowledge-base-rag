from enum import StrEnum


class RetrievalMode(StrEnum):
    VECTOR = "vector"
    KEYWORD = "keyword"
    HYBRID = "hybrid"
    HYBRID_RERANK = "hybrid_rerank"

    @property
    def uses_vector(self) -> bool:
        return self in {self.VECTOR, self.HYBRID, self.HYBRID_RERANK}

    @property
    def uses_keyword(self) -> bool:
        return self in {self.KEYWORD, self.HYBRID, self.HYBRID_RERANK}

    @property
    def uses_rerank(self) -> bool:
        return self is self.HYBRID_RERANK
