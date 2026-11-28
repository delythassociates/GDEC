# WP2 Independent Constitutive & REF-05 (Lamé Thick Cylinder) Investigation

**Repository:** `f:/gdec-wp2-audit`  
**Branch / HEAD:** `research/wp2-audit-swarm` @ `053ca59dd516bce42f841cd58a34301b55c2a8b1`  
**Python Executable:** `f:/fem-edit-benchmark/.venv/Scripts/python.exe` (Python `3.13.14`)  
**Mode:** Stage 0 Read-Only Audit on Code & Tests  

---

## 1. Search for Original Owner-Defined `F1`–`F6` Labels

- **Status:** **NOT FOUND** (no original owner-defined `F1`–`F6` findings/labels exist in tracked repository files, `docs/`, `research/`, or commit history across `git log --all`).
- **Disambiguation of similar identifiers observed in repository:**
  - `research/wp2-residual-gate-closure/WP2_OWNER_ACCEPTANCE_PACKET.md` (line 42) and `research/wp2-residual-gate-closure/WP2_RESIDUAL_ACCEPTANCE_MATRIX.md` (line 21) contain a single gate **`F1`** (*"ADR-013 wording reconciled without fabrication"*) alongside `A1`–`A3`, `B1`–`B3`, `C1`, `D1`–`D2`, `E1`–`E3`, `G1`–`G4`; there are no `F2`–`F6` gates in that scheme.
  - `research/wp2-vv-remediation-followup/ACCEPTANCE_MATRIX.md` (lines 5–17) uses **`GATE-WP2-F01`** through **`GATE-WP2-F13`** (`GATE-WP2-F08` is *"Lamé Cylinder Dual Formulation (REF-05)"*).
  - `research/wp2/WP2_MASTER_REPORT.md` (line 16) and `research/wp2/WP2_CHANGELOG.md` (line 51) use **`WP2-R1`** through **`WP2-R5`** for independent review findings.
  - `docs/REPOSITORY_RECONNAISSANCE.md` (line 156) uses `GDEC-AUD-*` IDs.

---

## 2. Executive Summary of REF-05 & Constitutive Audit

1. **Mathematical & Analytical Soundness:**
   - The plane-stress and plane-strain constitutive tensors and Lamé parameters in `src/gdec/fem/elasticity.py` (`ConstitutiveTensor.from_properties`, lines 32–47; `LinearElasticitySolver.assemble_stiffness`, lines 109–126) and the analytical closed-form Lamé functions in `src/gdec/verification/reference_problems.py` (`lame_cylinder_analytical_plane_stress`, lines 167–186; `lame_cylinder_analytical_plane_strain`, lines 189–208) are mathematically exact and mutually consistent.
   - Direct matrix comparison on all three `REF-05` quadrant meshes (`8x12`, `16x24`, `32x48`) confirms `LinearElasticitySolver.assemble_stiffness(basis)` (`thickness=1.0`) matches `skfem.models.elasticity.linear_elasticity(*plane_stress(E, nu))` and `linear_elasticity(*lame_parameters(E, nu))` to machine precision (`max rel diff <= 3.94e-16` for `K`, `<= 1.35e-13` for `u`).
2. **Critical Coverage / Traceability Finding — `REF-05` Does Not Exercise Production `src/gdec/fem/`:**
   - Both `test_ref_05_lame_cylinder_plane_stress` (`tests/verification/test_reference_library.py:212-318`) and `test_ref_05_lame_cylinder_plane_strain` (`tests/verification/test_reference_library.py:319-436`) assemble stiffness solely with `skfem.asm(linear_elasticity(...), basis)`, solve with `skfem.solve(...)`, and compute stresses using inline expressions. Neither `ConstitutiveTensor`, `LinearElasticitySolver`, nor `PostProcessor` from `src/gdec/fem/` is invoked in `REF-05` (or anywhere in `test_reference_library.py`).
   - Production `ConstitutiveTensor` + `LinearElasticitySolver.solve()` is verified for both `plane_stress` and `plane_strain` in `tests/verification/test_elasticity_mms_convergence.py` (which uses rectangular `GDECMesh` with analytical body force), not on `REF-05`.
   - `PostProcessor.process()` is never tested with `assumption="plane_strain"` in the repository test suite (only `PostProcessor._von_mises()` is unit-tested on synthetic scalar stress values in `tests/test_fem_mathematical_verification.py:389-418` and `tests/test_audit_regressions.py:39-55`).
   - Neither `REF-05` / `test_reference_library.py` nor `test_elasticity_mms_convergence.py` is registered in `SYSTEM_CAPABILITIES` in `src/gdec/verification/status_register.py`.
