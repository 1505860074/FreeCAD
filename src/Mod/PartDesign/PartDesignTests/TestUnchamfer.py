# SPDX-License-Identifier: LGPL-2.1-or-later

# ***************************************************************************
# *   Copyright (c) 2026                                                    *
# *                                                                         *
# *   This file is part of the FreeCAD CAx development system.              *
# *                                                                         *
# *   This program is free software; you can redistribute it and/or         *
# *   modify it under the terms of the GNU Library General Public           *
# *   License as published by the Free Software Foundation; either          *
# *   version 2 of the License, or (at your option) any later version.      *
# *                                                                         *
# *   This program  is distributed in the hope that it will be useful,       *
# *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
# *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
# *   GNU Library General Public License for more details.                  *
# *                                                                         *
# *   You should have received a copy of the GNU Library General Public     *
# *   License along with this program; see the file COPYING.LIB. If not,    *
# *   write to the Free Software Foundation, Inc., 59 Temple Place,         *
# *   Suite 330, Boston, MA  02111-1307, USA                                *
# *                                                                         *
# ***************************************************************************

import math
import unittest

import FreeCAD
import Part


class TestUnchamfer(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestUnchamfer")

    def tearDown(self):
        FreeCAD.closeDocument(self.Doc.Name)

    def _make_box_with_chamfer(self, edges=None, chamfer_type=0, size=1.0, size2=2.0, angle=60.0):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        box.Length = 10.0
        box.Width = 10.0
        box.Height = 10.0
        body.addObject(box)
        self.Doc.recompute()

        chamfer = self.Doc.addObject("PartDesign::Chamfer", "Chamfer")
        chamfer.Base = (box, edges or ["Edge1"])
        chamfer.ChamferType = chamfer_type
        chamfer.Size = size
        if chamfer_type == 1:
            chamfer.Size2 = size2
        if chamfer_type == 2:
            chamfer.Angle = angle
        body.addObject(chamfer)
        self.Doc.recompute()
        self.assertTrue(chamfer.isValid())
        return body, box, chamfer

    @staticmethod
    def _infer_face_names(shape, kind):
        names = []
        for index, face in enumerate(shape.Faces, 1):
            surface = face.Surface
            surface_type = surface.__class__.__name__
            if kind == "cone" and surface_type == "Cone":
                names.append("Face%d" % index)
            elif kind == "diagonal_plane" and surface_type == "Plane":
                normal = surface.Axis
                if all(abs(abs(c) - 1.0) > 1e-6 for c in (normal.x, normal.y, normal.z)):
                    names.append("Face%d" % index)
            elif kind == "corner_plane" and surface_type == "Plane":
                normal = surface.Axis
                if min(abs(normal.x), abs(normal.y), abs(normal.z)) > 0.1:
                    names.append("Face%d" % index)
        return names

    def _add_unchamfer(self, body, base, face_names):
        unchamfer = self.Doc.addObject("PartDesign::Unchamfer", "Unchamfer")
        unchamfer.Base = (base, face_names)
        body.addObject(unchamfer)
        self.Doc.recompute()
        return unchamfer

    def testUnchamferBoxEqualDistance(self):
        body, box, chamfer = self._make_box_with_chamfer(["Edge1"], chamfer_type=0, size=1.0)
        self.assertAlmostEqual(chamfer.Shape.Volume, 995.0, places=5)
        faces = self._infer_face_names(chamfer.Shape, "diagonal_plane")
        self.assertEqual(len(faces), 1)

        unchamfer = self._add_unchamfer(body, chamfer, faces)
        self.assertNotIn("Invalid", unchamfer.State)
        self.assertTrue(unchamfer.Shape.isValid())
        self.assertAlmostEqual(unchamfer.Shape.Volume, box.Shape.Volume, places=5)
        self.assertEqual(len(unchamfer.Shape.Faces), 6)
        self.assertEqual(unchamfer.DetectedType, "Equal distance")
        self.assertAlmostEqual(float(unchamfer.DetectedSize), 1.0, places=4)
        self.assertAlmostEqual(float(unchamfer.DetectedSize2), 1.0, places=4)
        self.assertAlmostEqual(float(unchamfer.DetectedAngle), 45.0, places=3)
        self.assertIn("Equal distance", unchamfer.DetectedDetails)

    def testUnchamferBoxTwoDistances(self):
        body, box, chamfer = self._make_box_with_chamfer(
            ["Edge1"], chamfer_type=1, size=1.0, size2=2.0
        )
        faces = self._infer_face_names(chamfer.Shape, "diagonal_plane")
        unchamfer = self._add_unchamfer(body, chamfer, faces)
        self.assertNotIn("Invalid", unchamfer.State)
        self.assertAlmostEqual(unchamfer.Shape.Volume, box.Shape.Volume, places=5)
        self.assertEqual(unchamfer.DetectedType, "Two distances")
        self.assertAlmostEqual(float(unchamfer.DetectedSize), 1.0, places=4)
        self.assertAlmostEqual(float(unchamfer.DetectedSize2), 2.0, places=4)

    def testUnchamferBoxDistanceAndAngle(self):
        body, box, chamfer = self._make_box_with_chamfer(
            ["Edge1"], chamfer_type=2, size=1.0, angle=60.0
        )
        faces = self._infer_face_names(chamfer.Shape, "diagonal_plane")
        unchamfer = self._add_unchamfer(body, chamfer, faces)
        self.assertNotIn("Invalid", unchamfer.State)
        self.assertAlmostEqual(unchamfer.Shape.Volume, box.Shape.Volume, places=5)
        self.assertEqual(unchamfer.DetectedType, "Distance and Angle")
        self.assertAlmostEqual(float(unchamfer.DetectedSize), 1.0, places=4)
        self.assertAlmostEqual(float(unchamfer.DetectedAngle), 60.0, places=3)
        self.assertAlmostEqual(float(unchamfer.DetectedSize2), math.tan(math.radians(60.0)), places=4)

    def testUnchamferCylinderEdge(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        cylinder = self.Doc.addObject("PartDesign::AdditiveCylinder", "Cylinder")
        cylinder.Radius = 5.0
        cylinder.Height = 10.0
        body.addObject(cylinder)
        self.Doc.recompute()
        original_volume = cylinder.Shape.Volume

        chamfer = self.Doc.addObject("PartDesign::Chamfer", "Chamfer")
        chamfer.Base = (cylinder, ["Edge3"])
        chamfer.Size = 1.0
        body.addObject(chamfer)
        self.Doc.recompute()

        faces = self._infer_face_names(chamfer.Shape, "cone")
        self.assertEqual(len(faces), 1)
        unchamfer = self._add_unchamfer(body, chamfer, faces)
        self.assertNotIn("Invalid", unchamfer.State)
        self.assertTrue(unchamfer.Shape.isValid())
        self.assertAlmostEqual(unchamfer.Shape.Volume, original_volume, places=4)
        self.assertEqual(unchamfer.DetectedType, "Equal distance")
        self.assertAlmostEqual(float(unchamfer.DetectedSize), 1.0, places=4)

    def testUnchamferMultiSideCornerFace(self):
        edges = ["Edge%d" % i for i in range(1, 13)]
        body, box, chamfer = self._make_box_with_chamfer(edges, chamfer_type=0, size=1.0)
        corner_faces = self._infer_face_names(chamfer.Shape, "corner_plane")
        self.assertGreaterEqual(len(corner_faces), 1)
        before_volume = chamfer.Shape.Volume

        unchamfer = self._add_unchamfer(body, chamfer, corner_faces[:1])
        self.assertNotIn("Invalid", unchamfer.State)
        self.assertTrue(unchamfer.Shape.isValid())
        self.assertEqual(unchamfer.DetectedType, "Multi-side")
        self.assertAlmostEqual(unchamfer.Shape.Volume, before_volume, delta=0.2)
        self.assertIn("Multi-side", unchamfer.DetectedDetails)

    def testUnchamferImportedSolid(self):
        imported = self.Doc.addObject("Part::Feature", "Imported")
        box_shape = Part.makeBox(10.0, 10.0, 10.0)
        edge = None
        for candidate in box_shape.Edges:
            p1 = candidate.Vertexes[0].Point
            p2 = candidate.Vertexes[-1].Point
            if abs(p1.x) < 1e-9 and abs(p1.y) < 1e-9 and abs(p1.z - p2.z) > 1.0:
                edge = candidate
                break
        self.assertIsNotNone(edge)
        imported.Shape = box_shape.makeChamfer(1.0, [edge])
        self.Doc.recompute()

        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = imported
        self.Doc.recompute()
        feature_base = None
        for obj in body.Group:
            if obj.TypeId == "PartDesign::FeatureBase":
                feature_base = obj
                break
        self.assertIsNotNone(feature_base)

        faces = self._infer_face_names(feature_base.Shape, "diagonal_plane")
        self.assertEqual(len(faces), 1)
        unchamfer = self._add_unchamfer(body, feature_base, faces)
        self.assertNotIn("Invalid", unchamfer.State)
        self.assertTrue(unchamfer.Shape.isValid())
        self.assertAlmostEqual(unchamfer.Shape.Volume, 1000.0, places=4)
        self.assertEqual(unchamfer.DetectedType, "Equal distance")
        self.assertAlmostEqual(float(unchamfer.DetectedSize), 1.0, places=4)

    def testUnchamferRejectsNonChamferFace(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        box.Length = 10.0
        box.Width = 10.0
        box.Height = 10.0
        body.addObject(box)
        self.Doc.recompute()

        unchamfer = self.Doc.addObject("PartDesign::Unchamfer", "Unchamfer")
        unchamfer.Base = (box, ["Face6"])
        body.addObject(unchamfer)
        self.Doc.recompute()
        self.assertIn("Invalid", unchamfer.State)

    def testUnchamferFilletedCornerConePatch(self):
        box_shape = Part.makeBox(10.0, 10.0, 10.0)
        vertical_edges = []
        for edge in box_shape.Edges:
            p1 = edge.Vertexes[0].Point
            p2 = edge.Vertexes[-1].Point
            if (
                abs(p1.x - p2.x) < 1e-6
                and abs(p1.y - p2.y) < 1e-6
                and abs(abs(p1.z - p2.z) - 10.0) < 1e-6
            ):
                vertical_edges.append(edge)
        self.assertEqual(len(vertical_edges), 4)
        filleted = box_shape.makeFillet(2.0, vertical_edges)

        top_edges = [
            edge
            for edge in filleted.Edges
            if all(abs(vertex.Point.z - 10.0) < 1e-5 for vertex in edge.Vertexes)
        ]
        self.assertEqual(len(top_edges), 8)
        chamfered = filleted.makeChamfer(1.0, top_edges)
        before_volume = chamfered.Volume

        imported = self.Doc.addObject("Part::Feature", "Imported")
        imported.Shape = chamfered
        self.Doc.recompute()
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = imported
        self.Doc.recompute()
        feature_base = next(
            obj for obj in body.Group if obj.TypeId == "PartDesign::FeatureBase"
        )
        cone_faces = self._infer_face_names(feature_base.Shape, "cone")
        self.assertEqual(len(cone_faces), 4)

        unchamfer = self._add_unchamfer(body, feature_base, cone_faces[:1])
        self.assertNotIn("Invalid", unchamfer.State)
        self.assertTrue(unchamfer.Shape.isValid())
        # One quarter-arc corner patch of the filleted box restores exactly one
        # corner wedge (5*pi/12 for fillet radius 2 and chamfer size 1).
        self.assertAlmostEqual(
            unchamfer.Shape.Volume,
            before_volume + 5.0 * math.pi / 12.0,
            places=4,
        )

    def testUnchamferRejectsMainConeFaceNextToChamfer(self):
        imported = self.Doc.addObject("Part::Feature", "Imported")
        cone_shape = Part.makeCone(5.0, 2.0, 5.0)
        edge = None
        for candidate in cone_shape.Edges:
            curve = candidate.Curve
            if curve.__class__.__name__ == "Circle" and abs(curve.Radius - 2.0) < 1e-5:
                edge = candidate
                break
        self.assertIsNotNone(edge)
        imported.Shape = cone_shape.makeChamfer(0.5, [edge])
        self.Doc.recompute()

        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = imported
        self.Doc.recompute()
        feature_base = next(
            obj for obj in body.Group if obj.TypeId == "PartDesign::FeatureBase"
        )

        # The large conical side face is not a chamfer face even though it has curved
        # neighbours (the actual chamfer face and the opposite planar end face).
        unchamfer = self._add_unchamfer(body, feature_base, ["Face1"])
        self.assertIn("Invalid", unchamfer.State)

    def testUnchamferConcaveConicalChamferOnBoss(self):
        box_shape = Part.makeBox(30.0, 20.0, 10.0)
        boss_shape = Part.makeCylinder(5.0, 8.0, FreeCAD.Vector(15.0, 10.0, 10.0))
        base_shape = box_shape.fuse(boss_shape)
        edges = [edge for edge in base_shape.Edges if edge.Length > 1e-7]
        chamfered_shape = base_shape.makeChamfer(1.0, edges)

        imported = self.Doc.addObject("Part::Feature", "Imported")
        imported.Shape = chamfered_shape
        self.Doc.recompute()
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = imported
        self.Doc.recompute()
        feature_base = next(
            obj for obj in body.Group if obj.TypeId == "PartDesign::FeatureBase"
        )

        chamfer_faces = []
        cone_faces = []
        for index, face in enumerate(feature_base.Shape.Faces, 1):
            surface = face.Surface.__class__.__name__
            if surface == "Cone":
                cone_faces.append("Face%d" % index)
            elif surface == "Plane":
                normal = face.Surface.Axis
                if not any(abs(abs(c) - 1.0) < 1e-6 for c in (normal.x, normal.y, normal.z)):
                    chamfer_faces.append("Face%d" % index)
        self.assertEqual(len(cone_faces), 2)
        chamfer_faces.extend(cone_faces)

        unchamfer = self._add_unchamfer(body, feature_base, chamfer_faces)
        self.assertNotIn("Invalid", unchamfer.State)
        self.assertTrue(unchamfer.Shape.isValid())
        self.assertAlmostEqual(unchamfer.Shape.Volume, base_shape.Volume, places=3)
        self.assertEqual(unchamfer.DetectedType, "Mixed")

    def testUnchamferRejectsFilletFace(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        box.Length = 10.0
        box.Width = 10.0
        box.Height = 10.0
        body.addObject(box)
        self.Doc.recompute()

        fillet = self.Doc.addObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (box, ["Edge1"])
        fillet.Radius = 1.0
        body.addObject(fillet)
        self.Doc.recompute()

        fillet_faces = [
            "Face%d" % index
            for index, face in enumerate(fillet.Shape.Faces, 1)
            if face.Surface.__class__.__name__ == "Cylinder"
        ]
        self.assertEqual(len(fillet_faces), 1)
        unchamfer = self._add_unchamfer(body, fillet, fillet_faces)
        self.assertIn("Invalid", unchamfer.State)


if __name__ == "__main__":
    unittest.main()
