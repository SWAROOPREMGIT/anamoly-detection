# Frontend progress

## Git and baseline

- Pushed the independently reviewed R3D-18 commits and created draft PR [#4](https://github.com/SWAROOPREMGIT/anamoly-detection/pull/4).
- Created abhijith/frontend-redesign at fetched origin/main commit 3ef4460. A linked checkout under .codex/worktrees/anomalyguard-frontend/anamoly-detection isolates the model workspace. The worktree is protected by the desktop filesystem sandbox, so frontend files are edited and tested in a writable scratch copy before a reviewed sync to the branch.
- Audited the six public routes, React/Vite lockfile, status and result handling, backend endpoint implementations, tracked dist files, and model branch metadata. See [API_CONTRACT.md](API_CONTRACT.md).
- Main's evaluation-looking training JSON lacks reliable provenance. Its detection results can also come from a fallback heuristic. The redesign separates confirmed model activity, imported validation evidence and explicit demonstration data.

## Design and application phases

- The original frontend passed its lockfile build and loaded in Chrome at 1440 × 900. The baseline emitted 1,671.72 kB entry JavaScript (464.59 kB gzip) and 57.16 kB CSS (9.34 kB gzip).
- Rebuilt the shell, eight routes, theme provider and token styles in src/. The original six URLs are intact. The six old Three.js, motion, and utility-CSS component groups were replaced by route-level React components and shared CSS. Removed dependencies after removing their imports.
- Added centralized API contracts, normalizers, request cancellation, retries for safe reads, and explicit in-memory demo fixtures. Added local JSON research import, with comparison gated on a matching validation protocol and manifest. Model readiness comes from main and reviewed branch metadata. Full RWF-2000 training remains pending.
- Upload preview uses a local object URL. Real upload and demo session start require a loaded backend model. Historical fallback scores and unverified event confidence are withheld. Camera source addresses are omitted from record displays.

## Verification and visual review

- TypeScript strict and unused-symbol checks passed. The production build emitted 266.30 kB entry JavaScript (88.36 kB gzip), 27.21 kB CSS (6.54 kB gzip), and a lazy 111.20 kB gzip chart chunk. The preceding build and this build used Vite 5.4.21.
- The final command ANOMALYGUARD_FLASK_CHECK=1 PLAYWRIGHT_CHROME_CHANNEL=chrome npm test passed 22 checks. Eight cover adapters and validation helpers. Browser checks exercise original routes, file validation, mocked multipart upload and late-response cancellation, acknowledged events, model import, responsive layout, and theme persistence. One read-only check ran against the actual Flask source using temporary storage and no checkpoint. Live inference and real data mutations require the team's trained environment.
- Chrome loaded all eight routes from the production preview without console warnings or errors. The same-origin preview proxy reached the scratch Flask health endpoint. No backend source changes were needed.
- First visual review found page-wide overflow in the mobile tables. The first refinement adapted key columns and kept hidden labels inside table scroll containers. The second refinement tightened model evidence, improved caption contrast, and preserved calendar spacing in daily activity. Reviewed both themes, chart density, navigation, and the generated clip preview. All routes passed layout checks at 1440, 1280, 1024, 768 and 390 px.
- PLAYWRIGHT_CHROME_CHANNEL=chrome npm run screenshots passed four capture scenarios and saved 34 final screenshots under .artifacts/screenshots. These show explicitly labeled synthetic examples. Screenshots and build outputs remain local. The original three tracked dist files are retained.

## Handoff

- [README.md](README.md) gives macOS and Windows setup, proxy configuration, tests and the evaluation schema. [HANDOFF.md](HANDOFF.md) and [DESIGN.md](DESIGN.md) cover team integration and tokens.
