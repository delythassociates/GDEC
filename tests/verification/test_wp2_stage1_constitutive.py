"""
Stage 1 Track B verification for GDEC's production constitutive + solver + postprocessor path.

Exercises ConstitutiveTensor, LinearElasticitySolver, and PostProcessor.process()
for BOTH plane_stress and plane_strain across:
  1. PostprocessResult sigma_zz API & backward compatibility
  2. Exact biaxial tension patch test through LinearElasticitySolver.solve() + PostProcessor.process()
  3. REF-05 Lame thick cylinder quadrant meshes using production assembly & PostProcessor.process()
  4. Physical consistency between plane_stress and plane_strain Lame solutions
  5. Smooth 2D MMS convergence for displacements, Cauchy stresses, sigma_zz, and von Mises
"""
from __future__ import annotations

from typing import Dict, List, Tuple
import numpy as np
import pytest
import skfem

from gdec.fem.mesh import GDECMesh
from gdec.fem.elasticity import ConstitutiveTensor, FEMSolution, LinearElasticitySolver
from gdec.fem.postprocess import PostProcessor, PostprocessResult
from gdec.verification.reference_problems import (
    lame_cylinder_analytical_plane_strain,
    lame_cylinder_analytical_plane_stress,
)
from tests.verification.test_convergence_order import fit_convergence_rate


def _independent_von_mises(
    sigma_11: np.ndarray,
    sigma_22: np.ndarray,
    sigma_12: np.ndarray,
    sigma_33: np.ndarray,
) -> np.ndarray:
    """Independent 3D von Mises invariant from principal/Cartesian stress components."""
    vm_sq = 0.5 * (
        (sigma_11 - sigma_22) ** 2
        + (sigma_22 - sigma_33) ** 2
        + (sigma_33 - sigma_11) ** 2
    ) + 3.0 * (sigma_12 ** 2)
    return np.sqrt(np.maximum(vm_sq, 0.0))


def _independent_lame_analytical(
    r: np.ndarray,
    a: float,
    b: float,
    p_int: float,
    E: float,
    nu: float,
    assumption: str,
) -> Dict[str, np.ndarray]:
    """
    Independently derived closed-form Lame thick-cylinder solution (p_ext = 0).
    Uses effective elastic constants (E', nu') = (E/(1-nu^2), nu/(1-nu)) for plane strain.
    """
    r_arr = np.asarray(r, dtype=float)
    factor = (p_int * a**2) / (b**2 - a**2)
    sigma_rr = factor * (1.0 - (b**2) / (r_arr**2))
    sigma_tt = factor * (1.0 + (b**2) / (r_arr**2))

    if assumption == "plane_stress":
        e_eff, nu_eff = E, nu
        sigma_zz = np.zeros_like(r_arr, dtype=float)
    elif assumption == "plane_strain":
        e_eff = E / (1.0 - nu**2)
        nu_eff = nu / (1.0 - nu)
        sigma_zz = nu * (sigma_rr + sigma_tt)
    else:
        raise ValueError(f"Unsupported assumption: {assumption}")

    u_r = (factor / e_eff) * ((1.0 - nu_eff) * r_arr + (1.0 + nu_eff) * (b**2) / r_arr)
    von_mises = _independent_von_mises(sigma_rr, sigma_tt, np.zeros_like(r_arr), sigma_zz)
    return {
        "u_r": u_r,
        "sigma_rr": sigma_rr,
        "sigma_tt": sigma_tt,
        "sigma_zz": sigma_zz,
        "von_mises": von_mises,
    }


def _weighted_rel_l2(num: np.ndarray, exact: np.ndarray, weights: np.ndarray) -> float:
    """Area-weighted discrete relative L2 norm."""
    denom = float(np.sqrt(np.sum(weights * (exact ** 2))))
    if denom == 0.0:
        return float(np.sqrt(np.sum(weights * ((num - exact) ** 2))))
    return float(np.sqrt(np.sum(weights * ((num - exact) ** 2))) / denom)


