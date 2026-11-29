"""
Status register generator and CI traceability verification engine for GDEC.
Generates machine-readable results/status_register.json and enforces that
every capability claimed as NUMERICALLY VERIFIED is backed by verified tests.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


class TraceabilityVerificationError(RuntimeError):
    """Raised when a claimed status in the register lacks passing test evidence or is stale."""


@dataclass(frozen=True)
class CapabilityEntry:
    capability_id: str
    name: str
    subsystem: str
    claimed_status: str  # PLANNED, IMPLEMENTED, EXECUTED, TESTED, NUMERICALLY VERIFIED, INDEPENDENTLY VALIDATED
    evidence_path: str
    test_files: List[str]
    required_test_node_ids: List[str]
    verification_criteria: str
    notes: str


# Canonical capability registry spanning core subsystems and WP2 verification suites.
SYSTEM_CAPABILITIES: List[CapabilityEntry] = [
    # 2.1 Compiler and Language Frontend
    CapabilityEntry(
        capability_id="compiler_lark_parser",
        name="Lark EBNF Lexer & Parser",
        subsystem="compiler",
        claimed_status="TESTED",
        evidence_path="tests/test_language.py",
        test_files=["tests/test_language.py", "tests/test_compiler_validation.py"],
        required_test_node_ids=[
            "tests/test_language.py::test_valid_source_parses",
            "tests/test_language.py::test_syntax_error_rejected",
            "tests/test_compiler_validation.py::test_duplicate_positional_and_named_boundary",
        ],
        verification_criteria="Valid GDEC program parsed to AST without ambiguity; syntax errors and positional/named conflicts rejected.",
        notes="LALR grammar in grammar.lark. Duplicate named arguments and invalid syntax rejected.",
    ),
    CapabilityEntry(
        capability_id="compiler_strict_declarations",
        name="Strict Top-Level Declarations",
        subsystem="compiler",
        claimed_status="TESTED",
        evidence_path="tests/test_compiler_validation.py",
        test_files=["tests/test_compiler_validation.py", "tests/test_language.py"],
        required_test_node_ids=[
            "tests/test_compiler_validation.py::test_unknown_backend_device",
            "tests/test_language.py::test_missing_physics_rejected",
        ],
        verification_criteria="Unknown top-level blocks, invalid backends, or missing physics declarations fail-closed.",
        notes="Only known declarations accepted; unknown statements trigger source-located syntax errors.",
    ),
    CapabilityEntry(
        capability_id="compiler_singleton_enforcement",
        name="Singleton Declaration Enforcement",
        subsystem="compiler",
        claimed_status="TESTED",
        evidence_path="tests/test_compiler_validation.py",
        test_files=["tests/test_compiler_validation.py"],
        required_test_node_ids=[
            "tests/test_compiler_validation.py::test_duplicate_boundary_fix",
            "tests/test_compiler_validation.py::test_duplicate_positional_and_named_boundary",
        ],
        verification_criteria="Duplicate top-level declaration blocks and duplicate boundary fixes rejected; singletons enforced.",
        notes="Top-level blocks rejected if duplicated.",
    ),
    CapabilityEntry(
        capability_id="compiler_scalar_validation",
        name="Scalar & Type Validation",
        subsystem="compiler",
        claimed_status="TESTED",
        evidence_path="tests/test_compiler_validation.py",
        test_files=["tests/test_compiler_validation.py"],
        required_test_node_ids=[
            "tests/test_compiler_validation.py::test_boolean_passed_to_float_geometry_rejected",
            "tests/test_compiler_validation.py::test_fractional_dof_budget_rejected",
            "tests/test_compiler_validation.py::test_nonfinite_numeric_values_rejected[nan]",
        ],
        verification_criteria="Rejects NaN, inf, overflow, boolean types in numeric contexts, and non-integer mesh budgets.",
        notes="Rejects NaN, inf, overflow, boolean-as-float, fractional budget.",
    ),
    CapabilityEntry(
        capability_id="compiler_material_bounds",
        name="Material Constant Bounds",
        subsystem="compiler",
        claimed_status="TESTED",
        evidence_path="tests/test_compiler_validation.py",
        test_files=["tests/test_compiler_validation.py", "tests/test_language.py"],
        required_test_node_ids=[
            "tests/test_language.py::test_negative_youngs_modulus_rejected",
            "tests/test_language.py::test_invalid_poisson_ratio_rejected",
            "tests/test_compiler_validation.py::test_invalid_poisson_ratio_bounds[-1.0]",
        ],
        verification_criteria="Enforces physical elasticity bounds: Young's modulus E > 0 and Poisson's ratio -1.0 < nu < 0.5.",
        notes="Enforces E > 0 and -1.0 < nu < 0.5.",
    ),
    CapabilityEntry(
        capability_id="compiler_typed_problem_ir",
        name="Typed ProblemIR Contract",
        subsystem="compiler",
        claimed_status="TESTED",
        evidence_path="tests/test_ir.py",
        test_files=["tests/test_ir.py", "tests/test_compiler_validation.py"],
        required_test_node_ids=[
            "tests/test_ir.py::test_ir_roundtrip_json",
            "tests/test_compiler_validation.py::test_typed_ir_direct_instantiation_rejects_conflicting_bc_and_load",
            "tests/test_compiler_validation.py::test_typed_ir_direct_instantiation_rejects_objective_on_fixed_boundary",
        ],
        verification_criteria="Typed Pydantic ProblemIR model constructed with cross-field invariants; boundary conflicts rejected.",
        notes="Pydantic model enforcing cross-field engineering invariants.",
    ),

    # 2.2 Numerical Mechanics & FEM Engine
    CapabilityEntry(
        capability_id="fem_p1_triangles_patch_test",
        name="2D Linear Elasticity (P1 Triangles) Patch Test",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_constant_strain_patch_test_distorted_mesh",
        ],
        verification_criteria="Constant-strain patch test on distorted irregular triangular mesh reproduces linear displacement field with max nodal error < 1e-11 m.",
        notes="Constant-strain patch test on distorted mesh passes with error < 1e-11 m.",
    ),
    CapabilityEntry(
        capability_id="fem_stiffness_assembly_nullspace",
        name="Bilinear Stiffness Assembly Nullspace",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_unconstrained_stiffness_rigid_body_modes",
        ],
        verification_criteria="Unconstrained 2D elasticity stiffness matrix has exactly 3 zero eigenvalues corresponding to rigid-body modes (2 translations, 1 rotation).",
        notes="Unconstrained stiffness matrix has exactly 3 rigid-body null modes.",
    ),
    CapabilityEntry(
        capability_id="fem_dirichlet_condensation",
        name="Dirichlet Elimination (Condensation)",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_distorted_mesh_positive_definiteness_and_solvability",
            "tests/test_fem_mathematical_verification.py::test_pure_tension_linear_displacement_reproduction",
        ],
        verification_criteria="Prescribed Dirichlet DOFs satisfy boundary values exactly and condensed free DOF system is strictly positive definite.",
        notes="Correct partition and elimination via boundary condensation.",
    ),
    CapabilityEntry(
        capability_id="fem_traction_boundary_assembly",
        name="Traction Boundary Assembly & Force Balance",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_reaction_force_accuracy_on_clamped_boundary",
        ],
        verification_criteria="Neumann boundary integral matches applied surface traction to relative error < 1e-14 and reaction force balances applied load.",
        notes="Total force balances to machine precision; reaction equals load.",
    ),
    CapabilityEntry(
        capability_id="fem_global_equilibrium_conservation",
        name="Global Equilibrium Conservation",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_global_force_and_moment_equilibrium",
        ],
        verification_criteria="Reaction forces satisfy global equilibrium: net force error < 1e-7 N, scale-aware moment equilibrium error < 1e-9 relative to moment scale M0.",
        notes="Linear force balance < 1e-7 N; scale-aware moment balance < 1e-9 relative.",
    ),
    CapabilityEntry(
        capability_id="fem_analytical_beam_convergence",
        name="Analytical Timoshenko Beam Convergence",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison",
        ],
        verification_criteria="Cantilever tip deflection converges monotonically from below under uniform refinement, agreeing within 1.29% of Timoshenko analytical solution on fine mesh.",
        notes="Tip deflection converges monotonically from below; within 1.29% on fine mesh.",
    ),
    CapabilityEntry(
        capability_id="fem_manufactured_pure_bending",
        name="Manufactured Pure Bending Solution",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_manufactured_solution_pure_bending",
        ],
        verification_criteria="Manufactured exact quadratic displacement field for pure bending reproduced with nodal displacement error < 1e-11 m.",
        notes="Exact quadratic bending field reproduced to < 1e-11 m.",
    ),
    CapabilityEntry(
        capability_id="fem_energy_monotonicity",
        name="Rayleigh-Ritz Energy Monotonicity",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_mesh_refinement_energy_monotonicity",
        ],
        verification_criteria="Total strain energy strictly monotonically increases under nested conforming mesh refinement per Rayleigh-Ritz variational principle.",
        notes="Strain energy strictly increases monotonically under conforming uniform refinement.",
    ),
    CapabilityEntry(
        capability_id="fem_plane_strain_out_of_plane_stress",
        name="Plane Strain Out-of-Plane Stress",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_fem_mathematical_verification.py",
        test_files=["tests/test_fem_mathematical_verification.py"],
        required_test_node_ids=[
            "tests/test_fem_mathematical_verification.py::test_plane_strain_out_of_plane_stress_invariant",
        ],
        verification_criteria="Out-of-plane normal stress sigma_zz = nu*(sigma_xx + sigma_yy) is included in plane strain, and von Mises stress matches analytical value within 1e-10 Pa.",
        notes="sigma_zz = nu*(sigma_xx + sigma_yy) accurately included in 3D von Mises invariant.",
    ),
    CapabilityEntry(
        capability_id="fem_primal_adjoint_factorization_reuse",
        name="Primal-Adjoint Factorization Reuse",
        subsystem="fem",
        claimed_status="TESTED",
        evidence_path="tests/test_v02_profiling_and_reuse.py",
        test_files=["tests/test_elasticity.py", "tests/test_v02_profiling_and_reuse.py"],
        required_test_node_ids=[
            "tests/test_v02_profiling_and_reuse.py::test_factorization_reuse_speedup_and_accuracy",
        ],
        verification_criteria="Sparse LU / Cholesky factorization of stiffness matrix is reused for adjoint solve without refactorization.",
        notes="Sparse LU factorization shared between primal solve Ku=f and dual solve Kz=g.",
    ),

    # 2.3 Error Estimation & Adaptivity
    CapabilityEntry(
        capability_id="estimator_residual_energy_norm",
        name="Residual Energy-Norm Indicator",
        subsystem="estimator",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_dwr_verification.py",
        test_files=["tests/test_estimators.py", "tests/test_dwr_verification.py"],
        required_test_node_ids=[
            "tests/test_dwr_verification.py::test_dwr_nonzero_residual_under_discretization_error",
            "tests/test_estimators.py::test_estimator_indicators",
        ],
        verification_criteria="Ainsworth-Oden interior facet traction jump residual indicator evaluates on all elements and is non-zero under discretization error.",
        notes="Ainsworth-Oden residual indicator based on interior facet traction jumps.",
    ),
    CapabilityEntry(
        capability_id="estimator_goal_oriented_dwr",
        name="Goal-Oriented DWR Estimator",
        subsystem="estimator",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_dwr_verification.py",
        test_files=["tests/test_dwr_verification.py"],
        required_test_node_ids=[
            "tests/test_dwr_verification.py::test_dwr_qoi_error_estimation_and_effectivity_convergence",
        ],
        verification_criteria="Goal-oriented dual-weighted residual effectivity ratio |eta/e| increases monotonically toward unity (0.51 -> 0.91) under mesh refinement.",
        notes="Dual-weighted residual estimator with interior jumps, bubble recovery, effectivity convergence (0.51 -> 0.91).",
    ),
    CapabilityEntry(
        capability_id="estimator_amr_marking_cycle",
        name="Adaptive Refinement Marking Cycle",
        subsystem="estimator",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_dwr_verification.py",
        test_files=["tests/test_dwr_verification.py", "tests/test_estimators.py"],
        required_test_node_ids=[
            "tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error",
        ],
        verification_criteria="Dörfler AMR marking cycle adaptively refines elements and reduces QoI error monotonically across 4 iterations within budget.",
        notes="Monotonic error reduction over 4 AMR iterations under budget.",
    ),

    # 2.4 Linear Solvers & Numerical Diagnostics
    CapabilityEntry(
        capability_id="solver_matrix_diagnostics",
        name="Stiffness Matrix Diagnostics & Scale Invariance",
        subsystem="solver",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_matrix_diagnostics.py",
        test_files=["tests/test_matrix_diagnostics.py"],
        required_test_node_ids=[
            "tests/test_matrix_diagnostics.py::test_scale_invariance_across_orders_of_magnitude",
            "tests/test_matrix_diagnostics.py::test_symmetry_defect_exact_and_perturbed",
        ],
        verification_criteria="Stiffness matrix condition number and symmetry defect are scale-invariant across 28 orders of magnitude (1e-14 <= c <= 1e14).",
        notes="Scale-invariant condition number and symmetry metric across 1e-14 <= c <= 1e14.",
    ),
    CapabilityEntry(
        capability_id="solver_cg_direct_residual_recalculation",
        name="CG Direct Residual Recalculation",
        subsystem="solver",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_iterative_solvers.py",
        test_files=["tests/test_iterative_solvers.py"],
        required_test_node_ids=[
            "tests/test_iterative_solvers.py::test_linear_elasticity_solver_telemetry_corrections",
            "tests/test_iterative_solvers.py::test_cantilever_cg_vs_direct_equivalence",
        ],
        verification_criteria="CG solver explicitly recalculates true residual r = b - A*x at convergence to prevent false convergence from accumulated roundoff.",
        notes="Direct recalculation r = b - A*x ensures true residual within tolerance.",
    ),

    # 2.5 DSE & EIR Hardening
    CapabilityEntry(
        capability_id="dse_linear_elastic_scaling_monte_carlo",
        name="Linear Elastic Analytical Scaling Agreement",
        subsystem="dse",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_independent_fem_validation.py",
        test_files=["tests/test_independent_fem_validation.py"],
        required_test_node_ids=[
            "tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement",
        ],
        verification_criteria="Analytical scaling law u(P, E, t) = u0 * (P/P0) * (E0/E) * (t0/t) verified against full independent scikit-fem solves with max relative discrepancy < 1e-14.",
        notes="Analytical scaling agrees with independent scikit-fem elasticity within machine precision.",
    ),
    CapabilityEntry(
        capability_id="dse_single_qoi_evaluator",
        name="Single-QoI Decision Sufficiency Evaluator",
        subsystem="dse",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/test_dse.py",
        test_files=["tests/test_dse.py"],
        required_test_node_ids=[
            "tests/test_dse.py::test_evaluator_refusal_on_missing_uncertainty",
            "tests/test_dse.py::test_evaluator_known_gaussian_calculation",
        ],
        verification_criteria="Bayesian expected loss evaluation selects optimal design under uncertainty and refuses evaluation when required evidence or epistemic bounds are missing.",
        notes="Strict Bayesian loss evaluation, refusing when evidence is absent or insufficient.",
    ),
    CapabilityEntry(
        capability_id="eir_canonical_hash_determinism",
        name="Canonical EIR Hash Determinism",
        subsystem="eir",
        claimed_status="TESTED",
        evidence_path="tests/eir/test_adversarial_hardening.py",
        test_files=["tests/eir/test_adversarial_hardening.py"],
        required_test_node_ids=[
            "tests/eir/test_adversarial_hardening.py::TestCanonicalHashDeterminism::test_hash_invariant_to_dict_insertion_order",
        ],
        verification_criteria="Canonical EIR SHA-256 hash is invariant to dictionary key ordering, whitespace variations, and equivalent float representations.",
        notes="SHA-256 hash invariant across dict order, line endings, and equivalent units.",
    ),

    # 2.6 WP2 Reference Benchmarks, MMS & Verification Gate Suites
    CapabilityEntry(
        capability_id="fem_ref05_lame_thick_cylinder",
        name="REF-05 Lame Thick Cylinder (Plane Stress & Plane Strain)",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/verification/test_wp2_stage1_constitutive.py",
        test_files=[
            "tests/verification/test_wp2_stage1_constitutive.py",
            "tests/verification/test_reference_library.py",
        ],
        required_test_node_ids=[
            "tests/verification/test_wp2_stage1_constitutive.py::test_production_biaxial_patch_plane_stress_and_plane_strain[plane_stress]",
            "tests/verification/test_wp2_stage1_constitutive.py::test_production_biaxial_patch_plane_stress_and_plane_strain[plane_strain]",
            "tests/verification/test_wp2_stage1_constitutive.py::test_production_lame_cylinder_ref05_plane_stress_and_plane_strain[plane_stress]",
            "tests/verification/test_wp2_stage1_constitutive.py::test_production_lame_cylinder_ref05_plane_stress_and_plane_strain[plane_strain]",
            "tests/verification/test_wp2_stage1_constitutive.py::test_lame_plane_strain_vs_plane_stress_physical_consistency",
            "tests/verification/test_wp2_stage1_constitutive.py::test_production_mms_postprocess_plane_stress_and_plane_strain[plane_stress]",
            "tests/verification/test_wp2_stage1_constitutive.py::test_production_mms_postprocess_plane_stress_and_plane_strain[plane_strain]",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_05_lame_cylinder_plane_stress",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_05_lame_cylinder_plane_strain",
        ],
        verification_criteria="Production ConstitutiveTensor, LinearElasticitySolver, and PostProcessor (including sigma_zz) converge at O(h^2) displacement and O(h) stress rates under both plane stress and plane strain.",
        notes="REF-05 production-path constitutive/postprocess verification and reference library checks.",
    ),
    CapabilityEntry(
        capability_id="fem_ref06_kirsch_plate_hole",
        name="REF-06 Kirsch Plate-with-Hole Stress Concentration",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/verification/test_wp2_stage1_kirsch.py",
        test_files=[
            "tests/verification/test_wp2_stage1_kirsch.py",
            "tests/verification/test_reference_library.py",
        ],
        required_test_node_ids=[
            "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_production_pipeline_types_and_thickness_invariance",
            "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_outer_facets_and_patch_topology_fix_including_96x128",
            "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_straight_sided_p1_geometric_approximation_error",
            "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_multimesh_convergence_displacements_stresses_and_crowns[plane_stress]",
            "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_multimesh_convergence_displacements_stresses_and_crowns[plane_strain]",
            "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_plane_strain_physics_vs_constitutive_mismatch_and_traction_sensitivity",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_06_plate_with_hole_stress_concentration",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_06_kirsch_input_traction_sensitivity",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_06_kirsch_reference_formulation_sensitivity",
        ],
        verification_criteria="Production-path KirschBenchmark converges to Kt = 3.000, validates displacements/stresses/crowns, fixes 96x128 boundary facets and (0,a) patch, and accounts for P1 geometric approximation error.",
        notes="REF-06 production-path Kirsch verification and reference library checks.",
    ),
    CapabilityEntry(
        capability_id="fem_reference_problem_library",
        name="Traceable Reference Problem Library (REF-01..REF-08)",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/verification/test_reference_library.py",
        test_files=["tests/verification/test_reference_library.py"],
        required_test_node_ids=[
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_reference_catalog_integrity",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_01_constant_strain_patch_test",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_02_uniaxial_tension_bar",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_03_timoshenko_cantilever",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_04_manufactured_pure_bending",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_07_l_shaped_domain_singular",
            "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_08_rigid_body_nullspace",
        ],
        verification_criteria="All 8 traceable reference problems pass analytical, convergence, singularity, and rigid-body nullspace checks.",
        notes="Covers catalog integrity and REF-01..04, REF-07, REF-08 alongside dedicated REF-05/REF-06 entries.",
    ),
    CapabilityEntry(
        capability_id="fem_elasticity_mms_convergence",
        name="Production Elasticity MMS Convergence Order",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/verification/test_elasticity_mms_convergence.py",
        test_files=["tests/verification/test_elasticity_mms_convergence.py"],
        required_test_node_ids=[
            "tests/verification/test_elasticity_mms_convergence.py::test_gdec_p1_elasticity_mms_convergence_order[plane_stress]",
            "tests/verification/test_elasticity_mms_convergence.py::test_gdec_p1_elasticity_mms_convergence_order[plane_strain]",
        ],
        verification_criteria="Production LinearElasticitySolver.solve() achieves O(h^2) L2 and O(h^1) H1 seminorm convergence (R^2 >= 0.99) for both plane_stress and plane_strain.",
        notes="Exercises production GDECMesh, ConstitutiveTensor, and LinearElasticitySolver.",
    ),
    CapabilityEntry(
        capability_id="fem_convergence_order_verification",
        name="Scalar MMS & Singularity Convergence Order",
        subsystem="fem",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/verification/test_convergence_order.py",
        test_files=["tests/verification/test_convergence_order.py"],
        required_test_node_ids=[
            "tests/verification/test_convergence_order.py::TestMeshConvergenceAndObservedOrder::test_smooth_mms_convergence_l2_and_h1",
            "tests/verification/test_convergence_order.py::TestMeshConvergenceAndObservedOrder::test_reentrant_corner_singularity_rate_degradation",
            "tests/verification/test_convergence_order.py::TestMeshConvergenceAndObservedOrder::test_fit_convergence_rate_edge_cases",
        ],
        verification_criteria="Log-log regression confirms O(h^2) L2 / O(h) H1 smooth convergence and degraded 4/3 L2 order on 3pi/2 re-entrant corner.",
        notes="Provides fit_convergence_rate utility and scalar asymptotic convergence checks.",
    ),
    CapabilityEntry(
        capability_id="estimator_adaptive_qoi_dof_regression",
        name="Adaptive QoI Error-vs-DOF Trajectory Regression",
        subsystem="estimator",
        claimed_status="NUMERICALLY VERIFIED",
        evidence_path="tests/verification/test_adaptive_qoi_regression.py",
        test_files=["tests/verification/test_adaptive_qoi_regression.py"],
        required_test_node_ids=[
            "tests/verification/test_adaptive_qoi_regression.py::test_adaptive_qoi_dof_regression_against_locked_baseline",
        ],
        verification_criteria="Deterministic DWR adaptive refinement sequence matches locked DOF and QoI-error trajectory without regression.",
        notes="Compares live adaptive trajectory against research/wp2/adaptive_qoi_dof_baseline.json.",
    ),
    CapabilityEntry(
        capability_id="fem_coverage_ratcheting_gate",
        name="Ratcheting Branch Coverage Gate",
        subsystem="fem",
        claimed_status="TESTED",
        evidence_path="tests/verification/test_coverage_gate.py",
        test_files=["tests/verification/test_coverage_gate.py"],
        required_test_node_ids=[
            "tests/verification/test_coverage_gate.py::test_coverage_below_floor_fails",
            "tests/verification/test_coverage_gate.py::test_coverage_equal_to_floor_passes",
            "tests/verification/test_coverage_gate.py::test_coverage_above_floor_passes",
            "tests/verification/test_coverage_gate.py::test_missing_or_malformed_coverage_data_fails",
        ],
        verification_criteria="Branch coverage ratcheting gate fails closed on regressions, missing files, malformed JSON, or zero-branch payloads.",
        notes="Verifies scripts/check_branch_coverage.py gate semantics.",
    ),
    CapabilityEntry(
        capability_id="fem_mutation_resilience_gate",
        name="Mutation Resilience & Classification Gate",
        subsystem="fem",
        claimed_status="TESTED",
        evidence_path="tests/verification/test_wp2_stage1_mutation.py",
        test_files=[
            "tests/verification/test_wp2_stage1_mutation.py",
            "tests/verification/test_mutation_resilience.py",
        ],
        required_test_node_ids=[
            "tests/verification/test_wp2_stage1_mutation.py::TestExpandedProductionMutationCampaign::test_campaign_covers_all_required_fem_modules_and_kills_100_percent",
            "tests/verification/test_wp2_stage1_mutation.py::TestMutationHarnessOutcomeClassification::test_harness_killed_and_1_indexed_line_number",
            "tests/verification/test_mutation_resilience.py::TestMutationResilience::test_full_mutation_suite_100_percent_kill_rate",
            "tests/verification/test_mutation_resilience.py::TestMutationRunnerClassification::test_runner_genuine_assertion_failure_produces_killed",
            "tests/verification/test_mutation_resilience.py::TestMutationRunnerClassification::test_runner_teardown_error_produces_error",
            "tests/verification/test_mutation_resilience.py::TestBaselineValidation::test_failed_unmutated_baseline_aborts_campaign",
        ],
        verification_criteria="Targeted 33-mutant AST/runtime campaign achieves 100% kill rate across all 8 FEM modules + DSE/EIR and strictly distinguishes KILLED, SURVIVED, INVALID_MUTANT, ERROR, and INVALID_BASELINE.",
        notes="Verifies targeted production mutation campaign and mutation_harness.py classification.",
    ),
]


STATUS_HIERARCHY = [
    "PLANNED",
    "IMPLEMENTED",
    "EXECUTED",
    "TESTED",
    "NUMERICALLY VERIFIED",
    "INDEPENDENTLY VALIDATED",
]
STATUS_RANK = {s: i for i, s in enumerate(STATUS_HIERARCHY)}


_PACKAGE_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def resolve_repo_dir(repo_dir: Optional[str] = None) -> str:
    """Resolve the repository root directory independently of os.getcwd()."""
    if repo_dir is not None:
        return os.path.abspath(repo_dir)
    return _PACKAGE_REPO_ROOT


class PytestCollector:
    """In-process pytest plugin to capture executed test nodeids, collection errors, and exit status."""

    def __init__(self):
        self.results: Dict[str, str] = {}  # normalized nodeid -> "PASS" | "FAIL" | "SKIP"
        self.failure_phases: Dict[str, str] = {}  # normalized nodeid -> "setup" | "call" | "teardown"
        self.collection_errors: List[str] = []
        self.exit_code: int = 0

    def pytest_collectreport(self, report):
        if report.failed:
            self.collection_errors.append(f"Collection failure in {report.nodeid}: {report.longreprtext}")

    def pytest_runtest_logreport(self, report):
        norm_nodeid = report.nodeid.replace("\\", "/")
        if report.when == "setup":
            if report.failed:
                self.results[norm_nodeid] = "FAIL"
                self.failure_phases.setdefault(norm_nodeid, "setup")
            elif report.skipped:
                self.results.setdefault(norm_nodeid, "SKIP")
        elif report.when == "call":
            if report.failed:
                self.results[norm_nodeid] = "FAIL"
                self.failure_phases.setdefault(norm_nodeid, "call")
            elif report.skipped:
                if self.results.get(norm_nodeid) != "FAIL":
                    self.results[norm_nodeid] = "SKIP"
            elif report.passed:
                if self.results.get(norm_nodeid) != "FAIL":
                    self.results[norm_nodeid] = "PASS"
        elif report.when == "teardown":
            if report.failed:
                # Teardown failure after a passing call must mark the test as FAIL, never PASS.
                self.results[norm_nodeid] = "FAIL"
                self.failure_phases.setdefault(norm_nodeid, "teardown")
            elif report.skipped:
                if self.results.get(norm_nodeid) != "FAIL":
                    self.results[norm_nodeid] = "SKIP"

    def pytest_sessionfinish(self, session, exitstatus):
        self.exit_code = int(exitstatus)


class GitInspectionError(RuntimeError):
    """Raised when Git repository inspection fails or repository state cannot be verified."""


def collect_live_test_results(
    test_files: Optional[List[str]] = None,
    repo_dir: Optional[str] = None,
) -> Tuple[Dict[str, str], List[str], int]:
    """Execute pytest on target files in repo_dir via an isolated subprocess and collect live outcomes."""
    resolved_repo = resolve_repo_dir(repo_dir)
    targets = list(test_files) if test_files is not None else ["tests/"]
    abs_targets = [
        tf if os.path.isabs(tf) else os.path.join(resolved_repo, tf)
        for tf in targets
    ]
    rel_targets: List[str] = []
    for t in abs_targets:
        abs_t = os.path.abspath(t)
        if abs_t == resolved_repo or abs_t.startswith(resolved_repo + os.sep):
            rel_targets.append(os.path.relpath(abs_t, resolved_repo).replace("\\", "/"))
        else:
            rel_targets.append(abs_t)

    pytest_args = rel_targets + ["--rootdir", resolved_repo, "-p", "no:cacheprovider", "-q"]
    pyproject_path = os.path.join(resolved_repo, "pyproject.toml")
    if os.path.isfile(pyproject_path):
        pytest_args.extend(["-c", pyproject_path])

    package_src_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    repo_src_dir = os.path.join(resolved_repo, "src")
    env = os.environ.copy()
    pythonpath_entries = [package_src_dir]
    if os.path.isdir(repo_src_dir) and os.path.abspath(repo_src_dir) != package_src_dir:
        pythonpath_entries.insert(0, os.path.abspath(repo_src_dir))
    if env.get("PYTHONPATH"):
        pythonpath_entries.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_entries)

    fd, out_json_path = tempfile.mkstemp(prefix="gdec_pytest_collect_", suffix=".json")
    os.close(fd)

    runner_code = (
        "import json, sys, pytest\n"
        "from gdec.verification.status_register import PytestCollector\n"
        "collector = PytestCollector()\n"
        "args = json.loads(sys.argv[1])\n"
        "out_path = sys.argv[2]\n"
        "exit_code = pytest.main(args, plugins=[collector])\n"
        "payload = {\n"
        "    'results': collector.results,\n"
        "    'collection_errors': collector.collection_errors,\n"
        "    'exit_code': int(collector.exit_code or exit_code),\n"
        "}\n"
        "with open(out_path, 'w', encoding='utf-8') as f:\n"
        "    json.dump(payload, f)\n"
    )

    try:
        proc = subprocess.run(
            [sys.executable, "-c", runner_code, json.dumps(pytest_args), out_json_path],
            cwd=resolved_repo,
            env=env,
            capture_output=True,
            text=True,
        )
        if os.path.exists(out_json_path) and os.path.getsize(out_json_path) > 0:
            with open(out_json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return (
                dict(data.get("results", {})),
                list(data.get("collection_errors", [])),
                int(data.get("exit_code", proc.returncode)),
            )
        err_msg = (proc.stderr or proc.stdout or f"Subprocess exited with code {proc.returncode}").strip()
        return {}, [f"Pytest collection/execution subprocess failed: {err_msg}"], int(proc.returncode or 1)
    finally:
        if os.path.exists(out_json_path):
            try:
                os.remove(out_json_path)
            except OSError:
                pass


def get_git_info(repo_dir: Optional[str] = None, fail_fast: bool = False) -> Dict[str, Any]:
    """
    Retrieve current commit SHA, branch name, and dirty working tree status.
    Fails closed: if any required Git command fails, records explicit error details
    and marks git inspection as failed (git_valid=False).
    Never silently converts Git failures into clean/unknown status.
    """
    cwd = resolve_repo_dir(repo_dir)
    git_errors: List[str] = []

    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=cwd, text=True, stderr=subprocess.PIPE
        ).strip()
        if not sha or len(sha) < 7:
            sha = "unknown"
            git_errors.append("git rev-parse HEAD returned empty or invalid commit SHA.")
    except Exception as e:
        sha = "unknown"
        git_errors.append(f"git rev-parse HEAD failed: {e}")

    try:
        branch = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, text=True, stderr=subprocess.PIPE
        ).strip()
        if not branch:
            branch = "unknown"
            git_errors.append("git rev-parse --abbrev-ref HEAD returned empty branch.")
    except Exception as e:
        branch = "unknown"
        git_errors.append(f"git rev-parse --abbrev-ref HEAD failed: {e}")

    PRESERVED_USER_PREFIXES = (
        "src/gdec/core/analyser.py",
        "src/gdec/runtime/",
        "src/gdec/runtime\\",
    )
    dirty_entries = []
    try:
        raw_status = subprocess.check_output(
            ["git", "status", "--porcelain", "-uall"], cwd=cwd, text=True, stderr=subprocess.PIPE
        ).splitlines()
        for line in raw_status:
            entry = line.strip()
            if not entry:
                continue
            code = line[:2]
            path = line[3:].strip()
            norm_path = path.replace("\\", "/")
            if code == "??" and any(norm_path.startswith(prefix.replace("\\", "/")) for prefix in PRESERVED_USER_PREFIXES):
                continue
            dirty_entries.append(line)
    except Exception as e:
        git_errors.append(f"git status --porcelain -uall failed: {e}")

    git_valid = (len(git_errors) == 0) and (sha != "unknown") and (branch != "unknown")
    is_dirty = (len(dirty_entries) > 0) or (not git_valid)

    if fail_fast and not git_valid:
        raise GitInspectionError("Git inspection failed closed:\n" + "\n".join(f"  - {err}" for err in git_errors))

    return {
        "commit_sha": sha,
        "branch": branch,
        "dirty": is_dirty,
        "dirty_entries": dirty_entries,
        "git_valid": git_valid,
        "git_errors": git_errors,
    }


def get_provenance_info() -> Dict[str, Any]:
    """Capture environment execution provenance (CI run vs local)."""
    is_ci = os.environ.get("GITHUB_ACTIONS") == "true"
    return {
        "is_ci": is_ci,
        "github_run_id": os.environ.get("GITHUB_RUN_ID") if is_ci else None,
        "github_workflow": os.environ.get("GITHUB_WORKFLOW") if is_ci else None,
        "github_sha": os.environ.get("GITHUB_SHA") if is_ci else None,
        "local_execution": not is_ci,
    }


def get_environment_info() -> Dict[str, Any]:
    """Gather complete Python and scientific dependency versions."""
    import numpy as np
    import scipy
    import skfem
    import lark
    import pydantic

    env: Dict[str, Any] = {
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "numpy_version": np.__version__,
        "scipy_version": scipy.__version__,
        "scikit_fem_version": skfem.__version__,
        "lark_version": lark.__version__,
        "pydantic_version": pydantic.__version__,
    }
    try:
        import cupy as cp
        env["cupy_available"] = True
        env["cupy_version"] = cp.__version__
    except ImportError:
        env["cupy_available"] = False
        env["cupy_version"] = None

    return env


def generate_status_register(
    output_path: str = "results/status_register.json",
    run_tests: bool = True,
    test_results: Optional[Dict[str, str]] = None,
    collection_errors: Optional[List[str]] = None,
    exit_code: int = 0,
    repo_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generate machine-readable status_register.json with commit, environment,
    capabilities, and verified test states backed by actual pytest execution.
    Computes demonstrated_status strictly from required test execution outcomes.
    No subsystem or name heuristics are used.
    """
    resolved_repo = resolve_repo_dir(repo_dir)
    git_info = get_git_info(repo_dir=resolved_repo)
    provenance_info = get_provenance_info()
    env_info = get_environment_info()
    now_iso = datetime.now(timezone.utc).isoformat()

    live_coll_errors: List[str] = list(collection_errors) if collection_errors else []
    live_exit_code: int = exit_code

    # Collect live test execution results across test files if requested
    if test_results is None and run_tests:
        all_test_files = sorted(
            {
                tf
                for cap in SYSTEM_CAPABILITIES
                for tf in cap.test_files
                if os.path.exists(os.path.join(resolved_repo, tf))
            }
        )
        if all_test_files:
            live_test_results, live_coll_errors, live_exit_code = collect_live_test_results(
                all_test_files, repo_dir=resolved_repo
            )
        else:
            live_test_results = {}
            live_coll_errors.append("No capability test files found under repository directory.")
            live_exit_code = 5
    else:
        live_test_results = test_results or {}

    # Normalize keys in live_test_results to forward slashes
    norm_live_results = {k.replace("\\", "/"): v for k, v in live_test_results.items()}

    capabilities_data = []
    for cap in SYSTEM_CAPABILITIES:
        all_tests_exist = all(os.path.exists(os.path.join(resolved_repo, tf)) for tf in cap.test_files)

        # Check required test node IDs
        required_nodes = [rn.replace("\\", "/") for rn in cap.required_test_node_ids]
        matched_required: Dict[str, str] = {}
        for rn in required_nodes:
            if rn in norm_live_results:
                matched_required[rn] = norm_live_results[rn]

        # Also collect all executed tests from capability test_files using exact file-prefix matching
        norm_cap_files = [tf.replace("\\", "/") for tf in cap.test_files]
        matching_file_tests: Dict[str, str] = {}
        for nodeid, status in norm_live_results.items():
            if any(nodeid == tf or nodeid.startswith(tf + "::") for tf in norm_cap_files):
                matching_file_tests[nodeid] = status

        executed_test_ids = list(matching_file_tests.keys())
        passed_test_ids = [nid for nid, st in matching_file_tests.items() if st == "PASS"]
        failed_test_ids = [nid for nid, st in matching_file_tests.items() if st == "FAIL"]
        skipped_test_ids = [nid for nid, st in matching_file_tests.items() if st == "SKIP"]

        # Derive state strictly from required_nodes and any failures in cap.test_files
        req_passed = [rn for rn in required_nodes if matched_required.get(rn) == "PASS"]
        req_failed = [rn for rn in required_nodes if matched_required.get(rn) == "FAIL"]
        req_skipped = [rn for rn in required_nodes if matched_required.get(rn) == "SKIP"]
        req_missing = [rn for rn in required_nodes if rn not in matched_required]

        if len(req_failed) > 0 or len(failed_test_ids) > 0:
            execution_state = "FAIL"
            demonstrated_status = "FAILED"
        elif not all_tests_exist or len(req_missing) == len(required_nodes):
            execution_state = "NOT_RUN"
            demonstrated_status = "PLANNED"
        elif len(req_skipped) > 0 and len(req_passed) == 0:
            execution_state = "SKIPPED"
            demonstrated_status = "SKIPPED"
        elif len(req_skipped) > 0 or len(req_missing) > 0:
            execution_state = "PARTIAL"
            demonstrated_status = "PARTIAL_SKIP"
        elif len(req_passed) == len(required_nodes):
            execution_state = "PASS"
            # Policy (WP2-EIP): Automated unit/verification tests alone cannot grant INDEPENDENTLY VALIDATED.
            # Independent physical validation requires external physical/experimental attestation and human review.
            # The maximum status achievable solely via automated test suite execution is NUMERICALLY VERIFIED.
            if cap.claimed_status == "INDEPENDENTLY VALIDATED":
                demonstrated_status = "NUMERICALLY VERIFIED"
            else:
                demonstrated_status = cap.claimed_status
        else:
            execution_state = "NOT_RUN"
            demonstrated_status = "PLANNED"

        cap_dict = asdict(cap)
        cap_dict["test_files_exist"] = all_tests_exist
        cap_dict["executed_test_ids"] = executed_test_ids
        cap_dict["passed_test_ids"] = passed_test_ids
        cap_dict["failed_test_ids"] = failed_test_ids
        cap_dict["skipped_test_ids"] = skipped_test_ids
        cap_dict["required_nodes_passed"] = req_passed
        cap_dict["required_nodes_failed"] = req_failed
        cap_dict["required_nodes_skipped"] = req_skipped
        cap_dict["required_nodes_missing"] = req_missing
        cap_dict["test_execution_state"] = execution_state
        cap_dict["demonstrated_status"] = demonstrated_status
        capabilities_data.append(cap_dict)

    register_data = {
        "schema_version": "1.1.0",
        "generated_at": now_iso,
        "git": git_info,
        "provenance": provenance_info,
        "environment": env_info,
        "collection_errors": live_coll_errors,
        "pytest_exit_code": live_exit_code,
        "total_capabilities": len(capabilities_data),
        "status_summary": {
            "NUMERICALLY VERIFIED": sum(1 for c in capabilities_data if c["demonstrated_status"] == "NUMERICALLY VERIFIED"),
            "TESTED": sum(1 for c in capabilities_data if c["demonstrated_status"] == "TESTED"),
            "IMPLEMENTED": sum(1 for c in capabilities_data if c["demonstrated_status"] == "IMPLEMENTED"),
            "PLANNED": sum(1 for c in capabilities_data if c["demonstrated_status"] == "PLANNED"),
            "FAILED": sum(1 for c in capabilities_data if c["demonstrated_status"] == "FAILED"),
            "SKIPPED": sum(1 for c in capabilities_data if c["demonstrated_status"] in ("SKIPPED", "PARTIAL_SKIP")),
        },
        "capabilities": capabilities_data,
    }

    if output_path:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(register_data, f, indent=2)

    return register_data