3. **Historical Report vs. Live Measurement Discrepancy (Documented):**
   - `research/wp2-vv-remediation-followup/REPORT.md` (lines 36–47) and `ACCEPTANCE_MATRIX.md` (line 12) report `REF-05` $L^2$ errors of `1.0440% -> 0.2617% -> 0.0650%` (`p_obs = 2.002`, plane stress) and `1.2687% -> 0.3182% -> 0.0794%` (`p_obs = 2.000`, plane strain). Those were measured at commit `ce2802c` using nodal radial displacement norms before commit `c1bb69d` switched `REF-05` to area-weighted centroid-sampled discrete norms across displacement and stress profiles.
   - Live execution at HEAD `053ca59` yields `1.1095% -> 0.2825% -> 0.0710%` (`p_u = 1.9833`, plane stress) and `1.3312% -> 0.3400% -> 0.0855%` (`p_u = 1.9805`, plane strain). All current assertions pass (`14 passed in 2.53s` across `test_reference_library.py` + `test_elasticity_mms_convergence.py`).

---

## 3. Audit of Constitutive Formulations & Lamé Parameters

### 3.1 `src/gdec/fem/elasticity.py` — `ConstitutiveTensor` (lines 21–60)

Using Voigt strain $\boldsymbol{\varepsilon}_{\text{Voigt}} = [\varepsilon_{11},\, \varepsilon_{22},\, \gamma_{12}]^T$ with $\gamma_{12} = 2\varepsilon_{12}$ and isotropic constitutive matrix:
$$\mathbf{C} = \begin{bmatrix} c_{11} & c_{12} & 0 \\ c_{12} & c_{11} & 0 \\ 0 & 0 & c_{33} \end{bmatrix}$$

- **Plane Stress (`assumption == "plane_stress"`, lines 35–38):**
  $$c_{11} = \frac{E}{1 - \nu^2}, \qquad c_{12} = \nu c_{11} = \frac{E\nu}{1 - \nu^2}, \qquad c_{33} = G = \frac{E}{2(1 + \nu)}$$
  Matches `skfem.models.elasticity.plane_stress(E, nu)` where $\lambda_{\text{ps}} = \frac{E\nu}{1-\nu^2}$ and $\mu = \frac{E}{2(1+\nu)}$, giving $\lambda_{\text{ps}} + 2\mu = \frac{E\nu + E(1-\nu)}{1-\nu^2} = \frac{E}{1-\nu^2} = c_{11}$.

- **Plane Strain (`assumption == "plane_strain"`, lines 39–44):**
  $$\lambda = \frac{E\nu}{(1 + \nu)(1 - 2\nu)}, \qquad \mu = \frac{E}{2(1 + \nu)}, \qquad c_{11} = \lambda + 2\mu, \qquad c_{12} = \lambda, \qquad c_{33} = \mu$$
  Matches `skfem.models.elasticity.lame_parameters(E, nu)` exactly, and satisfies the standard plane-strain $\leftrightarrow$ effective plane-stress mapping $E' = \frac{E}{1-\nu^2}$, $\nu' = \frac{\nu}{1-\nu}$ (verified numerically to relative difference $\le 7.48 \times 10^{-15}$ across $\nu \in \{-0.5, 0.3, 0.33, 0.499\}$).

- **Input Validation Note:** `ConstitutiveTensor.from_properties` validates only `assumption in {"plane_stress", "plane_strain"}` (line 46). Bounds $E > 0$ and $-1.0 < \nu < 0.5$ are enforced in the language frontend (`src/gdec/language/semantic.py`), not inside `ConstitutiveTensor.from_properties` (where $\nu = 0.5$ in plane strain causes `ZeroDivisionError` and $\nu \ge 0.5$ or $\nu \le -1.0$ breaks positive definiteness without raising).

### 3.2 Production Implementation Paths in `src/gdec/fem/`

