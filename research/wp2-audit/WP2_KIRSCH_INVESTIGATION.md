# WP2 Audit — Stage 0 Investigation: REF-06 (Kirsch Benchmark) & Owner `F1–F6` Label Search

**Repository:** `f:/gdec-wp2-audit`  
**Branch:** `research/wp2-audit-swarm`  
**HEAD Commit:** `053ca59dd516bce42f841cd58a34301b55c2a8b1`  
**Author:** `wp2-agent-a` (Stage 0 Read-Only Investigation)  
**Python Environment:** `f:/fem-edit-benchmark/.venv/Scripts/python.exe`

---

## 1. Search for Original Owner-Defined `F1–F6` Labels

**Result: `NOT FOUND`** (as an owner-defined `F1–F6` label set).

- **Scope searched:** Full `HEAD` working tree (`git grep -n -E '\bF[1-6]\b'`) and all **297 commits** across all refs (`git rev-list --all` with `git grep -n -E '\bF[1-6]\b'`, plus `git log --all -S F1..F6`).
- **What was found:**
  - In `HEAD` (and commits `20baa84`, `ef6f8e8`, `a040275`), the only text match is **`F1`** in `research/wp2-residual-gate-closure/WP2_OWNER_ACCEPTANCE_PACKET.md` (line 42) and `research/wp2-residual-gate-closure/WP2_RESIDUAL_ACCEPTANCE_MATRIX.md` (line 21), where `F1` is simply one gate ID ("ADR-013 wording reconciled without fabrication") within the 17-gate WP2 residual closure matrix (`A1–A3`, `B1–B3`, `C1`, `D1–D2`, `E1–E3`, `F1`, `G1–G4`).
  - No `F2`, `F3`, `F4`, `F5`, or `F6` text labels appear in any source file, test, or markdown document in `HEAD` or git commit history (pre-WP0 `-S` hits in `fd1a4a0` and `4a3e4a7` correspond only to binary `.zip`/`.png` blobs).
  - Likewise, no owner-defined `F1–F6` findings/conditions list exists in `research/ORCHESTRATION_STATE.md` or `WP2_OWNER_ACCEPTANCE_PACKET.md`.

---

## 2. Independent Investigation of `REF-06-PLATE-HOLE-KIRSCH`

### 2.1 Primary Files Inspected
- **Reference specification & analytical kernel:** `src/gdec/verification/reference_problems.py` (`REFERENCE_PROBLEMS["REF-06-PLATE-HOLE-KIRSCH"]`, lines 106–119; `kirsch_plate_hole_analytical`, lines 211–232).
- **Verification tests:** `tests/verification/test_reference_library.py` (`test_ref_06_plate_with_hole_stress_concentration`, lines 437–512; `test_ref_06_kirsch_input_traction_sensitivity`, lines 514–562; `test_ref_06_kirsch_reference_formulation_sensitivity`, lines 564–615).
- **Production FEM modules:** `src/gdec/fem/__init__.py`, `mesh.py`, `elasticity.py`, `boundary_conditions.py`, `postprocess.py`, `matrix_diagnostics.py`, `adaptivity.py`, `estimators.py`.
- **Governance / traceability / historical WP2 docs:** `src/gdec/verification/status_register.py`, `scripts/run_mutation_campaign.py`, `research/wp2/*`, `research/wp2-vv-remediation-followup/*`, `research/wp2-remediation-evidence-closure/*`, `research/wp2-evidence-integrity-corrections/*`, `research/wp2-mutation-classification-final/*`, `research/wp2-residual-gate-closure/*`.

---

### 2.2 FEM Formulation

