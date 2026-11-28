# WP2 Stage 1 Independent Technical Review

**Repository:** `f:/gdec-wp2-audit` (`delythassociates/GDEC`)  
**Branch / Audited State:** `research/wp2-audit-swarm` @ `033a8e697fe27b42871efeccb69b47531b2e29df` + uncommitted fix in `src/gdec/verification/mutation_harness.py`  
**Combined Diff Range:** `053ca59dd516bce42f841cd58a34301b55c2a8b1` .. current working tree (`20` files changed)  
**Python Executable:** `f:/fem-edit-benchmark/.venv/Scripts/python.exe` (Python `3.13.14`)  
**Reviewer:** `wp2-stage1-reviewer` (READ-ONLY on code/tests)

---

## 1. Executive Verdict

**VERDICT: PASS (Ready to commit `src/gdec/verification/mutation_harness.py` and verify clean-tree status register)**

All four Stage 1 tracks—Kirsch REF-06 (Track A), Constitutive REF-05 & `sigma_zz` (Track B), Production Mutation 33/33 & strict outcome classification (Track C), and Status Register, CI Hygiene & Historical Evidence Correction (Track D/E)—pass code/diff audit and independent test execution.

Following the initial full-suite failure reported on `033a8e6`, the coordinator fixed the order-dependent `@classmethod` descriptor corruption in `src/gdec/verification/mutation_harness.py:633-641` and restored `compile(..., filename=filepath)` on line `486`. Independent re-execution of the **full repository test suite** (`pytest -q tests/`) now passes **`492 passed, 14 skipped` in `209.53s` (`0` failed)**.

> **Commit Note:** `src/gdec/verification/mutation_harness.py` is currently an uncommitted working-tree modification on top of `033a8e6`; commit it before running strict `scripts/generate_status_register.py --check` (without `--allow-dirty`).

---

## 2. Scope & Protected-Path Audit (`053ca59..HEAD`)

Inspected `git diff --name-only 053ca59dd516bce42f841cd58a34301b55c2a8b1` (`20` files):
- **Stage 0 & Historical Docs (`research/wp2-audit/`):** `WP2_STAGE_0_INVESTIGATION_REPORT.md`, `WP2_KIRSCH_INVESTIGATION.md`, `WP2_CONSTITUTIVE_INVESTIGATION.md`, `WP2_MUTATION_INVESTIGATION.md`, `WP2_EVIDENCE_CI_INVESTIGATION.md`, `WP2_INDEPENDENT_REVIEW.md`, `WP2_HISTORICAL_EVIDENCE_CORRECTION.md`.
- **Track A (`86c1a9a`):** `src/gdec/verification/reference_problems.py`, `tests/verification/test_wp2_stage1_kirsch.py`.
- **Track B (`bd2084b`):** `src/gdec/fem/postprocess.py`, `tests/verification/test_wp2_stage1_constitutive.py`.
- **Track C (`8bf990d` + working-tree fix):** `src/gdec/verification/mutation_harness.py`, `scripts/run_mutation_campaign.py`, `tests/verification/test_wp2_stage1_mutation.py`.
- **Track D/E (`60e94df`):** `src/gdec/verification/status_register.py`, `scripts/generate_status_register.py`, `.gitignore`, `tests/test_v02_profiling_and_reuse.py`, `tests/verification/test_status_register_traceability.py`, `tests/verification/test_wp2_stage1_register.py`.

**Protected Paths Verified Untouched:**
- `git rev-parse main` remains `789f1f1f8fd43fc1fca65d098ca17bd5714158ea`.
- `git diff 053ca59 -- research/wp2-mutation-classification-final/ src/gdec/dse/ src/gdec/eir/ src/gdec/dses/ research/prototypes/` is **empty** (no `main`, WP3/DSE/EIR, DSES, DWAOP, or historical `REPORT.md` files were modified).
- `f:/fem-edit-benchmark` HEAD remains `ef6f8e848e664cbc3a062836eea09605e6efb33d` (note: because the shared `.venv` has `gdec` editable-installed to `F:\fem-edit-benchmark\src`, ad-hoc `python -c` invocations from `f:/gdec-wp2-audit` require `PYTHONPATH=f:/gdec-wp2-audit/src`, whereas `pytest` via `pyproject.toml` and `scripts/*.py` via `sys.path.insert` resolve `f:/gdec-wp2-audit/src` directly).

---

## 3. Track-by-Track Technical Verification

