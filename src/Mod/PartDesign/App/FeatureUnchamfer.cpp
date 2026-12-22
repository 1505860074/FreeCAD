// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2026                                                    *
 *                                                                         *
 *   This file is part of the FreeCAD CAx development system.              *
 *                                                                         *
 *   This library is free software; you can redistribute it and/or         *
 *   modify it under the terms of the GNU Library General Public           *
 *   License as published by the Free Software Foundation; either          *
 *   version 2 of the License, or (at your option) any later version.      *
 *                                                                         *
 *   This library  is distributed in the hope that it will be useful,      *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
 *   GNU Library General Public License for more details.                  *
 *                                                                         *
 *   You should have received a copy of the GNU Library General Public     *
 *   License along with this library; see the file COPYING.LIB. If not,    *
 *   write to the Free Software Foundation, Inc., 59 Temple Place,         *
 *   Suite 330, Boston, MA  02111-1307, USA                                *
 *                                                                         *
 ***************************************************************************/


#include <algorithm>
#include <cmath>
#include <iomanip>
#include <limits>
#include <map>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepBuilderAPI_MakeSolid.hxx>
#include <BRepBuilderAPI_Sewing.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepClass3d_SolidClassifier.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepGProp.hxx>
#include <BRepLib.hxx>
#include <BRepPrimAPI_MakeRevol.hxx>
#include <BRepTools_History.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <GeomAPI_IntSS.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomLProp_SLProps.hxx>
#include <Geom_Curve.hxx>
#include <Geom_Line.hxx>
#include <Geom_Surface.hxx>
#include <gp_Ax1.hxx>
#include <gp_Circ.hxx>
#include <Precision.hxx>
#include <ShapeUpgrade_UnifySameDomain.hxx>
#include <Standard_Failure.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Solid.hxx>
#include <TopoDS_Wire.hxx>
#include <TopTools_IndexedDataMapOfShapeListOfShape.hxx>
#include <TopTools_IndexedMapOfShape.hxx>
#include <TopTools_ListOfShape.hxx>


#include <Base/Exception.h>
#include <Mod/Part/App/TopoShape.h>
#include <Mod/Part/App/TopoShapeOpCode.h>

#include "FeatureChamfer.h"
#include "FeatureUnchamfer.h"

using namespace PartDesign;


PROPERTY_SOURCE(PartDesign::Unchamfer, PartDesign::DressUp)

namespace
{

constexpr double kPi = 3.14159265358979323846;
constexpr double kMinSize = 1e-6;
constexpr double kParallelCos = 0.9999619230641713;  // cos(0.5 deg)

// Must match the order of DetectedTypeEnums below.
enum class ChamferKind
{
    Unknown = 0,
    EqualDistance = 1,
    TwoDistances = 2,
    DistanceAngle = 3,
    MultiSide = 4,
    Mixed = 5
};

const char* DetectedTypeEnums[]
    = {"Unknown", "Equal distance", "Two distances", "Distance and Angle", "Multi-side", "Mixed", nullptr};

struct ChamferFaceInfo
{
    int faceIndex = 0;
    ChamferKind kind = ChamferKind::Unknown;
    double size = 0.0;
    double size2 = 0.0;
    double angle = 0.0;
    // Raw geometric values measured on the two identified side faces. Kept so that the
    // original Chamfer feature parameters can be mapped onto the inferred geometry.
    double d1 = 0.0;
    double d2 = 0.0;
    double angle1 = 0.0;
    double angle2 = 0.0;
    int sides = 0;
    // True for chamfers on concave edges (material added instead of removed).
    bool concave = false;
    // Side faces selected by the geometric analysis, used by the explicit
    // reconstruction path. Zero means that no suitable pair was found.
    int sideNeighborA = 0;
    int sideNeighborB = 0;
    Handle(Geom_Curve) originalCurve;
};

struct NeighborInfo
{
    int index = 0;
    TopoDS_Face face;
    std::vector<TopoDS_Edge> edges;
};

struct FaceTopology
{
    TopoDS_Shape shape;
    TopoDS_Shape solid;
    TopTools_IndexedMapOfShape faces;
    // face index -> (neighbor face index, shared edge)
    std::map<int, std::vector<std::pair<int, TopoDS_Edge>>> adjacency;
};

inline gp_XYZ toXYZ(const gp_Pnt& p)
{
    return p.XYZ();
}

inline gp_Pnt toPnt(const gp_XYZ& p)
{
    return gp_Pnt(p.X(), p.Y(), p.Z());
}

inline gp_XYZ add(const gp_XYZ& a, const gp_XYZ& b)
{
    return gp_XYZ(a.X() + b.X(), a.Y() + b.Y(), a.Z() + b.Z());
}

inline gp_XYZ sub(const gp_XYZ& a, const gp_XYZ& b)
{
    return gp_XYZ(a.X() - b.X(), a.Y() - b.Y(), a.Z() - b.Z());
}

inline gp_XYZ scale(const gp_XYZ& a, double f)
{
    return gp_XYZ(a.X() * f, a.Y() * f, a.Z() * f);
}

inline double dot(const gp_XYZ& a, const gp_XYZ& b)
{
    return a.X() * b.X() + a.Y() * b.Y() + a.Z() * b.Z();
}

inline gp_XYZ cross(const gp_XYZ& a, const gp_XYZ& b)
{
    return gp_XYZ(
        a.Y() * b.Z() - a.Z() * b.Y(),
        a.Z() * b.X() - a.X() * b.Z(),
        a.X() * b.Y() - a.Y() * b.X()
    );
}

inline double modulus(const gp_XYZ& a)
{
    return std::sqrt(dot(a, a));
}

gp_XYZ lineFoot(const gp_XYZ& p, const gp_XYZ& linePoint, const gp_XYZ& lineDir)
{
    return add(linePoint, scale(lineDir, dot(sub(p, linePoint), lineDir)));
}

double pointLineDistance(const gp_XYZ& p, const gp_XYZ& linePoint, const gp_XYZ& lineDir)
{
    gp_XYZ w = sub(p, linePoint);
    gp_XYZ perpendicular = sub(w, scale(lineDir, dot(w, lineDir)));
    return modulus(perpendicular);
}

bool solve3x3(double M[3][3], const double rhs[3], double out[3])
{
    double A[3][4];
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) {
            A[r][c] = M[r][c];
        }
        A[r][3] = rhs[r];
    }

    for (int col = 0; col < 3; ++col) {
        int pivot = col;
        for (int r = col + 1; r < 3; ++r) {
            if (std::abs(A[r][col]) > std::abs(A[pivot][col])) {
                pivot = r;
            }
        }
        if (std::abs(A[pivot][col]) < 1e-12) {
            return false;
        }
        if (pivot != col) {
            for (int c = col; c < 4; ++c) {
                std::swap(A[pivot][c], A[col][c]);
            }
        }
        for (int r = col + 1; r < 3; ++r) {
            const double factor = A[r][col] / A[col][col];
            for (int c = col; c < 4; ++c) {
                A[r][c] -= factor * A[col][c];
            }
        }
    }

    for (int r = 2; r >= 0; --r) {
        double value = A[r][3];
        for (int c = r + 1; c < 3; ++c) {
            value -= A[r][c] * out[c];
        }
        out[r] = value / A[r][r];
    }
    return true;
}

double angleBetweenNormalsDeg(const gp_XYZ& n1, const gp_XYZ& n2)
{
    double d = std::abs(dot(n1, n2));
    d = std::max(0.0, std::min(1.0, d));
    return std::acos(d) * 180.0 / kPi;
}

GeomAbs_SurfaceType faceSurfaceType(const TopoDS_Face& face)
{
    BRepAdaptor_Surface adapt(face, Standard_False);
    return adapt.GetType();
}

