# SPDX-License-Identifier: LGPL-2.1-or-later

# **************************************************************************
#                                                                         *
#   This file is part of FreeCAD.                                         *
#                                                                         *
#   FreeCAD is free software: you can redistribute it and/or modify it    *
#   under the terms of the GNU Lesser General Public License as           *
#   published by the Free Software Foundation, either version 2.1 of the  *
#   License, or (at your option) any later version.                       *
#                                                                         *
#   FreeCAD is distributed in the hope that it will be useful, but        *
#   WITHOUT ANY WARRANTY; without even the implied warranty of            *
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU      *
#   Lesser General Public License for more details.                       *
#                                                                         *
#   You should have received a copy of the GNU Lesser General Public      *
#   License along with FreeCAD. If not, see                               *
#   <https://www.gnu.org/licenses/>.                                      *
#                                                                         *
# **************************************************************************

import os
import re
import struct
import tempfile
import unittest
import FreeCAD as App
import Import


class StepExportColorTest(unittest.TestCase):
    def setUp(self):
        self.fileName = os.path.join(tempfile.gettempdir(), "ImportStepExportColorTest.step")
        self.doc = App.newDocument()

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        if os.path.exists(self.fileName):
            os.remove(self.fileName)

    def testOutOfRangeAlphaIsClamped(self):
        """An out-of-range alpha must not reach OCCT unchecked (#33758)"""
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()

        # Alpha of 1 - 60 (a transparency given in percent instead of 0..1)
        Import.export([(box, [(0.6, 0.62, 0.7, -59.0)] * 6)], self.fileName)

        with open(self.fileName, encoding="utf-8") as f:
            content = f.read()
        values = [float(v) for v in re.findall(r"SURFACE_STYLE_TRANSPARENT\(([^)]*)\)", content)]
        self.assertTrue(values)
        for value in values:
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)


class StepImportBodyTest(unittest.TestCase):
    def setUp(self):
        self.tempDir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempDir.cleanup)
        self.stepFile = os.path.join(self.tempDir.name, "bodies.step")
        self.sourceDoc = App.newDocument("StepImportBodySource")
        self.addCleanup(App.closeDocument, self.sourceDoc.Name)

        part = self.sourceDoc.addObject("App::Part", "ImportTestPart")
        box = self.sourceDoc.addObject("Part::Box", "Box")
        box.Length = 10.0
        box.Width = 20.0
        box.Height = 5.0
        cylinder = self.sourceDoc.addObject("Part::Cylinder", "Cylinder")
        cylinder.Radius = 3.0
        cylinder.Height = 7.0
        part.addObject(box)
        part.addObject(cylinder)
        self.sourceDoc.recompute()
        self.volumes = sorted([box.Shape.Volume, cylinder.Shape.Volume])
        Import.export([part], self.stepFile)

    def _import_step(self, **kwargs):
        doc = App.newDocument("StepImportBodyTarget")
        self.addCleanup(App.closeDocument, doc.Name)
        Import.insert(name=self.stepFile, docName=doc.Name, **kwargs)
        return doc

    @staticmethod
    def _facet_count(path):
        with open(path, "rb") as f:
            f.seek(80)
            return struct.unpack("<I", f.read(4))[0]

    def test_default_import_creates_bodies(self):
        doc = self._import_step()
        doc.recompute()

        bodies = [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]
        sources = [o for o in doc.Objects if o.TypeId == "Part::Feature"]
        self.assertEqual(len(bodies), 2)
        self.assertEqual(len(sources), 2)
        self.assertTrue(all(not o.Visibility for o in sources))

        part = next((o for o in doc.Objects if o.TypeId == "App::Part"), None)
        self.assertIsNotNone(part)
        body_volumes = []
        for body in bodies:
            self.assertTrue(body.Visibility)
            self.assertIsNotNone(body.BaseFeature)
            self.assertIn(body, part.Group)
            self.assertIn(body.BaseFeature, part.Group)
            self.assertIn(body.BaseFeature, sources)
            self.assertFalse(body.BaseFeature.Visibility)
            self.assertFalse(body.Shape.isNull())
            body_volumes.append(body.Shape.Volume)

            feature_base = next(
                (o for o in body.Group if o.TypeId == "PartDesign::FeatureBase"), None
            )
            self.assertIsNotNone(feature_base)
            self.assertEqual(feature_base.BaseFeature, body.BaseFeature)

        for actual, expected in zip(sorted(body_volumes), self.volumes):
            self.assertAlmostEqual(actual, expected, places=6)
        for obj in doc.Objects:
            self.assertEqual(tuple(obj.State), ("Up-to-date",), obj.Name)

        # Exporting a Body or its parent App::Part must not include the hidden
        # BaseFeature source, so STL geometry is identical to a single copy.
        import Mesh

        body_counts = []
        for i, body in enumerate(bodies):
            path = os.path.join(self.tempDir.name, f"body_{i}.stl")
            Mesh.export([body], path, 0.1)
            body_counts.append(self._facet_count(path))

        part_path = os.path.join(self.tempDir.name, "part.stl")
        Mesh.export([part], part_path, 0.1)
        self.assertEqual(self._facet_count(part_path), sum(body_counts))

        both_path = os.path.join(self.tempDir.name, "body_and_source.stl")
        body = bodies[0]
        Mesh.export([body, body.BaseFeature], both_path, 0.1)
        self.assertEqual(self._facet_count(both_path), 2 * body_counts[bodies.index(body)])

    def test_create_body_can_be_disabled(self):
        doc = self._import_step(createBody=False)
        doc.recompute()

        self.assertEqual(len([o for o in doc.Objects if o.TypeId == "PartDesign::Body"]), 0)
        sources = [o for o in doc.Objects if o.TypeId == "Part::Feature"]
        self.assertEqual(len(sources), 2)
        self.assertTrue(all(o.Visibility for o in sources))
        self.assertTrue(all(tuple(o.State) == ("Up-to-date",) for o in doc.Objects))
