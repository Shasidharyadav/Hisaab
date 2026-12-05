# Offline quality V3

This candidate adds no production provider integration. It includes:
- SQLite verified online backup to a newly created private file and restore into a separate fresh file. Integrity and independent historical aggregate scan must agree. Existing destinations are refused. Local data includes approval tokens and private records; restrict access, encrypt and retain securely. Stop the gateway before switching files; never replace a live database or delete its WAL sidecar. Verify restore and replay in a disposable fixture first. The command is also a restore-to-new-path operation. No remote or Firestore backup claim.
- Crash injection in a subprocess after stock/balance/outbox writes but before receipt insert/commit, for DELETE and WAL. Recovery and retry must produce exactly one transaction. This is process death, not hardware or filesystem power-loss validation.
- 1,000 seeded randomized ledger operations against an independent Decimal half-up calculation, with stock, credit, replay, cancellation, denial and aggregate reconciliation. Four deterministic seeds are reported by pytest.
- 100 synthetic English, Telugu, Hindi, Hindi-English and Telugu-English **mock tool contracts**. The fixture labels supply the model's supposed decisions; tests validate tool argument conversion, exact quantities, prices and explicit approval, not language understanding, actual provider behavior or voice accuracy. Additional malformed arguments, forbidden commit tool, tool/model budgets, cancellation and invalid audio checks; six new exact localized read-only phrases. No fuzzy mutation shortcut.
- One-hour loopback soak using current synthetic 1k catalogue, RSS trend samples, request error count and final financial invariants. Not an assertion of leak-free behavior, not a six-hour or production soak.
- Coverage JSON, provisional targeted 65% combined line gate and standalone HTML evidence report (escaped input, no remote assets). Coverage is for selected modules and tests, not overall repo coverage. Complexity/architecture thresholds require a measured baseline; no arbitrary new enforcement.

Commands:
```sh
python -m scripts.backup_sqlite source.sqlite3 new-private-backup.sqlite3
python -m pytest -q tests/test_offline_recovery.py tests/test_randomized_ledger.py tests/test_offline_tool_contracts.py tests/test_multilingual_reports.py
python -m scripts.reliability_audit --profile soak --soak-seconds 3600 --output v3-soak/soak.json
python -m scripts.render_audit_report --input v3-soak --output v3-soak/report.html
```

Do not run against real customer databases in CI. The fixture set may later be independently labeled and used as a starting point for authorized live trials. The fixture-generated labels are not independent model-quality evidence. Do not enable production WAL or change default durability on the strength of these tests alone.
