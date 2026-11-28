# WP2 Stage 0 Investigation: Evidence Integrity, Status Register & CI Pipeline

**Repository:** `f:/gdec-wp2-audit` (`delythassociates/GDEC`)  
**Branch:** `research/wp2-audit-swarm`  
**HEAD Commit:** `053ca59dd516bce42f841cd58a34301b55c2a8b1`  
**Python Environment:** `f:/fem-edit-benchmark/.venv/Scripts/python.exe` (Python 3.13.14)  
**Scope:** Read-only code/test audit of `src/gdec/verification/status_register.py`, `scripts/generate_status_register.py`, `.github/workflows/ci.yml`, `F1–F6` historical labels, and WP2 GitHub Actions runs/failures.

---

## 1. Search for Original Owner-Defined `F1–F6` Labels

- **Result:** **NOT FOUND** as an owner-defined `F1–F6` set of findings or acceptance gates anywhere in the repository working tree (`research/`, `docs/`, `src/`, `tests/`, `scripts/`) or across full Git history (`git log --all` commit messages and diffs).
- **Exact Observed Matches:**
  - `F1` appears in two WP2 residual closure documents:
    - `research/wp2-residual-gate-closure/WP2_OWNER_ACCEPTANCE_PACKET.md:42` — Gate **`F1`**: *"ADR-013 wording reconciled without fabrication"* (`PASS (INDEPENDENTLY REVIEWED)`).
    - `research/wp2-residual-gate-closure/WP2_RESIDUAL_ACCEPTANCE_MATRIX.md:21` — Gate **`F1`**: *"ADR-013 wording reconciled without fabricated authorization"*.
    - Here `F1` is the single `F`-section gate in the 17-gate residual acceptance matrix (`A1–A3`, `B1–B3`, `C1`, `D1–D2`, `E1–E3`, `F1`, `G1–G4`), corresponding to work item `WP2-F (ADR-013 Consistency Audit)` in `research/wp2-residual-gate-closure/WP2_RESIDUAL_MASTER_REPORT.md:20`.
  - `F2`, `F3`, `F4`, `F5`, `F6`: **NOT FOUND** in any file, commit message, or diff across all branches.
  - Unrelated `F`-prefixed / numbered identifiers present in repo docs:
    - `GATE-WP2-F01` through `GATE-WP2-F13` in `research/wp2-vv-remediation-followup/ACCEPTANCE_MATRIX.md` (Follow-up gates).
    - `WP2-R1` through `WP2-R5` in `research/wp2/WP2_MASTER_REPORT.md` (earlier independent review findings).

---

## 2. Inspection of `status_register.py` and `scripts/generate_status_register.py`

Target files: `src/gdec/verification/status_register.py` (804 lines) and `scripts/generate_status_register.py` (67 lines).

### 2.1 Execution-State Defaults & Evidence Derivation
- **Historical default defect (fixed):** Initial commit `dc3cf68` defaulted `execution_state = "PASS"` whenever `all_tests_exist` was true without executing pytest. That heuristic was removed across `c66f190`, `ce2802c`, and `441d9af`.
- **Current derivation (`generate_status_register()`, lines `596–626`):**
  - When `run_tests=True` and `test_results=None`, `collect_live_test_results()` executes pytest on the deduplicated existing `cap.test_files` across `SYSTEM_CAPABILITIES`.
  - If `not all_tests_exist` or `len(req_missing) == len(required_nodes)`, state defaults fail-closed to `test_execution_state = "NOT_RUN"` and `demonstrated_status = "PLANNED"`. Notably, because `len(req_missing) == len(required_nodes)` evaluates `0 == 0` when `required_test_node_ids` is empty `[]`, an empty required-node list also fails closed to `NOT_RUN` / `PLANNED` (and fails `verify_traceability()`).
  - Required-node outcomes strictly map to:
    - `len(req_failed) > 0` -> `FAIL` / `FAILED`
    - `len(req_skipped) > 0 and len(req_passed) == 0` -> `SKIPPED` / `SKIPPED`
    - `len(req_skipped) > 0 or len(req_missing) > 0` -> `PARTIAL` / `PARTIAL_SKIP`
    - `len(req_passed) == len(required_nodes)` -> `PASS`
  - **Evidence-level cap (`lines 619–622`):** Automated tests cannot grant `INDEPENDENTLY VALIDATED`; if `cap.claimed_status == "INDEPENDENTLY VALIDATED"`, `demonstrated_status` is capped at `"NUMERICALLY VERIFIED"`, causing `verify_traceability()` to reject it (`claimed_rank > demonstrated_rank`).
