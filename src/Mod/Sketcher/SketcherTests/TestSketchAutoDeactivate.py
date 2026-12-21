# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileNotice: Part of the FreeCAD project.

################################################################################
#                                                                              #
#   FreeCAD is free software; you can redistribute it and/or modify it         #
#   under the terms of the GNU Lesser General Public License as published     #
#   by the Free Software Foundation; either version 2.1 of the License, or      #
#   (at your option) any later version.                                        #
#                                                                              #
#   FreeCAD is distributed in the hope that it will be useful,                #
#   but WITHOUT ANY WARRANTY; without even the implied warranty of            #
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                       #
#   See the GNU Lesser General Public License for more details.                #
#                                                                              #
################################################################################

import os
import tempfile
import unittest

import FreeCAD as App
import Part
import Sketcher


PREF_PATH = "User parameter:BaseApp/Preferences/Mod/Sketcher"


class TestSketchAutoDeactivate(unittest.TestCase):
    def setUp(self):
        self._prefs = App.ParamGet(PREF_PATH)
        self._old = self._prefs.GetBool("AutoDeactivateRedundants", True)
        self._prefs.SetBool("AutoDeactivateRedundants", True)
        self.Doc = App.newDocument("SketchAutoDeactivateTest")

    def tearDown(self):
        App.closeDocument(self.Doc.Name)
        self._prefs.SetBool("AutoDeactivateRedundants", self._old)

    def _makeRedundantCircleSketch(self, name="Sketch"):
        sketch = self.Doc.addObject("Sketcher::SketchObject", name)
        sketch.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 10), False)
        # Radius = 10 and Diameter = 20 are linearly dependent; the second constraint is redundant.
        sketch.addConstraint(Sketcher.Constraint("Radius", 0, 10.0))
        sketch.addConstraint(Sketcher.Constraint("Diameter", 0, 20.0))
        return sketch

    def test_recompute_auto_deactivates_newest_redundant(self):
        sketch = self._makeRedundantCircleSketch()
        self.Doc.recompute()

        self.assertNotIn("Invalid", sketch.State)
        self.assertFalse(sketch.getActive(1))
        self.assertTrue(sketch.getActive(0))
        self.assertFalse(sketch.Shape.isNull())

    def test_deactivation_persists_after_save_and_reload(self):
        sketch = self._makeRedundantCircleSketch()
        self.Doc.recompute()
        self.assertFalse(sketch.getActive(1))

        path = os.path.join(tempfile.mkdtemp(prefix="fc_auto_deactivate_"), "test.FCStd")
        self.Doc.saveAs(path)
        App.closeDocument(self.Doc.Name)
        self.Doc = App.openDocument(path)
        reloaded = self.Doc.getObject("Sketch")
        self.Doc.recompute()
        self.assertFalse(reloaded.getActive(1))
        self.assertNotIn("Invalid", reloaded.State)

    def test_named_redundant_constraint_falls_back_to_error(self):
        sketch = self._makeRedundantCircleSketch()
        sketch.renameConstraint(1, "KeepMe")
        self.Doc.recompute()

        self.assertIn("Invalid", sketch.State)
        self.assertTrue(sketch.getActive(1))

    def test_expression_redundant_constraint_falls_back_to_error(self):
        sketch = self._makeRedundantCircleSketch()
        sketch.setExpression("Constraints[1]", "20 mm")
        self.Doc.recompute()

        self.assertIn("Invalid", sketch.State)
        self.assertTrue(sketch.getActive(1))

    def test_disabled_preference_reports_error(self):
        self._prefs.SetBool("AutoDeactivateRedundants", False)
        sketch = self._makeRedundantCircleSketch()
        self.Doc.recompute()

        self.assertIn("Invalid", sketch.State)
        self.assertTrue(sketch.getActive(1))

    def test_conflicting_constraints_are_not_deactivated(self):
        sketch = self.Doc.addObject("Sketcher::SketchObject", "SketchConflict")
        sketch.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 10), False)
        sketch.addConstraint(Sketcher.Constraint("Radius", 0, 10.0))
        sketch.addConstraint(Sketcher.Constraint("Radius", 0, 20.0))
        self.Doc.recompute()

        self.assertIn("Invalid", sketch.State)
        self.assertTrue(sketch.getActive(0))
        self.assertTrue(sketch.getActive(1))


if __name__ == "__main__":
    unittest.main()
