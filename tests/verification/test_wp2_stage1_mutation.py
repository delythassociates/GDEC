"""
Stage 1 Track C Mutation Verification Suite for GDEC.

1. Verifies strict classification semantics in gdec.verification.mutation_harness
   (KILLED, SURVIVED, INVALID_MUTANT, ERROR, INVALID_BASELINE), 1-indexed failure
   locations, and per-mutant expected_failure_type handling.
2. Verifies plane-strain constitutive Lamé relations and PostProcessor.process().
3. Executes the expanded AST + runtime production mutation campaign across all 8
   FEM modules (including mesh, postprocess, boundary_conditions, solvers/iterative,
   elasticity, estimators, matrix_diagnostics, adaptivity) plus DSE and EIR.
"""
from __future__ import annotations

from contextlib import contextmanager
import os
import sys
import numpy as np
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from gdec.fem.elasticity import ConstitutiveTensor, LinearElasticitySolver
from gdec.fem.mesh import GDECMesh
from gdec.fem.postprocess import PostProcessor
from gdec.verification.mutation_harness import (
    AstMutator,
    evaluate_mutation_case,
    mutate_function_ast,
    run_target_test,
)
from scripts.run_mutation_campaign import (
    build_mutants,
    run_campaign,
    validate_mutant_record,
)


def test_plane_strain_constitutive_and_postprocess_contract():
    """Verify exact plane-strain Lamé constitutive parameters and PostProcessor.process()."""
    E = 200e9
    nu = 0.3
    thickness = 0.05
    c = ConstitutiveTensor.from_properties(
        E=E, nu=nu, assumption="plane_strain", thickness=thickness
    )

    lam_expected = (E * nu) / ((1.0 + nu) * (1.0 - 2.0 * nu))
    mu_expected = E / (2.0 * (1.0 + nu))
    assert np.isclose(c.c11, lam_expected + 2.0 * mu_expected, rtol=1e-12)
    assert np.isclose(c.c12, lam_expected, rtol=1e-12)
    assert np.isclose(c.c33, mu_expected, rtol=1e-12)

    # Solve a uniform uniaxial strain patch under plane strain and verify PostProcessor.process()
    mesh = GDECMesh.create_cantilever_mesh(width=1.0, height=1.0, nx=3, ny=3)
    solver = LinearElasticitySolver(c)
    basis = solver.create_basis(mesh)
    eps0 = 1e-3
    p = mesh.mesh.p
    u_exact = np.zeros(basis.N)
    u_exact[0::2] = eps0 * p[0]

    sol = solver.solve(mesh, loads=[], fixed_boundaries=[("left", ["x", "y"])], solve_adjoint=False)
    sol.u = u_exact
    sol.basis = basis
    res = PostProcessor(c).process(mesh, sol)

    sig_xx_exp = c.c11 * eps0
    sig_yy_exp = c.c12 * eps0
    sig_zz_exp = nu * (sig_xx_exp + sig_yy_exp)
    vm_exp = np.sqrt(
        0.5 * ((sig_xx_exp - sig_yy_exp) ** 2 + (sig_yy_exp - sig_zz_exp) ** 2 + (sig_zz_exp - sig_xx_exp) ** 2)
    )
    assert np.allclose(res.sigma_xx, sig_xx_exp, rtol=1e-10)
    assert np.allclose(res.sigma_yy, sig_yy_exp, rtol=1e-10)
    assert np.allclose(res.von_mises, vm_exp, rtol=1e-10)


