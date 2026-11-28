# WP2 Historical Evidence Correction: `research/wp2-mutation-classification-final/REPORT.md` (`2abc1a2`)

**Scope & Non-Mutation Policy:** This document formally corrects and supersedes the unsupported mutant/file table in `research/wp2-mutation-classification-final/REPORT.md` lines 48–61 (committed in `2abc1a2f0422539356ad928931fdced692088652` on 2026-11-23). Per audit non-alteration policy, the historical file `research/wp2-mutation-classification-final/REPORT.md` is left unmodified in place; downstream readers and gates MUST NOT treat its lines 48–61 as factual evidence.

---

## 1. Nature of the Historical Discrepancy

In commit `2abc1a2f0422539356ad928931fdced692088652`, `research/wp2-mutation-classification-final/REPORT.md` (Section 2, lines 46–61) presented a 14-row mutation campaign table claiming to report the results of `python scripts/run_mutation_campaign.py` at that commit.

Git history inspection (`git show 2abc1a2:scripts/run_mutation_campaign.py` and `git log --all -S <symbol>`) establishes that **the table in `REPORT.md:48-61` does not match `scripts/run_mutation_campaign.py` at commit `2abc1a2` or any other commit in the repository**:

1. **Non-existent mutation IDs:** `REPORT.md:53-55` and `59-61` list `MUT-AST-01`, `MUT-AST-02`, `MUT-AST-03`, `MUT-REF-01`, `MUT-REF-02`, and `MUT-REF-03`. None of these six IDs were defined in `2abc1a2:scripts/run_mutation_campaign.py` (which instead defined `MUT-FEM-01..02`, `MUT-SOLV-01..02`, `MUT-AMR-01..02`, `MUT-DSE-01..05`, and `MUT-EIR-01..03`).
2. **Non-existent production classes/methods:** `git log --all --oneline -S <symbol>` confirms that `KirschBenchmark` (`MUT-REF-02`), `LShapedDomainSingularityBenchmark` (`MUT-REF-03`), `ThicknessBudgetEvaluator` (`MUT-DSE-03`), `PressureCapacityEvaluator` (`MUT-DSE-04`), `GeometricFeasibilityEvaluator` (`MUT-DSE-05`), and `SafeExpressionEvaluator` (`MUT-AST-01..03`) appear **only** in `2abc1a2` (`REPORT.md`) and `7d1d2b1` (Stage 0 audit reports), and never existed in `src/` or `tests/` at any commit. Likewise, `RestrictedLinearElasticScaling.evaluate_candidate_thickness`, `RestrictedLinearElasticScaling.evaluate_candidate_pressure`, and `validate_eir_expression` do not match the actual targets in `2abc1a2:scripts/run_mutation_campaign.py`.
3. **Non-existent test files and node IDs:** `tests/dse/test_scaling.py`, `tests/dse/test_dse_evaluators.py`, `tests/test_ast_evaluator_adversarial.py`, `test_ref_01_cantilever_mesh_convergence_rate`, and `test_ref_07_lshaped_singularity_detection` never existed in the repository (`git log --all -S` returns only `2abc1a2` and `7d1d2b1`).
4. **Inconsistent table metadata:** `REPORT.md:53-55` records `Captured Exception Class = Failed` alongside `Classification Rationale = Test failed with expected AssertionError during call phase`, and `2abc1a2` did not commit `results/mutation_campaign_report.json`.

---

## 2. Authoritative Record of What `2abc1a2:scripts/run_mutation_campaign.py` Actually Defined

The table below reconstructs the exact 14 mutants defined in `git show 2abc1a2:scripts/run_mutation_campaign.py` (lines 471–810), replacing the unsupported table in `research/wp2-mutation-classification-final/REPORT.md:48-61`:

| Mutation ID | Actual Production Target (`2abc1a2:scripts/run_mutation_campaign.py`) | Actual Target Test Node ID | Unsupported Entry in `REPORT.md:48-61` |
|---|---|---|---|
| `MUT-FEM-01` | `gdec.fem.elasticity.ConstitutiveTensor.from_properties` | `tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison` | Omitted (`MUT-REF-01` fabricated instead) |
| `MUT-FEM-02` | `gdec.fem.elasticity.ConstitutiveTensor.from_properties` | `tests/test_fem_mathematical_verification.py::test_manufactured_solution_pure_bending` | Omitted (`MUT-REF-02` / `KirschBenchmark.solve` fabricated) |
| `MUT-SOLV-01` | `gdec.fem.matrix_diagnostics.compute_symmetry_defect` | `tests/test_matrix_diagnostics.py::test_symmetry_defect_exact_and_perturbed` | Omitted (`MUT-REF-03` / `LShapedDomainSingularityBenchmark.solve` fabricated) |
| `MUT-SOLV-02` | `gdec.fem.matrix_diagnostics.analyze_stiffness_matrix` | `tests/test_matrix_diagnostics.py::test_partially_constrained_system_remains_singular` | Omitted |
| `MUT-AMR-01` | `gdec.fem.adaptivity.MeshAdaptor.mark_elements` | `tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error` | Omitted |
| `MUT-AMR-02` | `gdec.fem.adaptivity.MeshAdaptor.mark_elements` | `tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error` | Omitted |
| `MUT-DSE-01` | `gdec.dse.scaling.RestrictedLinearElasticScaling.evaluate_scalar` | `tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement` | Listed `evaluate_candidate_thickness` in `tests/dse/test_scaling.py` |
| `MUT-DSE-02` | `gdec.dse.scaling.RestrictedLinearElasticScaling.evaluate_scalar` | `tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement` | Listed `evaluate_candidate_pressure` in `tests/dse/test_scaling.py` |
| `MUT-DSE-03` | `gdec.dse.evaluator.SingleQoIEvaluator.evaluate` | `tests/test_dse.py::test_evaluator_selects_reject_when_risk_exceeds` | Listed `ThicknessBudgetEvaluator.evaluate_feasibility` in `tests/dse/test_dse_evaluators.py` |
| `MUT-DSE-04` | `gdec.dse.evaluator.SingleQoIEvaluator.evaluate` | `tests/test_dse.py::test_evaluator_refusal_on_missing_uncertainty` | Listed `PressureCapacityEvaluator.evaluate_feasibility` in `tests/dse/test_dse_evaluators.py` |
| `MUT-DSE-05` | `gdec.dse.evaluator.SingleQoIEvaluator.evaluate` | `tests/test_dse.py::test_evaluator_known_gaussian_calculation` | Listed `GeometricFeasibilityEvaluator.evaluate_feasibility` in `tests/dse/test_dse_evaluators.py` |
| `MUT-EIR-01` | `gdec.eir.expressions._add_type` | `tests/eir/test_expression_typing.py::test_addition_requires_equal_dimensions` | Listed `validate_eir_expression` in `tests/test_ast_evaluator_adversarial.py` |
| `MUT-EIR-02` | `gdec.eir.expressions.infer_expression_type` | `tests/eir/test_adversarial_hardening.py::TestAdversarialFuzzing::test_deeply_nested_expression_rejected_with_typed_error` | Listed `validate_eir_expression` in `tests/test_ast_evaluator_adversarial.py` (+ `MUT-AST-01..03` fabricated) |
| `MUT-EIR-03` | `gdec.eir.models._identifier` | `tests/eir/test_adversarial_hardening.py::TestAdversarialFuzzing::test_identifier_rejects_control_and_confusable_characters` | Listed `validate_eir_expression` in `tests/test_ast_evaluator_adversarial.py` |

---

## 3. Supersession Rule

- `research/wp2-mutation-classification-final/REPORT.md:48-61` is **superseded and non-authoritative**.
- Any claim regarding mutation targets, test node IDs, or kill results must be drawn directly from the checked-in `scripts/run_mutation_campaign.py` and freshly generated `results/mutation_campaign_report.json` artifact for the corresponding commit SHA.
- Note that Section 3 of `research/wp2-mutation-classification-final/REPORT.md` (negative tests in `tests/verification/test_mutation_resilience.py` and `tests/verification/test_status_register_traceability.py`) corresponds to actual tests added in `2abc1a2`, and only the unsupported mutant/file table in lines 48–61 (and summary reference to it) is superseded here.