1. **Test-local raw `skfem` formulation (decoupled from `src/gdec/fem/`):**
   - All three REF-06 tests construct and solve the problem directly via `scikit-fem` (`skfem`) rather than `gdec.fem.elasticity.LinearElasticitySolver` or `gdec.fem.mesh.GDECMesh`.
   - **Discretization:** Conforming 2D vector linear triangles (`skfem.ElementVector(skfem.ElementTriP1())`) with quadrature order `intorder=2` on `skfem.Basis`.
   - **Constitutive weak form:**
     - `test_ref_06_plate_with_hole_stress_concentration` and `test_ref_06_kirsch_input_traction_sensitivity`: `skfem.models.elasticity.linear_elasticity(*plane_stress(E, nu))` with $E = 200.0 \times 10^9\text{ Pa}$, $\nu = 0.3$, and implicit unit out-of-plane thickness ($t = 1.0$).
     - `test_ref_06_kirsch_reference_formulation_sensitivity`: assembles `K_defective` using `skfem.models.elasticity.linear_elasticity(*lame_parameters(E, nu))` (plane strain) while computing element stresses via the plane-stress constitutive law $\sigma_{xx} = \frac{E}{1-\nu^2}(\varepsilon_{xx} + \nu \varepsilon_{yy})$.
   - **Linear solver:** Direct sparse condensation and solve `skfem.solve(*skfem.condense(K, f, D=D))` (single primal solve; no adjoint solve, no `ConstitutiveTensor`, no `PostProcessor`).
   - **Stress evaluation & recovery at $(0, a)$:**
     - Extracts gradients of nodal displacements via `scalar_basis = skfem.Basis(mesh, skfem.ElementTriP1())` and evaluates `grad_u[0, elem_idx, 0]`, `grad_v[1, elem_idx, 0]` at the single quadrature point of P1 constant-strain triangles touching `top_hole_node` (closest node to $(0, a)$ on $x=0$).
     - Computes area-weighted average $\bar{\sigma}_{xx} = \frac{\sum_{i \in \text{patch}} A_i \sigma_{xx,i}}{\sum_{i \in \text{patch}} A_i}$ and $K_t = \bar{\sigma}_{xx} / \sigma_\infty$ ($\sigma_\infty = 10.0 \times 10^6\text{ Pa}$).

2. **Why production `LinearElasticitySolver` is not used:**
   - `GDECMesh` (`src/gdec/fem/mesh.py`) only provides `create_cantilever_mesh` (axis-aligned rectangle $[0, \text{width}] \times [0, \text{height}]$), and `GDECMesh.get_boundary_facets` hardcodes `'left'` ($x=0$), `'right'` ($x=\text{width}$), `'bottom'` ($y=0$), and `'top'` ($y=\text{height}$).
   - `LinearElasticitySolver.find_dirichlet_dofs` and `assemble_qoi_adjoint_vector` (`src/gdec/fem/elasticity.py#L179-L227`) hardcode the same 4 rectangular boundary names and coordinates.
   - Consequently, as explicitly documented under "Option B" in `research/wp2-evidence-integrity-corrections/REPORT.md` and `reference_problems.py#L117`, REF-06 validates a reference `skfem` implementation, while production `LinearElasticitySolver` behavior on curved/arbitrary meshes remains open/deferred.

---

### 2.3 Geometry Representation

- **Domain:** First-quadrant quarter-annulus $\{ (r, \theta) : a \le r \le b,\; 0 \le \theta \le \pi/2 \}$ with inner hole radius $a = 1.0\text{ m}$ and truncated far-field outer radius $b = 5.0\text{ m}$.
- **Mesh generation:** Polar tensor-product triangulation `skfem.MeshTri.init_tensor(r_vals, th_vals)` mapped via $x = r \cos\theta$, $y = r \sin\theta$, where:
  - Radial spacing is geometrically graded toward the hole: `r_vals = np.geomspace(a, b, nr + 1)`.
  - Angular spacing is uniform: `th_vals = np.linspace(0, np.pi / 2.0, ntheta + 1)`.
  - Mesh hierarchy tested in `test_ref_06_plate_with_hole_stress_concentration`: `(12, 16)`, `(24, 32)`, `(48, 64)`. Sensitivity tests use `(24, 32)`.
