"""
WP2 Stage 1 Track A Verification Suite for REF-06 (Kirsch Plate with Circular Hole).

Validates the production FEM execution path (`KirschBenchmark` using `GDECMesh`,
`ConstitutiveTensor`, `LinearElasticitySolver.assemble_stiffness`, `FEMSolution`,
and `PostProcessor.process`) across graded quarter-annulus meshes for both
`plane_stress` and `plane_strain`, including:
  - exact `boundary_facets()` + vertex-radius outer facet selection (96x128 fix)
  - elimination of the degenerate 1-triangle patch at (0, a)
  - explicit straight-sided P1 geometric approximation error convergence (O(h^2))
  - displacement L2 error (O(h^2)), domain stress L2 error (O(h^1))
  - tensile crown (0, a) Kt -> 3.000 and compressive crown (a, 0) -> -1.000
  - consistent constitutive assumption vs mismatch and traction perturbation gates
"""
from __future__ import annotations

import numpy as np
import pytest

from gdec.fem.elasticity import ConstitutiveTensor, FEMSolution
from gdec.fem.mesh import GDECMesh
from gdec.fem.postprocess import PostprocessResult
from gdec.verification.reference_problems import (
    KirschBenchmark,
    KirschGeometricError,
    KirschSolveResult,
)


MESH_HIERARCHY = ((12, 16), (24, 32), (48, 64), (96, 128))