### 3.1 Track A — Kirsch REF-06 (`86c1a9a`): **PASS**
- **Diff Verification (`src/gdec/verification/reference_problems.py`, `tests/verification/test_wp2_stage1_kirsch.py`):**
  - `KirschBenchmark` executes the graded quarter-annulus problem via production `GDECMesh`, `ConstitutiveTensor`, `LinearElasticitySolver.create_basis` / `assemble_stiffness`, `FEMSolution`, and `PostProcessor.process`.
  - `select_radial_boundary_facets()` restricts selection to `mesh.boundary_facets()` and tests both vertex radii against `1e-10 * max(1, radius)`, eliminating the `96x128` `atol=0.05` interior-facet leakage (`128` outer facets and `128` inner facets on `96x128`).
  - `build_graded_quarter_annulus(..., symmetric_diagonals=True)` splits quad cells symmetrically across `theta = pi/4`, eliminating the degenerate 1-triangle patch at `(0, a)` (`2` one-ring elements at both `(0, a)` and `(a, 0)`, plus 2-ring linear SPR recovery `>= 6` elements).
  - Closed-form `analytical_displacement()`, `analytical_stress_cartesian()`, `analytical_von_mises()`, and `KirschGeometricError` (area, inner/outer arc lengths, sagittas, and `chord_consistent` vs `nominal_arc` traction load difference) are mathematically consistent across both `plane_stress` and `plane_strain`.
- **Independent Numerical Reproduction (`PYTHONPATH=f:/gdec-wp2-audit/src`):**
  - `plane_stress` `(12,16) -> (24,32) -> (48,64) -> (96,128)`:
    - `kt_tensile_one_ring`: `2.559556 -> 2.783940 -> 2.895437 -> 2.949169` (monotonically converging from below; rate `1.0393`).
    - `kt_tensile_spr`: `2.841974 -> 2.976474 -> 3.003990 -> 3.006266` (`0.21%` error at `96x128`).
    - `kt_compressive_spr`: `-0.851636 -> -0.971380 -> -0.999084 -> -1.003200`.
    - `disp_l2_rel_error`: `0.006519 -> 0.001745 -> 0.000445 -> 0.000112` (rate `1.9563`).
    - `stress_vm_l2_rel_error`: `0.027234 -> 0.014136 -> 0.007139 -> 0.003578` (rate `0.9771`).
    - `area_rel_error`: `0.001606 -> 0.000402 -> 0.000100 -> 0.000025` (rate `1.9998`).
  - `plane_strain` `(12,16) -> (24,32) -> (48,64) -> (96,128)`:
    - `kt_tensile_one_ring`: `2.572015 -> 2.792908 -> 2.900969 -> 2.952304` (rate `1.0561`); `kt_tensile_spr`: `2.854680 -> 2.985845 -> 3.009643 -> 3.009426`; `disp_l2` rate `1.9440`; `stress_vm_l2` rate `1.0141`.
  - All `6` tests in `test_wp2_stage1_kirsch.py` and `12` tests in `test_reference_library.py` passed.

### 3.2 Track B — Constitutive REF-05 & `sigma_zz` (`bd2084b`): **PASS**
- **Diff Verification (`src/gdec/fem/postprocess.py`, `tests/verification/test_wp2_stage1_constitutive.py`):**
  - `PostprocessResult` adds `sigma_zz: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))` at the end, preserving 10-argument positional backward compatibility.
  - `PostProcessor._out_of_plane_stress()` computes `self.c.nu * (sigma_xx + sigma_yy)` for `"plane_strain"` and `np.zeros_like(sigma_xx, dtype=float)` for `"plane_stress"`; `PostProcessor._von_mises(..., sigma_zz=None)` preserves 3-arg callers while `PostProcessor.process()` populates `sigma_zz` and passes it to `_von_mises`.
  - `test_wp2_stage1_constitutive.py` (`8` tests) independently verifies `ConstitutiveTensor` + `LinearElasticitySolver` + `PostProcessor.process()` for both `plane_stress` and `plane_strain` across a biaxial patch test, REF-05 Lamé thick-cylinder meshes `(8,12)`, `(16,24)`, `(32,48)` (with exact `boundary_facets()` inner pressure selection, $O(h^2)$ `u_r`, $O(h^1)$ `sigma_rr`/`sigma_tt`/`sigma_zz`/continuous-`L2` `von_mises`), physical stiffening consistency, and smooth 2D MMS convergence (`N=4,8,16,32`). All `8` tests passed.

