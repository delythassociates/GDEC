# GDEC — WP2 Stage 1 Final Mutation Audit

**Script:** `scripts/run_mutation_campaign.py`  
**Harness:** `src/gdec/verification/mutation_harness.py`  
**Observed Run (Pre-Commit Closeout):** `33/33 killed (100.0%)`, `0` survived, `0` invalid, `0` execution errors  
**Report SHA-256 (`wp2_mutation_report.json`):** `b9ce2d577a7bac491ceb7979a96e9e24c4069f6add8e60c601cc14e94f7b0bb5` (`source_revision`: `2dce0210073d9d99d3f514642cf7fc49872b1257` before closeout commit; re-run in CI on final commit SHA)

---

## 1. Scope & Limitations

- This campaign is a **targeted 33-mutant** suite (`25` in-process AST-mutated FEM targets across `8` `src/gdec/fem/` modules + `5` DSE + `3` EIR `runtime_monkeypatch` mutants).
- It is **not** a whole-repository exhaustive AST mutation campaign.
- All `33` unmutated baseline tests are verified to pass before mutant injection (`INVALID_BASELINE` aborts if any baseline fails).
- `mutation_harness.py` classifies outcomes strictly into `KILLED`, `SURVIVED`, `INVALID_MUTANT`, `ERROR`, and `INVALID_BASELINE`, with `1`-indexed line numbers.

---

## 2. Justification of `DID NOT RAISE` (`Failed`) Kills (`MUT-ITER-01/02/04` & `MUT-EIR-01/02/03`)

Six mutants (`MUT-ITER-01`, `MUT-ITER-02`, `MUT-ITER-04`, `MUT-EIR-01`, `MUT-EIR-02`, `MUT-EIR-03`) are killed with `pytest` exception class `Failed` (`Failed: DID NOT RAISE ...` at `_pytest/outcomes.py:162`). These are **genuine production-defect detections**, not test-harness errors:

- **`MUT-ITER-01` (`ConjugateGradientSolver.solve`, logical):** Mutates the SPD compatibility gate (`M.is_spd` check) so an incompatible preconditioner is silently accepted instead of raising. The killer test (`test_cg_preconditioner_spd_compatibility_gate`) asserts `pytest.raises(...)` and kills the mutant when it fails to raise.
- **`MUT-ITER-02` (`ConjugateGradientSolver.solve`, relational):** Mutates `delta_sym > self.sym_tol` so asymmetric matrices are not rejected when symmetry checking is enabled. The killer test (`test_cg_rejects_asymmetric_matrix_when_checked`) asserts `pytest.raises(...)` and kills the mutant.
- **`MUT-ITER-04` (`JacobiPreconditioner.__init__`, relational):** Mutates `min_val <= 0.0` diagonal validation so non-positive diagonal entries are not rejected. The killer test (`test_jacobi_preconditioner_validation`) asserts `pytest.raises(...)` and kills the mutant.
- **`MUT-EIR-01`, `MUT-EIR-02`, `MUT-EIR-03`:** Mutate dimension-check, recursion-depth, and identifier control/confusable validation gates in `gdec.eir`; killer tests assert `pytest.raises(...)` and kill the mutants when invalid inputs are silently accepted.

---

## 3. Complete 33-Mutant Trace Table

