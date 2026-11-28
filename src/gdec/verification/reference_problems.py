"""
Traceable reference-problem library for GDEC verification and validation (V&V).
Contains eight traceable reference problems with exact mathematical formulations,
boundary conditions, expected values, tolerances, literature citations, and limitations.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import math
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
import skfem
from skfem.models.elasticity import linear_elasticity, plane_stress

from gdec.fem.mesh import GDECMesh
from gdec.fem.elasticity import ConstitutiveTensor, FEMSolution, LinearElasticitySolver
from gdec.fem.postprocess import PostProcessor, PostprocessResult


@dataclass(frozen=True)
class ReferenceProblemSpec:
    """Specification of a traceable verification/validation problem."""
    problem_id: str
    name: str
    category: str  # 'numerical_verification', 'physical_validation', 'benchmark'
    source_reference: str
    governing_equations: str
    domain_description: str
    boundary_conditions: str
    expected_qoi_formula: str
    expected_order_h: Optional[float]
    expected_tolerance: str
    limitations: str
    cross_check_target: str


REFERENCE_PROBLEMS: Dict[str, ReferenceProblemSpec] = {
    "REF-01-PATCH-TEST": ReferenceProblemSpec(
        problem_id="REF-01-PATCH-TEST",
        name="Linear Displacement Constant Strain Patch Test",
        category="numerical_verification",
        source_reference="Irons & Razzaque (1972); Zienkiewicz & Taylor (6th ed., Vol 1)",
        governing_equations="div(sigma) = 0, sigma = C : eps, u = c1*x + c2*y + c0, v = d1*x + d2*y + d0",
        domain_description="Unit square [0, 1]^2 with intentionally distorted interior nodes",
        boundary_conditions="Exact linear displacement prescribed on all exterior boundaries",
        expected_qoi_formula="max |u_h - u_exact| == 0 to machine precision",
        expected_order_h=None,  # exact reproduction for degree p=1
        expected_tolerance="max_error <= 1e-11 m",
        limitations="2D linear elasticity, P1 triangular elements",
        cross_check_target="Analytical linear field; scikit-fem assembly",
    ),
    "REF-02-UNIAXIAL-TENSION": ReferenceProblemSpec(
        problem_id="REF-02-UNIAXIAL-TENSION",
        name="Uniform Uniaxial Tension Bar",
        category="physical_validation",
        source_reference="Timoshenko & Goodier, Theory of Elasticity (1970)",
        governing_equations="div(sigma) = 0, sigma_xx = sigma_0, sigma_yy = 0, sigma_xy = 0",
        domain_description="Rectangular bar [0, L] x [0, H] with L=4.0 m, H=1.0 m",
        boundary_conditions="Roller on left (u=0), center pinned (v=0), uniform normal traction t_x=sigma_0 on right",
        expected_qoi_formula="u_tip = sigma_0 * L / E, v(y) = -nu * sigma_0 * y / E",
        expected_order_h=None,  # exact reproduction for degree p=1
        expected_tolerance="relative_error <= 1e-10",
        limitations="Homogeneous isotropic material; plane stress",
        cross_check_target="Exact 1D/2D elasticity solution",
    ),
    "REF-03-TIMOSHENKO-CANTILEVER": ReferenceProblemSpec(
        problem_id="REF-03-TIMOSHENKO-CANTILEVER",
        name="Timoshenko Slender Cantilever Beam Bending",
        category="physical_validation",
        source_reference="Timoshenko & Goodier (1970), Section 35",
        governing_equations="div(sigma) = 0, plane stress elasticity with end shear load P",
        domain_description="Beam [0, L] x [-c, c] with L=4.0 m, depth D=2c=1.0 m, aspect ratio 4",
        boundary_conditions="Clamped kinematic root on left (x=0), parabolic shear traction on right (x=L)",
        expected_qoi_formula="v_tip = -(P*L^3)/(3*E*I) - (P*L*(4+5*nu))/(2*E*A*(1+nu))",
        expected_order_h=2.0,  # in L2 displacement norm under uniform refinement
        expected_tolerance="tip deflection within 1.5% on 65x33 mesh; converges from below",
        limitations="Shear-deformable 2D beam; P1 displacement formulation slightly stiff in bending",
        cross_check_target="Analytical Timoshenko 2D elasticity solution; scikit-fem reference",
    ),
    "REF-04-PURE-BENDING-MANUFACTURED": ReferenceProblemSpec(
        problem_id="REF-04-PURE-BENDING-MANUFACTURED",
        name="Exact Quadratic Displacement Pure Bending (MMS)",
        category="numerical_verification",
        source_reference="Szabo & Babuska, Finite Element Analysis (1991)",
        governing_equations="div(sigma) = 0 with u = -(M/(E*I))*x*y, v = (M/(2*E*I))*(x^2 + nu*y^2)",
        domain_description="Square or rectangular domain [0, 2] x [0, 1]",
        boundary_conditions="Exact quadratic Dirichlet displacement prescribed on all 4 boundaries",
        expected_qoi_formula="u_exact(x,y) and v_exact(x,y)",
        expected_order_h=2.0,  # L2 displacement error rate
        expected_tolerance="observed order p_obs in [1.85, 2.15] in L2 norm",
        limitations="Smooth harmonic displacement field; manufactured solution",
        cross_check_target="Closed-form manufactured displacement field",
    ),
    "REF-05-LAME-CYLINDER": ReferenceProblemSpec(
        problem_id="REF-05-LAME-CYLINDER",
        name="Lame Pressurized Thick Cylinder (Annulus)",
        category="physical_validation",
        source_reference="Lame (1852); Sadd, Elasticity: Theory, Applications, and Numerics (2020)",
        governing_equations="Radial equilibrium d(sigma_r)/dr + (sigma_r - sigma_theta)/r = 0",
        domain_description="Quadrant of thick cylinder a <= r <= b (a=1.0 m, b=2.0 m) in first quadrant",
        boundary_conditions="Internal pressure P_int on r=a, zero traction on r=b, symmetry rollers on x=0 and y=0",
        expected_qoi_formula="Plane stress: u_r(r) = (P_int*a^2/(E*(b^2-a^2)))*((1-nu)*r + (1+nu)*b^2/r); Plane strain: u_r(r) = ((1+nu)*P_int*a^2/(E*(b^2-a^2)))*((1-2*nu)*r + b^2/r)",
        expected_order_h=2.0,
        expected_tolerance="Observed area-weighted discrete centroid error orders p_u in [1.85, 2.15], p_sigma in [0.85, 1.15]; max relative nodal displacement error <= 0.35%",
        limitations="Curved boundary discretized with linear chord facets; error norms are discrete area-weighted centroid-sampled L2 approximations rather than continuously integrated finite-element L2 function space norms. Full analytical displacement and stress profiles (sigma_rr, sigma_theta, sigma_zz) verified for both plane stress and plane strain.",
        cross_check_target="Authoritative closed-form Lame radial profiles; dual plane stress and plane strain FEM solves",
    ),
    "REF-06-PLATE-HOLE-KIRSCH": ReferenceProblemSpec(
        problem_id="REF-06-PLATE-HOLE-KIRSCH",
        name="Kirsch Infinite Plate with Circular Hole (Stress Concentration)",
        category="physical_validation",
        source_reference="Kirsch (1898); Pilkey, Peterson's Stress Concentration Factors (2008)",
        governing_equations="Plane stress elastostatics with circular hole of radius a under far-field tension sigma_inf",
        domain_description="Quarter-annulus / quadrant with hole radius a at origin, far-field radius b >> a",
        boundary_conditions="Symmetry on x=0 (u=0) and y=0 (v=0), far-field Kirsch traction on outer boundary r=b, traction-free hole r=a",
        expected_qoi_formula="Peak circumferential stress sigma_theta(a, pi/2) == sigma_xx(0, a) == 3.0 * sigma_inf; K_t = sigma_theta / sigma_inf == 3.0",
        expected_order_h=1.0,  # stress recovery convergence order in patch
        expected_tolerance="Mesh refinement series demonstrates K_t -> 3.000 monotonically with relative error <= 0.10% on fine mesh under area-weighted one-ring patch recovery",
        limitations="Piecewise linear approximation of circular cavity; area-weighted one-ring patch stress recovery at hole boundary (0, a) where theta=pi/2 aligns sigma_theta with sigma_xx. GDEC production LinearElasticitySolver is currently coupled to rectangular GDECMesh, so production solver defect sensitivity on Kirsch geometry is open/deferred to future arbitrary-mesh integration.",
        cross_check_target="Classical Kirsch analytical solution; mesh-refinement series, input traction sensitivity, and reference model constitutive formulation sensitivity",
    ),
    "REF-07-L-SHAPED-DOMAIN-SINGULAR": ReferenceProblemSpec(
        problem_id="REF-07-L-SHAPED-DOMAIN-SINGULAR",
        name="L-Shaped Domain Re-Entrant Corner Singularity",
        category="numerical_verification",
        source_reference="Babuska & Rheinboldt (1978); Williams (1952); Verfurth (1996)",
        governing_equations="div(sigma) = 0 on [-1, 1]^2 \\ (0, 1] x [0, 1] with re-entrant corner (3*pi/2); Mode I corner singularity",
        domain_description="L-shaped polygon with interior re-entrant corner at (0,0)",
        boundary_conditions="Clamped root on top (y=1), shear traction on right (x=1)",
        expected_qoi_formula="Mode I singularity exponent lambda approx 0.54448 (Williams root); asymptotic energy defect O(h^(2*lambda)) ~ O(h^1.089)",
        expected_order_h=0.544,  # theoretical singularity exponent
        expected_tolerance="Strain energy strictly monotonic from below; energy increment reduction strictly monotonic; observed rate lambda_obs in [0.45, 0.75] < 1.0",
        limitations="Singular corner derivative; pre-asymptotic uniform meshes contain both singular corner and regular bulk energy components",
        cross_check_target="Williams Mode I analytical singularity; monotonic strain energy convergence and rate degradation",
    ),
    "REF-08-RIGID-BODY-NULLSPACE": ReferenceProblemSpec(
        problem_id="REF-08-RIGID-BODY-NULLSPACE",
        name="Unconstrained Stiffness Matrix Nullspace Multiplicity",
        category="numerical_verification",
        source_reference="Bathe, Finite Element Procedures (1996)",
        governing_equations="K u_0 = 0 for rigid body motions (2 translations, 1 in-plane rotation)",
        domain_description="2D non-degenerate domain with free boundaries",
        boundary_conditions="Zero Dirichlet boundary conditions (completely unconstrained)",
        expected_qoi_formula="dim(null(K)) == 3, lambda_1 = lambda_2 = lambda_3 == 0.0",
        expected_order_h=None,
        expected_tolerance="lambda_3 <= 1e-12 * lambda_max, lambda_4 > 0.0",
        limitations="2D planar mechanics; 3 rigid body degrees of freedom",
        cross_check_target="Spectral nullity via dense/sparse ARPACK eigensolver",
    ),
}


def get_reference_problem(problem_id: str) -> ReferenceProblemSpec:
    """Retrieve specifications for a reference problem by ID."""
    if problem_id not in REFERENCE_PROBLEMS:
        raise KeyError(f"Unknown reference problem ID: '{problem_id}'. Valid IDs: {list(REFERENCE_PROBLEMS.keys())}")
    return REFERENCE_PROBLEMS[problem_id]


def list_reference_problems() -> List[ReferenceProblemSpec]:
    """Return all traceable reference problems in order."""
    return list(REFERENCE_PROBLEMS.values())


# =============================================================================
# Authoritative Closed-Form Benchmark Reference Solutions
# =============================================================================

def lame_cylinder_analytical_plane_stress(
    r: np.ndarray,
    a: float,
    b: float,
    P_int: float,
    E: float,
    nu: float,
) -> Dict[str, np.ndarray]:
    """
    Authoritative closed-form solution for thick cylinder under internal pressure in Plane Stress.
    r: radial evaluation coordinates (a <= r <= b)
    Returns dictionary with radial displacement u_r, radial stress sigma_rr, and hoop stress sigma_tt.
    """
    r_arr = np.asarray(r, dtype=float)
    denom = E * (b**2 - a**2)
    u_r = (P_int * a**2 / denom) * ((1.0 - nu) * r_arr + (1.0 + nu) * b**2 / r_arr)
    s_rr = (P_int * a**2 / (b**2 - a**2)) * (1.0 - b**2 / r_arr**2)
    s_tt = (P_int * a**2 / (b**2 - a**2)) * (1.0 + b**2 / r_arr**2)
    s_zz = np.zeros_like(r_arr)
    return {"u_r": u_r, "sigma_rr": s_rr, "sigma_tt": s_tt, "sigma_zz": s_zz}


def lame_cylinder_analytical_plane_strain(
    r: np.ndarray,
    a: float,
    b: float,
    P_int: float,
    E: float,
    nu: float,
) -> Dict[str, np.ndarray]:
    """
    Authoritative closed-form solution for thick cylinder under internal pressure in Plane Strain.
    r: radial evaluation coordinates (a <= r <= b)
    Returns dictionary with radial displacement u_r, radial stress sigma_rr, hoop stress sigma_tt, and axial stress sigma_zz.
    """
    r_arr = np.asarray(r, dtype=float)
    denom = E * (b**2 - a**2)
    u_r = ((1.0 + nu) * P_int * a**2 / denom) * ((1.0 - 2.0 * nu) * r_arr + b**2 / r_arr)
    s_rr = (P_int * a**2 / (b**2 - a**2)) * (1.0 - b**2 / r_arr**2)
    s_tt = (P_int * a**2 / (b**2 - a**2)) * (1.0 + b**2 / r_arr**2)
    s_zz = (2.0 * nu * P_int * a**2 / (b**2 - a**2)) * np.ones_like(r_arr)
    return {"u_r": u_r, "sigma_rr": s_rr, "sigma_tt": s_tt, "sigma_zz": s_zz}


def kirsch_plate_hole_analytical(
    r: np.ndarray,
    theta: np.ndarray,
    a: float,
    sigma_inf: float,
) -> Dict[str, np.ndarray]:
    """
    Authoritative Kirsch solution for infinite plate with circular hole under uniaxial tension.
    r: radial distance from center of hole (r >= a)
    theta: angle from axis of far-field tension (radians)
    Returns sigma_rr, sigma_tt, sigma_rth, and peak stress concentration factor Kt = 3.0 at (r=a, theta=pi/2).
    """
    r_arr = np.asarray(r, dtype=float)
    th_arr = np.asarray(theta, dtype=float)
    a2_r2 = (a / r_arr) ** 2
    a4_r4 = a2_r2 ** 2

    s_rr = (sigma_inf / 2.0) * (1.0 - a2_r2) + (sigma_inf / 2.0) * (1.0 - 4.0 * a2_r2 + 3.0 * a4_r4) * np.cos(2.0 * th_arr)
    s_tt = (sigma_inf / 2.0) * (1.0 + a2_r2) - (sigma_inf / 2.0) * (1.0 + 3.0 * a4_r4) * np.cos(2.0 * th_arr)
    s_rth = -(sigma_inf / 2.0) * (1.0 + 2.0 * a2_r2 - 3.0 * a4_r4) * np.sin(2.0 * th_arr)

    return {"sigma_rr": s_rr, "sigma_tt": s_tt, "sigma_rth": s_rth, "Kt_exact": 3.0}


@dataclass(frozen=True)
class KirschGeometricError:
    """Straight-sided P1 geometric approximation error metrics on a quarter-annulus mesh."""
    area_exact: float
    area_discrete: float
    area_rel_error: float
    inner_arc_exact: float
    inner_arc_discrete: float
    inner_arc_rel_error: float
    outer_arc_exact: float
    outer_arc_discrete: float
    outer_arc_rel_error: float
    inner_sagitta: float
    outer_sagitta: float
    outer_traction_load_rel_diff: float


@dataclass
class KirschSolveResult:
    """Full result of a production-path REF-06 Kirsch quarter-annulus FEM solve."""
    gdec_mesh: GDECMesh
    constitutive: ConstitutiveTensor
    fem_solution: FEMSolution
    postprocess: PostprocessResult
    nr: int
    ntheta: int
    h_char: float
    outer_facets: np.ndarray
    inner_facets: np.ndarray
    top_hole_node: int
    bottom_hole_node: int
    top_one_ring_elems: np.ndarray
    bottom_one_ring_elems: np.ndarray
    top_spr_elems: np.ndarray
    bottom_spr_elems: np.ndarray
    kt_tensile_one_ring: float
    kt_tensile_spr: float
    kt_compressive_one_ring: float
    kt_compressive_spr: float
    disp_l2_rel_error: float
    disp_nodal_l2_rel_error: float
    disp_max_rel_error: float
    stress_rr_l2_rel_error: float
    stress_tt_l2_rel_error: float
    stress_rth_l2_rel_error: float
    stress_vm_l2_rel_error: float
    geometric_error: KirschGeometricError


class KirschBenchmark:
    """
    Production-path REF-06 Kirsch plate-with-hole benchmark driver.

    Executes the REF-06 quarter-annulus problem through GDEC's production FEM
    components (`GDECMesh`, `ConstitutiveTensor`, `LinearElasticitySolver.assemble_stiffness`,
    `FEMSolution`, and `PostProcessor.process`) with:
      1. Exact outer/inner facet selection using `mesh.boundary_facets()` and a
         vertex-radius predicate (eliminating the 96x128 interior-facet leakage bug).
      2. Mirror-symmetric diagonal triangulation across theta = pi/4 so both
         hole crowns (0, a) and (a, 0) touch >= 2 elements (fixing the degenerate
         1-triangle patch at (0, a)), plus multi-element SPR recovery.
      3. Consistent constitutive assumption (`plane_stress` or `plane_strain`)
         across stiffness assembly and stress recovery.
      4. Explicit quantification of straight-sided P1 geometric approximation error.
    """

    def __init__(
        self,
        a: float = 1.0,
        b: float = 5.0,
        E: float = 200.0e9,
        nu: float = 0.3,
        sigma_inf: float = 10.0e6,
        assumption: str = "plane_stress",
        thickness: float = 1.0,
    ):
        if a <= 0.0 or b <= a:
            raise ValueError(f"Require 0 < a < b, got a={a}, b={b}")
        if assumption not in ("plane_stress", "plane_strain"):
            raise ValueError(f"Unsupported assumption '{assumption}'; expected 'plane_stress' or 'plane_strain'")
        self.a = float(a)
        self.b = float(b)
        self.E = float(E)
        self.nu = float(nu)
        self.sigma_inf = float(sigma_inf)
        self.assumption = assumption
        self.thickness = float(thickness)

    def analytical_displacement(
        self,
        x: np.ndarray,
        y: np.ndarray,
        assumption: Optional[str] = None,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Exact closed-form Kirsch displacement field (u_x, u_y) in meters."""
        assump = assumption or self.assumption
        if assump == "plane_stress":
            kappa = (3.0 - self.nu) / (1.0 + self.nu)
        elif assump == "plane_strain":
            kappa = 3.0 - 4.0 * self.nu
        else:
            raise ValueError(f"Unsupported assumption '{assump}'")

        x_arr = np.asarray(x, dtype=float)
        y_arr = np.asarray(y, dtype=float)
        r = np.hypot(x_arr, y_arr)
        th = np.arctan2(y_arr, x_arr)
        mu = self.E / (2.0 * (1.0 + self.nu))
        pref = self.sigma_inf * self.a / (8.0 * mu)

        a_r = self.a / r
        r_a = r / self.a
        u_r = pref * (
            r_a * (kappa - 1.0)
            + 2.0 * a_r
            + (2.0 * r_a + 2.0 * (kappa + 1.0) * a_r - 2.0 * a_r**3) * np.cos(2.0 * th)
        )
        u_th = -pref * (
            2.0 * r_a + 2.0 * (kappa - 1.0) * a_r + 2.0 * a_r**3
        ) * np.sin(2.0 * th)

        cos_t = np.cos(th)
        sin_t = np.sin(th)
        u_x = u_r * cos_t - u_th * sin_t
        u_y = u_r * sin_t + u_th * cos_t
        return u_x, u_y

    def analytical_stress_cartesian(
        self, x: np.ndarray, y: np.ndarray
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Exact closed-form Kirsch Cartesian stresses (sigma_xx, sigma_yy, tau_xy)."""
        x_arr = np.asarray(x, dtype=float)
        y_arr = np.asarray(y, dtype=float)
        r = np.hypot(x_arr, y_arr)
        th = np.arctan2(y_arr, x_arr)
        polar = kirsch_plate_hole_analytical(r, th, self.a, self.sigma_inf)
        s_rr = polar["sigma_rr"]
        s_tt = polar["sigma_tt"]
        s_rth = polar["sigma_rth"]
        cos_t = np.cos(th)
        sin_t = np.sin(th)
        s_xx = s_rr * cos_t**2 + s_tt * sin_t**2 - 2.0 * s_rth * sin_t * cos_t
        s_yy = s_rr * sin_t**2 + s_tt * cos_t**2 + 2.0 * s_rth * sin_t * cos_t
        tau_xy = (s_rr - s_tt) * sin_t * cos_t + s_rth * (cos_t**2 - sin_t**2)
        return s_xx, s_yy, tau_xy

    def analytical_von_mises(
        self,
        x: np.ndarray,
        y: np.ndarray,
        assumption: Optional[str] = None,
    ) -> np.ndarray:
        """Exact closed-form 3D von Mises stress consistent with constitutive assumption."""
        assump = assumption or self.assumption
        s_xx, s_yy, tau_xy = self.analytical_stress_cartesian(x, y)
        if assump == "plane_strain":
            s_zz = self.nu * (s_xx + s_yy)
        elif assump == "plane_stress":
            s_zz = np.zeros_like(s_xx)
        else:
            raise ValueError(f"Unsupported assumption '{assump}'")
        vm_sq = 0.5 * ((s_xx - s_yy) ** 2 + (s_yy - s_zz) ** 2 + (s_zz - s_xx) ** 2) + 3.0 * tau_xy**2
        return np.sqrt(np.maximum(vm_sq, 0.0))

    def build_graded_quarter_annulus(
        self, nr: int, ntheta: int, *, symmetric_diagonals: bool = True
    ) -> GDECMesh:
        """
        Build a radially graded quarter-annulus P1 mesh wrapped in GDECMesh.

        When `symmetric_diagonals=True`, quad cells are split symmetrically across
        theta = pi/4 so both (0, a) and (a, 0) belong to 2 triangles rather than
        the degenerate 1-triangle patch produced by uniform init_tensor diagonals.
        """
        if nr < 2 or ntheta < 2:
            raise ValueError(f"Require nr >= 2 and ntheta >= 2, got nr={nr}, ntheta={ntheta}")
        r_vals = np.geomspace(self.a, self.b, nr + 1)
        th_vals = np.linspace(0.0, np.pi / 2.0, ntheta + 1)

        if not symmetric_diagonals:
            grid = skfem.MeshTri.init_tensor(r_vals, th_vals)
            x = grid.p[0] * np.cos(grid.p[1])
            y = grid.p[0] * np.sin(grid.p[1])
            x[np.isclose(grid.p[1], np.pi / 2.0, atol=1e-14)] = 0.0
            y[np.isclose(grid.p[1], 0.0, atol=1e-14)] = 0.0
            skm = skfem.MeshTri(np.vstack([x, y]), grid.t)
            return GDECMesh(skm, width=self.b, height=self.b)

        rr, tt = np.meshgrid(r_vals, th_vals, indexing="ij")
        x = (rr * np.cos(tt)).ravel()
        y = (rr * np.sin(tt)).ravel()
        x[np.isclose(tt.ravel(), np.pi / 2.0, atol=1e-14)] = 0.0
        y[np.isclose(tt.ravel(), 0.0, atol=1e-14)] = 0.0
        p = np.vstack([x, y])

        stride = ntheta + 1
        tris: List[List[int]] = []
        mid_j = ntheta // 2
        for i in range(nr):
            for j in range(ntheta):
                n00 = i * stride + j
                n10 = (i + 1) * stride + j
                n01 = i * stride + (j + 1)
                n11 = (i + 1) * stride + (j + 1)
                if j < mid_j:
                    tris.append([n00, n10, n11])
                    tris.append([n00, n11, n01])
                else:
                    tris.append([n00, n10, n01])
                    tris.append([n10, n11, n01])
        skm = skfem.MeshTri(
            np.ascontiguousarray(p),
            np.ascontiguousarray(np.array(tris, dtype=np.int64).T),
        )
        return GDECMesh(skm, width=self.b, height=self.b)

    @staticmethod
    def select_radial_boundary_facets(
        gdec_mesh: GDECMesh, radius: float, tol: Optional[float] = None
    ) -> np.ndarray:
        """
        Select boundary facets whose BOTH vertices lie on the circle r = radius.

        Restricting to `mesh.boundary_facets()` and testing vertex radii avoids
        interior-facet and symmetry-facet leakage on fine meshes such as 96x128.
        """
        mesh = gdec_mesh.mesh
        bnd_facets = mesh.boundary_facets()
        facet_verts = mesh.facets[:, bnd_facets]
        r_verts = np.hypot(mesh.p[0, facet_verts], mesh.p[1, facet_verts])
        atol = (1.0e-10 * max(1.0, float(radius))) if tol is None else float(tol)
        mask = np.all(np.isclose(r_verts, float(radius), rtol=0.0, atol=atol), axis=0)
        return bnd_facets[mask]

    @staticmethod
    def _collect_k_ring_elements(mesh: skfem.MeshTri, node_idx: int, rings: int) -> np.ndarray:
        """Collect element indices in the k-ring topological neighborhood of `node_idx`."""
        nodes_set = {int(node_idx)}
        elems = np.array([], dtype=int)
        for _ in range(max(1, rings)):
            mask = np.any(np.isin(mesh.t, list(nodes_set)), axis=0)
            elems = np.where(mask)[0]
            nodes_set.update(mesh.t[:, elems].ravel().tolist())
        return elems

    @staticmethod
    def _recover_one_ring(
        gdec_mesh: GDECMesh, elem_field: np.ndarray, elems: np.ndarray
    ) -> float:
        """Area-weighted average of an element-wise field over `elems`."""
        areas = gdec_mesh.element_areas[elems]
        return float(np.sum(areas * elem_field[elems]) / np.sum(areas))

    @staticmethod
    def _recover_spr_linear(
        gdec_mesh: GDECMesh, elem_field: np.ndarray, node_idx: int, elems: np.ndarray
    ) -> float:
        """
        Superconvergent Patch Recovery (linear polynomial least-squares fit) at `node_idx`
        using centroid samples over a multi-element patch `elems`.
        """
        mesh = gdec_mesh.mesh
        xc, yc = gdec_mesh.element_centroids[:, elems]
        x0, y0 = mesh.p[:, node_idx]
        dx = xc - x0
        dy = yc - y0
        scale = max(float(np.max(np.hypot(dx, dy))), 1.0e-12)
        w = np.sqrt(gdec_mesh.element_areas[elems])
        A = np.column_stack([np.ones_like(dx), dx / scale, dy / scale]) * w[:, None]
        rhs = elem_field[elems] * w
        coeffs, *_ = np.linalg.lstsq(A, rhs, rcond=None)
        return float(coeffs[0])

    def _assemble_outer_traction(
        self,
        gdec_mesh: GDECMesh,
        solver: LinearElasticitySolver,
        outer_facets: np.ndarray,
        *,
        traction_scale: float,
        traction_mode: str,
    ) -> np.ndarray:
        """Assemble outer-arc Neumann traction load vector scaled by constitutive thickness."""
        fb_outer = skfem.FacetBasis(gdec_mesh.mesh, solver.element, facets=outer_facets)
        thickness = solver.c.thickness
        a = self.a
        b = self.b
        sigma_inf = self.sigma_inf

        if traction_mode == "chord_consistent":
            @skfem.LinearForm
            def outer_traction_form(v, w):
                r_q = np.hypot(w.x[0], w.x[1])
                th = np.arctan2(w.x[1], w.x[0])
                tr = kirsch_plate_hole_analytical(r_q, th, a, sigma_inf)
                cos_t = np.cos(th)
                sin_t = np.sin(th)
                s_xx = tr["sigma_rr"] * cos_t**2 + tr["sigma_tt"] * sin_t**2 - 2.0 * tr["sigma_rth"] * sin_t * cos_t
                s_yy = tr["sigma_rr"] * sin_t**2 + tr["sigma_tt"] * cos_t**2 + 2.0 * tr["sigma_rth"] * sin_t * cos_t
                s_xy = (tr["sigma_rr"] - tr["sigma_tt"]) * sin_t * cos_t + tr["sigma_rth"] * (cos_t**2 - sin_t**2)
                tx = traction_scale * (s_xx * w.n[0] + s_xy * w.n[1])
                ty = traction_scale * (s_xy * w.n[0] + s_yy * w.n[1])
                return thickness * (tx * v[0] + ty * v[1])
        elif traction_mode == "nominal_arc":
            @skfem.LinearForm
            def outer_traction_form(v, w):
                th = np.arctan2(w.x[1], w.x[0])
                tr = kirsch_plate_hole_analytical(b, th, a, sigma_inf)
                tx = traction_scale * (tr["sigma_rr"] * np.cos(th) - tr["sigma_rth"] * np.sin(th))
                ty = traction_scale * (tr["sigma_rr"] * np.sin(th) + tr["sigma_rth"] * np.cos(th))
                return thickness * (tx * v[0] + ty * v[1])
        else:
            raise ValueError(f"Unknown traction_mode '{traction_mode}'; expected 'chord_consistent' or 'nominal_arc'")

        return skfem.asm(outer_traction_form, fb_outer)

    def _compute_geometric_error(
        self,
        gdec_mesh: GDECMesh,
        ntheta: int,
        inner_facets: np.ndarray,
        outer_facets: np.ndarray,
        f_chord: np.ndarray,
        f_nominal: np.ndarray,
    ) -> KirschGeometricError:
        """Compute exact straight-sided P1 geometric approximation metrics."""
        mesh = gdec_mesh.mesh
        area_exact = 0.25 * math.pi * (self.b**2 - self.a**2)
        area_discrete = float(np.sum(gdec_mesh.element_areas))
        area_rel_error = abs(area_discrete - area_exact) / area_exact

        def facet_arc_length(facets: np.ndarray) -> float:
            verts = mesh.facets[:, facets]
            dx = mesh.p[0, verts[1]] - mesh.p[0, verts[0]]
            dy = mesh.p[1, verts[1]] - mesh.p[1, verts[0]]
            return float(np.sum(np.hypot(dx, dy)))

        inner_arc_exact = 0.5 * math.pi * self.a
        inner_arc_discrete = facet_arc_length(inner_facets)
        inner_arc_rel_error = abs(inner_arc_discrete - inner_arc_exact) / inner_arc_exact

        outer_arc_exact = 0.5 * math.pi * self.b
        outer_arc_discrete = facet_arc_length(outer_facets)
        outer_arc_rel_error = abs(outer_arc_discrete - outer_arc_exact) / outer_arc_exact

        dtheta = (0.5 * math.pi) / float(ntheta)
        sagitta_factor = 1.0 - math.cos(0.5 * dtheta)
        inner_sagitta = self.a * sagitta_factor
        outer_sagitta = self.b * sagitta_factor

        f_norm = max(float(np.linalg.norm(f_chord)), 1.0e-30)
        outer_traction_load_rel_diff = float(np.linalg.norm(f_chord - f_nominal)) / f_norm

        return KirschGeometricError(
            area_exact=area_exact,
            area_discrete=area_discrete,
            area_rel_error=area_rel_error,
            inner_arc_exact=inner_arc_exact,
            inner_arc_discrete=inner_arc_discrete,
            inner_arc_rel_error=inner_arc_rel_error,
            outer_arc_exact=outer_arc_exact,
            outer_arc_discrete=outer_arc_discrete,
            outer_arc_rel_error=outer_arc_rel_error,
            inner_sagitta=inner_sagitta,
            outer_sagitta=outer_sagitta,
            outer_traction_load_rel_diff=outer_traction_load_rel_diff,
        )

    def solve(
        self,
        nr: int,
        ntheta: int,
        *,
        traction_scale: float = 1.0,
        traction_mode: str = "chord_consistent",
        assembly_assumption: Optional[str] = None,
        postprocess_assumption: Optional[str] = None,
        symmetric_diagonals: bool = True,
        spr_rings: int = 2,
    ) -> KirschSolveResult:
        """
        Solve REF-06 Kirsch on a graded `(nr, ntheta)` quarter-annulus mesh using
        production `ConstitutiveTensor`, `LinearElasticitySolver.assemble_stiffness`,
        and `PostProcessor.process`.
        """
        asm_assump = assembly_assumption or self.assumption
        post_assump = postprocess_assumption or self.assumption

        gdec_mesh = self.build_graded_quarter_annulus(nr, ntheta, symmetric_diagonals=symmetric_diagonals)
        mesh = gdec_mesh.mesh

        c_asm = ConstitutiveTensor.from_properties(self.E, self.nu, assumption=asm_assump, thickness=self.thickness)
        c_post = ConstitutiveTensor.from_properties(self.E, self.nu, assumption=post_assump, thickness=self.thickness)

        solver = LinearElasticitySolver(c_asm)
        basis = solver.create_basis(gdec_mesh)
        K = solver.assemble_stiffness(basis)

        outer_facets = self.select_radial_boundary_facets(gdec_mesh, self.b)
        inner_facets = self.select_radial_boundary_facets(gdec_mesh, self.a)

        f_chord = self._assemble_outer_traction(
            gdec_mesh, solver, outer_facets, traction_scale=traction_scale, traction_mode="chord_consistent"
        )
        f_nominal = self._assemble_outer_traction(
            gdec_mesh, solver, outer_facets, traction_scale=traction_scale, traction_mode="nominal_arc"
        )
        f = f_chord if traction_mode == "chord_consistent" else f_nominal

        bottom_nodes = np.where(np.isclose(mesh.p[1], 0.0, rtol=0.0, atol=1.0e-12 * max(1.0, self.b)))[0]
        left_nodes = np.where(np.isclose(mesh.p[0], 0.0, rtol=0.0, atol=1.0e-12 * max(1.0, self.b)))[0]
        dofs_fixed = np.unique(
            np.concatenate([basis.nodal_dofs[1, bottom_nodes], basis.nodal_dofs[0, left_nodes]])
        )

        K_free, f_free, u_full, free_idx = skfem.condense(K, f, D=dofs_fixed)
        solve_fac = spla.factorized(K_free.tocsc())
        u_free = solve_fac(f_free)
        u = u_full.copy()
        u[free_idx] = u_free

        f_free_norm = max(float(np.linalg.norm(f_free)), 1.0e-15)
        primal_rel_res = float(np.linalg.norm(f_free - K_free.dot(u_free))) / f_free_norm

        g_zero = np.zeros(basis.N, dtype=float)
        fem_sol = FEMSolution(
            u=u,
            z=None,
            K=K,
            f=f,
            g=g_zero,
            dofs_fixed=dofs_fixed,
            basis=basis,
            qoi=0.0,
            qoi_mm=0.0,
            factorization_reused=False,
            solver_backend="direct",
            converged=True,
            primal_converged=True,
            adjoint_converged=True,
            primal_relative_residual=primal_rel_res,
            termination_reason="direct_solve_success",
        )

        postprocess = PostProcessor(c_post).process(gdec_mesh, fem_sol)

        top_hole_node = int(left_nodes[np.argmin(np.abs(mesh.p[1, left_nodes] - self.a))])
        bottom_hole_node = int(bottom_nodes[np.argmin(np.abs(mesh.p[0, bottom_nodes] - self.a))])

        top_one_ring = self._collect_k_ring_elements(mesh, top_hole_node, rings=1)
        bot_one_ring = self._collect_k_ring_elements(mesh, bottom_hole_node, rings=1)
        top_spr = self._collect_k_ring_elements(mesh, top_hole_node, rings=spr_rings)
        bot_spr = self._collect_k_ring_elements(mesh, bottom_hole_node, rings=spr_rings)

        kt_tensile_one_ring = self._recover_one_ring(gdec_mesh, postprocess.sigma_xx, top_one_ring) / self.sigma_inf
        kt_tensile_spr = self._recover_spr_linear(gdec_mesh, postprocess.sigma_xx, top_hole_node, top_spr) / self.sigma_inf
        kt_compressive_one_ring = self._recover_one_ring(gdec_mesh, postprocess.sigma_yy, bot_one_ring) / self.sigma_inf
        kt_compressive_spr = self._recover_spr_linear(gdec_mesh, postprocess.sigma_yy, bottom_hole_node, bot_spr) / self.sigma_inf

        # Continuous L2 displacement error against exact Kirsch field (consistent with assembly assumption)
        @skfem.Functional
        def disp_err_sq_form(w):
            ux_e, uy_e = self.analytical_displacement(w.x[0], w.x[1], assumption=asm_assump)
            return (w["u"][0] - ux_e) ** 2 + (w["u"][1] - uy_e) ** 2

        @skfem.Functional
        def disp_ref_sq_form(w):
            ux_e, uy_e = self.analytical_displacement(w.x[0], w.x[1], assumption=asm_assump)
            return ux_e**2 + uy_e**2

        disp_l2_rel_error = float(
            np.sqrt(skfem.asm(disp_err_sq_form, basis, u=basis.interpolate(u)))
            / np.sqrt(skfem.asm(disp_ref_sq_form, basis))
        )

        ux_ex_n, uy_ex_n = self.analytical_displacement(mesh.p[0], mesh.p[1], assumption=asm_assump)
        dux = postprocess.u_x - ux_ex_n
        duy = postprocess.u_y - uy_ex_n
        disp_nodal_l2_rel_error = float(
            np.sqrt(np.sum(dux**2 + duy**2)) / np.sqrt(np.sum(ux_ex_n**2 + uy_ex_n**2))
        )
        disp_max_rel_error = float(
            np.max(np.hypot(dux, duy)) / np.max(np.hypot(ux_ex_n, uy_ex_n))
        )

        # Area-weighted centroid-sampled domain stress L2 errors
        xc, yc = gdec_mesh.element_centroids
        rc = np.hypot(xc, yc)
        thc = np.arctan2(yc, xc)
        ex_c = kirsch_plate_hole_analytical(rc, thc, self.a, self.sigma_inf)
        cos_t = np.cos(thc)
        sin_t = np.sin(thc)
        s_rr = postprocess.sigma_xx * cos_t**2 + postprocess.sigma_yy * sin_t**2 + 2.0 * postprocess.tau_xy * sin_t * cos_t
        s_tt = postprocess.sigma_xx * sin_t**2 + postprocess.sigma_yy * cos_t**2 - 2.0 * postprocess.tau_xy * sin_t * cos_t
        s_rth = (postprocess.sigma_yy - postprocess.sigma_xx) * sin_t * cos_t + postprocess.tau_xy * (cos_t**2 - sin_t**2)
        vm_ex = self.analytical_von_mises(xc, yc, assumption=post_assump)

        w_area = gdec_mesh.element_areas / np.sum(gdec_mesh.element_areas)

        def area_l2_rel(num: np.ndarray, ref: np.ndarray) -> float:
            return float(np.sqrt(np.sum(w_area * (num - ref) ** 2)) / np.sqrt(np.sum(w_area * ref**2)))

        stress_rr_l2_rel_error = area_l2_rel(s_rr, ex_c["sigma_rr"])
        stress_tt_l2_rel_error = area_l2_rel(s_tt, ex_c["sigma_tt"])
        stress_rth_l2_rel_error = area_l2_rel(s_rth, ex_c["sigma_rth"])
        stress_vm_l2_rel_error = area_l2_rel(postprocess.von_mises, vm_ex)

        geometric_error = self._compute_geometric_error(
            gdec_mesh, ntheta, inner_facets, outer_facets, f_chord, f_nominal
        )

        return KirschSolveResult(
            gdec_mesh=gdec_mesh,
            constitutive=c_post,
            fem_solution=fem_sol,
            postprocess=postprocess,
            nr=nr,
            ntheta=ntheta,
            h_char=1.0 / float(nr),
            outer_facets=outer_facets,
            inner_facets=inner_facets,
            top_hole_node=top_hole_node,
            bottom_hole_node=bottom_hole_node,
            top_one_ring_elems=top_one_ring,
            bottom_one_ring_elems=bot_one_ring,
            top_spr_elems=top_spr,
            bottom_spr_elems=bot_spr,
            kt_tensile_one_ring=kt_tensile_one_ring,
            kt_tensile_spr=kt_tensile_spr,
            kt_compressive_one_ring=kt_compressive_one_ring,
            kt_compressive_spr=kt_compressive_spr,
            disp_l2_rel_error=disp_l2_rel_error,
            disp_nodal_l2_rel_error=disp_nodal_l2_rel_error,
            disp_max_rel_error=disp_max_rel_error,
            stress_rr_l2_rel_error=stress_rr_l2_rel_error,
            stress_tt_l2_rel_error=stress_tt_l2_rel_error,
            stress_rth_l2_rel_error=stress_rth_l2_rel_error,
            stress_vm_l2_rel_error=stress_vm_l2_rel_error,
            geometric_error=geometric_error,
        )

    def run_convergence_study(
        self,
        mesh_levels: Sequence[Tuple[int, int]] = ((12, 16), (24, 32), (48, 64), (96, 128)),
        *,
        traction_mode: str = "chord_consistent",
        symmetric_diagonals: bool = True,
    ) -> Dict[str, Any]:
        """Run multi-mesh Kirsch refinement study and fit observed convergence orders."""
        results = [
            self.solve(nr, ntheta, traction_mode=traction_mode, symmetric_diagonals=symmetric_diagonals)
            for nr, ntheta in mesh_levels
        ]
        hs = np.array([r.h_char for r in results], dtype=float)
        log_h = np.log(hs)

        def fit_rate(vals: Sequence[float]) -> float:
            arr = np.asarray(vals, dtype=float)
            return float(np.polyfit(log_h, np.log(arr), 1)[0])

        disp_l2 = [r.disp_l2_rel_error for r in results]
        s_rr_l2 = [r.stress_rr_l2_rel_error for r in results]
        s_tt_l2 = [r.stress_tt_l2_rel_error for r in results]
        s_rth_l2 = [r.stress_rth_l2_rel_error for r in results]
        s_vm_l2 = [r.stress_vm_l2_rel_error for r in results]
        kt_1ring_err = [abs(r.kt_tensile_one_ring - 3.0) / 3.0 for r in results]
        kt_comp_1ring_err = [abs(r.kt_compressive_one_ring - (-1.0)) for r in results]
        area_geom_err = [r.geometric_error.area_rel_error for r in results]

        return {
            "assumption": self.assumption,
            "mesh_levels": list(mesh_levels),
            "hs": hs.tolist(),
            "results": results,
            "rates": {
                "disp_l2": fit_rate(disp_l2),
                "stress_rr_l2": fit_rate(s_rr_l2),
                "stress_tt_l2": fit_rate(s_tt_l2),
                "stress_rth_l2": fit_rate(s_rth_l2),
                "stress_vm_l2": fit_rate(s_vm_l2),
                "kt_one_ring": fit_rate(kt_1ring_err),
                "kt_compressive_one_ring": fit_rate(kt_comp_1ring_err),
                "area_geom": fit_rate(area_geom_err),
            },
        }