bool faceOutwardNormalAtPoint(const TopoDS_Face& face, const gp_Pnt& point, gp_XYZ& normal)
{
    try {
        BRepAdaptor_Surface adapt(face, Standard_False);
        const GeomAbs_SurfaceType surfaceType = adapt.GetType();
        if (surfaceType == GeomAbs_Plane) {
            gp_Dir direction = adapt.Plane().Axis().Direction();
            if (face.Orientation() == TopAbs_REVERSED) {
                direction.Reverse();
            }
            normal = direction.XYZ();
            return true;
        }
        if (surfaceType == GeomAbs_Cylinder) {
            const gp_Cylinder cylinder = adapt.Cylinder();
            const gp_XYZ axis = cylinder.Axis().Direction().XYZ();
            const gp_XYZ radial = sub(toXYZ(point), cylinder.Location().XYZ());
            gp_XYZ perpendicular = sub(radial, scale(axis, dot(radial, axis)));
            const double length = modulus(perpendicular);
            if (length <= Precision::Confusion()) {
                return false;
            }
            perpendicular = scale(perpendicular, 1.0 / length);
            if (face.Orientation() == TopAbs_REVERSED) {
                perpendicular = scale(perpendicular, -1.0);
            }
            normal = perpendicular;
            return true;
        }
        Handle(Geom_Surface) surface = adapt.GeomSurfaceTransformed();
        if (surface.IsNull()) {
            return false;
        }
        GeomAPI_ProjectPointOnSurf projector(point, surface);
        if (!projector.IsDone() || projector.NbPoints() == 0) {
            return false;
        }
        Standard_Real u = 0.0;
        Standard_Real v = 0.0;
        projector.LowerDistanceParameters(u, v);
        GeomLProp_SLProps props(surface, u, v, 1, Precision::Confusion());
        if (!props.IsNormalDefined()) {
            return false;
        }
        gp_Dir direction = props.Normal();
        if (face.Orientation() == TopAbs_REVERSED) {
            direction.Reverse();
        }
        normal = direction.XYZ();
        return true;
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

bool facePlane(const TopoDS_Face& face, gp_Pln& plane)
{
    try {
        BRepAdaptor_Surface adapt(face, Standard_False);
        if (adapt.GetType() != GeomAbs_Plane) {
            return false;
        }
        plane = adapt.Plane();
        return true;
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

bool intersectPlanes(
    const gp_Pln& planeA,
    const gp_Pln& planeB,
    gp_Pnt& point,
    gp_Dir& direction
)
{
    const gp_XYZ normalA = planeA.Axis().Direction().XYZ();
    const gp_XYZ normalB = planeB.Axis().Direction().XYZ();
    const gp_XYZ lineDirection = cross(normalA, normalB);
    const double norm = modulus(lineDirection);
    if (norm <= Precision::Confusion()) {
        return false;
    }
    const double distanceA = dot(normalA, planeA.Location().XYZ());
    const double distanceB = dot(normalB, planeB.Location().XYZ());
    const gp_XYZ linePoint = scale(
        add(
            scale(cross(normalB, lineDirection), distanceA),
            scale(cross(lineDirection, normalA), distanceB)
        ),
        1.0 / (norm * norm)
    );
    const gp_XYZ unitDirection = scale(lineDirection, 1.0 / norm);
    point = toPnt(linePoint);
    direction = gp_Dir(unitDirection.X(), unitDirection.Y(), unitDirection.Z());
    return true;
}

bool intersectFaceSurfaces(
    const TopoDS_Face& faceA,
    const TopoDS_Face& faceB,
    std::vector<Handle(Geom_Curve)>& curves
)
{
    try {
        BRepAdaptor_Surface adaptA(faceA, Standard_False);
        BRepAdaptor_Surface adaptB(faceB, Standard_False);
        if (adaptA.GetType() == GeomAbs_Plane && adaptB.GetType() == GeomAbs_Plane) {
            gp_Pnt linePoint;
            gp_Dir lineDirection;
            if (!intersectPlanes(adaptA.Plane(), adaptB.Plane(), linePoint, lineDirection)) {
                return false;
            }
            curves.emplace_back(new Geom_Line(gp_Lin(linePoint, lineDirection)));
            return true;
        }
        Handle(Geom_Surface) surfaceA = adaptA.GeomSurfaceTransformed();
        Handle(Geom_Surface) surfaceB = adaptB.GeomSurfaceTransformed();
        if (surfaceA.IsNull() || surfaceB.IsNull()) {
            return false;
        }
        GeomAPI_IntSS intersector(surfaceA, surfaceB, Precision::Confusion());
        if (!intersector.IsDone() || intersector.NbLines() <= 0) {
            return false;
        }
        for (int i = 1; i <= intersector.NbLines(); ++i) {
            Handle(Geom_Curve) curve = intersector.Line(i);
            if (!curve.IsNull()) {
                curves.push_back(curve);
            }
        }
        return !curves.empty();
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

gp_Pnt edgeMidPoint(const TopoDS_Edge& edge)
{
    BRepAdaptor_Curve curve(edge);
    const double first = curve.FirstParameter();
    const double last = curve.LastParameter();
    return curve.Value(0.5 * (first + last));
}

bool edgeLineInfo(const TopoDS_Edge& edge, gp_XYZ& point, gp_XYZ& direction, double& length)
{
    BRepAdaptor_Curve curve(edge);
    if (curve.GetType() != GeomAbs_Line) {
        return false;
    }
    const double first = curve.FirstParameter();
    const double last = curve.LastParameter();
    gp_Pnt p1 = curve.Value(first);
    gp_Pnt p2 = curve.Value(last);
    gp_XYZ dir = sub(toXYZ(p2), toXYZ(p1));
    const double mag = modulus(dir);
    if (mag < Precision::Confusion()) {
        return false;
    }
    direction = scale(dir, 1.0 / mag);
    point = scale(add(toXYZ(p1), toXYZ(p2)), 0.5);
    length = mag;
    return true;
}

bool findLongestLineEdge(
    const std::vector<TopoDS_Edge>& edges,
    gp_XYZ& point,
    gp_XYZ& direction,
    double& length
)
{
    bool found = false;
    double bestLength = -1.0;
    for (const auto& edge : edges) {
        gp_XYZ candidatePoint;
        gp_XYZ candidateDir;
        double candidateLength = 0.0;
        if (!edgeLineInfo(edge, candidatePoint, candidateDir, candidateLength)) {
            continue;
        }
        if (!found || candidateLength > bestLength) {
            found = true;
            bestLength = candidateLength;
            point = candidatePoint;
            direction = candidateDir;
            length = candidateLength;
        }
    }
    return found;
}

bool hasCurvedEdge(const std::vector<TopoDS_Edge>& edges)
{
    for (const auto& edge : edges) {
        BRepAdaptor_Curve curve(edge);
        if (curve.GetType() != GeomAbs_Line) {
            return true;
        }
    }
    return false;
}

class SolidPointClassifier
{
public:
    explicit SolidPointClassifier(const TopoDS_Shape& solid)
    {
        if (solid.IsNull()) {
            return;
        }
        try {
            classifier.Load(solid);
            loaded = true;
        }
        catch (const Standard_Failure&) {
            loaded = false;
        }
    }

    bool isInside(const gp_Pnt& point)
    {
        if (!loaded) {
            return false;
        }
        try {
            classifier.Perform(point, Precision::Confusion());
            return classifier.State() == TopAbs_IN;
        }
        catch (const Standard_Failure&) {
            return false;
        }
    }

private:
    BRepClass3d_SolidClassifier classifier;
    bool loaded = false;
};

double shapeVolume(const TopoDS_Shape& shape)
{
    if (shape.IsNull()) {
        return 0.0;
    }
    try {
        GProp_GProps props;
        BRepGProp::VolumeProperties(shape, props);
        return props.Mass();
    }
    catch (const Standard_Failure&) {
        return 0.0;
    }
}

bool edgeCircleInfo(const TopoDS_Edge& edge, gp_Circ& circle)
{
    try {
        BRepAdaptor_Curve curve(edge);
        if (curve.GetType() != GeomAbs_Circle) {
            return false;
        }
        circle = curve.Circle();
        return circle.Radius() > Precision::Confusion();
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

bool edgeCircleRadius(const TopoDS_Edge& edge, double& radius)
{
    gp_Circ circle;
    if (!edgeCircleInfo(edge, circle)) {
        return false;
    }
    radius = circle.Radius();
    return true;
}

FaceTopology buildTopology(const TopoDS_Shape& shape)
{
    FaceTopology topology;
    topology.shape = shape;
    TopExp::MapShapes(shape, TopAbs_FACE, topology.faces);

    for (TopExp_Explorer explorer(shape, TopAbs_SOLID); explorer.More(); explorer.Next()) {
        topology.solid = explorer.Current();
        break;
    }
    if (topology.solid.IsNull()) {
        topology.solid = shape;
    }

    TopTools_IndexedDataMapOfShapeListOfShape edgeFaces;
    TopExp::MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, edgeFaces);
    for (int i = 1; i <= edgeFaces.Extent(); ++i) {
        const TopoDS_Edge edge = TopoDS::Edge(edgeFaces.FindKey(i));
        const TopTools_ListOfShape& faceList = edgeFaces.FindFromIndex(i);
        std::vector<int> faceIndices;
        for (TopTools_ListIteratorOfListOfShape it(faceList); it.More(); it.Next()) {
            const int faceIndex = topology.faces.FindIndex(it.Value());
            if (faceIndex > 0
                && std::find(faceIndices.begin(), faceIndices.end(), faceIndex) == faceIndices.end()) {
                faceIndices.push_back(faceIndex);
            }
        }
        for (std::size_t a = 0; a < faceIndices.size(); ++a) {
            for (std::size_t b = 0; b < faceIndices.size(); ++b) {
                if (a == b) {
                    continue;
                }
                topology.adjacency[faceIndices[a]].emplace_back(faceIndices[b], edge);
            }
        }
    }
    return topology;
}

std::vector<NeighborInfo> getSharpNeighbors(
    const FaceTopology& topology,
    int faceIndex,
    const TopoDS_Face& face
)
{
    std::map<int, NeighborInfo> grouped;
    const auto it = topology.adjacency.find(faceIndex);
    if (it != topology.adjacency.end()) {
        for (const auto& entry : it->second) {
            const int neighborIndex = entry.first;
            const TopoDS_Edge& edge = entry.second;
            auto groupedIt = grouped.find(neighborIndex);
            if (groupedIt == grouped.end()) {
                NeighborInfo info;
                info.index = neighborIndex;
                info.face = TopoDS::Face(topology.faces.FindKey(neighborIndex));
                groupedIt = grouped.emplace(neighborIndex, info).first;
            }
            auto& edges = groupedIt->second.edges;
            const bool duplicate = std::any_of(
                edges.begin(),
                edges.end(),
                [&edge](const TopoDS_Edge& existing) { return existing.IsSame(edge); }
            );
            if (!duplicate) {
                edges.push_back(edge);
            }
        }
    }

    std::vector<NeighborInfo> result;
    for (auto& item : grouped) {
        NeighborInfo& info = item.second;
        double angle = -1.0;
        for (const auto& edge : info.edges) {
            const gp_Pnt midpoint = edgeMidPoint(edge);
            gp_XYZ normalFace;
            gp_XYZ normalNeighbor;
            if (faceOutwardNormalAtPoint(face, midpoint, normalFace)
                && faceOutwardNormalAtPoint(info.face, midpoint, normalNeighbor)) {
                angle = angleBetweenNormalsDeg(normalFace, normalNeighbor);
                break;
            }
        }
        // A fillet is tangent to its neighbors at the shared edge (angle close to 0).
        // Chamfer faces meet their side faces with a sharp edge. If the angle could not
        // be evaluated keep the neighbor so that the geometric checks can still decide.
        if (angle >= 0.0 && angle < 0.5) {
            continue;
        }
        result.push_back(info);
    }
    return result;
}

bool sameChamferSurface(
    const TopoDS_Face& faceA,
    const TopoDS_Face& faceB,
    const gp_Pnt& sharedPoint,
    double tolerance
)
{
    try {
        BRepAdaptor_Surface adaptA(faceA, Standard_False);
        BRepAdaptor_Surface adaptB(faceB, Standard_False);
        if (adaptA.GetType() != adaptB.GetType()) {
            return false;
        }

        const GeomAbs_SurfaceType type = adaptA.GetType();
        if (type == GeomAbs_Plane) {
            const gp_Pln planeA = adaptA.Plane();
            const gp_Pln planeB = adaptB.Plane();
            const gp_XYZ normalA = planeA.Axis().Direction().XYZ();
            const gp_XYZ normalB = planeB.Axis().Direction().XYZ();
            if (std::abs(dot(normalA, normalB)) < 1.0 - 1e-7) {
                return false;
            }
            const gp_XYZ diff = sub(planeB.Location().XYZ(), planeA.Location().XYZ());
            if (std::abs(dot(diff, normalA)) > tolerance) {
                return false;
            }
        }
        else if (type == GeomAbs_Cone) {
            const gp_Cone coneA = adaptA.Cone();
            const gp_Cone coneB = adaptB.Cone();
            const gp_XYZ axisA = coneA.Axis().Direction().XYZ();
            const gp_XYZ axisB = coneB.Axis().Direction().XYZ();
            if (std::abs(dot(axisA, axisB)) < 1.0 - 1e-7) {
                return false;
            }
            if (std::abs(std::abs(coneA.SemiAngle()) - std::abs(coneB.SemiAngle())) > 1e-6) {
                return false;
            }
            if (modulus(sub(coneA.Apex().XYZ(), coneB.Apex().XYZ())) > tolerance) {
                return false;
            }
        }
        else {
            return false;
        }

        // Only merge faces that lie on the same side of the surface (same outward normal).
        gp_XYZ normalFaceA;
        gp_XYZ normalFaceB;
        if (!faceOutwardNormalAtPoint(faceA, sharedPoint, normalFaceA)
            || !faceOutwardNormalAtPoint(faceB, sharedPoint, normalFaceB)) {
            return false;
        }
        return dot(normalFaceA, normalFaceB) > 0.99;
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

void classifyPairGeometry(ChamferFaceInfo& info)
{
    const double d1 = info.d1;
    const double d2 = info.d2;
    const double tolerance = 1e-5 * std::max(1.0, std::max(d1, d2));
    if (std::abs(d1 - d2) <= tolerance) {
        info.kind = ChamferKind::EqualDistance;
        info.size = 0.5 * (d1 + d2);
        info.size2 = info.size;
        info.angle = info.angle1;
    }
    else {
        info.kind = ChamferKind::TwoDistances;
        if (d1 <= d2) {
            info.size = d1;
            info.size2 = d2;
            info.angle = info.angle1;
        }
        else {
            info.size = d2;
            info.size2 = d1;
            info.angle = info.angle2;
        }
    }
}

void applyChamferFeatureInfo(ChamferFaceInfo& info, const PartDesign::Chamfer* chamfer)
{
    if (!chamfer) {
        return;
    }
    if (info.kind != ChamferKind::EqualDistance && info.kind != ChamferKind::TwoDistances) {
        // Multi-side corner faces are kept as such even when they come from a Chamfer feature.
        return;
    }

    const int type = static_cast<int>(chamfer->ChamferType.getValue());
    const double size = chamfer->Size.getValue();
    const double size2 = chamfer->Size2.getValue();
    const double angle = chamfer->Angle.getValue();
    const bool firstSideMatches = std::abs(info.d1 - size) <= std::abs(info.d2 - size);

    if (type == 0) {
        info.kind = ChamferKind::EqualDistance;
        info.size = size;
        info.size2 = size;
        info.angle = firstSideMatches ? info.angle1 : info.angle2;
    }
    else if (type == 1) {
        info.kind = ChamferKind::TwoDistances;
        info.size = size;
        info.size2 = size2;
        info.angle = firstSideMatches ? info.angle1 : info.angle2;
    }
    else if (type == 2) {
        info.kind = ChamferKind::DistanceAngle;
        info.size = size;
        info.size2 = firstSideMatches ? info.d2 : info.d1;
        info.angle = angle;
    }
}

bool analyzePlanarChamfer(
    const FaceTopology& topology,
    int faceIndex,
    const TopoDS_Face& face,
    SolidPointClassifier& pointClassifier,
    ChamferFaceInfo& out
)
{
    const std::vector<NeighborInfo> neighbors = getSharpNeighbors(topology, faceIndex, face);

    bool haveBest = false;
    double bestScore = -1.0;
    ChamferFaceInfo best;

    for (std::size_t i = 0; i < neighbors.size(); ++i) {
        for (std::size_t j = i + 1; j < neighbors.size(); ++j) {
            const NeighborInfo& sideA = neighbors[i];
            const NeighborInfo& sideB = neighbors[j];

            gp_XYZ pointA;
            gp_XYZ dirA;
            double lengthA = 0.0;
            gp_XYZ pointB;
            gp_XYZ dirB;
            double lengthB = 0.0;
            if (!findLongestLineEdge(sideA.edges, pointA, dirA, lengthA)
                || !findLongestLineEdge(sideB.edges, pointB, dirB, lengthB)) {
                continue;
            }
            // The two side faces of a planar chamfer share straight edges that run parallel
            // to the chamfered edge. This filters out the end faces of the chamfer face.
            if (std::abs(dot(dirA, dirB)) < kParallelCos) {
                continue;
            }

            std::vector<Handle(Geom_Curve)> curves;
            if (!intersectFaceSurfaces(sideA.face, sideB.face, curves)) {
                continue;
            }

            for (const auto& curve : curves) {
                Handle(Geom_Line) line = Handle(Geom_Line)::DownCast(curve);
                if (line.IsNull()) {
                    continue;
                }
                const gp_Lin gpLine = line->Lin();
                const gp_XYZ lineDir = gpLine.Direction().XYZ();
                if (std::abs(dot(lineDir, dirA)) < kParallelCos
                    || std::abs(dot(lineDir, dirB)) < kParallelCos) {
                    continue;
                }
                const gp_XYZ linePoint = gpLine.Location().XYZ();

                const double distA = pointLineDistance(pointA, linePoint, lineDir);
                const double distB = pointLineDistance(pointB, linePoint, lineDir);
                if (distA <= kMinSize || distB <= kMinSize) {
                    continue;
                }

                // Both convex chamfers (removing material) and concave chamfers
                // (filling an internal corner) are valid. For concave chamfers the
                // original sharp edge lies inside the chamfered solid, so the foot
                // point may legitimately be inside; wedge combination decides
                // whether the reconstructed wedge must be fused or cut.
                const gp_XYZ foot = lineFoot(pointA, linePoint, lineDir);
                const bool concaveChamfer = pointClassifier.isInside(toPnt(foot));

                gp_XYZ normalFaceA;
                gp_XYZ normalFaceB;
                gp_XYZ normalA;
                gp_XYZ normalB;
                if (!faceOutwardNormalAtPoint(face, toPnt(pointA), normalFaceA)
                    || !faceOutwardNormalAtPoint(sideA.face, toPnt(pointA), normalA)
                    || !faceOutwardNormalAtPoint(face, toPnt(pointB), normalFaceB)
                    || !faceOutwardNormalAtPoint(sideB.face, toPnt(pointB), normalB)) {
                    continue;
                }
                const double angleA = angleBetweenNormalsDeg(normalFaceA, normalA);
                const double angleB = angleBetweenNormalsDeg(normalFaceB, normalB);
                // A planar facet belonging to a tessellated fillet/cylinder has
                // nearly tangent side neighbours (a few degrees); it must not be
                // mistaken for a tiny planar chamfer face.
                if (angleA < 5.0 || angleB < 5.0) {
                    continue;
                }

                const double score = lengthA + lengthB;
                if (!haveBest || score > bestScore) {
                    best = ChamferFaceInfo {};
                    best.faceIndex = faceIndex;
                    best.d1 = distA;
                    best.d2 = distB;
                    best.angle1 = angleA;
                    best.angle2 = angleB;
                    best.sides = 2;
                    best.concave = concaveChamfer;
                    best.sideNeighborA = sideA.index;
                    best.sideNeighborB = sideB.index;
                    bestScore = score;
                    haveBest = true;
                }
            }
        }
    }

    if (haveBest) {
        classifyPairGeometry(best);
        out = best;
        return true;
    }

    // Multi-side chamfer faces (for example the triangular face formed where several
    // chamfers meet at a corner) are bounded by three or more sharp side faces whose
    // planes meet at the original corner point.
    if (neighbors.size() >= 3) {
        std::vector<gp_Pln> planes;
        bool allPlanes = true;
        for (const auto& neighbor : neighbors) {
            BRepAdaptor_Surface adapt(neighbor.face, Standard_False);
            if (adapt.GetType() != GeomAbs_Plane) {
                allPlanes = false;
                break;
            }
            planes.push_back(adapt.Plane());
        }
        if (allPlanes) {
            double matrix[3][3] = {{0.0}};
            double rhs[3] = {0.0};
            double maxAbsD = 0.0;
            for (const auto& plane : planes) {
                const gp_XYZ normal = plane.Axis().Direction().XYZ();
                const double d = dot(normal, plane.Location().XYZ());
                maxAbsD = std::max(maxAbsD, std::abs(d));
                const double n[3] = {normal.X(), normal.Y(), normal.Z()};
                for (int r = 0; r < 3; ++r) {
                    for (int c = 0; c < 3; ++c) {
                        matrix[r][c] += n[r] * n[c];
                    }
                    rhs[r] += n[r] * d;
                }
            }
            double point[3] = {0.0, 0.0, 0.0};
            if (solve3x3(matrix, rhs, point)) {
                const gp_XYZ corner(point[0], point[1], point[2]);
                double maxResidual = 0.0;
                for (const auto& plane : planes) {
                    const gp_XYZ normal = plane.Axis().Direction().XYZ();
                    const double d = dot(normal, plane.Location().XYZ());
                    maxResidual = std::max(maxResidual, std::abs(dot(normal, corner) - d));
                }
                const double residualTolerance = 1e-5 + 1e-7 * maxAbsD;
                if (maxResidual <= residualTolerance) {
                    GProp_GProps faceProps;
                    BRepGProp::SurfaceProperties(face, faceProps);
                    const gp_Pnt center = faceProps.CentreOfMass();
                    gp_XYZ normalFace;
                    if (faceOutwardNormalAtPoint(face, center, normalFace)) {
                        const double signedDistance
                            = dot(sub(corner, toXYZ(center)), normalFace);
                        // The original corner has to lie outside the chamfered solid.
                        if (signedDistance > residualTolerance) {
                            out = ChamferFaceInfo {};
                            out.faceIndex = faceIndex;
                            out.kind = ChamferKind::MultiSide;
                            out.sides = static_cast<int>(neighbors.size());
                            return true;
                        }
                    }
                }
            }
        }
    }

    return false;
}

bool analyzeConicalChamfer(
    const FaceTopology& topology,
    int faceIndex,
    const TopoDS_Face& face,
    SolidPointClassifier& pointClassifier,
    ChamferFaceInfo& out
)
{
    const std::vector<NeighborInfo> neighbors = getSharpNeighbors(topology, faceIndex, face);

    // A conical chamfer face (chamfer of a circular edge) has two curved side faces.
    // Trimming end faces, if present, only share linear edges and are ignored here.
    std::vector<const NeighborInfo*> sideCandidates;
    for (const auto& neighbor : neighbors) {
        if (hasCurvedEdge(neighbor.edges)) {
            sideCandidates.push_back(&neighbor);
        }
    }
    if (sideCandidates.size() < 2) {
        return false;
    }

    bool haveBest = false;
    double bestScore = std::numeric_limits<double>::max();
    ChamferFaceInfo best;

    for (std::size_t i = 0; i < sideCandidates.size(); ++i) {
        for (std::size_t j = i + 1; j < sideCandidates.size(); ++j) {
            const NeighborInfo& sideA = *sideCandidates[i];
            const NeighborInfo& sideB = *sideCandidates[j];

            std::vector<Handle(Geom_Curve)> curves;
            if (!intersectFaceSurfaces(sideA.face, sideB.face, curves)) {
                continue;
            }

            for (const auto& curve : curves) {
                if (curve.IsNull()) {
                    continue;
                }
                // Two planes intersect in a line; only curved intersections can be the
                // original edge of a conical chamfer face.
                if (!Handle(Geom_Line)::DownCast(curve).IsNull()) {
                    continue;
                }
                TopoDS_Edge originalEdge;
                try {
                    BRepBuilderAPI_MakeEdge edgeMaker(curve);
                    if (!edgeMaker.IsDone()) {
                        continue;
                    }
                    originalEdge = edgeMaker.Edge();
                }
                catch (const Standard_Failure&) {
                    continue;
                }
                if (originalEdge.IsNull()) {
                    continue;
                }
                // Concave conical chamfers (for example around the base of a
                // protruding boss) keep the original edge inside the chamfered
                // solid, so do not reject inside sample points here.
                const gp_Pnt samplePoint = edgeMidPoint(originalEdge);
                const bool concaveChamfer = pointClassifier.isInside(samplePoint);

                // A real chamfer face lies between the two side faces and its boundary
                // curves are offsets of their intersection curve. Compare circular radii so
                // that partial arcs (common for filleted corners) are handled as well. This
                // rejects ordinary conical faces that merely happen to have two curved
                // neighbours.
                double originalRadius = 0.0;
                if (edgeCircleRadius(originalEdge, originalRadius)) {
                    bool sideRadiiKnown = true;
                    double longestSideRadius = 0.0;
                    const NeighborInfo* radiusSides[2] = {&sideA, &sideB};
                    for (const NeighborInfo* side : radiusSides) {
                        double sideRadius = 0.0;
                        bool foundRadius = false;
                        for (const auto& edge : side->edges) {
                            double radius = 0.0;
                            if (edgeCircleRadius(edge, radius)) {
                                sideRadius = std::max(sideRadius, radius);
                                foundRadius = true;
                            }
                        }
                        if (!foundRadius) {
                            sideRadiiKnown = false;
                            break;
                        }
                        longestSideRadius = std::max(longestSideRadius, sideRadius);
                    }
                    if (sideRadiiKnown && longestSideRadius > Precision::Confusion()
                        && originalRadius > 1.5 * longestSideRadius) {
                        continue;
                    }
                }

                double distances[2] = {0.0, 0.0};
                bool distancesOk = true;
                const NeighborInfo* sides[2] = {&sideA, &sideB};
                for (int k = 0; k < 2; ++k) {
                    double minDistance = std::numeric_limits<double>::max();
                    bool found = false;
                    for (const auto& edge : sides[k]->edges) {
                        BRepExtrema_DistShapeShape distance(originalEdge, edge);
                        if (!distance.IsDone()) {
                            continue;
                        }
                        const double value = distance.Value();
                        if (value < minDistance) {
                            minDistance = value;
                            found = true;
                        }
                    }
                    if (!found) {
                        distancesOk = false;
                        break;
                    }
                    distances[k] = minDistance;
                }
                if (!distancesOk || distances[0] <= kMinSize || distances[1] <= kMinSize) {
                    continue;
                }

                const gp_Pnt pointA = edgeMidPoint(sideA.edges.front());
                const gp_Pnt pointB = edgeMidPoint(sideB.edges.front());
                gp_XYZ normalFaceA;
                gp_XYZ normalSideA;
                gp_XYZ normalFaceB;
                gp_XYZ normalSideB;
                if (!faceOutwardNormalAtPoint(face, pointA, normalFaceA)
                    || !faceOutwardNormalAtPoint(sideA.face, pointA, normalSideA)
                    || !faceOutwardNormalAtPoint(face, pointB, normalFaceB)
                    || !faceOutwardNormalAtPoint(sideB.face, pointB, normalSideB)) {
                    continue;
                }
                const double angleA = angleBetweenNormalsDeg(normalFaceA, normalSideA);
                const double angleB = angleBetweenNormalsDeg(normalFaceB, normalSideB);
                if (angleA < 0.5 || angleB < 0.5) {
                    continue;
                }

                const double score = distances[0] + distances[1];
                if (!haveBest || score < bestScore) {
                    best = ChamferFaceInfo {};
                    best.faceIndex = faceIndex;
                    best.d1 = distances[0];
                    best.d2 = distances[1];
                    best.angle1 = angleA;
                    best.angle2 = angleB;
                    best.sides = 2;
                    best.concave = concaveChamfer;
                    best.sideNeighborA = sideA.index;
                    best.sideNeighborB = sideB.index;
                    best.originalCurve = curve;
                    bestScore = score;
                    haveBest = true;
                }
            }
        }
    }

    if (!haveBest) {
        return false;
    }
    classifyPairGeometry(best);
    out = best;
    return true;
}

std::vector<TopoDS_Edge> sharedEdges(
    const FaceTopology& topology,
    int faceIndex,
    int neighborIndex
)
{
    std::vector<TopoDS_Edge> result;
    const auto it = topology.adjacency.find(faceIndex);
    if (it == topology.adjacency.end()) {
        return result;
    }
    for (const auto& entry : it->second) {
        if (entry.first != neighborIndex) {
            continue;
        }
        const TopoDS_Edge& edge = entry.second;
        if (std::none_of(result.begin(), result.end(), [&edge](const TopoDS_Edge& existing) {
                return existing.IsSame(edge);
            })) {
            result.push_back(edge);
        }
    }
    return result;
}

std::vector<TopoDS_Edge> faceBoundaryEdges(const TopoDS_Face& face)
{
    std::vector<TopoDS_Edge> result;
    for (TopExp_Explorer explorer(face, TopAbs_EDGE); explorer.More(); explorer.Next()) {
        const TopoDS_Edge edge = TopoDS::Edge(explorer.Current());
        if (std::none_of(result.begin(), result.end(), [&edge](const TopoDS_Edge& existing) {
                return existing.IsSame(edge);
            })) {
            result.push_back(edge);
        }
    }
    return result;
}

bool lineEdgeEndpoints(const TopoDS_Edge& edge, gp_Pnt& p1, gp_Pnt& p2)
{
    try {
        BRepAdaptor_Curve curve(edge);
        if (curve.GetType() != GeomAbs_Line) {
            return false;
        }
        p1 = curve.Value(curve.FirstParameter());
        p2 = curve.Value(curve.LastParameter());
        return p1.Distance(p2) > Precision::Confusion();
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

bool makePolygonFace(const std::vector<gp_Pnt>& points, TopoDS_Face& face)
{
    if (points.size() < 3) {
        return false;
    }
    try {
        BRepBuilderAPI_MakePolygon polygon;
        for (const auto& point : points) {
            polygon.Add(point);
        }
        polygon.Add(points.front());
        if (!polygon.IsDone()) {
            return false;
        }
        BRepBuilderAPI_MakeFace faceMaker(polygon.Wire());
        if (!faceMaker.IsDone()) {
            return false;
        }
        face = faceMaker.Face();
        return !face.IsNull();
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

bool makePolyhedronSolid(
    const std::vector<std::vector<gp_Pnt>>& facePoints,
    TopoDS_Solid& solid
)
{
    try {
        BRepBuilderAPI_Sewing sewing;
        sewing.SetTolerance(Precision::Confusion());
        for (const auto& points : facePoints) {
            TopoDS_Face face;
            if (!makePolygonFace(points, face)) {
                return false;
            }
            sewing.Add(face);
        }
        sewing.Perform();
        const TopoDS_Shape sewed = sewing.SewedShape();
        if (sewed.IsNull()) {
            return false;
        }

        BRepBuilderAPI_MakeSolid solidMaker;
        int shellCount = 0;
        if (sewed.ShapeType() == TopAbs_SHELL) {
            solidMaker.Add(TopoDS::Shell(sewed));
            shellCount = 1;
        }
        else {
            for (TopExp_Explorer explorer(sewed, TopAbs_SHELL); explorer.More();
                 explorer.Next()) {
                ++shellCount;
                if (shellCount > 1) {
                    return false;
                }
                solidMaker.Add(TopoDS::Shell(explorer.Current()));
            }
        }
        if (shellCount != 1 || !solidMaker.IsDone()) {
            return false;
        }
        TopoDS_Solid built = solidMaker.Solid();
        if (built.IsNull() || !BRepLib::OrientClosedSolid(built)) {
            return false;
        }
        BRepCheck_Analyzer analyzer(built);
        if (!analyzer.IsValid()) {
            return false;
        }
        solid = built;
        return true;
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

bool makeRadialBasis(const gp_Dir& axis, gp_XYZ& u, gp_XYZ& v)
{
    const gp_XYZ axisXYZ = axis.XYZ();
    gp_XYZ reference(1.0, 0.0, 0.0);
    if (std::abs(dot(axisXYZ, reference)) > 0.9) {
        reference = gp_XYZ(0.0, 1.0, 0.0);
    }
    u = sub(reference, scale(axisXYZ, dot(reference, axisXYZ)));
    double length = modulus(u);
    if (length <= Precision::Confusion()) {
        reference = gp_XYZ(0.0, 0.0, 1.0);
        u = sub(reference, scale(axisXYZ, dot(reference, axisXYZ)));
        length = modulus(u);
    }
    if (length <= Precision::Confusion()) {
        return false;
    }
    u = scale(u, 1.0 / length);
    v = cross(axisXYZ, u);
    return true;
}

double normalizeAngle(double angle)
{
    const double twoPi = 2.0 * kPi;
    double result = std::fmod(angle, twoPi);
    if (result < 0.0) {
        result += twoPi;
    }
    return result;
}

double angleOfPoint(
    const gp_Pnt& point,
    const gp_Pnt& center,
    const gp_Dir& axis,
    const gp_XYZ& u,
    const gp_XYZ& v
)
{
    const gp_XYZ delta = sub(point.XYZ(), center.XYZ());
    const gp_XYZ axisXYZ = axis.XYZ();
    const gp_XYZ perpendicular = sub(delta, scale(axisXYZ, dot(delta, axisXYZ)));
    return normalizeAngle(std::atan2(dot(perpendicular, v), dot(perpendicular, u)));
}

bool circularEdgeSpan(
    const TopoDS_Edge& edge,
    const gp_Pnt& center,
    const gp_Dir& axis,
    const gp_XYZ& u,
    const gp_XYZ& v,
    double& startAngle,
    double& spanAngle,
    bool& fullCircle
)
{
    try {
        BRepAdaptor_Curve curve(edge);
        if (curve.GetType() != GeomAbs_Circle) {
            return false;
        }
        const double twoPi = 2.0 * kPi;
        const double first = curve.FirstParameter();
        const double last = curve.LastParameter();
        const gp_Pnt p1 = curve.Value(first);
        const gp_Pnt p2 = curve.Value(last);
        const gp_Pnt pm = curve.Value(0.5 * (first + last));
        const double a1 = angleOfPoint(p1, center, axis, u, v);
        const double a2 = angleOfPoint(p2, center, axis, u, v);
        const double am = angleOfPoint(pm, center, axis, u, v);
        fullCircle = p1.Distance(p2) <= Precision::Confusion() * 10.0
                     && std::abs(last - first) >= twoPi - 1e-5;
        if (fullCircle) {
            startAngle = a1;
            spanAngle = twoPi;
            return true;
        }
        const double ccwEnd = normalizeAngle(a2 - a1);
        const double ccwMid = normalizeAngle(am - a1);
        if (ccwMid <= ccwEnd + 1e-5) {
            startAngle = a1;
            spanAngle = ccwEnd;
        }
        else {
            startAngle = a2;
            spanAngle = normalizeAngle(a1 - a2);
        }
        return spanAngle > Precision::Angular();
    }
    catch (const Standard_Failure&) {
        return false;
    }
}

bool buildPlanarChamferWedge(
    const FaceTopology& topology,
    int faceIndex,
    const ChamferFaceInfo& info,
    TopoDS_Solid& wedge
)
{
    if (info.sideNeighborA <= 0 || info.sideNeighborB <= 0) {
        return false;
    }
    const TopoDS_Face face = TopoDS::Face(topology.faces.FindKey(faceIndex));
    const TopoDS_Face sideA = TopoDS::Face(topology.faces.FindKey(info.sideNeighborA));
    const TopoDS_Face sideB = TopoDS::Face(topology.faces.FindKey(info.sideNeighborB));
    gp_Pln planeA;
    gp_Pln planeB;
    if (!facePlane(sideA, planeA) || !facePlane(sideB, planeB)) {
        return false;
    }
    gp_Pnt linePoint;
    gp_Dir lineDirection;
    if (!intersectPlanes(planeA, planeB, linePoint, lineDirection)) {
        return false;
    }

    const std::vector<TopoDS_Edge> sharedA = sharedEdges(topology, faceIndex, info.sideNeighborA);
    const std::vector<TopoDS_Edge> sharedB = sharedEdges(topology, faceIndex, info.sideNeighborB);
    if (sharedA.size() != 1 || sharedB.size() != 1) {
        return false;
    }
    const TopoDS_Edge sideEdgeA = sharedA.front();
    const TopoDS_Edge sideEdgeB = sharedB.front();
    gp_Pnt sideAEnds[2];
    gp_Pnt sideBEnds[2];
    if (!lineEdgeEndpoints(sideEdgeA, sideAEnds[0], sideAEnds[1])
        || !lineEdgeEndpoints(sideEdgeB, sideBEnds[0], sideBEnds[1])) {
        return false;
    }

    const std::vector<TopoDS_Edge> boundary = faceBoundaryEdges(face);
    if (boundary.size() != 4) {
        return false;
    }
    std::vector<TopoDS_Edge> endEdges;
    for (const auto& edge : boundary) {
        if (edge.IsSame(sideEdgeA) || edge.IsSame(sideEdgeB)) {
            continue;
        }
        endEdges.push_back(edge);
    }
    if (endEdges.size() != 2) {
        return false;
    }

    const double closeTolerance = Precision::Confusion() * 10.0;
    const auto samePoint = [closeTolerance](const gp_Pnt& a, const gp_Pnt& b) {
        return a.Distance(b) <= closeTolerance;
    };
    const auto endpointIndex = [&samePoint](const gp_Pnt& point, const gp_Pnt ends[2]) {
        if (samePoint(point, ends[0])) {
            return 0;
        }
        if (samePoint(point, ends[1])) {
            return 1;
        }
        return -1;
    };

    struct EndInfo
    {
        gp_Pnt qa;
        gp_Pnt qb;
        gp_Pnt origin;
    };
    EndInfo ends[2];
    bool usedA[2] = {false, false};
    bool usedB[2] = {false, false};
    const auto adjIt = topology.adjacency.find(faceIndex);
    if (adjIt == topology.adjacency.end()) {
        return false;
    }

    for (int i = 0; i < 2; ++i) {
        const TopoDS_Edge& endEdge = endEdges[i];
        gp_Pnt edgeStart;
        gp_Pnt edgeEnd;
        if (!lineEdgeEndpoints(endEdge, edgeStart, edgeEnd)) {
            return false;
        }
        const int startA = endpointIndex(edgeStart, sideAEnds);
        const int endA = endpointIndex(edgeEnd, sideAEnds);
        const int startB = endpointIndex(edgeStart, sideBEnds);
        const int endB = endpointIndex(edgeEnd, sideBEnds);
        int indexA = -1;
        int indexB = -1;
        if (startA >= 0 && endB >= 0) {
            indexA = startA;
            indexB = endB;
        }
        else if (endA >= 0 && startB >= 0) {
            indexA = endA;
            indexB = startB;
        }
        else {
            return false;
        }
        if (usedA[indexA] || usedB[indexB]) {
            return false;
        }
        usedA[indexA] = true;
        usedB[indexB] = true;
        ends[i].qa = sideAEnds[indexA];
        ends[i].qb = sideBEnds[indexB];

        int endNeighbor = 0;
        for (const auto& entry : adjIt->second) {
            if (!entry.second.IsSame(endEdge)) {
                continue;
            }
            if (entry.first == info.sideNeighborA || entry.first == info.sideNeighborB) {
                continue;
            }
            if (endNeighbor == 0) {
                endNeighbor = entry.first;
            }
            else if (endNeighbor != entry.first) {
                return false;
            }
        }
        if (endNeighbor <= 0) {
            return false;
        }
        gp_Pln endPlane;
        if (!facePlane(TopoDS::Face(topology.faces.FindKey(endNeighbor)), endPlane)) {
            return false;
        }
        const gp_XYZ normal = endPlane.Axis().Direction().XYZ();
        const double planeDistance = dot(normal, endPlane.Location().XYZ());
        const double denominator = dot(normal, lineDirection.XYZ());
        if (std::abs(denominator) <= Precision::Confusion()) {
            return false;
        }
        const double t = (planeDistance - dot(normal, linePoint.XYZ())) / denominator;
        ends[i].origin = toPnt(add(linePoint.XYZ(), scale(lineDirection.XYZ(), t)));
    }
    if (!usedA[0] || !usedA[1] || !usedB[0] || !usedB[1]) {
        return false;
    }

    const std::vector<std::vector<gp_Pnt>> wedgeFaces = {
        {ends[0].qa, ends[1].qa, ends[1].qb, ends[0].qb},
        {ends[0].origin, ends[1].origin, ends[1].qa, ends[0].qa},
        {ends[0].qb, ends[1].qb, ends[1].origin, ends[0].origin},
        {ends[0].qa, ends[0].qb, ends[0].origin},
        {ends[1].qb, ends[1].qa, ends[1].origin},
    };
    if (!makePolyhedronSolid(wedgeFaces, wedge)) {
        return false;
    }
    return shapeVolume(wedge) > Precision::Confusion();
}

bool buildConicalChamferWedge(
    const FaceTopology& topology,
    int faceIndex,
    const ChamferFaceInfo& info,
    TopoDS_Solid& wedge
)
{
    if (info.sideNeighborA <= 0 || info.sideNeighborB <= 0 || info.originalCurve.IsNull()) {
        return false;
    }
    const TopoDS_Face face = TopoDS::Face(topology.faces.FindKey(faceIndex));
    BRepAdaptor_Surface faceAdaptor(face, Standard_False);
    if (faceAdaptor.GetType() != GeomAbs_Cone) {
        return false;
    }
    TopoDS_Edge originalEdge;
    try {
        BRepBuilderAPI_MakeEdge edgeMaker(info.originalCurve);
        if (!edgeMaker.IsDone()) {
            return false;
        }
        originalEdge = edgeMaker.Edge();
    }
    catch (const Standard_Failure&) {
        return false;
    }
    gp_Circ originalCircle;
    if (!edgeCircleInfo(originalEdge, originalCircle)) {
        return false;
    }
    const gp_Dir axis = originalCircle.Axis().Direction();
    if (std::abs(dot(axis.XYZ(), faceAdaptor.Cone().Axis().Direction().XYZ())) < 1.0 - 1e-6) {
        return false;
    }
    const gp_Pnt center = originalCircle.Location();

    const std::vector<TopoDS_Edge> sharedA = sharedEdges(topology, faceIndex, info.sideNeighborA);
    const std::vector<TopoDS_Edge> sharedB = sharedEdges(topology, faceIndex, info.sideNeighborB);
    TopoDS_Edge sideEdgeA;
    TopoDS_Edge sideEdgeB;
    gp_Circ sideCircleA;
    gp_Circ sideCircleB;
    bool foundA = false;
    bool foundB = false;
    for (const auto& edge : sharedA) {
        gp_Circ circle;
        if (edgeCircleInfo(edge, circle)) {
            if (foundA) {
                return false;
            }
            sideEdgeA = edge;
            sideCircleA = circle;
            foundA = true;
        }
    }
    for (const auto& edge : sharedB) {
        gp_Circ circle;
        if (edgeCircleInfo(edge, circle)) {
            if (foundB) {
                return false;
            }
            sideEdgeB = edge;
            sideCircleB = circle;
            foundB = true;
        }
    }
    if (!foundA || !foundB) {
        return false;
    }

    const double axisTolerance = 1e-4 * std::max(1.0, originalCircle.Radius());
    const auto centerOnAxis = [&axis, &center, axisTolerance](const gp_Pnt& candidate) {
        const gp_XYZ delta = sub(candidate.XYZ(), center.XYZ());
        const gp_XYZ axial = scale(axis.XYZ(), dot(delta, axis.XYZ()));
        return modulus(sub(delta, axial)) <= axisTolerance;
    };
    if (!centerOnAxis(sideCircleA.Location()) || !centerOnAxis(sideCircleB.Location())
        || std::abs(dot(sideCircleA.Axis().Direction().XYZ(), axis.XYZ())) < 1.0 - 1e-6
        || std::abs(dot(sideCircleB.Axis().Direction().XYZ(), axis.XYZ())) < 1.0 - 1e-6) {
        return false;
    }

    gp_XYZ u;
    gp_XYZ v;
    if (!makeRadialBasis(axis, u, v)) {
        return false;
    }
    double startA = 0.0;
    double spanA = 0.0;
    double startB = 0.0;
    double spanB = 0.0;
    bool fullA = false;
    bool fullB = false;
    if (!circularEdgeSpan(sideEdgeA, center, axis, u, v, startA, spanA, fullA)
        || !circularEdgeSpan(sideEdgeB, center, axis, u, v, startB, spanB, fullB)) {
        return false;
    }
    double startAngle = 0.0;
    double sweepAngle = 0.0;
    if (fullA && fullB) {
        sweepAngle = 2.0 * kPi;
    }
    else {
        if (fullA != fullB) {
            return false;
        }
        double startDiff = normalizeAngle(startA - startB);
        startDiff = std::min(startDiff, 2.0 * kPi - startDiff);
        if (startDiff > 1e-3 || std::abs(spanA - spanB) > 1e-3) {
            return false;
        }
        startAngle = startA;
        sweepAngle = spanA;
    }
    if (sweepAngle <= Precision::Angular() || sweepAngle > 2.0 * kPi + 1e-5) {
        return false;
    }
    sweepAngle = std::min(sweepAngle, 2.0 * kPi);

    const gp_XYZ radial = add(scale(u, std::cos(startAngle)), scale(v, std::sin(startAngle)));
    const auto circlePoint = [&radial](const gp_Circ& circle) {
        return toPnt(add(circle.Location().XYZ(), scale(radial, circle.Radius())));
    };
    TopoDS_Face profile;
    if (!makePolygonFace(
            {circlePoint(originalCircle), circlePoint(sideCircleA), circlePoint(sideCircleB)},
            profile
        )) {
        return false;
    }

    const gp_Ax1 revolutionAxis(center, axis);
    BRepPrimAPI_MakeRevol revMaker(profile, revolutionAxis, sweepAngle);
    if (!revMaker.IsDone()) {
        return false;
    }
    const TopoDS_Shape revolved = revMaker.Shape();
    if (revolved.IsNull()) {
        return false;
    }
    TopoDS_Solid built;
    if (revolved.ShapeType() == TopAbs_SOLID) {
        built = TopoDS::Solid(revolved);
    }
    else {
        TopExp_Explorer solidExplorer(revolved, TopAbs_SOLID);
        if (!solidExplorer.More()) {
            return false;
        }
        built = TopoDS::Solid(solidExplorer.Current());
        solidExplorer.Next();
        if (solidExplorer.More()) {
            return false;
        }
    }
    if (built.IsNull() || !BRepLib::OrientClosedSolid(built)) {
        return false;
    }
    BRepCheck_Analyzer analyzer(built);
    if (!analyzer.IsValid() || shapeVolume(built) <= Precision::Confusion()) {
        return false;
    }
    wedge = built;
    return true;
}

bool combineWedgeWithBase(
    const Part::TopoShape& baseShape,
    const TopoDS_Solid& wedgeSolid,
    SolidPointClassifier& pointClassifier,
    Part::TopoShape& result
)
{
    const double wedgeVolume = shapeVolume(wedgeSolid);
    if (wedgeVolume <= Precision::Confusion()) {
        return false;
    }
    GProp_GProps props;
    BRepGProp::VolumeProperties(wedgeSolid, props);
    const gp_Pnt centroid = props.CentreOfMass();
    const bool wedgeInside = pointClassifier.isInside(centroid);

    Part::TopoShape wedgeShape(0);
    wedgeShape.setShape(wedgeSolid);
    try {
        if (wedgeInside) {
            result = baseShape.makeElementCut(wedgeShape);
        }
        else {
            result = baseShape.makeElementFuse(wedgeShape);
        }
    }
    catch (const Base::Exception&) {
        return false;
    }
    catch (const Standard_Failure&) {
        return false;
    }
    if (result.isNull() || !result.isValid() || result.countSubShapes(TopAbs_SOLID) != 1) {
        return false;
    }

    const double baseVolume = shapeVolume(baseShape.getShape());
    const double resultVolume = shapeVolume(result.getShape());
    const double expectedDelta = wedgeInside ? -wedgeVolume : wedgeVolume;
    const double tolerance = 1e-7 * std::max({1.0, std::abs(baseVolume), std::abs(wedgeVolume)});
    return std::abs((resultVolume - baseVolume) - expectedDelta) <= tolerance;
}

bool tryReconstructChamferFace(
    const FaceTopology& topology,
    int faceIndex,
    const ChamferFaceInfo& info,
    const Part::TopoShape& baseShape,
    SolidPointClassifier& pointClassifier,
    Part::TopoShape& result,
    TopoDS_Solid& wedgeSolid
)
{
    try {
        const TopoDS_Face face = TopoDS::Face(topology.faces.FindKey(faceIndex));
        const GeomAbs_SurfaceType surfaceType = faceSurfaceType(face);
        TopoDS_Solid wedge;
        bool built = false;
        if (surfaceType == GeomAbs_Plane) {
            built = buildPlanarChamferWedge(topology, faceIndex, info, wedge);
        }
        else if (surfaceType == GeomAbs_Cone) {
            built = buildConicalChamferWedge(topology, faceIndex, info, wedge);
        }
        if (!built || !combineWedgeWithBase(baseShape, wedge, pointClassifier, result)) {
            return false;
        }
        wedgeSolid = wedge;
        return true;
    }
    catch (const Base::Exception&) {
        return false;
    }
    catch (const Standard_Failure&) {
        return false;
    }
    catch (...) {
        return false;
    }
}

std::string formatChamferInfo(const ChamferFaceInfo& info)
{
    std::ostringstream stream;
    stream << std::fixed << std::setprecision(3);
    stream << "Face" << info.faceIndex << ": ";
    switch (info.kind) {
        case ChamferKind::EqualDistance:
            stream << "Equal distance, Size=" << info.size << " mm, Angle=" << info.angle
                   << " deg";
            break;
        case ChamferKind::TwoDistances:
            stream << "Two distances, Size=" << info.size << " mm, Size2=" << info.size2
                   << " mm, Angle=" << info.angle << " deg";
            break;
        case ChamferKind::DistanceAngle:
            stream << "Distance and Angle, Size=" << info.size << " mm, Size2=" << info.size2
                   << " mm, Angle=" << info.angle << " deg";
            break;
        case ChamferKind::MultiSide:
            stream << "Multi-side (" << info.sides << " sides)";
            break;
        default:
            stream << "Unknown";
            break;
    }
    return stream.str();
}

/// Maps element names through OCCT's same-domain unification history.
class HistoryShapeMapper: public Part::TopoShape::Mapper
{
public:
    explicit HistoryShapeMapper(const Handle(BRepTools_History)& history)
        : history(history)
    {}

    const std::vector<TopoDS_Shape>& generated(const TopoDS_Shape& shape) const override
    {
        return copy(history->Generated(shape));
    }

    const std::vector<TopoDS_Shape>& modified(const TopoDS_Shape& shape) const override
    {
        return copy(history->Modified(shape));
    }

private:
    const std::vector<TopoDS_Shape>& copy(const TopTools_ListOfShape& shapes) const
    {
        _res.clear();
        for (TopTools_ListIteratorOfListOfShape it(shapes); it.More(); it.Next()) {
            _res.push_back(it.Value());
        }
        return _res;
    }

    Handle(BRepTools_History) history;
};

}  // namespace


Unchamfer::Unchamfer()
{
    const char* group = "Unchamfer";
    ADD_PROPERTY_TYPE(
        DetectedType,
        (0L),
        group,
        App::Prop_ReadOnly,
        QT_TRANSLATE_NOOP(
            "App::Property",
            "Inferred chamfer form of the restored face: Equal distance, Two distances, "
            "Distance and Angle or Multi-side"
        )
    );
    DetectedType.setEnums(DetectedTypeEnums);

    ADD_PROPERTY_TYPE(
        DetectedSize,
        (0.0),
        group,
        App::Prop_ReadOnly,
        QT_TRANSLATE_NOOP(
            "App::Property",
            "Inferred size along the reference side face of the first restored chamfer face"
        )
    );
    ADD_PROPERTY_TYPE(
        DetectedSize2,
        (0.0),
        group,
        App::Prop_ReadOnly,
        QT_TRANSLATE_NOOP(
            "App::Property",
            "Inferred second size (or equivalent second size) of the first restored chamfer face"
        )
    );
    ADD_PROPERTY_TYPE(
        DetectedAngle,
        (0.0),
        group,
        App::Prop_ReadOnly,
        QT_TRANSLATE_NOOP(
            "App::Property",
            "Inferred angle between the chamfer face and the reference side face"
        )
    );
    ADD_PROPERTY_TYPE(
        DetectedDetails,
        (""),
        group,
        App::Prop_ReadOnly,
        QT_TRANSLATE_NOOP("App::Property", "Per-face chamfer detection results")
    );
}

short Unchamfer::mustExecute() const
{
    return DressUp::mustExecute();
}

TopoShape Unchamfer::refineShapeIfActive(
    const TopoShape& oldShape,
    const RefineErrorPolicy onError
) const
{
    if (!Refine.getValue() || oldShape.isNull()) {
        return oldShape;
    }

    try {
        ShapeUpgrade_UnifySameDomain unifier(oldShape.getShape(), true, true, false);
        unifier.Build();
        const TopoDS_Shape& unified = unifier.Shape();
        const Handle(BRepTools_History) history = unifier.History();
        if (!unified.IsNull() && !history.IsNull()) {
            TopoShape refined(0, oldShape.Hasher);
            HistoryShapeMapper mapper(history);
            refined.makeShapeWithElementMap(
                unified,
                mapper,
                {oldShape},
                Part::OpCodes::Refine
            );
            refined.fixSolidOrientation();

            const double oldVolume = shapeVolume(oldShape.getShape());
            const double newVolume = shapeVolume(refined.getShape());
            const double tolerance = 1e-7
                * std::max(1.0, std::max(std::abs(oldVolume), std::abs(newVolume)));
            int solidCount = 0;
            for (TopExp_Explorer it(refined.getShape(), TopAbs_SOLID); it.More(); it.Next()) {
                ++solidCount;
            }
            if (refined.isValid() && solidCount == 1
                && std::abs(newVolume - oldVolume) <= tolerance) {
                return refined;
            }
        }
    }
    catch (const Standard_Failure&) {
        // Fall back to the shared legacy refinement below.
    }
    catch (const Base::Exception&) {
        // Fall back to the shared legacy refinement below.
    }

    return FeatureRefine::refineShapeIfActive(oldShape, onError);
}

App::DocumentObjectExecReturn* Unchamfer::execute()
{
    if (onlyHaveRefined()) {
        return App::DocumentObject::StdReturn;
    }

    previewToolShape = Part::TopoShape(0);

    auto resetDetection = [this]() {
        DetectedType.setValue(0L);
        DetectedSize.setValue(0.0);
        DetectedSize2.setValue(0.0);
        DetectedAngle.setValue(0.0);
        DetectedDetails.setValue("");
    };

    Part::TopoShape baseShape;
    try {
        baseShape = getBaseTopoShape();
    }
    catch (const Base::Exception& e) {
        resetDetection();
        return new App::DocumentObjectExecReturn(e.what());
    }
    baseShape.setTransform(Base::Matrix4D());

    std::vector<Part::TopoShape> selectedFaces;
    try {
        selectedFaces = getFaces(baseShape);
    }
    catch (const Base::Exception& e) {
        resetDetection();
        return new App::DocumentObjectExecReturn(e.what());
    }
    catch (const Standard_Failure& e) {
        resetDetection();
        return new App::DocumentObjectExecReturn(e.GetMessageString());
    }
    if (selectedFaces.empty()) {
        this->positionByBaseFeature();
        resetDetection();
        this->Shape.setValue(getSolid(baseShape));
        return App::DocumentObject::StdReturn;
    }

    this->positionByBaseFeature();

    try {
        const TopoDS_Shape shape = baseShape.getShape();
        const FaceTopology topology = buildTopology(shape);
        SolidPointClassifier pointClassifier(topology.solid);

        std::vector<int> group;
        for (const auto& selectedFace : selectedFaces) {
            const TopoDS_Shape faceShape = selectedFace.getShape();
            if (faceShape.IsNull() || faceShape.ShapeType() != TopAbs_FACE) {
                resetDetection();
                return new App::DocumentObjectExecReturn(
                    QT_TRANSLATE_NOOP("Exception", "Unchamfer works only on faces")
                );
            }
            const int index = topology.faces.FindIndex(faceShape);
            if (index <= 0) {
                resetDetection();
                return new App::DocumentObjectExecReturn(
                    QT_TRANSLATE_NOOP("Exception", "Selected face does not belong to the base shape")
                );
            }
            if (std::find(group.begin(), group.end(), index) == group.end()) {
                group.push_back(index);
            }
        }

        // Automatically extend the selection to connected faces that belong to the same
        // chamfer surface (for example when a chamfer face was split into several faces).
        for (std::size_t current = 0; current < group.size(); ++current) {
            const int currentIndex = group[current];
            const TopoDS_Face currentFace = TopoDS::Face(topology.faces.FindKey(currentIndex));
            const auto adjacencyIt = topology.adjacency.find(currentIndex);
            if (adjacencyIt == topology.adjacency.end()) {
                continue;
            }
            for (const auto& entry : adjacencyIt->second) {
                const int neighborIndex = entry.first;
                if (std::find(group.begin(), group.end(), neighborIndex) != group.end()) {
                    continue;
                }
                const TopoDS_Face neighborFace = TopoDS::Face(topology.faces.FindKey(neighborIndex));
                if (sameChamferSurface(
                        currentFace,
                        neighborFace,
                        edgeMidPoint(entry.second),
                        1e-5
                    )) {
                    group.push_back(neighborIndex);
                }
            }
        }
        std::sort(group.begin(), group.end());

        auto* baseChamfer = freecad_cast<PartDesign::Chamfer*>(Base.getValue());

        std::vector<ChamferFaceInfo> infos;
        std::vector<Part::TopoShape> facesToRemove;
        std::ostringstream details;

        for (const int faceIndex : group) {
            const TopoDS_Face face = TopoDS::Face(topology.faces.FindKey(faceIndex));
            ChamferFaceInfo info;
            info.faceIndex = faceIndex;
            bool recognized = false;
            const GeomAbs_SurfaceType surfaceType = faceSurfaceType(face);
            if (surfaceType == GeomAbs_Plane) {
                recognized
                    = analyzePlanarChamfer(topology, faceIndex, face, pointClassifier, info);
            }
            else if (surfaceType == GeomAbs_Cone) {
                recognized
                    = analyzeConicalChamfer(topology, faceIndex, face, pointClassifier, info);
            }
            if (!recognized) {
                resetDetection();
                std::ostringstream message;
                message << "Face" << faceIndex << " is not a recognized chamfer face";
                return new App::DocumentObjectExecReturn(message.str());
            }

            applyChamferFeatureInfo(info, baseChamfer);
            infos.push_back(info);
            details << formatChamferInfo(info) << "\n";

            const std::string faceName = "Face" + std::to_string(faceIndex);
            Part::TopoShape faceShape;
            try {
                faceShape = baseShape.getSubTopoShape(faceName.c_str());
            }
            catch (const Base::Exception&) {
                faceShape.setShape(face);
            }
            catch (const Standard_Failure&) {
                faceShape.setShape(face);
            }
            if (faceShape.isNull()) {
                faceShape.setShape(face);
            }
            facesToRemove.push_back(faceShape);
        }

        ChamferKind aggregatedKind = infos.front().kind;
        for (const auto& info : infos) {
            if (info.kind != aggregatedKind) {
                aggregatedKind = ChamferKind::Mixed;
                break;
            }
        }

        DetectedType.setValue(static_cast<long>(static_cast<int>(aggregatedKind)));
        DetectedSize.setValue(infos.front().size);
        DetectedSize2.setValue(infos.front().size2);
        DetectedAngle.setValue(infos.front().angle);
        DetectedDetails.setValue(details.str());

        Part::TopoShape res(0);
        TopoDS_Solid previewWedge;
        bool usedExplicitReconstruction = false;
        if (group.size() == 1 && infos.size() == 1) {
            usedExplicitReconstruction = tryReconstructChamferFace(
                topology,
                group.front(),
                infos.front(),
                baseShape,
                pointClassifier,
                res,
                previewWedge
            );
        }
        if (!usedExplicitReconstruction) {
            std::vector<ChamferFaceInfo> concaveInfos;
            std::vector<Part::TopoShape> defeatureFaces;
            for (std::size_t i = 0; i < infos.size(); ++i) {
                if (infos[i].concave) {
                    concaveInfos.push_back(infos[i]);
                }
                else {
                    defeatureFaces.push_back(facesToRemove[i]);
                }
            }

            bool reconstructedConcave = false;
            if (!concaveInfos.empty()) {
                // Defeaturing removes convex chamfer faces correctly, but it
                // cannot restore concave conical chamfers (the fill wedge would
                // be cut in the wrong direction). Remove the convex faces with
                // defeaturing and cut/fuse each concave wedge explicitly.
                Part::TopoShape current(0);
                bool ok = true;
                if (!defeatureFaces.empty()) {
                    current.makeElementDefeaturing(baseShape, defeatureFaces);
                }
                else {
                    current = baseShape;
                }
                if (current.isNull()) {
                    ok = false;
                }
                else {
                    for (const auto& info : concaveInfos) {
                        Part::TopoShape next(0);
                        TopoDS_Solid wedge;
                        if (!tryReconstructChamferFace(
                                topology,
                                info.faceIndex,
                                info,
                                current,
                                pointClassifier,
                                next,
                                wedge
                            )) {
                            ok = false;
                            break;
                        }
                        current = next;
                        previewWedge = wedge;
                        reconstructedConcave = true;
                    }
                }
                if (ok) {
                    res = current;
                }
                else {
                    reconstructedConcave = false;
                    res = Part::TopoShape(0);
                    res.makeElementDefeaturing(baseShape, facesToRemove);
                }
            }
            else {
                res.makeElementDefeaturing(baseShape, facesToRemove);
            }
            if (res.isNull()) {
                resetDetection();
                return new App::DocumentObjectExecReturn(
                    QT_TRANSLATE_NOOP("Exception", "Unchamfer failed: result is null")
                );
            }
            if (reconstructedConcave) {
                usedExplicitReconstruction = true;
            }
        }

        this->rawShape = res;
        res = refineShapeIfActive(res);

        if (!res.isValid()) {
            resetDetection();
            return new App::DocumentObjectExecReturn(
                QT_TRANSLATE_NOOP("Exception", "Unchamfer failed: result shape is invalid")
            );
        }

        if (!isSingleSolidRuleSatisfied(res.getShape())) {
            resetDetection();
            return new App::DocumentObjectExecReturn(QT_TRANSLATE_NOOP(
                "Exception",
                "Unchamfer did not produce a single solid"
            ));
        }

        const double baseVolume = shapeVolume(baseShape.getShape());
        const double resultVolume = shapeVolume(res.getShape());
        const double volumeTolerance
            = 1e-7 * std::max(1.0, std::max(std::abs(baseVolume), std::abs(resultVolume)));
        if (std::abs(resultVolume - baseVolume) <= volumeTolerance) {
            resetDetection();
            return new App::DocumentObjectExecReturn(QT_TRANSLATE_NOOP(
                "Exception",
                "Unchamfer failed: the selected faces did not change the shape"
            ));
        }

        if (usedExplicitReconstruction) {
            previewToolShape.setShape(previewWedge);
        }
        this->Shape.setValue(getSolid(res));
    }
    catch (const Base::Exception& e) {
        resetDetection();
        return new App::DocumentObjectExecReturn(e.what());
    }
    catch (const Standard_Failure& e) {
        resetDetection();
        return new App::DocumentObjectExecReturn(e.GetMessageString());
    }
    catch (...) {
        resetDetection();
        return new App::DocumentObjectExecReturn(
            QT_TRANSLATE_NOOP("Exception", "Unchamfer failed: OCC kernel error")
        );
    }

    return App::DocumentObject::StdReturn;
}

void Unchamfer::updatePreviewShape()
{
    Part::TopoShape resultShape = Shape.getShape();
    if (resultShape.isNull()) {
        PreviewShape.setValue(TopoDS_Shape());
        return;
    }

    if (!previewToolShape.isNull()) {
        PreviewShape.setValue(previewToolShape);
        return;
    }

    Part::TopoShape baseShape;
    try {
        baseShape = getBaseTopoShape();
    }
    catch (...) {
        PreviewShape.setValue(TopoDS_Shape());
        return;
    }

    baseShape.setTransform(Base::Matrix4D());
    resultShape.setTransform(Base::Matrix4D());

    try {
        const double baseVolume = shapeVolume(baseShape.getShape());
        const double resultVolume = shapeVolume(resultShape.getShape());
        const double tolerance
            = 1e-7 * std::max(1.0, std::max(std::abs(baseVolume), std::abs(resultVolume)));
        if (std::abs(resultVolume - baseVolume) <= tolerance) {
            PreviewShape.setValue(TopoDS_Shape());
            return;
        }

        // Restoring a chamfer only adds (or only removes) material, so the sign of the
        // volume change identifies which single cut produces the preview. This avoids the
        // second full-shape boolean operation (and the fuse) previously done on every
        // preview update.
        BRepAlgoAPI_Cut previewCut;
        previewCut.SetRunParallel(true);
        TopTools_ListOfShape args;
        TopTools_ListOfShape tools;
        if (resultVolume > baseVolume) {
            args.Append(resultShape.getShape());
            tools.Append(baseShape.getShape());
        }
        else {
            args.Append(baseShape.getShape());
            tools.Append(resultShape.getShape());
        }
        previewCut.SetArguments(args);
        previewCut.SetTools(tools);
        previewCut.Build();
        if (!previewCut.IsDone() || previewCut.Shape().IsNull()) {
            PreviewShape.setValue(TopoDS_Shape());
            return;
        }

        PreviewShape.setValue(Part::TopoShape(previewCut.Shape()));
    }
    catch (...) {
        PreviewShape.setValue(TopoDS_Shape());
    }
}
