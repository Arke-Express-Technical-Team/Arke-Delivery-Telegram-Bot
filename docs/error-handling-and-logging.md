# Error handling and logging conventions

## Error categories

- **Expected business outcome**: a valid operation has no configured result, such as a missing price. Return the documented result (currently `None`) and let the caller show a clear, safe response. Do not log normal user mistakes as ERROR.
- **Validation error**: reject invalid user input at the Telegram/application boundary and explain what can be corrected.
- **Application/domain exception**: raise a named exception when an operation cannot proceed. Keep exception messages suitable for internal handling; avoid including credentials or unnecessary personal data.
- **Infrastructure failure**: database, network, or Telegram API failures should be logged with exception context and handled at the boundary where retry/fallback is meaningful. Do not silently replace failures with fake successful values.

## Logging

- Use a module-level logger: `logging.getLogger(__name__)`.
- Use INFO for lifecycle milestones, WARNING for recoverable unexpected conditions, and ERROR/exception logging for failures that prevent an operation.
- Prefer structured context in the log message, such as request ID, Telegram update ID, or module operation, where available.
- Never log `BOT_TOKEN`, environment contents, full secrets, or unnecessary customer personal data.
- Use `logger.exception(...)` inside an exception handler when a traceback is useful for debugging. This records technical details in application logs, not in the Telegram chat.
- User-facing Telegram messages must not expose stack traces, database details, internal exception text, file paths, or other implementation details.

## User-facing error messages

Users should receive a clear, friendly message that tells them the operation could not be completed and, when useful, what they can do next. They should not see raw Python exceptions or tracebacks.

Examples:

| Situation | Telegram response |
|---|---|
| Invalid or incomplete input | "That location isn't on the list. Please choose one of the available locations." |
| No approved price is configured | "We can't calculate the delivery fee for that route right now. Please try another route or contact support." |
| Unexpected application error | "Sorry, something went wrong while processing your request. Please try again shortly." |
| Temporary service failure | "We're having trouble processing your request right now. Please try again in a few minutes." |

Keep messages specific enough to be useful, but do not include the underlying exception or sensitive details. Do not claim a request succeeded if it failed or its status is unknown.

## Handler and orchestration boundary

Handlers and the application orchestration layer are responsible for translating known outcomes and failures into Telegram responses:

1. Handle expected validation and domain outcomes where the application can give a meaningful, corrective response.
2. Catch exceptions only when the current layer can recover, retry, roll back, or return an appropriate result. Do not catch an exception just to suppress it.
3. For unexpected failures, allow the exception to reach the centralized framework/application error handler.
4. The centralized handler should log the technical exception and relevant safe context for developers, then attempt to send a generic user-friendly message to the affected chat when a reply is possible.
5. If sending the error message also fails (for example, Telegram is unavailable), log that failure as well. Avoid repeatedly raising or logging the same exception at multiple layers.

A centralized error handler is a suitable place for a final safety net; it does not replace local handling of expected errors. Ensure the exception is logged once with traceback context and that no technical details are sent to the user.

## Testing

Test expected missing-data outcomes separately from raised failures. Assert that:

- Invalid input receives a helpful correction message.
- Unexpected exceptions produce a generic user-facing message, while technical details are recorded in logs.
- User-facing responses do not contain exception text or traceback details.
- Errors do not create a successful delivery request or display an invented price.
- Failed operations are not reported as successful.