class TestMutationHarnessOutcomeClassification:
    """Verify mutation_harness.py strictly separates KILLED, SURVIVED, INVALID_MUTANT, and ERROR."""

    def test_harness_killed_and_1_indexed_line_number(self, tmp_path):
        test_file = tmp_path / "test_killed_line.py"
        test_file.write_text(
            "def test_check():\n"
            "    assert 1 == 2\n",
            encoding="utf-8",
        )
        res = evaluate_mutation_case(
            mutant_id="SYN-KILLED-01",
            target_function="synthetic.fn",
            description="Synthetic behavioral assertion failure",
            target_test=str(test_file),
            injector_cm_factory=contextmanager(lambda: (yield)),
            expected_failure_type="AssertionError",
            validate_baseline=False,
        )
        assert res.status == "KILLED"
        assert res.classification == "KILLED"
        assert res.killed is True
        assert res.phase == "call"
        assert res.exception_class == "AssertionError"
        assert res.source_location is not None and res.source_location.endswith(":2")

    def test_harness_supports_custom_expected_failure_type(self, tmp_path):
        test_file = tmp_path / "test_value_err.py"
        test_file.write_text(
            "def test_raises_value_error():\n"
            "    raise ValueError('singular stiffness matrix')\n",
            encoding="utf-8",
        )
        res = run_target_test(
            str(test_file),
            expected_failure_type=("RuntimeError", "ValueError"),
            expected_failure_pattern="singular",
        )
        assert res.status == "KILLED"
        assert res.classification == "KILLED"
        assert res.exception_class == "ValueError"

    def test_harness_survived_is_not_killed(self, tmp_path):
        test_file = tmp_path / "test_survived.py"
        test_file.write_text("def test_ok():\n    assert 2 + 2 == 4\n", encoding="utf-8")
        res = evaluate_mutation_case(
            mutant_id="SYN-SURV-01",
            target_function="synthetic.fn",
            description="Surviving mutation",
            target_test=str(test_file),
            injector_cm_factory=contextmanager(lambda: (yield)),
            validate_baseline=True,
        )
        assert res.unmutated_passed is True
        assert res.status == "SURVIVED"
        assert res.classification == "SURVIVED"
        assert res.killed is False

    @pytest.mark.parametrize("exc_name", ["AttributeError", "NameError", "TypeError"])
    def test_harness_injection_errors_classified_as_invalid_mutant_never_killed(self, tmp_path, exc_name):
        test_file = tmp_path / f"test_{exc_name.lower()}.py"
        test_file.write_text(
            f"def test_bad_injection():\n    raise {exc_name}('bad monkeypatch')\n",
            encoding="utf-8",
        )
        res = evaluate_mutation_case(
            mutant_id=f"SYN-INV-{exc_name}",
            target_function="synthetic.fn",
            description="Broken mutant injection",
            target_test=str(test_file),
            injector_cm_factory=contextmanager(lambda: (yield)),
            validate_baseline=False,
        )
        assert res.status == "INVALID_MUTANT"
        assert res.classification == "INVALID_INJECTION"
        assert res.killed is False
        assert res.exception_class == exc_name

    def test_harness_unmatched_ast_mutator_classified_as_invalid_mutant(self, tmp_path):
        test_file = tmp_path / "test_noop.py"
        test_file.write_text("def test_ok():\n    assert True\n", encoding="utf-8")

        class _NeverMatches(AstMutator):
            pass

        res = evaluate_mutation_case(
            mutant_id="SYN-AST-00",
            target_function="gdec.fem.mesh.GDECMesh.element_areas",
            description="Unmatched AST transform",
            target_test=str(test_file),
            injector_cm_factory=lambda: mutate_function_ast(
                "gdec.fem.mesh", "GDECMesh.element_areas", _NeverMatches()
            ),
            validate_baseline=True,
        )
        assert res.status == "INVALID_MUTANT"
        assert res.classification == "INVALID_INJECTION"
        assert res.killed is False

    def test_harness_collection_setup_teardown_and_unexpected_errors_never_killed(self, tmp_path):
        # 1. Collection error
        col_file = tmp_path / "test_bad_syntax.py"
        col_file.write_text("def broken(:\n    pass\n", encoding="utf-8")
        res_col = evaluate_mutation_case(
            mutant_id="SYN-ERR-COL",
            target_function="synthetic.fn",
            description="Collection failure",
            target_test=str(col_file),
            injector_cm_factory=contextmanager(lambda: (yield)),
            validate_baseline=False,
        )
        assert res_col.status == "ERROR"
        assert res_col.classification == "COLLECTION_ERROR"
        assert res_col.killed is False

        # 2. Setup error
        setup_file = tmp_path / "test_bad_setup.py"
        setup_file.write_text(
            "import pytest\n"
            "@pytest.fixture\n"
            "def fx():\n"
            "    raise RuntimeError('setup boom')\n"
            "def test_s(fx):\n"
            "    assert True\n",
            encoding="utf-8",
        )
        res_setup = evaluate_mutation_case(
            mutant_id="SYN-ERR-SETUP",
            target_function="synthetic.fn",
            description="Setup failure",
            target_test=str(setup_file),
            injector_cm_factory=contextmanager(lambda: (yield)),
            validate_baseline=False,
        )
        assert res_setup.status == "ERROR"
        assert res_setup.classification == "SETUP_ERROR"
        assert res_setup.killed is False

        # 3. Teardown error
        td_file = tmp_path / "test_bad_teardown.py"
        td_file.write_text(
            "import pytest\n"
            "@pytest.fixture\n"
            "def fx():\n"
            "    yield 1\n"
            "    raise RuntimeError('teardown boom')\n"
            "def test_t(fx):\n"
            "    assert fx == 1\n",
            encoding="utf-8",
        )
        res_td = evaluate_mutation_case(
            mutant_id="SYN-ERR-TD",
            target_function="synthetic.fn",
            description="Teardown failure",
            target_test=str(td_file),
            injector_cm_factory=contextmanager(lambda: (yield)),
            validate_baseline=False,
        )
        assert res_td.status == "ERROR"
        assert res_td.classification == "TEARDOWN_ERROR"
        assert res_td.killed is False

        # 4. Unexpected exception when AssertionError expected
        unexp_file = tmp_path / "test_unexpected_exc.py"
        unexp_file.write_text(
            "def test_crash():\n    raise ZeroDivisionError('unexpected')\n",
            encoding="utf-8",
        )
        res_unexp = evaluate_mutation_case(
            mutant_id="SYN-ERR-EXC",
            target_function="synthetic.fn",
            description="Unexpected exception",
            target_test=str(unexp_file),
            injector_cm_factory=contextmanager(lambda: (yield)),
            expected_failure_type="AssertionError",
            validate_baseline=False,
        )
        assert res_unexp.status == "ERROR"
        assert res_unexp.classification == "UNEXPECTED_EXCEPTION"
        assert res_unexp.killed is False

    def test_harness_failed_baseline_does_not_count_as_killed(self, tmp_path):
        bad_base = tmp_path / "test_bad_baseline.py"
        bad_base.write_text("def test_fail():\n    assert 1 == 2\n", encoding="utf-8")
        res = evaluate_mutation_case(
            mutant_id="SYN-BASE-01",
            target_function="synthetic.fn",
            description="Failed baseline must block kill",
            target_test=str(bad_base),
            injector_cm_factory=contextmanager(lambda: (yield)),
            validate_baseline=True,
        )
        assert res.unmutated_passed is False
        assert res.status == "INVALID_BASELINE"
        assert res.killed is False