- **Observed implementation gaps / nuances:**
  1. **Per-capability status ignores non-required failures in `cap.test_files`:** `demonstrated_status` and `test_execution_state` (`lines 597–625`) depend solely on `required_test_node_ids`, not on other tests in `cap.test_files` (`failed_test_ids` / `skipped_test_ids`). If a non-required test in `cap.test_files` fails, that capability still records `test_execution_state = "PASS"`, and `verify_traceability()` catches the failure only at the suite level via `pytest_exit_code != 0` (`lines 747–749`). This was directly observed locally when `tests/test_v02_profiling_and_reuse.py::test_runtime_profiler` failed during `test_status_register_schema_and_generation` (`task-88`).
  2. **`PytestCollector` omits `teardown` failure tracking (`lines 398–411`):** `pytest_runtest_logreport` handles `report.when == "call"` and `report.when == "setup"`, but has no branch for `report.when == "teardown"`. A fixture teardown failure after a passing `call` leaves `self.results[norm_nodeid] == "PASS"`, caught only globally via `pytest_exit_code != 0`.
  3. **Substring file matching (`lines 586–590`):** `any(tf.replace("\\", "/") in nodeid for tf in cap.test_files)` uses substring matching rather than prefix matching (`nodeid.startswith(tf + "::")`), which could theoretically cross-match if one filename were a substring of another (none currently collide).

### 2.2 SHA Handling & Freshness Gates
- **`get_git_info(repo_dir=None, fail_fast=False)` (`lines 430–498`):**
  - Runs `git rev-parse HEAD`, `git rev-parse --abbrev-ref HEAD`, and `git status --porcelain -uall` in `cwd = repo_dir or os.getcwd()`.
  - Fails closed: any exception, empty output, or `<7`-char SHA sets `sha/branch = "unknown"`, appends diagnostics to `git_errors`, and sets `git_valid = False` and `dirty = True`. `fail_fast=True` raises `GitInspectionError`.
- **`verify_traceability(...)` (`lines 684–740`):**
  - Checks `live_git.get("git_valid", False)` and `register_data.get("git", {}).get("git_valid", True)`.
  - Unless `allow_stale=True`, rejects `"unknown"` live or recorded SHAs and rejects `recorded_sha != current_sha`.
  - If `on_disk_path` exists, re-reads it from disk and verifies `disk_sha != "unknown"` and `disk_sha == current_sha` (unless `allow_stale=True`).
- **Observed implementation gaps / nuances:**
  1. **`repo_dir` vs `os.getcwd()` mismatch:** `generate_status_register(..., repo_dir=...)` passes `repo_dir` only to `get_git_info(repo_dir=repo_dir)`, whereas `os.path.exists(tf)` (`lines 566, 576`) and `pytest.main(args + ["-q"])` (`line 426`) resolve against `os.getcwd()`. Invoking pytest from outside `f:/gdec-wp2-audit` (`f:/fem-edit-benchmark`) caused 12 pytest `import file mismatch` collection errors.
  2. **`on_disk_path` checks SHA only (`lines 726–739`):** When `on_disk_path` is provided, `verify_traceability()` re-verifies `disk_sha` against `current_sha`, but does not re-check `disk_data["git"]["dirty"]` or `disk_data["git"]["git_valid"]` (CLI `--check` is unaffected because `register_data` itself is loaded from `target_file`, but programmatic callers passing mismatched in-memory `register_data` and `on_disk_path` would only validate `disk_sha`).
  3. **`pull_request` merge commit SHA vs `GITHUB_SHA`:** On `pull_request` events, `actions/checkout@v4` checks out the synthetic PR merge commit (`refs/pull/<n>/merge`), so `git rev-parse HEAD` (used by both generation and `--check`) differs from `provenance.github_sha` (`GITHUB_SHA`). On `push` events (detached HEAD at pushed commit), `git rev-parse HEAD == GITHUB_SHA` and `git rev-parse --abbrev-ref HEAD` returns `"HEAD"` (`git_valid=True`).

