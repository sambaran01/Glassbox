# PR #2 Final Acceptance

Reviewed implementation commit: `cf6bff1bc8dd11b2886b4c16f2946e1e8b2818aa`
Base: `main` at `482d7c7abfee8d48aa75ea9c46121f4fd9533880`
PR: [#2 — Polish blue Precision Workstation UI](https://github.com/sambaran01/Glassbox/pull/2), draft; not merged.

## Change scope

The acceptance fixes are limited to the M6 replay API base URL, Model Comparison's
responsive transition-metric layout, and its comparison idempotency identity.
The idempotency key now includes the selected immutable F1-B report hashes when
present, preventing a changed payload from colliding with an earlier request.
The default key remains unchanged when no F1-B reports are supplied. No training
semantics or public API contract changed.

## Real-service workflows

The isolated `glassbox-blue-review` Compose project used PostgreSQL on `55433`,
API on `8001`, and web on `4174`. No mocked browser responses were used for the
real-service flows, and the pre-existing service on `8000` was not modified.

- M6 browser replay passed against that isolated service (1 Playwright test).
  It uploaded and ingested a 256-row CSV, ran target-aware EDA, created and
  approved a plan, executed generated training, verified the package, created
  predictions, rejected an invalid prediction request, cancelled a queued job,
  and verified API/worker persistence across Compose restarts.
- Replay seed: `3177905838`; CSV SHA-256:
  `a7a204ce46b1a772770b4c9b375a0d0ac08a2d24c72af4caf2526ab38fca7508`.
  Dataset hash: `31298243df28eb0b76c8d52c2f588033be09ec47662032483d07a55b6d8c558a`.
  EDA job: `0548171457524140ab1408049e1f4f97`; experiment:
  `EXP-2026-00005`; training job: `51fe8225f153412fb062b178b0f88db9`;
  verification job: `7d02576185bd4b509702b9271b5fba7c`; prediction job:
  `2db710db5cd8437e9c0cbde431ec798c`.
- Real-service browser flow passed (1 test): CSV upload, EDA, plan review,
  approval, training, and evaluation. Failure Lab browser coverage passed
  (1 test); it includes the verified-report and bounded-analysis states.
- Dataset profiling and target-aware EDA were opened from the persisted M6 EDA
  job. The report showed target, quality, correlation, leakage findings, and
  recorded recommendations without automatically removing a feature.
- The Decision Ledger, training/evaluation views, and artifact view were
  inspected on the M6 experiment. The ledger and package manifest were present
  in the verified training package.

## Populated Model Comparison

Two separately approved runs were compared using real F1-A evidence on the
same dataset, target, task, validation partition, and 51 held-out row
identities:

- Baseline: experiment `EXP-2026-00003`, training job
  `3a488355a30d43a6a7e38fd7c5216fc1`, plan with `signal` and `context`.
- Candidate: experiment `EXP-2026-00004`, training job
  `7019b3320da14cafaee7a47fb35f8ec4`, distinct approved plan using `signal`.
- Dataset SHA-256: `2fb0f7593fffa1f9e14ee1ebfe6778d9f644a0b3e150ea185217b2f0934dec1f`.
  Shared split identity: `a4f471f3428521bc3d5b2153ef137ff6587849266c433bda2431dc45047958d3`.
- Verified F1-B reports: baseline `ac59cff7256f4e02b6c5acdc5544f0b0`
  (report SHA-256 `f761b019f0b2258c41bc86e32ffad4745958cf66a511f46afd2acf6d44731cef`);
  candidate `3d16f5b5a6e6403dbac951931aa4a342`
  (report SHA-256 `c6a1e7bc4d1175be26f7d51444e9572258048441e856535cce28fe7ba2814dda`).
- Comparison job `ea9919a7b5624ca98023d7c412063663` succeeded. Its verified
  report SHA-256 is
  `003a5ddc9ded9763bb3c2654fe2443a17240208fa2f2c745beb450d61c8dac87`.
  Both accuracies were `47.06%` (delta `0.00%`); all 51 rows aligned, with 24
  both correct, 27 both incorrect, and zero improved or regressed transitions.
  This pair is valid comparison evidence, not evidence that the candidate is
  better.
- Three `signal` segments loaded from the shared-feature F1-B reports with
  support 11, 9, and 11. Segment row drill-down returned the corresponding
  real paired rows. Segment estimates are exploratory; paired intervals were
  unsupported for these small cohorts.
- A different-dataset run was rejected at preflight (`Preflight mismatch:
  dataset`) and was not submitted. Refresh and tab navigation preserved the
  run pair and selected comparison when its job ID was present in the URL.

## Improvement Advisor and Export

- The live Advisor job `605adcbd7a97452d8176f1e608b304eb` succeeded with two
  deterministic hypotheses. Report SHA-256:
  `a9af15e9dd97a0215ea4bf454aa2fff3be8cab2b46992935257b7191cb1c3e9c`.
  Its evidence identity binds the verified F1-A package, shared F1-B report,
  and comparison report. The report did not start training. It labels the
  proposals investigative and says the paired accuracy interval includes
  zero; no improvement is claimed.
- The real artifact view exposed manifest-verified `training.py`, model ZIP,
  configuration, metrics, preprocessing, ledger, diagnostics, feature
  importance, and approved plan downloads. Browser downloads completed for
  `training.py` (44,449 bytes; SHA-256
  `841d32c52d92c9d65544d1575a2a60f3c034062725981781bf49f8f66a903ddf`) and the
  portable model package (70,041-byte ZIP; `PK` signature). The package's
  manifest identity is
  `128c866afe97e0eeb0030a4ea7bf2a8aebd3bbce9c2935d0a095a542bece4e12`.
  Pickle export remains intentionally unavailable from the service.

## Responsive and Accessibility Review

- The populated comparison was inspected at 390, 768, 1280, and 1440 CSS
  pixels. Document widths were 375, 753, 1265, and 1425 pixels respectively
  within viewport widths 390, 768, 1280, and 1440; no document-level
  horizontal overflow occurred. Wide tables scroll within their own intended
  containers. The transition metrics render as a responsive grid, collapsing
  to one column on mobile.
- Dark and light themes were visually inspected with populated evidence. The
  mobile navigation drawer opened and Escape closed it; focus returned to the
  visible “Open navigation” trigger. Browser console error capture was empty.
  Navigation-triggered EventSource requests were aborted on teardown as
  expected; API requests used for evidence returned successfully.
- Curated live-service captures: [1440 dark](real-product/model-comparison-populated-1440-dark.png),
  [390 dark](real-product/model-comparison-populated-390-dark.png), and
  [1440 light](real-product/model-comparison-populated-1440-light.png).
- Capture SHA-256: 1440 dark
  `9e66905db145dcc467bd898250df5385440c52c8d87654d6fdf22bd9b027a719`,
  390 dark
  `95af6af7dad72a2a5a4bd2bb15de70ad824a4a38b9ede15bf217f72ddc7b1c37`,
  and 1440 light
  `a0b281bd6dc67cef769ff22b1a3a3b7d5dc0f20941d785555b4a73cbe098ae04`.

## Local Verification

- Frontend: `npm run lint`, `npm run typecheck`, `npm test` (10 files, 65
  tests), and `npm run build` passed.
- Focused Python: 17 model-comparison tests passed; Ruff check and format
  check passed for the touched API and test files.
- Playwright: M6 acceptance (1 passed), real browser flow (1 passed), and
  Failure Lab (1 passed). Targeted ModelComparison unit tests: 6 passed.

## GitHub CI

All checks on implementation commit
`cf6bff1bc8dd11b2886b4c16f2946e1e8b2818aa` completed successfully:

- [CI run 39669855826](https://github.com/sambaran01/Glassbox/actions/runs/39669855826):
  Python 3.12 checks passed (822 passed, 15 skipped, 26 deselected, 1
  warning); Full Python suite with PostgreSQL passed (862 passed, 1 skipped,
  8 warnings); Windows atomic artifact publication passed (39); Linux
  POSIX/out-of-core passed (64).
- [M6 browser run 39669855879](https://github.com/sambaran01/Glassbox/actions/runs/39669855879):
  PostgreSQL acceptance passed (9 tests, 6 warnings), service/worker/API
  regressions passed (15), and independent browser acceptance passed (1).
  Failure-only diagnostics and trace-upload steps were skipped on success.
- [M5 clean-machine run 39669856023](https://github.com/sambaran01/Glassbox/actions/runs/39669856023):
  canonical acceptance bundle build and T2 replay/plugin acceptance passed.
- The equivalent push-triggered runs also passed:
  [CI 39669845773](https://github.com/sambaran01/Glassbox/actions/runs/39669845773),
  [M6 39669845929](https://github.com/sambaran01/Glassbox/actions/runs/39669845929),
  and [M5 39669846268](https://github.com/sambaran01/Glassbox/actions/runs/39669846268).

These results apply to the implementation commit above. The follow-up commit
containing this acceptance record and curated screenshots is documentation and
evidence only; its PR-head checks must also be confirmed before marking the
draft ready.

## Follow-up Replay and CI Checkpoint

On documentation checkpoint `b6293889d813bc5f80a60d02bfa045cc51f5d5a3`,
M5 passed (run `39672449646`). CI run `39672449743` reported Python 3.12,
Windows atomic publication, and Linux POSIX/out-of-core as passing; its full
Python/PostgreSQL job was still running at the time of inspection. The M6
browser run `39672449660` failed only in independent browser acceptance after
the Compose restart, when navigation received
`net::ERR_SOCKET_NOT_CONNECTED` at `/jobs/<verification-job-id>`. The test
waited for API readiness but navigated before the recreated web server was
accepting connections.

The acceptance harness now polls the configured web origin for HTTP 200 after
recreation before navigating. The existing assertions are unchanged, and the
M6 API override still defaults to port 8000. Local replay against the isolated
review service (`API 8001`, `web 4174`) passed: 1 test in 2.8 minutes, including
Compose restart persistence. Evidence IDs: dataset
`0bd8823a6b27ea069844f411deb856e3fc889d8ed88c2526a574577ee9698367`,
experiment `EXP-2026-00007`, training job
`2efca2d33f024f4b854e6dd1c9970062`, verification job
`0b93d0639a87456280952cdf0cff7a83`, and prediction job
`910ff201d16d4603968ff40405d67856`.

The acceptance code and test fix were reviewed at commit
`111368e73c5fa6a6837c47730aaff2e9e8258d6f`. Fresh checks passed on both
trigger paths:

- [PR CI run 39674918882](https://github.com/sambaran01/Glassbox/actions/runs/39674918882):
  Python 3.12 checks passed (822 passed, 15 skipped, 26 deselected, 1 warning);
  full Python/PostgreSQL passed (862 passed, 1 skipped, 8 warnings); Windows
  atomic publication passed (39); Linux POSIX/out-of-core passed (64).
- [Push CI run 39674913403](https://github.com/sambaran01/Glassbox/actions/runs/39674913403):
  all four jobs passed with the same test counts.
- [PR M6 run 39674918809](https://github.com/sambaran01/Glassbox/actions/runs/39674918809)
  and [push M6 run 39674912884](https://github.com/sambaran01/Glassbox/actions/runs/39674912884):
  both passed. Each ran 9 PostgreSQL acceptance tests, 15 service/worker/API
  regressions, and 1 real browser acceptance test; the browser replay verified
  Compose restart persistence. Failure-only log and trace upload steps were
  skipped on success.
- [M5 run 39674918810](https://github.com/sambaran01/Glassbox/actions/runs/39674918810):
  canonical acceptance bundle build and T2 replay/plugin acceptance passed.

The acceptance report update is documentation-only; its new PR-head checks
must remain green before marking the draft ready.

## Remaining Limitations

This is frontend/release-branch acceptance, not a claim of production
deployment readiness. The comparison pair has tied validation accuracy and
small exploratory segment supports; use a predeclared untouched test set for
any future selection claim. The review did not start F1-D7 or F1-E work, merge
the PR, or change `main`.