| Component | File & Lines | Constitutive / Thickness Usage | Audit Observation |
|---|---|---|---|
| `LinearElasticitySolver.assemble_stiffness` | `src/gdec/fem/elasticity.py:109-126` | Uses `sym_grad(u)` (tensorial shear $\varepsilon_{12} = \gamma_{12}/2$); $\sigma_{12} = 2 c_{33} \varepsilon_{12}$; integrand `thickness * (sig_11 * eps_v[0,0] + sig_22 * eps_v[1,1] + 2 * sig_12 * eps_v[0,1])`. | Exact: $2\sigma_{12}\varepsilon_{12}(\mathbf{v}) = 4 c_{33} \varepsilon_{12}(\mathbf{u})\varepsilon_{12}(\mathbf{v}) = G \gamma_{12}(\mathbf{u})\gamma_{12}(\mathbf{v})$. Matches `skfem.models.elasticity.linear_elasticity` up to `thickness`. |
| `LinearElasticitySolver.assemble_traction` & `assemble_body_force` | `src/gdec/fem/elasticity.py:128-177` | Multiplies tractions and body forces by `self.c.thickness`. | Consistent with `assemble_stiffness` thickness scaling. |
| `LinearElasticitySolver.find_dirichlet_dofs` & `GDECMesh.get_boundary_facets` | `src/gdec/fem/elasticity.py:204-227`, `src/gdec/fem/mesh.py:55-67` | Hardcoded to rectangular predicates `"left"`, `"right"`, `"bottom"`, `"top"` (`x=0`, `x=width`, `y=0`, `y=height`). | `LinearElasticitySolver.solve()` cannot be run directly on curved/annular `REF-05` domains without bypassing `GDECMesh` boundary helpers. |
| `PostProcessor._von_mises` & `process` | `src/gdec/fem/postprocess.py:35-99` | Uses `c11, c12, c33` with `gamma_12 = grad[0,1] + grad[1,0]`; sets $\sigma_{zz} = \nu(\sigma_{xx} + \sigma_{yy})$ for `plane_strain` and $0$ for `plane_stress`. | Exact: for $\varepsilon_{zz}=0$, Hooke's law gives $\sigma_{zz} = \nu(\sigma_{xx}+\sigma_{yy}) = \lambda(\varepsilon_{xx}+\varepsilon_{yy})$. Verified on a synthetic solved plane-strain uniaxial tension patch (max displacement error `1.21e-17`, von Mises `8.888194e6 Pa` matching `sig0 * sqrt(1 - nu + nu^2)`). |
| `DWREstimator` & `RefinementEstimator` | `src/gdec/fem/estimators.py:420-832` | Computes `sig_11, sig_22, sig_12` from `c11, c12, c33`; `ZZ` uses `self.c.compliance_3x3` (`inv(matrix_3x3)`) and `areas * thickness`. | Consistent in-plane 2D strain energy density for both `plane_stress` and `plane_strain` ($\varepsilon_{zz}=0$ contributes $0$ to $\boldsymbol{\sigma}:\boldsymbol{\varepsilon}$). `compute_goal_aware_indicator` assigns `thickness = self.c.thickness` at line 701 without multiplying `eta_goal` at line 718 (existing heuristic v1 behavior). |

---

## 4. Audit of `REF-05` Analytical References (`src/gdec/verification/reference_problems.py`)

Checked `REFERENCE_PROBLEMS["REF-05-LAME-CYLINDER"]` (lines 92–105), `lame_cylinder_analytical_plane_stress` (lines 167–186), and `lame_cylinder_analytical_plane_strain` (lines 189–208) for internal pressure $P_{\text{int}}$ on $r=a$ and zero traction on $r=b$:

1. **In-plane Cauchy stresses (both plane stress and plane strain):**
   $$\sigma_{rr}(r) = \frac{P_{\text{int}} a^2}{b^2 - a^2}\left(1 - \frac{b^2}{r^2}\right), \qquad \sigma_{\theta\theta}(r) = \frac{P_{\text{int}} a^2}{b^2 - a^2}\left(1 + \frac{b^2}{r^2}\right)$$
   - Satisfies $\sigma_{rr}(a) = -P_{\text{int}}$, $\sigma_{rr}(b) = 0$, and radial equilibrium $\frac{d\sigma_{rr}}{dr} + \frac{\sigma_{rr} - \sigma_{\theta\theta}}{r} = 0$.