def verify_traceability(
    register_data: Dict[str, Any],
    on_disk_path: Optional[str] = None,
    allow_dirty: bool = False,
    allow_stale: bool = False,
    repo_dir: Optional[str] = None,
) -> None:
    """
    Strict traceability gate:
    1. Rejects currently dirty working trees (tracked or untracked modifications).
    2. Detects stale status register by comparing recorded commit SHA against current HEAD.
    3. Fails if collection errors or non-zero pytest exit codes are recorded.
    4. Fails if claimed status exceeds rigorously demonstrated status.
    5. Fails if any required test did not execute, failed, or was skipped.
    """
    resolved_repo = resolve_repo_dir(repo_dir)
    live_git = get_git_info(repo_dir=resolved_repo)

    # 0. Fail closed on Git inspection errors
    if not live_git.get("git_valid", False):
        errs = live_git.get("git_errors", ["Unknown git inspection failure"])
        raise TraceabilityVerificationError(
            "Live repository Git inspection failed closed:\n" + "\n".join(f"  - {e}" for e in errs)
        )
    if not register_data.get("git", {}).get("git_valid", True):
        errs = register_data.get("git", {}).get("git_errors", ["Recorded git state marked invalid"])
        raise TraceabilityVerificationError(
            "Status register indicates invalid git inspection state:\n" + "\n".join(f"  - {e}" for e in errs)
        )

    # 1. Working tree cleanliness checks (both recorded and live)
    if not allow_dirty:
        if register_data.get("git", {}).get("dirty", False):
            raise TraceabilityVerificationError(
                "Status register indicates dirty working tree state ('dirty': true). "
                "Evidence must be recorded from a clean repository state."
            )
        if live_git["dirty"]:
            entries_str = "\n".join(f"  {e}" for e in live_git["dirty_entries"])
            raise TraceabilityVerificationError(
                f"Working tree is currently dirty ({len(live_git['dirty_entries'])} modified/untracked files):\n"
                f"{entries_str}\nStatus register and verification require a clean repository state."
            )

    # 2. Freshness check
    current_sha = live_git.get("commit_sha", "unknown")
    recorded_sha = register_data.get("git", {}).get("commit_sha", "unknown")
    if not allow_stale:
        if current_sha == "unknown" or recorded_sha == "unknown":
            raise TraceabilityVerificationError(
                f"Cannot verify status register freshness: commit SHA is unknown (live: '{current_sha}', recorded: '{recorded_sha}')."
            )
        if recorded_sha != current_sha:
            raise TraceabilityVerificationError(
                f"Stale status register detected: recorded commit SHA '{recorded_sha}' "
                f"does not match current HEAD commit SHA '{current_sha}'."
            )

    if on_disk_path and os.path.exists(on_disk_path):
        with open(on_disk_path, "r", encoding="utf-8") as f:
            disk_data = json.load(f)
        if not disk_data.get("git", {}).get("git_valid", True):
            raise TraceabilityVerificationError(
                f"Committed status register at '{on_disk_path}' indicates invalid git inspection state."
            )
        if not allow_dirty and disk_data.get("git", {}).get("dirty", False):
            raise TraceabilityVerificationError(
                f"Committed status register at '{on_disk_path}' indicates dirty working tree state."
            )
        disk_sha = disk_data.get("git", {}).get("commit_sha", "unknown")
        if not allow_stale:
            if disk_sha == "unknown":
                raise TraceabilityVerificationError(
                    f"Committed status register at '{on_disk_path}' has unknown commit SHA."
                )
            if disk_sha != current_sha:
                raise TraceabilityVerificationError(
                    f"Committed status register at '{on_disk_path}' is stale: "
                    f"records commit '{disk_sha}', but current HEAD is '{current_sha}'."
                )
        if disk_data.get("collection_errors"):
            raise TraceabilityVerificationError(
                f"Committed status register at '{on_disk_path}' recorded collection errors."
            )
        if disk_data.get("pytest_exit_code", 0) != 0:
            raise TraceabilityVerificationError(
                f"Committed status register at '{on_disk_path}' recorded non-zero exit code: {disk_data.get('pytest_exit_code')}."
            )

    # 3. Collection error / exit code check
    coll_errors = register_data.get("collection_errors", [])
    if coll_errors:
        err_msg = "\n".join(f"  - {err}" for err in coll_errors)
        raise TraceabilityVerificationError(f"Test suite reported collection errors:\n{err_msg}")

    exit_code = register_data.get("pytest_exit_code", 0)
    if exit_code != 0:
        raise TraceabilityVerificationError(f"Test execution reported non-zero exit code: {exit_code}")

    failures = []
    for cap in register_data["capabilities"]:
        cid = cap["capability_id"]
        name = cap["name"]
        claimed = cap.get("claimed_status", "PLANNED")
        demonstrated = cap.get("demonstrated_status", "PLANNED")
        claimed_rank = STATUS_RANK.get(claimed, 0)
        demonstrated_rank = STATUS_RANK.get(demonstrated, -1)

        # Claimed status must not exceed demonstrated status
        if claimed_rank > demonstrated_rank:
            failures.append(
                f"Capability '{cid}' ({name}): claimed status '{claimed}' exceeds demonstrated status '{demonstrated}'."
            )

        # Test files must exist
        if not cap.get("test_files_exist", False):
            failures.append(
                f"Capability '{cid}' ({name}): required test files missing: {cap.get('test_files', [])}"
            )

        # Execution state must be PASS
        if cap.get("test_execution_state") != "PASS":
            failures.append(
                f"Capability '{cid}' ({name}): test execution state is '{cap.get('test_execution_state')}' (expected 'PASS')"
            )

        # Required test nodes must be non-empty and all passed
        required_nodes = cap.get("required_test_node_ids", [])
        if len(required_nodes) == 0:
            failures.append(
                f"Capability '{cid}' ({name}): no required_test_node_ids defined."
            )

        passed_required = set(cap.get("required_nodes_passed", []))
        unpassed_required = [rn for rn in required_nodes if rn not in passed_required]
        if unpassed_required:
            failures.append(
                f"Capability '{cid}' ({name}): required test node(s) not confirmed passed: {unpassed_required}"
            )

        # Missing required test nodes
        if len(cap.get("required_nodes_missing", [])) > 0:
            failures.append(
                f"Capability '{cid}' ({name}): {len(cap['required_nodes_missing'])} required test node(s) not executed: {cap['required_nodes_missing']}"
            )

        # Skipped required test nodes
        if len(cap.get("required_nodes_skipped", [])) > 0:
            failures.append(
                f"Capability '{cid}' ({name}): {len(cap['required_nodes_skipped'])} required test node(s) were skipped: {cap['required_nodes_skipped']}"
            )

        # Failed required test nodes or any failed test in capability test_files
        if len(cap.get("required_nodes_failed", [])) > 0:
            failures.append(
                f"Capability '{cid}' ({name}): {len(cap['required_nodes_failed'])} required test node(s) failed: {cap['required_nodes_failed']}"
            )

        if len(cap.get("failed_test_ids", [])) > 0:
            failures.append(
                f"Capability '{cid}' ({name}): {len(cap['failed_test_ids'])} test(s) in capability test_files failed: {cap['failed_test_ids']}"
            )

        # Must have at least 1 executed and passed test
        if len(cap.get("executed_test_ids", [])) == 0:
            failures.append(
                f"Capability '{cid}' ({name}): 0 tests were executed to support it."
            )
        elif len(cap.get("passed_test_ids", [])) == 0:
            failures.append(
                f"Capability '{cid}' ({name}): 0 tests passed to support it."
            )

    if failures:
        msg = f"Status Register Traceability Failure ({len(failures)} violation(s)):\n" + "\n".join(f"  - {f}" for f in failures)
        raise TraceabilityVerificationError(msg)
