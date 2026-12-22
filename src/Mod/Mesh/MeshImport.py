# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileNotice: Part of the FreeCAD project.

"""Import mesh files and optionally convert STL meshes into editable solids.

STL files only contain triangles, so they are imported as Mesh::Feature objects.
When the StlAutoConvertToSolid preference is enabled (the default), each closed
STL mesh is rebuilt as a refined Part::Feature solid and wrapped in a
PartDesign::Body as its BaseFeature. Open meshes are left untouched. Meshes
above the StlAutoConvertMaxFacets limit are decimated to StlAutoDecimateTarget
triangles before conversion when StlAutoDecimateToLimit is enabled; otherwise
they are imported as meshes only.
"""

import math
import os

import FreeCAD as App
import Mesh

try:
    import numpy as np
except Exception:
    np = None

PREF_GROUP = "User parameter:BaseApp/Preferences/Mod/Mesh"
AUTO_CONVERT_PREF = "StlAutoConvertToSolid"
TOLERANCE_PREF = "StlConvertTolerance"
DEFAULT_TOLERANCE = 0.1
MAX_FACETS_PREF = "StlAutoConvertMaxFacets"
DEFAULT_MAX_FACETS = 30000
DECIMATE_PREF = "StlAutoDecimateToLimit"
DECIMATE_TARGET_PREF = "StlAutoDecimateTarget"
DEFAULT_DECIMATE_TARGET = 10000
STL_SUFFIXES = (".stl", ".ast")


def _isStlFile(fileName):
    return os.path.splitext(os.fspath(fileName))[1].lower() in STL_SUFFIXES


def _autoConvertEnabled():
    return App.ParamGet(PREF_GROUP).GetBool(AUTO_CONVERT_PREF, True)


def _tolerance():
    value = App.ParamGet(PREF_GROUP).GetFloat(TOLERANCE_PREF, DEFAULT_TOLERANCE)
    return value if value > 0.0 else DEFAULT_TOLERANCE


def _maxFacets():
    value = App.ParamGet(PREF_GROUP).GetInt(MAX_FACETS_PREF, DEFAULT_MAX_FACETS)
    return value if value > 0 else DEFAULT_MAX_FACETS


def _decimateEnabled():
    return App.ParamGet(PREF_GROUP).GetBool(DECIMATE_PREF, True)


def _decimateTarget(maxFacets):
    value = App.ParamGet(PREF_GROUP).GetInt(
        DECIMATE_TARGET_PREF, DEFAULT_DECIMATE_TARGET
    )
    if value <= 0:
        value = DEFAULT_DECIMATE_TARGET
    return min(value, maxFacets)


def _findDocument(docName):
    docs = App.listDocuments()
    if docName:
        return docs.get(docName)
    return App.ActiveDocument


def _meshFeatureNames(doc):
    if doc is None:
        return set()
    return {obj.Name for obj in doc.Objects if obj.isDerivedFrom("Mesh::Feature")}


def _convertNewMeshes(doc, existingNames):
    if doc is None:
        return
    meshes = [
        obj
        for obj in doc.Objects
        if obj.isDerivedFrom("Mesh::Feature") and obj.Name not in existingNames
    ]
    if not meshes:
        return

    try:
        import Part
    except Exception as exc:
        App.Console.PrintWarning(
            f"MeshImport: Part module unavailable, skipping STL solid creation: {exc}\n"
        )
        return

    try:
        import PartDesign  # noqa: F401
        hasPartDesign = True
    except Exception:
        hasPartDesign = False

    tolerance = _tolerance()
    maxFacets = _maxFacets()
    created = False
    for meshObj in meshes:
        mesh = meshObj.Mesh
        facetCount = mesh.CountFacets
        if facetCount > maxFacets:
            if not _decimateEnabled():
                App.Console.PrintWarning(
                    f"MeshImport: mesh '{meshObj.Label}' has {facetCount} triangles, "
                    f"above the automatic conversion limit of {maxFacets}; "
                    "keeping it as a mesh. Increase 'Max triangles for auto-convert' "
                    "in the Mesh Formats preferences or convert it manually with "
                    "Part -> Shape from mesh.\n"
                )
                continue
            target = _decimateTarget(maxFacets)
            try:
                decimated = Mesh.Mesh(mesh)
                decimated.decimate(target)
            except Exception as exc:
                App.Console.PrintWarning(
                    f"MeshImport: failed to decimate mesh '{meshObj.Label}' "
                    f"({facetCount} triangles): {exc}\n"
                )
                continue
            if decimated.CountFacets >= facetCount:
                App.Console.PrintWarning(
                    f"MeshImport: mesh '{meshObj.Label}' has {facetCount} triangles, "
                    f"above the automatic conversion limit of {maxFacets}, and could "
                    "not be decimated; keeping it as a mesh.\n"
                )
                continue
            App.Console.PrintWarning(
                f"MeshImport: mesh '{meshObj.Label}' has {facetCount} triangles, "
                f"above the automatic conversion limit of {maxFacets}; decimated to "
                f"{decimated.CountFacets} triangles for automatic solid conversion "
                "(the original mesh is kept hidden).\n"
            )
            mesh = decimated
        try:
            solids = _meshToSolids(Part, meshObj, tolerance, mesh)
        except Exception as exc:
            App.Console.PrintWarning(
                f"MeshImport: failed to convert mesh '{meshObj.Label}': {exc}\n"
            )
            continue

        if not solids:
            App.Console.PrintWarning(
                f"MeshImport: mesh '{meshObj.Label}' is not a closed volume, "
                "skipping STL solid creation\n"
            )
            continue

        multiple = len(solids) > 1
        for index, solid in enumerate(solids):
            suffix = f"_{index + 1}" if multiple else ""
            try:
                _createSolidFeature(doc, meshObj, solid, suffix, hasPartDesign)
                created = True
            except Exception as exc:
                App.Console.PrintWarning(
                    f"MeshImport: failed to create feature for mesh '{meshObj.Label}': {exc}\n"
                )

    if created:
        try:
            doc.recompute()
        except Exception as exc:
            App.Console.PrintWarning(f"MeshImport: recompute failed: {exc}\n")


# ---------------------------------------------------------------------------
# Analytic surface reconstruction for closed triangle meshes
# ---------------------------------------------------------------------------

_PLANE_ANGLE = math.radians(0.2)
_SMOOTH_ANGLE = math.radians(20.0)
_AREA_FILTER_FACTOR = 20.0
_CORNER_ANGLE = math.radians(25.0)
_FIT_TOLERANCE = 0.05
_SEW_TOLERANCE = 1e-3


def _unit3(vector):
    length = float(np.linalg.norm(vector))
    return vector / length if length > 1e-15 else vector


def _fit_circle_2d(points2d):
    x = points2d[:, 0]
    y = points2d[:, 1]
    matrix = np.column_stack((2.0 * x, 2.0 * y, np.ones(len(x))))
    solution, *_ = np.linalg.lstsq(matrix, x * x + y * y, rcond=None)
    cx, cy = float(solution[0]), float(solution[1])
    radius = math.sqrt(max(0.0, float(solution[2]) + cx * cx + cy * cy))
    for _ in range(20):
        dx = x - cx
        dy = y - cy
        distance = np.hypot(dx, dy)
        mask = distance > 1e-12
        if int(mask.sum()) < 3:
            break
        residual = distance[mask] - radius
        jacobian = np.column_stack(
            (-dx[mask] / distance[mask], -dy[mask] / distance[mask], -np.ones(int(mask.sum())))
        )
        delta, *_ = np.linalg.lstsq(jacobian, -residual, rcond=None)
        cx += float(delta[0])
        cy += float(delta[1])
        radius += float(delta[2])
        if float(np.linalg.norm(delta)) < 1e-13:
            break
    if len(x):
        deviation = float(np.max(np.abs(np.hypot(x - cx, y - cy) - radius)))
    else:
        deviation = 1e9
    return np.array([cx, cy]), radius, deviation