def _continuous_p0_rel_l2(
    mesh: skfem.MeshTri,
    p0_values: np.ndarray,
    exact_fn,
    intorder: int = 4,
) -> float:
    """Continuous L2(Omega) relative error for an element-wise constant P0 field."""
    p0_basis = skfem.Basis(mesh, skfem.ElementTriP0(), intorder=intorder)

    @skfem.Functional
    def err_sq_form(w):
        return (w["field"] - exact_fn(w.x)) ** 2

    @skfem.Functional
    def norm_sq_form(w):
        return exact_fn(w.x) ** 2

    num_sq = float(skfem.asm(err_sq_form, p0_basis, field=p0_basis.interpolate(p0_values)))
    den_sq = float(skfem.asm(norm_sq_form, p0_basis))
    if den_sq == 0.0:
        return float(np.sqrt(max(num_sq, 0.0)))
    return float(np.sqrt(max(num_sq, 0.0) / den_sq))


def _solve_lame_quadrant_production(
    assumption: str,
    nr: int,
    ntheta: int,
    a: float = 1.0,
    b: float = 2.0,
    p_int: float = 10.0e6,
    E: float = 200.0e9,
    nu: float = 0.3,
    thickness: float = 0.05,
) -> Tuple[GDECMesh, FEMSolution, PostprocessResult]:
    """Build quadrant annulus mesh and run production ConstitutiveTensor + LinearElasticitySolver + PostProcessor."""
    r_vals = np.linspace(a, b, nr + 1)
    th_vals = np.linspace(0.0, np.pi / 2.0, ntheta + 1)
    grid_mesh = skfem.MeshTri.init_tensor(r_vals, th_vals)
    x_coords = grid_mesh.p[0] * np.cos(grid_mesh.p[1])
    y_coords = grid_mesh.p[0] * np.sin(grid_mesh.p[1])
    cyl_mesh = skfem.MeshTri(np.vstack([x_coords, y_coords]), grid_mesh.t)
    gdec_mesh = GDECMesh(cyl_mesh, width=b, height=b)

    constitutive = ConstitutiveTensor.from_properties(
        E=E, nu=nu, assumption=assumption, thickness=thickness
    )
    solver = LinearElasticitySolver(constitutive)
    basis = solver.create_basis(gdec_mesh)
    K = solver.assemble_stiffness(basis)

    # Symmetry BCs via production find_dirichlet_dofs (x=0 -> left, y=0 -> bottom)
    dofs_bottom_y = solver.find_dirichlet_dofs(basis, gdec_mesh, "bottom", ["y"])
    dofs_left_x = solver.find_dirichlet_dofs(basis, gdec_mesh, "left", ["x"])
    dofs_fixed = np.unique(np.concatenate([dofs_bottom_y, dofs_left_x]))

    # Exact boundary-facet inner pressure selection (robust for arbitrary refinement)
    bnd_facets = cyl_mesh.boundary_facets()
    r_nodes = np.hypot(cyl_mesh.p[0], cyl_mesh.p[1])
    inner_facets = bnd_facets[np.all(np.isclose(r_nodes[cyl_mesh.facets[:, bnd_facets]], a, atol=1e-12), axis=0)]
    assert len(inner_facets) == ntheta

    fbasis_inner = skfem.FacetBasis(cyl_mesh, solver.element, facets=inner_facets)

    @skfem.LinearForm
    def inner_pressure_form(v, w):
        return -thickness * p_int * (v[0] * w.n[0] + v[1] * w.n[1])

    f = skfem.asm(inner_pressure_form, fbasis_inner)
    u_sol = skfem.solve(*skfem.condense(K, f, D=dofs_fixed))

    g = np.zeros(basis.N)
    sol = FEMSolution(
        u=u_sol,
        z=None,
        K=K,
        f=f,
        g=g,
        dofs_fixed=dofs_fixed,
        basis=basis,
        qoi=0.0,
        qoi_mm=0.0,
    )
    res = PostProcessor(constitutive).process(gdec_mesh, sol)
    return gdec_mesh, sol, res