### 2.3 Dirty-Tree Gates & Preserved User Paths
- **`get_git_info()` (`lines 462–486`):**
  - Uses `git status --porcelain -uall` (detecting both tracked modifications and individual untracked files).
  - Exempts only untracked (`code == "??"`) paths starting with `PRESERVED_USER_PREFIXES`:
    - `src/gdec/core/analyser.py`
    - `src/gdec/runtime/`
  - Any other modified or untracked non-ignored file sets `dirty = True` and populates `dirty_entries`.
- **`verify_traceability()` (`lines 699–710`):**
  - Enforces cleanliness on **both** `register_data["git"]["dirty"]` and `live_git["dirty"]` unless `allow_dirty=True`.
- **`.gitignore` interaction (`.gitignore:46–56`):**
  - `results/status_register.json` and `results/mutation_campaign_report.json` are gitignored, preventing status-register generation in CI from dirtying the tree (which resolved the `21c92dd` self-referential SHA chicken-and-egg failure).
  - By contrast, `coverage.json` (written in `coverage-and-mutation`) is **not** in `.gitignore`, and `!results/**/*.json` un-ignores any non-listed JSON under `results/`.
- **`scripts/generate_status_register.py`:**
  - Exposes `--allow-dirty` and `--allow-stale` (documented as local-only, forbidden in CI). Neither flag is passed in `.github/workflows/ci.yml`.

### 2.4 Capability Registry Drift & Live Test Output Behavior
- **Registry vs `docs/GDEC_ENGINEERING_STATUS.md` (`status_register.py:35`):**
  - Comment at line 35 states `# Canonical registry mapping 1-to-1 with docs/GDEC_ENGINEERING_STATUS.md`. In reality, they do **not** map 1-to-1:
    - `docs/GDEC_ENGINEERING_STATUS.md` (dated `2026-11-21`, branch `audit/v0.2.2-deep-review`) lists **48** rows across Compiler (11), FEM (11), Estimator (8), Benchmarking (5), and Linear Solvers (13), with no DSE or EIR tables.
    - `SYSTEM_CAPABILITIES` contains **24** entries across Compiler (6), FEM (10), Estimator (3), Solver (2), DSE (2), and EIR (1), using **13** unique `test_files` and **38** unique `required_test_node_ids`.
    - None of the WP2 verification suites (`tests/verification/test_reference_library.py`, `test_elasticity_mms_convergence.py`, `test_adaptive_qoi_regression.py`, `test_coverage_gate.py`, `test_mutation_resilience.py`, `test_status_register_traceability.py`) are registered in `SYSTEM_CAPABILITIES`.
- **Observed live test execution (`f:/gdec-wp2-audit`):**
  - `scripts/generate_status_register.py --output .../scratch/sr_test.json`: executed **182** tests (`182 passed in 9.15s`), generated `schema_version = "1.1.0"`, `total_capabilities = 24` (`NUMERICALLY VERIFIED: 16`, `TESTED: 8`, `FAILED: 0`, `SKIPPED: 0`).
  - `scripts/generate_status_register.py --check --input .../scratch/sr_test.json`: failed closed as expected due to the untracked audit report created concurrently (`[FAIL] Working tree is currently dirty (1 modified/untracked files): ?? research/wp2-audit/WP2_CONSTITUTIVE_INVESTIGATION.md`). With `--allow-dirty`, `--check` exited `0` (`[PASS]`).
  - `pytest -q tests/verification/test_status_register_traceability.py tests/verification/test_coverage_gate.py`: **1 failed, 24 passed in 43.14s**. The sole failure was `test_status_register_schema_and_generation` asserting `loaded["pytest_exit_code"] == 0` (got `1`), caused by `tests/test_v02_profiling_and_reuse.py::test_runtime_profiler` flaking on a noisy wall-clock timing assertion (`assert prof.factorization_reuse_speedup > 1.0`, observed `0.5138479749320892` over 2 repetitions on 180 DOFs). Re-running `test_status_register_schema_and_generation` standalone passed (`1 passed, 20 deselected in 8.05s`).

---

## 3. Inspection of `.github/workflows/ci.yml`

`.github/workflows/ci.yml` (155 lines) triggers on `pull_request` (`main`), `push` (`main`, `audit/**`, `research/**`), weekly Monday `06:00 UTC` `schedule`, and `workflow_dispatch`, with `contents: read` permissions and `fetch-depth: 0` on all 4 jobs (15 total executions):