2. **Plane stress radial displacement and axial stress (lines 181–186):**
   $$u_r(r) = \frac{P_{\text{int}} a^2}{E(b^2 - a^2)}\left((1 - \nu)r + (1 + \nu)\frac{b^2}{r}\right), \qquad \sigma_{zz}(r) = 0$$
   - Exact: $\varepsilon_{\theta\theta} = \frac{u_r}{r} = \frac{1}{E}(\sigma_{\theta\theta} - \nu\sigma_{rr})$ and $\varepsilon_{rr} = \frac{du_r}{dr} = \frac{1}{E}(\sigma_{rr} - \nu\sigma_{\theta\theta})$.
3. **Plane strain radial displacement and axial stress (lines 203–208):**
   $$u_r(r) = \frac{(1 + \nu) P_{\text{int}} a^2}{E(b^2 - a^2)}\left((1 - 2\nu)r + \frac{b^2}{r}\right), \qquad \sigma_{zz}(r) = \frac{2\nu P_{\text{int}} a^2}{b^2 - a^2} = \nu(\sigma_{rr} + \sigma_{\theta\theta})$$
   - Exact: obtained directly from plane stress by substituting $E \mapsto \frac{E}{1-\nu^2}$ and $\nu \mapsto \frac{\nu}{1-\nu}$, and matches $\varepsilon_{zz} = 0$.
4. **Minor Hygiene Observation:** `src/gdec/verification/reference_problems.py` lines 10–15 import `math`, `scipy.sparse`, `scipy.sparse.linalg`, `skfem`, `linear_elasticity`, and `plane_stress`, none of which are used in `reference_problems.py`.

---

## 5. Audit of `REF-05` Full-Profile Tests (`tests/verification/test_reference_library.py`) & Error Norms

### 5.1 Discretization, BCs, and Facet Selection (`lines 212–436`)
- **Geometry & Mesh:** First-quadrant annulus $a=1.0\,\text{m}$, $b=2.0\,\text{m}$, $P_{\text{int}} = 10.0\,\text{MPa}$, $E = 200.0\,\text{GPa}$, $\nu = 0.3$; structured polar tensor grids `(nr, ntheta)` $\in \{(8, 12), (16, 24), (32, 48)\}$ mapped via $(x, y) = (r\cos\theta, r\sin\theta)$ into `skfem.MeshTri` with `ElementVector(ElementTriP1())`, `intorder=2`.
- **Symmetry & Pressure BCs:**
  - $u_y = 0$ on $y=0$ (`bottom_nodes`), $u_x = 0$ on $x=0$ (`left_nodes`), eliminating all 3 rigid-body modes.
  - Inner pressure load: `-P_int * (v[0] * w.n[0] + v[1] * w.n[1])` on `inner_facets`, where `w.n` is the domain outward unit normal (pointing toward the origin on $r=a$), so $-P_{\text{int}}\mathbf{n}$ points radially outward into the wall.
  - **Mesh-predicate caveat:** `cyl_mesh.facets_satisfying(lambda x: np.isclose(np.sqrt(x[0]**2 + x[1]**2), a, atol=0.01))` works for $n_r \le 32$ ($h_r = 0.03125 > 0.01$; chord midpoint sagitta at $n_\theta = 12$ is $1 - \cos(\pi/48) = 0.00214 < 0.01$). Refining past $n_r \ge 100$ would cause `atol=0.01` to capture interior facets.
  - **Nodal `u_r` evaluation caveat (lines 296, 410):** `ur_nodes = sqrt(u_x^2 + u_y^2)` equals $u_r$ here because $u_r > 0$ everywhere for $P_{\text{int}} > 0$ and $\nu \in (-1, 0.5)$, though signed projection $u_x \cos\theta + u_y \sin\theta$ would be sign-safe for general loads.

### 5.2 Error Norm Methodology & Reproduced Numerical Results

