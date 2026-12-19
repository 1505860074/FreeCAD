# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileNotice: Part of the FreeCAD project.

import math

import FreeCAD as App
import Part
import Sketcher
from PySide import QtCore, QtWidgets

from SketcherTests.GuiTestCase import FreeCADGui as Gui, SketcherGuiTestCase


class TestDatumValueSuggestionGui(SketcherGuiTestCase):
    def set_pref(self, group, kind, name, value):
        prefs = App.ParamGet(group)
        contents = prefs.GetContents() or []
        type_name = {"bool": "Boolean", "float": "Float", "int": "Integer"}[kind]
        exists = any(item[0] == type_name and item[1] == name for item in contents)
        if exists:
            if kind == "bool":
                old_value = prefs.GetBool(name)
                self.addCleanup(prefs.SetBool, name, old_value)
            elif kind == "float":
                old_value = prefs.GetFloat(name)
                self.addCleanup(prefs.SetFloat, name, old_value)
            else:
                old_value = prefs.GetInt(name)
                self.addCleanup(prefs.SetInt, name, old_value)
        else:
            remove = {
                "bool": prefs.RemBool,
                "float": prefs.RemFloat,
                "int": prefs.RemInt,
            }[kind]
            self.addCleanup(remove, name)

        if kind == "bool":
            prefs.SetBool(name, value)
        elif kind == "float":
            prefs.SetFloat(name, value)
        else:
            prefs.SetInt(name, value)

    def setUp(self):
        super().setUp()
        Gui.activateWorkbench("SketcherWorkbench")

        sketcher_prefs = "User parameter:BaseApp/Preferences/Mod/Sketcher"
        dimensioning_prefs = "User parameter:BaseApp/Preferences/Mod/Sketcher/dimensioning"
        self.set_pref(sketcher_prefs, "bool", "ContinuousConstraintMode", True)
        self.set_pref(sketcher_prefs, "bool", "ShowDialogOnDistanceConstraint", True)
        self.set_pref(dimensioning_prefs, "bool", "DatumRoundingEnabled", True)
        self.set_pref(dimensioning_prefs, "float", "DatumRoundingMaxErrorPercent", 10.0)
        self.set_pref(dimensioning_prefs, "float", "DatumAngleCommonToleranceDeg", 3.0)
        self.set_pref(dimensioning_prefs, "float", "DatumAngleRoundingStepDeg", 1.0)
        self.set_pref(dimensioning_prefs, "int", "AutoScaleMode", 2)

        self.doc = App.newDocument("DatumValueSuggestionGui")
        self.sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        self.doc.recompute()
        Gui.activeDocument().setEdit(self.sketch.Name)
        self.flush_gui()

    def select(self, *names):
        Gui.Selection.clearSelection()
        for name in names:
            Gui.Selection.addSelection(self.sketch, name)

    def add_line(self, start, end):
        self.sketch.addGeometry(Part.LineSegment(start, end), False)
        self.doc.recompute()
        self.flush_gui()

    def run_command_with_dialogs(self, command_name, handler=None):
        captured = []
        unexpected_dialogs = []
        timer = QtCore.QTimer()
        timer.setInterval(10)

        def poll():
            dialog = QtWidgets.QApplication.activeModalWidget()
            if dialog is None:
                return

            spin = dialog.findChild(QtWidgets.QWidget, "labelEdit")
            if spin is None:
                unexpected_dialogs.append(dialog.windowTitle())
                dialog.accept()
                return

            raw_value = spin.property("rawValue")
            captured.append(raw_value)
            action = handler(len(captured) - 1, dialog, spin, raw_value) if handler else "accept"
            if action == "reject":
                dialog.reject()
            else:
                dialog.accept()

        timer.timeout.connect(poll)
        timer.start()
        try:
            Gui.runCommand(command_name)
            self.flush_gui()
        finally:
            timer.stop()

        self.assertEqual(unexpected_dialogs, [])
        return captured

    def test_distance_default_is_rounded(self):
        self.add_line(App.Vector(0, 0, 0), App.Vector(0.51324, 0, 0))
        self.select("Edge1")
        captured = self.run_command_with_dialogs("Sketcher_ConstrainDistance")
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0], 0.5)
        self.assertEqual(self.sketch.ConstraintCount, 1)
        self.assertEqual(self.sketch.Constraints[0].Type, "Distance")
        self.assertAlmostEqual(self.sketch.Constraints[0].Value, 0.5)
        self.assertEqual(self.sketch.solve(), 0)

        self.doc.undo()
        self.assertEqual(self.sketch.ConstraintCount, 0)

    def test_angle_default_uses_common_angle(self):
        angle = math.radians(89.332)
        self.add_line(App.Vector(0, 0, 0), App.Vector(10, 0, 0))
        self.add_line(
            App.Vector(0, 0, 0),
            App.Vector(10 * math.cos(angle), 10 * math.sin(angle), 0),
        )
        self.sketch.addConstraint(Sketcher.Constraint("Coincident", 0, 1, 1, 1))
        self.doc.recompute()
        self.flush_gui()

        self.select("Edge1", "Edge2")
        captured = self.run_command_with_dialogs("Sketcher_ConstrainAngle")
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0], 90.0)
        self.assertEqual(self.sketch.Constraints[-1].Type, "Angle")
        self.assertAlmostEqual(math.degrees(self.sketch.Constraints[-1].Value), 90.0)
        self.assertEqual(self.sketch.solve(), 0)

    def test_manual_override_replaces_suggestion(self):
        self.add_line(App.Vector(0, 0, 0), App.Vector(0.51324, 0, 0))
        self.select("Edge1")

        def override(index, dialog, spin, raw_value):
            spin.setProperty("rawValue", 0.75)
            return "accept"

        captured = self.run_command_with_dialogs("Sketcher_ConstrainDistance", override)
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0], 0.5)
        self.assertAlmostEqual(self.sketch.Constraints[0].Value, 0.75)

    def test_cancel_removes_new_constraint(self):
        self.add_line(App.Vector(0, 0, 0), App.Vector(0.51324, 0, 0))
        self.select("Edge1")
        captured = self.run_command_with_dialogs(
            "Sketcher_ConstrainDistance",
            lambda index, dialog, spin, raw_value: "reject",
        )
        self.assertEqual(len(captured), 1)
        self.assertEqual(self.sketch.ConstraintCount, 0)
        self.assertAlmostEqual(self.sketch.Geometry[0].EndPoint.x, 0.51324)
        self.assertEqual(self.sketch.solve(), 0)

    def test_cancel_lock_on_multiple_points_removes_all_constraints(self):
        for x in (0, 20, 40):
            self.add_line(App.Vector(x, 0, 0), App.Vector(x + 10, 0, 0))
        self.select("Vertex1", "Vertex3", "Vertex5")

        captured = self.run_command_with_dialogs(
            "Sketcher_ConstrainLock",
            lambda index, dialog, spin, raw_value: "reject",
        )

        self.assertEqual(len(captured), 1)
        self.assertEqual(self.sketch.ConstraintCount, 0)
        self.assertEqual(self.sketch.solve(), 0)

    def test_cancel_radial_with_fixed_and_free_geometries_removes_all_constraints(self):
        self.sketch.addGeometry(
            Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 10), False
        )
        self.sketch.addGeometry(
            Part.Circle(App.Vector(30, 0, 0), App.Vector(0, 0, 1), 5), False
        )
        source = self.doc.addObject("Part::Feature", "ExternalCircle")
        source.Shape = Part.Circle(App.Vector(100, 0, 0), App.Vector(0, 0, 1), 20).toShape()
        self.doc.recompute()
        self.sketch.addExternal(source.Name, "Edge1")
        self.doc.recompute()
        self.flush_gui()
        self.select("ExternalEdge1", "Edge1")

        captured = self.run_command_with_dialogs(
            "Sketcher_ConstrainRadius",
            lambda index, dialog, spin, raw_value: "reject",
        )

        self.assertEqual(len(captured), 1)
        self.assertEqual(self.sketch.ConstraintCount, 0)
        self.assertEqual(self.sketch.solve(), 0)

        self.select("ExternalEdge1", "Edge1")
        captured = self.run_command_with_dialogs("Sketcher_ConstrainRadius")

        self.assertEqual(len(captured), 1)
        self.assertEqual([c.Type for c in self.sketch.Constraints], ["Radius", "Radius"])
        self.assertFalse(self.sketch.getDriving(0))
        self.assertTrue(self.sketch.getDriving(1))
        self.assertEqual(self.sketch.solve(), 0)
        self.doc.undo()
        self.assertEqual(self.sketch.ConstraintCount, 0)

    def test_reference_constraint_does_not_open_dialog(self):
        self.add_line(App.Vector(0, 0, 0), App.Vector(0.51324, 0, 0))
        Gui.runCommand("Sketcher_ToggleDrivingConstraint")
        try:
            self.select("Edge1")
            captured = self.run_command_with_dialogs("Sketcher_ConstrainDistance")
        finally:
            Gui.runCommand("Sketcher_ToggleDrivingConstraint")

        self.assertEqual(captured, [])
        self.assertEqual(self.sketch.ConstraintCount, 1)
        self.assertFalse(self.sketch.getDriving(0))
        self.assertAlmostEqual(self.sketch.Constraints[0].Value, 0.51324)

    def test_rounding_can_be_disabled(self):
        self.set_pref(
            "User parameter:BaseApp/Preferences/Mod/Sketcher/dimensioning",
            "bool",
            "DatumRoundingEnabled",
            False,
        )
        self.add_line(App.Vector(0, 0, 0), App.Vector(0.51324, 0, 0))
        self.select("Edge1")
        captured = self.run_command_with_dialogs("Sketcher_ConstrainDistance")
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0], 0.51324)
        self.assertAlmostEqual(self.sketch.Constraints[0].Value, 0.51324)

    def test_radius_default_is_rounded(self):
        circle = Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 0.51324)
        self.sketch.addGeometry(circle, False)
        self.doc.recompute()
        self.flush_gui()
        self.select("Edge1")
        captured = self.run_command_with_dialogs("Sketcher_ConstrainRadius")
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0], 0.5)
        self.assertEqual(self.sketch.Constraints[0].Type, "Radius")
        self.assertAlmostEqual(self.sketch.Constraints[0].Value, 0.5)

    def test_edit_existing_constraint_is_not_rounded(self):
        self.add_line(App.Vector(0, 0, 0), App.Vector(0.51324, 0, 0))
        self.sketch.addConstraint(Sketcher.Constraint("Distance", 0, 0.51324))
        self.doc.recompute()
        self.flush_gui()
        self.select("Constraint1")
        captured = self.run_command_with_dialogs(
            "Sketcher_ChangeDimensionConstraint",
            lambda index, dialog, spin, raw_value: "reject",
        )
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0], 0.51324)
        self.assertAlmostEqual(self.sketch.Constraints[0].Value, 0.51324)

    def test_lock_rounds_both_coordinates_in_one_transaction(self):
        self.add_line(App.Vector(0, 0, 0), App.Vector(0.51324, 0.61234, 0))
        self.select("Vertex2")
        captured = self.run_command_with_dialogs("Sketcher_ConstrainLock")
        self.assertEqual(len(captured), 2)
        self.assertAlmostEqual(captured[0], 0.5)
        self.assertAlmostEqual(captured[1], 0.6)
        self.assertEqual(self.sketch.ConstraintCount, 2)
        self.assertAlmostEqual(self.sketch.Constraints[0].Value, 0.5)
        self.assertAlmostEqual(self.sketch.Constraints[1].Value, 0.6)
        self.assertEqual(self.sketch.solve(), 0)

        self.doc.undo()
        self.assertEqual(self.sketch.ConstraintCount, 0)

    def test_accepting_suggestion_skips_autoscale(self):
        self.add_line(App.Vector(0, 0, 0), App.Vector(0.51324, 0, 0))
        circle = Part.Circle(App.Vector(5, 5, 0), App.Vector(0, 0, 1), 2.0)
        self.sketch.addGeometry(circle, False)
        self.doc.recompute()
        self.flush_gui()

        self.select("Edge1")
        captured = self.run_command_with_dialogs("Sketcher_ConstrainDistance")
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0], 0.5)
        self.assertEqual(self.sketch.solve(), 0)
        self.assertAlmostEqual(self.sketch.Geometry[1].Radius, 2.0)
