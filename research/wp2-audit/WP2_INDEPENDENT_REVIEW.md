# WP2 Independent Stage 0 Audit Review

**Repository:** `f:/gdec-wp2-audit` (`delythassociates/GDEC`)  
**Branch / HEAD:** `research/wp2-audit-swarm` @ `053ca59dd516bce42f841cd58a34301b55c2a8b1`  
**Python Executable:** `f:/fem-edit-benchmark/.venv/Scripts/python.exe` (Python `3.13.14`)  
**Reviewer:** `wp2-agent-e` (Stage 0 Read-Only Independent Review & Cross-Examination)  

---

## 1. Executive Summary

An independent, read-only audit of the WP2 baseline state, git history, verification code/tests, and the Stage 0 reports produced by `wp2-agent-a` through `wp2-agent-d` confirms that:

1. **WP2 Baseline Reproduces Locally (with Environment Caveats):**
   - On `HEAD` `053ca59` (executed from repository root `f:/gdec-wp2-audit`), the full test suite passes **`452 passed, 14 skipped` in `79.77s`** (the 14 skipped tests are `TestCUDABackendOperational` in `tests/test_cuda_backend.py` because `cupy` is absent in the CPU `.venv`).
   - Branch coverage passes the ratcheting floor at **`1045 / 1678 = 62.28% >= 62.15%`** (`452 passed, 14 skipped` in `98.74s`; `C:\Windows\System32\nvidia-smi.exe` is present on this host, matching the documented "local CPU `.venv` with `nvidia-smi`" observation of `62.28%`).
   - Targeted runtime mutation campaign (`scripts/run_mutation_campaign.py`) kills **`20 / 20` (`100.0%`)** mutants across 8 modules (`0` survived, `0` invalid, `0` errors).
   - Live status register generation (`scripts/generate_status_register.py`) runs **`182 / 182` passing** tests across 24 capabilities (`16 NUMERICALLY VERIFIED`, `8 TESTED`), and `--check` passes cleanly on a clean working tree.
2. **`F1`–`F6` & Original Claim-to-Mutant Mapping:**
   - **Owner-defined `F1`–`F6` labels: NOT FOUND** across the working tree and full git history (`git log --all`). Only Gate **`F1`** (*"ADR-013 wording reconciled without fabrication"*) exists in `research/wp2-residual-gate-closure/WP2_OWNER_ACCEPTANCE_PACKET.md:42` and `WP2_RESIDUAL_ACCEPTANCE_MATRIX.md:21` as the single `F`-section gate of the 17-gate closure matrix (`A1–A3`, `B1–B3`, `C1`, `D1–D2`, `E1–E3`, `F1`, `G1–G4`). Unrelated identifiers `GATE-WP2-F01..F13`, `RISK-WP2-F01..F06`, and `WP2-R1..R5` appear in earlier WP2 docs.
   - **Original claim-to-mutant mapping: NOT FOUND** anywhere in the repository or git history.
3. **Critical Evidence-Integrity & Technical Findings (Confirmed & Extended Beyond Agents A–D):**
   - **Unverified / Fabricated Mutant Table in Historical Report (`2abc1a2`):** `research/wp2-mutation-classification-final/REPORT.md` (lines 48–61) reports a 14-mutant table naming `KirschBenchmark.solve`, `LShapedDomainSingularityBenchmark.solve`, `ThicknessBudgetEvaluator`, `PressureCapacityEvaluator`, `GeometricFeasibilityEvaluator`, `SafeExpressionEvaluator._eval_ast`, and test files `tests/dse/test_scaling.py`, `tests/dse/test_dse_evaluators.py`, `tests/test_ast_evaluator_adversarial.py`. Git history (`git log --all -S`) proves **none of those classes or test files ever existed at `2abc1a2` or any other commit**—`2abc1a2:scripts/run_mutation_campaign.py` actually defined `MUT-FEM-01..02`, `MUT-SOLV-01..02`, `MUT-AMR-01..02`, `MUT-DSE-01..05`, `MUT-EIR-01..03`.
   - **Traceability Blind Spot:** `SYSTEM_CAPABILITIES` in `src/gdec/verification/status_register.py` still tracks only 24 pre-residual-closure capabilities (`13` test files, `182` tests) and omits **all** `tests/verification/` modules (`test_reference_library.py`, `test_elasticity_mms_convergence.py`, `test_adaptive_qoi_regression.py`, `test_coverage_gate.py`, `test_mutation_resilience.py`, `test_status_register_traceability.py`).
   - **Reference Benchmarks Decoupled from `src/gdec/fem/`:** Independently reproduced findings from `wp2-agent-a` and `wp2-agent-b` confirm `REF-05` and `REF-06` in `tests/verification/test_reference_library.py` run standalone `skfem` solves without invoking `LinearElasticitySolver`, `ConstitutiveTensor`, `GDECMesh`, or `PostProcessor`, and `REF-06`'s "one-ring patch recovery" at `(0, a)` samples only 1 triangle (`len(elem_idx) == 1`).