class TestExpandedProductionMutationCampaign:
    """Runs the expanded production mutation campaign and verifies coverage & 100% kill rate."""

    def test_campaign_covers_all_required_fem_modules_and_kills_100_percent(self):
        mutants = build_mutants()
        modules = {m.target_module for m in mutants}
        required_fem_modules = {
            "gdec.fem.elasticity",
            "gdec.fem.mesh",
            "gdec.fem.postprocess",
            "gdec.fem.boundary_conditions",
            "gdec.fem.solvers.iterative",
            "gdec.fem.estimators",
            "gdec.fem.matrix_diagnostics",
            "gdec.fem.adaptivity",
        }
        assert required_fem_modules.issubset(modules)

        report = run_campaign(mutants)
        assert report["baseline_validated"] is True
        assert report["total_mutants"] == len(mutants)
        assert report["survived_mutants"] == 0, f"Surviving mutants: {[m['mutation_id'] for m in report['mutants'] if m['final_classification'] == 'SURVIVED']}"
        assert report["invalid_mutants"] == 0, f"Invalid mutants: {[m['mutation_id'] for m in report['mutants'] if m['final_classification'] == 'INVALID_MUTANT']}"
        assert report["error_mutants"] == 0, f"Error mutants: {[m['mutation_id'] for m in report['mutants'] if m['final_classification'] == 'ERROR']}"
        assert report["killed_mutants"] == report["total_mutants"]
        assert report["kill_rate"] == 1.0

        for rec in report["mutants"]:
            validate_mutant_record(rec)
            assert rec["intended_defect"]
            assert rec["expected_failure_type"]
            assert rec["final_classification"] == "KILLED"
