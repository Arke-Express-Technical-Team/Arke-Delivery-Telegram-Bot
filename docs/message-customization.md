# Updating Telegram Message Copy

All customer-facing Telegram messages and button labels are stored in
`src/bot/messages.json`. This keeps wording separate from the handlers,
conversation states, validation, pricing, and persistence logic.

## How to change a message

1. Open `src/bot/messages.json`.
2. Edit the value for the relevant key. Keep the key unchanged.
3. Preserve valid JSON syntax, including double quotes and commas.
4. Restart the bot so it loads the updated copy.

No handler or service changes are needed for ordinary wording updates.

## Dynamic placeholders

Some messages include values supplied by the bot at runtime. Keep these
placeholders exactly as written when editing the surrounding text:

| Message key | Required placeholder |
| --- | --- |
| `selected_pickup_line` | `{pickup_name}` |
| `dropoff_button_label` | `{location_name}`, `{currency}`, `{amount:,.2f}` |
| `review_summary` | `{review_prompt}`, `{pickup_name}`, `{dropoff_name}`, `{currency}`, `{amount:,.2f}` |
| `save_success_message` | `{request_code}` |
| `payment_email_prompt_message` | `{request_code}` |
| `payment_retry_prompt_message` | `{request_code}` |
| `payment_unavailable_message` | `{request_code}` |
| `payment_initialization_failed_message` | `{request_code}` |
| `payment_checkout_message` | `{request_code}`, `{amount:,.2f}` |
| `payment_success_message`, `payment_cancelled_message` | `{request_code}` |

Do not remove or rename placeholders. The application supplies these values
from the selected locations, the existing pricing service, and the saved
request result.

## Scope and safety

- Message copy can be changed here without changing application logic.
- Location names and delivery prices are not configured here. They continue
  to come from the approved location catalogue and pricing data.
- Callback data and button actions are not configurable here. Changing those
  would affect the conversation logic and is intentionally kept in code.
- Keep messages clear and concise, and do not promise a service or outcome
  that the bot does not currently support.
- Run the test suite and CI after changing the configuration.
