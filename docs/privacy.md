# Privacy Policy and Kenya Data Protection Act, 2019 Compliance

## 1. Lawful Basis and Purpose Limitation
- **Lawful basis**: Explicit opt-in consent recorded with timestamp and wording (`subscribers.consent_at`, `subscribers.consent_text`).
- **Purpose limitation**: Subscriber phone numbers are used strictly to send requested food price alerts and updates for selected commodities and counties.

## 2. Data Minimization and Security
- Only the minimum fields required are collected: encrypted phone number (AES-256-GCM), keyed HMAC lookup hash, chosen commodity, county, language (`en` or `sw`), and consent timestamp.
- Full phone numbers are never logged (masked as `+2547****678`).
- Outbound messaging is restricted to `+254` by default with daily per-number and global spending caps.

## 3. Retention Schedule
- Active subscriptions are retained only while opted in.
- Users who send `STOP` / `ACHA` are immediately deactivated (`active = False`).
- Inactive records are eligible for automatic purge after 90 days; erasure requests trigger immediate hard deletion (`delete_subscriber_data`).

## 4. Data Subject Rights
Subscribers have the right to:
1. **Access** their stored subscription preferences.
2. **Correction** of county, commodity, or language.
3. **Deletion (erasure)** via `delete_subscriber_data`.
4. **Objection / Opt-out** instantly via `STOP`.

## 5. Privacy Notice (English)
"By subscribing, you agree to receive food price updates and forecasts for your selected commodity and county. We encrypt your phone number, never sell or share it, and only use it for price alerts. Forecasts are estimates, not price guarantees. Reply STOP anytime to unsubscribe or request deletion."

## 6. Ilani ya Faragha (Kiswahili)
"Kwa kujisajili, unakubali kupokea taarifa na makadirio ya bei za chakula kwa zao na kaunti uliyochagua. Namba yako ya simu imesimbwa kwa usalama, haiuzwi wala haishirikiwi, na inatumika tu kwa arifa za bei. Makadirio si hakikisho la bei. Tuma STOP wakati wowote kujitoa au kuomba kufutwa kwa data yako."

## 7. Human Action Required: ODPC Registration
Before public production launch, the platform operator must prepare and submit registration with Kenya's **Office of the Data Protection Commissioner (ODPC)** as a data controller/processor. Prepare:
- Organization legal details and physical address.
- Data Protection Officer (DPO) contact details.
- Copy of this privacy policy (`docs/privacy.md`) and DPIA (`docs/dpia.md`).
- Security safeguards summary (`docs/security_report.md`).