| Mutant ID | Target Module | Target Function | Type | Classification | Exception | Killer Test |
|---|---|---|---|---|---|---|
| `MUT-FEM-01` | `gdec.fem.elasticity` | `ConstitutiveTensor.from_properties` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison` |
| `MUT-FEM-02` | `gdec.fem.elasticity` | `ConstitutiveTensor.from_properties` | `boundary` | `KILLED` | `AssertionError` | `tests/test_fem_mathematical_verification.py::test_manufactured_solution_pure_bending` |
| `MUT-FEM-03` | `gdec.fem.elasticity` | `LinearElasticitySolver.assemble_stiffness` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison` |
| `MUT-FEM-04` | `gdec.fem.elasticity` | `ConstitutiveTensor.from_properties` | `arithmetic` | `KILLED` | `AssertionError` | `tests/verification/test_wp2_stage1_mutation.py::test_plane_strain_constitutive_and_postprocess_contract` |
| `MUT-MESH-01` | `gdec.fem.mesh` | `GDECMesh.element_areas` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_mesh.py::test_initial_mesh_creation` |
| `MUT-MESH-02` | `gdec.fem.mesh` | `GDECMesh.get_boundary_facets` | `relational` | `KILLED` | `AssertionError` | `tests/test_mesh.py::test_boundary_facet_tagging` |
| `MUT-MESH-03` | `gdec.fem.mesh` | `GDECMesh.refine_elements` | `logical` | `KILLED` | `AssertionError` | `tests/test_mesh.py::test_local_refinement` |
| `MUT-POST-01` | `gdec.fem.postprocess` | `PostProcessor._von_mises` | `boundary` | `KILLED` | `AssertionError` | `tests/test_fem_mathematical_verification.py::test_plane_strain_out_of_plane_stress_invariant` |
| `MUT-POST-02` | `gdec.fem.postprocess` | `PostProcessor._von_mises` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_fem_mathematical_verification.py::test_plane_strain_out_of_plane_stress_invariant` |
| `MUT-POST-03` | `gdec.fem.postprocess` | `PostProcessor.process` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_fem_mathematical_verification.py::test_constant_strain_patch_test_distorted_mesh` |
| `MUT-BC-01` | `gdec.fem.boundary_conditions` | `parse_loads` | `boundary` | `KILLED` | `AssertionError` | `tests/test_v02_reference.py::test_reference_multi_resolution_convergence` |
| `MUT-BC-02` | `gdec.fem.boundary_conditions` | `parse_boundary_conditions` | `boundary` | `KILLED` | `AssertionError` | `tests/test_v02_profiling_and_reuse.py::test_factorization_reuse_speedup_and_accuracy` |
| `MUT-ITER-01` | `gdec.fem.solvers.iterative` | `ConjugateGradientSolver.solve` | `logical` | `KILLED` | `Failed` | `tests/test_iterative_solvers.py::test_cg_preconditioner_spd_compatibility_gate` |
| `MUT-ITER-02` | `gdec.fem.solvers.iterative` | `ConjugateGradientSolver.solve` | `relational` | `KILLED` | `Failed` | `tests/test_iterative_solvers.py::test_cg_rejects_asymmetric_matrix_when_checked` |
| `MUT-ITER-03` | `gdec.fem.solvers.iterative` | `ConjugateGradientSolver.solve` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_iterative_solvers.py::test_cg_solver_exact_on_laplacian` |
| `MUT-ITER-04` | `gdec.fem.solvers.iterative` | `JacobiPreconditioner.__init__` | `relational` | `KILLED` | `Failed` | `tests/test_iterative_solvers.py::test_jacobi_preconditioner_validation` |
| `MUT-EST-01` | `gdec.fem.estimators` | `FacetTractionJumpEvaluator.evaluate` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_dwr_verification.py::test_dwr_qoi_error_estimation_and_effectivity_convergence` |
| `MUT-EST-02` | `gdec.fem.estimators` | `DualWeightEvaluator.compute_edge_bubble_integral` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_dwr_verification.py::test_dwr_manufactured_polynomial_bubble_integration` |
| `MUT-EST-03` | `gdec.fem.estimators` | `ElementResidualEvaluator.evaluate` | `boundary` | `KILLED` | `AssertionError` | `tests/test_dwr_verification.py::test_dwr_element_volume_residual_thickness_scaling` |
| `MUT-EST-04` | `gdec.fem.estimators` | `DWREstimator.estimate` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_estimators.py::test_estimator_indicators` |
| `MUT-EST-05` | `gdec.fem.estimators` | `RefinementEstimator.compute_zz_recovery_indicator` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_estimators.py::test_estimator_indicators` |
| `MUT-SOLV-01` | `gdec.fem.matrix_diagnostics` | `compute_symmetry_defect` | `return_value` | `KILLED` | `AssertionError` | `tests/test_matrix_diagnostics.py::test_symmetry_defect_exact_and_perturbed` |
| `MUT-SOLV-02` | `gdec.fem.matrix_diagnostics` | `analyze_stiffness_matrix` | `logical` | `KILLED` | `AssertionError` | `tests/test_matrix_diagnostics.py::test_partially_constrained_system_remains_singular` |
| `MUT-AMR-01` | `gdec.fem.adaptivity` | `MeshAdaptor.mark_elements` | `relational` | `KILLED` | `AssertionError` | `tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error` |
| `MUT-AMR-02` | `gdec.fem.adaptivity` | `MeshAdaptor.mark_elements` | `boundary` | `KILLED` | `AssertionError` | `tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error` |
| `MUT-DSE-01` | `gdec.dse.scaling` | `RestrictedLinearElasticScaling.evaluate_scalar` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement` |
| `MUT-DSE-02` | `gdec.dse.scaling` | `RestrictedLinearElasticScaling.evaluate_scalar` | `arithmetic` | `KILLED` | `AssertionError` | `tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement` |
| `MUT-DSE-03` | `gdec.dse.evaluator` | `SingleQoIEvaluator.evaluate` | `relational` | `KILLED` | `AssertionError` | `tests/test_dse.py::test_evaluator_selects_reject_when_risk_exceeds` |
| `MUT-DSE-04` | `gdec.dse.evaluator` | `SingleQoIEvaluator.evaluate` | `logical` | `KILLED` | `AssertionError` | `tests/test_dse.py::test_evaluator_refusal_on_missing_uncertainty` |
| `MUT-DSE-05` | `gdec.dse.evaluator` | `SingleQoIEvaluator.evaluate` | `boundary` | `KILLED` | `AssertionError` | `tests/test_dse.py::test_evaluator_known_gaussian_calculation` |
| `MUT-EIR-01` | `gdec.eir.expressions` | `_add_type` | `logical` | `KILLED` | `Failed` | `tests/eir/test_expression_typing.py::test_addition_requires_equal_dimensions` |
| `MUT-EIR-02` | `gdec.eir.expressions` | `infer_expression_type` | `boundary` | `KILLED` | `Failed` | `tests/eir/test_adversarial_hardening.py::TestAdversarialFuzzing::test_deeply_nested_expression_rejected_with_typed_error` |
| `MUT-EIR-03` | `gdec.eir.models` | `_identifier` | `boundary` | `KILLED` | `Failed` | `tests/eir/test_adversarial_hardening.py::TestAdversarialFuzzing::test_identifier_rejects_control_and_confusable_characters[foo\x00bar]` |
