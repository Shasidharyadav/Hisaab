# Hisaab agent/developer instructions

Read README, docs/AI_NATIVE.md, docs/ARCHITECTURE.md, docs/DATA_MODEL.md, docs/SECURITY.md and docs/BUILD_PLAN.md before editing. Treat develop as the integration branch and use a scoped feature branch/PR. Do not modify main without explicit release direction.

## Non-negotiable invariants
- Start empty. Test fixtures only in disposable test storage.
- No secrets, service account key files, actual customer records or raw voice in repository.
- AI may read shop-scoped data and prepare reviewable drafts. Never give Gemini or ADK direct financial commit authority.
- Shared policy owns integer money, unit conversion, stock/credit limits and revalidation.
- Authenticated server membership determines tenant. Never trust a client-provided shop ID or model-provided identity.
- Atomic writes, idempotent retries, stale draft rejection and explicit confirmation must be preserved.
- Missing cloud credentials produce a clear error, never fabricated AI output.
- Local mode is loopback-only; Cloud Run requires authenticated production mode.

## Delivery expectations
Run affected tests, verify CI, update docs and state real limitations. Do not claim a cloud service works from emulator tests or SDK imports. Do not claim managed ADK deployment or measured accuracy/cost without evidence. Prefer narrow additions to the approved kirana use case before broader platform features.
