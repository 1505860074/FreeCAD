// SPDX-License-Identifier: LGPL-2.1-or-later
// SPDX-FileCopyrightText: 2026 FreeCAD contributors
// SPDX-FileNotice: Part of the FreeCAD project.

#include <gtest/gtest.h>

#include <FCConfig.h>

#include <Mod/Part/App/Geometry.h>
#include <Mod/Sketcher/App/OpenProfileAnalysis.h>
#include <Mod/Sketcher/App/SketchObject.h>

#include "SketcherTestHelpers.h"


namespace
{

Sketcher::OpenProfileResult analyzeSketch(Sketcher::SketchObject* sketch)
{
    sketch->solve(true);
    return Sketcher::OpenProfileAnalyzer::analyze(
        sketch->getSolvedSketch().extractGeoListFacade()
    );
}

int addLine(Sketcher::SketchObject* sketch, double x1, double y1, double x2, double y2)
{
    Part::GeomLineSegment line;
    line.setPoints(Base::Vector3d(x1, y1, 0.0), Base::Vector3d(x2, y2, 0.0));
    return sketch->addGeometry(&line);
}

}  // namespace

TEST_F(SketchObjectTest, openProfileClosedSquareHasNoOpenElements)
{
    addLine(getObject(), 0.0, 0.0, 1.0, 0.0);
    addLine(getObject(), 1.0, 0.0, 1.0, 1.0);
    addLine(getObject(), 1.0, 1.0, 0.0, 1.0);
    addLine(getObject(), 0.0, 1.0, 0.0, 0.0);

    const auto result = analyzeSketch(getObject());

    EXPECT_TRUE(result.isEmpty());
}

TEST_F(SketchObjectTest, openProfileOpenChainReportsEndpointsAndCurves)
{
    addLine(getObject(), 0.0, 0.0, 1.0, 0.0);
    addLine(getObject(), 1.0, 0.0, 1.0, 1.0);
    addLine(getObject(), 1.0, 1.0, 0.0, 1.0);

    const auto result = analyzeSketch(getObject());

    EXPECT_EQ(result.openVertices.size(), 2);
    EXPECT_EQ(result.openCurveGeoIds.size(), 3U);
    EXPECT_EQ(result.openCurveGeoIds.count(0), 1U);
    EXPECT_EQ(result.openCurveGeoIds.count(1), 1U);
    EXPECT_EQ(result.openCurveGeoIds.count(2), 1U);
}

TEST_F(SketchObjectTest, openProfileArcIsOpen)
{
    Part::GeomArcOfCircle arc;
    SketcherTestHelpers::setupArcOfCircle(arc);
    getObject()->addGeometry(&arc);

    const auto result = analyzeSketch(getObject());

    EXPECT_EQ(result.openVertices.size(), 2);
    EXPECT_EQ(result.openCurveGeoIds.size(), 1U);
    EXPECT_EQ(result.openCurveGeoIds.count(0), 1U);
}

TEST_F(SketchObjectTest, openProfileClosedCurvesAreIgnored)
{
    Part::GeomCircle circle;
    SketcherTestHelpers::setupCircle(circle);
    getObject()->addGeometry(&circle);

    auto periodicSpline = SketcherTestHelpers::createTypicalPeriodicBSpline();
    getObject()->addGeometry(periodicSpline.get());

    const auto result = analyzeSketch(getObject());

    EXPECT_TRUE(result.isEmpty());
}

TEST_F(SketchObjectTest, openProfileNonPeriodicBSplineIsOpen)
{
    auto spline = SketcherTestHelpers::createTypicalNonPeriodicBSpline();
    getObject()->addGeometry(spline.get());

    const auto result = analyzeSketch(getObject());

    EXPECT_EQ(result.openVertices.size(), 2);
    EXPECT_EQ(result.openCurveGeoIds.size(), 1U);
    EXPECT_EQ(result.openCurveGeoIds.count(0), 1U);
}

TEST_F(SketchObjectTest, openProfileConstructionGeometryIsIgnored)
{
    Part::GeomLineSegment line;
    SketcherTestHelpers::setupLineSegment(line);
    getObject()->addGeometry(&line, true);

    const auto result = analyzeSketch(getObject());

    EXPECT_TRUE(result.isEmpty());
}

TEST_F(SketchObjectTest, openProfileDanglingLineIsHighlightedWithoutHighlightingClosedLoop)
{
    addLine(getObject(), 0.0, 0.0, 1.0, 0.0);
    addLine(getObject(), 1.0, 0.0, 1.0, 1.0);
    addLine(getObject(), 1.0, 1.0, 0.0, 1.0);
    addLine(getObject(), 0.0, 1.0, 0.0, 0.0);
    addLine(getObject(), 0.0, 0.0, 2.0, 2.0);

    const auto result = analyzeSketch(getObject());

    EXPECT_EQ(result.openCurveGeoIds.size(), 1U);
    EXPECT_EQ(result.openCurveGeoIds.count(4), 1U);
    EXPECT_EQ(result.openVertices.size(), 2);
}
