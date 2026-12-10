# Error handling and logging conventions

## Error categories

- **Expected business outcome**: a valid operation has no configured result, such as a missing price. Return the documented result (currently None) and let the caller show a clear, safe response. Do not log normal user mistakes as ERROR.
- **Manual arrangement required**: a selected option is valid to display but cannot continue through the normal delivery flow. Other requires the customer to contact the owner directly via Telegram DM. Treat this as a handled business outcome, not an unexpected system error.
- **Validation error**: reject invalid user input at the Telegram/application boundary and explain what can be corrected.
- **Application/domain exception**: raise a named exception when an operation cannot proceed. Keep exception messages suitable for internal handling; avoid including credentials or unnecessary personal data.
- **Infrastructure failure**: database, network, or Telegram API failures should be logged with exception context and handled at the boundary where retry/fallback is meaningful. Do not silently replace failures with fake successful values.

## Pricing outcomes

PricingService checks an exact location-ID pair first. For hall-to-hall selections, it then maps the selected hall categories to the existing owner-confirmed hall-group pricing keys. It returns None when neither lookup finds a configured pair. None is an expected business outcome, not a system failure. The caller must not substitute a default, estimated, reverse-direction, or previously cached fee.

Locations marked requires_manual_arrangement are not eligible for normal pricing. DeliveryService raises ManualArrangementRequiredError before invoking the pricing provider; PricingService also returns None if called directly with such a location. This second check protects the pricing boundary from accidental direct use.

## Logging

- Use a module-level logger: logging.getLogger(__name__).
- Use INFO for lifecycle milestones, WARNING for recoverable unexpected conditions, and ERROR/exception logging for failures that prevent an operation.
- Prefer structured context in the log message, such as request ID, Telegram update ID, or module operation, where available.
- Never log BOT_TOKEN, environment contents, full secrets, or unnecessary customer personal data.
- Use logger.exception(...) inside an exception handler when a traceback is useful for debugging. This records technical details in application logs, not in the Telegram chat.
- User-facing Telegram messages must not expose stack traces, database details, internal exception text, file paths, or other implementation details.

## User-facing responses

Users should receive a clear, friendly message that tells them what happened and, when useful, what they can do next. They should not see raw Python exceptions or tracebacks.

| Situation | Telegram response |
|---|---|
| Invalid or incomplete input | "That location isn't on the list. Please choose one of the available locations." |
| Other pickup selected | "This pickup location requires a separate arrangement. Please contact the Arke Express owner directly via Telegram DM. Your delivery request cannot continue here." |
| No approved price is configured | "We can't calculate the delivery fee for that route right now. Please try another route or contact support." |
| Unexpected application error | "Sorry, something went wrong while processing your request. Please try again shortly." |
| Temporary service failure | "We're having trouble processing your request right now. Please try again in a few minutes." |

The Other response is a normal business handoff, not a system failure. The reusable message is defined in src/bot/messages.py. The conversation handler should display it and stop the normal request flow when the selected location has requires_manual_arrangement=True.

Keep messages specific enough to be useful, but do not include the underlying exception or sensitive details. Do not claim a request succeeded if it failed or its status is unknown.

## Handler and orchestration boundary

1. Handle expected validation and domain outcomes where the application can give a meaningful, corrective response.
2. Catch ManualArrangementRequiredError and display the owner-contact instruction; do not treat it as an unexpected error or continue to pricing.
3. Catch other exceptions only when the current layer can recover, retry, roll back, or return an appropriate result. Do not catch an exception just to suppress it.
4. For unexpected failures, allow the exception to reach the centralized framework/application error handler.
5. The centralized handler should log the technical exception and relevant safe context for developers, then attempt to send a generic user-friendly message to the affected chat when a reply is possible.
6. If sending the error message also fails (for example, Telegram is unavailable), log that failure as well. Avoid repeatedly raising or logging the same exception at multiple layers.

## Validation scenarios

The scaffold contains documentation of expected scenarios only. See docs/testing-scenarios.md for the cases covering invalid locations, hall classification, manual-arrangement handling, pricing outcomes, logging, and user-facing error messages. No executable test code or pytest CI step is included at this stage.
