# Developer guide

## Local setup

Install Git and Python 3.11 or 3.12. Clone the repository and switch to develop. Create an isolated environment.

**macOS/Linux**

```bash
git clone https://github.com/Shasidharyadav/Hisaab.git
cd Hisaab
git switch develop
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Windows PowerShell**

```powershell
git clone https://github.com/Shasidharyadav/Hisaab.git
cd Hisaab
git switch develop
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

If Python 3.12 is not installed, use your installed supported version. If activation is blocked by execution policy, use `.\.venv\Scripts\python.exe` directly instead of weakening machine-wide policy. No Node.js build, DB server or API key is needed for the local manual workflow. Do not set production mode for this quick start.

Open the localhost app and /docs. Add a product, add a customer, record a sale, verify stock/credit and record repayment. Data persists in the local SQLite file. Do not use private customer data in insecure local demos. Use HISAAB_DB with a separate file for experiments.

## Optional real AI on localhost

Install `requirements-cloud.txt` and Google Cloud CLI. Sign in with an authorized account:
```sh
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```
Copy .env.example to .env (PowerShell: Copy-Item .env.example .env; Unix: cp .env.example .env). Fill GOOGLE_CLOUD_PROJECT and model/region values with actual entitlement. Keep HISAAB_MODE=local. Start:
```sh
python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000
```
Cloud-enabled local mode uses SQLite for business records; only AI calls go to Vertex AI. No local credentials are sent to the browser. Project presence in /api/config is a configuration flag, not a successful provider connection. Check access and billing before calling models.

| Variable | Role |
|---|---|
| HISAAB_MODE | local or production |
| HISAAB_DB | Local SQLite path only |
| GOOGLE_CLOUD_PROJECT | Authorized project |
| GOOGLE_CLOUD_LOCATION | Live region, also configure compatible ADK/Vertex model |
| GOOGLE_GENAI_USE_VERTEXAI | Vertex AI routing for GenAI/ADK |
| GEMINI_LIVE_MODEL | Actual accessible native-audio model ID |
| GEMINI_PLANNER_MODEL | Actual accessible ADK model ID |
| HISAAB_ORIGIN | Production exact HTTPS origin |
| FIREBASE_WEB_API_KEY | Firebase sign-in project configuration |
| HISAAB_AI_TEXT_DAILY / HISAAB_AI_LIVE_DAILY | Per-shop daily quota (defaults 100/30) |

The sample uses Gemini 3.5 Flash-Lite for typed commands, extraction and
recorded-audio fallback, and Gemini 3.8 Live for streaming audio. Google lists
`asia-south1` as a model endpoint for both. Verify model access, processing
location and quotas for your project. The configuration does not change
settings on any existing deployment. Use gcloud ADC locally and a runtime
service identity on Cloud Run. See [model availability and lifecycle](https://cloud.google.com/vertex-ai/generative-ai/docs/learn/model-versions).

## Test commands

```sh
python -m pytest -q tests/test_core.py tests/test_security.py
python -m pip install playwright
python -m playwright install chromium
python -m pytest -q tests/test_mobile.py
```

On Linux if browser dependencies are missing use `python -m playwright install --with-deps chromium` with appropriate permissions. Mobile tests launch a disposable local server and DB; no actual cloud credentials. For Firestore emulator, install google-cloud-firestore, start the emulator in a dedicated shell:
```sh
gcloud beta emulators firestore start --host-port=127.0.0.1:8081 --project=hisaab-test
```
In a separate shell set FIRESTORE_EMULATOR_HOST=127.0.0.1:8081 (PowerShell: $env:FIRESTORE_EMULATOR_HOST="127.0.0.1:8081"; Unix: export FIRESTORE_EMULATOR_HOST=127.0.0.1:8081). Run `python -m pytest -q tests/test_firestore.py`. Stop emulator and remove the env variable before live work. CI uses an emulator container rather than production Firestore. Tests for unavailable optional dependencies or emulator may be skipped; a skipped test is not a pass.

## Troubleshooting

| Symptom | Check |
|---|---|
| App won't start | Python version, activated environment, port, HISAAB_MODE and DB path |
| Empty dashboard | Expected before catalogue/customer setup |
| Cloud configured but voice errors | ADC, project, APIs, model entitlement, region, billing and network |
| Microphone unavailable | Localhost or HTTPS, browser permission, supported AudioWorklet |
| Draft won't confirm | Read policy issue, stock, payment split, expiry or stale state; prepare new draft |
| Login fails in cloud | Firebase sign-in provider, account, membership, cookie, origin, API key and service identity permissions |
| Firestore tests skipped | Emulator env and SDK installed |
| Mobile PWA stale assets | Check service worker update, reload; do not clear local queued audio without consent |

Use the deployment guide for authenticated production, not local-mode instructions.