- **Geometric approximation:** Both the inner circular cavity ($r=a$) and outer arc ($r=b$) are approximated by piecewise-linear chords.
- **Mesh topology nuance at $(0, a)$:** Because `MeshTri.init_tensor` splits every `(r, theta)` grid cell along a single diagonal direction, the crown node `(0, a)` (at $r=a, \theta=\pi/2$) belongs to **only 1 triangle** (`len(elem_idx) == 1`) on every mesh level (`12x16`, `24x32`, `48x64`, `96x128`, `192x256`). By contrast, the horizontal axis hole node `(a, 0)` belongs to 2 triangles.

---

### 2.4 Boundary Conditions

- **Symmetry Dirichlet BCs:**
  - On $y = 0$ (`bottom_nodes`): $u_y = 0$ (`basis.nodal_dofs[1, bottom_nodes]`).
  - On $x = 0$ (`left_nodes`): $u_x = 0$ (`basis.nodal_dofs[0, left_nodes]`).
  - Eliminates all 3 rigid-body modes cleanly.
- **Inner hole ($r = a$):** Unconstrained natural Neumann condition $\boldsymbol{\sigma}\cdot\mathbf{n} = \mathbf{0}$ (traction-free).
- **Outer arc ($r = b$):** Prescribed analytical Kirsch traction via `skfem.FacetBasis`:
  - `outer_facets = mesh.facets_satisfying(lambda p: np.isclose(np.sqrt(p[0]**2 + p[1]**2), b, atol=0.05))`
  - Linear form integrates $(T_x v_x + T_y v_y)\,ds$ using `kirsch_plate_hole_analytical(b, th, a, sigma_inf)` with $\theta = \operatorname{atan2}(y, x)$:
    $$T_x = \sigma_{rr}(b,\theta)\cos\theta - \sigma_{r\theta}(b,\theta)\sin\theta, \qquad T_y = \sigma_{rr}(b,\theta)\sin\theta + \sigma_{r\theta}(b,\theta)\cos\theta.$$
- **Subtle BC implementation details:**
  1. Using exact Kirsch tractions on $r=b$ eliminates the $O((a/b)^2) \approx 4\%$ finite-domain boundary artifact that would occur if uniform tension $\sigma_{xx}=\sigma_\infty$ were applied on a finite square/circle of radius $b=5a$.
  2. However, evaluating at constant $r=b$ with unit radial vector $\mathbf{e}_r = (\cos\theta, \sin\theta)$ instead of evaluating $\boldsymbol{\sigma}_{\text{exact}}(\mathbf{x})\cdot\mathbf{n}_h$ at the quadrature point radius $r(\mathbf{x}) < b$ on the chord facet and chord normal $\mathbf{n}_h$ introduces a small $O(\Delta\theta^2)$ facet approximation error (measured difference in $K_t$: `0.00176` on `(12,16)`, `0.00045` on `(24,32)`, `0.00011` on `(48,64)`).

---

### 2.5 Analytical Solution

In `src/gdec/verification/reference_problems.py#L211-L232`, `kirsch_plate_hole_analytical(r, theta, a, sigma_inf)` implements the classical Kirsch (1898) stress field for an infinite plate with a circular hole under far-field uniaxial $x$-tension $\sigma_\infty$:

$$\sigma_{rr}(r,\theta) = \frac{\sigma_\infty}{2}\left(1 - \frac{a^2}{r^2}\right) + \frac{\sigma_\infty}{2}\left(1 - 4\frac{a^2}{r^2} + 3\frac{a^4}{r^4}\right)\cos 2\theta$$
$$\sigma_{\theta\theta}(r,\theta) = \frac{\sigma_\infty}{2}\left(1 + \frac{a^2}{r^2}\right) - \frac{\sigma_\infty}{2}\left(1 + 3\frac{a^4}{r^4}\right)\cos 2\theta$$
$$\sigma_{r\theta}(r,\theta) = -\frac{\sigma_\infty}{2}\left(1 + 2\frac{a^2}{r^2} - 3\frac{a^4}{r^4}\right)\sin 2\theta$$

