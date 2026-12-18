# USSD Menu Flow (`docs/ussd_flow.md`)

- **Session state**: Stored server-side keyed by sanitized `session_id` (never trusted from client).
- **Input sanitization**: Non-alphanumeric characters stripped, max 32 chars per segment.

## Menu Steps
1. **Step 0 (Empty input)**:
   - `CON Kenya Food Prices\n1. English\n2. Kiswahili`
2. **Step 1 (Language selected)**:
   - EN: `CON Select commodity:\n1. Maize\n2. Beans\n3. Potatoes`
   - SW: `CON Chagua zao:\n1. Mahindi\n2. Maharagwe\n3. Viazi`
3. **Step 2 (Commodity selected)**:
   - EN: `CON Enter county name (e.g. Nairobi, Nakuru, Kisumu):`
   - SW: `CON Andika jina la kaunti (mfano: Nairobi, Nakuru, Kisumu):`
4. **Step 3 (County entered)**:
   - `END` response with latest market price in `KES/kg` and non-guarantee notice.