def test_postprocess_result_sigma_zz_api_and_backward_compat():
    """Verify PostprocessResult exposes sigma_zz while preserving 10-arg positional compatibility."""
    legacy_constructed = PostprocessResult(
        0.001,
        1.0,
        0.001,
        np.zeros(3),
        np.zeros(3),
        np.ones(1),
        np.zeros(1),
        np.zeros(1),
        np.ones(1),
        np.ones(3),
    )
    assert isinstance(legacy_constructed.sigma_zz, np.ndarray)
    assert legacy_constructed.qoi_mm == 1.0


@pytest.mark.parametrize("assumption", ["plane_stress", "plane_strain"])
def test_production_biaxial_patch_plane_stress_and_plane_strain(assumption: str):
    """
    Verify end-to-end LinearElasticitySolver.solve() -> PostProcessor.process()
    on a biaxial constant-stress patch test for both plane_stress and plane_strain.
    """
    E = 210.0e9
    nu = 0.3
    thickness = 0.04
    width = 2.0
    height = 1.0
    sx0 = 80.0e6
    sy0 = -30.0e6

    constitutive = ConstitutiveTensor.from_properties(
        E=E, nu=nu, assumption=assumption, thickness=thickness
    )
    solver = LinearElasticitySolver(constitutive)
    gdec_mesh = GDECMesh.create_cantilever_mesh(width=width, height=height, nx=7, ny=5)

    sol = solver.solve(
        gdec_mesh=gdec_mesh,
        loads=[("right", sx0, 0.0), ("top", 0.0, sy0)],
        fixed_boundaries=[("left", ["x"]), ("bottom", ["y"])],
        qoi_boundary="right",
        qoi_component="x",
        solve_adjoint=False,
    )
    assert sol.converged
    _, bal_x, bal_y = solver.check_reactions_equilibrium(sol)
    assert abs(bal_x) < 1e-4
    assert abs(bal_y) < 1e-4

    res = PostProcessor(constitutive).process(gdec_mesh, sol)

    if assumption == "plane_stress":
        eps_xx_ex = (sx0 - nu * sy0) / E
        eps_yy_ex = (sy0 - nu * sx0) / E
        szz_ex = 0.0
    else:
        eps_xx_ex = ((1.0 - nu**2) * sx0 - nu * (1.0 + nu) * sy0) / E
        eps_yy_ex = ((1.0 - nu**2) * sy0 - nu * (1.0 + nu) * sx0) / E
        szz_ex = nu * (sx0 + sy0)

    vm_ex = float(_independent_von_mises(np.array([sx0]), np.array([sy0]), np.array([0.0]), np.array([szz_ex]))[0])

    p = gdec_mesh.mesh.p
    ux_ex = eps_xx_ex * p[0]
    uy_ex = eps_yy_ex * p[1]
    max_disp_ex = float(np.max(np.hypot(ux_ex, uy_ex)))

    assert res.sigma_zz.shape == (gdec_mesh.nelements,)
    assert np.allclose(res.u_x, ux_ex, rtol=1e-11, atol=1e-13)
    assert np.allclose(res.u_y, uy_ex, rtol=1e-11, atol=1e-13)
    assert np.isclose(res.max_disp_magnitude, max_disp_ex, rtol=1e-11, atol=1e-13)
    assert np.isclose(res.qoi_meters, eps_xx_ex * width, rtol=1e-11, atol=1e-13)
    assert np.isclose(res.qoi_mm, eps_xx_ex * width * 1000.0, rtol=1e-11, atol=1e-10)
    assert np.allclose(res.sigma_xx, sx0, rtol=1e-10, atol=1e-3)
    assert np.allclose(res.sigma_yy, sy0, rtol=1e-10, atol=1e-3)
    assert np.allclose(res.tau_xy, 0.0, atol=1e-3)
    if assumption == "plane_stress":
        assert np.array_equal(res.sigma_zz, np.zeros(gdec_mesh.nelements, dtype=float))
    else:
        assert np.allclose(res.sigma_zz, szz_ex, rtol=1e-10, atol=1e-3)
    assert np.allclose(res.von_mises, vm_ex, rtol=1e-10, atol=1e-3)
    assert np.allclose(res.nodal_von_mises, vm_ex, rtol=1e-10, atol=1e-3)