def _lm_fit(residual_fn, initial, max_iterations=30):
    values = np.array(initial, dtype=float)
    residual = residual_fn(values)
    cost = float(residual @ residual)
    damping = 1e-4
    for _ in range(max_iterations):
        jacobian = np.empty((len(residual), len(values)))
        for index in range(len(values)):
            step = 1e-7 * max(1.0, abs(values[index]))
            trial_values = values.copy()
            trial_values[index] += step
            jacobian[:, index] = (residual_fn(trial_values) - residual) / step
        normal = jacobian.T @ jacobian
        gradient = jacobian.T @ residual
        diagonal = np.diag(normal).copy()
        diagonal[diagonal < 1e-12] = 1e-12
        try:
            delta = np.linalg.solve(normal + damping * np.diag(diagonal), -gradient)
        except Exception:
            break
        trial = values + delta
        trial_residual = residual_fn(trial)
        trial_cost = float(trial_residual @ trial_residual)
        if trial_cost < cost:
            values = trial
            residual = trial_residual
            cost = trial_cost
            damping = max(damping * 0.3, 1e-12)
            if float(np.linalg.norm(delta)) < 1e-11:
                break
        else:
            damping = min(damping * 10.0, 1e8)
            if damping >= 1e8:
                break
    return values, math.sqrt(max(cost, 0.0) / max(len(residual), 1))


class _MeshAnalysis:
    pass


def _analyze_mesh(mesh, tolerance):
    try:
        points = np.array([[p.x, p.y, p.z] for p in mesh.Points], dtype=float)
        facets = [tuple(f.PointIndices) for f in mesh.Facets]
    except Exception:
        return None

    facet_count = len(facets)
    if facet_count == 0:
        return None

    normals = np.zeros((facet_count, 3))
    areas = np.zeros(facet_count)
    centers = np.zeros((facet_count, 3))
    signed_volume = 0.0
    for index, (a, b, c) in enumerate(facets):
        p0, p1, p2 = points[a], points[b], points[c]
        normal = np.cross(p1 - p0, p2 - p0)
        length = float(np.linalg.norm(normal))
        if length < 1e-12:
            return None
        areas[index] = 0.5 * length
        normals[index] = normal / length
        centers[index] = (p0 + p1 + p2) / 3.0
        signed_volume += float(np.dot(p0, np.cross(p1, p2))) / 6.0

    if signed_volume < 0.0:
        facets = [(a, c, b) for (a, b, c) in facets]
        normals = -normals
        signed_volume = -signed_volume

    edge_faces = {}
    for index, (a, b, c) in enumerate(facets):
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            edge_faces.setdefault(key, []).append(index)
    if any(len(face_list) != 2 for face_list in edge_faces.values()):
        return None

    analysis = _MeshAnalysis()
    analysis.pts = points
    analysis.facets = facets
    analysis.n = facet_count
    analysis.N = normals
    analysis.A = areas
    analysis.C = centers
    analysis.ef = edge_faces
    analysis.signed_volume = signed_volume
    analysis.diag = float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))

    # Merge only truly coplanar adjacent triangles. Checking every vertex of
    # both facets (instead of just centroids) keeps tiny tangent sliver
    # triangles from being glued onto a planar strip of a neighbouring face.
    parent = list(range(facet_count))

    def find(item):
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(a, b):
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[root_b] = root_a

    cos_plane = math.cos(_PLANE_ANGLE)
    plane_tol = max(5e-6, 2e-7 * analysis.diag)
    for face_list in edge_faces.values():
        i, j = face_list
        if float(normals[i] @ normals[j]) <= cos_plane:
            continue
        vi, vj = facets[i], facets[j]
        origin_i = points[vi[0]]
        origin_j = points[vj[0]]
        ni, nj = normals[i], normals[j]
        if any(abs(float(ni @ (points[v] - origin_i))) >= plane_tol for v in vj):
            continue
        if any(abs(float(nj @ (points[v] - origin_j))) >= plane_tol for v in vi):
            continue
        union(i, j)

    components = {}
    for index in range(facet_count):
        components.setdefault(find(index), []).append(index)
    analysis.comps = components

    smooth_adjacency = [[] for _ in range(facet_count)]
    component_neighbors = {root: set() for root in components}
    cos_smooth = math.cos(_SMOOTH_ANGLE)
    for face_list in edge_faces.values():
        i, j = face_list
        if float(normals[i] @ normals[j]) > cos_smooth:
            smooth_adjacency[i].append(j)
            smooth_adjacency[j].append(i)
            root_i, root_j = find(i), find(j)
            if root_i != root_j:
                component_neighbors[root_i].add(root_j)
                component_neighbors[root_j].add(root_i)
    analysis.adj = smooth_adjacency
    analysis.comp_nb = component_neighbors
    analysis.fit_tol = max(5e-6, 1e-7 * analysis.diag)
    analysis.centroid_tol = max(0.12, 1.2 * tolerance)
    analysis.cos_norm = math.cos(math.radians(35.0))
    analysis.planar_facet = np.zeros(facet_count, dtype=bool)
    analysis.planar_comps = []
    return analysis


def _facet_vertices(d, facet_ids):
    vertex_ids = set()
    for facet_index in facet_ids:
        vertex_ids.update(d.facets[facet_index])
    return d.pts[list(vertex_ids)]


def _normal_spread_ok(d, ids, floor):
    weights = d.A[ids]
    covariance = (d.N[ids] * weights[:, None]).T @ d.N[ids]
    eigenvalues, _ = np.linalg.eigh(covariance)
    if eigenvalues[2] <= 0.0:
        return False
    return bool(eigenvalues[1] > floor * eigenvalues[2])


def _model_residual(model, points):
    kind = model["kind"]
    if kind == "sphere":
        center = model["C"]
        radius = model["r"]
        return np.linalg.norm(points - center, axis=1) - radius
    if kind == "cylinder":
        axis = model["axis"]
        origin = model["center"]
        radius = model["r"]
        delta = points - origin
        axial = delta @ axis
        radial = np.linalg.norm(delta - axial[:, None] * axis, axis=1)
        return radial - radius
    if kind == "cone":
        apex = model["apex"]
        axis = model["axis"]
        half_angle = model["half"]
        delta = points - apex
        axial = delta @ axis
        radial = np.linalg.norm(delta - axial[:, None] * axis, axis=1)
        return radial * math.cos(half_angle) - axial * math.sin(half_angle)
    if kind == "torus":
        axis = model["axis"]
        origin = model["center"]
        major = model["R"]
        minor = model["r"]
        delta = points - origin
        axial = delta @ axis
        radial = np.linalg.norm(delta - axial[:, None] * axis, axis=1)
        return np.hypot(radial - major, axial) - minor
    raise ValueError(kind)


