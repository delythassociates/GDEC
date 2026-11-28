# WP2 Mutation Investigation Report (Stage 0 — Read-Only Audit)

**Repository:** `f:/gdec-wp2-audit`  
**Branch / HEAD:** `research/wp2-audit-swarm` @ `053ca59dd516bce42f841cd58a34301b55c2a8b1`  
**Python Environment:** `f:/fem-edit-benchmark/.venv/Scripts/python.exe` (Python 3.13.14, `pytest` 9.2.0, `pytest-cov` 7.1.0; `mutmut` not installed)  
**Audit Scope:** Read-only inspection of repository history/docs, `scripts/run_mutation_campaign.py`, `src/gdec/verification/mutation_harness.py`, `tests/verification/test_mutation_resilience.py`, production FEM modules under `src/gdec/fem/`, and candidate mutation operators. No code or test files were modified.

---

## 1. Search for Original Owner-Defined `F1`–`F6` Labels & Claim-to-Mutant Mapping

Searches across the working tree (`git grep -n -E "\bF[1-6]\b"`), all local branches (`refs/heads/*`), and full git commit history (`git log --all -G "\bF[2-6]\b"`, `git log --all -S "F1"`, `git grep -i -E "claim[-_ ]to[-_ ]mutant|mutant[-_ ]mapping|claim[-_ ]mapping"`) yield:

### 1.1 Owner-Defined `F1`–`F6` Labels

- **`F1` (found ONLY as Acceptance Gate `F1` for `WP2-F` / ADR-013 consistency):**
  - Verbatim from `research/wp2-residual-gate-closure/WP2_OWNER_ACCEPTANCE_PACKET.md:42`:
    ```markdown
    | **F1** | ADR-013 wording reconciled without fabrication | **PASS** (`INDEPENDENTLY REVIEWED`) | [PHASE_5_DECISION_REGISTER.md](../phase5/PHASE_5_DECISION_REGISTER.md) |
    ```
  - Verbatim from `research/wp2-residual-gate-closure/WP2_RESIDUAL_ACCEPTANCE_MATRIX.md:21`:
    ```markdown
    | **F1** | ADR-013 wording reconciled without fabricated authorization | `research/phase5/PHASE_5_DECISION_REGISTER.md` reflects the recorded Session 2 authorization reference. Verbatim owner text is not embedded in git history. | **PASS** |
    ```
- **`F2`–`F6`:** **NOT FOUND** in any tracked document, source file, test file, or git commit history on any branch.
- **Disambiguation (unrelated identifiers present in repo):**
  - `research/wp2-vv-remediation-followup/ACCEPTANCE_MATRIX.md` defines `GATE-WP2-F01` through `GATE-WP2-F13` and `research/wp2-vv-remediation-followup/RISK_REGISTER.md` defines `RISK-WP2-F01` through `RISK-WP2-F06` (follow-up remediation tracking IDs).
  - `research/wp2/WP2_MASTER_REPORT.md` defines `WP2-R1` through `WP2-R5` (independent review findings, where `WP2-R3` covers mutation testing).
  - No owner-defined `F1`–`F6` findings list exists in the repository or git history.

### 1.2 Original Claim-to-Mutant Mapping

- **NOT FOUND.** No file, table, JSON manifest, or git commit maps owner claims (or `F1`–`F6` labels) to specific mutants.
- Existing mappings in the codebase are strictly:
  1. `scripts/run_mutation_campaign.py` (`build_mutants()`): maps each `mutation_id` (`MUT-*`) to one `target_production_function` and one `target_test_node_id`.
  2. `src/gdec/verification/status_register.py` (`SYSTEM_CAPABILITIES`): maps 24 capability IDs (`CAP-*`) to `required_test_node_ids` (not to mutants).

---

## 2. Observed Read-Only Execution of Existing Mutation Artifacts

Both existing mutation verification entrypoints were executed read-only against `HEAD` (`053ca59`):

