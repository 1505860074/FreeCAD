# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileNotice: Part of the FreeCAD project.

"""Import mesh files and optionally convert STL meshes into editable solids.

STL files only contain triangles, so they are imported as Mesh::Feature objects.
When the StlAutoConvertToSolid preference is enabled (the default), each closed
STL mesh is rebuilt as a refined Part::Feature solid and wrapped in a
PartDesign::Body as its BaseFeature. Open meshes and meshes above the
StlAutoConvertMaxFacets limit are left untouched.
"""

import os

import FreeCAD as App
import Mesh

PREF_GROUP = "User parameter:BaseApp/Preferences/Mod/Mesh"
AUTO_CONVERT_PREF = "StlAutoConvertToSolid"
TOLERANCE_PREF = "StlConvertTolerance"
DEFAULT_TOLERANCE = 0.1
MAX_FACETS_PREF = "StlAutoConvertMaxFacets"
DEFAULT_MAX_FACETS = 20000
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
        facetCount = meshObj.Mesh.CountFacets
        if facetCount > maxFacets:
            App.Console.PrintWarning(
                f"MeshImport: mesh '{meshObj.Label}' has {facetCount} triangles, "
                f"above the automatic conversion limit of {maxFacets}; "
                "keeping it as a mesh. Increase 'Max triangles for auto-convert' "
                "in the Mesh Formats preferences or convert it manually with "
                "Part -> Shape from mesh.\n"
            )
            continue
        try:
            solids = _meshToSolids(Part, meshObj, tolerance)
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


def _meshToSolids(Part, meshObj, tolerance):
    shape = Part.Shape()
    shape.makeShapeFromMesh(meshObj.Mesh.Topology, tolerance, True)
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