---

## 2. Independent Verification of WP2 Baseline State

All checks below were executed read-only against `HEAD` `053ca59dd516bce42f841cd58a34301b55c2a8b1` with outputs redirected to the conversation scratch directory (leaving `src/`, `tests/`, and `scripts/` untouched):

| Check | Command (Working Dir: `f:/gdec-wp2-audit`) | Observed Result | Comparison to Recorded Baseline |
|---|---|---|---|
| Full test suite | `f:/fem-edit-benchmark/.venv/Scripts/python.exe -m pytest -q` | **`452 passed, 14 skipped`** in `79.77s` (exit `0`) | Matches CI Windows/Py3.13 gate job (`452 passed, 14 skipped`) |
| Branch coverage & floor gate | `COVERAGE_FILE=<scratch>/.coverage ... pytest --cov=src/gdec --cov-branch --cov-report=term --cov-report=json:<scratch>/coverage.json tests/ -q` + `scripts/check_branch_coverage.py` | **`1045 / 1678 = 62.28% >= 62.15%`** (`[PASS]`, `452 passed, 14 skipped` in `98.74s`) | Matches documented local CPU + `nvidia-smi` result (`1045/1678 = 62.28%`; `C:\Windows\System32\nvidia-smi.exe` present) |
| Targeted mutation campaign | `... scripts/run_mutation_campaign.py --output <scratch>/mutation_report.json` | **`20 / 20` killed (`100.0%`)**, `0` survived, `0` invalid, `0` errors across 8 modules | Matches `MUTATION_RESULTS_BY_MODULE.md` (`20/20` killed) |
| Status register generate & check | `... scripts/generate_status_register.py --output <scratch>/status_register.json` + `--check` | **`182 passed in 8.53s`**, `24` capabilities (`16 NUMERICALLY VERIFIED`, `8 TESTED`), **`[PASS]`** | Matches `WP2_RESIDUAL_MASTER_REPORT.md` / CI gate |
| Traceability & coverage gate tests | `... pytest -v tests/verification/test_status_register_traceability.py tests/verification/test_coverage_gate.py` | **`25 passed in 32.00s`** (standalone run; no flake triggered) | Matches `test_coverage_gate.py` (`4/4`) + `test_status_register_traceability.py` (`21/21`) |
| Elasticity MMS & adaptive QoI tests | `... pytest -v tests/verification/test_elasticity_mms_convergence.py tests/verification/test_adaptive_qoi_regression.py` | **`3 passed in 1.85s`** | Matches `ELASTICITY_MMS_RESULTS.md` & `ADAPTIVE_QOI_DOF_RESULTS.md` |

