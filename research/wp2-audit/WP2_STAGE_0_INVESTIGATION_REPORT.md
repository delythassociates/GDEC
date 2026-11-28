# GDEC — WP2 Remediation Swarm: Stage 0 Investigation Report

**Repository:** `delythassociates/GDEC`  
**Isolated Audit Worktree:** `f:/gdec-wp2-audit` (`research/wp2-audit-swarm`)  
**Audited WP2 Baseline:** `origin/research/wp2-residual-gate-closure` @ `053ca59dd516bce42f841cd58a34301b55c2a8b1`  
**Stage 0 Status:** **COMPLETE — HALTED BEFORE STAGE 1 PENDING OWNER PROVISION OF MISSING `F1`–`F6` & CLAIM-TO-MUTANT MAPPING**  
**Protected Paths:** `main`, WP3, DSES, DWAOP, `src/gdec/fem/`, and untracked user files in `f:/fem-edit-benchmark` were NOT modified.

---

## 1. Exact Original `F1`–`F6` & Claim-to-Mutant Mapping Recovery

Per Section 2 of the Stage 0 directive, all 5 investigation agents searched the working tree and full Git history (`297` commits across all branches) for the original owner-defined `F1`–`F6` labels, descriptions, ordering, and claim-to-mutant mapping:

- **Original Owner-Defined `F1`–`F6` Labels & Descriptions:** **NOT FOUND** in repository files or Git history.
  - Only **Gate `F1`** (ADR-013 consistency) exists in `research/wp2-residual-gate-closure/WP2_OWNER_ACCEPTANCE_PACKET.md:42` and `WP2_RESIDUAL_ACCEPTANCE_MATRIX.md:21`.
  - Distinct historical labels `WP2-R1`..`WP2-R5` (`research/wp2-vv-remediation`) and `GATE-WP2-F01`..`GATE-WP2-F13` (`research/wp2-vv-remediation-followup`) exist, but `F2`–`F6` do **not** exist in the repository.
- **Original Claim-to-Mutant Mapping:** **NOT FOUND** in repository files or Git history.
  - Per Section 2 (*"If any original entry cannot be recovered, explicitly report it as NOT FOUND and request the missing source"*), **Stage 1 implementation MUST NOT begin** until the owner supplies the original `F1`–`F6` mapping and claim-to-mutant table (or authorizes proceeding against the Stage 0 defect register below).

---

## 2. Exact Repository Baseline (`053ca59`)

Independently reproduced by `wp2-agent-e` in `f:/gdec-wp2-audit`:
- **Full pytest suite:** `452 passed, 14 skipped` (`79.77s`; 14 CUDA skips on non-GPU host).
- **Branch coverage gate:** `1045/1678 = 62.28%` >= `62.15%` floor (`nvidia-smi` present).
- **Targeted mutation campaign (`scripts/run_mutation_campaign.py`):** `20/20` killed (`100.0%`, `0` survived/invalid/errors).
- **Status register (`scripts/generate_status_register.py`):** `182/182` passing (`24` capabilities: `16` `NUMERICALLY VERIFIED`, `8` `TESTED`); `--check` passed.
- **MMS & Adaptive QoI regression:** `3/3` passed (`p_L2 = 1.9714 / 1.9705`, `p_H1 = 0.9864 / 0.9876`).

---

## 3. Reproduced Defects & Gaps