1. **`matrix-tests` (12 jobs):** `ubuntu-latest`, `windows-latest`, `macos-latest` × Python `3.10`, `3.11`, `3.12`, `3.13`. Uses `uv sync --locked --extra test --extra amg`, `python -m compileall -q src tests benchmarks`, and `python -m pytest -q`.
2. **`status-register-traceability` (1 job, `ubuntu-latest` / Python `3.12`):** Uses locked `uv`, generates `results/status_register.json`, runs `--check --input results/status_register.json` (without `--allow-dirty` or `--allow-stale`), verifies `test -z "$(git status --porcelain)"`, and uploads `status-register-${{ github.sha }}`.
   - *Note:* Generates the register over the 13 `SYSTEM_CAPABILITIES` test files (182 tests), not the full 452-test suite.
3. **`upstream-dependency-drift` (1 job, `ubuntu-latest` / Python `3.12`):** Intentionally unpinned (`pip install -e ".[test,amg]"` followed by `pip install --upgrade numpy scipy scikit-fem matplotlib pandas pydantic lark sympy`) and runs `python -m pytest -q`.
4. **`coverage-and-mutation` (1 job, `windows-latest` / Python `3.13`):** Uses locked `uv`, runs `pytest --cov=src/gdec --cov-branch --cov-report=term --cov-report=json:coverage.json tests/`, enforces `scripts/check_branch_coverage.py --coverage-json coverage.json --baseline research/wp2/coverage-baseline.json` (`62.15%` floor), runs `tests/verification/test_coverage_gate.py`, runs `tests/verification/test_mutation_resilience.py`, runs `scripts/run_mutation_campaign.py --output results/mutation_campaign_report.json`, and uploads `mutation-campaign-${{ github.sha }}`.
   - *Notes:* Runs only on non-GPU `windows-latest` / Python `3.13` (14 CUDA tests skipped) and has no post-test `git status` check (and `coverage.json` is not gitignored).

---

## 4. GitHub Actions Runs & Historical Failure Analysis (WP2)

Queried via the GitHub REST API (`https://api.github.com/repos/delythassociates/GDEC/actions/runs`). Note: unauthenticated requests to `/actions/jobs/{job_id}/logs` return `HTTP 403 Forbidden`, so raw console logs are not publicly downloadable without auth; however, run/job/step/artifact metadata was retrieved for all **15 WP2 runs**, and each failure's exact root cause was verified directly against the failing and fixing git commits.

### 4.1 Complete WP2 CI Run History (15 Runs)

| Run ID | Date (UTC) | Branch | Commit | Conclusion | Jobs | Failing Job(s) / Step(s) |
|---|---|---|---|---|---:|---|
| `45057267445` | 2026-11-22 18:49 | `research/wp2-vv-suite-and-ci-matrix` | `dc3cf683db` | **failure** | 11/15 | `Upstream Dependency Drift Check` (step 5); `macos-latest` Py 3.11, 3.12, 3.13 (step 6) |
| `45060579938` | 2026-11-22 19:24 | `research/wp2-vv-remediation` | `21c92dd6f4` | **failure** | 14/15 | `Status Register & Traceability Gate` (step 5: Verify status register) |
| `45066179602` | 2026-11-22 20:23 | `research/wp2-vv-remediation-followup` | `ce2802cb6f` | **failure** | 1/15 | 14/15 jobs failed (`matrix-tests` x12, `upstream-dependency-drift`, `coverage-and-mutation`); only `status-register-traceability` passed |
| `45066710190` | 2026-11-22 20:29 | `research/wp2-vv-remediation-followup` | `09465ac112` | **success** | 15/15 | — |
| `45067146462` | 2026-11-22 20:33 | `research/wp2-vv-remediation-followup` | `29c0c51f0e` | **success** | 15/15 | — |
| `45071426790` | 2026-11-22 21:19 | `research/wp2-remediation-evidence-closure` | `441d9af826` | **success** | 15/15 | — |
| `45074745212` | 2026-11-22 21:55 | `research/wp2-evidence-integrity-corrections` | `c1bb69dfe9` | **success** | 15/15 | — |
| `45104774653` | 2026-11-23 03:14 | `research/wp2-mutation-classification-final` | `2abc1a2f04` | **success** | 15/15 | — |
| `45874212078` | 2026-11-26 18:13 | `research/wp2-residual-gate-closure` | `24ab03b028` | **failure** | 14/15 | `Mutation Resilience & Coverage Gate` (step 7: Enforce branch coverage ratcheting floor) |
| `45875251028` | 2026-11-26 18:21 | `research/wp2-residual-gate-closure` | `b7a8d7d442` | **failure** | 14/15 | `Mutation Resilience & Coverage Gate` (step 7: Enforce branch coverage ratcheting floor) |
| **`45876161338`** | 2026-11-26 18:28 | `research/wp2-residual-gate-closure` | `20baa84cbb` | **success** | **15/15** | — |
| **`45886957789`** | 2026-11-26 19:53 | `research/wp2-residual-gate-closure` | `d64a488d9e` | **success** | **15/15** | — |
| `45887415852` | 2026-11-26 19:57 | `research/wp2-residual-gate-closure` | `a04027505e` | **success** | 15/15 | Artifacts `status-register-a0402750...` (8307 B), `mutation-campaign-a0402750...` (4525 B) |
| `45900871374` | 2026-11-26 21:50 | `research/wp2-residual-gate-closure` | `8747347ad4` | **success** | 15/15 | Artifacts `status-register-8747347a...` (8307 B), `mutation-campaign-8747347a...` (4524 B) |
| **`45900874931`** | 2026-11-26 21:50 | `research/wp2-residual-gate-closure` | `053ca59dd5` | **success** | **15/15** | HEAD commit; artifacts `status-register-053ca59d...` (8307 B), `mutation-campaign-053ca59d...` (4525 B) |