It returns `{"sigma_rr": s_rr, "sigma_tt": s_tt, "sigma_rth": s_rth, "Kt_exact": 3.0}`. At $(r=a, \theta=\pi/2)$, $\sigma_{rr}=0$, $\sigma_{r\theta}=0$, and $\sigma_{\theta\theta} = \sigma_{xx} = 3\sigma_\infty$ ($K_t = 3.0$). At $(r=a, \theta=0)$, $\sigma_{\theta\theta} = \sigma_{yy} = -\sigma_\infty$.

**Missing from the analytical helper:** No closed-form displacement expressions $(u_r, u_\theta)$ or $(u_x, u_y)$ are implemented (unlike `REF-05`, which returns `u_r`).

---

### 2.6 Existing Tests & Directly Observed Execution Results

Running `f:/fem-edit-benchmark/.venv/Scripts/python.exe -m pytest -v tests/verification/test_reference_library.py -k "ref_06 or catalog"` on HEAD `053ca59` passed **4 / 4** selected tests in **1.15s**:

| Test | Mesh(es) | Assertions Checked | Observed Numerical Values (Read-Only Run) |
|---|---|---|---|
| `test_reference_catalog_integrity` | N/A | 8 specs present, required metadata fields non-empty | Pass |
| `test_ref_06_plate_with_hole_stress_concentration` | `(12,16)`, `(24,32)`, `(48,64)` | Strict decrease in `rel_errors`; fine `rel_err <= 0.10%`; `2.98 <= Kt <= 3.02` | `(12,16)`: $K_t = 2.952407$ ($1.5864\%$)<br>`(24,32)`: $K_t = 2.996353$ ($0.1216\%$)<br>`(48,64)`: $K_t = 3.001831$ ($0.0610\%$) |
| `test_ref_06_kirsch_input_traction_sensitivity` | `(24,32)` | $+15\%$ outer traction falls outside `[2.95, 3.05]` | $K_t = 3.445806$ (fails gate as expected) |
| `test_ref_06_kirsch_reference_formulation_sensitivity` | `(24,32)` | Plane-strain `K` + plane-stress stress formula falls outside `[2.95, 3.05]` and $>10\%$ error | $K_t = 2.622947$ ($12.57\%$ error; fails gate as expected) |

---

## 3. Missing Numerical Evidence, Technical Findings & Gaps

### Gap 1 — Production FEM Stack Completely Bypassed (Option B Deferral)
- `REF-06` exercises zero lines of `src/gdec/fem/` (`LinearElasticitySolver`, `ConstitutiveTensor`, `GDECMesh`, `PostProcessor`). All three tests duplicate raw `skfem` assembly/condensation/post-processing locally inside `tests/verification/test_reference_library.py`.
- Thus `REF-06` verifies the mathematical `skfem` Kirsch setup, not GDEC's production solver pipeline.