def _model_normals(model, points):
    kind = model["kind"]
    if kind == "sphere":
        vector = points - model["C"]
        length = np.maximum(np.linalg.norm(vector, axis=1)[:, None], 1e-12)
        return vector / length
    if kind == "cylinder":
        axis = model["axis"]
        delta = points - model["center"]
        axial = delta @ axis
        vector = delta - axial[:, None] * axis
        length = np.maximum(np.linalg.norm(vector, axis=1)[:, None], 1e-12)
        return vector / length
    if kind == "cone":
        axis = model["axis"]
        half_angle = model["half"]
        delta = points - model["apex"]
        axial = delta @ axis
        vector = delta - axial[:, None] * axis
        length = np.maximum(np.linalg.norm(vector, axis=1)[:, None], 1e-12)
        radial = vector / length
        return radial * math.cos(half_angle) - axis * math.sin(half_angle)
    if kind == "torus":
        axis = model["axis"]
        major = model["R"]
        delta = points - model["center"]
        axial = delta @ axis
        vector = delta - axial[:, None] * axis
        radial = np.maximum(np.linalg.norm(vector, axis=1), 1e-12)
        radial_dir = vector / radial[:, None]
        tube = (radial - major)[:, None] * radial_dir + axial[:, None] * axis
        length = np.maximum(np.linalg.norm(tube, axis=1)[:, None], 1e-12)
        return tube / length
    raise ValueError(kind)


def _validate(d, ids, model, tol=None, cosnorm=None, centroid_tol=None):
    if ids is None or len(ids) == 0:
        return False
    if tol is None:
        tol = d.fit_tol
    if cosnorm is None:
        cosnorm = d.cos_norm
    if centroid_tol is None:
        centroid_tol = d.centroid_tol
    points = _facet_vertices(d, ids)
    try:
        residual = _model_residual(model, points)
    except Exception:
        return False
    if not np.all(np.isfinite(residual)) or float(np.max(np.abs(residual))) > tol:
        return False
    centroid_residual = _model_residual(model, d.C[ids])
    if not np.all(np.isfinite(centroid_residual)) or float(
        np.max(np.abs(centroid_residual))
    ) > centroid_tol:
        return False
    normals = _model_normals(model, d.C[ids])
    dots = np.abs(np.sum(d.N[ids] * normals, axis=1))
    return not float(np.min(dots)) < cosnorm


def _sphere_fit(d, ids, refine=True, spread_floor=0.003, radius_limit_factor=10.0):
    points = _facet_vertices(d, ids)
    if len(points) < 4:
        return None
    if not _normal_spread_ok(d, ids, spread_floor):
        return None
    matrix = np.column_stack(
        (2.0 * points[:, 0], 2.0 * points[:, 1], 2.0 * points[:, 2], np.ones(len(points)))
    )
    rhs = (points * points).sum(axis=1)
    singular_values = np.linalg.svd(matrix, compute_uv=False)
    if singular_values[-1] < 1e-9 * singular_values[0]:
        return None
    solution, *_ = np.linalg.lstsq(matrix, rhs, rcond=None)
    center = solution[:3]
    radius_squared = solution[3] + float(center @ center)
    if radius_squared <= 0.0:
        return None
    radius = math.sqrt(radius_squared)
    if radius < 1e-6 or radius > d.diag * radius_limit_factor:
        return None
    model = {"kind": "sphere", "C": center, "r": radius, "res": 0.0}
    if refine:
        values, _ = _lm_fit(
            lambda x: np.linalg.norm(points - x[:3], axis=1) - x[3],
            np.r_[center, radius],
            15,
        )
        model["C"] = values[:3]
        model["r"] = float(values[3])
    residual = float(np.max(np.abs(_model_residual(model, points))))
    if residual > d.fit_tol * 2.0:
        return None
    model["res"] = residual
    return model


def _cylinder_fit(d, ids, refine=False, spread_floor=0.003, radius_limit_factor=10.0):
    points = _facet_vertices(d, ids)
    if len(points) < 6:
        return None
    weights = d.A[ids]
    covariance = (d.N[ids] * weights[:, None]).T @ d.N[ids]
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    if eigenvalues[2] < 1e-12 or eigenvalues[1] < spread_floor * eigenvalues[2]:
        return None
    axis = _unit3(eigenvectors[:, 0])
    reference = (
        np.array([1.0, 0.0, 0.0])
        if abs(axis[0]) < 0.9
        else np.array([0.0, 1.0, 0.0])
    )
    basis_u = _unit3(np.cross(axis, reference))
    basis_v = np.cross(axis, basis_u)
    flat = np.column_stack((points @ basis_u, points @ basis_v))
    circle_center, radius, _ = _fit_circle_2d(flat)
    if radius <= 1e-6 or radius > d.diag * radius_limit_factor:
        return None
    center = basis_u * circle_center[0] + basis_v * circle_center[1]
    model = {
        "kind": "cylinder",
        "axis": axis,
        "center": center,
        "r": float(radius),
        "res": 0.0,
    }
    if refine:
        origin0 = center
        axis0 = axis
        basis_u0 = basis_u
        basis_v0 = basis_v

        def residual_fn(x):
            current_axis = _unit3(axis0 + basis_u0 * x[0] + basis_v0 * x[1])
            current_origin = origin0 + basis_u0 * x[2] + basis_v0 * x[3]
            delta = points - current_origin
            axial = delta @ current_axis
            radial = np.linalg.norm(delta - axial[:, None] * current_axis, axis=1)
            return radial - x[4]

        values, _ = _lm_fit(residual_fn, np.array([0.0, 0.0, 0.0, 0.0, radius]), 20)
        model["axis"] = _unit3(axis0 + basis_u0 * values[0] + basis_v0 * values[1])
        model["center"] = origin0 + basis_u0 * values[2] + basis_v0 * values[3]
        model["r"] = float(values[4])
    residual = float(np.max(np.abs(_model_residual(model, points))))
    if residual > d.fit_tol * 2.0:
        return None
    model["res"] = residual
    return model


def _cone_fit(d, ids, refine=False, spread_floor=0.003, radius_limit_factor=10.0):
    points = _facet_vertices(d, ids)
    if len(points) < 6:
        return None
    if not _normal_spread_ok(d, ids, spread_floor):
        return None
    weights = d.A[ids]
    weighted_normals = d.N[ids] * weights[:, None]
    weighted_offsets = np.sum(d.N[ids] * d.C[ids] * weights[:, None], axis=1)
    if np.linalg.matrix_rank(weighted_normals) < 3:
        return None
    try:
        apex, *_ = np.linalg.lstsq(weighted_normals, weighted_offsets, rcond=None)
    except Exception:
        return None
    directions = points - apex
    lengths = np.linalg.norm(directions, axis=1)
    if np.any(lengths < 1e-6):
        return None
    if float(lengths.max()) > d.diag * radius_limit_factor * 2.0:
        return None
    unit_directions = directions / lengths[:, None]
    axis = _unit3(unit_directions.mean(axis=0))
    dots = np.clip(unit_directions @ axis, -1.0, 1.0)
    angles_from_axis = np.arccos(dots)
    half_angle = float(angles_from_axis.mean())
    if half_angle < math.radians(0.5) or half_angle > math.radians(89.5):
        return None
    model = {
        "kind": "cone",
        "apex": apex,
        "axis": axis,
        "half": half_angle,
        "res": 0.0,
    }
    if refine:
        apex0 = apex
        axis0 = axis
        reference = (
            np.array([1.0, 0.0, 0.0])
            if abs(axis0[0]) < 0.9
            else np.array([0.0, 1.0, 0.0])
        )
        basis_u = _unit3(np.cross(axis0, reference))
        basis_v = np.cross(axis0, basis_u)

        def residual_fn(x):
            current_apex = apex0 + x[:3]
            current_axis = _unit3(axis0 + basis_u * x[3] + basis_v * x[4])
            current_half = x[5]
            delta = points - current_apex
            axial = delta @ current_axis
            radial = np.linalg.norm(delta - axial[:, None] * current_axis, axis=1)
            return radial * math.cos(current_half) - axial * math.sin(current_half)

        try:
            values, _ = _lm_fit(
                residual_fn, np.r_[0.0, 0.0, 0.0, 0.0, 0.0, half_angle], 25
            )
            model["apex"] = apex0 + values[:3]
            model["axis"] = _unit3(axis0 + basis_u * values[3] + basis_v * values[4])
            model["half"] = float(values[5])
        except Exception:
            pass
    residual = float(np.max(np.abs(_model_residual(model, points))))
    if residual > d.fit_tol * 2.0:
        return None
    model["res"] = residual
    return model


