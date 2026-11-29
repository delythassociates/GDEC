# GDEC — WP2 Stage 1 Final Technical Review

**Primary Reference:** `WP2_STAGE_1_INDEPENDENT_REVIEW.md`  
**Scope:** Constitutive formulation (`ConstitutiveTensor`), Lamé thick-cylinder (`REF-05`), Kirsch plate-with-hole (`REF-06`), and `LinearElasticitySolver` domain scope.

---

## 1. Constitutive Formulation (`src/gdec/fem/elasticity.py`)

`ConstitutiveTensor.from_properties(E, nu, plane_stress=True|False)` implements exact isotropic linear elasticity:
- **Plane stress (`plane_stress=True`):**
  $$C_{11} = \frac{E}{1 - \nu^2}, \quad C_{12} = \nu C_{11}, \quad C_{33} = \frac{E}{2(1 + \nu)}$$
- **Plane strain (`plane_stress=False`):**
  $$\lambda = \frac{E \nu}{(1 + \nu)(1 - 2\nu)}, \quad \mu = \frac{E}{2(1 + \nu)}, \quad C_{11} = \lambda + 2\mu, \quad C_{12} = \lambda, \quad C_{33} = \mu$$

Out-of-plane stress `sigma_zz` in `PostProcessor.process()` (`src/gdec/fem/postprocess.py`):
- `plane_stress=True`: $\sigma_{zz} = 0.0$
- `plane_stress=False`: $\sigma_{zz} = \nu (\sigma_{xx} + \sigma_{yy})$

---

## 2. REF-05 Lamé Thick-Walled Cylinder (`test_wp2_stage1_constitutive.py`)

- Executes the production pipeline (`GDECMesh`, `ConstitutiveTensor`, `LinearElasticitySolver.assemble_stiffness`, `FEMSolution`, `PostProcessor.process`) in both `plane_stress` and `plane_strain` modes, verifying analytical radial/hoop stresses, displacements, and `sigma_zz` consistency.
- Also verified via `test_production_mms_postprocess_plane_stress_and_plane_strain` for $O(h^2)$ $L^2$ displacement and $O(h^1)$ $H^1$ / stress convergence.

---

## 3. REF-06 Kirsch Plate with Circular Hole (`src/gdec/verification/reference_problems.py`, `test_wp2_stage1_kirsch.py`)

- `KirschBenchmark` executes `GDECMesh`, `ConstitutiveTensor`, `LinearElasticitySolver.assemble_stiffness`, `FEMSolution`, and `PostProcessor.process()` on quarter-plate curvilinear meshes.
- Boundary facets are selected via `select_radial_boundary_facets()` using `mesh.boundary_facets()`, resolving the `(96, 128)` outer-facet selection bug (`128` outer facets) and enforcing mirror-symmetric 2-triangle corner patches at `(0, a)` and `(a, 0)`.
- `KirschGeometricError` explicitly isolates and quantifies the straight-sided P1 geometric chord approximation error on the circular hole boundary (`L^2` displacement convergence rate `1.9563` and `kt_tensile_spr = 3.0063` at `96x128` per `WP2_STAGE_1_INDEPENDENT_REVIEW.md`).

---

## 4. Known Architectural Scope Limitation

- `LinearElasticitySolver.solve()` (`src/gdec/fem/elasticity.py`) remains restricted to rectangular domains (`left`, `right`, `bottom`, `top` boundary predicates in `find_dirichlet_dofs()`).
- Non-rectangular geometries such as `KirschBenchmark` use `LinearElasticitySolver.assemble_stiffness()` + `FEMSolution` + `PostProcessor.process()` directly rather than `LinearElasticitySolver.solve()`. This is an intentional architectural boundary for WP2 and is documented rather than altered.
