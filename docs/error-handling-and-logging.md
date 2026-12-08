# Error handling and logging conventions

## Error categories

- **Expected business outcome**: a valid operation has no configured result, such as a missing price. Return the documented result (currently None) and let the caller show a clear, safe response. Do not log normal user mistakes as ERROR.
- **Validation error**: reject invalid user input at the Telegram/application boundary and explain what can be corrected.
- **Application/domain exception**: raise a named exception when an operation cannot proceed. Keep the message safe for callers; avoid including credentials or personal data.
- **Infrastructure failure**: database, network, or Telegram API failures should be logged with exception context and handled at the boundary where retry/fallback is meaningful. Do not silently replace failures with fake successful values.

## Logging

- Use a module-level logger: logging.getLogger(__name__).
- Use INFO for lifecycle milestones, WARNING for recoverable unexpected conditions, and ERROR/exception logging for failures that prevent an operation.
- Prefer structured context in the log message, such as request ID or module operation, where available.
- Never log BOT_TOKEN, environment contents, full secrets, or unnecessary customer personal data.
- User-facing Telegram messages must not expose stack traces, database details, or internal exception text.

## Handler boundary

Handlers translate known domain outcomes into Telegram responses. They should not catch every exception and continue as if the operation succeeded. Unexpected exceptions should reach the framework's error handling/logging after any appropriate safe user response.

## Testing

Test expected missing-data outcomes separately from raised failures. Assert that errors do not create a successful delivery request or display an invented price.
