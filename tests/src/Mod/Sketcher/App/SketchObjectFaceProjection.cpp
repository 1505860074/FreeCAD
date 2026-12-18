// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <algorithm>
#include <limits>
#include <numbers>
#include <string>

#include <BRepAdaptor_Surface.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Ax2.hxx>
#include <gp_Circ.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>

#include <App/Application.h>
#include <App/Document.h>
#include <App/GeoFeatureGroupExtension.h>
#include <App/Link.h>
#include <App/Part.h>
#include <Base/Placement.h>
#include <Base/Rotation.h>
#include <Base/Vector3D.h>
#include <Mod/Part/App/Geometry.h>
#include <Mod/Part/App/PartFeature.h>
#include <Mod/Sketcher/App/GeometryFacade.h>
#include <Mod/Sketcher/App/SketchObject.h>
#include <src/App/InitApplication.h>

// NOLINTBEGIN(readability-magic-numbers,cppcoreguidelines-avoid-magic-numbers)

namespace
{

std::string findFaceWithNormal(const Part::TopoShape& shape, const Base::Vector3d& normal)
{
    for (int i = 1; i <= 64; ++i) {
        TopoDS_Shape face;
        const std::string name = "Face" + std::to_string(i);
        try {
            face = shape.getSubShape(name.c_str());
        }
        catch (const Base::Exception&) {
            break;
        }
        if (face.IsNull() || face.ShapeType() != TopAbs_FACE) {
            continue;
        }
        BRepAdaptor_Surface surface(TopoDS::Face(face));
        if (surface.GetType() != GeomAbs_Plane) {
            continue;
        }
        gp_Dir direction = surface.Plane().Axis().Direction();
        if (face.Orientation() == TopAbs_REVERSED) {
            direction.Reverse();
        }
        if (Base::Vector3d(direction.X(), direction.Y(), direction.Z()).Dot(normal) > 0.999) {
            return name;
        }
    }
    return {};
}

struct Bounds2d
{
    double minX = std::numeric_limits<double>::max();
    double minY = std::numeric_limits<double>::max();
    double maxX = std::numeric_limits<double>::lowest();
    double maxY = std::numeric_limits<double>::lowest();
};

void updateBounds(Bounds2d& bounds, const Base::Vector3d& point)
{
    bounds.minX = std::min(bounds.minX, point.x);
    bounds.minY = std::min(bounds.minY, point.y);
    bounds.maxX = std::max(bounds.maxX, point.x);
    bounds.maxY = std::max(bounds.maxY, point.y);
}

class SketchObjectFaceProjectionTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    void SetUp() override
    {
        _docName = App::GetApplication().getUniqueDocumentName("test");
        _doc = App::GetApplication().newDocument(_docName.c_str(), "testUser");
        _sketch = _doc->addObject<Sketcher::SketchObject>("Sketch");
    }

    void TearDown() override
    {
        App::GetApplication().closeDocument(_docName.c_str());
    }

    App::Document* _doc = nullptr;
    std::string _docName;
    Sketcher::SketchObject* _sketch = nullptr;
};

}  // namespace

TEST_F(SketchObjectFaceProjectionTest, projectsParallelFaceAsConstructionGeometry)
{
    auto* source = _doc->addObject<Part::Feature>("Source");
    source->Shape.setValue(BRepPrimAPI_MakeBox(10.0, 8.0, 5.0).Solid());
    source->Placement.setValue(
        Base::Placement(Base::Vector3d(2.0, 3.0, 4.0), Base::Rotation())
    );

    const std::string face = findFaceWithNormal(source->Shape.getShape(), Base::Vector3d(0.0, 0.0, 1.0));
    ASSERT_FALSE(face.empty());

    const auto geoIds = _sketch->addProjectedFaceAsConstruction(source, face.c_str());
    ASSERT_EQ(geoIds.size(), 4U);
    EXPECT_EQ(_sketch->Geometry.getSize(), static_cast<int>(geoIds.size()));
    EXPECT_EQ(_sketch->ExternalGeometry.getSize(), 0);

    Bounds2d bounds;
    for (int geoId : geoIds) {
        const Part::Geometry* geometry = _sketch->getGeometry(geoId);
        ASSERT_NE(geometry, nullptr);
        EXPECT_TRUE(Sketcher::GeometryFacade::getConstruction(geometry));
        const auto* line = freecad_cast<const Part::GeomLineSegment*>(geometry);
        ASSERT_NE(line, nullptr);
        const auto start = line->getStartPoint();
        const auto end = line->getEndPoint();
        EXPECT_NEAR(start.z, 0.0, 1e-9);
        EXPECT_NEAR(end.z, 0.0, 1e-9);
        updateBounds(bounds, start);
        updateBounds(bounds, end);
    }

    EXPECT_NEAR(bounds.minX, 2.0, 1e-9);
    EXPECT_NEAR(bounds.maxX, 12.0, 1e-9);
    EXPECT_NEAR(bounds.minY, 3.0, 1e-9);
    EXPECT_NEAR(bounds.maxY, 11.0, 1e-9);
}