def _torus_fit(d, ids, refine=True, spread_floor=0.003, radius_limit_factor=10.0):
    points = _facet_vertices(d, ids)
    if len(points) < 12:
        return None
    if not _normal_spread_ok(d, ids, spread_floor):
        return None
    centroid = points.mean(axis=0)
    covariance = (points - centroid).T @ (points - centroid) / len(points)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    if eigenvalues[1] < 1e-7 or eigenvalues[0] > 0.5 * eigenvalues[1]:
        return None
    axis = _unit3(eigenvectors[:, 0])
    reference = (
        np.array([1.0, 0.0, 0.0])
        if abs(axis[0]) < 0.9
        else np.array([0.0, 1.0, 0.0])
    )
    basis_u = _unit3(np.cross(axis, reference))
    basis_v = np.cross(axis, basis_u)
    normals = d.N[ids]
    weights = d.A[ids]
    normal_u = normals @ basis_u
    normal_v = normals @ basis_v
    magnitude = np.hypot(normal_u, normal_v)
    mask = magnitude > 0.15
    if int(mask.sum()) < 6:
        return None
    point_u = d.C[ids][mask] @ basis_u
    point_v = d.C[ids][mask] @ basis_v
    normal_u = normal_u[mask]
    normal_v = normal_v[mask]
    weight = weights[mask] * magnitude[mask]
    matrix = np.column_stack((-normal_v, normal_u))
    rhs = -normal_v * point_u + normal_u * point_v
    solution, *_ = np.linalg.lstsq(matrix * weight[:, None], rhs * weight, rcond=None)
    origin = basis_u * solution[0] + basis_v * solution[1]
    delta = points - origin
    axial = delta @ axis
    radial = np.linalg.norm(delta - axial[:, None] * axis, axis=1)
    circle_center, minor_radius, _ = _fit_circle_2d(np.column_stack((radial, axial)))
    major_radius = float(circle_center[0])
    axial_center = float(circle_center[1])
    minor_radius = float(minor_radius)
    if (
        major_radius <= 1e-6
        or minor_radius <= 1e-6
        or major_radius < 0.05 * minor_radius
        or major_radius > d.diag * radius_limit_factor
        or minor_radius > d.diag * radius_limit_factor
    ):
        return None
    center = origin + axis * axial_center
    model = {
        "kind": "torus",
        "axis": axis,
        "center": center,
        "R": major_radius,
        "r": minor_radius,
        "res": 0.0,
    }
    if refine:
        axis0 = axis
        origin0 = center
        major0 = major_radius
        minor0 = minor_radius
        basis_u0 = basis_u
        basis_v0 = basis_v

        def residual_fn(x):
            current_axis = _unit3(axis0 + basis_u0 * x[0] + basis_v0 * x[1])
            current_origin = origin0 + basis_u0 * x[2] + basis_v0 * x[3]
            current_major = x[4]
            current_minor = x[5]
            delta = points - current_origin
            axial = delta @ current_axis
            radial = np.linalg.norm(delta - axial[:, None] * current_axis, axis=1)
            return np.hypot(radial - current_major, axial) - current_minor

        try:
            values, _ = _lm_fit(
                residual_fn, np.array([0.0, 0.0, 0.0, 0.0, major_radius, minor_radius]), 30
            )
            model["axis"] = _unit3(axis0 + basis_u0 * values[0] + basis_v0 * values[1])
            model["center"] = origin0 + basis_u0 * values[2] + basis_v0 * values[3]
            model["R"] = float(values[4])
            model["r"] = float(values[5])
        except Exception:
            pass
    if (
        model["R"] <= 1e-6
        or model["r"] <= 1e-6
        or model["R"] < 0.05 * model["r"]
        or model["R"] > d.diag * radius_limit_factor
        or model["r"] > d.diag * radius_limit_factor
    ):
        return None
    residual = float(np.max(np.abs(_model_residual(model, points))))
    if residual > d.fit_tol * 2.0:
        return None
    model["res"] = residual
    return model


_FITTERS = {
    "sphere": _sphere_fit,
    "cylinder": _cylinder_fit,
    "cone": _cone_fit,
    "torus": _torus_fit,
}


def _fit_models(
    d,
    ids,
    refine=False,
    spread_floor=0.003,
    radius_limit_factor=10.0,
    kinds=None,
):
    models = []
    for kind, fitter in _FITTERS.items():
        if kinds is not None and kind not in kinds:
            continue
        try:
            model = fitter(
                d,
                ids,
                refine=refine,
                spread_floor=spread_floor,
                radius_limit_factor=radius_limit_factor,
            )
        except Exception:
            model = None
        if model is not None and _validate(d, ids, model):
            models.append(model)
    models.sort(key=lambda item: item["res"])
    return models


def _classify_planar(d):
    d.planar_facet[:] = False
    d.planar_comps = []
    components = d.comps
    neighbors = d.comp_nb
    max_area = max(float(d.A[ids].sum()) for ids in components.values())
    threshold = 0.005 * max_area
    for root, ids in components.items():
        if not neighbors[root]:
            for facet_index in ids:
                d.planar_facet[facet_index] = True
            d.planar_comps.append((root, ids))
            continue
        if float(d.A[ids].sum()) < threshold:
            continue
        is_curved = False
        for other_root in neighbors[root]:
            other = components[other_root]
            combined = ids + other
            models = _fit_models(
                d,
                combined,
                refine=False,
                spread_floor=1e-9,
                radius_limit_factor=5.0,
            )
            if not models:
                continue
            points = _facet_vertices(d, combined)
            extent = float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))
            for model in models:
                if model["kind"] in ("sphere", "cylinder"):
                    radius = model["r"]
                elif model["kind"] == "torus":
                    radius = max(model["R"], model["r"])
                else:
                    radius = 0.0
                if radius > 2.0 * extent:
                    continue
                if _validate(d, ids, model) and _validate(d, other, model):
                    is_curved = True
                    break
            if is_curved:
                break
        if not is_curved:
            for facet_index in ids:
                d.planar_facet[facet_index] = True
            d.planar_comps.append((root, ids))


def _component_adjacency(d):
    adjacency = {root: set() for root in d.comps}
    for root in d.comps:
        for other in d.comp_nb[root]:
            adjacency[root].add(other)
            adjacency[other].add(root)
    return adjacency


def _area_filtered_group(d, seed_component, components, adjacency, factor=_AREA_FILTER_FACTOR):
    seed_area = float(d.A[components[seed_component]].sum())
    low = seed_area / factor
    high = seed_area * factor
    seen = {seed_component}
    stack = [seed_component]
    while stack:
        current = stack.pop()
        for neighbor in adjacency[current]:
            if neighbor in seen:
                continue
            if d.planar_facet[components[neighbor][0]]:
                continue
            area = float(d.A[components[neighbor]].sum())
            if area < low or area > high:
                continue
            seen.add(neighbor)
            stack.append(neighbor)
    return seen


