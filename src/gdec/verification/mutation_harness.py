"""
Targeted production mutation testing and resilience harness for GDEC.
Injects lethal mathematical and logical mutations directly into actual
production functions and verifies that the automated test suite kills 100% of mutants
under strict execution-outcome classification (KILLED, SURVIVED, INVALID_MUTANT, ERROR).
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
import copy
from dataclasses import dataclass
import importlib
import inspect
from pathlib import Path
import sys
from typing import Any, Callable, ContextManager, Dict, Iterator, List, Optional, Sequence, Tuple, Union
import pytest


VALID_EXECUTION_STATUSES = {
    "KILLED",
    "SURVIVED",
    "INVALID_MUTANT",
    "ERROR",
    "INVALID_BASELINE",
    "BASELINE_PASS",
}

INJECTION_ERROR_TYPES = frozenset({
    "AttributeError",
    "NameError",
    "TypeError",
    "UnboundLocalError",
    "ImportError",
})


@dataclass
class CapturedFailure:
    nodeid: str
    phase: str                  # "collection", "setup", "call", "teardown"
    exception_class: str        # e.g. "AssertionError", "Failed", "AttributeError", "RuntimeError"
    exception_message: str
    source_location: str
    diagnostic: str


@dataclass
class ExecutionResult:
    status: str              # KILLED, SURVIVED, ERROR, INVALID_MUTANT, INVALID_BASELINE, BASELINE_PASS
    classification: str      # KILLED, SURVIVED, SETUP_ERROR, TEARDOWN_ERROR, COLLECTION_ERROR, NO_TESTS_COLLECTED, INVALID_INJECTION, RUNNER_EXCEPTION, UNEXPECTED_EXCEPTION, UNEXPECTED_ASSERTION, BASELINE_PASS, BASELINE_ASSERTION_FAILURE, BASELINE_EXCEPTION, UNEXPECTED_EXIT
    killer_test: Optional[str]
    failure_type: Optional[str]
    phase: Optional[str]
    exit_code: int
    diagnostic: str
    exception_class: Optional[str] = None
    exception_message: Optional[str] = None
    source_location: Optional[str] = None
    rationale: str = ""


@dataclass(frozen=True)
class MutationResult:
    mutant_id: str
    target_function: str
    description: str
    target_test: str
    unmutated_passed: bool
    killed: bool
    killer_test: Optional[str]
    failure_diagnostic: str
    status: str = "SURVIVED"
    classification: str = "SURVIVED"
    phase: Optional[str] = None
    exception_class: Optional[str] = None
    exception_message: Optional[str] = None
    source_location: Optional[str] = None
    rationale: str = ""


class MutationExecutionCapture:
    """In-process pytest plugin capturing collection, setup, call, teardown outcomes and 1-indexed failure locations."""
    __test__ = False

    def __init__(self, target_nodeid: Optional[str] = None):
        self.target_nodeid = target_nodeid.replace("\\", "/") if target_nodeid else None
        self.collection_failed: bool = False
        self.collection_error: Optional[CapturedFailure] = None
        self.items_collected: int = 0
        self.collected_nodeids: List[str] = []
        self.setup_failures: List[CapturedFailure] = []
        self.call_failures: List[CapturedFailure] = []
        self.teardown_failures: List[CapturedFailure] = []
        self.passed_nodes: List[str] = []
        self.exit_code: Optional[int] = None

    def pytest_collectreport(self, report):
        if report.failed:
            self.collection_failed = True
            loc = ""
            msg = str(report.longrepr)
            if hasattr(report.longrepr, "reprcrash") and report.longrepr.reprcrash:
                loc = f"{report.longrepr.reprcrash.path}:{report.longrepr.reprcrash.lineno}"
                msg = str(report.longrepr.reprcrash.message)
            self.collection_error = CapturedFailure(
                nodeid=report.nodeid.replace("\\", "/"),
                phase="collection",
                exception_class="CollectionError",
                exception_message=msg,
                source_location=loc,
                diagnostic=f"{loc} - {msg}" if loc else msg,
            )

    def pytest_collection_modifyitems(self, session, config, items):
        self.items_collected = len(items)
        self.collected_nodeids = [item.nodeid.replace("\\", "/") for item in items]

    def pytest_runtest_makereport(self, item, call):
        norm_nodeid = item.nodeid.replace("\\", "/")
        if call.excinfo is not None:
            exc_class = call.excinfo.typename
            exc_msg = str(call.excinfo.value)
            loc = ""
            try:
                tb_entry = call.excinfo.traceback[-1]
                # pytest TracebackEntry.lineno is 0-indexed; convert to 1-indexed source line
                loc = f"{tb_entry.path}:{int(tb_entry.lineno) + 1}"
            except Exception:
                loc = ""
            diag = f"{loc} - {exc_class}: {exc_msg}" if loc else f"{exc_class}: {exc_msg}"

            failure = CapturedFailure(
                nodeid=norm_nodeid,
                phase=call.when,
                exception_class=exc_class,
                exception_message=exc_msg,
                source_location=loc,
                diagnostic=diag,
            )

            if call.when == "setup":
                self.setup_failures.append(failure)
            elif call.when == "call":
                self.call_failures.append(failure)
            elif call.when == "teardown":
                self.teardown_failures.append(failure)

    def pytest_runtest_logreport(self, report):
        norm_nodeid = report.nodeid.replace("\\", "/")
        if report.when == "call" and report.passed:
            self.passed_nodes.append(norm_nodeid)
        elif report.failed:
            target_list = None
            if report.when == "setup" and not self.setup_failures:
                target_list = self.setup_failures
            elif report.when == "call" and not self.call_failures:
                target_list = self.call_failures
            elif report.when == "teardown" and not self.teardown_failures:
                target_list = self.teardown_failures
            if target_list is not None:
                loc = ""
                msg = str(report.longrepr)
                if hasattr(report.longrepr, "reprcrash") and report.longrepr.reprcrash:
                    loc = f"{report.longrepr.reprcrash.path}:{report.longrepr.reprcrash.lineno}"
                    msg = str(report.longrepr.reprcrash.message)
                exc_class = "AssertionError" if "assert" in msg.lower() else "Failed"
                target_list.append(CapturedFailure(
                    nodeid=norm_nodeid,
                    phase=report.when,
                    exception_class=exc_class,
                    exception_message=msg,
                    source_location=loc,
                    diagnostic=f"{loc} - {exc_class}: {msg}" if loc else msg,
                ))

    def pytest_sessionfinish(self, session, exitstatus):
        self.exit_code = int(exitstatus)


def _normalize_expected_failure_types(
    expected_failure_type: Union[str, Sequence[str]],
) -> Tuple[str, ...]:
    if isinstance(expected_failure_type, str):
        return (expected_failure_type,)
    return tuple(expected_failure_type)


def run_target_test(
    test_target: str,
    is_baseline: bool = False,
    expected_failure_type: Union[str, Sequence[str]] = "AssertionError",
    expected_failure_pattern: Optional[str] = None,
) -> ExecutionResult:
    """
    Execute a pytest target and strictly classify the outcome as:
      KILLED, SURVIVED, INVALID_MUTANT, ERROR, INVALID_BASELINE, or BASELINE_PASS.
    """
    capture = MutationExecutionCapture(test_target)
    exit_code = pytest.main([test_target, "-q"], plugins=[capture])
    expected_types = _normalize_expected_failure_types(expected_failure_type)

    # 1. Collection errors
    if capture.collection_failed or capture.collection_error is not None:
        err = capture.collection_error
        diag = err.diagnostic if err else "Collection failed"
        loc = err.source_location if err else None
        msg = err.exception_message if err else "Collection error"
        return ExecutionResult(
            status="INVALID_BASELINE" if is_baseline else "ERROR",
            classification="COLLECTION_ERROR",
            killer_test=None,
            failure_type="CollectionError",
            phase="collection",
            exit_code=exit_code,
            diagnostic=f"Collection error: {diag}",
            exception_class="CollectionError",
            exception_message=msg,
            source_location=loc,
            rationale="Test collection failed before execution",
        )

    # 2. No tests collected or usage error
    if capture.items_collected == 0 or exit_code in (
        pytest.ExitCode.NO_TESTS_COLLECTED,
        pytest.ExitCode.USAGE_ERROR,
    ):
        return ExecutionResult(
            status="INVALID_BASELINE" if is_baseline else "ERROR",
            classification="NO_TESTS_COLLECTED",
            killer_test=None,
            failure_type="NoTestsCollected",
            phase="collection",
            exit_code=exit_code,
            diagnostic=f"No tests collected for target: {test_target} (exit code: {exit_code})",
            exception_class="NoTestsCollected",
            exception_message=f"No tests collected for target: {test_target}",
            source_location=None,
            rationale="Pytest collected zero matching tests for target",
        )

    # 3. Setup errors
    if capture.setup_failures:
        err = capture.setup_failures[0]
        return ExecutionResult(
            status="INVALID_BASELINE" if is_baseline else "ERROR",
            classification="SETUP_ERROR",
            killer_test=err.nodeid,
            failure_type="SetupError",
            phase="setup",
            exit_code=exit_code,
            diagnostic=f"Setup failure in {err.nodeid}: {err.diagnostic}",
            exception_class=err.exception_class,
            exception_message=err.exception_message,
            source_location=err.source_location,
            rationale=f"Fixture or harness setup failure: {err.exception_class}",
        )

    # 4. Teardown errors
    if capture.teardown_failures:
        err = capture.teardown_failures[0]
        return ExecutionResult(
            status="INVALID_BASELINE" if is_baseline else "ERROR",
            classification="TEARDOWN_ERROR",
            killer_test=err.nodeid,
            failure_type="TeardownError",
            phase="teardown",
            exit_code=exit_code,
            diagnostic=f"Teardown failure in {err.nodeid}: {err.diagnostic}",
            exception_class=err.exception_class,
            exception_message=err.exception_message,
            source_location=err.source_location,
            rationale=f"Fixture or harness teardown failure: {err.exception_class}",
        )

    # 5. Call phase failures
    if capture.call_failures:
        err = capture.call_failures[0]
        exc_type = err.exception_class

        if is_baseline:
            cls = "BASELINE_ASSERTION_FAILURE" if exc_type == "AssertionError" else "BASELINE_EXCEPTION"
            return ExecutionResult(
                status="INVALID_BASELINE",
                classification=cls,
                killer_test=err.nodeid,
                failure_type=exc_type,
                phase="call",
                exit_code=exit_code,
                diagnostic=err.diagnostic,
                exception_class=exc_type,
                exception_message=err.exception_message,
                source_location=err.source_location,
                rationale=f"Unmutated baseline test failed in call phase with {exc_type}",
            )

        # Injection errors are NEVER counted as kills
        if exc_type in INJECTION_ERROR_TYPES:
            return ExecutionResult(
                status="INVALID_MUTANT",
                classification="INVALID_INJECTION",
                killer_test=err.nodeid,
                failure_type=exc_type,
                phase="call",
                exit_code=exit_code,
                diagnostic=f"Invalid mutant injection ({exc_type}): {err.diagnostic}",
                exception_class=exc_type,
                exception_message=err.exception_message,
                source_location=err.source_location,
                rationale=f"Mutant injection caused {exc_type} rather than behavioral failure",
            )

        is_expected_type = exc_type in expected_types
        pattern_matches = True
        if expected_failure_pattern:
            pattern_lower = expected_failure_pattern.lower()
            pattern_matches = (
                pattern_lower in err.diagnostic.lower()
                or pattern_lower in err.exception_message.lower()
            )

        if is_expected_type and pattern_matches:
            return ExecutionResult(
                status="KILLED",
                classification="KILLED",
                killer_test=err.nodeid,
                failure_type=exc_type,
                phase="call",
                exit_code=exit_code,
                diagnostic=err.diagnostic,
                exception_class=exc_type,
                exception_message=err.exception_message,
                source_location=err.source_location,
                rationale=f"Designated behavioral assertion ({exc_type}) triggered in call phase as expected",
            )
        if is_expected_type and not pattern_matches:
            return ExecutionResult(
                status="ERROR",
                classification="UNEXPECTED_ASSERTION",
                killer_test=err.nodeid,
                failure_type=exc_type,
                phase="call",
                exit_code=exit_code,
                diagnostic=f"Assertion failed but pattern '{expected_failure_pattern}' was not matched: {err.diagnostic}",
                exception_class=exc_type,
                exception_message=err.exception_message,
                source_location=err.source_location,
                rationale="Assertion failure occurred but did not match expected behavioral failure pattern",
            )
        expected_str = ", ".join(expected_types)
        return ExecutionResult(
            status="ERROR",
            classification="UNEXPECTED_EXCEPTION",
            killer_test=err.nodeid,
            failure_type=exc_type,
            phase="call",
            exit_code=exit_code,
            diagnostic=f"Unexpected exception during test execution ({exc_type}): {err.diagnostic}",
            exception_class=exc_type,
            exception_message=err.exception_message,
            source_location=err.source_location,
            rationale=f"Test crashed with unexpected {exc_type} (expected {expected_str})",
        )

    # 6. Test passed
    if exit_code == 0 and len(capture.passed_nodes) > 0:
        if is_baseline:
            return ExecutionResult(
                status="BASELINE_PASS",
                classification="BASELINE_PASS",
                killer_test=None,
                failure_type=None,
                phase="call",
                exit_code=exit_code,
                diagnostic="Unmutated baseline test passed successfully",
                exception_class=None,
                exception_message=None,
                source_location=None,
                rationale="Baseline test passed cleanly without mutations",
            )
        return ExecutionResult(
            status="SURVIVED",
            classification="SURVIVED",
            killer_test=None,
            failure_type=None,
            phase="call",
            exit_code=exit_code,
            diagnostic="Test passed despite mutation (mutant survived)",
            exception_class=None,
            exception_message=None,
            source_location=None,
            rationale="Mutant produced no detectable behavioral failure; test passed",
        )

    # 7. Fallback unexpected exit
    return ExecutionResult(
        status="INVALID_BASELINE" if is_baseline else "ERROR",
        classification="UNEXPECTED_EXIT",
        killer_test=None,
        failure_type="UnexpectedExit",
        phase="unknown",
        exit_code=exit_code,
        diagnostic=f"Pytest exited with code {exit_code} without test report",
        exception_class="UnexpectedExit",
        exception_message=f"Pytest exited with code {exit_code}",
        source_location=None,
        rationale=f"Pytest exited with unexpected code {exit_code}",
    )


class AstMutator(ast.NodeTransformer):
    """Base AST transformer tracking applied mutation count."""

    def __init__(self) -> None:
        self.mutations_applied: int = 0


def _find_target_func_node(tree: ast.Module, qualname: str) -> Tuple[ast.FunctionDef, Optional[str], str]:
    parts = qualname.split(".")
    if len(parts) == 1:
        func_name = parts[0]
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == func_name:
                return node, None, func_name
        raise RuntimeError(f"Function '{qualname}' not found at module level")
    if len(parts) == 2:
        class_name, method_name = parts
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == class_name:
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == method_name:
                        return item, class_name, method_name
        raise RuntimeError(f"Method '{qualname}' not found")
    raise RuntimeError(f"Unsupported qualname depth for AST mutation: '{qualname}'")


def _has_future_annotations(tree: ast.Module) -> bool:
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            if any(alias.name == "annotations" for alias in node.names):
                return True
    return False


@contextmanager
def mutate_function_ast(
    module_name: str,
    qualname: str,
    transform: Union[AstMutator, Callable[[ast.FunctionDef], int]],
    also_patch_modules: Sequence[str] = (),
) -> Iterator[None]:
    """
    Temporarily replace a production function or method in-process with an
    AST-transformed variant compiled directly against the production module's globals.
    Raises RuntimeError if the transformer fails to match/mutate at least one AST node.
    """
    mod = importlib.import_module(module_name)
    filepath = inspect.getsourcefile(mod)
    if not filepath:
        raise RuntimeError(f"Cannot locate source file for module '{module_name}'")
    source = Path(filepath).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=filepath)

    orig_node, class_name, func_name = _find_target_func_node(tree, qualname)
    mutated_node = copy.deepcopy(orig_node)

    if isinstance(transform, AstMutator):
        mutated_node = transform.visit(mutated_node)
        count = transform.mutations_applied
    else:
        count = transform(mutated_node)

    if count < 1:
        raise RuntimeError(f"AST mutation for {module_name}.{qualname} matched 0 target nodes")

    # Strip class-level descriptors before standalone compilation; re-wrap on binding
    mutated_node.decorator_list = []
    body: List[ast.stmt] = []
    if _has_future_annotations(tree):
        body.append(ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations", asname=None)], level=0))
    body.append(mutated_node)

    mod_ast = ast.Module(body=body, type_ignores=[])
    ast.fix_missing_locations(mod_ast)
    code = compile(mod_ast, filename=filepath, mode="exec")

    local_ns: Dict[str, Any] = {}
    exec(code, mod.__dict__, local_ns)
    mutated_fn = local_ns[func_name]

    if class_name is not None:
        owner = getattr(mod, class_name)
        orig_descriptor = owner.__dict__[func_name]
        if isinstance(orig_descriptor, staticmethod):
            wrapped: Any = staticmethod(mutated_fn)
        elif isinstance(orig_descriptor, classmethod):
            wrapped = classmethod(mutated_fn)
        elif isinstance(orig_descriptor, property):
            wrapped = property(mutated_fn, orig_descriptor.fset, orig_descriptor.fdel, orig_descriptor.__doc__)
        else:
            wrapped = mutated_fn
        setattr(owner, func_name, wrapped)
        try:
            yield
        finally:
            setattr(owner, func_name, orig_descriptor)
    else:
        orig_fn = getattr(mod, func_name)
        setattr(mod, func_name, mutated_fn)
        patched_aliases: List[Tuple[Any, str, Any]] = []
        for other_name in also_patch_modules:
            other_mod = sys.modules.get(other_name)
            if other_mod is None:
                try:
                    other_mod = importlib.import_module(other_name)
                except Exception:
                    continue
            if hasattr(other_mod, func_name) and getattr(other_mod, func_name) is orig_fn:
                setattr(other_mod, func_name, mutated_fn)
                patched_aliases.append((other_mod, func_name, orig_fn))
        try:
            yield
        finally:
            setattr(mod, func_name, orig_fn)
            for other_mod, attr, orig_val in patched_aliases:
                setattr(other_mod, attr, orig_val)


def evaluate_mutation_case(
    mutant_id: str,
    target_function: str,
    description: str,
    target_test: str,
    injector_cm_factory: Callable[[], ContextManager[Any]],
    expected_failure_type: Union[str, Sequence[str]] = "AssertionError",
    expected_failure_pattern: Optional[str] = None,
    validate_baseline: bool = True,
) -> MutationResult:
    """
    Execute a single mutation trial with strict classification.
    Never counts invalid injection, setup, teardown, collection, or baseline errors as kills.
    """
    if validate_baseline:
        baseline_res = run_target_test(target_test, is_baseline=True)
        unmutated_pass = baseline_res.status == "BASELINE_PASS"
        if not unmutated_pass:
            return MutationResult(
                mutant_id=mutant_id,
                target_function=target_function,
                description=description,
                target_test=target_test,
                unmutated_passed=False,
                killed=False,
                killer_test=None,
                failure_diagnostic=baseline_res.diagnostic[:300],
                status="INVALID_BASELINE",
                classification=baseline_res.classification,
                phase=baseline_res.phase,
                exception_class=baseline_res.exception_class,
                exception_message=baseline_res.exception_message,
                source_location=baseline_res.source_location,
                rationale=baseline_res.rationale,
            )
    else:
        unmutated_pass = True

    try:
        with injector_cm_factory():
            exec_res = run_target_test(
                target_test,
                is_baseline=False,
                expected_failure_type=expected_failure_type,
                expected_failure_pattern=expected_failure_pattern,
            )
    except Exception as exc:
        exec_res = ExecutionResult(
            status="INVALID_MUTANT",
            classification="INVALID_INJECTION",
            killer_test=None,
            failure_type=type(exc).__name__,
            phase="injection",
            exit_code=1,
            diagnostic=f"Invalid mutant injection ({type(exc).__name__}): {exc}",
            exception_class=type(exc).__name__,
            exception_message=str(exc),
            source_location=None,
            rationale=f"Mutant injection raised {type(exc).__name__} outside test call",
        )

    killed = exec_res.status == "KILLED"
    return MutationResult(
        mutant_id=mutant_id,
        target_function=target_function,
        description=description,
        target_test=target_test,
        unmutated_passed=unmutated_pass,
        killed=killed,
        killer_test=exec_res.killer_test,
        failure_diagnostic=exec_res.diagnostic[:300] if exec_res.diagnostic else "",
        status=exec_res.status,
        classification=exec_res.classification,
        phase=exec_res.phase,
        exception_class=exec_res.exception_class,
        exception_message=exec_res.exception_message,
        source_location=exec_res.source_location,
        rationale=exec_res.rationale,
    )


def _run_single_test(
    test_target: str,
    expected_failure_type: Union[str, Sequence[str]] = "AssertionError",
    expected_failure_pattern: Optional[str] = None,
) -> tuple[bool, Optional[str], str]:
    """Backwards-compatible helper returning (passed, killer_nodeid, diagnostic) using strict classification."""
    res = run_target_test(
        test_target,
        is_baseline=False,
        expected_failure_type=expected_failure_type,
        expected_failure_pattern=expected_failure_pattern,
    )
    passed = res.status in ("SURVIVED", "BASELINE_PASS")
    return passed, res.killer_test, res.diagnostic


def run_mutation_trial_1_stiffness_constitutive() -> MutationResult:
    """Mutant 1: Double elastic modulus in ConstitutiveTensor.from_properties."""
    from gdec.fem.elasticity import ConstitutiveTensor

    @contextmanager
    def _inject():
        orig_descriptor = ConstitutiveTensor.__dict__["from_properties"]
        orig = ConstitutiveTensor.from_properties
        def mutated_from_properties(E, nu, assumption="plane_stress", thickness=1.0):
            return orig(2.0 * E, nu, assumption=assumption, thickness=thickness)
        ConstitutiveTensor.from_properties = staticmethod(mutated_from_properties)
        try:
            yield
        finally:
            ConstitutiveTensor.from_properties = orig_descriptor

    return evaluate_mutation_case(
        mutant_id="MUTANT-1-STIFFNESS-CONSTITUTIVE",
        target_function="gdec.fem.elasticity.ConstitutiveTensor.from_properties",
        description="Double elastic modulus E -> 2*E in constitutive tensor",
        target_test="tests/test_fem_mathematical_verification.py::test_cantilever_beam_timoshenko_analytical_comparison",
        injector_cm_factory=_inject,
        expected_failure_type="AssertionError",
    )


def run_mutation_trial_2_symmetry_defect() -> MutationResult:
    """Mutant 2: Bypass symmetry defect check by returning 0.0 unconditionally in production module."""
    import gdec.fem.matrix_diagnostics as pmd
    import tests.test_matrix_diagnostics as tmd
    from unittest.mock import patch

    @contextmanager
    def _inject():
        orig_func = pmd.compute_symmetry_defect
        pmd.compute_symmetry_defect = lambda matrix: 0.0
        try:
            with patch.object(tmd, "compute_symmetry_defect", return_value=0.0):
                yield
        finally:
            pmd.compute_symmetry_defect = orig_func

    return evaluate_mutation_case(
        mutant_id="MUTANT-2-SYMMETRY-DEFECT",
        target_function="gdec.fem.matrix_diagnostics.compute_symmetry_defect",
        description="Bypass matrix symmetry defect check to return 0.0 unconditionally in production module",
        target_test="tests/test_matrix_diagnostics.py::test_symmetry_defect_exact_and_perturbed",
        injector_cm_factory=_inject,
        expected_failure_type="AssertionError",
    )


def run_mutation_trial_3_analytical_scaling() -> MutationResult:
    """Mutant 3: Mutate scaling power law in RestrictedLinearElasticScaling.evaluate_scalar."""
    from gdec.dse.scaling import RestrictedLinearElasticScaling

    @contextmanager
    def _inject():
        orig = RestrictedLinearElasticScaling.evaluate_scalar
        def mutated_eval(self, E: float, P: float) -> float:
            val = orig(self, E, P)
            return val * (self.baseline.E_0 / E)
        RestrictedLinearElasticScaling.evaluate_scalar = mutated_eval
        try:
            yield
        finally:
            RestrictedLinearElasticScaling.evaluate_scalar = orig

    return evaluate_mutation_case(
        mutant_id="MUTANT-3-ANALYTICAL-SCALING",
        target_function="gdec.dse.scaling.RestrictedLinearElasticScaling.evaluate_scalar",
        description="Square the modulus scaling power law (E_0 / E)^2 instead of linear",
        target_test="tests/test_independent_fem_validation.py::test_independent_fem_scaling_agreement",
        injector_cm_factory=_inject,
        expected_failure_type="AssertionError",
    )


def run_mutation_trial_4_amr_marking() -> MutationResult:
    """Mutant 4: Bypass adaptive refinement by marking 0 elements."""
    from gdec.fem.adaptivity import MeshAdaptor
    import numpy as np

    @contextmanager
    def _inject():
        orig = MeshAdaptor.mark_elements
        MeshAdaptor.mark_elements = staticmethod(lambda *args, **kwargs: np.array([], dtype=int))
        try:
            yield
        finally:
            MeshAdaptor.mark_elements = orig

    return evaluate_mutation_case(
        mutant_id="MUTANT-4-AMR-MARKING",
        target_function="gdec.fem.adaptivity.MeshAdaptor.mark_elements",
        description="Return 0 marked elements, completely bypassing AMR",
        target_test="tests/test_dwr_verification.py::test_dwr_adaptive_refinement_reduces_qoi_error",
        injector_cm_factory=_inject,
        expected_failure_type="AssertionError",
    )


def run_mutation_trial_5_eir_type_dimension() -> MutationResult:
    """Mutant 5: Bypass dimension equality check in EIR addition."""
    import gdec.eir.expressions as expr

    @contextmanager
    def _inject():
        orig = expr._add_type
        def mutated_add(left, right, *, subtract=False):
            return left
        expr._add_type = mutated_add
        try:
            yield
        finally:
            expr._add_type = orig

    return evaluate_mutation_case(
        mutant_id="MUTANT-5-EIR-TYPE-DIMENSION",
        target_function="gdec.eir.expressions._add_type",
        description="Bypass dimension equality validation in EIR expression typing",
        target_test="tests/eir/test_expression_typing.py::test_addition_requires_equal_dimensions",
        injector_cm_factory=_inject,
        expected_failure_type="Failed",
        expected_failure_pattern="DID NOT RAISE",
    )


def run_mutation_trial_6_dse_decision_logic() -> MutationResult:
    """Mutant 6: Invert decision recommendation RELEASE -> REJECT in SingleQoIEvaluator."""
    from gdec.dse.evaluator import SingleQoIEvaluator, DecisionRecommendation
    from dataclasses import replace

    @contextmanager
    def _inject():
        orig = SingleQoIEvaluator.evaluate
        def mutated_eval(self, *args, **kwargs):
            res = orig(self, *args, **kwargs)
            if res.recommendation == DecisionRecommendation.RELEASE:
                res = replace(res, recommendation=DecisionRecommendation.REJECT)
            return res
        SingleQoIEvaluator.evaluate = mutated_eval
        try:
            yield
        finally:
            SingleQoIEvaluator.evaluate = orig

    return evaluate_mutation_case(
        mutant_id="MUTANT-6-DSE-DECISION-LOGIC",
        target_function="gdec.dse.evaluator.SingleQoIEvaluator.evaluate",
        description="Invert recommendation: flip RELEASE to REJECT in decision engine",
        target_test="tests/test_dse.py::test_evaluator_known_gaussian_calculation",
        injector_cm_factory=_inject,
        expected_failure_type="AssertionError",
    )


def execute_mutation_suite() -> List[MutationResult]:
    """Execute full production mutation resilience suite."""
    return [
        run_mutation_trial_1_stiffness_constitutive(),
        run_mutation_trial_2_symmetry_defect(),
        run_mutation_trial_3_analytical_scaling(),
        run_mutation_trial_4_amr_marking(),
        run_mutation_trial_5_eir_type_dimension(),
        run_mutation_trial_6_dse_decision_logic(),
    ]
