# Frontend handoff

Start in [README.md](README.md) for macOS and Windows setup. Use `npm ci` and `npm run dev` from frontend. The default dev proxy reaches Flask on 127.0.0.1:5000. Visit `/?demo=1` for a walkthrough that stays usable without a checkpoint.

1. Open Overview to check backend and model readiness. Use Video Analysis for one authorized offline clip at a time.
2. Monitoring and the Sources page use the existing backend session endpoints. Event Log preserves acknowledgement and confirmed deletion. Demo mutations stay in the page session.
3. Import measured JSON in Model Laboratory to display team results. Use the same manifest fingerprint, positive label and threshold protocol for direct model comparisons. No backend changes are needed.
4. Run `npm run typecheck`, `npm test` and the ignored-output build described in the README. Capture both themes with `npm run screenshots`.

The frontend branch starts from main, independently of the R3D-18 work. Directly reviewed readiness facts are based on main, the separate [R3D-18 draft](https://github.com/SWAROOPREMGIT/anamoly-detection/pull/4), and metadata in the team's two-stream branch. Model Laboratory reads readiness metadata and JSON results. Live Flask continues to serve its configured ConvLSTM model.

An optional future backend improvement is a data-provenance field for historical events and a trusted validation manifest. The adapter currently infers record provenance from stored model flags and matching result IDs, and imported evidence supplies evaluation metadata.
