"""
Stage 1 Track D & E verification tests for status_register.py, generate_status_register.py,
and CI hygiene (.gitignore).

Covers:
1. SYSTEM_CAPABILITIES representation of REF-05, REF-06, elasticity MMS, and verification suites.
2. PytestCollector handling of setup, call, and teardown failures (including teardown failure after passing call).
3. CWD-independent repo_dir / test discovery and CLI execution.
4. Fail-closed negative tests for stale SHA (in-memory, on-disk, and strict CLI), missing execution,
   false PASS tampering, and collection/setup/teardown failures.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
import pytest

from gdec.verification.status_register import (
    CapabilityEntry,
    PytestCollector,
    SYSTEM_CAPABILITIES,
    TraceabilityVerificationError,
    collect_live_test_results,
    generate_status_register,
    get_git_info,
    resolve_repo_dir,
    verify_traceability,
)


REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_clean_git_repo(tmp_path: Path, name: str = "repo") -> tuple[Path, str]:
    git_dir = tmp_path / name
    git_dir.mkdir()
    env = {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@gdec.org",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@gdec.org",
    }
    subprocess.check_call(["git", "init"], cwd=str(git_dir))
    (git_dir / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    subprocess.check_call(["git", "add", "README.md"], cwd=str(git_dir))
    subprocess.check_call(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@gdec.org", "commit", "-m", "Initial commit"],
        cwd=str(git_dir),
    )
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(git_dir), text=True).strip()
    return git_dir, sha


def _valid_cap_dict(
    capability_id: str = "cap_test",
    name: str = "Test Capability",
    claimed_status: str = "NUMERICALLY VERIFIED",
    node_id: str = "tests/test_sample.py::test_ok",
) -> dict:
    return {
        "capability_id": capability_id,
        "name": name,
        "subsystem": "fem",
        "claimed_status": claimed_status,
        "demonstrated_status": claimed_status,
        "evidence_path": "tests/test_sample.py",
        "test_files": ["tests/test_sample.py"],
        "required_test_node_ids": [node_id],
        "verification_criteria": "Test passes",
        "notes": "Test",
        "test_files_exist": True,
        "executed_test_ids": [node_id],
        "passed_test_ids": [node_id],
        "failed_test_ids": [],
        "skipped_test_ids": [],
        "required_nodes_passed": [node_id],
        "required_nodes_failed": [],
        "required_nodes_skipped": [],
        "required_nodes_missing": [],
        "test_execution_state": "PASS",
    }


class TestStage1CapabilityCoverageAndHygiene:
    def test_system_capabilities_include_ref05_ref06_mms_and_verification_suites(self):
        by_id = {c.capability_id: c for c in SYSTEM_CAPABILITIES}
        assert "fem_ref05_lame_thick_cylinder" in by_id
        assert "fem_ref06_kirsch_plate_hole" in by_id
        assert "fem_reference_problem_library" in by_id
        assert "fem_elasticity_mms_convergence" in by_id
        assert "fem_convergence_order_verification" in by_id
        assert "estimator_adaptive_qoi_dof_regression" in by_id
        assert "fem_coverage_ratcheting_gate" in by_id
        assert "fem_mutation_resilience_gate" in by_id

        ref05_nodes = set(by_id["fem_ref05_lame_thick_cylinder"].required_test_node_ids)
        assert "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_05_lame_cylinder_plane_stress" in ref05_nodes
        assert "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_05_lame_cylinder_plane_strain" in ref05_nodes
        assert "tests/verification/test_wp2_stage1_constitutive.py::test_production_lame_cylinder_ref05_plane_stress_and_plane_strain[plane_stress]" in ref05_nodes
        assert "tests/verification/test_wp2_stage1_constitutive.py::test_production_lame_cylinder_ref05_plane_stress_and_plane_strain[plane_strain]" in ref05_nodes
        assert "tests/verification/test_wp2_stage1_constitutive.py::test_lame_plane_strain_vs_plane_stress_physical_consistency" in ref05_nodes

        ref06_nodes = set(by_id["fem_ref06_kirsch_plate_hole"].required_test_node_ids)
        assert "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_06_plate_with_hole_stress_concentration" in ref06_nodes
        assert "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_06_kirsch_input_traction_sensitivity" in ref06_nodes
        assert "tests/verification/test_reference_library.py::TestReferenceProblemLibrary::test_ref_06_kirsch_reference_formulation_sensitivity" in ref06_nodes
        assert "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_production_pipeline_types_and_thickness_invariance" in ref06_nodes
        assert "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_multimesh_convergence_displacements_stresses_and_crowns[plane_stress]" in ref06_nodes
        assert "tests/verification/test_wp2_stage1_kirsch.py::TestWP2Stage1Kirsch::test_multimesh_convergence_displacements_stresses_and_crowns[plane_strain]" in ref06_nodes

        mut_nodes = set(by_id["fem_mutation_resilience_gate"].required_test_node_ids)
        assert "tests/verification/test_mutation_resilience.py::TestMutationResilience::test_full_mutation_suite_100_percent_kill_rate" in mut_nodes
        assert "tests/verification/test_wp2_stage1_mutation.py::TestExpandedProductionMutationCampaign::test_campaign_covers_all_required_fem_modules_and_kills_100_percent" in mut_nodes

        mms_nodes = set(by_id["fem_elasticity_mms_convergence"].required_test_node_ids)
        assert "tests/verification/test_elasticity_mms_convergence.py::test_gdec_p1_elasticity_mms_convergence_order[plane_stress]" in mms_nodes
        assert "tests/verification/test_elasticity_mms_convergence.py::test_gdec_p1_elasticity_mms_convergence_order[plane_strain]" in mms_nodes

        all_test_files = {tf for c in SYSTEM_CAPABILITIES for tf in c.test_files}
        for expected_suite in [
            "tests/verification/test_reference_library.py",
            "tests/verification/test_elasticity_mms_convergence.py",
            "tests/verification/test_convergence_order.py",
            "tests/verification/test_adaptive_qoi_regression.py",
            "tests/verification/test_coverage_gate.py",
            "tests/verification/test_mutation_resilience.py",
            "tests/verification/test_wp2_stage1_constitutive.py",
            "tests/verification/test_wp2_stage1_kirsch.py",
            "tests/verification/test_wp2_stage1_mutation.py",
        ]:
            assert expected_suite in all_test_files

    def test_gitignore_includes_coverage_json(self):
        gitignore_lines = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        assert "coverage.json" in [line.strip() for line in gitignore_lines]

    def test_cwd_independence_for_discovery_and_git(self, tmp_path, monkeypatch):
        outside_dir = tmp_path / "outside"
        outside_dir.mkdir()
        monkeypatch.chdir(outside_dir)

        assert Path(resolve_repo_dir()).resolve() == REPO_ROOT.resolve()
        git_info = get_git_info()
        assert git_info["git_valid"] is True
        assert len(git_info["commit_sha"]) >= 7

        reg = generate_status_register(output_path="", run_tests=False)
        assert reg["git"]["commit_sha"] == git_info["commit_sha"]
        assert all(cap["test_files_exist"] is True for cap in reg["capabilities"])

        results, coll_errors, exit_code = collect_live_test_results(
            ["tests/verification/test_coverage_gate.py"]
        )
        assert exit_code == 0
        assert coll_errors == []
        assert "tests/verification/test_coverage_gate.py::test_coverage_above_floor_passes" in results


class TestStage1NegativeRegisterChecks:
    def test_stale_sha_rejected_in_memory_on_disk_and_strict_cli(self, tmp_path):
        git_dir, live_sha = _make_clean_git_repo(tmp_path)
        stale_sha = "0123456789abcdef0123456789abcdef01234567"
        assert stale_sha != live_sha

        stale_reg = {
            "git": {"commit_sha": stale_sha, "dirty": False, "git_valid": True},
            "collection_errors": [],
            "pytest_exit_code": 0,
            "capabilities": [_valid_cap_dict()],
        }
        with pytest.raises(TraceabilityVerificationError, match="Stale status register"):
            verify_traceability(stale_reg, repo_dir=str(git_dir))

        # In-memory register claims live_sha, but on-disk file is stale -> must fail closed
        stale_file = tmp_path / "stale_register.json"
        stale_file.write_text(json.dumps(stale_reg), encoding="utf-8")
        fresh_mem_reg = {
            "git": {"commit_sha": live_sha, "dirty": False, "git_valid": True},
            "collection_errors": [],
            "pytest_exit_code": 0,
            "capabilities": [_valid_cap_dict()],
        }
        with pytest.raises(TraceabilityVerificationError, match="is stale"):
            verify_traceability(
                fresh_mem_reg,
                on_disk_path=str(stale_file),
                repo_dir=str(git_dir),
            )

        # Strict CLI check (no --allow-stale / --allow-dirty) must reject stale register
        cli_proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "generate_status_register.py"),
                "--check",
                "--input",
                str(stale_file),
                "--repo-dir",
                str(git_dir),
            ],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert cli_proc.returncode == 1
        assert "Stale status register" in cli_proc.stderr

    def test_missing_execution_fails_closed_even_when_files_exist(self, tmp_path, monkeypatch):
        git_dir, _ = _make_clean_git_repo(tmp_path)
        (git_dir / "tests").mkdir()
        (git_dir / "tests" / "test_present.py").write_text(
            "def test_ok():\n    assert True\n", encoding="utf-8"
        )
        subprocess.check_call(["git", "add", "tests/test_present.py"], cwd=str(git_dir))
        subprocess.check_call(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@gdec.org", "commit", "-m", "Add test"],
            cwd=str(git_dir),
        )

        cap = CapabilityEntry(
            capability_id="cap_missing_exec",
            name="Unexecuted Capability",
            subsystem="fem",
            claimed_status="NUMERICALLY VERIFIED",
            evidence_path="tests/test_present.py",
            test_files=["tests/test_present.py"],
            required_test_node_ids=["tests/test_present.py::test_ok"],
            verification_criteria="Must pass live execution.",
            notes="Must not default to PASS when run_tests=False.",
        )
        monkeypatch.setattr("gdec.verification.status_register.SYSTEM_CAPABILITIES", [cap])

        reg = generate_status_register(output_path="", run_tests=False, repo_dir=str(git_dir))
        cap_out = reg["capabilities"][0]
        assert cap_out["test_files_exist"] is True
        assert cap_out["test_execution_state"] == "NOT_RUN"
        assert cap_out["demonstrated_status"] == "PLANNED"
        assert cap_out["executed_test_ids"] == []

        with pytest.raises(TraceabilityVerificationError, match="NOT_RUN"):
            verify_traceability(reg, repo_dir=str(git_dir))

    @pytest.mark.parametrize(
        "mutation",
        [
            {"required_test_node_ids": []},
            {"required_nodes_passed": []},
            {"failed_test_ids": ["tests/test_sample.py::test_other_failed"]},
            {"passed_test_ids": []},
        ],
    )
    def test_false_pass_tampering_rejected(self, tmp_path, mutation):
        git_dir, live_sha = _make_clean_git_repo(tmp_path)
        cap = _valid_cap_dict()
        cap.update(mutation)
        tampered_reg = {
            "git": {"commit_sha": live_sha, "dirty": False, "git_valid": True},
            "collection_errors": [],
            "pytest_exit_code": 0,
            "capabilities": [cap],
        }
        with pytest.raises(TraceabilityVerificationError):
            verify_traceability(tampered_reg, repo_dir=str(git_dir))

    def test_non_required_failure_in_capability_file_prevents_false_pass(self, tmp_path, monkeypatch):
        git_dir, _ = _make_clean_git_repo(tmp_path)
        (git_dir / "tests").mkdir()
        (git_dir / "tests" / "test_mod.py").write_text("def test_req(): pass\n", encoding="utf-8")
        cap = CapabilityEntry(
            capability_id="cap_nonreq_fail",
            name="Non-Required Test Failure",
            subsystem="fem",
            claimed_status="TESTED",
            evidence_path="tests/test_mod.py",
            test_files=["tests/test_mod.py"],
            required_test_node_ids=["tests/test_mod.py::test_req"],
            verification_criteria="All tests in file pass.",
            notes="Non-required test failure must mark capability FAIL.",
        )
        monkeypatch.setattr("gdec.verification.status_register.SYSTEM_CAPABILITIES", [cap])

        reg = generate_status_register(
            output_path="",
            run_tests=False,
            test_results={
                "tests/test_mod.py::test_req": "PASS",
                "tests/test_mod.py::test_other": "FAIL",
            },
            exit_code=1,
            repo_dir=str(git_dir),
        )
        assert reg["capabilities"][0]["test_execution_state"] == "FAIL"
        assert reg["capabilities"][0]["demonstrated_status"] == "FAILED"
        with pytest.raises(TraceabilityVerificationError):
            verify_traceability(reg, allow_dirty=True, repo_dir=str(git_dir))

    def test_collection_error_fails_status_register_and_traceability(self, tmp_path, monkeypatch):
        git_dir, _ = _make_clean_git_repo(tmp_path)
        (git_dir / "tests").mkdir()
        (git_dir / "tests" / "test_broken_syntax.py").write_text(
            "def broken(:\n    pass\n", encoding="utf-8"
        )
        cap = CapabilityEntry(
            capability_id="cap_coll_err",
            name="Collection Error Cap",
            subsystem="fem",
            claimed_status="TESTED",
            evidence_path="tests/test_broken_syntax.py",
            test_files=["tests/test_broken_syntax.py"],
            required_test_node_ids=["tests/test_broken_syntax.py::test_ok"],
            verification_criteria="Collects and passes.",
            notes="Collection error test.",
        )
        monkeypatch.setattr("gdec.verification.status_register.SYSTEM_CAPABILITIES", [cap])

        reg = generate_status_register(output_path="", run_tests=True, repo_dir=str(git_dir))
        assert len(reg["collection_errors"]) > 0
        assert reg["pytest_exit_code"] != 0
        assert reg["capabilities"][0]["test_execution_state"] == "NOT_RUN"
        with pytest.raises(TraceabilityVerificationError, match="collection errors"):
            verify_traceability(reg, allow_dirty=True, repo_dir=str(git_dir))

    @pytest.mark.parametrize(
        "phase,code",
        [
            (
                "setup",
                "import pytest\n"
                "@pytest.fixture\n"
                "def bad():\n"
                "    raise RuntimeError('setup failure')\n"
                "def test_target(bad):\n"
                "    assert True\n",
            ),
            (
                "call",
                "def test_target():\n"
                "    assert 1 == 2\n",
            ),
            (
                "teardown",
                "import pytest\n"
                "@pytest.fixture\n"
                "def bad_teardown():\n"
                "    yield 'ok'\n"
                "    raise RuntimeError('teardown failure')\n"
                "def test_target(bad_teardown):\n"
                "    assert bad_teardown == 'ok'\n",
            ),
        ],
    )
    def test_setup_call_and_teardown_failures_never_mark_pass(self, tmp_path, monkeypatch, phase, code):
        git_dir, _ = _make_clean_git_repo(tmp_path, name=f"repo_{phase}")
        (git_dir / "tests").mkdir()
        test_rel = f"tests/test_{phase}_fail.py"
        (git_dir / test_rel).write_text(code, encoding="utf-8")
        node_id = f"{test_rel}::test_target"

        cap = CapabilityEntry(
            capability_id=f"cap_{phase}_fail",
            name=f"{phase.title()} Failure Cap",
            subsystem="fem",
            claimed_status="TESTED",
            evidence_path=test_rel,
            test_files=[test_rel],
            required_test_node_ids=[node_id],
            verification_criteria="Setup, call, and teardown must all pass.",
            notes=f"Negative test for {phase} failure.",
        )
        monkeypatch.setattr("gdec.verification.status_register.SYSTEM_CAPABILITIES", [cap])

        reg = generate_status_register(output_path="", run_tests=True, repo_dir=str(git_dir))
        cap_out = reg["capabilities"][0]
        assert reg["pytest_exit_code"] != 0
        assert cap_out["test_execution_state"] == "FAIL"
        assert cap_out["demonstrated_status"] == "FAILED"
        assert node_id in cap_out["required_nodes_failed"]
        assert node_id not in cap_out["required_nodes_passed"]

        with pytest.raises(TraceabilityVerificationError):
            verify_traceability(reg, allow_dirty=True, repo_dir=str(git_dir))

    def test_pytest_collector_records_teardown_failure_phase(self, tmp_path):
        test_file = tmp_path / "test_td.py"
        test_file.write_text(
            "import pytest\n"
            "@pytest.fixture\n"
            "def fx():\n"
            "    yield 1\n"
            "    raise RuntimeError('boom')\n"
            "def test_case(fx):\n"
            "    assert fx == 1\n",
            encoding="utf-8",
        )
        collector = PytestCollector()
        rc = pytest.main([str(test_file), "-q"], plugins=[collector])
        assert rc != 0
        assert len(collector.results) == 1
        nodeid, outcome = next(iter(collector.results.items()))
        assert outcome == "FAIL"
        assert collector.failure_phases[nodeid] == "teardown"


class TestFinalCloseoutRegisterAndCleanliness:
    def test_all_system_capabilities_resolve_to_real_files_and_node_ids(self):
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr or proc.stdout
        collected_nodes = {
            line.strip().replace("\\", "/")
            for line in proc.stdout.splitlines()
            if "::" in line
        }
        for cap in SYSTEM_CAPABILITIES:
            assert cap.test_files, f"{cap.capability_id} has no test_files"
            for tf in cap.test_files:
                assert (REPO_ROOT / tf).is_file(), f"{cap.capability_id} missing test file {tf}"
            assert cap.required_test_node_ids, f"{cap.capability_id} has no required_test_node_ids"
            for node_id in cap.required_test_node_ids:
                assert node_id in collected_nodes, (
                    f"{cap.capability_id} references uncollected node_id: {node_id}"
                )

    def test_verify_traceability_rejects_missing_node_id_or_file(self, tmp_path):
        git_dir, live_sha = _make_clean_git_repo(tmp_path)

        missing_node_cap = _valid_cap_dict()
        missing_node_cap["required_nodes_missing"] = ["tests/test_nonexistent.py::test_missing"]
        missing_node_reg = {
            "git": {"commit_sha": live_sha, "dirty": False, "git_valid": True},
            "collection_errors": [],
            "pytest_exit_code": 0,
            "capabilities": [missing_node_cap],
        }
        with pytest.raises(TraceabilityVerificationError, match="not executed"):
            verify_traceability(missing_node_reg, repo_dir=str(git_dir))

        missing_file_cap = _valid_cap_dict()
        missing_file_cap["test_files_exist"] = False
        missing_file_reg = {
            "git": {"commit_sha": live_sha, "dirty": False, "git_valid": True},
            "collection_errors": [],
            "pytest_exit_code": 0,
            "capabilities": [missing_file_cap],
        }
        with pytest.raises(TraceabilityVerificationError, match="required test files missing"):
            verify_traceability(missing_file_reg, repo_dir=str(git_dir))

    def test_repo_cleanliness_check_and_sabotage(self, tmp_path):
        git_dir, _ = _make_clean_git_repo(tmp_path)
        cleanliness_script = REPO_ROOT / "scripts" / "check_repo_cleanliness.py"
        assert cleanliness_script.is_file()

        clean = subprocess.run(
            [sys.executable, str(cleanliness_script), "--repo-dir", str(git_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert clean.returncode == 0, clean.stderr or clean.stdout

        tracked = git_dir / "README.md"
        tracked.write_text("modified\n", encoding="utf-8")
        dirty_mod = subprocess.run(
            [sys.executable, str(cleanliness_script), "--repo-dir", str(git_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert dirty_mod.returncode == 1
        assert "README.md" in (dirty_mod.stdout + dirty_mod.stderr)

        subprocess.run(["git", "add", "README.md"], cwd=str(git_dir), check=True, capture_output=True)
        dirty_staged = subprocess.run(
            [sys.executable, str(cleanliness_script), "--repo-dir", str(git_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert dirty_staged.returncode == 1
        assert "README.md" in (dirty_staged.stdout + dirty_staged.stderr)

        subprocess.run(["git", "reset", "HEAD", "--", "README.md"], cwd=str(git_dir), check=True, capture_output=True)
        subprocess.run(["git", "checkout", "--", "README.md"], cwd=str(git_dir), check=True, capture_output=True)

        untracked = git_dir / "stray_artifact.json"
        untracked.write_text("{}\n", encoding="utf-8")
        dirty_untracked = subprocess.run(
            [sys.executable, str(cleanliness_script), "--repo-dir", str(git_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert dirty_untracked.returncode == 1
        assert "stray_artifact.json" in (dirty_untracked.stdout + dirty_untracked.stderr)