1. `f:/fem-edit-benchmark/.venv/Scripts/python.exe -m pytest -v tests/verification/test_mutation_resilience.py`
   - **Result:** `22 passed in 20.66s` (exit code `0`).
   - **Breakdown (distinct scopes — do not conflate):**
     - `TestMutationResilience` (7 tests): executes `execute_mutation_suite()` and `run_mutation_trial_1..6` from `src/gdec/verification/mutation_harness.py` (6 runtime monkeypatch trials against production functions).
     - `TestMutationRunnerClassification` (8 tests): synthetic unit tests using `tmp_path` dummy test files (plus `MutantRecord` schema checks) to test `run_target_test()` and `validate_mutant_record()` in `scripts/run_mutation_campaign.py`. **These synthetic tests verify runner state classification only and provide zero production mutation coverage.**
     - `TestBaselineValidation` (7 tests): synthetic `tmp_path` and missing-node tests verifying `INVALID_BASELINE` handling in `run_target_test()`. **These provide zero production mutation coverage.**

2. `f:/fem-edit-benchmark/.venv/Scripts/python.exe scripts/run_mutation_campaign.py --output <scratch>/mutation_campaign_report.json`
   - **Result:** Unmutated baselines passed for all unique target tests; `20/20` targeted runtime mutants classified as `KILLED` (`100.0%`), `0` survived, `0` invalid mutants, `0` errors.
   - **Per-module counts reported by the script:**
     - `gdec.fem.elasticity`: `3/3` (`MUT-FEM-01`, `MUT-FEM-02`, `MUT-FEM-03`)
     - `gdec.fem.estimators`: `5/5` (`MUT-EST-01` .. `MUT-EST-05`)
     - `gdec.fem.matrix_diagnostics`: `2/2` (`MUT-SOLV-01`, `MUT-SOLV-02`)
     - `gdec.fem.adaptivity`: `2/2` (`MUT-AMR-01`, `MUT-AMR-02`)
     - `gdec.dse.scaling`: `2/2` (`MUT-DSE-01`, `MUT-DSE-02`)
     - `gdec.dse.evaluator`: `3/3` (`MUT-DSE-03`, `MUT-DSE-04`, `MUT-DSE-05`)
     - `gdec.eir.expressions`: `2/2` (`MUT-EIR-01`, `MUT-EIR-02`)
     - `gdec.eir.models`: `1/1` (`MUT-EIR-03`)

---

## 3. Audit of Current Mutation Implementation

### 3.1 `scripts/run_mutation_campaign.py` (1,107 lines)

- **Mechanism:** In-process Python runtime monkeypatching (`build_mutants()`) paired with `pytest.main([test_target, "-q"], plugins=[MutationExecutionCapture])`. Whole-repository AST source mutation via `mutmut` is excluded (`excluded_areas`: `mutmut restricted on Windows per issue #397`).
- **Strengths:**
  - Enforces unmutated baseline pass across all unique `target_test_node_id`s before running mutants (`sys.exit(1)` on baseline failure).
  - Captures collection, setup, call, and teardown phases separately via `MutationExecutionCapture`, preventing `AttributeError`/`NameError`/`TypeError`/`UnboundLocalError`/`ImportError` (`INVALID_MUTANT`) or fixture/collection crashes (`ERROR`) from being counted as `KILLED`.
  - Enforces a 12-field schema via `validate_mutant_record()` and fails with `sys.exit(1)` if `errors > 0 or survived > 0 or invalid_mutants > 0`.