For each mesh level, `test_ref_05_lame_cylinder_plane_stress` and `test_ref_05_lame_cylinder_plane_strain` compute **area-weighted centroid-sampled discrete relative norms**:
$$e_{\text{disc}}(q) = \frac{\sqrt{\sum_{k=1}^{N_e} w_k \left(q_h(\mathbf{x}_{c,k}) - q_{\text{exact}}(r_{c,k})\right)^2}}{\sqrt{\sum_{k=1}^{N_e} w_k \, q_{\text{exact}}(r_{c,k})^2}}, \qquad w_k = \frac{A_k}{\sum_j A_j}$$
where $\mathbf{x}_{c,k}$ is the centroid of triangle $k$. For $P_1$ elements, stresses are constant per element, so centroid sampling of $\sigma_{rr}, \sigma_{\theta\theta}, \sigma_{zz}$ evaluates the piecewise-constant $P_0$ field at a 1-point quadrature rule (differing from continuously integrated $L^2$ norms on curved/non-constant fields), whereas $u_r$ at centroids omits within-element $P_1$ interpolation variation. Both `reference_problems.py` (line 103) and `test_reference_library.py` (lines 282, 394) explicitly qualify this as a discrete area-weighted centroid-sampled norm rather than a continuous finite-element $L^2$ function-space norm.

#### Independently Executed Measurements (HEAD `053ca59`)

Running `f:/fem-edit-benchmark/.venv/Scripts/python.exe -m pytest f:/gdec-wp2-audit/tests/verification/test_reference_library.py f:/gdec-wp2-audit/tests/verification/test_elasticity_mms_convergence.py -v` passed **14 / 14 in 2.53s**. Direct measurement of all `REF-05` metrics and `ConstitutiveTensor` / `LinearElasticitySolver.assemble_stiffness` equivalence:

**Plane Stress (`test_ref_05_lame_cylinder_plane_stress`):**

| Mesh ($n_r \times n_\theta$) | $h = (b-a)/n_r$ | DOFs | $K$ rel diff (`GDEC` vs `skfem`) | $u$ rel diff (`GDEC` vs `skfem`) | $e_{\text{disc}}(u_r)$ | $e_{L^2,\text{cont}}(u)$ | $e_{\text{disc}}(\sigma_{rr})$ | $e_{\text{disc}}(\sigma_{\theta\theta})$ |
|---|---|---|---|---|---|---|---|---|
| `8x12` | `0.12500` | 234 | `2.48e-16` | `7.39e-15` | `1.109477%` | `1.087513%` | `12.523077%` | `7.116670%` |
| `16x24` | `0.06250` | 850 | `3.63e-16` | `7.17e-14` | `0.282474%` | `0.276811%` | `6.482471%` | `3.637009%` |
| `32x48` | `0.03125` | 3234 | `3.58e-16` | `1.30e-13` | `0.070970%` | `0.069541%` | `3.279816%` | `1.830315%` |

- Observed slopes (`polyfit` vs $\log h$): $p_u = 1.983262$ (continuous $L^2$: $1.983509$; gate `[1.85, 2.15]`), $p_{\sigma_{rr}} = 0.966451$ (gate `[0.85, 1.15]`), $p_{\sigma_{\theta\theta}} = 0.979555$ (gate `[0.85, 1.15]`).
- Fine-mesh tolerances: $e_{\text{disc}}(u_r) = 0.070970\% < 0.10\%$; max nodal relative $u_r$ error $= 0.232804\% < 0.35\%$; $e_{\text{disc}}(\sigma_{rr}) = 3.279816\% < 4.0\%$; $e_{\text{disc}}(\sigma_{\theta\theta}) = 1.830315\% < 2.0\%$.

**Plane Strain (`test_ref_05_lame_cylinder_plane_strain`):**

| Mesh ($n_r \times n_\theta$) | $h$ | DOFs | $K$ rel diff | $u$ rel diff | $e_{\text{disc}}(u_r)$ | $e_{L^2,\text{cont}}(u)$ | $e_{\text{disc}}(\sigma_{rr})$ | $e_{\text{disc}}(\sigma_{\theta\theta})$ | $e_{\text{disc}}(\sigma_{zz})$ |
|---|---|---|---|---|---|---|---|---|---|
| `8x12` | `0.12500` | 234 | `2.05e-16` | `1.18e-14` | `1.331209%` | `1.308646%` | `17.577653%` | `9.081312%` | `23.195046%` |
| `16x24` | `0.06250` | 850 | `2.99e-16` | `1.14e-13` | `0.339958%` | `0.334080%` | `9.181873%` | `4.684114%` | `12.113617%` |
| `32x48` | `0.03125` | 3234 | `3.94e-16` | `1.35e-13` | `0.085478%` | `0.083993%` | `4.658258%` | `2.364356%` | `6.140218%` |