@pytest.mark.parametrize("assumption", ["plane_stress", "plane_strain"])
def test_production_lame_cylinder_ref05_plane_stress_and_plane_strain(assumption: str):
    """
    Verify production ConstitutiveTensor + LinearElasticitySolver.assemble_stiffness
    + PostProcessor.process() on REF-05 Lame thick-cylinder refinement meshes.
    """
    a, b = 1.0, 2.0
    p_int = 10.0e6
    E, nu = 200.0e9, 0.3
    thickness = 0.05

    hs: List[float] = []
    err_ur: List[float] = []
    err_srr: List[float] = []
    err_stt: List[float] = []
    err_vm: List[float] = []
    err_szz: List[float] = []

    fine_data: Dict[str, object] = {}

    for nr, ntheta in [(8, 12), (16, 24), (32, 48)]:
        h = (b - a) / nr
        gdec_mesh, sol, res = _solve_lame_quadrant_production(
            assumption=assumption,
            nr=nr,
            ntheta=ntheta,
            a=a,
            b=b,
            p_int=p_int,
            E=E,
            nu=nu,
            thickness=thickness,
        )

        areas = gdec_mesh.element_areas
        weights = areas / np.sum(areas)
        centroids = gdec_mesh.element_centroids
        xc, yc = centroids[0], centroids[1]
        rc = np.hypot(xc, yc)
        thc = np.arctan2(yc, xc)
        cos_t, sin_t = np.cos(thc), np.sin(thc)

        # Centroid radial displacement from PostprocessResult nodal u_x, u_y
        triangles = gdec_mesh.mesh.t
        u_c = np.mean(res.u_x[triangles], axis=0)
        v_c = np.mean(res.u_y[triangles], axis=0)
        ur_c = u_c * cos_t + v_c * sin_t

        # Polar stress transformation from PostprocessResult Cartesian stresses
        s_rr = res.sigma_xx * cos_t**2 + res.sigma_yy * sin_t**2 + 2.0 * res.tau_xy * sin_t * cos_t
        s_tt = res.sigma_xx * sin_t**2 + res.sigma_yy * cos_t**2 - 2.0 * res.tau_xy * sin_t * cos_t

        # Check PostprocessResult.sigma_zz invariant directly
        if assumption == "plane_stress":
            assert np.array_equal(res.sigma_zz, np.zeros(gdec_mesh.nelements, dtype=float))
        else:
            expected_szz_from_inplane = nu * (res.sigma_xx + res.sigma_yy)
            assert np.allclose(res.sigma_zz, expected_szz_from_inplane, rtol=1e-13, atol=1e-6)

        # Independent analytical reference + cross-check with reference_problems.py helper
        exact = _independent_lame_analytical(rc, a, b, p_int, E, nu, assumption)
        if assumption == "plane_stress":
            ref_lib = lame_cylinder_analytical_plane_stress(rc, a, b, p_int, E, nu)
        else:
            ref_lib = lame_cylinder_analytical_plane_strain(rc, a, b, p_int, E, nu)
        assert np.allclose(exact["u_r"], ref_lib["u_r"], rtol=1e-14)
        assert np.allclose(exact["sigma_rr"], ref_lib["sigma_rr"], rtol=1e-14)
        assert np.allclose(exact["sigma_tt"], ref_lib["sigma_tt"], rtol=1e-14)
        assert np.allclose(exact["sigma_zz"], ref_lib["sigma_zz"], rtol=1e-14)

        hs.append(h)
        err_ur.append(_weighted_rel_l2(ur_c, exact["u_r"], weights))
        err_srr.append(_weighted_rel_l2(s_rr, exact["sigma_rr"], weights))
        err_stt.append(_weighted_rel_l2(s_tt, exact["sigma_tt"], weights))
        err_vm.append(
            _continuous_p0_rel_l2(
                gdec_mesh.mesh,
                res.von_mises,
                lambda x, assump=assumption: _independent_lame_analytical(
                    np.hypot(x[0], x[1]), a, b, p_int, E, nu, assump
                )["von_mises"],
            )
        )
        if assumption == "plane_strain":
            err_szz.append(_weighted_rel_l2(res.sigma_zz, exact["sigma_zz"], weights))

        fine_data = {
            "gdec_mesh": gdec_mesh,
            "res": res,
        }

    # Strict monotonic error reduction under refinement
    for series_name, series in [
        ("u_r", err_ur),
        ("sigma_rr", err_srr),
        ("sigma_tt", err_stt),
        ("von_mises", err_vm),
    ]:
        assert series[1] < series[0] and series[2] < series[1], f"{assumption} {series_name} not monotonic: {series}"

    p_u, _, r2_u = fit_convergence_rate(hs, err_ur)
    p_srr, _, r2_srr = fit_convergence_rate(hs, err_srr)
    p_stt, _, r2_stt = fit_convergence_rate(hs, err_stt)
    p_vm, _, r2_vm = fit_convergence_rate(hs, err_vm)

    assert 1.85 <= p_u <= 2.15 and r2_u >= 0.99, f"{assumption} p_u={p_u:.4f}, R2={r2_u:.5f}"
    assert 0.85 <= p_srr <= 1.15 and r2_srr >= 0.99, f"{assumption} p_srr={p_srr:.4f}, R2={r2_srr:.5f}"
    assert 0.85 <= p_stt <= 1.15 and r2_stt >= 0.99, f"{assumption} p_stt={p_stt:.4f}, R2={r2_stt:.5f}"
    assert 0.85 <= p_vm <= 1.15 and r2_vm >= 0.99, f"{assumption} p_vm={p_vm:.4f}, R2={r2_vm:.5f}"

    assert err_ur[-1] < 0.0010
    assert err_srr[-1] < 0.050
    assert err_stt[-1] < 0.030
    assert err_vm[-1] < 0.035

    if assumption == "plane_strain":
        assert err_szz[1] < err_szz[0] and err_szz[2] < err_szz[1]
        p_szz, _, r2_szz = fit_convergence_rate(hs, err_szz)
        assert 0.85 <= p_szz <= 1.15 and r2_szz >= 0.99
        assert err_szz[-1] < 0.070

    # Fine-mesh nodal radial displacement and nodal von Mises check
    fine_mesh: GDECMesh = fine_data["gdec_mesh"]  # type: ignore[assignment]
    fine_res: PostprocessResult = fine_data["res"]  # type: ignore[assignment]
    p = fine_mesh.mesh.p
    r_nodes = np.hypot(p[0], p[1])
    th_nodes = np.arctan2(p[1], p[0])
    ur_nodes = fine_res.u_x * np.cos(th_nodes) + fine_res.u_y * np.sin(th_nodes)
    exact_nodes = _independent_lame_analytical(r_nodes, a, b, p_int, E, nu, assumption)

    max_rel_nodal_ur = float(np.max(np.abs(ur_nodes - exact_nodes["u_r"]) / exact_nodes["u_r"]))
    assert max_rel_nodal_ur < 0.0035

    nodal_vm_rel = float(
        np.linalg.norm(fine_res.nodal_von_mises - exact_nodes["von_mises"])
        / np.linalg.norm(exact_nodes["von_mises"])
    )
    assert nodal_vm_rel < 0.035


