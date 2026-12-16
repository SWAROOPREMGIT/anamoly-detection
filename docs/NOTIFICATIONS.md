# Emergency notifications (SMS, WhatsApp, email)

Personal notifications are an **optional** layer. VeoNex keeps working without an account or a login.

## Data and verification

The existing SQLite account store (`backend/results/accounts.db`) is migrated in place:

- Contact fields: full name, email, mobile, WhatsApp number and country code.
- Verification flags for email, mobile and WhatsApp, with expiring tokens/OTPs.
- Channel preferences and delivery history (`channel_notifications`, unique per event/user/channel).

Email uses a one-time secure link (`/api/account/verify-email/<token>`, 24 h default).
Mobile and WhatsApp use separate six-digit OTPs (10 min default, 60 s resend throttle).
Only verified contacts can receive emergency alerts.

## Provider configuration

Copy `backend/.env.example` to `backend/.env` and fill in only the providers you use. Never commit real credentials.

| Channel | Required values |
| --- | --- |
| SMS (Twilio) | `SMS_PROVIDER=twilio`, `SMS_ACCOUNT_SID`, `SMS_AUTH_TOKEN`, `SMS_FROM_NUMBER` |
| SMS (MSG91) | `SMS_PROVIDER=msg91`, `SMS_API_KEY`, `SMS_SENDER_ID` |
| WhatsApp Cloud API | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, optional `WHATSAPP_TEMPLATE_NAME` / `WHATSAPP_TEMPLATE_LANG` |
| Email (SMTP) | `EMAIL_PROVIDER=smtp`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_FROM_ADDRESS` |
| Email (Brevo) | `EMAIL_PROVIDER=brevo`, `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, `BREVO_SENDER_NAME` |

Without provider credentials, messages are written to `backend/results/notification_outbox.log` for local development. That is not delivery.

### Brevo

`EMAIL_PROVIDER=brevo` sends through `POST https://api.brevo.com/v3/smtp/email` with the `api-key` header. The sender must be a Brevo-verified address. A `201` response with a `messageId` is stored as the provider message ID; that means **accepted**, not delivered. A delivery-status webhook would be required before the dashboard can show `Delivered`, so it currently shows `Sent` after acceptance.

Configure `backend/.env`:

```env
EMAIL_PROVIDER=brevo
BREVO_API_KEY=
BREVO_SENDER_EMAIL=
BREVO_SENDER_NAME=VeoNex
```

## Dispatch path

`LivePipeline` confirmed alert → `emergency_notification_service.enqueue_alert()` → SQLite delivery rows → background worker → SMS / WhatsApp / email → status saved.

- Uses the existing confidence threshold, consecutive-clip confirmation and cooldown.
- Deduplicated by `(event_id, user_id, channel)`.
- Up to `NOTIFICATION_MAX_ATTEMPTS` attempts with backoff.
- Provider message IDs, timestamps and errors are stored.
- Only users associated with the alert's camera are targeted.

## API (authenticated, `/api/account`)

| Method | Path | Purpose |
| --- | --- | --- |
| GET/PUT | `/profile` | Read or update contact details |
| GET/PUT | `/notifications/preferences` | Channel opt-in |
| POST | `/send-otp` | Email link or phone/WhatsApp OTP (`channel`) |
| POST | `/verify-phone` | Verify mobile OTP |
| POST | `/verify-whatsapp` | Verify WhatsApp OTP |
| GET/POST | `/verify-email/<token>` / `/verify-email` | Email link or token |
| POST | `/notifications/test` | Explicit test message (`channel`) |
| GET | `/notifications/history` | This user's channel deliveries |

All account routes are session-protected and return only the signed-in user's data.
Anonymous visitors keep full access to detection, monitoring, analytics and cameras.

## Testing

`tests/test_emergency_notifications.py` uses mocked providers and covers templates, E.164 validation, provider success/failure, retries, verification and preferences, duplicate prevention, multi-user isolation, the live-pipeline enqueue hook, masked history and the authenticated API.

## Deployment notes

- Run one backend worker process for the in-process delivery queue.
- Set `NOTIFICATION_WORKER_ENABLED=false` only for tests or if draining the queue manually.
- WhatsApp business-initiated messages require approved templates.
- Indian SMS requires DLT-registered sender/templates for the chosen aggregator.
- The SSE in-app stream and the delivery queue are in-process; the database keeps history across restarts.
