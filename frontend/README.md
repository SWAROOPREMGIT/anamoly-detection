# AnomalyGuard AI frontend

React, TypeScript, Vite, React Router, Axios, Recharts, and Lucide. The application uses the existing Flask API and can be reviewed with an explicit, generated-data demo.

## Run on macOS

Use Node.js 20 or later. The local verification used Node 24.7 and npm 11.5.1.

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev -- --host 127.0.0.1
```

Open the app or enable **Demo mode** in Settings for the generated-data walkthrough. [Local app](http://127.0.0.1:5173) · [Demo](http://127.0.0.1:5173/?demo=1) The banner identifies synthetic examples. Backend connectivity continues to use the real health check. The demo selection and imported reports live in the current app session. The URL flag explicitly enables the demo on reload.

Start the existing backend in a separate terminal if you need real integration. Reuse your team's working backend environment where possible. For a fresh environment, run these commands from the repo root. Loading a checkpoint also requires the team's configured weights and TensorFlow environment.

```bash
python3.12 -m venv venv/anomalyguard-app
source venv/anomalyguard-app/bin/activate
python -m pip install -r backend/requirements.txt
cd backend
HOST=127.0.0.1 PORT=5000 FLASK_DEBUG=False python app.py
```

## Run on Windows

From the repo root in PowerShell:

```powershell
Set-Location frontend
npm.cmd ci
Copy-Item .env.example .env.local
npm.cmd run dev -- --host 127.0.0.1
```

In a separate terminal at the repo root, use the team's backend environment or create it:

```powershell
py -3.12 -m venv venv\anomalyguard-app
.\venv\anomalyguard-app\Scripts\python.exe -m pip install -r backend\requirements.txt
$env:HOST = "127.0.0.1"
$env:PORT = "5000"
$env:FLASK_DEBUG = "False"
Set-Location backend
..\venv\anomalyguard-app\Scripts\python.exe app.py
```

## Connections and builds

| Variable | Use |
| --- | --- |
| BACKEND_PROXY_TARGET | Dev and preview proxy target for /api. Defaults to http://127.0.0.1:5000. |
| VITE_API_BASE_URL | Optional public backend origin such as http://127.0.0.1:5000. Use the origin without a trailing /api. Empty means same origin. |
| VITE_DEMO_MODE | Set to true to open this build in clearly labeled demo mode. The query parameter demo=0 overrides it. |

Vite-prefixed variables appear in the browser bundle. Use public environment values and keep credentials out of frontend configuration. For deployment, retain the existing hosting arrangement. An external API origin must be reachable from the browser. Same-origin hosting forwards /api and rewrites frontend routes to index.html.

```bash
npm run typecheck
npm run build -- --outDir .artifacts/build --emptyOutDir
npm run preview -- --outDir .artifacts/build --host 127.0.0.1 --port 4180
```

The three existing tracked dist files are retained for team compatibility. The build above uses the ignored .artifacts directory to avoid touching them. The rebuilt application is compiled from source with the current lockfile.

## Routes

| Route | Interface |
| --- | --- |
| / | Overview and system readiness |
| /detection | Authorized offline clip selection, upload, result, and history |
| /monitoring | Existing demo session state, start/stop controls, and prediction events |
| /cameras | Existing source configuration |
| /alerts | Event filtering, detail review, acknowledgement, and deletion |
| /analytics | Operational activity and imported validation |
| /models | Model Laboratory and evaluation file import |
| /settings | Theme, motion, backend information, and demo preference |

See [Design system](DESIGN.md), [API contract](API_CONTRACT.md), and [Team handoff](HANDOFF.md).

## Model reports

Use **Import evaluation** in the Model Laboratory. The file is parsed in-browser, limited to 512 KB, and held in memory. Supported inputs are the R3D-18 evaluation.json export and a frontend-owned version 1 JSON report. Neither needs a new backend route.

| v1 field | Format |
| --- | --- |
| version | 1 |
| model | r3d-18, convlstm, or two-stream |
| kind | validation for measured labeled data, or synthetic for software smoke results |
| dataset, split | Names from the measured run |
| samples | Optional nonnegative integer count. Use the same positive count for comparison. |
| protocol | Optional matching scoring protocol, e.g. the positive class and threshold. R3D-18 export uses Fight positive at 0.5. |
| splitFingerprint | Optional SHA-256 of the evaluation manifest, matching across comparable models |
| checkpoint | Optional report identifier |
| metrics | Object with accuracy, precision, recall, f1, and/or auc as probabilities from 0 to 1 |
| history | Optional array of epoch, trainLoss, validationLoss, trainAccuracy and validationAccuracy |
| confusion | Optional object with labels and square counts matrix, rows actual and columns predicted |
| roc | Optional array of fpr and tpr pairs from 0 to 1 |
| latency | Optional medianMs, hardware, batchSize and precision |

Comparisons require compatible validation inputs, split, protocol, fingerprint, and sample count. Synthetic reports appear as software verification. Use a source export with its actual checkpoint and metrics. The UI does not load checkpoint files. Legacy service confidence distributions measure scored activity. Evaluation accuracy requires known labels.

## Verification

```bash
npx playwright install chromium
npm test
npm run screenshots
```

Set PLAYWRIGHT_CHROME_CHANNEL=chrome to use locally installed Chrome. On PowerShell use `$env:PLAYWRIGHT_CHROME_CHANNEL = 'chrome'`. Screenshots, build files, and traces are written under .artifacts. Normal automated tests use scoped API mocks. The actual backend test is opt-in through ANOMALYGUARD_FLASK_CHECK=1 and needs a Vite proxy connected to an isolated Flask instance with empty storage and no weights. It uses GET requests only.

Browser preview depends on the selected file's codec. The 500 MiB Flask request cap includes upload overhead. Canceling the browser request cannot recall a clip already received by Flask. The backend can expose heuristic historical records without a model. Real analysis requires a loaded checkpoint and the frontend suppresses those records' prediction scores. Live controls act on existing authorized demo sources and the service sends inference events. The opt-in local browser webcam preview remains separate from those events.

Read [PROGRESS.md](PROGRESS.md) for the executed checks and measured bundle sizes.