TEST_F(SketchObjectFaceProjectionTest, collapsesPerpendicularPlanarFaceToLine)
{
    auto* source = _doc->addObject<Part::Feature>("Source");
    source->Shape.setValue(BRepPrimAPI_MakeBox(10.0, 8.0, 5.0).Solid());

    const std::string face = findFaceWithNormal(source->Shape.getShape(), Base::Vector3d(1.0, 0.0, 0.0));
    ASSERT_FALSE(face.empty());

    const auto geoIds = _sketch->addProjectedFaceAsConstruction(source, face.c_str());
    ASSERT_EQ(geoIds.size(), 1U);

    const auto* line = freecad_cast<const Part::GeomLineSegment*>(
        _sketch->getGeometry(geoIds.front())
    );
    ASSERT_NE(line, nullptr);
    EXPECT_TRUE(Sketcher::GeometryFacade::getConstruction(line));

    Bounds2d bounds;
    updateBounds(bounds, line->getStartPoint());
    updateBounds(bounds, line->getEndPoint());
    EXPECT_NEAR(bounds.minX, 10.0, 1e-9);
    EXPECT_NEAR(bounds.maxX, 10.0, 1e-9);
    EXPECT_NEAR(bounds.minY, 0.0, 1e-9);
    EXPECT_NEAR(bounds.maxY, 8.0, 1e-9);
}

TEST_F(SketchObjectFaceProjectionTest, projectsFaceFromPlacedLinkInsideAssembly)
{
    auto* source = _doc->addObject<Part::Feature>("Source");
    source->Shape.setValue(BRepPrimAPI_MakeBox(10.0, 6.0, 4.0).Solid());

    auto* assembly = _doc->addObject<App::Part>("Assembly");
    assembly->Placement.setValue(
        Base::Placement(Base::Vector3d(100.0, 0.0, 0.0), Base::Rotation())
    );

    auto* link = _doc->addObject<App::Link>("Component");
    link->setLink(-1, source);
    link->LinkPlacement.setValue(Base::Placement(
        Base::Vector3d(3.0, 4.0, 0.0),
        Base::Rotation(Base::Vector3d(0.0, 0.0, 1.0), std::numbers::pi / 2.0)
    ));
    assembly->getExtensionByType<App::GeoFeatureGroupExtension>()->addObject(link);
    _doc->recompute();

    const std::string face = findFaceWithNormal(source->Shape.getShape(), Base::Vector3d(0.0, 0.0, 1.0));
    ASSERT_FALSE(face.empty());

    const auto geoIds = _sketch->addProjectedFaceAsConstruction(link, face.c_str());
    ASSERT_EQ(geoIds.size(), 4U);

    Bounds2d bounds;
    for (int geoId : geoIds) {
        const auto* line = freecad_cast<const Part::GeomLineSegment*>(
            _sketch->getGeometry(geoId)
        );
        ASSERT_NE(line, nullptr);
        updateBounds(bounds, line->getStartPoint());
        updateBounds(bounds, line->getEndPoint());
    }

    EXPECT_NEAR(bounds.minX, 97.0, 1e-9);
    EXPECT_NEAR(bounds.maxX, 103.0, 1e-9);
    EXPECT_NEAR(bounds.minY, 4.0, 1e-9);
    EXPECT_NEAR(bounds.maxY, 14.0, 1e-9);
}

TEST_F(SketchObjectFaceProjectionTest, resolvesNestedSubNameThroughContainer)
{
    auto* assembly = _doc->addObject<App::Part>("Assembly");
    assembly->Placement.setValue(
        Base::Placement(Base::Vector3d(100.0, 0.0, 0.0), Base::Rotation())
    );

    auto* source = _doc->addObject<Part::Feature>("Source");
    source->Shape.setValue(BRepPrimAPI_MakeBox(10.0, 8.0, 5.0).Solid());
    assembly->getExtensionByType<App::GeoFeatureGroupExtension>()->addObject(source);
    _doc->recompute();

    const std::string face = findFaceWithNormal(source->Shape.getShape(), Base::Vector3d(0.0, 0.0, 1.0));
    ASSERT_FALSE(face.empty());

    const std::string nestedSubName = "Source." + face;
    const auto geoIds = _sketch->addProjectedFaceAsConstruction(
        assembly,
        nestedSubName.c_str()
    );
    ASSERT_EQ(geoIds.size(), 4U);

    Bounds2d bounds;
    for (int geoId : geoIds) {
        const auto* line = freecad_cast<const Part::GeomLineSegment*>(
            _sketch->getGeometry(geoId)
        );
        ASSERT_NE(line, nullptr);
        updateBounds(bounds, line->getStartPoint());
        updateBounds(bounds, line->getEndPoint());
    }

    EXPECT_NEAR(bounds.minX, 100.0, 1e-9);
    EXPECT_NEAR(bounds.maxX, 110.0, 1e-9);
    EXPECT_NEAR(bounds.minY, 0.0, 1e-9);
    EXPECT_NEAR(bounds.maxY, 8.0, 1e-9);
}