- **Technical Gaps & Weaknesses Observed:**
  1. **Wrapper / Stubbing Mutations Instead of Internal AST/Source Mutations:**
     - **Pure return-stubbing / bypass (5 mutants):** `MUT-SOLV-01` (`lambda m: 0.0`), `MUT-AMR-02` (`lambda *a, **k: np.array([], dtype=int)`), `MUT-DSE-04` (hardcoded `DecisionEvaluationResult`), `MUT-EIR-01` (`return left`), `MUT-EIR-03` (`lambda val: str(val)`). None of these execute internal branches of the target function.
     - **Post-call output wrappers (10 mutants):** `MUT-FEM-03` (`0.5 * orig(...)`), `MUT-SOLV-02` (`replace(diag, is_cg_eligible=True, is_positive_definite=True)`), `MUT-DSE-01` (`* E_0 / E`), `MUT-DSE-02` (`* (P_0 / P)**2`), `MUT-DSE-03` (flips `RELEASE <-> REJECT`), `MUT-DSE-05` (`+ 2.0` to `expected_loss_release`), `MUT-EST-01` (`res.traction_jumps = -res.traction_jumps`), `MUT-EST-02` (`2.0 * orig(...)`), `MUT-EST-04` (negates `res.details["signed_qoi_error_estimate"]` and `_mm`), `MUT-EST-05` (zeroes `res.indicators[:]` and `res.priorities[:]`). These test whether the target test asserts on a perturbed return value/field, **not** whether tests catch internal expression, sign, indexing, or branch bugs.
     - **Input-argument wrappers (4 mutants):** `MUT-FEM-01` (`1.25 * E`), `MUT-FEM-02` (`nu=0.0`), `MUT-EST-03` (`thickness=1.0`), `MUT-EIR-02` (`max_depth=999999, max_nodes=999999`).
     - **Inline reimplementation (1 mutant):** `MUT-AMR-01` replaces `MeshAdaptor.mark_elements` with a simplified ascending `np.argsort(priorities)` implementation that omits `strategy == "uniform"` and the `remaining_budget` / `max_dofs_budget` logic.
  2. **Test-Module Namespace Patching Coupling:**
     - Because `tests/test_matrix_diagnostics.py` and `tests/eir/test_adversarial_hardening.py` bind symbols via `from ... import ...`, `MUT-SOLV-01`, `MUT-SOLV-02`, `MUT-EIR-02`, and `MUT-EIR-03` explicitly monkeypatch the **test module** (`tests.test_matrix_diagnostics` / `sys.modules["test_adversarial_hardening"]`) alongside the production module. Without patching the test module, module-attribute monkeypatching would not reach `from ... import ...` call sites (including any production-to-production `from ... import ...` bindings).
  3. **Domain-Specific FEM Blind Spots in Existing Mutants:**
     - `MUT-FEM-01`, `MUT-FEM-02`, `MUT-FEM-03` exercise `plane_stress` only (`cantilever` and `pure_bending`). `ConstitutiveTensor.from_properties` `plane_strain` formulas (`lam`, `mu` in `src/gdec/fem/elasticity.py:39-44`) and `assemble_stiffness` Voigt factor `2.0 * c33` / `c12` cross-coupling (`elasticity.py:119-124`) are never mutated.
     - `MUT-EST-04` negates the returned dictionary sum `res.details["signed_qoi_error_estimate"]` instead of mutating the interior-facet integration-by-parts sign `- thickness * (...)` (`estimators.py:473`) relative to boundary residuals `+ thickness * (...)` (`estimators.py:480`).
     - `MUT-EST-05` zeroes `res.indicators` and `res.priorities` after calling `compute_zz_recovery_indicator` rather than mutating area weighting (`areas * stresses[comp]`), vertex averaging (`/ 3.0`), `compliance_3x3`, or `sqrt(areas * thickness * quad)` (`estimators.py:630-665`).
     - `MUT-SOLV-02` overrides `is_cg_eligible` and `is_positive_definite` post-hoc rather than mutating `sym_tol`, `null_tol`, `dense_threshold`, `eigsh` paths, or definiteness branches (`matrix_diagnostics.py:207-322`).
  4. **Runner Classification & Metadata Issues:**
     - `run_target_test()` defaults to `expected_failure_type="AssertionError"` (`scripts/run_mutation_campaign.py:251`). Any genuine behavioral failure in FEM code that raises `ValueError`, `ZeroDivisionError`, `np.linalg.LinAlgError`, or `SolverConvergenceError` (e.g., invalid Poisson/constitutive check or solver breakdown) is classified as `ERROR` (`UNEXPECTED_EXCEPTION`) and fails the campaign (`sys.exit(1)` at line 1102).
     - Each mutant runs only **one** pre-selected `target_test_node_id`, so neither broader suite killing power nor survival across other tests is measured.
     - Module docstring (`lines 4-10`) is stale: it claims `6 core production modules` and lists `gdec.fem.constitutive` (a module that does not exist; the actual module is `gdec.fem.elasticity`), whereas the campaign executes 20 mutants across 8 modules.
     - `MutationExecutionCapture.pytest_runtest_makereport` (`line 194`) records `tb_entry.lineno`, which is 0-indexed in pytest `TracebackEntry` (e.g., `test_estimators.py:29` in `MUT-EST-05` for line 30; `test_dse.py:236` in `MUT-DSE-05` for line 237).
     - `results/mutation_campaign_report.json` is listed in `.gitignore` (`line 56`), so it is a generated CI/local artifact rather than committed state.