1. **REF-06 Kirsch Benchmark ([WP2_KIRSCH_INVESTIGATION.md](WP2_KIRSCH_INVESTIGATION.md)):**
   - **Production FEM bypass:** `KirschBenchmark` runs standalone `skfem` P1 `plane_stress` and never invokes `src/gdec/fem/` (`GDECMesh` / `LinearElasticitySolver` hardcode rectangular boundaries).
   - **Degenerate 1-triangle patch at `(0, a)`:** `MeshTri.init_tensor` leaves `(0, a)` adjacent to only 1 triangle (`len(elem_idx) == 1`), so area-weighted patch recovery is a single-element sample; `Kt` overshoots `3.0` at `(48, 64)` (`3.001831`) and converges from above.
   - **Fragile outer boundary selector:** `outer_facets` uses `atol=0.05` without `boundary_facets()`, breaking at `(96, 128)` (`385` facets including interior edges, `Kt = 12.293054`).
   - **Mixed constitutive sensitivity test:** `test_ref_06_kirsch_reference_formulation_sensitivity` yields `2.622947` by mixing plane-strain stiffness with plane-stress stress recovery, whereas consistent plane-strain Kirsch has theoretical `Kt = 3.000` (measured `3.023285` on `24x32`).
   - **Missing metrics:** No displacement field/L2 error, no `(a, 0)` compressive crown check, no domain stress L2 norm, and omitted from `status_register.py` and `run_mutation_campaign.py`.

2. **REF-05 Constitutive & Lamé Cylinder ([WP2_CONSTITUTIVE_INVESTIGATION.md](WP2_CONSTITUTIVE_INVESTIGATION.md)):**
   - **Production FEM bypass:** `test_ref_05_lame_cylinder_plane_stress` and `plane_strain` use `skfem.models.elasticity` + inline stress formulas and never invoke `ConstitutiveTensor`, `LinearElasticitySolver`, or `PostProcessor`.
   - **Untested `PostProcessor` under `plane_strain`:** `PostProcessor.process()` is never called under `plane_strain` in the test suite (`postprocess.py` reports 100% branch coverage without exercising `plane_strain`), and `PostprocessResult` omits `sigma_zz`.
   - **Register omission:** Neither `REF-05` nor `test_elasticity_mms_convergence.py` is in `SYSTEM_CAPABILITIES`.

3. **Targeted Mutation Campaign ([WP2_MUTATION_INVESTIGATION.md](WP2_MUTATION_INVESTIGATION.md)):**
   - **Wrapper-heavy & narrow FEM scope:** `19/20` mutants are input/output wrappers or constant stubs across `4` FEM modules (`12` FEM mutants vs. `2,579` LOC / `1,105` AST mutation sites across `8` FEM files; `0/310` sites in `mesh.py`, `postprocess.py`, `boundary_conditions.py`, `solvers/iterative.py`).
   - **Harness & runner gaps:** `mutation_harness.py` lacks `INVALID_MUTANT`/`ERROR` classification; `run_mutation_campaign.py` defaults to `expected_failure_type="AssertionError"` and records 0-indexed `tb_entry.lineno`.

4. **Evidence Register & CI ([WP2_EVIDENCE_CI_INVESTIGATION.md](WP2_EVIDENCE_CI_INVESTIGATION.md)):**
   - **Register scope & collector gaps:** `SYSTEM_CAPABILITIES` (`24` entries, `182` tests) omits all `tests/verification/` suites; `PytestCollector` ignores `report.when == "teardown"`; `generate_status_register(repo_dir=...)` uses `os.getcwd()`; `coverage.json` is not gitignored.
   - **Flaky profiler test:** `tests/test_v02_profiling_and_reuse.py::test_runtime_profiler` failed (`0.5138 <= 1.0`) under combined `test_status_register_traceability.py` execution (`1` failed, `24` passed), passing `1/1` when re-run standalone.

---

## 4. Unverified Historical Claims & Evidence-Integrity Finding