### 3.3 Track C — Production Mutation `33/33` & Outcome Classification (`8bf990d` + working-tree fix): **PASS**
- **Implementation Audit:**
  - `src/gdec/verification/mutation_harness.py` implements strict classification (`KILLED`, `SURVIVED`, `INVALID_MUTANT`, `ERROR`, `INVALID_BASELINE`), 1-indexed failure line reporting (`int(tb_entry.lineno) + 1`), custom `expected_failure_type` / `expected_failure_pattern`, and `mutate_function_ast` / `AstMutator`.
  - `scripts/run_mutation_campaign.py` removes the stale `gdec.fem.constitutive` docstring, defines `MutantSpec` with `intended_defect`, `mutation_mechanism`, and `expected_failure_type`, and replaces FEM wrapper stubs with `25` AST-level internal mutations across all `8` `src/gdec/fem/` modules (`elasticity` `4`, `mesh` `3`, `postprocess` `3`, `boundary_conditions` `2`, `solvers.iterative` `4`, `estimators` `5`, `matrix_diagnostics` `2`, `adaptivity` `2`) plus `8` DSE/EIR mutants (`33` total).
- **Post-Merge Fix Verified (`git diff src/gdec/verification/mutation_harness.py`):**
  - Line `486`: `compile(mod_ast, filename=filepath, mode="exec")` uses the real source `filepath` (avoiding synthetic `<mutant:...>` filenames in `coverage.py` / tracebacks).
  - Lines `633-641`: `run_mutation_trial_1_stiffness_constitutive()` saves `orig_descriptor = ConstitutiveTensor.__dict__["from_properties"]` and restores `ConstitutiveTensor.from_properties = orig_descriptor` in `finally:`, preventing `@classmethod` descriptor corruption when `test_mutation_resilience.py` runs before `test_wp2_stage1_mutation.py` in `pytest -q tests/`.
  - Confirmed `pytest -q tests/` now executes `test_mutation_resilience.py` and `test_wp2_stage1_mutation.py` in alphabetical order with `0` failures (`492 passed, 14 skipped`).

### 3.4 Track D & E — Status Register, CI Hygiene & Historical Correction (`60e94df`): **PASS**
- **Diff Verification:**
  - `src/gdec/verification/status_register.py`: Expands `SYSTEM_CAPABILITIES` from `24` to `32` capabilities (`22 NUMERICALLY VERIFIED`, `10 TESTED`), adds `resolve_repo_dir()` eliminating `os.getcwd()` coupling, isolates `collect_live_test_results()` in a clean subprocess (`-p no:cacheprovider`, `--rootdir`, `-c pyproject.toml`), captures `setup`/`call`/`teardown` failure phases in `PytestCollector`, tightens `cap.test_files` matching (`nodeid == tf or nodeid.startswith(tf + "::")`) and non-required failure handling, and hardens `verify_traceability` (`on_disk_path` `git_valid`/`dirty`/`collection_errors`/`pytest_exit_code`, non-empty `required_test_node_ids`, `required_nodes_passed`, `failed_test_ids`, `passed_test_ids`).
  - `scripts/generate_status_register.py`: Adds `--repo-dir` and resolves default paths via `resolve_repo_dir()`.
  - `.gitignore`: Adds `coverage.json`.
  - `tests/test_v02_profiling_and_reuse.py`: Resolves `examples/cantilever.gdc` via `Path(__file__).resolve().parents[1]` and stabilizes `test_runtime_profiler` at `grid_size=(40, 15), repetitions=5` (`1200` DOFs, odd-sample median after warmup) while asserting both `factorization_reuse_baseline_ms > factorization_reuse_optimized_ms` and `factorization_reuse_speedup > 1.0`.
  - `tests/verification/test_status_register_traceability.py`: Updates lines `81-82` to `NUMERICALLY VERIFIED == 22` and `TESTED == 10`.
  - `tests/verification/test_wp2_stage1_register.py`: Adds `15` tests covering capability inclusion, `.gitignore`, CWD independence, stale SHA (in-memory, on-disk, strict CLI), missing execution (`NOT_RUN`), `4` false-PASS tampering variants, non-required failure, collection error, and `setup`/`call`/`teardown` failures.
  - `research/wp2-audit/WP2_HISTORICAL_EVIDENCE_CORRECTION.md`: Accurately supersedes `research/wp2-mutation-classification-final/REPORT.md:48-61` (`2abc1a2`) with the exact 14 mutants verified in `git show 2abc1a2:scripts/run_mutation_campaign.py` without modifying the historical report.

---

## 4. Verification of `F1`–`F6` & Original Mutant Mapping Integrity

- Confirmed `F2`–`F6` and the original claim-to-mutant mapping remain **NOT FOUND** and were **not fabricated** in any Stage 1 document or code change (only Gate `F1` for ADR-013 exists in `research/wp2-residual-gate-closure/`).
- Spot-checked `git log --all --oneline -S "MUT-AST-01"`, `git log --all --oneline -S "ThicknessBudgetEvaluator"`, and `git show 2abc1a2:scripts/run_mutation_campaign.py`, confirming `2abc1a2` actually defined `MUT-FEM-01..02`, `MUT-SOLV-01..02`, `MUT-AMR-01..02`, `MUT-DSE-01..05`, and `MUT-EIR-01..03`, consistent with `WP2_HISTORICAL_EVIDENCE_CORRECTION.md`.

