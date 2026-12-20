# Shared contracts and module boundaries

These interfaces are the integration baseline. Discuss changes before dependent modules implement against them.

## Domain models

In models/delivery.py:

- LocationCategory: StrEnum with FEMALE_HALL, MALE_HALL, and OTHER values.
- Location(id: str, name: str, category: LocationCategory = LocationCategory.OTHER, requires_manual_arrangement: bool = False): stable ID, display name, classification, and manual-arrangement flag.
- PricingResult(amount: Decimal, currency: str = "NGN"): money uses Decimal, not float.
- DeliveryRequest(pickup, dropoff, price): prepared request payload.
- ManualArrangementRequiredError: raised when a selected location cannot proceed through normal request preparation.
- RequestStatus: initial vocabulary; persistence and transitions are not implemented.

## Approved pickup data

In data/locations/approved_pickup_locations.py:

- APPROVED_PICKUP_LOCATIONS is the single source of truth for the pickup options currently represented in code (14 records). Earlier documentation says 15 because Cafe 1 and 2 may have been counted separately; the central file currently models them as one combined record. Confirm before splitting that record.
- Female halls: Deborah, Lydia, Dorcas, Mary.
- Male halls: Joshua, John, Peter, Daniel, Paul, Joseph.
- Other locations: Chapel, Cafe 1 and 2, CMSS, and Other.
- Every hall is an individual Location record with the corresponding LocationCategory. The non-hall locations use OTHER.
- Other has requires_manual_arrangement=True. It is a conversation handoff, not a location to price or submit.
- LocationService() loads the central catalogue by default. It exposes list_locations(), get_location(), list_female_halls(), list_male_halls(), list_other_locations(), classify_location(), and location_exists().

## Pricing data

In data/pricing/delivery_prices.py:

- DELIVERY_PRICES is the single source of truth for confirmed delivery fees.
- Chapel-to-hall fees are keyed by individual destination IDs.
- Hall-to-hall fees remain keyed by the four confirmed category pairs: female_halls -> female_halls (700), male_halls -> male_halls (800), female_halls -> male_halls (850), and male_halls -> female_halls (850).
- PricingService first checks an exact ID pair. If that is absent and both locations are halls, it maps their categories to the existing hall-group pricing keys.
- This category mapping applies the already confirmed group prices to individual halls. It does not create additional price amounts or infer a reverse route.
- Only configured combinations are priced. No default amount or estimate is allowed.

## Service interfaces

In services/contracts.py:

- LocationProvider.list_locations() -> list[Location]
- LocationProvider.get_location(location_id) -> Location | None
- LocationProvider.list_female_halls() -> list[Location]
- LocationProvider.list_male_halls() -> list[Location]
- LocationProvider.list_other_locations() -> list[Location]
- LocationProvider.classify_location(location_id) -> LocationCategory | None
- LocationProvider.location_exists(location_id) -> bool
- PricingProvider.calculate(pickup, dropoff) -> PricingResult | None
- DeliveryRequestRepository.create(request) -> str

In services/validation.py:

- `resolve_location(location_provider, location_id) -> Location` resolves a customer-supplied ID through the existing LocationProvider.
- `InvalidLocationError` is raised for non-string, empty, whitespace-only, or unknown location IDs.
- Provider/infrastructure exceptions are not converted into validation errors and must reach the appropriate error boundary.

PricingProvider.calculate accepts the selected pickup and drop-off Location values. It returns None when the route is not configured or either location requires manual arrangement. DeliveryService.prepare_request raises ManualArrangementRequiredError before calling the pricing provider when either location is marked for manual arrangement.

## Module expectations

- **Locations**: accepts location IDs/domain values and returns approved Location objects and classifications. No Telegram imports.
- **Pricing**: accepts two Location values and returns PricingResult or None. Resolves exact pairs or the confirmed hall-category pair. No Telegram handlers, keyboards, FSM, or message objects.
- **Delivery request**: coordinates preparation/creation through contracts; does not implement pricing rules.
- **Telegram conversation**: owns prompts, buttons, and state; calls services and renders results. It must check the manual-arrangement flag and show the owner-contact instruction rather than proceeding to drop-off/pricing.
- **Validation/error handling**: reusable application validation stays independent of aiogram; the Telegram boundary translates expected validation outcomes and delegates unexpected failures to the centralized error router.

## Contract-change procedure

1. Explain why and which modules are affected in the GitHub issue/PR.
2. Propose the smallest compatible change.
3. Update model/interface definitions and this document.
4. Update the documented scenarios in docs/testing-scenarios.md.
5. Notify dependent issue owners before merge.

## Delivery Request Repository

In services/contracts.py and repositories/delivery_request_repository.py:

- `DeliveryRequestRepository.create(request) -> str`: Saves a delivery request and returns its unique identifier.
- `DeliveryRequestSaveError`: Raised when persistence fails. Implementations must wrap underlying storage errors in this exception.
- `InMemoryDeliveryRequestRepository`: Temporary in-memory implementation for development and testing. **Not for production use.** Must be replaced with a persistent database implementation after storage technology approval.

### Contract-change procedure (addition)

1. Explain why and which modules are affected in the GitHub issue/PR.
2. Propose the smallest compatible change.
3. Update model/interface definitions and this document.
4. Update the documented scenarios in docs/testing-scenarios.md.
5. Notify dependent issue owners before merge.