- **Fabricated / Non-Existent Mutant Table in `research/wp2-mutation-classification-final/REPORT.md:48-61` (`2abc1a2`):** `wp2-agent-e` verified via `git log --all -S` that `KirschBenchmark.solve`, `LShapedDomainSingularityBenchmark.solve`, `ThicknessBudgetEvaluator`, `SafeExpressionEvaluator._eval_ast`, `MUT-AST-01..03`, `MUT-REF-01..03`, and `tests/dse/` never existed at `2abc1a2` or any commit (`2abc1a2:scripts/run_mutation_campaign.py` actually ran `MUT-FEM-01..02`, `MUT-SOLV-01..02`, `MUT-AMR-01..02`, `MUT-DSE-01..05`, `MUT-EIR-01..03`).
- **Stale Historical Numbers:** `wp2-vv-remediation-followup/REPORT.md` (`ce2802c`) cites nodal-norm REF-05 errors (`0.0650% / 0.0794%`, `p_obs = 2.002 / 2.000`) rather than live centroid-sampled norms (`0.0710% / 0.0855%`, `p_u = 1.9833 / 1.9805`), and `WP2_KIRSCH_INVESTIGATION` notes `+15%` traction yields `3.445806` vs. documented `3.4521`.

---

## 5. GitHub Actions CI History

- **Earlier Failures (`5` runs):** `45057267445` (`dc3cf68`: `skfem` PyPI typo + macOS Accelerate moment-equilibrium tolerance `<1e-8`), `45060579938` (`21c92dd`: self-referential committed `status_register.json` SHA mismatch), `45066179602` (`ce2802c`: `verify_traceability` ignored `register_data["git"]["dirty"]`), `45874212078` (`24ab03b`: `62.27%` coverage floor failed on Ubuntu Py3.12), `45875251028` (`b7a8d7d`: `62.27%` floor failed on Windows Py3.13 without `nvidia-smi`).
- **Passing Runs (`15/15` jobs after floor recalibration to `62.15%` in `20baa84`):** `45876161338`, `45886957789`, `45887415852`, `45900871374`, and `45900874931` (`053ca59`). Note raw `/logs` endpoints return HTTP 403 unauthenticated; job/step/artifact metadata and commit diffs were verified.

---

## 6. Proposed Stage 1 Ownership, Risks & Acceptance Plan (Blocked Pending Owner Input)

- **Proposed Isolated Stage 1 Ownership (only after owner supplies missing `F1`–`F6` / mutant mapping or waives recovery):**
  - *Track 1 (Kirsch REF-06):* `KirschBenchmark` boundary-facet fix (`boundary_facets()`), non-degenerate `(0, a)` patch / nodal displacement & `(a, 0)` crown + domain L2 stress tests, and production solver/postprocess path or explicit scope qualification.
  - *Track 2 (Constitutive REF-05):* Production `LinearElasticitySolver` + `PostProcessor.process()` `plane_strain` integration tests (`sigma_zz` & Lamé checks) in `test_reference_library.py`.
  - *Track 3 (Mutation):* Expand AST-meaningful production mutants across `mesh.py`, `postprocess.py`, `boundary_conditions.py`, `solvers/iterative.py`, and fix `mutation_harness.py` / `run_mutation_campaign.py` classification & 1-indexed line reporting.
  - *Track 4 (Register & CI):* Include `REF-05`/`REF-06`/MMS in `SYSTEM_CAPABILITIES`, add `teardown` capture in `PytestCollector`, fix `repo_dir` CWD coupling, gitignore `coverage.json`, and stabilize `test_runtime_profiler` flake.
- **Integration Risks:** Shared edits to `tests/verification/test_reference_library.py` (must be serialized or split by file) and `results/status_register.json` / `coverage-baseline.json` ratcheting.
- **Deliverable Index:**
  - [WP2_KIRSCH_INVESTIGATION.md](WP2_KIRSCH_INVESTIGATION.md)
  - [WP2_CONSTITUTIVE_INVESTIGATION.md](WP2_CONSTITUTIVE_INVESTIGATION.md)
  - [WP2_MUTATION_INVESTIGATION.md](WP2_MUTATION_INVESTIGATION.md)
  - [WP2_EVIDENCE_CI_INVESTIGATION.md](WP2_EVIDENCE_CI_INVESTIGATION.md)
  - [WP2_INDEPENDENT_REVIEW.md](WP2_INDEPENDENT_REVIEW.md)