### 3.2 `src/gdec/verification/mutation_harness.py` (247 lines)

- Defines 6 runtime monkeypatch trials (`MUTANT-1-STIFFNESS-CONSTITUTIVE` .. `MUTANT-6-DSE-DECISION-LOGIC`) that overlap heavily with `scripts/run_mutation_campaign.py`:
  - `MUTANT-1` (`2.0 * E` vs `1.25 * E` in `MUT-FEM-01`), `MUTANT-2` (same as `MUT-SOLV-01`, also patches `tests.test_matrix_diagnostics`), `MUTANT-3` (same as `MUT-DSE-01`), `MUTANT-4` (same as `MUT-AMR-02`), `MUTANT-5` (same as `MUT-EIR-01`), `MUTANT-6` (flips `RELEASE -> REJECT` on `test_evaluator_known_gaussian_calculation` vs `MUT-DSE-03` flipping both ways on `test_evaluator_selects_reject_when_risk_exceeds`).
- **Critical Gap:** `mutation_harness.py` uses `FailureCapturePlugin` and `_run_single_test()` (`lines 26-43`), which sets `killed = not mutated_pass` (`exit_code != 0`) and `killer_test = killer or target_test`. Unlike `scripts/run_mutation_campaign.py`, it does **not** distinguish `KILLED` from `INVALID_MUTANT` (`AttributeError`/`TypeError`), `COLLECTION_ERROR`, `SETUP_ERROR`, `TEARDOWN_ERROR`, or `UNEXPECTED_EXCEPTION`.

### 3.3 `tests/verification/test_mutation_resilience.py` (325 lines)

- `TestMutationResilience` (lines 32–91) tests only the 6 trials in `mutation_harness.py` (not the 20-mutant campaign in `scripts/run_mutation_campaign.py`, which is run directly as a script in CI `.github/workflows/ci.yml:149`).
- `TestMutationRunnerClassification` (lines 93–241) and `TestBaselineValidation` (lines 243–325) validate `run_target_test()` and `validate_mutant_record()` from `scripts/run_mutation_campaign.py` exclusively on synthetic `tmp_path` test files and hardcoded test strings (`tests/non_existent_file.py::test_missing`). They do not validate `mutation_harness.py`'s classification behavior or run AST/source-level mutants against production FEM code.

---

## 4. Production FEM Modules & Candidate Mutation Operator Surface

A read-only AST scan (`ast.parse` over `src/gdec/fem/`) measured the structural operator surface across all 8 production FEM files (**2,579 LOC**, **1,105 AST mutation sites**):

| Production FEM Module | LOC | `BinOp` Arith | `Compare` Rel | `BoolOp` Logic | `UnaryOp` (`not`/`-`) | `If` Branches | Numeric Constants | `Return` Stmts | Total AST Sites | Current Campaign Mutants |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `src/gdec/fem/elasticity.py` | 483 | 66 | 11 | 8 | 5 | 32 | 91 | 19 | **232** | 3 (`MUT-FEM-01..03`) |
| `src/gdec/fem/estimators.py` | 832 | 138 | 10 | 8 | 5 | 32 | 195 | 14 | **402** | 5 (`MUT-EST-01..05`) |
| `src/gdec/fem/matrix_diagnostics.py` | 343 | 26 | 23 | 8 | 8 | 22 | 38 | 7 | **132** | 2 (`MUT-SOLV-01..02`) |
| `src/gdec/fem/adaptivity.py` | 64 | 3 | 5 | 1 | 1 | 4 | 9 | 6 | **29** | 2 (`MUT-AMR-01..02`) |
| `src/gdec/fem/mesh.py` | 79 | 9 | 5 | 0 | 0 | 5 | 30 | 13 | **62** | **0** |
| `src/gdec/fem/postprocess.py` | 99 | 27 | 1 | 0 | 0 | 1 | 24 | 2 | **55** | **0** |
| `src/gdec/fem/boundary_conditions.py` | 19 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | **2** | **0** |
| `src/gdec/fem/solvers/iterative.py` | 660 | 23 | 27 | 11 | 14 | 51 | 38 | 27 | **191** | **0** |
| **Total (`src/gdec/fem/`)** | **2,579** | **292** | **82** | **36** | **33** | **147** | **425** | **90** | **1,105** | **12** |

