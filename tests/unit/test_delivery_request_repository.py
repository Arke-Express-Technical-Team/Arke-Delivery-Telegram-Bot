"""Unit tests for DeliveryRequestRepository implementations."""
import pytest

from models.delivery import DeliveryRequest, Location, LocationCategory, PricingResult
from repositories.delivery_request_repository import InMemoryDeliveryRequestRepository
from services.contracts import DeliveryRequestSaveError


@pytest.fixture
def sample_request() -> DeliveryRequest:
    """Create a sample delivery request for testing."""
    pickup = Location(
        id="chapel",
        name="Chapel",
        category=LocationCategory.OTHER,
    )
    dropoff = Location(
        id="deborah",
        name="Deborah",
        category=LocationCategory.FEMALE_HALL,
    )
    price = PricingResult(amount=700, currency="NGN")
    return DeliveryRequest(pickup=pickup, dropoff=dropoff, price=price)


@pytest.fixture
def repository() -> InMemoryDeliveryRequestRepository:
    """Create a fresh in-memory repository for each test."""
    return InMemoryDeliveryRequestRepository()


class TestInMemoryDeliveryRequestRepository:
    """Tests for the in-memory repository implementation."""

    @pytest.mark.asyncio
    async def test_create_returns_unique_id(self, repository, sample_request):
        """Saving a request returns a unique string ID."""
        request_id = await repository.create(sample_request)
        assert isinstance(request_id, str)
        assert len(request_id) > 0
        import uuid

        uuid.UUID(request_id)

    @pytest.mark.asyncio
    async def test_create_stores_request(self, repository, sample_request):
        """Saved request can be retrieved from internal storage."""
        request_id = await repository.create(sample_request)
        assert request_id in repository._storage
        assert repository._storage[request_id] == sample_request

    @pytest.mark.asyncio
    async def test_create_returns_unique_ids(self, repository, sample_request):
        """Each saved request gets a unique ID."""
        id1 = await repository.create(sample_request)
        id2 = await repository.create(sample_request)
        assert id1 != id2
        assert len(repository._storage) == 2

    @pytest.mark.asyncio
    async def test_create_raises_on_save_failure(
        self, repository, sample_request, monkeypatch
    ):
        """DeliveryRequestSaveError is raised when storage fails."""

        class FailingStorage:
            def __setitem__(self, key, value):
                raise RuntimeError("Simulated storage failure")

        monkeypatch.setattr(repository, "_storage", FailingStorage())
        with pytest.raises(DeliveryRequestSaveError) as exc_info:
            await repository.create(sample_request)

        assert str(exc_info.value) == "Unable to save delivery request."
        assert isinstance(exc_info.value.__cause__, RuntimeError)
