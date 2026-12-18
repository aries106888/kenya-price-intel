# Data Protection Impact Assessment (DPIA)

## 1. System Description
The Kenya Food Price Intelligence Platform collects public food market prices (KAMIS, WFP/World Bank) and weather indicators (NASA POWER) to publish weekly price forecasts and optional SMS/WhatsApp/USSD alerts for Kenyan farmers, traders, buyers, and county officials.

## 2. Personal Data Processed
- **Subscriber phone numbers**: Encrypted at rest (AES-256-GCM) with keyed HMAC for lookups.
- **Subscription preferences**: Commodity, county, language.
- **Consent metadata**: Timestamp and consent notice wording.
- **Pseudonymous feedback reporter IDs**: Keyed HMAC only (never raw phone numbers in `unverified_feedback`).

## 3. Risks Identified and Mitigations
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Unauthorized access to phone database | Low | High | AES-256-GCM encryption at rest, separate `PHONE_ENCRYPTION_KEY`, private DB network, least-privilege DB users |
| Accidental PII leakage in logs | Low | Medium | `mask_phone()` helper, structured logging without raw phone numbers |
| SMS spam / toll fraud | Medium | High | Opt-in consent, instant `STOP`, per-number/global daily caps, `+254` allowlist, global kill switch |
| False-alarm market panic from bad alert | Low | High | Mandatory human review queue (`AlertQueue.status = "pending_review"`) for all high-severity alerts |
| Data poisoning via feedback | Medium | Medium | Separate `unverified_feedback` table, rate limits, burst quarantine, consensus band, bounded blend weight |

## 4. Residual Risk and Review
Overall residual risk is assessed as **low-to-moderate** for MVP simulator operation. Re-run this DPIA before enabling live Africa's Talking / WhatsApp production traffic, onboarding new data sources, or adding more personal data fields.
