#!/usr/bin/env python3
"""
Targeted production mutation campaign runner for GDEC verification.
Executes a documented, bounded runtime + AST-level mutation campaign across
production modules in:
- gdec.fem.elasticity
- gdec.fem.mesh
- gdec.fem.postprocess
- gdec.fem.boundary_conditions
- gdec.fem.solvers.iterative
- gdec.fem.estimators
- gdec.fem.matrix_diagnostics
- gdec.fem.adaptivity
- gdec.dse.scaling
- gdec.dse.evaluator
- gdec.eir.expressions
- gdec.eir.models

Reports every mutant with explicit trace (mutant -> target -> intended defect ->
detecting test -> expected failure -> outcome), validates baseline test execution
before mutation (aborting on baseline failures), and strictly distinguishes
KILLED, SURVIVED, ERROR, INVALID_MUTANT, and INVALID_BASELINE.
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass
import json
import os
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Union
from unittest.mock import patch

# Ensure src and repo root are in python path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(repo_root, "src"))
sys.path.insert(0, repo_root)

from gdec.verification.mutation_harness import (  # noqa: E402
    AstMutator,
    CapturedFailure,
    ExecutionResult,
    MutationExecutionCapture,
    mutate_function_ast,
    run_target_test,
)


@dataclass(frozen=True)
class MutantSpec:
    mutation_id: str
    target_module: str
    target_function: str
    mutation_type: str
    mutation_mechanism: str
    intended_defect: str
    description: str
    target_test: str
    runner: Callable[[], ExecutionResult]
    expected_failure_type: Union[str, Sequence[str]] = "AssertionError"
    expected_failure_pattern: Optional[str] = None


@dataclass
class MutantRecord:
    mutation_id: str
    target_production_function: str
    mutation_description: str
    target_test_node_id: str
    unmutated_baseline_result: str
    mutation_injection_result: str
    pytest_execution_result: str
    captured_failure_phase: Optional[str]
    exception_class: Optional[str]
    exception_message: Optional[str]
    final_classification: str
    classification_rationale: str
    intended_defect: str = ""
    mutation_mechanism: str = "ast_internal"
    expected_failure_type: str = "AssertionError"
    source_location: Optional[str] = None
    killer_test: Optional[str] = None
    exit_code: Optional[int] = None
    diagnostic: Optional[str] = None
    # Backwards compatibility fields
    mutant_id: str = ""
    target_module: str = ""
    target_function: str = ""
    mutation_type: str = ""
    description: str = ""
    target_test: str = ""
    unmutated_passed: bool = True
    status: str = ""
    failure_type: Optional[str] = None
    phase: Optional[str] = None
    classification: str = ""

    def __post_init__(self):
        if not self.mutant_id:
            self.mutant_id = self.mutation_id
        if not self.description:
            self.description = self.mutation_description
        if not self.target_test:
            self.target_test = self.target_test_node_id
        if not self.status:
            self.status = self.final_classification
        if not self.classification:
            self.classification = self.final_classification
        if not self.failure_type:
            self.failure_type = self.exception_class
        if not self.phase:
            self.phase = self.captured_failure_phase
        if not self.intended_defect:
            self.intended_defect = self.mutation_description


REQUIRED_RECORD_FIELDS = [
    "mutation_id",
    "target_production_function",
    "mutation_description",
    "target_test_node_id",
    "unmutated_baseline_result",
    "mutation_injection_result",
    "pytest_execution_result",
    "captured_failure_phase",
    "exception_class",
    "exception_message",
    "final_classification",
    "classification_rationale",
]

VALID_CLASSIFICATIONS = {"KILLED", "SURVIVED", "ERROR", "INVALID_MUTANT", "INVALID_BASELINE"}


def validate_mutant_record(record: Dict[str, Any]) -> None:
    """Validates that a mutant record conforms to the required audit schema."""
    for field in REQUIRED_RECORD_FIELDS:
        if field not in record:
            raise ValueError(f"Missing required mutant record field: '{field}'")
    if record["final_classification"] not in VALID_CLASSIFICATIONS:
        raise ValueError(
            f"Invalid classification: '{record['final_classification']}'. Must be one of {VALID_CLASSIFICATIONS}"
        )
    if not record["mutation_id"] or not str(record["mutation_id"]).strip():
        raise ValueError("mutation_id cannot be empty")
    if not record["target_production_function"] or not str(record["target_production_function"]).strip():
        raise ValueError("target_production_function cannot be empty")
    if record["final_classification"] == "KILLED":
        if not record["exception_class"]:
            raise ValueError("KILLED mutant must have non-empty exception_class")
        if not record["captured_failure_phase"]:
            raise ValueError("KILLED mutant must have non-empty captured_failure_phase")
        if not record["classification_rationale"]:
            raise ValueError("KILLED mutant must have non-empty classification_rationale")


# ---------------------------------------------------------------------------
# AST Transformers for Genuine Internal Production Fault Injection
# ---------------------------------------------------------------------------


class _ReplaceAssignedConstant(AstMutator):
    """Replace a specific numeric Constant inside an assignment to `target_var`."""

    def __init__(self, target_var: str, old_val: float, new_val: float):
        super().__init__()
        self.target_var = target_var
        self.old_val = old_val
        self.new_val = new_val
        self._in_target = False

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        matches = any(isinstance(t, ast.Name) and t.id == self.target_var for t in node.targets)
        if matches:
            self._in_target = True
            node.value = self.visit(node.value)
            self._in_target = False
            return node
        return self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if self._in_target and isinstance(node.value, (int, float)) and float(node.value) == self.old_val:
            self.mutations_applied += 1
            return ast.copy_location(ast.Constant(value=self.new_val), node)
        return node


class _ZeroOutAssignedRHS(AstMutator):
    """Replace the RHS of assignment to `target_var` with numeric constant 0.0."""

    def __init__(self, target_var: str, match_name_in_rhs: Optional[str] = None):
        super().__init__()
        self.target_var = target_var
        self.match_name_in_rhs = match_name_in_rhs

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        matches = any(isinstance(t, ast.Name) and t.id == self.target_var for t in node.targets)
        if matches:
            if self.match_name_in_rhs is None or self.match_name_in_rhs in ast.dump(node.value):
                self.mutations_applied += 1
                node.value = ast.copy_location(ast.Constant(value=0.0), node.value)
                return node
        return self.generic_visit(node)


class _FlipPlaneStrainSign(AstMutator):
    """Flip `1.0 - 2.0 * nu` -> `1.0 + 2.0 * nu` in ConstitutiveTensor.from_properties."""

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        if any(isinstance(t, ast.Name) and t.id == "lam" for t in node.targets):
            return self.generic_visit(node)
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        node = self.generic_visit(node)
        if (
            isinstance(node.op, ast.Sub)
            and isinstance(node.left, ast.Constant)
            and float(node.left.value) == 1.0
            and "nu" in ast.dump(node.right)
            and "2.0" in ast.dump(node.right)
        ):
            self.mutations_applied += 1
            return ast.copy_location(ast.BinOp(left=node.left, op=ast.Add(), right=node.right), node)
        return node


class _ReplaceReturnConstant(AstMutator):
    """Replace every Return value inside a function with a constant."""

    def __init__(self, value: Any):
        super().__init__()
        self.value = value

    def visit_Return(self, node: ast.Return) -> ast.AST:
        self.mutations_applied += 1
        return ast.copy_location(ast.Return(value=ast.Constant(value=self.value)), node)


class _ReplaceFirstNumericConstant(AstMutator):
    """Replace the first occurrence of `old_val` in the function AST with `new_val`."""

    def __init__(self, old_val: float, new_val: float, max_replacements: int = 1):
        super().__init__()
        self.old_val = old_val
        self.new_val = new_val
        self.max_replacements = max_replacements

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if (
            self.mutations_applied < self.max_replacements
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
            and float(node.value) == self.old_val
        ):
            self.mutations_applied += 1
            return ast.copy_location(ast.Constant(value=self.new_val), node)
        return node


class _MutateRightBoundaryPredicate(AstMutator):
    """Mutate `elif bnd == 'right':` coordinate check `x[0]` -> `x[1]` in GDECMesh.get_boundary_facets."""

    def __init__(self) -> None:
        super().__init__()
        self._in_right_branch = False

    def visit_If(self, node: ast.If) -> ast.AST:
        if (
            isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "bnd"
            and any(isinstance(c, ast.Constant) and c.value == "right" for c in node.test.comparators)
        ):
            self._in_right_branch = True
            node.body = [self.visit(stmt) for stmt in node.body]
            self._in_right_branch = False
            node.orelse = [self.visit(stmt) for stmt in node.orelse]
            return node
        return self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> ast.AST:
        if (
            self._in_right_branch
            and isinstance(node.value, ast.Name)
            and node.value.id == "x"
            and isinstance(node.slice, ast.Constant)
            and node.slice.value == 0
        ):
            self.mutations_applied += 1
            return ast.copy_location(
                ast.Subscript(value=node.value, slice=ast.Constant(value=1), ctx=node.ctx),
                node,
            )
        return self.generic_visit(node)


class _DisableRefineElements(AstMutator):
    """Bypass mesh refinement in GDECMesh.refine_elements by returning `self` unconditionally."""

    def visit_If(self, node: ast.If) -> ast.AST:
        if "marked_elements" in ast.dump(node.test):
            self.mutations_applied += 1
            return ast.copy_location(ast.Return(value=ast.Name(id="self", ctx=ast.Load())), node)
        return self.generic_visit(node)


class _FlipGammaShearSign(AstMutator):
    """Corrupt engineering shear strain `gamma_12 = grad[0, 1, :] + grad[1, 0, :]` -> subtraction."""

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        if (
            any(isinstance(t, ast.Name) and t.id == "gamma_12" for t in node.targets)
            and isinstance(node.value, ast.BinOp)
            and isinstance(node.value.op, ast.Add)
        ):
            self.mutations_applied += 1
            node.value = ast.copy_location(
                ast.BinOp(left=node.value.left, op=ast.Sub(), right=node.value.right),
                node.value,
            )
            return node
        return self.generic_visit(node)


class _DropBoundaryLoadComponent(AstMutator):
    """Corrupt parse_loads by replacing `float(load.ty)` with `0.0`."""

    def visit_Call(self, node: ast.Call) -> ast.AST:
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "float"
            and len(node.args) == 1
            and isinstance(node.args[0], ast.Attribute)
            and node.args[0].attr == "ty"
        ):
            self.mutations_applied += 1
            return ast.copy_location(ast.Constant(value=0.0), node)
        return self.generic_visit(node)


class _DropConstrainedComponents(AstMutator):
    """Corrupt parse_boundary_conditions by returning empty constrained component list."""

    def visit_Call(self, node: ast.Call) -> ast.AST:
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "list"
            and len(node.args) == 1
            and isinstance(node.args[0], ast.Attribute)
            and node.args[0].attr == "constrained_components"
        ):
            self.mutations_applied += 1
            return ast.copy_location(ast.List(elts=[], ctx=ast.Load()), node)
        return self.generic_visit(node)


class _DisablePreconditionerSpdGate(AstMutator):
    """Bypass `if not M.is_spd:` check in ConjugateGradientSolver.solve."""

    def visit_If(self, node: ast.If) -> ast.AST:
        if (
            isinstance(node.test, ast.UnaryOp)
            and isinstance(node.test.op, ast.Not)
            and isinstance(node.test.operand, ast.Attribute)
            and node.test.operand.attr == "is_spd"
        ):
            self.mutations_applied += 1
            node.test = ast.copy_location(ast.Constant(value=False), node.test)
            return node
        return self.generic_visit(node)


class _DisableSymmetryToleranceGate(AstMutator):
    """Disable `if delta_sym > self.sym_tol:` check in ConjugateGradientSolver.solve."""

    def visit_If(self, node: ast.If) -> ast.AST:
        if (
            isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "delta_sym"
        ):
            self.mutations_applied += 1
            node.test = ast.copy_location(ast.Constant(value=False), node.test)
            return node
        return self.generic_visit(node)


class _FlipCGResidualUpdate(AstMutator):
    """Corrupt CG residual recurrence `r -= alpha * w` -> `r += alpha * w`."""

    def visit_AugAssign(self, node: ast.AugAssign) -> ast.AST:
        if (
            isinstance(node.target, ast.Name)
            and node.target.id == "r"
            and isinstance(node.op, ast.Sub)
        ):
            self.mutations_applied += 1
            node.op = ast.Add()
            return node
        return self.generic_visit(node)


class _DisableJacobiMinValGate(AstMutator):
    """Disable `if min_val <= 0.0:` check in JacobiPreconditioner.__init__."""

    def visit_If(self, node: ast.If) -> ast.AST:
        if (
            isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "min_val"
        ):
            self.mutations_applied += 1
            node.test = ast.copy_location(ast.Constant(value=False), node.test)
            return node
        return self.generic_visit(node)


class _CorruptInteriorTractionJumpSign(AstMutator):
    """Corrupt `traction_jumps[0/1, int_idx] = t0_x[int_idx] - t1_x` -> addition."""

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        if (
            "traction_jumps" in ast.dump(node.targets[0])
            and isinstance(node.value, ast.BinOp)
            and isinstance(node.value.op, ast.Sub)
        ):
            self.mutations_applied += 1
            node.value = ast.copy_location(
                ast.BinOp(left=node.value.left, op=ast.Add(), right=node.value.right),
                node.value,
            )
            return node
        return self.generic_visit(node)


class _IgnoreThicknessInElementResidual(AstMutator):
    """Replace `thickness` variable uses with `1.0` inside ElementResidualEvaluator.evaluate."""

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if node.id == "thickness" and isinstance(node.ctx, ast.Load):
            self.mutations_applied += 1
            return ast.copy_location(ast.Constant(value=1.0), node)
        return node


class _FlipInteriorDWRSign(AstMutator):
    """Drop minus sign in `signed_facet_dwr[int_idx] = - thickness * (...)` in DWREstimator.estimate."""

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        if (
            "signed_facet_dwr" in ast.dump(node.targets[0])
            and "int_idx" in ast.dump(node.targets[0])
            and isinstance(node.value, ast.BinOp)
            and isinstance(node.value.left, ast.UnaryOp)
            and isinstance(node.value.left.op, ast.USub)
        ):
            self.mutations_applied += 1
            node.value.left = node.value.left.operand
            return node
        return self.generic_visit(node)


class _CorruptMatrixDiagnosticsNullMode(AstMutator):
    """Force `is_positive_definite = True` in null-mode branch and ignore `not has_null_modes`."""

    def __init__(self) -> None:
        super().__init__()
        self._in_null_branch = False

    def visit_If(self, node: ast.If) -> ast.AST:
        if "has_null_modes" in ast.dump(node.test) and "lambda_min" in ast.dump(node.test):
            self._in_null_branch = True
            node.body = [self.visit(stmt) for stmt in node.body]
            self._in_null_branch = False
            node.orelse = [self.visit(stmt) for stmt in node.orelse]
            return node
        return self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        if (
            self._in_null_branch
            and any(isinstance(t, ast.Name) and t.id == "is_positive_definite" for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and node.value.value is False
        ):
            self.mutations_applied += 1
            node.value = ast.copy_location(ast.Constant(value=True), node.value)
            return node
        if any(isinstance(t, ast.Name) and t.id == "is_cg_eligible" for t in node.targets):
            return self.generic_visit(node)
        return node

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        if (
            isinstance(node.op, ast.Not)
            and isinstance(node.operand, ast.Name)
            and node.operand.id == "has_null_modes"
        ):
            self.mutations_applied += 1
            return ast.copy_location(ast.Constant(value=True), node)
        return self.generic_visit(node)


class _InvertDorflerSort(AstMutator):
    """Remove negation in `np.argsort(-priorities)` so smallest errors are refined first."""

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        if (
            isinstance(node.op, ast.USub)
            and isinstance(node.operand, ast.Name)
            and node.operand.id == "priorities"
        ):
            self.mutations_applied += 1
            return node.operand
        return self.generic_visit(node)


class _ZeroOutMarkedElements(AstMutator):
    """Force `MeshAdaptor.mark_elements` to return empty array after computing priorities."""

    def visit_If(self, node: ast.If) -> ast.AST:
        if "max_dofs_budget" in ast.dump(node.test) and "actual_count" in ast.dump(node.test):
            self.mutations_applied += 1
            node.test = ast.copy_location(ast.Constant(value=True), node.test)
            return node
        return self.generic_visit(node)


def _run_ast_mutant(
    module_name: str,
    qualname: str,
    mutator_factory: Callable[[], AstMutator],
    target_test: str,
    expected_failure_type: Union[str, Sequence[str]] = "AssertionError",
    expected_failure_pattern: Optional[str] = None,
    also_patch_modules: Sequence[str] = (),
) -> ExecutionResult:
    with mutate_function_ast(module_name, qualname, mutator_factory(), also_patch_modules=also_patch_modules):
        return run_target_test(
            target_test,
            expected_failure_type=expected_failure_type,
            expected_failure_pattern=expected_failure_pattern,
        )


def build_mutants() -> List[MutantSpec]:
    """
    Build the bounded production mutation campaign covering all 8 FEM modules
    (elasticity, mesh, postprocess, boundary_conditions, solvers/iterative,
    estimators, matrix_diagnostics, adaptivity) plus DSE and EIR modules.
    """
    mutants: List[MutantSpec] = []

    # -----------------------------------------------------------------------
    # 1. gdec.fem.elasticity (4 AST-level internal mutations)
    # -----------------------------------------------------------------------
    mutants.append(MutantSpec(
        mutation_id="MUT-FEM-01",
        target_module="gdec.fem.elasticity",
        target_function="ConstitutiveTensor.from_properties",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Corrupt plane-stress shear modulus c33 = E / (2*(1+nu)) -> E / (1*(1+nu))",
        description="Double plane-stress shear modulus c33 in ConstitutiveTensor.from_properties",
        target_test="tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.elasticity",
            "ConstitutiveTensor.from_properties",
            lambda: _ReplaceAssignedConstant("c33", 2.0, 1.0),
            "tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-FEM-02",
        target_module="gdec.fem.elasticity",
        target_function="ConstitutiveTensor.from_properties",
        mutation_type="boundary",
        mutation_mechanism="ast_internal",
        intended_defect="Zero out plane-stress Poisson coupling c12 = nu * c11 -> 0.0",
        description="Zero plane-stress Poisson coupling c12 removing anticlastic curvature",
        target_test="tests/test_fem_mathematical_verification.py::test_manufactured_solution_pure_bending",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.elasticity",
            "ConstitutiveTensor.from_properties",
            lambda: _ZeroOutAssignedRHS("c12", match_name_in_rhs="c11"),
            "tests/test_fem_mathematical_verification.py::test_manufactured_solution_pure_bending",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-FEM-03",
        target_module="gdec.fem.elasticity",
        target_function="LinearElasticitySolver.assemble_stiffness",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Remove Voigt factor 2.0 in sig_12 = 2.0 * c33 * eps_u[0, 1] -> 1.0 * c33 * eps_u[0, 1]",
        description="Corrupt Voigt shear factor 2*c33 -> 1*c33 in LinearElasticitySolver.assemble_stiffness",
        target_test="tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.elasticity",
            "LinearElasticitySolver.assemble_stiffness",
            lambda: _ReplaceAssignedConstant("sig_12", 2.0, 1.0),
            "tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-FEM-04",
        target_module="gdec.fem.elasticity",
        target_function="ConstitutiveTensor.from_properties",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Flip plane-strain incompressibility sign (1 - 2*nu) -> (1 + 2*nu) in Lame lambda",
        description="Corrupt plane-strain Lame parameter lam sign (1 - 2*nu -> 1 + 2*nu)",
        target_test="tests/verification/test_wp2_stage1_mutation.py::test_plane_strain_constitutive_and_postprocess_contract",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.elasticity",
            "ConstitutiveTensor.from_properties",
            _FlipPlaneStrainSign,
            "tests/verification/test_wp2_stage1_mutation.py::test_plane_strain_constitutive_and_postprocess_contract",
        ),
    ))

    # -----------------------------------------------------------------------
    # 2. gdec.fem.mesh (3 AST-level internal mutations)
    # -----------------------------------------------------------------------
    mutants.append(MutantSpec(
        mutation_id="MUT-MESH-01",
        target_module="gdec.fem.mesh",
        target_function="GDECMesh.element_areas",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Corrupt shoelace triangle area factor 0.5 -> 1.0 in GDECMesh.element_areas",
        description="Replace 0.5 factor with 1.0 in triangle shoelace area calculation",
        target_test="tests/test_mesh.py::test_initial_mesh_creation",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.mesh",
            "GDECMesh.element_areas",
            lambda: _ReplaceFirstNumericConstant(0.5, 1.0),
            "tests/test_mesh.py::test_initial_mesh_creation",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-MESH-02",
        target_module="gdec.fem.mesh",
        target_function="GDECMesh.get_boundary_facets",
        mutation_type="relational",
        mutation_mechanism="ast_internal",
        intended_defect="Query y-coordinate x[1] instead of x[0] on 'right' boundary predicate",
        description="Corrupt right-boundary facet predicate x[0] -> x[1] in get_boundary_facets",
        target_test="tests/test_mesh.py::test_boundary_facet_tagging",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.mesh",
            "GDECMesh.get_boundary_facets",
            _MutateRightBoundaryPredicate,
            "tests/test_mesh.py::test_boundary_facet_tagging",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-MESH-03",
        target_module="gdec.fem.mesh",
        target_function="GDECMesh.refine_elements",
        mutation_type="logical",
        mutation_mechanism="ast_internal",
        intended_defect="Bypass local conforming refinement by returning unrefined self in refine_elements",
        description="Skip red-green refinement and return unrefined mesh in GDECMesh.refine_elements",
        target_test="tests/test_mesh.py::test_local_refinement",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.mesh",
            "GDECMesh.refine_elements",
            _DisableRefineElements,
            "tests/test_mesh.py::test_local_refinement",
        ),
    ))

    # -----------------------------------------------------------------------
    # 3. gdec.fem.postprocess (3 AST-level internal mutations)
    # -----------------------------------------------------------------------
    mutants.append(MutantSpec(
        mutation_id="MUT-POST-01",
        target_module="gdec.fem.postprocess",
        target_function="PostProcessor._von_mises",
        mutation_type="boundary",
        mutation_mechanism="ast_internal",
        intended_defect="Drop plane-strain out-of-plane stress sigma_zz = nu*(sigma_xx+sigma_yy) -> 0.0",
        description="Zero out plane-strain out-of-plane stress sigma_zz in PostProcessor._von_mises",
        target_test="tests/test_fem_mathematical_verification.py::test_plane_strain_out_of_plane_stress_invariant",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.postprocess",
            "PostProcessor._von_mises",
            lambda: _ZeroOutAssignedRHS("sigma_zz", match_name_in_rhs="sigma_xx"),
            "tests/test_fem_mathematical_verification.py::test_plane_strain_out_of_plane_stress_invariant",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-POST-02",
        target_module="gdec.fem.postprocess",
        target_function="PostProcessor._von_mises",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Corrupt shear invariant coefficient 3.0 * tau_xy**2 -> 1.0 * tau_xy**2",
        description="Replace shear factor 3.0 with 1.0 in Von Mises invariant calculation",
        target_test="tests/test_fem_mathematical_verification.py::test_plane_strain_out_of_plane_stress_invariant",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.postprocess",
            "PostProcessor._von_mises",
            lambda: _ReplaceAssignedConstant("vm_sq", 3.0, 1.0),
            "tests/test_fem_mathematical_verification.py::test_plane_strain_out_of_plane_stress_invariant",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-POST-03",
        target_module="gdec.fem.postprocess",
        target_function="PostProcessor.process",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Corrupt engineering shear strain gamma_12 = du/dy + dv/dx -> du/dy - dv/dx",
        description="Flip sign in engineering shear strain gamma_12 in PostProcessor.process",
        target_test="tests/test_fem_mathematical_verification.py::test_constant_strain_patch_test_distorted_mesh",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.postprocess",
            "PostProcessor.process",
            _FlipGammaShearSign,
            "tests/test_fem_mathematical_verification.py::test_constant_strain_patch_test_distorted_mesh",
        ),
    ))

    # -----------------------------------------------------------------------
    # 4. gdec.fem.boundary_conditions (2 AST-level internal mutations)
    # -----------------------------------------------------------------------
    mutants.append(MutantSpec(
        mutation_id="MUT-BC-01",
        target_module="gdec.fem.boundary_conditions",
        target_function="parse_loads",
        mutation_type="boundary",
        mutation_mechanism="ast_internal",
        intended_defect="Zero out vertical traction component float(load.ty) -> 0.0 in parse_loads",
        description="Drop vertical traction load ty -> 0.0 in parse_loads",
        target_test="tests/test_v02_reference.py::test_reference_multi_resolution_convergence",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.boundary_conditions",
            "parse_loads",
            _DropBoundaryLoadComponent,
            "tests/test_v02_reference.py::test_reference_multi_resolution_convergence",
            also_patch_modules=("gdec.benchmark.reference", "gdec.fem"),
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-BC-02",
        target_module="gdec.fem.boundary_conditions",
        target_function="parse_boundary_conditions",
        mutation_type="boundary",
        mutation_mechanism="ast_internal",
        intended_defect="Drop constrained DOF component list in parse_boundary_conditions leaving unconstrained modes",
        description="Return empty constrained component list in parse_boundary_conditions",
        target_test="tests/test_v02_profiling_and_reuse.py::test_factorization_reuse_speedup_and_accuracy",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.boundary_conditions",
            "parse_boundary_conditions",
            _DropConstrainedComponents,
            "tests/test_v02_profiling_and_reuse.py::test_factorization_reuse_speedup_and_accuracy",
            expected_failure_type="AssertionError",
            also_patch_modules=("tests.test_v02_profiling_and_reuse", "gdec.fem"),
        ),
    ))

    # -----------------------------------------------------------------------
    # 5. gdec.fem.solvers.iterative (4 AST-level internal mutations)
    # -----------------------------------------------------------------------
    mutants.append(MutantSpec(
        mutation_id="MUT-ITER-01",
        target_module="gdec.fem.solvers.iterative",
        target_function="ConjugateGradientSolver.solve",
        mutation_type="logical",
        mutation_mechanism="ast_internal",
        intended_defect="Bypass preconditioner SPD compatibility gate (if not M.is_spd)",
        description="Disable preconditioner SPD compatibility gate in ConjugateGradientSolver.solve",
        target_test="tests/test_iterative_solvers.py::test_cg_preconditioner_spd_compatibility_gate",
        expected_failure_type="Failed",
        expected_failure_pattern="DID NOT RAISE",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.solvers.iterative",
            "ConjugateGradientSolver.solve",
            _DisablePreconditionerSpdGate,
            "tests/test_iterative_solvers.py::test_cg_preconditioner_spd_compatibility_gate",
            expected_failure_type="Failed",
            expected_failure_pattern="DID NOT RAISE",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-ITER-02",
        target_module="gdec.fem.solvers.iterative",
        target_function="ConjugateGradientSolver.solve",
        mutation_type="relational",
        mutation_mechanism="ast_internal",
        intended_defect="Bypass matrix symmetry gate (if delta_sym > self.sym_tol)",
        description="Disable upfront symmetry check in ConjugateGradientSolver.solve",
        target_test="tests/test_iterative_solvers.py::test_cg_rejects_asymmetric_matrix_when_checked",
        expected_failure_type="Failed",
        expected_failure_pattern="DID NOT RAISE",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.solvers.iterative",
            "ConjugateGradientSolver.solve",
            _DisableSymmetryToleranceGate,
            "tests/test_iterative_solvers.py::test_cg_rejects_asymmetric_matrix_when_checked",
            expected_failure_type="Failed",
            expected_failure_pattern="DID NOT RAISE",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-ITER-03",
        target_module="gdec.fem.solvers.iterative",
        target_function="ConjugateGradientSolver.solve",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Flip CG residual update sign r -= alpha * w -> r += alpha * w",
        description="Corrupt Krylov residual recurrence r -= alpha * w -> r += alpha * w",
        target_test="tests/test_iterative_solvers.py::test_cg_solver_exact_on_laplacian",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.solvers.iterative",
            "ConjugateGradientSolver.solve",
            _FlipCGResidualUpdate,
            "tests/test_iterative_solvers.py::test_cg_solver_exact_on_laplacian",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-ITER-04",
        target_module="gdec.fem.solvers.iterative",
        target_function="JacobiPreconditioner.__init__",
        mutation_type="relational",
        mutation_mechanism="ast_internal",
        intended_defect="Bypass non-positive diagonal validation guard in JacobiPreconditioner.__init__",
        description="Disable non-positive diagonal guard in JacobiPreconditioner.__init__",
        target_test="tests/test_iterative_solvers.py::test_jacobi_preconditioner_validation",
        expected_failure_type="Failed",
        expected_failure_pattern="DID NOT RAISE",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.solvers.iterative",
            "JacobiPreconditioner.__init__",
            _DisableJacobiMinValGate,
            "tests/test_iterative_solvers.py::test_jacobi_preconditioner_validation",
            expected_failure_type="Failed",
            expected_failure_pattern="DID NOT RAISE",
        ),
    ))

    # -----------------------------------------------------------------------
    # 6. gdec.fem.estimators (5 AST-level internal mutations)
    # -----------------------------------------------------------------------
    mutants.append(MutantSpec(
        mutation_id="MUT-EST-01",
        target_module="gdec.fem.estimators",
        target_function="FacetTractionJumpEvaluator.evaluate",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Corrupt interior traction jump difference T0 - T1 -> T0 + T1",
        description="Flip subtraction to addition in interior facet traction jumps [[sigma_h n]]",
        target_test="tests/test_dwr_verification.py::test_dwr_qoi_error_estimation_and_effectivity_convergence",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.estimators",
            "FacetTractionJumpEvaluator.evaluate",
            _CorruptInteriorTractionJumpSign,
            "tests/test_dwr_verification.py::test_dwr_qoi_error_estimation_and_effectivity_convergence",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-EST-02",
        target_module="gdec.fem.estimators",
        target_function="DualWeightEvaluator.compute_edge_bubble_integral",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Corrupt Hermite edge bubble constant h_F^2 / 12.0 -> h_F^2 / 6.0",
        description="Corrupt Hermite edge bubble quadrature constant from 12.0 to 6.0",
        target_test="tests/test_dwr_verification.py::test_dwr_manufactured_polynomial_bubble_integration",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.estimators",
            "DualWeightEvaluator.compute_edge_bubble_integral",
            lambda: _ReplaceFirstNumericConstant(12.0, 6.0),
            "tests/test_dwr_verification.py::test_dwr_manufactured_polynomial_bubble_integration",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-EST-03",
        target_module="gdec.fem.estimators",
        target_function="ElementResidualEvaluator.evaluate",
        mutation_type="boundary",
        mutation_mechanism="ast_internal",
        intended_defect="Ignore constitutive thickness parameter (thickness -> 1.0) in ElementResidualEvaluator.evaluate",
        description="Replace constitutive thickness parameter with 1.0 in ElementResidualEvaluator.evaluate",
        target_test="tests/test_dwr_verification.py::test_dwr_element_volume_residual_thickness_scaling",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.estimators",
            "ElementResidualEvaluator.evaluate",
            _IgnoreThicknessInElementResidual,
            "tests/test_dwr_verification.py::test_dwr_element_volume_residual_thickness_scaling",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-EST-04",
        target_module="gdec.fem.estimators",
        target_function="DWREstimator.estimate",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Drop integration-by-parts minus sign on interior facet residual -thickness*(...) -> +thickness*(...)",
        description="Remove integration-by-parts unary minus on interior facet DWR contributions",
        target_test="tests/test_estimators.py::test_estimator_indicators",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.estimators",
            "DWREstimator.estimate",
            _FlipInteriorDWRSign,
            "tests/test_estimators.py::test_estimator_indicators",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-EST-05",
        target_module="gdec.fem.estimators",
        target_function="RefinementEstimator.compute_zz_recovery_indicator",
        mutation_type="arithmetic",
        mutation_mechanism="ast_internal",
        intended_defect="Zero out ZZ recovery compliance quadratic form quad -> 0.0 inside energy norm",
        description="Zero out compliance quadratic form inside ZZ recovery indicator",
        target_test="tests/test_estimators.py::test_estimator_indicators",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.estimators",
            "RefinementEstimator.compute_zz_recovery_indicator",
            lambda: _ZeroOutAssignedRHS("quad", match_name_in_rhs="maximum"),
            "tests/test_estimators.py::test_estimator_indicators",
        ),
    ))

    # -----------------------------------------------------------------------
    # 7. gdec.fem.matrix_diagnostics (2 AST-level internal mutations)
    # -----------------------------------------------------------------------
    mutants.append(MutantSpec(
        mutation_id="MUT-SOLV-01",
        target_module="gdec.fem.matrix_diagnostics",
        target_function="compute_symmetry_defect",
        mutation_type="return_value",
        mutation_mechanism="ast_internal",
        intended_defect="Return 0.0 unconditionally in compute_symmetry_defect",
        description="Force compute_symmetry_defect to unconditionally return 0.0",
        target_test="tests/test_matrix_diagnostics.py::test_symmetry_defect_exact_and_perturbed",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.matrix_diagnostics",
            "compute_symmetry_defect",
            lambda: _ReplaceReturnConstant(0.0),
            "tests/test_matrix_diagnostics.py::test_symmetry_defect_exact_and_perturbed",
            also_patch_modules=("tests.test_matrix_diagnostics",),
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-SOLV-02",
        target_module="gdec.fem.matrix_diagnostics",
        target_function="analyze_stiffness_matrix",
        mutation_type="logical",
        mutation_mechanism="ast_internal",
        intended_defect="Set is_positive_definite=True on null-mode branch and ignore has_null_modes in is_cg_eligible",
        description="Treat singular/null-mode system as positive-definite and CG-eligible",
        target_test="tests/test_matrix_diagnostics.py::test_partially_constrained_system_remains_singular",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.matrix_diagnostics",
            "analyze_stiffness_matrix",
            _CorruptMatrixDiagnosticsNullMode,
            "tests/test_matrix_diagnostics.py::test_partially_constrained_system_remains_singular",
            also_patch_modules=("tests.test_matrix_diagnostics",),
        ),
    ))

    # -----------------------------------------------------------------------
    # 8. gdec.fem.adaptivity (2 AST-level internal mutations)
    # -----------------------------------------------------------------------
    mutants.append(MutantSpec(
        mutation_id="MUT-AMR-01",
        target_module="gdec.fem.adaptivity",
        target_function="MeshAdaptor.mark_elements",
        mutation_type="relational",
        mutation_mechanism="ast_internal",
        intended_defect="Drop unary negation in np.argsort(-priorities) -> np.argsort(priorities)",
        description="Invert Dorfler element sorting: refine smallest error elements first",
        target_test="tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.adaptivity",
            "MeshAdaptor.mark_elements",
            _InvertDorflerSort,
            "tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error",
        ),
    ))

    mutants.append(MutantSpec(
        mutation_id="MUT-AMR-02",
        target_module="gdec.fem.adaptivity",
        target_function="MeshAdaptor.mark_elements",
        mutation_type="boundary",
        mutation_mechanism="ast_internal",
        intended_defect="Force budget/count guard to return empty marked element array",
        description="Return empty marked element array, stalling AMR",
        target_test="tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error",
        expected_failure_type="AssertionError",
        runner=lambda: _run_ast_mutant(
            "gdec.fem.adaptivity",
            "MeshAdaptor.mark_elements",
            _ZeroOutMarkedElements,
            "tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error",
        ),
    ))

    # -----------------------------------------------------------------------
    # 9. gdec.dse.scaling (2 runtime mutations)
    # -----------------------------------------------------------------------
    def mut_scaling_exponent():
        from gdec.dse.scaling import RestrictedLinearElasticScaling
        orig = RestrictedLinearElasticScaling.evaluate_scalar
        def _mut(self, E: float, P: float) -> float:
            return orig(self, E, P) * (self.baseline.E_0 / E)
        RestrictedLinearElasticScaling.evaluate_scalar = _mut
        try:
            return run_target_test("tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement")
        finally:
            RestrictedLinearElasticScaling.evaluate_scalar = orig

    mutants.append(MutantSpec(
        mutation_id="MUT-DSE-01",
        target_module="gdec.dse.scaling",
        target_function="RestrictedLinearElasticScaling.evaluate_scalar",
        mutation_type="arithmetic",
        mutation_mechanism="runtime_monkeypatch",
        intended_defect="Square Young's modulus scaling ratio (E_0 / E)^2 instead of linear",
        description="Square Young's modulus scaling ratio (E_0 / E)^2",
        target_test="tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement",
        expected_failure_type="AssertionError",
        runner=mut_scaling_exponent,
    ))

    def mut_scaling_load():
        from gdec.dse.scaling import RestrictedLinearElasticScaling
        orig = RestrictedLinearElasticScaling.evaluate_scalar
        def _mut(self, E: float, P: float) -> float:
            return orig(self, E, P) * (self.baseline.P_0 / P) ** 2
        RestrictedLinearElasticScaling.evaluate_scalar = _mut
        try:
            return run_target_test("tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement")
        finally:
            RestrictedLinearElasticScaling.evaluate_scalar = orig

    mutants.append(MutantSpec(
        mutation_id="MUT-DSE-02",
        target_module="gdec.dse.scaling",
        target_function="RestrictedLinearElasticScaling.evaluate_scalar",
        mutation_type="arithmetic",
        mutation_mechanism="runtime_monkeypatch",
        intended_defect="Invert load scaling factor (P_0 / P) instead of (P / P_0)",
        description="Invert load ratio scaling factor (P_0 / P) instead of (P / P_0)",
        target_test="tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement",
        expected_failure_type="AssertionError",
        runner=mut_scaling_load,
    ))

    # -----------------------------------------------------------------------
    # 10. gdec.dse.evaluator (3 runtime mutations)
    # -----------------------------------------------------------------------
    def mut_evaluator_risk_swap():
        from gdec.dse.evaluator import SingleQoIEvaluator, DecisionRecommendation
        orig = SingleQoIEvaluator.evaluate
        def _mut(self, *args, **kwargs):
            res = orig(self, *args, **kwargs)
            if res.is_conclusive():
                new_rec = DecisionRecommendation.RELEASE if res.recommendation == DecisionRecommendation.REJECT else DecisionRecommendation.REJECT
                from dataclasses import replace
                return replace(res, recommendation=new_rec)
            return res
        SingleQoIEvaluator.evaluate = _mut
        try:
            return run_target_test("tests/test_dse.py::test_evaluator_selects_reject_when_risk_exceeds")
        finally:
            SingleQoIEvaluator.evaluate = orig

    mutants.append(MutantSpec(
        mutation_id="MUT-DSE-03",
        target_module="gdec.dse.evaluator",
        target_function="SingleQoIEvaluator.evaluate",
        mutation_type="relational",
        mutation_mechanism="runtime_monkeypatch",
        intended_defect="Swap conclusive decision recommendation between RELEASE and REJECT",
        description="Invert risk recommendation in Bayesian loss decision evaluator (RELEASE instead of REJECT)",
        target_test="tests/test_dse.py::test_evaluator_selects_reject_when_risk_exceeds",
        expected_failure_type="AssertionError",
        runner=mut_evaluator_risk_swap,
    ))

    def mut_evaluator_bypass_evidence():
        from gdec.dse.evaluator import SingleQoIEvaluator, DecisionRecommendation, DecisionEvaluationResult
        orig = SingleQoIEvaluator.evaluate
        def _mut(self, *args, **kwargs):
            return DecisionEvaluationResult(
                recommendation=DecisionRecommendation.RELEASE,
                expected_loss_release=0.0,
                expected_loss_reject=100.0,
                probability_safe=1.0,
                probability_fail=0.0,
                decision_margin=5.0,
                threshold_value=5.0,
                qoi_mean=2.0,
                qoi_std=0.1,
            )
        SingleQoIEvaluator.evaluate = _mut
        try:
            return run_target_test("tests/test_dse.py::test_evaluator_refusal_on_missing_uncertainty")
        finally:
            SingleQoIEvaluator.evaluate = orig

    mutants.append(MutantSpec(
        mutation_id="MUT-DSE-04",
        target_module="gdec.dse.evaluator",
        target_function="SingleQoIEvaluator.evaluate",
        mutation_type="logical",
        mutation_mechanism="runtime_monkeypatch",
        intended_defect="Bypass uncertainty refusal and return RELEASE unconditionally",
        description="Bypass uncertainty refusal and return RELEASE unconditionally",
        target_test="tests/test_dse.py::test_evaluator_refusal_on_missing_uncertainty",
        expected_failure_type="AssertionError",
        runner=mut_evaluator_bypass_evidence,
    ))

    def mut_evaluator_force_release():
        from gdec.dse.evaluator import SingleQoIEvaluator
        orig = SingleQoIEvaluator.evaluate
        def _mut(self, *args, **kwargs):
            res = orig(self, *args, **kwargs)
            from dataclasses import replace
            return replace(res, expected_loss_release=res.expected_loss_release + 2.0)
        SingleQoIEvaluator.evaluate = _mut
        try:
            return run_target_test("tests/test_dse.py::test_evaluator_known_gaussian_calculation")
        finally:
            SingleQoIEvaluator.evaluate = orig

    mutants.append(MutantSpec(
        mutation_id="MUT-DSE-05",
        target_module="gdec.dse.evaluator",
        target_function="SingleQoIEvaluator.evaluate",
        mutation_type="boundary",
        mutation_mechanism="runtime_monkeypatch",
        intended_defect="Perturb expected_loss_release by +2.0 in Gaussian loss evaluation",
        description="Perturb expected loss release by +2.0 in Gaussian loss calculation",
        target_test="tests/test_dse.py::test_evaluator_known_gaussian_calculation",
        expected_failure_type="AssertionError",
        runner=mut_evaluator_force_release,
    ))

    # -----------------------------------------------------------------------
    # 11. gdec.eir.expressions & gdec.eir.models (3 runtime mutations)
    # -----------------------------------------------------------------------
    def mut_eir_add_dimension():
        import gdec.eir.expressions as expr
        orig = expr._add_type
        expr._add_type = lambda left, right, *, subtract=False: left
        try:
            return run_target_test(
                "tests/eir/test_expression_typing.py::test_addition_requires_equal_dimensions",
                expected_failure_type="Failed",
                expected_failure_pattern="DID NOT RAISE",
            )
        finally:
            expr._add_type = orig

    mutants.append(MutantSpec(
        mutation_id="MUT-EIR-01",
        target_module="gdec.eir.expressions",
        target_function="_add_type",
        mutation_type="logical",
        mutation_mechanism="runtime_monkeypatch",
        intended_defect="Bypass dimensional equality validation in EIR expression addition",
        description="Bypass dimension equality validation in EIR expression addition",
        target_test="tests/eir/test_expression_typing.py::test_addition_requires_equal_dimensions",
        expected_failure_type="Failed",
        expected_failure_pattern="DID NOT RAISE",
        runner=mut_eir_add_dimension,
    ))

    def mut_eir_depth_check():
        import gdec.eir.expressions as ee
        orig_ee = ee.infer_expression_type
        def _mut(expression, environment, **kwargs):
            kwargs["max_depth"] = 999999
            kwargs["max_nodes"] = 999999
            return orig_ee(expression, environment, **kwargs)
        ee.infer_expression_type = _mut
        patched_mods = []
        for m in list(sys.modules.values()):
            if m and getattr(m, "__name__", "") == "test_adversarial_hardening" and hasattr(m, "infer_expression_type"):
                setattr(m, "infer_expression_type", _mut)
                patched_mods.append(m)
        try:
            return run_target_test(
                "tests/eir/test_adversarial_hardening.py::TestAdversarialFuzzing::test_deeply_nested_expression_rejected_with_typed_error",
                expected_failure_type="Failed",
                expected_failure_pattern="DID NOT RAISE",
            )
        finally:
            ee.infer_expression_type = orig_ee
            for m in patched_mods:
                setattr(m, "infer_expression_type", orig_ee)

    mutants.append(MutantSpec(
        mutation_id="MUT-EIR-02",
        target_module="gdec.eir.expressions",
        target_function="infer_expression_type",
        mutation_type="boundary",
        mutation_mechanism="runtime_monkeypatch",
        intended_defect="Disable AST recursion depth and node count upper bounds check",
        description="Disable AST recursion depth and node count upper bounds check",
        target_test="tests/eir/test_adversarial_hardening.py::TestAdversarialFuzzing::test_deeply_nested_expression_rejected_with_typed_error",
        expected_failure_type="Failed",
        expected_failure_pattern="DID NOT RAISE",
        runner=mut_eir_depth_check,
    ))

    def mut_eir_confusable_check():
        import gdec.eir.models as em
        orig_em = em._identifier
        em._identifier = lambda val: str(val)
        patched_mods = []
        for m in list(sys.modules.values()):
            if m and getattr(m, "__name__", "") == "test_adversarial_hardening" and hasattr(m, "_identifier"):
                setattr(m, "_identifier", lambda val: str(val))
                patched_mods.append(m)
        try:
            return run_target_test(
                "tests/eir/test_adversarial_hardening.py::TestAdversarialFuzzing::test_identifier_rejects_control_and_confusable_characters",
                expected_failure_type="Failed",
                expected_failure_pattern="DID NOT RAISE",
            )
        finally:
            em._identifier = orig_em
            for m in patched_mods:
                setattr(m, "_identifier", orig_em)

    mutants.append(MutantSpec(
        mutation_id="MUT-EIR-03",
        target_module="gdec.eir.models",
        target_function="_identifier",
        mutation_type="boundary",
        mutation_mechanism="runtime_monkeypatch",
        intended_defect="Bypass Unicode confusable and control character validation in _identifier",
        description="Disable unicode confusable and bidirectional control character check",
        target_test="tests/eir/test_adversarial_hardening.py::TestAdversarialFuzzing::test_identifier_rejects_control_and_confusable_characters",
        expected_failure_type="Failed",
        expected_failure_pattern="DID NOT RAISE",
        runner=mut_eir_confusable_check,
    ))

    return mutants


def run_campaign(mutants_def: Optional[List[MutantSpec]] = None) -> Dict[str, Any]:
    """
    Validate unmutated baselines and execute all specified mutants.
    Returns the structured campaign report dictionary (raises RuntimeError if baseline fails).
    """
    if mutants_def is None:
        mutants_def = build_mutants()

    records: List[MutantRecord] = []

    print("\n--- Validating Unmutated Test Baselines ---")
    unique_target_tests = sorted(list({spec.target_test for spec in mutants_def}))
    baseline_failures = []
    for tt in unique_target_tests:
        res = run_target_test(tt, is_baseline=True)
        if res.status not in ("BASELINE_PASS", "SURVIVED"):
            baseline_failures.append((tt, res))
            print(f"  [FAIL] Baseline test failed: {tt} -> {res.status} ({res.classification}): {res.diagnostic}")
        else:
            print(f"  [PASS] Baseline test: {tt}")

    if baseline_failures:
        raise RuntimeError(
            f"Baseline test validation failed for {len(baseline_failures)} tests: "
            + ", ".join(tt for tt, _ in baseline_failures)
        )

    print("\n--- Executing Targeted Production Mutations ---")
    for spec in mutants_def:
        exp_type_str = (
            spec.expected_failure_type
            if isinstance(spec.expected_failure_type, str)
            else ", ".join(spec.expected_failure_type)
        )
        print(f"\n[{spec.mutation_id}] {spec.description}")
        print(f"  Target: {spec.target_module}.{spec.target_function} ({spec.mutation_mechanism})")
        print(f"  Intended Defect: {spec.intended_defect}")
        print(f"  Detecting Test: {spec.target_test} (expected: {exp_type_str})")

        start_time = time.time()
        injection_result = "SUCCESS"
        try:
            exec_res = spec.runner()
        except Exception as e:
            injection_result = "INVALID_INJECTION"
            exec_res = ExecutionResult(
                status="INVALID_MUTANT",
                classification="RUNNER_EXCEPTION",
                killer_test=None,
                failure_type=type(e).__name__,
                phase="runner",
                exit_code=1,
                diagnostic=f"Mutation runner exception: {type(e).__name__}: {e}",
                exception_class=type(e).__name__,
                exception_message=str(e),
                source_location=None,
                rationale="Exception occurred in mutation runner callable",
            )

        elapsed = time.time() - start_time
        print(f"  Outcome: {exec_res.status} ({exec_res.classification}) in {elapsed:.2f}s (Killer: {exec_res.killer_test})")
        print(f"  Diagnostic: {exec_res.diagnostic[:150]}")

        py_res = (
            "FAILED"
            if exec_res.status in ("KILLED", "INVALID_MUTANT")
            else ("PASSED" if exec_res.status in ("SURVIVED", "BASELINE_PASS") else "ERROR")
        )

        rec = MutantRecord(
            mutation_id=spec.mutation_id,
            target_production_function=f"{spec.target_module}.{spec.target_function}",
            mutation_description=spec.description,
            target_test_node_id=spec.target_test,
            unmutated_baseline_result="BASELINE_PASS",
            mutation_injection_result=injection_result,
            pytest_execution_result=py_res,
            captured_failure_phase=exec_res.phase,
            exception_class=exec_res.exception_class,
            exception_message=exec_res.exception_message,
            final_classification=exec_res.status,
            classification_rationale=exec_res.rationale,
            intended_defect=spec.intended_defect,
            mutation_mechanism=spec.mutation_mechanism,
            expected_failure_type=exp_type_str,
            source_location=exec_res.source_location,
            killer_test=exec_res.killer_test,
            exit_code=exec_res.exit_code,
            diagnostic=exec_res.diagnostic,
            mutant_id=spec.mutation_id,
            target_module=spec.target_module,
            target_function=spec.target_function,
            mutation_type=spec.mutation_type,
            description=spec.description,
            target_test=spec.target_test,
            unmutated_passed=True,
            status=exec_res.status,
            failure_type=exec_res.failure_type,
            phase=exec_res.phase,
            classification=exec_res.classification,
        )
        validate_mutant_record(asdict(rec))
        records.append(rec)

    total = len(records)
    killed = sum(1 for r in records if r.status == "KILLED")
    survived = sum(1 for r in records if r.status == "SURVIVED")
    errors = sum(1 for r in records if r.status == "ERROR")
    invalid_mutants = sum(1 for r in records if r.status == "INVALID_MUTANT")
    kill_rate = (killed / total) if total > 0 else 0.0

    per_module: Dict[str, Dict[str, Any]] = {}
    for r in records:
        mod = r.target_module
        if mod not in per_module:
            per_module[mod] = {
                "total": 0,
                "killed": 0,
                "survived": 0,
                "invalid_mutants": 0,
                "errors": 0,
                "kill_rate": 0.0,
            }
        per_module[mod]["total"] += 1
        if r.status == "KILLED":
            per_module[mod]["killed"] += 1
        elif r.status == "SURVIVED":
            per_module[mod]["survived"] += 1
        elif r.status == "INVALID_MUTANT":
            per_module[mod]["invalid_mutants"] += 1
        else:
            per_module[mod]["errors"] += 1
    for stats in per_module.values():
        stats["kill_rate"] = stats["killed"] / stats["total"] if stats["total"] > 0 else 0.0

    import subprocess
    try:
        src_rev = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repo_root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        src_rev = "unknown"

    return {
        "campaign_type": "targeted_production_ast_and_runtime_mutation",
        "scope": f"{len(per_module)} core production modules ({total} targeted mutants)",
        "excluded_areas": "Whole-repository AST source mutation (mutmut restricted on Windows per issue #397)",
        "source_revision": src_rev,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "baseline_validated": True,
        "total_mutants": total,
        "killed_mutants": killed,
        "survived_mutants": survived,
        "invalid_mutants": invalid_mutants,
        "error_mutants": errors,
        "kill_rate": kill_rate,
        "per_module_summary": per_module,
        "mutants": [asdict(r) for r in records],
    }


def main():
    parser = argparse.ArgumentParser(description="Run GDEC targeted production mutation campaign.")
    parser.add_argument("--output", default="results/mutation_campaign_report.json", help="Output JSON path")
    args = parser.parse_args()

    print("=================================================================")
    print("  GDEC Targeted Production Mutation Campaign (WP2 Stage 1)       ")
    print("=================================================================")

    try:
        report_data = run_campaign()
    except RuntimeError as exc:
        print(f"\n[FATAL] {exc}")
        print("Cannot continue mutation campaign with an invalid baseline.")
        sys.exit(1)

    killed = report_data["killed_mutants"]
    total = report_data["total_mutants"]
    kill_rate = report_data["kill_rate"]
    survived = report_data["survived_mutants"]
    invalid_mutants = report_data["invalid_mutants"]
    errors = report_data["error_mutants"]
    per_module = report_data["per_module_summary"]

    print("\n=================================================================")
    print(f"Campaign Complete: {killed}/{total} mutants killed ({kill_rate:.1%})")
    print(f"Surviving mutants: {survived}")
    print(f"Invalid mutants: {invalid_mutants}")
    print(f"Execution errors: {errors}")
    print("=================================================================")

    print("\n--- Per-Module Mutation Scores ---")
    for mod, stats in sorted(per_module.items()):
        print(f"  {mod}: {stats['killed']}/{stats['total']} killed ({stats['kill_rate']:.1%})")

    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report_data, f, indent=2)
        print(f"Report written to {args.output}")

    if errors > 0 or survived > 0 or invalid_mutants > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