---

## 5. Independent Test & CLI Execution Summary (`f:/gdec-wp2-audit`)

| Check | State Tested | Outcome | Notes |
|---|---|---|---|
| Full repository suite (`pytest -q tests/`) | `033a8e6` + `mutation_harness.py` fix | **`492 passed, 14 skipped in 209.53s`** (`exit 0`) | 14 CUDA skips on non-GPU host; `0` failed |
| Targeted Stage 1 + core verification suites (`9` test files) | `033a8e6` | **`99 passed in 211.25s`** (`exit 0`) | Ran prior to `mutation_harness.py` edit |
| `scripts/run_mutation_campaign.py --output <scratch>/mutation_report.json` | `033a8e6` | **`33/33` killed (`100.0%`)**, `0` survived/invalid/errors (`exit 0`) | 1-indexed `source_location` verified |
| `scripts/generate_status_register.py` + `--check` (strict, no bypass flags) | `033a8e6` (clean) | **`[PASS]` (`32` capabilities: `22 NUMERICALLY VERIFIED`, `10 TESTED`)** (`exit 0`) | Must re-run after committing `mutation_harness.py` |

*(Note: Branch coverage floor check and standalone `run_mutation_campaign.py` / `generate_status_register.py` CLI re-runs were reported by `@coordinator` after the `mutation_harness.py` edit and were not separately re-run by the reviewer since `pytest -q tests/` already includes `test_wp2_stage1_mutation.py::test_campaign_covers_all_required_fem_modules_and_kills_100_percent` and `test_status_register_traceability.py`.)*

---

## 6. Remaining Limitations & Unresolved Items

1. **Uncommitted `mutation_harness.py` Fix:** `src/gdec/verification/mutation_harness.py` must be committed on `research/wp2-audit-swarm` before strict `generate_status_register.py --check` will observe a clean git tree.
2. **Minor Descriptor Pattern in Trial 4 (`mutation_harness.py:711-716`):** `run_mutation_trial_4_amr_marking` still captures `orig = MeshAdaptor.mark_elements` instead of `MeshAdaptor.__dict__["mark_elements"]`; harmless for `staticmethod` class calls, though using `__dict__` is cleaner.
3. **Status Register Points REF-05/REF-06/Mutation Capabilities to Legacy Suites (`status_register.py:375-526`):** Because Track D ran prior to merge, `fem_ref05_lame_thick_cylinder` and `fem_ref06_kirsch_plate_hole` still gate on `tests/verification/test_reference_library.py` (standalone `skfem`), and `fem_mutation_resilience_gate` gates on `tests/verification/test_mutation_resilience.py`; the `4` new `tests/verification/test_wp2_stage1_*.py` suites are not yet registered in `SYSTEM_CAPABILITIES`.
4. **Production Solver / Mesh Rectangular Boundary Limitation (`mesh.py`, `elasticity.py`):** `GDECMesh.get_boundary_facets()` and `LinearElasticitySolver.solve()` still support only rectangular `'left'/'right'/'top'/'bottom'` boundaries, so `KirschBenchmark.solve()` calls `LinearElasticitySolver.assemble_stiffness()` + `skfem.condense` + `PostProcessor.process()` directly rather than `LinearElasticitySolver.solve()`.
5. **Legacy Standalone `skfem` Tests Retained in `test_reference_library.py`:** Per Stage 1 ownership boundaries, `test_reference_library.py` retains the original standalone `skfem` REF-05/REF-06 tests (including the mixed-constitutive `2.622947` sensitivity test and `atol=0.05` `outer_facets` selector).
6. **Minor CI & Mutation Test Items:**
   - `tests/verification/test_status_register_traceability.py:387` (`test_cli_script_generates_and_checks`) still invokes `--check` with `--allow-dirty --allow-stale` (strict `--check` is covered in `test_wp2_stage1_register.py` on clean isolated repos).
   - `.github/workflows/ci.yml` `coverage-and-mutation` job runs on `windows-latest`/Py3.13 without a post-test `git status` cleanliness assertion (though `coverage.json` and `results/mutation_campaign_report.json` are now both gitignored).
   - `MUT-EIR-01..03` and `MUT-ITER-01/02/04` rely on `expected_failure_type="Failed"` + `expected_failure_pattern="DID NOT RAISE"`, and `MUT-BC-01/02`, `MUT-SOLV-01/02`, `MUT-EIR-02/03` patch consumer/test module aliases where `from ... import ...` bindings exist.
