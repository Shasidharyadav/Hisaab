# Mobile product

## User flow
1. Home → Add your first product. Supply actual price, stock, unit and threshold.
2. Stock → receive a delivery; Credit → create customers and record repayments.
3. Voice → live mic / ADK command (requires configured Google Cloud) or manual sale.
4. Review calculated amounts, address validation issues and confirm once. Discard invalidates the draft on the server.
5. Activity → see transactions, reorder suggestions and real AI telemetry.

## Delivery
The prototype is an installable PWA, not a native Android or iOS binary. Localhost supports microphone access. On phones an HTTPS environment is needed, and access must be protected (authentication, authorization and persistent data storage). Do not point an unauthenticated local demo at the public internet or enter personal customer data into an unsecured deployment.

## Quality gate
- CI checks backend policies and runs a mobile-viewport browser flow against a temporary empty DB.
- Real voice and ADK calls require an authorized project, ADC, model entitlement and enabled APIs. Offline audio is queued locally with user consent, never automatically committed.
- Production release additionally needs Firebase Auth/tenant isolation, Firestore, durable offline sync, robust session expiry/reconnection, cloud deployment, device testing, noise and language benchmarks, privacy/retention review, and actual billing measurements.