def _fit_seed_component(d, root, components, adjacency, assigned_components, kinds):
    seed_area = float(d.A[components[root]].sum())

    def collect(low, high, max_count):
        local = [root]
        seen = {root}
        cursor = 0
        while cursor < len(local) and len(local) < max_count:
            current = local[cursor]
            cursor += 1
            neighbors = [
                neighbor
                for neighbor in adjacency[current]
                if neighbor not in seen
                and neighbor in assigned_components
                and not d.planar_facet[components[neighbor][0]]
            ]
            neighbors.sort(key=lambda item: -float(d.A[components[item]].sum()))
            for neighbor in neighbors:
                area = float(d.A[components[neighbor]].sum())
                if area < low or area > high:
                    continue
                seen.add(neighbor)
                local.append(neighbor)
                if len(local) >= max_count:
                    break
        return local

    low = seed_area / _AREA_FILTER_FACTOR
    high = seed_area * _AREA_FILTER_FACTOR
    local = collect(low, high, 512)
    if len(local) < 3:
        local = collect(0.0, 1e30, 512)
    sizes = [len(local)] + [
        size
        for size in [4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384]
        if size < len(local)
    ]
    for count in sizes:
        if count <= 0:
            continue
        region_components = set(local[:count])
        ids = []
        for component in region_components:
            ids.extend(components[component])
        models = _fit_models(
            d,
            ids,
            refine=True,
            kinds=kinds,
            spread_floor=1e-5,
        )
        if models:
            return models[0], region_components
    return None, None


def _grow_component_region(
    d,
    seed_component,
    model,
    components,
    adjacency,
    assigned_components,
    blocked_components,
    tol=None,
):
    region = {seed_component}
    frontier = [seed_component]
    while frontier:
        current = frontier.pop()
        for neighbor in adjacency[current]:
            if neighbor not in assigned_components:
                continue
            if (
                neighbor in region
                or assigned_components[neighbor]
                or neighbor in blocked_components
            ):
                continue
            if _validate(d, components[neighbor], model, tol=tol):
                region.add(neighbor)
                frontier.append(neighbor)
    return region


def _refine_region(d, region_components, kind, components):
    ids = []
    for component in region_components:
        ids.extend(components[component])
    fitter = _FITTERS[kind]
    try:
        model = fitter(d, ids, refine=True)
    except Exception:
        model = None
    if model is None or not _validate(d, ids, model):
        return None
    return model


def _grow_curved_region(
    d,
    seed_component,
    initial_model,
    initial_region,
    components,
    adjacency,
    assigned_components,
    blocked_components,
):
    kind = initial_model["kind"]
    model = initial_model
    region = initial_region
    loose_tolerance = max(2.0 * d.fit_tol, 1.2e-5)
    region = _grow_component_region(
        d,
        seed_component,
        model,
        components,
        adjacency,
        assigned_components,
        blocked_components,
        tol=loose_tolerance,
    )
    for _ in range(4):
        refined = _refine_region(d, region, kind, components)
        if refined is None:
            return None, None
        model = refined
        new_region = _grow_component_region(
            d,
            seed_component,
            model,
            components,
            adjacency,
            assigned_components,
            blocked_components,
        )
        if new_region == region:
            break
        region = new_region
    ids = []
    for component in region:
        ids.extend(components[component])
    if not _validate(d, ids, model):
        return None, None
    return model, region


def _facet_residual(d, facet_index, model):
    points = d.pts[list(d.facets[facet_index])]
    residual = np.abs(_model_residual(model, points))
    return float(np.max(residual)) if len(residual) else 1e9


def _reassign_regions(d, regions, iterations=3):
    if not regions:
        return regions
    for _ in range(iterations):
        facet_region = {}
        for region_index, (_, ids) in enumerate(regions):
            for facet_index in ids:
                facet_region[facet_index] = region_index
        models = [model for model, _ in regions]
        changed = 0
        new_lists = [[] for _ in regions]
        for facet_index in range(d.n):
            if d.planar_facet[facet_index]:
                continue
            current = facet_region.get(facet_index)
            if current is None:
                continue
            candidates = {current}
            for neighbor in d.adj[facet_index]:
                other = facet_region.get(neighbor)
                if other is not None and other != current:
                    candidates.add(other)
            if len(candidates) == 1:
                new_lists[current].append(facet_index)
                continue
            current_residual = _facet_residual(d, facet_index, models[current])
            best = current
            best_residual = current_residual
            for region_index in candidates:
                if region_index == current:
                    continue
                residual = _facet_residual(d, facet_index, models[region_index])
                if (
                    residual < best_residual * 0.8
                    and residual < current_residual - 1e-8
                ):
                    best = region_index
                    best_residual = residual
            if best != current:
                changed += 1
            new_lists[best].append(facet_index)
        kept = []
        for region_index, (model, _) in enumerate(regions):
            if not new_lists[region_index]:
                continue
            ids = new_lists[region_index]
            fitter = _FITTERS[model["kind"]]
            try:
                refined = fitter(d, ids, refine=True)
            except Exception:
                refined = None
            if refined is not None and _validate(d, ids, refined):
                model = refined
            kept.append((model, ids))
        regions = kept
        if changed == 0:
            break
    return regions


def _segment_components(d, kinds=("sphere", "cylinder", "cone"), verbose=False):
    _classify_planar(d)
    components = d.comps
    adjacency = _component_adjacency(d)
    assigned_components = {
        root: False
        for root in components
        if not d.planar_facet[components[root][0]]
    }
    blocked_components = set()
    regions = []
    deferred = set()
    order = [root for root in assigned_components if not assigned_components[root]]
    order.sort(
        key=lambda root: (len(adjacency[root]), float(d.A[components[root]].sum())),
        reverse=True,
    )
    for seed_component in order:
        if (
            assigned_components[seed_component]
            or seed_component in blocked_components
            or seed_component in deferred
        ):
            continue
        model, initial_components = _fit_seed_component(
            d,
            seed_component,
            components,
            adjacency,
            assigned_components,
            kinds,
        )
        if model is None:
            deferred.add(seed_component)
            group = _area_filtered_group(d, seed_component, components, adjacency)
            if len(group) >= 3:
                blocked_components.update(group)
            continue
        model, region_components = _grow_curved_region(
            d,
            seed_component,
            model,
            initial_components,
            components,
            adjacency,
            assigned_components,
            blocked_components,
        )
        if model is None or seed_component not in region_components:
            deferred.add(seed_component)
            continue
        ids = []
        for component in region_components:
            assigned_components[component] = True
            ids.extend(components[component])
        regions.append((model, ids))
        if verbose:
            App.Console.PrintLog(
                f"MeshImport: {model['kind']} region {len(ids)} facets\n"
            )

    remaining = {
        root
        for root in components
        if not d.planar_facet[components[root][0]] and not assigned_components[root]
    }
    leftover_groups = []
    while remaining:
        start = remaining.pop()
        stack = [start]
        group = [start]
        while stack:
            current = stack.pop()
            for neighbor in adjacency[current]:
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    stack.append(neighbor)
                    group.append(neighbor)
        leftover_groups.append(group)
    for group in leftover_groups:
        ids = []
        for component in group:
            ids.extend(components[component])
        models = _fit_models(d, ids, refine=True, kinds=("torus",))
        if not models:
            if verbose:
                App.Console.PrintLog(
                    f"MeshImport: unsupported curved patch with {len(ids)} facets\n"
                )
            continue
        model = models[0]
        regions.append((model, ids))
        for component in group:
            assigned_components[component] = True

    regions = _reassign_regions(d, regions)
    curved_assigned = np.zeros(d.n, dtype=bool)
    for _, ids in regions:
        for facet_index in ids:
            curved_assigned[facet_index] = True
    planar_facets = [
        facet_index
        for facet_index in range(d.n)
        if d.planar_facet[facet_index] and not curved_assigned[facet_index]
    ]
    leftover = [
        facet_index
        for facet_index in range(d.n)
        if not curved_assigned[facet_index] and not d.planar_facet[facet_index]
    ]
    return regions, planar_facets, leftover


