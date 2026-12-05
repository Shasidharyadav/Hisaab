# Evaluation

Seed commands are written fixtures, not audio recordings or measured outcomes. Expand to 100+ trials with consent, held-out speakers, clean and noisy settings. Report exact canonical IDs, quantities, cash allocation and safe handling of invalid requests. Use relative monotonic timestamps; separate approval delay. Leave unavailable usage values blank rather than zero. Record actual billed costs in USD, including retries, and reconcile with provider billing.

## V3 starter cases

`v3_workloads.json` provides text-only English, Hindi, Telugu and code-switched
examples for the V3 tool names. The evaluator creates each catalogue inside its
own temporary SQLite database. These cases have not been run against the live
provider in this work. Add authorized audio cases and independent correctness
labels for the final comparison.

```sh
python -m scripts.evaluate_cloud --manifest evals/v3_workloads.json --max-cases 12
```

Add `--apply` only when an authorized Vertex project and ADC are configured.
This measures typed ADK and optional Speech-to-Text, with zero issuance of
commit requests. Gemini Live needs a separate WebSocket trial that measures
device timestamps and checks cancellation and tool outcomes.