def test_lame_plane_strain_vs_plane_stress_physical_consistency():
    """Verify plane_strain exhibits stiffer radial response, non-zero sigma_zz, and lower von Mises than plane_stress."""
    _, _, res_stress = _solve_lame_quadrant_production("plane_stress", nr=16, ntheta=24)
    _, _, res_strain = _solve_lame_quadrant_production("plane_strain", nr=16, ntheta=24)

    assert np.all(res_stress.sigma_zz == 0.0)
    assert np.all(res_strain.sigma_zz > 0.0)
    assert res_strain.max_disp_magnitude < res_stress.max_disp_magnitude
    assert np.mean(res_strain.von_mises) < np.mean(res_stress.von_mises)


@pytest.mark.parametrize("assumption", ["plane_stress", "plane_strain"])
def test_production_mms_postprocess_plane_stress_and_plane_strain(assumption: str):
    """
    Verify end-to-end LinearElasticitySolver.solve() -> PostProcessor.process()
    on a smooth MMS over [0, 1]^2 for displacements, Cauchy stresses, sigma_zz, and von Mises.
    """
    E = 100.0e9
    nu = 0.3
    thickness = 0.02
    A = 1.0e-3
    B = 0.7e-3

    constitutive = ConstitutiveTensor.from_properties(
        E=E, nu=nu, assumption=assumption, thickness=thickness
    )
    solver = LinearElasticitySolver(constitutive)

    def body_force_fn(x):
        xx, yy = x[0], x[1]
        sxsy = np.sin(np.pi * xx) * np.sin(np.pi * yy)
        cxcy = np.cos(np.pi * xx) * np.cos(np.pi * yy)
        bx = (np.pi ** 2) * ((constitutive.c11 + constitutive.c33) * A * sxsy - (constitutive.c12 + constitutive.c33) * B * cxcy)
        by = (np.pi ** 2) * ((constitutive.c11 + constitutive.c33) * B * sxsy - (constitutive.c12 + constitutive.c33) * A * cxcy)
        return np.array([bx, by])

    fixed_bcs = [
        ("left", ["x", "y"]),
        ("right", ["x", "y"]),
        ("bottom", ["x", "y"]),
        ("top", ["x", "y"]),
    ]

    hs: List[float] = []
    err_disp: List[float] = []
    err_sxx: List[float] = []
    err_syy: List[float] = []
    err_txy: List[float] = []
    err_vm: List[float] = []
    err_szz: List[float] = []

    for N in (4, 8, 16, 32):
        gdec_mesh = GDECMesh.create_cantilever_mesh(width=1.0, height=1.0, nx=N + 1, ny=N + 1)
        sol = solver.solve(
            gdec_mesh=gdec_mesh,
            loads=[],
            fixed_boundaries=fixed_bcs,
            body_force_fn=body_force_fn,
            solve_adjoint=False,
        )
        assert sol.converged
        res = PostProcessor(constitutive).process(gdec_mesh, sol)

        # Continuous L2 displacement error reconstructed from PostprocessResult u_x, u_y
        u_reconstructed = np.empty(sol.basis.N, dtype=float)
        u_reconstructed[0::2] = res.u_x
        u_reconstructed[1::2] = res.u_y

        @skfem.Functional
        def disp_err_sq(w):
            xx, yy = w.x[0], w.x[1]
            ux_ex = A * np.sin(np.pi * xx) * np.sin(np.pi * yy)
            uy_ex = B * np.sin(np.pi * xx) * np.sin(np.pi * yy)
            return (w["u"][0] - ux_ex) ** 2 + (w["u"][1] - uy_ex) ** 2

        @skfem.Functional
        def disp_norm_sq(w):
            xx, yy = w.x[0], w.x[1]
            ux_ex = A * np.sin(np.pi * xx) * np.sin(np.pi * yy)
            uy_ex = B * np.sin(np.pi * xx) * np.sin(np.pi * yy)
            return ux_ex ** 2 + uy_ex ** 2

        disp_l2_rel = float(
            np.sqrt(
                skfem.asm(disp_err_sq, sol.basis, u=sol.basis.interpolate(u_reconstructed))
                / skfem.asm(disp_norm_sq, sol.basis)
            )
        )
        err_disp.append(disp_l2_rel)

        # Independent analytical stress components as functions of spatial coordinates x
        def _exact_stress_dict(x):
            xx, yy = x[0], x[1]
            dux_dx = A * np.pi * np.cos(np.pi * xx) * np.sin(np.pi * yy)
            dux_dy = A * np.pi * np.sin(np.pi * xx) * np.cos(np.pi * yy)
            duy_dx = B * np.pi * np.cos(np.pi * xx) * np.sin(np.pi * yy)
            duy_dy = B * np.pi * np.sin(np.pi * xx) * np.cos(np.pi * yy)

            if assumption == "plane_stress":
                c11 = E / (1.0 - nu**2)
                c12 = nu * c11
                c33 = E / (2.0 * (1.0 + nu))
                szz_val = np.zeros_like(xx)
            else:
                lam = (E * nu) / ((1.0 + nu) * (1.0 - 2.0 * nu))
                mu = E / (2.0 * (1.0 + nu))
                c11 = lam + 2.0 * mu
                c12 = lam
                c33 = mu
                szz_val = lam * (dux_dx + duy_dy)

            sxx_val = c11 * dux_dx + c12 * duy_dy
            syy_val = c12 * dux_dx + c11 * duy_dy
            txy_val = c33 * (dux_dy + duy_dx)
            vm_val = _independent_von_mises(sxx_val, syy_val, txy_val, szz_val)
            return {
                "sigma_xx": sxx_val,
                "sigma_yy": syy_val,
                "tau_xy": txy_val,
                "sigma_zz": szz_val,
                "von_mises": vm_val,
            }

        if assumption == "plane_stress":
            assert np.array_equal(res.sigma_zz, np.zeros(gdec_mesh.nelements, dtype=float))
        else:
            assert np.allclose(res.sigma_zz, nu * (res.sigma_xx + res.sigma_yy), rtol=1e-13, atol=1e-6)
            err_szz.append(_continuous_p0_rel_l2(gdec_mesh.mesh, res.sigma_zz, lambda x: _exact_stress_dict(x)["sigma_zz"]))

        hs.append(1.0 / N)
        err_sxx.append(_continuous_p0_rel_l2(gdec_mesh.mesh, res.sigma_xx, lambda x: _exact_stress_dict(x)["sigma_xx"]))
        err_syy.append(_continuous_p0_rel_l2(gdec_mesh.mesh, res.sigma_yy, lambda x: _exact_stress_dict(x)["sigma_yy"]))
        err_txy.append(_continuous_p0_rel_l2(gdec_mesh.mesh, res.tau_xy, lambda x: _exact_stress_dict(x)["tau_xy"]))
        err_vm.append(_continuous_p0_rel_l2(gdec_mesh.mesh, res.von_mises, lambda x: _exact_stress_dict(x)["von_mises"]))

    p_u, _, r2_u = fit_convergence_rate(hs, err_disp)
    p_sxx, _, r2_sxx = fit_convergence_rate(hs, err_sxx)
    p_syy, _, r2_syy = fit_convergence_rate(hs, err_syy)
    p_txy, _, r2_txy = fit_convergence_rate(hs, err_txy)
    p_vm, _, r2_vm = fit_convergence_rate(hs, err_vm)

    assert 1.85 <= p_u <= 2.15 and r2_u >= 0.99, f"{assumption} MMS p_u={p_u:.4f}, R2={r2_u:.5f}"
    assert 0.85 <= p_sxx <= 1.15 and r2_sxx >= 0.99, f"{assumption} MMS p_sxx={p_sxx:.4f}, R2={r2_sxx:.5f}"
    assert 0.85 <= p_syy <= 1.15 and r2_syy >= 0.99, f"{assumption} MMS p_syy={p_syy:.4f}, R2={r2_syy:.5f}"
    assert 0.85 <= p_txy <= 1.15 and r2_txy >= 0.99, f"{assumption} MMS p_txy={p_txy:.4f}, R2={r2_txy:.5f}"
    assert 0.85 <= p_vm <= 1.15 and r2_vm >= 0.99, f"{assumption} MMS p_vm={p_vm:.4f}, R2={r2_vm:.5f}"

    if assumption == "plane_strain":
        p_szz, _, r2_szz = fit_convergence_rate(hs, err_szz)
        assert 0.85 <= p_szz <= 1.15 and r2_szz >= 0.99, f"plane_strain MMS p_szz={p_szz:.4f}, R2={r2_szz:.5f}"
