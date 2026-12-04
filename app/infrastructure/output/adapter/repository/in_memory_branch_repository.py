"""In-memory Ecuadorian commercial branch catalog for Banco Pichincha."""

from collections.abc import Sequence

from app.domain.model.branch import Branch
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType

DEFAULT_BRANCHES: tuple[Branch, ...] = (
    Branch(
        branch_id="BR-001",
        name="Agencia Matriz Amazonas",
        city="Quito",
        province="Pichincha",
        region=Region.SIERRA,
        address="Av. Amazonas 4560 y Pereira",
        operating_hours="Mon-Fri 08:30-16:30, Sat 09:00-13:00",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.CREDITS,
            ServiceType.INVESTMENTS,
        ),
        enabled=True,
    ),
    Branch(
        branch_id="BR-002",
        name="Agencia Malecón 2000",
        city="Guayaquil",
        province="Guayas",
        region=Region.COSTA,
        address="Av. 9 de Octubre 110 y Malecón Simón Bolívar",
        operating_hours="Mon-Fri 08:30-16:30, Sat 09:00-13:00",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.CREDITS,
            ServiceType.INVESTMENTS,
        ),
        enabled=True,
    ),
    Branch(
        branch_id="BR-003",
        name="Agencia Parque Calderón",
        city="Cuenca",
        province="Azuay",
        region=Region.SIERRA,
        address="Calle Bolívar 9-40 y Benigno Malo",
        operating_hours="Mon-Fri 08:30-16:30",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.CREDITS,
        ),
        enabled=True,
    ),
    Branch(
        branch_id="BR-004",
        name="Agencia Manta Centro",
        city="Manta",
        province="Manabí",
        region=Region.COSTA,
        address="Av. 2 y Calle 12, Edificio Pichincha",
        operating_hours="Mon-Fri 08:30-16:30",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.CREDITS,
        ),
        enabled=True,
    ),
    Branch(
        branch_id="BR-005",
        name="Agencia Ambato Cevallos",
        city="Ambato",
        province="Tungurahua",
        region=Region.SIERRA,
        address="Av. Cevallos y Lalama",
        operating_hours="Mon-Fri 08:30-16:30",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.CREDITS,
            ServiceType.INVESTMENTS,
        ),
        enabled=True,
    ),
    Branch(
        branch_id="BR-006",
        name="Agencia Tena Central",
        city="Tena",
        province="Napo",
        region=Region.ORIENTE,
        address="Av. 15 de Noviembre y Amazonas",
        operating_hours="Mon-Fri 08:30-16:00",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.CREDITS,
        ),
        enabled=True,
    ),
    Branch(
        branch_id="BR-007",
        name="Agencia Puerto Ayora",
        city="Puerto Ayora",
        province="Galápagos",
        region=Region.GALAPAGOS,
        address="Av. Charles Darwin y Tomás de Berlanga",
        operating_hours="Mon-Fri 08:30-15:30",
        service_types=(ServiceType.ACCOUNT_OPENING,),
        enabled=True,
    ),
    Branch(
        branch_id="BR-008",
        name="Agencia Samborondón Plaza",
        city="Guayaquil",
        province="Guayas",
        region=Region.COSTA,
        address="Av. Samborondón Km 2.5, Centro Comercial Plaza",
        operating_hours="Mon-Fri 09:00-17:00, Sat 09:30-13:30",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.INVESTMENTS,
        ),
        enabled=True,
    ),
    Branch(
        branch_id="BR-009",
        name="Agencia Cumbayá",
        city="Quito",
        province="Pichincha",
        region=Region.SIERRA,
        address="Av. Interoceánica Km 12.5 y Paseo San Francisco",
        operating_hours="Mon-Fri 09:00-17:00",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.INVESTMENTS,
        ),
        enabled=True,
    ),
    Branch(
        branch_id="BR-010",
        name="Agencia Centro Histórico (Temporalmente Cerrada)",
        city="Quito",
        province="Pichincha",
        region=Region.SIERRA,
        address="Calle Venezuela 542 y Sucre",
        operating_hours="Closed for remodeling",
        service_types=(
            ServiceType.ACCOUNT_OPENING,
            ServiceType.CREDITS,
        ),
        enabled=False,
    ),
)


class InMemoryBranchRepository:
    """In-memory implementation of BranchRepositoryPort backed by Ecuador branch metadata."""

    def __init__(self, branches: Sequence[Branch] | None = None) -> None:
        source = DEFAULT_BRANCHES if branches is None else branches
        self._branches: dict[str, Branch] = {branch.branch_id.upper(): branch for branch in source}

    async def find_by_id(self, branch_id: str) -> Branch | None:
        """Return a branch by identifier (case-insensitive) or None when unknown."""
        key = branch_id.strip().upper()
        if not key:
            return None
        return self._branches.get(key)

    async def find_all(
        self,
        *,
        city: str | None = None,
        province: str | None = None,
        region: Region | None = None,
        service_type: ServiceType | None = None,
    ) -> list[Branch]:
        """Return enabled branches matching all supplied filters (logical AND)."""
        norm_city = city.strip().casefold() if city is not None and city.strip() else None
        norm_province = (
            province.strip().casefold() if province is not None and province.strip() else None
        )

        matched: list[Branch] = []
        for branch in self._branches.values():
            if not branch.enabled:
                continue
            if norm_city is not None and branch.city.strip().casefold() != norm_city:
                continue
            if norm_province is not None and branch.province.strip().casefold() != norm_province:
                continue
            if region is not None and branch.region != region:
                continue
            if service_type is not None and not branch.supports_service(service_type):
                continue
            matched.append(branch)

        matched.sort(key=lambda b: b.branch_id)
        return matched