def _build_wires(Part, d, facet_ids, tol=_FIT_TOLERANCE, corner_angle=_CORNER_ANGLE):
    facet_set = set(facet_ids)
    boundary_edges = []
    for facet_index in facet_ids:
        a, b, c = d.facets[facet_index]
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            other = [f for f in d.ef[key] if f != facet_index]
            if not other or other[0] not in facet_set:
                boundary_edges.append((u, v))
    outgoing = {}
    for u, v in boundary_edges:
        if u in outgoing:
            raise ValueError("branching boundary")
        outgoing[u] = v
    if set(outgoing.keys()) != set(outgoing.values()):
        raise ValueError("unclosed boundary")
    loops = []
    seen = set()
    for start in list(outgoing):
        if start in seen:
            continue
        loop = [start]
        seen.add(start)
        current = outgoing[start]
        while current != start:
            if current in seen:
                raise ValueError("bad boundary loop")
            seen.add(current)
            loop.append(current)
            current = outgoing[current]
        loops.append(loop)

    wires = []
    for loop in loops:
        length = len(loop)
        corners = []
        for k in range(length):
            previous = d.pts[loop[(k - 1) % length]]
            current = d.pts[loop[k]]
            following = d.pts[loop[(k + 1) % length]]
            direction_in = _unit3(current - previous)
            direction_out = _unit3(following - current)
            turn = math.acos(
                max(-1.0, min(1.0, float(direction_in @ direction_out)))
            )
            if turn > corner_angle:
                corners.append(k)
        if not corners:
            chains = [loop + [loop[0]]]
        else:
            chains = []
            for corner_index, corner in enumerate(corners):
                next_corner = corners[(corner_index + 1) % len(corners)]
                chain = [loop[corner]]
                cursor = corner
                while True:
                    cursor = (cursor + 1) % length
                    chain.append(loop[cursor])
                    if cursor == next_corner:
                        break
                chains.append(chain)

        edges = []
        for chain in chains:
            closed = chain[0] == chain[-1] and len(chain) > 2
            chain_points = d.pts[chain]
            if closed:
                center_points = chain_points.mean(axis=0)
                _, _, vh = np.linalg.svd(
                    chain_points - center_points, full_matrices=False
                )
                plane_normal = _unit3(vh[2])
                basis_u = _unit3(vh[0])
                basis_v = np.cross(plane_normal, basis_u)
                flat = np.column_stack(
                    (
                        (chain_points - center_points) @ basis_u,
                        (chain_points - center_points) @ basis_v,
                    )
                )
                circle_center2d, radius, deviation = _fit_circle_2d(flat)
                if deviation > tol:
                    points_without_duplicate = chain_points[:-1]
                    center_points = points_without_duplicate.mean(axis=0)
                    _, _, vh = np.linalg.svd(
                        points_without_duplicate - center_points, full_matrices=False
                    )
                    plane_normal = _unit3(vh[2])
                    basis_u = _unit3(vh[0])
                    basis_v = np.cross(plane_normal, basis_u)
                    flat = np.column_stack(
                        (
                            (points_without_duplicate - center_points) @ basis_u,
                            (points_without_duplicate - center_points) @ basis_v,
                        )
                    )
                    circle_center2d, radius, deviation = _fit_circle_2d(flat)
                    if deviation > tol:
                        raise ValueError("closed boundary is not circular")
                center = (
                    center_points
                    + basis_u * circle_center2d[0]
                    + basis_v * circle_center2d[1]
                )
                circle = Part.Circle(
                    App.Vector(*map(float, center)),
                    App.Vector(*map(float, plane_normal)),
                    float(radius),
                )
                edges.append(circle.toShape())
            else:
                start_point = chain_points[0]
                end_point = chain_points[-1]
                chord = float(np.linalg.norm(end_point - start_point))
                if chord < 1e-9:
                    raise ValueError("zero boundary edge")
                direction = _unit3(end_point - start_point)
                relative = chain_points - start_point
                perpendicular = relative - (
                    relative @ direction
                )[:, None] * direction
                max_deviation = float(np.max(np.linalg.norm(perpendicular, axis=1)))
                if max_deviation < tol:
                    edges.append(
                        Part.makeLine(
                            App.Vector(*map(float, start_point)),
                            App.Vector(*map(float, end_point)),
                        )
                    )
                else:
                    middle = chain_points[len(chain_points) // 2]
                    plane_normal = np.cross(
                        start_point - middle, end_point - middle
                    )
                    if float(np.linalg.norm(plane_normal)) < 1e-9:
                        raise ValueError("arc boundary is collinear")
                    plane_normal = _unit3(plane_normal)
                    basis_u = _unit3(start_point - middle)
                    basis_v = np.cross(plane_normal, basis_u)
                    flat = np.column_stack(
                        (
                            (chain_points - middle) @ basis_u,
                            (chain_points - middle) @ basis_v,
                        )
                    )
                    _, _, deviation = _fit_circle_2d(flat)
                    if deviation > tol:
                        raise ValueError("open boundary is not circular")
                    edges.append(
                        Part.Arc(
                            App.Vector(*map(float, start_point)),
                            App.Vector(*map(float, middle)),
                            App.Vector(*map(float, end_point)),
                        ).toShape()
                    )
        if not edges:
            raise ValueError("no boundary edges")
        try:
            wire = Part.Wire(edges)
        except Exception:
            try:
                wire = Part.Wire(Part.__sortEdges__(edges))
            except Exception as exc:
                raise ValueError(f"failed to create wire: {exc}") from exc
        if not wire.isClosed():
            raise ValueError("boundary wire is open")
        wires.append(wire)
    return wires


def _plane_face(Part, d, facet_ids, wires):
    ids = np.array(facet_ids)
    normal = (d.N[ids] * d.A[ids, None]).sum(axis=0)
    normal = _unit3(normal)
    points = _facet_vertices(d, facet_ids)
    centroid = points.mean(axis=0)
    if float(np.max(np.abs((points - centroid) @ normal))) > _FIT_TOLERANCE:
        raise ValueError("planar patch is not flat")
    if len(wires) == 1:
        face = Part.Face(wires[0])
    else:
        shape = Part.makeFace(wires, "Part::FaceMakerBullseye")
        faces = list(shape.Faces)
        if len(faces) != 1:
            raise ValueError("planar patch has unexpected loops")
        face = faces[0]
    try:
        bounds = face.ParameterRange
        face_normal = face.normalAt(
            0.5 * (bounds[0] + bounds[1]), 0.5 * (bounds[2] + bounds[3])
        )
        if (
            face_normal.x * normal[0]
            + face_normal.y * normal[1]
            + face_normal.z * normal[2]
            < 0.0
        ):
            face.reverse()
    except Exception:
        try:
            if face.normalAt(0.0, 0.0).dot(App.Vector(*map(float, normal))) < 0.0:
                face.reverse()
        except Exception:
            pass
    return face


def _make_surface(Part, model, axis=None):
    kind = model["kind"]
    if kind == "sphere":
        surface = Part.Sphere()
        surface.Radius = float(model["r"])
        surface.Center = App.Vector(*map(float, model["C"]))
        surface.Axis = App.Vector(*(axis if axis is not None else (0.0, 0.0, 1.0)))
        return surface
    if kind == "cylinder":
        surface = Part.Cylinder()
        surface.Radius = float(model["r"])
        surface.Center = App.Vector(*map(float, model["center"]))
        surface.Axis = App.Vector(*map(float, model["axis"]))
        return surface
    if kind == "torus":
        surface = Part.Toroid()
        surface.MajorRadius = float(model["R"])
        surface.MinorRadius = float(model["r"])
        surface.Center = App.Vector(*map(float, model["center"]))
        surface.Axis = App.Vector(*map(float, model["axis"]))
        return surface
    if kind == "cone":
        apex = np.array(model["apex"], dtype=float)
        axis_vector = _unit3(np.array(model["axis"], dtype=float))
        half_angle = float(model["half"])
        offset = 1.0
        surface = Part.Cone()
        surface.Radius = float(offset * math.tan(half_angle))
        surface.SemiAngle = float(half_angle)
        surface.Center = App.Vector(*map(float, apex + axis_vector * offset))
        surface.Axis = App.Vector(*map(float, axis_vector))
        return surface
    raise ValueError(kind)


def _reverse_wire(Part, wire):
    try:
        reversed_edges = [edge.reversed() for edge in reversed(wire.Edges)]
        return Part.Wire(reversed_edges)
    except Exception:
        try:
            return wire.reversed()
        except Exception:
            return wire


def _try_face(Part, surface_factory, wires, area_target=None):
    candidates = []
    reversed_wires = [_reverse_wire(Part, wire) for wire in wires]
    for wire_variant in (wires, reversed_wires):
        try:
            surface = surface_factory()
            if len(wire_variant) == 1:
                face = Part.Face(surface, wire_variant[0])
            else:
                face = Part.Face(surface, wire_variant)
            try:
                face.fix(_SEW_TOLERANCE, _SEW_TOLERANCE, _SEW_TOLERANCE)
            except Exception:
                pass
            if face is None or face.isNull() or not face.isValid() or face.Area <= 1e-12:
                continue
            candidates.append(face)
        except Exception:
            continue
    if not candidates:
        return None
    if area_target is not None:
        candidates.sort(key=lambda item: abs(item.Area - area_target))
    return candidates[0]


def _wire_circle_info(wire):
    if len(wire.Edges) != 1 or not wire.isClosed():
        return None
    edge = wire.Edges[0]
    try:
        curve = edge.Curve
        if curve.__class__.__name__ != "Circle":
            return None
        return (
            np.array([curve.Center.x, curve.Center.y, curve.Center.z], dtype=float),
            float(curve.Radius),
        )
    except Exception:
        return None


def _orient_face(face, mesh_normal, sample_point):
    try:
        surface = face.Surface
        u, v = surface.parameter(App.Vector(*map(float, sample_point)))
        normal = surface.normal(u, v)
        if (
            normal.x * mesh_normal[0]
            + normal.y * mesh_normal[1]
            + normal.z * mesh_normal[2]
            < 0.0
        ):
            face.reverse()
        return
    except Exception:
        pass
    try:
        bounds = face.ParameterRange
        normal = face.normalAt(
            0.5 * (bounds[0] + bounds[1]), 0.5 * (bounds[2] + bounds[3])
        )
        if (
            normal.x * mesh_normal[0]
            + normal.y * mesh_normal[1]
            + normal.z * mesh_normal[2]
            < 0.0
        ):
            face.reverse()
    except Exception:
        pass


def _curved_face(Part, d, model, facet_ids, wires):
    ids = np.array(facet_ids)
    mesh_normal = (d.N[ids] * d.A[ids, None]).sum(axis=0)
    mesh_normal = _unit3(mesh_normal)
    mesh_area = float(d.A[ids].sum())
    sample_point = d.C[facet_ids[0]]
    kind = model["kind"]
    circle_info = [_wire_circle_info(wire) for wire in wires]
    all_circles = all(item is not None for item in circle_info)
    face = None

    # Full-revolution cylinder/cone/torus faces are built from analytic
    # primitives to avoid periodic-surface seam and complement ambiguities.
    if kind == "cylinder" and all_circles and len(wires) == 2:
        center1, radius1 = circle_info[0]
        center2, radius2 = circle_info[1]
        axis = _unit3(np.array(model["axis"], dtype=float))
        center = np.array(model["center"], dtype=float)
        if (
            abs(radius1 - radius2) < 1e-3
            and abs(radius1 - model["r"]) < 0.05
        ):
            axial1 = float((center1 - center) @ axis)
            axial2 = float((center2 - center) @ axis)
            base = center1 if axial1 <= axial2 else center2
            height = abs(axial2 - axial1)
            try:
                solid = Part.makeCylinder(
                    float((radius1 + radius2) / 2.0),
                    float(height),
                    App.Vector(*map(float, base)),
                    App.Vector(*map(float, axis)),
                )
                candidates = [
                    item
                    for item in solid.Faces
                    if item.Surface.__class__.__name__ == "Cylinder"
                ]
                if candidates:
                    face = candidates[0]
            except Exception:
                face = None
    if face is None and kind == "cone" and all_circles and len(wires) == 2:
        apex = np.array(model["apex"], dtype=float)
        axis = _unit3(np.array(model["axis"], dtype=float))
        items = []
        for center, radius in circle_info:
            items.append((float((center - apex) @ axis), center, radius))
        items.sort(key=lambda item: item[0])
        axial_low, center_low, radius_low = items[0]
        axial_high, _, radius_high = items[1]
        height = axial_high - axial_low
        if height > 1e-6 and radius_low >= 0.0 and radius_high >= 0.0:
            try:
                solid = Part.makeCone(
                    float(radius_low),
                    float(radius_high),
                    float(height),
                    App.Vector(*map(float, center_low)),
                    App.Vector(*map(float, axis)),
                )
                candidates = [
                    item
                    for item in solid.Faces
                    if item.Surface.__class__.__name__ == "Cone"
                ]
                if candidates:
                    face = candidates[0]
            except Exception:
                face = None
    if face is None and kind == "torus" and all_circles and len(wires) == 2:
        center = np.array(model["center"], dtype=float)
        axis = _unit3(np.array(model["axis"], dtype=float))
        major = float(model["R"])
        minor = float(model["r"])
        angles = []
        valid = True
        for center_i, radius_i in circle_info:
            axial = float((center_i - center) @ axis)
            cosine = (radius_i - major) / minor
            sine = axial / minor
            if cosine * cosine + sine * sine > 1.5:
                valid = False
                break
            angles.append(math.degrees(math.atan2(sine, cosine)) % 360.0)
        if valid and len(angles) == 2:
            first, second = angles
            delta = (second - first) % 360.0
            if delta < 1e-6:
                delta = 360.0
            torus_faces = []
            for angle1, angle2 in (
                (first, first + delta),
                (first + delta, first + 360.0),
            ):
                try:
                    solid = Part.makeTorus(
                        major,
                        minor,
                        App.Vector(*map(float, center)),
                        App.Vector(*map(float, axis)),
                        float(angle1),
                        float(angle2),
                        360.0,
                    )
                    candidates = [
                        item
                        for item in solid.Faces
                        if item.Surface.__class__.__name__ == "Toroid"
                    ]
                    if candidates:
                        torus_faces.append(candidates[0])
                except Exception:
                    pass
            if torus_faces:
                torus_faces.sort(key=lambda item: abs(item.Area - mesh_area))
                face = torus_faces[0]

    if face is None and kind == "sphere":
        candidates = []
        for axis in (
            (0.0, 0.0, 1.0),
            (1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, -1.0),
            (-1.0, 0.0, 0.0),
            (0.0, -1.0, 0.0),
        ):
            candidate = _try_face(
                Part,
                lambda axis=axis: _make_surface(Part, model, axis=axis),
                wires,
                area_target=mesh_area,
            )
            if candidate is not None:
                candidates.append(candidate)
        if candidates:
            candidates.sort(key=lambda item: abs(item.Area - mesh_area))
            face = candidates[0]

    if face is None:
        face = _try_face(
            Part,
            lambda: _make_surface(Part, model),
            wires,
            area_target=mesh_area,
        )
        if face is None and kind in ("cylinder", "torus"):
            try:
                if kind == "cylinder":
                    opposite_factory = lambda: _make_surface(
                        Part,
                        {
                            **model,
                            "axis": -np.array(model["axis"], dtype=float),
                        },
                    )
                else:
                    opposite_factory = lambda: _make_surface(
                        Part,
                        {
                            **model,
                            "axis": -np.array(model["axis"], dtype=float),
                        },
                    )
                face = _try_face(
                    Part,
                    opposite_factory,
                    wires,
                    area_target=mesh_area,
                )
            except Exception:
                face = None

    if face is None or face.isNull() or not face.isValid():
        raise ValueError(f"failed to build {kind} face")
    if mesh_area > 1e-9 and abs(face.Area - mesh_area) > max(
        0.10 * mesh_area, 0.1
    ):
        raise ValueError(
            f"{kind} face area mismatch: built {face.Area:.4f} vs mesh {mesh_area:.4f}"
        )
    _orient_face(face, mesh_normal, sample_point)
    return face


def _build_analytic_solid(Part, d):
    regions, planar_facets, leftover = _segment_components(d)
    if leftover:
        return None
    faces = []
    planar_facet_set = set(planar_facets)
    for _, ids in d.planar_comps:
        if not all(facet_index in planar_facet_set for facet_index in ids):
            continue
        try:
            wires = _build_wires(Part, d, ids)
            faces.append(_plane_face(Part, d, ids, wires))
        except Exception:
            return None
    for model, ids in regions:
        try:
            wires = _build_wires(Part, d, ids)
            faces.append(_curved_face(Part, d, model, ids, wires))
        except Exception:
            return None
    if not faces:
        return None
    try:
        shape = Part.makeCompound(faces)
        shape.sewShape(_SEW_TOLERANCE)
        if shape.ShapeType == "Compound" and len(shape.Shells) == 1:
            shape = shape.Shells[0]
        if shape.ShapeType != "Shell" or not shape.isClosed():
            return None
        shape.fix(_SEW_TOLERANCE, _SEW_TOLERANCE, _SEW_TOLERANCE)
        if not shape.isClosed():
            return None
        solid = Part.Solid(shape)
        if solid.isNull() or not solid.isValid() or not solid.isClosed():
            return None
        if solid.Volume < 0.0:
            solid.reverse()
        if abs(solid.Volume - d.signed_volume) > max(
            1e-2, 0.002 * abs(d.signed_volume)
        ):
            return None
        return solid
    except Exception:
        return None


def _buildAnalyticSolid(Part, mesh, tolerance=DEFAULT_TOLERANCE):
    """Rebuild an analytic solid from a closed triangle mesh.

    Connected smooth regions are fitted to planes, cylinders, cones, spheres
    and tori. Tangent-continuous patch boundaries are refined by comparing
    facet residuals of neighbouring fitted surfaces. If any patch cannot be
    represented with a validated analytic surface, None is returned so the
    caller can fall back to the generic planar-facet reconstruction.
    """
    if np is None:
        return None
    try:
        analysis = _analyze_mesh(mesh, tolerance)
        if analysis is None:
            return None
        return _build_analytic_solid(Part, analysis)
    except Exception:
        return None


def _meshToSolids(Part, meshObj, tolerance, mesh=None):
    if mesh is None:
        mesh = meshObj.Mesh
    analytic = _buildAnalyticSolid(Part, mesh, tolerance)
    if analytic is not None:
        return [analytic]

    shape = Part.Shape()
    shape.makeShapeFromMesh(mesh.Topology, tolerance, True)
    if shape.isNull() or not shape.Faces:
        return []

    if shape.ShapeType == "Solid":
        return [shape] if shape.isClosed() and shape.isValid() else []

    if shape.ShapeType == "CompSolid":
        return [
            solid
            for solid in shape.Solids
            if not solid.isNull() and solid.isClosed() and solid.isValid()
        ]

    solids = []
    for shell in shape.Shells:
        solid = _solidFromShell(Part, shell)
        if solid is not None:
            solids.append(solid)
    return solids


def _solidFromShell(Part, shell):
    if not shell.isClosed():
        return None
    try:
        solid = Part.Solid(shell)
    except Exception:
        return None
    if solid.isNull() or not solid.isClosed() or not solid.isValid():
        return None
    return solid


def _refineShape(shape):
    # Unifying tens of thousands of facets only merges a small fraction of them
    # while validity checks dominate the import time; keep the raw solid then.
    if len(shape.Faces) > 2000:
        return shape

    # Fast same-domain unification first. It handles large faceted meshes in
    # under a second, whereas removeSplitter can take tens of seconds on meshes
    # with tens of thousands of faces.
    try:
        import Part

        unifier = Part.ShapeUpgrade.UnifySameDomain(shape, True, True, False)
        unifier.build()
        refined = unifier.shape()
        if refined is not None and not refined.isNull() and refined.isClosed():
            if refined.isValid() and len(refined.Solids) == 1:
                oldVolume = shape.Volume
                newVolume = refined.Volume
                tolerance = 1e-7 * max(1.0, abs(oldVolume), abs(newVolume))
                if abs(newVolume - oldVolume) <= tolerance:
                    return refined
    except Exception:
        pass

    try:
        refined = shape.removeSplitter()
    except Exception:
        return shape
    if refined is None or refined.isNull():
        return shape
    if not refined.isClosed() or not refined.isValid():
        return shape
    return refined


def _createSolidFeature(doc, meshObj, solid, suffix, hasPartDesign):
    solidObj = doc.addObject("Part::Feature", meshObj.Name + "_Solid" + suffix)
    solidObj.Label = meshObj.Label + "_Solid" + suffix
    solidObj.Shape = _refineShape(solid)
    solidObj.Visibility = False
    meshObj.Visibility = False

    if hasPartDesign:
        body = None
        try:
            body = doc.addObject("PartDesign::Body", "Body_" + meshObj.Name + suffix)
            body.Label = meshObj.Label + "_Body" + suffix
            body.BaseFeature = solidObj
            body.Visibility = True
            App.Console.PrintLog(
                f"MeshImport: converted '{meshObj.Label}' to PartDesign Body "
                f"'{body.Label}'\n"
            )
            return
        except Exception as exc:
            if body is not None:
                doc.removeObject(body.Name)
            App.Console.PrintWarning(
                f"MeshImport: failed to create PartDesign Body for '{meshObj.Label}': {exc}\n"
            )

    solidObj.Visibility = True
    App.Console.PrintLog(
        f"MeshImport: converted '{meshObj.Label}' to solid '{solidObj.Label}'\n"
    )


def open(fileName):
    """Open an STL file in a new document and convert it to a solid."""
    Mesh.open(fileName)
    if _isStlFile(fileName) and _autoConvertEnabled():
        _convertNewMeshes(App.ActiveDocument, set())


def insert(fileName, docName=""):
    """Insert an STL file into a document and convert it to a solid."""
    doc = _findDocument(docName)
    existingNames = _meshFeatureNames(doc)
    if docName:
        Mesh.insert(fileName, docName)
    else:
        Mesh.insert(fileName)

    if not (_isStlFile(fileName) and _autoConvertEnabled()):
        return

    if doc is None:
        doc = _findDocument(docName)
        existingNames = set()
    _convertNewMeshes(doc, existingNames)