class TestWP2Stage1Kirsch:
    """Comprehensive V&V checks for production-path REF-06 KirschBenchmark."""

    def test_production_pipeline_types_and_thickness_invariance(self):
        """KirschBenchmark uses production GDEC FEM types and preserves thickness scaling."""
        bm_unit = KirschBenchmark(assumption="plane_stress", thickness=1.0)
        bm_thin = KirschBenchmark(assumption="plane_stress", thickness=0.25)

        res_unit = bm_unit.solve(24, 32)
        res_thin = bm_thin.solve(24, 32)

        assert isinstance(res_unit, KirschSolveResult)
        assert isinstance(res_unit.gdec_mesh, GDECMesh)
        assert isinstance(res_unit.constitutive, ConstitutiveTensor)
        assert isinstance(res_unit.fem_solution, FEMSolution)
        assert isinstance(res_unit.postprocess, PostprocessResult)
        assert isinstance(res_unit.geometric_error, KirschGeometricError)

        assert res_unit.fem_solution.converged
        assert res_unit.fem_solution.primal_relative_residual < 1.0e-12

        # Scaling both stiffness K and traction f by thickness leaves u and sigma invariant
        assert np.allclose(res_unit.fem_solution.u, res_thin.fem_solution.u, rtol=1.0e-11, atol=1.0e-14)
        assert np.allclose(res_unit.postprocess.sigma_xx, res_thin.postprocess.sigma_xx, rtol=1.0e-11)
        assert np.isclose(res_unit.kt_tensile_spr, res_thin.kt_tensile_spr, rtol=1.0e-11)

        # PostProcessor nodal_von_mises at top_hole_node equals area-weighted 1-ring average
        # of element von_mises (and converges toward Kt=3.0 as r_c -> a eliminates centroid sigma_yy)
        areas = res_unit.gdec_mesh.element_areas[res_unit.top_one_ring_elems]
        expected_1ring_vm = float(
            np.sum(areas * res_unit.postprocess.von_mises[res_unit.top_one_ring_elems]) / np.sum(areas)
        )
        assert np.isclose(
            res_unit.postprocess.nodal_von_mises[res_unit.top_hole_node],
            expected_1ring_vm,
            rtol=1.0e-12,
        )

    def test_outer_facets_and_patch_topology_fix_including_96x128(self):
        """
        Verify outer_facets uses boundary_facets() + exact radial predicate across all
        mesh levels including 96x128, and verify (0, a) is no longer a 1-triangle patch.
        """
        bm = KirschBenchmark(a=1.0, b=5.0, assumption="plane_stress")
        for nr, ntheta in MESH_HIERARCHY:
            res = bm.solve(nr, ntheta)
            mesh = res.gdec_mesh.mesh
            bnd_set = set(mesh.boundary_facets().tolist())

            assert len(res.outer_facets) == ntheta, f"{nr}x{ntheta}: expected {ntheta} outer facets, got {len(res.outer_facets)}"
            assert len(res.inner_facets) == ntheta, f"{nr}x{ntheta}: expected {ntheta} inner facets, got {len(res.inner_facets)}"
            assert set(res.outer_facets.tolist()).issubset(bnd_set)
            assert set(res.inner_facets.tolist()).issubset(bnd_set)

            outer_r = np.hypot(
                mesh.p[0, mesh.facets[:, res.outer_facets]],
                mesh.p[1, mesh.facets[:, res.outer_facets]],
            )
            inner_r = np.hypot(
                mesh.p[0, mesh.facets[:, res.inner_facets]],
                mesh.p[1, mesh.facets[:, res.inner_facets]],
            )
            assert np.allclose(outer_r, bm.b, rtol=0.0, atol=1.0e-10)
            assert np.allclose(inner_r, bm.a, rtol=0.0, atol=1.0e-10)

            # Symmetric diagonal splitting guarantees >= 2 triangles at both (0, a) and (a, 0)
            assert len(res.top_one_ring_elems) == 2
            assert len(res.bottom_one_ring_elems) == 2
            assert len(res.top_spr_elems) >= 6
            assert len(res.bottom_spr_elems) >= 6

            # Confirm legacy uniform-diagonal mesh would have had only 1 triangle at (0, a)
            if (nr, ntheta) == (24, 32):
                res_legacy_topo = bm.solve(nr, ntheta, symmetric_diagonals=False)
                assert len(res_legacy_topo.top_one_ring_elems) == 1

    def test_straight_sided_p1_geometric_approximation_error(self):
        """
        Verify straight-sided P1 geometric error metrics (area, arc lengths, sagittas,
        and chord-vs-nominal traction load discrepancy) decrease monotonically at O(h^2).
        """
        bm = KirschBenchmark(assumption="plane_stress")
        study = bm.run_convergence_study(MESH_HIERARCHY)
        geom_list = [r.geometric_error for r in study["results"]]

        for i in range(len(geom_list) - 1):
            g_c, g_f = geom_list[i], geom_list[i + 1]
            assert g_f.area_rel_error < g_c.area_rel_error
            assert g_f.inner_arc_rel_error < g_c.inner_arc_rel_error
            assert g_f.outer_arc_rel_error < g_c.outer_arc_rel_error
            assert g_f.inner_sagitta < g_c.inner_sagitta
            assert g_f.outer_sagitta < g_c.outer_sagitta
            assert g_f.outer_traction_load_rel_diff < g_c.outer_traction_load_rel_diff

        assert 1.90 <= study["rates"]["area_geom"] <= 2.10
        assert geom_list[-1].area_rel_error < 5.0e-5
        assert geom_list[-1].outer_traction_load_rel_diff < 2.0e-4

        # Compare chord_consistent vs nominal_arc traction modes: discrepancy vanishes with refinement
        kt_diffs = []
        for nr, ntheta in ((12, 16), (24, 32), (48, 64)):
            r_chord = bm.solve(nr, ntheta, traction_mode="chord_consistent")
            r_nom = bm.solve(nr, ntheta, traction_mode="nominal_arc")
            kt_diffs.append(abs(r_chord.kt_tensile_spr - r_nom.kt_tensile_spr))
        assert kt_diffs[1] < kt_diffs[0] and kt_diffs[2] < kt_diffs[1]
        assert kt_diffs[-1] < 1.0e-3

    @pytest.mark.parametrize("assumption", ["plane_stress", "plane_strain"])
    def test_multimesh_convergence_displacements_stresses_and_crowns(self, assumption: str):
        """
        Validate displacement L2 error (O(h^2)), domain stress L2 error (O(h^1)),
        (0, a) tensile Kt -> 3.000, and (a, 0) compressive crown -> -1.000
        under consistent constitutive assumptions.
        """
        bm = KirschBenchmark(assumption=assumption)
        study = bm.run_convergence_study(MESH_HIERARCHY)
        results = study["results"]
        rates = study["rates"]

        # 1. Monotonic error reduction across all 4 refinement levels (including 96x128)
        for i in range(len(results) - 1):
            c_res, f_res = results[i], results[i + 1]
            assert f_res.disp_l2_rel_error < c_res.disp_l2_rel_error
            assert f_res.disp_nodal_l2_rel_error < c_res.disp_nodal_l2_rel_error
            assert f_res.stress_rr_l2_rel_error < c_res.stress_rr_l2_rel_error
            assert f_res.stress_tt_l2_rel_error < c_res.stress_tt_l2_rel_error
            assert f_res.stress_rth_l2_rel_error < c_res.stress_rth_l2_rel_error
            assert f_res.stress_vm_l2_rel_error < c_res.stress_vm_l2_rel_error
            assert abs(f_res.kt_tensile_one_ring - 3.0) < abs(c_res.kt_tensile_one_ring - 3.0)
            assert abs(f_res.kt_compressive_one_ring - (-1.0)) < abs(c_res.kt_compressive_one_ring - (-1.0))

        # 2. Theoretical convergence orders: O(h^2) displacement, O(h^1) stress & 1-ring recovery
        assert 1.85 <= rates["disp_l2"] <= 2.15, f"{assumption} disp_l2 rate={rates['disp_l2']:.4f}"
        assert 0.85 <= rates["stress_rr_l2"] <= 1.15, f"{assumption} stress_rr rate={rates['stress_rr_l2']:.4f}"
        assert 0.85 <= rates["stress_tt_l2"] <= 1.15, f"{assumption} stress_tt rate={rates['stress_tt_l2']:.4f}"
        assert 0.85 <= rates["stress_rth_l2"] <= 1.15, f"{assumption} stress_rth rate={rates['stress_rth_l2']:.4f}"
        assert 0.85 <= rates["stress_vm_l2"] <= 1.15, f"{assumption} stress_vm rate={rates['stress_vm_l2']:.4f}"
        assert 0.90 <= rates["kt_one_ring"] <= 1.15, f"{assumption} kt_1ring rate={rates['kt_one_ring']:.4f}"
        assert 0.90 <= rates["kt_compressive_one_ring"] <= 1.15

        # 3. Fine mesh (96x128) accuracy thresholds
        fine = results[-1]
        assert fine.disp_l2_rel_error < 2.0e-4
        assert fine.disp_max_rel_error < 5.0e-4
        assert fine.stress_rr_l2_rel_error < 1.0e-2
        assert fine.stress_tt_l2_rel_error < 1.0e-2
        assert fine.stress_rth_l2_rel_error < 5.0e-3
        assert fine.stress_vm_l2_rel_error < 5.0e-3

        # 4. Tensile crown (0, a) Kt -> 3.000 and compressive crown (a, 0) -> -1.000
        assert 2.94 <= fine.kt_tensile_one_ring <= 3.00
        assert 2.985 <= fine.kt_tensile_spr <= 3.015
        assert -1.00 <= fine.kt_compressive_one_ring <= -0.96
        assert -1.010 <= fine.kt_compressive_spr <= -0.990

        # 5. PostProcessor nodal_von_mises at (0, a) converges toward 3.0 (plane_stress)
        #    or 3.0 * sqrt(1 - nu + nu^2) (plane_strain, due to out-of-plane sigma_zz = nu * sigma_xx)
        vm_kt_coarse = float(results[0].postprocess.nodal_von_mises[results[0].top_hole_node] / bm.sigma_inf)
        vm_kt_fine = float(fine.postprocess.nodal_von_mises[fine.top_hole_node] / bm.sigma_inf)
        if assumption == "plane_strain":
            expected_vm_kt = 3.0 * np.sqrt(1.0 - bm.nu + bm.nu**2)
        else:
            expected_vm_kt = 3.0
        assert abs(vm_kt_fine - expected_vm_kt) < abs(vm_kt_coarse - expected_vm_kt)
        assert abs(vm_kt_fine - expected_vm_kt) / expected_vm_kt < 0.035

    def test_plane_strain_physics_vs_constitutive_mismatch_and_traction_sensitivity(self):
        """
        Verify Michell's theorem (consistent plane_strain gives Kt ~ 3.000 while displacements
        differ from plane_stress), and confirm constitutive mismatch and traction perturbation fail.
        """
        bm_ps = KirschBenchmark(assumption="plane_stress")
        bm_pe = KirschBenchmark(assumption="plane_strain")

        res_ps = bm_ps.solve(48, 64)
        res_pe = bm_pe.solve(48, 64)

        # Both consistent formulations reproduce Kt = 3.000 within 0.5%
        assert abs(res_ps.kt_tensile_spr - 3.0) / 3.0 < 0.005
        assert abs(res_pe.kt_tensile_spr - 3.0) / 3.0 < 0.005
        # Displacements physically differ between plane stress and plane strain
        rel_disp_diff = float(
            np.linalg.norm(res_ps.fem_solution.u - res_pe.fem_solution.u)
            / np.linalg.norm(res_ps.fem_solution.u)
        )
        assert rel_disp_diff > 0.05

        # Constitutive mismatch (plane_strain stiffness + plane_stress PostProcessor) fails gate
        res_mismatch = bm_ps.solve(
            24,
            32,
            assembly_assumption="plane_strain",
            postprocess_assumption="plane_stress",
        )
        assert not (2.95 <= res_mismatch.kt_tensile_spr <= 3.05)
        assert abs(res_mismatch.kt_tensile_spr - 3.0) / 3.0 > 0.10

        # +15% outer traction perturbation fails gate
        res_pert = bm_ps.solve(24, 32, traction_scale=1.15)
        assert not (2.95 <= res_pert.kt_tensile_spr <= 3.05)
        assert res_pert.kt_tensile_spr > 3.35