*(Note: Outside `src/gdec/fem/`, `src/gdec/core/backend/` (`capabilities.py`, `cpu.py`, `cuda.py`, `protocol.py`, `spd_check.py`) also has 0 mutants in the campaign.)*

### 4.1 Completely Unmutated FEM Modules (4 of 8 modules, 310 AST sites)

1. `src/gdec/fem/solvers/iterative.py` (660 LOC, 191 sites):
   - Unmutated safety gates: `ConjugateGradientSolver.solve()` `caller_certified_spd` / `check_eligibility` gate (lines 504–510), `M.is_spd` check (line 494), `delta_sym > self.sym_tol` (line 514), `np.any(diag <= 0.0)` (line 520), spectral indefiniteness/singularity thresholds (lines 550–571), runtime breakdown `kappa <= 0.0` (line 618), `AMGPreconditioner._verify_spd_configuration` (lines 310–326), `IncompleteCholeskyPreconditioner` pivot check `s <= 0.0` (line 170), `JacobiPreconditioner` `min_val <= 0.0` (line 116).
2. `src/gdec/fem/postprocess.py` (99 LOC, 55 sites):
   - Unmutated invariants: `PostProcessor._von_mises()` `plane_strain` out-of-plane stress `sigma_zz = self.c.nu * (sigma_xx + sigma_yy)` (line 38), factor `3.0 * (tau_xy ** 2)` and `0.5 * (...)` (lines 42–46), area-weighted `nodal_von_mises` recovery (lines 81–86).
3. `src/gdec/fem/mesh.py` (79 LOC, 62 sites):
   - Unmutated invariants: shoelace `element_areas` (`0.5 * np.abs(...)`, line 43), `element_diameters` (`np.sqrt(2.0 * self.element_areas)`, line 47), boundary predicates in `get_boundary_facets()` (lines 58–65), `refine_elements()` empty-array guard (lines 76–77).
4. `src/gdec/fem/boundary_conditions.py` (19 LOC, 2 sites):
   - `parse_boundary_conditions`, `parse_loads` (0 mutants).

### 4.2 High-Value Candidate Mutation Operators for Production FEM Modules

To replace wrapper-only checks with genuine internal fault injection (via AST/source-level transforms in isolated copies or bytecode/AST-compiled module variants), candidate operators should cover:

