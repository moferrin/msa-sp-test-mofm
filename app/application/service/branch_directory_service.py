"""Commercial branch directory query and lookup service with 600s Cache-Aside."""

from app.application.port.output.branch_repository import BranchRepositoryPort
from app.application.port.output.cache_port import CachePort
from app.domain.exception.errors import BranchNotFoundError
from app.domain.model.branch import Branch
from app.domain.model.query_result import QueryResult
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType


class BranchDirectoryService:
    """Handles enabled branch directory filtering and single-branch lookup."""

    def __init__(
        self,
        *,
        branch_repository: BranchRepositoryPort,
        cache: CachePort,
        cache_ttl_seconds: int = 600,
    ) -> None:
        self._branch_repository = branch_repository
        self._cache = cache
        self._cache_ttl_seconds = cache_ttl_seconds

    async def execute(
        self,
        *,
        city: str | None = None,
        province: str | None = None,
        region: Region | None = None,
        service_type: ServiceType | None = None,
    ) -> QueryResult[list[Branch]]:
        """List enabled branches matching all normalized filters (logical AND)."""
        normalized_city = self._normalize_text(city)
        normalized_province = self._normalize_text(province)
        cache_key = self._build_list_cache_key(
            city=normalized_city,
            province=normalized_province,
            region=region,
            service_type=service_type,
        )

        async def _load() -> list[Branch]:
            branches = await self._branch_repository.find_all(
                city=normalized_city,
                province=normalized_province,
                region=region,
                service_type=service_type,
            )
            return sorted(
                (branch for branch in branches if branch.enabled),
                key=lambda branch: branch.branch_id,
            )

        branches, cache_hit, effective_ttl = await self._cache.get_or_load(
            cache_key,
            self._cache_ttl_seconds,
            _load,
        )
        return QueryResult(
            data=branches,
            cache_hit=cache_hit,
            cache_ttl=effective_ttl,
            cache_key=cache_key,
        )

    async def get_by_id(self, branch_id: str) -> QueryResult[Branch]:
        """Retrieve a single enabled branch by ID or raise BranchNotFoundError."""
        normalized_id = branch_id.strip()
        cache_key = f"branches:detail:{normalized_id.upper()}"

        async def _load() -> Branch:
            branch = await self._branch_repository.find_by_id(normalized_id)
            if branch is None or not branch.enabled:
                raise BranchNotFoundError(normalized_id)
            return branch

        branch, cache_hit, effective_ttl = await self._cache.get_or_load(
            cache_key,
            self._cache_ttl_seconds,
            _load,
        )
        return QueryResult(
            data=branch,
            cache_hit=cache_hit,
            cache_ttl=effective_ttl,
            cache_key=cache_key,
        )

    @staticmethod
    def _normalize_text(value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None

    @staticmethod
    def _build_list_cache_key(
        *,
        city: str | None,
        province: str | None,
        region: Region | None,
        service_type: ServiceType | None,
    ) -> str:
        city_part = city.lower() if city is not None else "*"
        province_part = province.lower() if province is not None else "*"
        region_part = region.value if region is not None else "*"
        service_part = service_type.value if service_type is not None else "*"
        return (
            f"branches:list:city={city_part}:province={province_part}:"
            f"region={region_part}:service={service_part}"
        )