### 4.2 Root Causes of the 5 Historical WP2 Failures

1. **Run `45057267445` (`dc3cf68`, 4 jobs failed):**
   - `Upstream Dependency Drift Check` failed step 5 because `.github/workflows/ci.yml` tried `pip install --upgrade ... skfem ...` (wrong PyPI package name; fixed to `scikit-fem` in `c66f190`).
   - `macos-latest` Python `3.11`, `3.12`, `3.13` failed step 6 (`Execute pytest test suite`) due to brittle absolute moment equilibrium tolerance `abs(moment_about_origin) < 1e-8` in `tests/test_fem_mathematical_verification.py::test_global_force_and_moment_equilibrium` under macOS Accelerate BLAS (fixed in `c66f190` using `rel_moment_err < 1e-9` with `M_scale = 20,000 N*m`).
2. **Run `45060579938` (`21c92dd`, 1 job failed):**
   - `Status Register & Traceability Gate` failed step 5 (`Verify status register and enforce traceability`) because `21c92dd` committed `results/status_register.json` containing parent SHA `c66f1907ed01fb755a9f87a8b2a70ebd4758663d`, which became stale immediately on commit `21c92dd` (self-referential commit-SHA chicken-and-egg defect). Fixed in `ce2802c` by untracking `results/status_register.json` and generating it dynamically in CI.
3. **Run `45066179602` (`ce2802c`, 14 of 15 jobs failed):**
   - Every job running the full pytest suite (`matrix-tests` x12, `upstream-dependency-drift`, `coverage-and-mutation`) failed. `git diff ce2802c 09465ac` shows `ce2802c`'s `verify_traceability()` checked only `live_git["dirty"]` and ignored `register_data["git"]["dirty"]`. Consequently, `test_traceability_enforcement_fails_on_dirty_working_tree` (which passes a mock register with `dirty: True` on a clean CI checkout) failed to raise `TraceabilityVerificationError`. (`status-register-traceability` was the sole passing job because `test_status_register_traceability.py` is not in `SYSTEM_CAPABILITIES`.) Fixed in `09465ac`.
4. **Run `45874212078` (`24ab03b`, 1 job failed):**
   - `Mutation Resilience & Coverage Gate` failed step 7 (`Enforce branch coverage ratcheting floor`). Commit `24ab03b` set `baseline_branch_coverage_pct = 62.27` (`1045 / 1678`, measured on Windows Python 3.13 with `nvidia-smi`) while executing the CI gate on `ubuntu-latest` / Python `3.12`.
5. **Run `45875251028` (`b7a8d7d`, 1 job failed):**
   - `Mutation Resilience & Coverage Gate` still failed step 7 after `b7a8d7d` switched the runner to `windows-latest` / Python `3.13`, because the hosted non-GPU runner covered `1044 / 1678 = 62.22%` branches (`< 62.27%`). Fixed in `20baa84` by recalibrating `research/wp2/coverage-baseline.json` to floor `62.15%` (`1043 / 1678 = 62.16%`), yielding 15/15 passing jobs in `45876161338`, `45886957789`, `45887415852`, `45900871374`, and `45900874931`.
