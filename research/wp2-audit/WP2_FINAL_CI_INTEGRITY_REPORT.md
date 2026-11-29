# GDEC — WP2 Stage 1 Final CI & Repository Integrity Report

**Workflow:** `.github/workflows/ci.yml`  
**Cleanliness Gate:** `scripts/check_repo_cleanliness.py`  
**Coverage Gate:** `scripts/check_branch_coverage.py` (floor: `62.15%` from `research/wp2/coverage-baseline.json`)  
**Status Register Gate:** `scripts/generate_status_register.py` (`--check`)

---

## 1. Historical CI Baseline Verification (`2dce021`)

- **Workflow Run:** `46191812949` on `research/wp2-audit-swarm` (`2dce0210073d9d99d3f514642cf7fc49872b1257`)
- **Result:** `15/15` jobs `success`.
- **Published Artifacts:**
  - `status-register-2dce0210073d9d99d3f514642cf7fc49872b1257` (`10570` bytes, `sha256:85d768b6edfb77e641be1b43d09d28e1a06d034be0a196b13a3f1af1f5a619d` — verified via `gh run view`)
  - `mutation-campaign-2dce0210073d9d99d3f514642cf7fc49872b1257` (`7830` bytes, `sha256:e27343e395668848e2dfb6c5e2720b120edaab2ca34a8eccc640b9de743097da`)

---

## 2. Closeout Hardening Changes (Track C)

1. **Repository Cleanliness Gate (`scripts/check_repo_cleanliness.py`):**
   - Executes `git status --porcelain --untracked-files=all` on `--repo-dir`.
   - Fails closed with exit code `1` and prints every dirty/staged/untracked path if the repository is not clean.
   - Verified via negative/sabotage tests (`TestFinalCloseoutRegisterAndCleanliness.test_repo_cleanliness_check_and_sabotage` in `tests/verification/test_wp2_stage1_register.py`): clean repo (`0`), modified tracked file (`1`), staged modification (`1`), and untracked file (`1`).
2. **CI Artifact Path Isolation (`.github/workflows/ci.yml`):**
   - Moved generated CI artifacts (`status_register.json`, `coverage.json`, `mutation_campaign_report.json`) into `${{ runner.temp }}` so CI runs do not dirty the checked-out repository working tree.
   - Added `python scripts/check_repo_cleanliness.py` after test/gate execution in `matrix-tests`, `status-register-traceability`, and `coverage-and-mutation`.
3. **Traceability Register Completeness (`TestFinalCloseoutRegisterAndCleanliness`):**
   - `test_all_system_capabilities_resolve_to_real_files_and_node_ids` runs `pytest --collect-only -q tests/` and asserts that every `test_file` and `required_test_node_id` across all `32` `SYSTEM_CAPABILITIES` exists in the live test suite.
   - `test_verify_traceability_rejects_missing_node_id_or_file` verifies `verify_traceability` fails closed when a required node ID is missing or `test_files_exist` is `False`.

---

## 3. Non-GPU Skip Honesty

- On non-GPU runners (local Windows host and GitHub Actions CPU runners), `14` CUDA tests skip (`12` in `tests/test_cuda_backend.py`, `2` in `tests/test_phase5_1_1_adversarial.py`).
- These skips reflect hardware absence (`CUDA GPU hardware not operational on this host`) and do **not** constitute GPU execution evidence.