TEST_F(SketchObjectFaceProjectionTest, accountsForSketchContainerPlacement)
{
    auto* sketchPart = _doc->addObject<App::Part>("SketchPart");
    sketchPart->Placement.setValue(
        Base::Placement(Base::Vector3d(-10.0, 0.0, 0.0), Base::Rotation())
    );
    sketchPart->getExtensionByType<App::GeoFeatureGroupExtension>()->addObject(_sketch);

    auto* source = _doc->addObject<Part::Feature>("Source");
    source->Shape.setValue(BRepPrimAPI_MakeBox(10.0, 8.0, 5.0).Solid());

    const std::string face = findFaceWithNormal(source->Shape.getShape(), Base::Vector3d(0.0, 0.0, 1.0));
    ASSERT_FALSE(face.empty());

    const auto geoIds = _sketch->addProjectedFaceAsConstruction(source, face.c_str());
    ASSERT_EQ(geoIds.size(), 4U);

    Bounds2d bounds;
    for (int geoId : geoIds) {
        const auto* line = freecad_cast<const Part::GeomLineSegment*>(
            _sketch->getGeometry(geoId)
        );
        ASSERT_NE(line, nullptr);
        updateBounds(bounds, line->getStartPoint());
        updateBounds(bounds, line->getEndPoint());
    }

    EXPECT_NEAR(bounds.minX, 10.0, 1e-9);
    EXPECT_NEAR(bounds.maxX, 20.0, 1e-9);
    EXPECT_NEAR(bounds.minY, 0.0, 1e-9);
    EXPECT_NEAR(bounds.maxY, 8.0, 1e-9);
}

TEST_F(SketchObjectFaceProjectionTest, preservesInnerWireOfFaceWithHole)
{
    BRepBuilderAPI_MakeWire outer;
    outer.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(10.0, 0.0, 0.0)).Edge());
    outer.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(10.0, 0.0, 0.0), gp_Pnt(10.0, 10.0, 0.0)).Edge());
    outer.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(10.0, 10.0, 0.0), gp_Pnt(0.0, 10.0, 0.0)).Edge());
    outer.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(0.0, 10.0, 0.0), gp_Pnt(0.0, 0.0, 0.0)).Edge());

    gp_Circ circle(gp_Ax2(gp_Pnt(5.0, 5.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 2.0);
    BRepBuilderAPI_MakeWire inner(BRepBuilderAPI_MakeEdge(circle).Edge());

    BRepBuilderAPI_MakeFace faceMaker(outer.Wire());
    faceMaker.Add(inner.Wire());

    auto* source = _doc->addObject<Part::Feature>("Source");
    source->Shape.setValue(faceMaker.Face());

    const auto geoIds = _sketch->addProjectedFaceAsConstruction(source, "Face1");
    ASSERT_EQ(geoIds.size(), 5U);

    int lineCount = 0;
    int circleCount = 0;
    for (int geoId : geoIds) {
        const Part::Geometry* geometry = _sketch->getGeometry(geoId);
        ASSERT_NE(geometry, nullptr);
        EXPECT_TRUE(Sketcher::GeometryFacade::getConstruction(geometry));
        if (freecad_cast<const Part::GeomLineSegment*>(geometry)) {
            ++lineCount;
        }
        else if (const auto* projectedCircle = freecad_cast<const Part::GeomCircle*>(geometry)) {
            ++circleCount;
            EXPECT_NEAR(projectedCircle->getRadius(), 2.0, 1e-9);
            EXPECT_NEAR(projectedCircle->getCenter().x, 5.0, 1e-9);
            EXPECT_NEAR(projectedCircle->getCenter().y, 5.0, 1e-9);
        }
    }
    EXPECT_EQ(lineCount, 4);
    EXPECT_EQ(circleCount, 1);
}

TEST_F(SketchObjectFaceProjectionTest, rejectsNonFaceSelection)
{
    auto* source = _doc->addObject<Part::Feature>("Source");
    source->Shape.setValue(BRepPrimAPI_MakeBox(10.0, 8.0, 5.0).Solid());

    EXPECT_THROW(_sketch->addProjectedFaceAsConstruction(source, "Edge1"), Base::ValueError);
    EXPECT_THROW(_sketch->addProjectedFaceAsConstruction(nullptr, "Face1"), Base::ValueError);
    EXPECT_EQ(_sketch->Geometry.getSize(), 0);
}

// NOLINTEND(readability-magic-numbers,cppcoreguidelines-avoid-magic-numbers)