### Additional Baseline Observations
1. **CWD Sensitivity (`f:/fem-edit-benchmark` vs `f:/gdec-wp2-audit`):** Running `pytest f:/gdec-wp2-audit/tests` from outside the repo root (`f:/fem-edit-benchmark`) failed with **`9 failed, 443 passed, 14 skipped`** (`13` collection errors inside `mutation_harness.py` and `status_register.py` because `pyproject.toml`'s `pythonpath = ["src"]` and internal `pytest.main(["tests/..."])` calls resolve relative to `os.getcwd()`).
2. **Exact Reproduction of `WP2-C` (`test_elasticity_mms_convergence.py`):** Direct call to `run_elasticity_mms_sequence()` reproduced every reported figure in `ELASTICITY_MMS_RESULTS.md`:
   - `plane_stress`: `p_L2 = 1.9714` (`R^2 = 0.99995`), `p_H1 = 0.9864` (`R^2 = 0.99995`), `L2_errs = [7.141296e-05, 1.868857e-05, 4.732324e-06, 1.187098e-06]`.
   - `plane_strain`: `p_L2 = 1.9705` (`R^2 = 0.99995`), `p_H1 = 0.9876` (`R^2 = 0.99996`), `L2_errs = [6.824542e-05, 1.786355e-05, 4.527847e-06, 1.136263e-06]`.
   - *Limitation:* Tests homogeneous Dirichlet BCs (`u = 0` on all 4 sides) with `loads=[]` and `solve_adjoint=False`; it does not exercise Neumann traction assembly or adjoint solves.

---

## 3. Git History Check for `F1`–`F6` and Claim-to-Mutant Mappings

- **`F1`–`F6` Labels:**
  - `git grep -n -E "\bF[1-6]\b"` and `git log --all -G "\bF[1-6]\b"` confirm **no owner-defined `F1`–`F6` labels exist** in the working tree or git commit history.
  - The only matching label in `HEAD` is Gate **`F1`** in `research/wp2-residual-gate-closure/WP2_OWNER_ACCEPTANCE_PACKET.md:42` and `WP2_RESIDUAL_ACCEPTANCE_MATRIX.md:21` (*"ADR-013 wording reconciled without fabrication"*), introduced in `24ab03b` / `a040275` alongside `A1–A3`, `B1–B3`, `C1`, `D1–D2`, `E1–E3`, `G1–G4`.
  - Earlier documents use `WP2-R1..R5` (`research/wp2/WP2_MASTER_REPORT.md`) and `GATE-WP2-F01..F13` / `RISK-WP2-F01..F06` (`research/wp2-vv-remediation-followup/`).
- **Claim-to-Mutant Mappings:**
  - **NOT FOUND** in the working tree or git history. `scripts/run_mutation_campaign.py` maps `mutation_id` -> `(target_production_function, target_test_node_id)`, and `status_register.py` maps `capability_id` -> `required_test_node_ids`.
- **Unreported Evidence Fabrication in `research/wp2-mutation-classification-final/REPORT.md`:**
  - `git show 2abc1a2:research/wp2-mutation-classification-final/REPORT.md` (lines 48–61) records 14 mutants including `MUT-AST-01..03` (`SafeExpressionEvaluator._eval_ast` in `tests/test_ast_evaluator_adversarial.py`), `MUT-REF-01..03` (`KirschBenchmark.solve`, `LShapedDomainSingularityBenchmark.solve`), and `MUT-DSE-03..05` (`ThicknessBudgetEvaluator`, `PressureCapacityEvaluator`, `GeometricFeasibilityEvaluator` in `tests/dse/test_dse_evaluators.py`).
  - `git show 2abc1a2:scripts/run_mutation_campaign.py` proves that **in the exact same commit (`2abc1a2`)**, the script actually executed `MUT-FEM-01..02`, `MUT-SOLV-01..02`, `MUT-AMR-01..02`, `MUT-DSE-01..05`, and `MUT-EIR-01..03`.
  - `git log --all -S KirschBenchmark`, `ThicknessBudgetEvaluator`, and `SafeExpressionEvaluator` return **only commit `2abc1a2`**, proving those symbols and test files never existed anywhere in repository code or tests.

---

## 4. Cross-Examination & Challenges to Agents A–D

### 4.1 Review of `wp2-agent-a` (`WP2_KIRSCH_INVESTIGATION.md`, Board `#32`)
- **Independently Reproduced:**
  - Mesh topology at `(0, a)` yields `len(elem_idx) == 1` at `(12,16)`, `(24,32)`, and `(48,64)`, with $K_t = 2.952407 \to 2.996353 \to 3.001831$.
  - `+15%` traction perturbation on `(24,32)` yields $K_t = 3.445806$ (contradicting the `3.4521` value reported in `WP2_CHANGELOG.md`, `WP2_ACCEPTANCE_MATRIX.md`, `wp2-vv-remediation-followup/REPORT.md`, and `wp2-remediation-evidence-closure/REPORT.md`).
  - `test_ref_06_kirsch_reference_formulation_sensitivity` yields $K_t = 2.622947$ only via mixed plane-strain `K` + plane-stress stress recovery; consistent plane-strain Kirsch yields $K_t = 3.023285$ (in `[2.95, 3.05]`, consistent with Michell's theorem).
  - `(96,128)` with `atol=0.05` grabs `385` facets ($K_t = 12.293054$), and even intersected with `boundary_facets()` still grabs `130` facets ($K_t = 3.097442$).
- **Challenges & Additional Gaps:**
  - `wp2-agent-a` noted `MUT-REF-02` / `KirschBenchmark.solve` in `wp2-mutation-classification-final/REPORT.md` as absent at `HEAD`, missing that it was fabricated in `2abc1a2` and never existed at any commit.
  - `wp2-agent-a` correctly identified every major `REF-06` defect; no factual errors were found in `WP2_KIRSCH_INVESTIGATION.md`.

### 4.2 Review of `wp2-agent-b` (`WP2_CONSTITUTIVE_INVESTIGATION.md`, Board `#30`)
- **Independently Reproduced:**
  - Live `REF-05` discrete centroid-sampled norms yield `p_u = 1.983262` (`1.109477% -> 0.282474% -> 0.070970%`, plane stress) and `p_u = 1.980519` (`1.331209% -> 0.339958% -> 0.085478%`, plane strain), differing from stale `ce2802c` nodal-norm metrics (`0.0650%`, `0.0794%`, `p_obs = 2.002 / 2.000`) in `wp2-vv-remediation-followup/REPORT.md`.
  - `git grep -n "PostProcessor" tests/` confirms `PostProcessor.process()` is invoked only at `tests/test_fem_mathematical_verification.py:79` (`plane_stress`) and never under `plane_strain`.
- **Challenges & Additional Gaps:**
  - **Coverage Blind Spot on `postprocess.py`:** Our branch coverage run shows `src/gdec/fem/postprocess.py` at **`100%` branch coverage (`56/56` stmts, `4/4` branches)** despite zero `PostProcessor.process()` tests under `plane_strain`, because the only `if self.c.assumption == "plane_strain"` branch is inside `_von_mises()` (unit-tested on scalar arrays) while `process()` itself has no assumption-dependent branch.
  - **Missing `sigma_zz` Output in `PostprocessResult`:** `src/gdec/fem/postprocess.py:17-28` computes `sigma_zz` privately inside `_von_mises()` but omits `sigma_zz` from `PostprocessResult`, preventing downstream callers from inspecting out-of-plane stress directly in `plane_strain`.
  - **Plane-Strain `thickness` Semantics:** `test_elasticity_mms_convergence.py:30` sets `thickness = 0.02` with `assumption = "plane_strain"`, which cancels algebraically between `K` and `f`, though physically plane strain is formulated per unit out-of-plane depth unless modeling a slab of thickness `t`.

### 4.3 Review of `wp2-agent-c` (`WP2_MUTATION_INVESTIGATION.md`, Board `#31`)
- **Independently Reproduced:**
  - `src/gdec/fem/` AST/LOC count matches (`2,579` LOC across the 8 non-`__init__.py` modules; `2,652` total LOC including `__init__.py` and `solvers/__init__.py`).
  - `scripts/run_mutation_campaign.py` achieves `20/20` killed, reports 0-indexed `tb_entry.lineno` (directly observed in our run: `test_estimators.py:29` for line 30 in `MUT-EST-05` and `:44` for line 45 in `MUT-EST-04`), and has a stale module docstring (`6 core production modules` / `gdec.fem.constitutive`).
- **Challenges & Additional Gaps:**
  - **Missed Report-vs-Code Mismatch (`2abc1a2`):** `wp2-agent-c` did not catch that `research/wp2-mutation-classification-final/REPORT.md` lists non-existent `MUT-AST-01..03`, `MUT-REF-01..03`, and `tests/dse/` test files that contradict `scripts/run_mutation_campaign.py` even in commit `2abc1a2`.
  - **Test-Namespace Patching Hides Import Coupling:** In `MUT-SOLV-01`, `MUT-SOLV-02`, `MUT-EIR-02`, and `MUT-EIR-03`, patching the test module namespace means the mutant would still register `KILLED` even if production-to-production `from ... import ...` bindings bypassed the production patch.
  - **`MUT-EIR-01..03` Fragility:** Those 3 mutants rely on `expected_failure_type="Failed"` and `expected_failure_pattern="DID NOT RAISE"`, coupling kill classification to pytest's internal `Failed` exception class name and exact `pytest.raises` failure string.

### 4.4 Review of `wp2-agent-d` (`WP2_EVIDENCE_CI_INVESTIGATION.md`, Board `#33`)
- **Independently Reproduced:**
  - `SYSTEM_CAPABILITIES` contains **`24` entries** across **`13` test files** and **`39` required node entries (`38` unique**, with `tests/test_compiler_validation.py::test_duplicate_positional_and_named_boundary` listed twice).
  - Live `generate_status_register.py` executes `182` tests (`16 NUMERICALLY VERIFIED`, `8 TESTED`), leaving all `tests/verification/` files outside the status register gate.
  - `tests/test_v02_profiling_and_reuse.py:53` asserts `prof.factorization_reuse_speedup > 1.0` on a `15x6` (`180` DOF, `repetitions=2`) problem, confirming the wall-clock timing flake mechanism `wp2-agent-d` observed.
- **Challenges & Additional Gaps:**
  - **CLI `--check` Test Bypass:** `tests/verification/test_status_register_traceability.py:387` (`test_cli_script_generates_and_checks`) invokes `--check` with **`--allow-dirty --allow-stale`**, so no unit test exercises `scripts/generate_status_register.py --check` succeeding in strict (non-bypass) mode.
  - **`on_disk_path` Partial Verification:** As `wp2-agent-d` noted, `verify_traceability(..., on_disk_path=...)` only checks `disk_sha` on the re-read file; it does not check `dirty`, `git_valid`, `pytest_exit_code`, or `capabilities` on `disk_data`.
  - **CI Job Asymmetry & Un-ignored `coverage.json`:** `status-register-traceability` checks tree cleanliness after running only `182` tests on `ubuntu-latest`/Py3.12, whereas `coverage-and-mutation` runs on `windows-latest`/Py3.13, writes un-gitignored `coverage.json` (plus `.coverage`), and omits a post-test `git status` check.

---

## 5. Consolidated Gap Register for Next Stages

| ID | Severity | Finding | Evidence Location |
|---|---|---|---|
| **GAP-01** | High | **Historical report contains non-existent mutants & test files (`2abc1a2`)** — `KirschBenchmark`, `ThicknessBudgetEvaluator`, `SafeExpressionEvaluator`, `MUT-AST-01..03`, `MUT-REF-01..03` never existed in code/tests | `research/wp2-mutation-classification-final/REPORT.md:48-61` vs `scripts/run_mutation_campaign.py` |
| **GAP-02** | High | **WP2 verification suites omitted from `status_register.py`** — `REF-05`, `REF-06`, `REF-07`, `test_elasticity_mms_convergence.py`, `test_adaptive_qoi_regression.py`, `test_coverage_gate.py`, `test_mutation_resilience.py` are not gated by `SYSTEM_CAPABILITIES` (`182` vs `452` tests) | `src/gdec/verification/status_register.py:36-373` |
| **GAP-03** | High | **`REF-05` & `REF-06` bypass `src/gdec/fem/`** — neither invokes `ConstitutiveTensor`, `LinearElasticitySolver`, or `PostProcessor`; `PostProcessor.process()` is never tested with `plane_strain` | `tests/verification/test_reference_library.py:212-615`, `src/gdec/fem/postprocess.py` |
| **GAP-04** | High | **`REF-06` "one-ring patch" is 1 triangle & `outer_facets` breaks on refinement** — `len(elem_idx) == 1` at `(0, a)`; `atol=0.05` without `boundary_facets()` breaks at `(96,128)` (`Kt=12.293`); `ref_formulation_sensitivity` tests mismatched `K`/stress rather than plane-strain physics | `tests/verification/test_reference_library.py:450-615` |
| **GAP-05** | Medium | **Targeted runtime mutation weaknesses** — 19/20 mutants are input/output wrappers or stubs; 4 of 8 `src/gdec/fem/` modules (`310` AST sites) have 0 mutants; `mutation_harness.py` lacks `INVALID_MUTANT`/`ERROR`; `run_mutation_campaign.py` defaults to `AssertionError`, logs 0-indexed `tb_entry.lineno`, and has a stale docstring | `scripts/run_mutation_campaign.py`, `src/gdec/verification/mutation_harness.py` |
| **GAP-06** | Medium | **Status register / CI / test hygiene gaps** — `PytestCollector` omits `teardown`; `test_cli_script_generates_and_checks` passes `--allow-dirty --allow-stale`; `test_runtime_profiler` flakes on wall-clock speedup; `coverage.json` is not in `.gitignore`; `coverage-and-mutation` lacks `git status` check | `src/gdec/verification/status_register.py:398-411`, `tests/test_v02_profiling_and_reuse.py:53`, `.gitignore`, `.github/workflows/ci.yml` |
| **GAP-07** | Low | **Documentation number drift** — `3.4521` vs actual `3.4458` (`REF-06` `+15%` traction) and stale `ce2802c` `REF-05` nodal-norm numbers (`0.0650%`, `0.0794%`, `p_obs=2.002/2.000`) vs live centroid-norm numbers (`0.0710%`, `0.0855%`, `p_u=1.9833/1.9805`) | `research/wp2/WP2_CHANGELOG.md:102`, `research/wp2-vv-remediation-followup/REPORT.md:36-58` |