- Observed slopes: $p_u = 1.980519$ (continuous $L^2$: $1.980833$; gate `[1.85, 2.15]`), $p_{\sigma_{rr}} = 0.957940$, $p_{\sigma_{\theta\theta}} = 0.970727$, $p_{\sigma_{zz}} = 0.958727$ (all within `[0.85, 1.15]`).
- Fine-mesh tolerances: $e_{\text{disc}}(u_r) = 0.085478\% < 0.10\%$; max nodal relative $u_r$ error $= 0.287224\% < 0.35\%$; $e_{\text{disc}}(\sigma_{rr}) = 4.658258\% < 5.0\%$; $e_{\text{disc}}(\sigma_{\theta\theta}) = 2.364356\% < 3.0\%$; $e_{\text{disc}}(\sigma_{zz}) = 6.140218\% < 7.0\%$.

---

## 6. Related Production Constitutive & Mutation Coverage Summary

- **Production Solver MMS (`tests/verification/test_elasticity_mms_convergence.py`):** Exercises `ConstitutiveTensor.from_properties(..., assumption=...)` + `LinearElasticitySolver.solve()` directly for both `"plane_stress"` and `"plane_strain"` on `[0, 1]^2` (`N = 4, 8, 16, 32`) using continuous `skfem.Functional` $L^2$ and $H^1$ seminorm integration (2 passed).
- **Unit & Mathematical Tests (`tests/test_elasticity.py`, `tests/test_fem_mathematical_verification.py`, `tests/test_audit_regressions.py`):** **28 / 28 passed** in `4.23s`, including `test_plane_strain_out_of_plane_stress_invariant` and `test_plane_strain_von_mises_includes_out_of_plane_stress` (which test `PostProcessor._von_mises` on scalar arrays, not `PostProcessor.process()`).
- **Targeted Mutation Coverage (`scripts/run_mutation_campaign.py`):** `gdec.fem.elasticity` has 3 targeted mutants (`MUT-FEM-01`, `MUT-FEM-02`, `MUT-FEM-03`), all targeting `plane_stress` cantilever/pure-bending tests; no targeted mutant specifically mutates the `plane_strain` branch of `ConstitutiveTensor.from_properties` or `PostProcessor._von_mises` (though `test_elasticity_mms_convergence.py` and `test_plane_strain_out_of_plane_stress_invariant` would catch such defects if targeted).

---

## 7. Key Gaps & Recommendations for Subsequent Audit / Remediation Stages

1. **Wire `REF-05` to Production `ConstitutiveTensor` / `LinearElasticitySolver.assemble_stiffness` (and `PostProcessor`):** Currently `REF-05` tests only `skfem.models.elasticity` + inline stress formulas, leaving `src/gdec/fem/` unexercised by `REF-05`. At minimum, `LinearElasticitySolver.assemble_stiffness(basis)` (which already accepts any `skfem.Basis`) and `PostProcessor` stress/von-Mises evaluation can be exercised on `cyl_mesh`, or checked for parity inside `REF-05`.
2. **Add an End-to-End `PostProcessor.process()` Test under `plane_strain`:** Close the gap where `PostProcessor.process()` is never invoked with `assumption="plane_strain"` in the test suite.
3. **Register `REF-05` / `test_elasticity_mms_convergence.py` in `status_register.py` (if intended for WP2 traceability):** Neither is currently listed in `SYSTEM_CAPABILITIES`.
4. **Reconcile Stale Historical Numbers in `wp2-vv-remediation-followup/REPORT.md`:** Document that `1.0440% -> 0.2617% -> 0.0650%` (`p_obs = 2.002`) and `1.2687% -> 0.3182% -> 0.0794%` (`p_obs = 2.000`) reflect the earlier `ce2802c` nodal-norm test, whereas HEAD `053ca59` uses centroid-sampled discrete displacement/stress norms yielding `p_u = 1.9833` / `1.9805` and fine-mesh $e_{\text{disc}}(u_r) = 0.0710\%$ / $0.0855\%$.
5. **Minor Hardening:** Guard `nu = 0.5` / invalid `(E, nu, thickness)` in `ConstitutiveTensor.from_properties`, replace `atol=0.01` on `inner_facets` with radius-relative tolerance or mesh-size-scaled tolerance, and remove unused imports in `src/gdec/verification/reference_problems.py`.
