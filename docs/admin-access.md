# Admin access

The initial admin role is an allowlist-based Telegram role. Configure one or more numeric Telegram account IDs in `ADMIN_TELEGRAM_USER_IDS`:

```dotenv
ADMIN_TELEGRAM_USER_IDS=123456789,987654321
```

Separate IDs with commas. Whitespace is accepted and duplicate values are removed. Values must be positive integers. Leave the setting empty to disable admin access.

Authorization uses `message.from_user.id`, not a Telegram username. The configured IDs are validated in `core.config.Settings` and supplied to handlers through aiogram dispatcher workflow data. The reusable `AdminFilter` protects admin-only handlers and fails closed when the allowlist is empty.

For now, an authorized admin who sends `/start` receives the admin welcome message only. The customer delivery entry point, including its pending-payment lookup and delivery button, remains unchanged for everyone else. The wording is stored in `src/bot/messages.json`.
