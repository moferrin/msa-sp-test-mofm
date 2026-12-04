"""Branch repository output adapters."""

from app.infrastructure.output.adapter.repository.in_memory_branch_repository import (
    DEFAULT_BRANCHES,
    InMemoryBranchRepository,
)

__all__ = ["DEFAULT_BRANCHES", "InMemoryBranchRepository"]