| Operator Family | Example AST Transform | High-Priority FEM Production Targets |
|---|---|---|
| **AOR (Arithmetic Operator Replacement)** | `+ <-> -`, `* <-> /`, `** -> *` | `elasticity.py`: `lam`, `mu`, `c11`, `c33` (`lines 36-44`), `stiffness_form` (`lines 119-123`), `bal_x`/`bal_y` (`lines 481-482`); `estimators.py`: `T_0 - T_1` (`lines 114-115`), `grad_z_v0 - grad_z_v1` (`line 188`), `signed_facet_dwr` signs (`lines 473, 480`), `eta_zz` (`line 665`), `gamma_12` (`line 583`); `postprocess.py`: `_von_mises` (`lines 38-46`); `solvers/iterative.py`: `alpha`, `beta`, `r - alpha * w` (`lines 625-644`). |
| **UOI (Unary Operator Insertion/Removal)** | `-x <-> +x`, `not cond <-> cond` | `estimators.py`: `- thickness * (...)` (`line 473`), `flip = dots < 0` normal flip (`lines 91-92`), `~facet_data.is_interior` (`line 250`); `adaptivity.py`: `np.argsort(-priorities)` (`line 37`); `matrix_diagnostics.py`: `not is_symmetric` (`line 208`), `not has_null_modes` (`line 319`). |
| **ROR (Relational Operator Replacement)** | `< <-> <=`, `< <-> >`, `== <-> !=`, `<= -> >=` | `matrix_diagnostics.py`: `delta_sym <= sym_tol` (`line 184`), `n_rows <= dense_threshold` (`lines 218, 236`), `lambda_min < -null_tol * norm_scale` (`line 280`), `abs(lambda_min) <= null_tol * norm_scale` (`line 296`); `adaptivity.py`: `current_dofs >= max_dofs_budget` (`line 50`); `solvers/iterative.py`: `kappa <= 0.0` (`line 618`), `r_norm <= stopping_threshold` (`line 631`), `delta_sym > self.sym_tol` (`line 514`). |
| **LCR (Logical Connector Replacement)** | `and <-> or` | `estimators.py`: `is_bnd & is_dof_fixed[dofs_v0] & is_dof_fixed[dofs_v1]` (`line 255`); `matrix_diagnostics.py`: `is_cg_eligible` conjunction (`lines 315-322`); `solvers/iterative.py`: `not check_eligibility and not caller_certified_spd` (`line 504`). |
| **CRP (Constant Replacement / Perturbation)** | `0.5 -> 1.0`, `2.0 -> 1.0`, `12.0 -> 6.0`, `3.0 -> 2.0`, `0.0 -> 1.0` | `elasticity.py`: `2.0 * c33`, `2.0 * sig_12` (`lines 121-123`); `estimators.py`: `h_F**2 / 12.0` (`line 195`), `1.5 / np.maximum(h_F, ...)` (`line 379`), `0.5 * abs_facet_dwr` (`lines 505-506`), `/ 3.0` (`line 651`); `postprocess.py`: `0.5`, `3.0` (`lines 42, 46`); `mesh.py`: `0.5`, `2.0` (`lines 43, 47`). |
| **SDL / BCN (Statement / Guard Deletion & Return Mutation)** | Remove `if ...: return ...` / negate condition | `estimators.py`: Dirichlet `dual_weights[comp, facet_constrained] = 0.0` (`line 256`), `callable(body_force_fn)` rejection (`lines 336-341`); `solvers/iterative.py`: `if not M.is_spd: raise ...` (`lines 494-499`), `if not check_eligibility and not caller_certified_spd` (`lines 504-510`), `AMGPreconditioner._verify_spd_configuration` checks (`lines 312-325`). |

---

## 5. Summary of Key Audit Findings

1. **No owner-defined `F1`–`F6` labels or claim-to-mutant mapping exist in the repo:** Only Gate `F1` (`ADR-013 wording reconciled without fabrication`) appears in `WP2_OWNER_ACCEPTANCE_PACKET.md` and `WP2_RESIDUAL_ACCEPTANCE_MATRIX.md`. `F2`–`F6` and any original claim-to-mutant mapping are **NOT FOUND**.
2. **Existing 20/20 campaign and 22/22 test suite pass read-only, but measure targeted runtime wrappers only:** 19 of 20 mutants in `scripts/run_mutation_campaign.py` are input/output wrappers or constant stubs (plus 1 ascending-sort reimplementation), and 16 of 22 tests in `tests/verification/test_mutation_resilience.py` are synthetic classification/baseline tests (`TestMutationRunnerClassification`, `TestBaselineValidation`, schema test).
3. **Half of `src/gdec/fem/` modules have zero mutation coverage:** `mesh.py`, `postprocess.py`, `boundary_conditions.py`, and `solvers/iterative.py` (310 of 1,105 AST sites) have 0 mutants; within the 4 mutated FEM modules, `plane_strain` constitutive formulas, `assemble_stiffness` Voigt factors, `DWREstimator` interior-vs-boundary sign, `DualWeightEvaluator` Dirichlet masks, `MeshAdaptor` DOF-budget checks, and `matrix_diagnostics` spectral thresholds are unmutated.
4. **Harness & runner gaps:** `mutation_harness.py` lacks `INVALID_MUTANT` / `ERROR` classification; `run_mutation_campaign.py` requires test-module namespace patching for `from ... import ...` bindings, misclassifies non-`AssertionError` behavioral exceptions as `ERROR`, reports 0-indexed line numbers from `tb_entry.lineno`, and contains a stale module docstring (`6 core production modules` / `gdec.fem.constitutive`).
