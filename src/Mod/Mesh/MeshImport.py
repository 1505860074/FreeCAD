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
_PLANE_TOLERANCE = 1e-2
_AREA_RATIO = 20.0
_CORNER_ANGLE = math.radians(15.0)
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
    if len(x):
        deviation = float(np.max(np.abs(np.hypot(x - cx, y - cy) - radius)))
    else:
        deviation = 1e9
    return np.array([cx, cy]), radius, deviation


def _buildAnalyticSolid(Part, mesh):
    """Rebuild an analytic solid (planes, cylinders, cones) from a closed mesh.

    Returns a valid Solid if every smooth/planar patch could be represented by a
    supported analytic surface with line/circle boundaries, otherwise None so the
    caller can fall back to the generic planar-facet reconstruction.
    """
    if np is None:
        return None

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

    # 1. Merge nearly coplanar adjacent triangles.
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
    for face_list in edge_faces.values():
        i, j = face_list
        if float(normals[i] @ normals[j]) > cos_plane and abs(
            float(normals[i] @ (centers[j] - centers[i]))
        ) < _PLANE_TOLERANCE:
            union(i, j)

    components = {}
    for index in range(facet_count):
        components.setdefault(find(index), []).append(index)

    component_areas = {
        root: float(areas[members].sum()) for root, members in components.items()
    }

    # 2. Group coplanar components across smooth edges into surface patches.
    #    Avoid merging a large planar face with a tangent curved fillet strip by
    #    requiring comparable patch areas.
    component_adjacency = {root: set() for root in components}
    cos_smooth = math.cos(_SMOOTH_ANGLE)
    for face_list in edge_faces.values():
        i, j = face_list
        root_i, root_j = find(i), find(j)
        if root_i == root_j:
            continue
        alignment = float(normals[i] @ normals[j])
        if cos_smooth < alignment <= cos_plane + 1e-12:
            area_i, area_j = component_areas[root_i], component_areas[root_j]
            ratio = max(area_i, area_j) / max(min(area_i, area_j), 1e-12)
            if ratio <= _AREA_RATIO:
                component_adjacency[root_i].add(root_j)
                component_adjacency[root_j].add(root_i)

    visited = set()
    patches = []
    for root in components:
        if root in visited:
            continue
        stack = [root]
        visited.add(root)
        patch = []
        while stack:
            current = stack.pop()
            patch.extend(components[current])
            for neighbor in component_adjacency[current]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    stack.append(neighbor)
        patches.append(patch)

    # Reject unsupported curved patches early before building boundary wires.
    # This keeps the fallback path fast for meshes with free-form or
    # non-axisymmetric curved surfaces (for example filleted STL models).
    for patch in patches:
        component_roots = {find(facet_index) for facet_index in patch}
        if len(component_roots) == 1:
            continue
        vertex_ids = set()
        for facet_index in patch:
            vertex_ids.update(facets[facet_index])
        patch_points = points[list(vertex_ids)]
        patch_normals = normals[patch]
        patch_areas = areas[patch]
        covariance = (patch_normals * patch_areas[:, None]).T @ patch_normals
        _, eigenvectors = np.linalg.eigh(covariance)
        axis = _unit3(eigenvectors[:, 0])
        reference = (
            np.array([1.0, 0.0, 0.0])
            if abs(axis[0]) < 0.9
            else np.array([0.0, 1.0, 0.0])
        )
        basis_u = _unit3(np.cross(axis, reference))
        basis_v = np.cross(axis, basis_u)
        flat = np.column_stack((patch_points @ basis_u, patch_points @ basis_v))
        circle_center, radius, _ = _fit_circle_2d(flat)
        radial = np.hypot(
            flat[:, 0] - circle_center[0], flat[:, 1] - circle_center[1]
        )
        cylinder_deviation = float(np.max(np.abs(radial - radius)))
        angles = np.arctan2(
            flat[:, 1] - circle_center[1], flat[:, 0] - circle_center[0]
        )
        ordered = np.sort(angles)
        gaps = np.diff(np.r_[ordered, ordered[0] + 2.0 * math.pi])
        cylinder_ok = (
            cylinder_deviation < _FIT_TOLERANCE
            and float(gaps.max()) < math.radians(30.0)
            and len(patch) > 2
        )
        cone_ok = False
        if not cylinder_ok:
            try:
                weighted_normals = patch_normals * patch_areas[:, None]
                weighted_d = np.sum(
                    patch_normals * centers[patch] * patch_areas[:, None], axis=1
                )
                apex, *_ = np.linalg.lstsq(weighted_normals, weighted_d, rcond=None)
                directions = patch_points - apex
                lengths = np.linalg.norm(directions, axis=1)
                if np.all(lengths > 1e-6):
                    unit_directions = directions / lengths[:, None]
                    cone_axis = _unit3(unit_directions.mean(axis=0))
                    dots = np.clip(unit_directions @ cone_axis, -1.0, 1.0)
                    angles_from_axis = np.arccos(dots)
                    half_angle = float(angles_from_axis.mean())
                    angle_deviation = float(
                        np.max(np.abs(angles_from_axis - half_angle))
                    )
                    reference2 = (
                        np.array([1.0, 0.0, 0.0])
                        if abs(cone_axis[0]) < 0.9
                        else np.array([0.0, 1.0, 0.0])
                    )
                    u2 = _unit3(np.cross(cone_axis, reference2))
                    v2 = np.cross(cone_axis, u2)
                    angles2 = np.arctan2(unit_directions @ v2, unit_directions @ u2)
                    ordered2 = np.sort(angles2)
                    gaps2 = np.diff(np.r_[ordered2, ordered2[0] + 2.0 * math.pi])
                    cone_ok = (
                        angle_deviation < math.radians(0.5)
                        and float(gaps2.max()) < math.radians(30.0)
                        and half_angle < math.radians(89.0)
                        and float(lengths.max() - lengths.min()) > 1e-3
                    )
            except Exception:
                cone_ok = False
        if not (cylinder_ok or cone_ok):
            return None

    # 3. Rebuild each patch as one analytic face.
    patch_faces = []
    for patch in patches:
        patch_set = set(patch)
        boundary_edges = []
        for facet_index in patch:
            a, b, c = facets[facet_index]
            for u, v in ((a, b), (b, c), (c, a)):
                key = (u, v) if u < v else (v, u)
                other = [f for f in edge_faces[key] if f != facet_index]
                if not other or other[0] not in patch_set:
                    boundary_edges.append((u, v))

        outgoing = {}
        for u, v in boundary_edges:
            outgoing.setdefault(u, []).append(v)
        if any(len(values) != 1 for values in outgoing.values()) or len(outgoing) != len(
            boundary_edges
        ):
            return None
        loops = []
        loop_seen = set()
        for start in list(outgoing):
            if start in loop_seen:
                continue
            loop = [start]
            current = outgoing[start][0]
            loop_seen.add(start)
            while current != start:
                if current in loop_seen:
                    return None
                loop_seen.add(current)
                loop.append(current)
                current = outgoing[current][0]
            loops.append(loop)

        wires = []
        loop_circles = []
        for loop in loops:
            length = len(loop)
            corners = []
            for k in range(length):
                previous = points[loop[(k - 1) % length]]
                current = points[loop[k]]
                following = points[loop[(k + 1) % length]]
                direction_in = _unit3(current - previous)
                direction_out = _unit3(following - current)
                turn = math.acos(
                    max(-1.0, min(1.0, float(direction_in @ direction_out)))
                )
                if turn > _CORNER_ANGLE:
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
                chain_points = points[chain]
                if closed:
                    center_points = chain_points.mean(axis=0)
                    _, _, vh = np.linalg.svd(
                        chain_points - center_points, full_matrices=False
                    )
                    plane_normal = vh[2]
                    basis_u = _unit3(vh[0])
                    basis_v = np.cross(plane_normal, basis_u)
                    flat = np.column_stack(
                        (
                            (chain_points - center_points) @ basis_u,
                            (chain_points - center_points) @ basis_v,
                        )
                    )
                    circle_center2d, radius, deviation = _fit_circle_2d(flat)
                    if deviation > _FIT_TOLERANCE:
                        return None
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
                    loop_circles.append((center, float(radius), plane_normal))
                    edges.append(circle.toShape())
                else:
                    start_point = chain_points[0]
                    end_point = chain_points[-1]
                    direction = _unit3(end_point - start_point)
                    chord_length = float(np.linalg.norm(end_point - start_point))
                    if chord_length < 1e-9:
                        return None
                    relative = chain_points - start_point
                    perpendicular = relative - (
                        relative @ direction
                    )[:, None] * direction
                    max_deviation = float(np.max(np.linalg.norm(perpendicular, axis=1)))
                    if max_deviation < _FIT_TOLERANCE:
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
                            return None
                        plane_normal = _unit3(plane_normal)
                        basis_u = _unit3(start_point - middle)
                        basis_v = np.cross(plane_normal, basis_u)
                        flat = np.column_stack(
                            (
                                (chain_points - middle) @ basis_u,
                                (chain_points - middle) @ basis_v,
                            )
                        )
                        circle_center2d, radius, deviation = _fit_circle_2d(flat)
                        if deviation > _FIT_TOLERANCE:
                            return None
                        edges.append(
                            Part.Arc(
                                App.Vector(*map(float, start_point)),
                                App.Vector(*map(float, middle)),
                                App.Vector(*map(float, end_point)),
                            ).toShape()
                        )
            if not edges:
                return None
            try:
                wire = Part.Wire(edges)
            except Exception:
                try:
                    wire = Part.Wire(Part.__sortEdges__(edges))
                except Exception:
                    return None
            if not wire.isClosed():
                return None
            wires.append(wire)
        if not wires:
            return None

        vertex_ids = set()
        for facet_index in patch:
            vertex_ids.update(facets[facet_index])
        patch_points = points[list(vertex_ids)]
        patch_normals = normals[patch]
        patch_areas = areas[patch]
        average_normal = _unit3((patch_normals * patch_areas[:, None]).sum(axis=0))

        component_roots = {find(facet_index) for facet_index in patch}
        face = None
        if len(component_roots) == 1:
            center = patch_points.mean(axis=0)
            if float(np.max(np.abs((patch_points - center) @ average_normal))) > 0.05:
                return None
            try:
                if len(wires) == 1:
                    face = Part.Face(wires[0])
                else:
                    shape = Part.makeFace(wires, "Part::FaceMakerBullseye")
                    faces = list(shape.Faces)
                    if len(faces) != 1:
                        return None
                    face = faces[0]
            except Exception:
                return None
            try:
                axis = face.Surface.Axis
                if float(axis.x) * average_normal[0] + float(axis.y) * average_normal[1] + float(axis.z) * average_normal[2] < 0.0:
                    face.reverse()
            except Exception:
                pass
        else:
            used_loops = False
            if len(loop_circles) == 2:
                center1, radius1, normal1 = loop_circles[0]
                center2, radius2, normal2 = loop_circles[1]
                delta = center2 - center1
                height = float(np.linalg.norm(delta))
                if height > 1e-6 and abs(abs(float(normal1 @ normal2)) - 1.0) < 1e-4:
                    axis = _unit3(delta)
                    if abs(float(normal1 @ axis)) > 0.9999 and abs(float(normal2 @ axis)) > 0.9999:
                        try:
                            if abs(radius1 - radius2) < 5e-3:
                                solid = Part.makeCylinder(
                                    float((radius1 + radius2) / 2.0),
                                    height,
                                    App.Vector(*map(float, center1)),
                                    App.Vector(*map(float, axis)),
                                )
                                candidates = [
                                    f
                                    for f in solid.Faces
                                    if f.Surface.__class__.__name__ == "Cylinder"
                                ]
                            else:
                                solid = Part.makeCone(
                                    float(radius1),
                                    float(radius2),
                                    height,
                                    App.Vector(*map(float, center1)),
                                    App.Vector(*map(float, axis)),
                                )
                                candidates = [
                                    f
                                    for f in solid.Faces
                                    if f.Surface.__class__.__name__ == "Cone"
                                ]
                            if candidates:
                                face = candidates[0]
                                bounds = face.ParameterRange
                                test_normal = face.normalAt(
                                    0.5 * (bounds[0] + bounds[1]),
                                    0.5 * (bounds[2] + bounds[3]),
                                )
                                if (
                                    test_normal.x * average_normal[0]
                                    + test_normal.y * average_normal[1]
                                    + test_normal.z * average_normal[2]
                                    < 0.0
                                ):
                                    face.reverse()
                                used_loops = True
                        except Exception:
                            face = None
            if not used_loops:
                # Generic cylinder/cone fit fallback (partial surfaces without
                # two closed circular boundary loops are rejected later if the
                # reconstruction cannot produce a closed shell).
                covariance = (patch_normals * patch_areas[:, None]).T @ patch_normals
                _, eigenvectors = np.linalg.eigh(covariance)
                axis = _unit3(eigenvectors[:, 0])
                reference = (
                    np.array([1.0, 0.0, 0.0])
                    if abs(axis[0]) < 0.9
                    else np.array([0.0, 1.0, 0.0])
                )
                basis_u = _unit3(np.cross(axis, reference))
                basis_v = np.cross(axis, basis_u)
                flat = np.column_stack(
                    (patch_points @ basis_u, patch_points @ basis_v)
                )
                circle_center2d, radius, deviation = _fit_circle_2d(flat)
                center = basis_u * circle_center2d[0] + basis_v * circle_center2d[1]
                radial = np.hypot(flat[:, 0] - circle_center2d[0], flat[:, 1] - circle_center2d[1])
                deviation = float(np.max(np.abs(radial - radius)))
                axial = patch_points @ axis
                angles = np.arctan2(
                    flat[:, 1] - circle_center2d[1], flat[:, 0] - circle_center2d[0]
                )
                ordered = np.sort(angles)
                gaps = np.diff(np.r_[ordered, ordered[0] + 2.0 * math.pi])
                full_circle = float(gaps.max()) < math.radians(30.0)
                cone_ok = False
                apex = None
                cone_axis = None
                half_angle = None
                try:
                    weighted_normals = patch_normals * patch_areas[:, None]
                    weighted_d = np.sum(
                        patch_normals * centers[patch] * patch_areas[:, None], axis=1
                    )
                    apex, *_ = np.linalg.lstsq(
                        weighted_normals, weighted_d, rcond=None
                    )
                    directions = patch_points - apex
                    lengths = np.linalg.norm(directions, axis=1)
                    if np.all(lengths > 1e-6):
                        unit_directions = directions / lengths[:, None]
                        cone_axis = _unit3(unit_directions.mean(axis=0))
                        dots = np.clip(unit_directions @ cone_axis, -1.0, 1.0)
                        angles_from_axis = np.arccos(dots)
                        half_angle = float(angles_from_axis.mean())
                        angle_deviation = float(
                            np.max(np.abs(angles_from_axis - half_angle))
                        )
                        reference2 = (
                            np.array([1.0, 0.0, 0.0])
                            if abs(cone_axis[0]) < 0.9
                            else np.array([0.0, 1.0, 0.0])
                        )
                        u2 = _unit3(np.cross(cone_axis, reference2))
                        v2 = np.cross(cone_axis, u2)
                        angles2 = np.arctan2(unit_directions @ v2, unit_directions @ u2)
                        ordered2 = np.sort(angles2)
                        gaps2 = np.diff(np.r_[ordered2, ordered2[0] + 2.0 * math.pi])
                        cone_ok = (
                            angle_deviation < math.radians(0.5)
                            and float(gaps2.max()) < math.radians(30.0)
                            and half_angle < math.radians(89.0)
                            and float(lengths.max() - lengths.min()) > 1e-3
                        )
                except Exception:
                    cone_ok = False
                if deviation < _FIT_TOLERANCE and full_circle and len(patch) > 2:
                    height = float(axial.max() - axial.min())
                    if height < 1e-6:
                        return None
                    base_point = center + axis * float(axial.min())
                    solid = Part.makeCylinder(
                        float(radius),
                        height,
                        App.Vector(*map(float, base_point)),
                        App.Vector(*map(float, axis)),
                    )
                    candidates = [
                        f
                        for f in solid.Faces
                        if f.Surface.__class__.__name__ == "Cylinder"
                    ]
                    if not candidates:
                        return None
                    face = candidates[0]
                    bounds = face.ParameterRange
                    test_normal = face.normalAt(
                        0.5 * (bounds[0] + bounds[1]),
                        0.5 * (bounds[2] + bounds[3]),
                    )
                    if (
                        test_normal.x * average_normal[0]
                        + test_normal.y * average_normal[1]
                        + test_normal.z * average_normal[2]
                        < 0.0
                    ):
                        face.reverse()
                elif cone_ok:
                    projected = patch_points @ cone_axis - float(apex @ cone_axis)
                    if float(projected.min()) < 0.0:
                        cone_axis = -cone_axis
                        projected = -projected
                    t_min, t_max = float(projected.min()), float(projected.max())
                    if t_max - t_min < 1e-6:
                        return None
                    r_min = math.tan(half_angle) * t_min
                    r_max = math.tan(half_angle) * t_max
                    if r_min < 0.0 or r_max < 0.0:
                        return None
                    base_point = apex + cone_axis * t_min
                    solid = Part.makeCone(
                        float(r_min),
                        float(r_max),
                        float(t_max - t_min),
                        App.Vector(*map(float, base_point)),
                        App.Vector(*map(float, cone_axis)),
                    )
                    candidates = [
                        f for f in solid.Faces if f.Surface.__class__.__name__ == "Cone"
                    ]
                    if not candidates:
                        return None
                    face = candidates[0]
                    bounds = face.ParameterRange
                    test_normal = face.normalAt(
                        0.5 * (bounds[0] + bounds[1]),
                        0.5 * (bounds[2] + bounds[3]),
                    )
                    if (
                        test_normal.x * average_normal[0]
                        + test_normal.y * average_normal[1]
                        + test_normal.z * average_normal[2]
                        < 0.0
                    ):
                        face.reverse()
                else:
                    return None
        if face is None or face.isNull():
            return None
        patch_faces.append(face)

    try:
        shape = Part.makeCompound(patch_faces)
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
        if signed_volume > 0.0 and abs(
            solid.Volume - signed_volume
        ) > max(1e-2, 0.01 * signed_volume):
            return None
        return solid
    except Exception:
        return None


def _meshToSolids(Part, meshObj, tolerance, mesh=None):
    if mesh is None:
        mesh = meshObj.Mesh
    analytic = _buildAnalyticSolid(Part, mesh)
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