### Gap 2 — "One-Ring Patch Recovery" Samples Only 1 Element (`len(elem_idx) == 1`) & Overshoots `3.0`
- Because `MeshTri.init_tensor` creates a single triangle touching the corner node `(0, a)`, `elem_idx` contains **1 triangle** (`patch_elems = 1`) at every refinement level.
- Consequently, the area-weighted patch average $\frac{\sum A_i \sigma_{xx,i}}{\sum A_i}$ is mathematically degenerate ($A_0 \sigma_{xx,0} / A_0 = \sigma_{xx,0}$); no multi-element averaging actually takes place at `(0, a)`.
- Furthermore, on `(48,64)` the computed $K_t = 3.001831$ overshoots $3.000$ (even though the exact analytical $\sigma_{xx}$ at that triangle's centroid is $2.922539\,\sigma_\infty$). Extending refinement with clean outer facets shows $K_t$ converges down from above: `3.001831` (`48x64`) $\to$ `3.001304` (`96x128`) $\to$ `3.000599` (`192x256`).

### Gap 3 — `test_ref_06_kirsch_reference_formulation_sensitivity` Tests Constitutive Mismatch Rather Than Plane-Strain Physics
- By **Michell's theorem** (1899), the in-plane Cauchy stress field $(\sigma_{xx}, \sigma_{yy}, \tau_{xy})$ in a 2D elasticity problem without body forces under pure traction boundary conditions (and symmetry conditions consistent with zero net force/moment on the hole) is **independent of $E$, $\nu$, and plane stress vs. plane strain**. Thus the true analytical stress concentration factor in **plane strain** is still $K_t = 3.000$.
- Independent execution on the `(24,32)` mesh confirms:
  - Plane-strain stiffness (`lame_parameters`) + **consistent plane-strain** stress evaluation $(\lambda+2\mu)\varepsilon_{xx} + \lambda\varepsilon_{yy}$ yields **$K_t = 3.023285$** (inside `[2.95, 3.05]`).
  - Plane-strain stiffness + **mismatched plane-stress** post-processing $\frac{E}{1-\nu^2}(\varepsilon_{xx}+\nu\varepsilon_{yy})$ yields **$K_t = 2.622947$** (the test value $\approx 2.6229$, reflecting the algebraic factor $1 - \frac{\nu^2}{1-\nu} \approx 0.8714$).
- Therefore, the test docstring ("assembling plane-strain stiffness on a plane-stress plate fails the acceptance gate") is only valid as a test of **stiffness-vs-postprocessor constitutive inconsistency**, not as evidence that plane-strain Kirsch physics produces $K_t \neq 3.0$.

### Gap 4 — Fragile `outer_facets` Predicate (`atol=0.05`) Breaks on Further Refinement
- Line 464 of `tests/verification/test_reference_library.py` uses `mesh.facets_satisfying(lambda p: np.isclose(np.sqrt(p[0]**2 + p[1]**2), b, atol=0.05))` without filtering to `mesh.boundary_facets()`.
- Because `geomspace(1.0, 5.0, nr + 1)` has outer radial step $\Delta r_{\text{outer}} = 0.1649$ at `(48,64)` and $\Delta r_{\text{outer}} = 0.0831$ at `(96,128)`:
  - Up to `(48,64)`, `outer_facets` cleanly selects `16`, `32`, `64` facets.
  - At **`(96,128)`**, `atol=0.05` grabs **385 facets** (including interior facets near $r=5$), corrupting the solution to **$K_t = 12.293054$** (`309.77%` relative error) and domain stress $L^2$ errors $>300\%$.
  - Even if restricted to `mesh.boundary_facets()`, midpoint `atol=0.05` at `(96,128)` still grabs **130 facets** (including 2 symmetry-edge facets near $r=b$), corrupting $K_t$ to `3.097442`.
- Selecting facets whose endpoints both lie on $r=b$ (`atol=1e-12`) fixes this cleanly (`128` facets at `96x128`, `256` facets at `192x256`).

### Gap 5 — Single-Point Scalar QoI Only; Missing Displacement, Full-Profile, and Order-of-Convergence Verification
Unlike `REF-05`, `REF-06` asserts only one scalar ($K_t$ at 1 triangle at `(0,a)`), omitting:
1. **Convergence order assertion:** `ReferenceProblemSpec` specifies `expected_order_h = 1.0`, but `test_ref_06_*` never fits or asserts `p_obs` for stress or displacement.
2. **Displacement field verification:** Neither `kirsch_plate_hole_analytical` nor the tests check $(u_x, u_y)$ against the exact plane-stress Kirsch displacement field. Independent evaluation with clean outer facets gives nodal displacement relative $L^2$ errors: `1.44989%` (`12x16`) $\to$ `0.37988%` (`24x32`) $\to$ `0.09599%` (`48x64`), confirming $O(h^2)$ convergence.
3. **Compressive crown `(a, 0)` & full hole-boundary profile:** At `(a, 0)` where exact $\sigma_{\theta\theta}/\sigma_\infty = -1.0$ (`bot_patch_elems = 2`), clean-facet evaluation gives `-0.68530` (`12x16`) $\to$ `-0.84344` (`24x32`) $\to$ `-0.92397` (`48x64`), showing genuine $O(h^1)$ convergence (still $7.6\%$ off at `48x64`). Across all hole-adjacent elements ($0 \le \theta \le \pi/2$), max $|\sigma_{\theta\theta} - \sigma_{\theta\theta,\text{exact}}|/\sigma_\infty$ is `0.29263` (`12x16`) $\to$ `0.17818` (`24x32`) $\to$ `0.09886` (`48x64`).
4. **Domain-wide stress $L^2$ norms & traction-free hole check:** Area-weighted centroid relative $L^2$ errors across the domain (clean outer facets) converge cleanly at $O(h^1)$:
   - `(12,16)`: $\sigma_{rr}=5.6257\%$, $\sigma_{\theta\theta}=4.2781\%$, $\sigma_{r\theta}=4.1758\%$
   - `(24,32)`: $\sigma_{rr}=2.8871\%$, $\sigma_{\theta\theta}=2.2767\%$, $\sigma_{r\theta}=2.1341\%$
   - `(48,64)`: $\sigma_{rr}=1.4555\%$, $\sigma_{\theta\theta}=1.1588\%$, $\sigma_{r\theta}=1.0738\%$
   - `(96,128)`: $\sigma_{rr}=0.7295\%$, $\sigma_{\theta\theta}=0.5822\%$, $\sigma_{r\theta}=0.5379\%$
   - `(192,256)`: $\sigma_{rr}=0.3650\%$, $\sigma_{\theta\theta}=0.2915\%$, $\sigma_{r\theta}=0.2691\%$

### Gap 6 — Traceability & Mutation Campaign Coverage
- `src/gdec/verification/status_register.py` maps 24 capabilities in `SYSTEM_CAPABILITIES`, **none** of which list `tests/verification/test_reference_library.py` or `REF-06` in `test_files` / `required_test_node_ids`. Thus `generate_status_register.py --check` does not gate `REF-06`.
- `scripts/run_mutation_campaign.py` executes 20 mutants (`MUT-FEM-01..03`, `MUT-EST-01..05`, `MUT-SOLV-01..02`, `MUT-AMR-01..02`, `MUT-DSE-01..05`, `MUT-EIR-01..03`), none targeting `REF-06` (an older report `research/wp2-mutation-classification-final/REPORT.md` cited `MUT-REF-02` / `KirschBenchmark.solve`, which does not exist in `scripts/run_mutation_campaign.py` at `HEAD`).

### Gap 7 — Minor Historical Documentation Discrepancies
- `research/wp2/WP2_CHANGELOG.md` (line 102), `research/wp2/WP2_ACCEPTANCE_MATRIX.md` (line 36), `research/wp2-vv-remediation-followup/REPORT.md` (line 58), and `research/wp2-remediation-evidence-closure/REPORT.md` (line 125) report $K_t = 3.4521$ for `+15%` traction perturbation (`1.15 * 3.0018`), whereas `test_ref_06_kirsch_input_traction_sensitivity` runs on `(24,32)` and yields $K_t = 3.445806$ (`1.15 * 2.996353`).
- `research/wp2-remediation-evidence-closure/REPORT.md` (line 115) describes the patch as "elements within the boundary layer $r \le 1.15a$", whereas the test actually uses `np.any(mesh.t == top_hole_node, axis=0)` (1 triangle).
