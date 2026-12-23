# SPDX-License-Identifier: LGPL-2.1-or-later

# ***************************************************************************
# *   Copyright (c) 2024 Werner Mayer <wmayer[at]users.sourceforge.net>     *
# *                                                                         *
# *   This file is part of FreeCAD.                                         *
# *                                                                         *
# *   FreeCAD is free software: you can redistribute it and/or modify it    *
# *   under the terms of the GNU Lesser General Public License as           *
# *   published by the Free Software Foundation, either version 2.1 of the  *
# *   License, or (at your option) any later version.                       *
# *                                                                         *
# *   FreeCAD is distributed in the hope that it will be useful, but        *
# *   WITHOUT ANY WARRANTY; without even the implied warranty of            *
# *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU      *
# *   Lesser General Public License for more details.                       *
# *                                                                         *
# *   You should have received a copy of the GNU Lesser General Public      *
# *   License along with FreeCAD. If not, see                               *
# *   <https://www.gnu.org/licenses/>.                                      *
# *                                                                         *
# ***************************************************************************

import unittest

import FreeCAD
import FreeCADGui

""" Test active object list """


class TestActiveObject(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("PartDesignTestSketch")

    def testPartBody(self):
        self.doc.openTransaction("Create part")
        part = self.doc.addObject("App::Part", "Part")
        FreeCADGui.activateView("Gui::View3DInventor", True)
        FreeCADGui.activeView().setActiveObject("part", part)
        self.doc.commitTransaction()

        self.doc.openTransaction("Create body")
        body = self.doc.addObject("PartDesign::Body", "Body")
        part.addObject(body)
        FreeCADGui.activateView("Gui::View3DInventor", True)
        FreeCADGui.activeView().setActiveObject("pdbody", body)
        self.doc.commitTransaction()

        self.doc.undo()  # undo body creation
        self.doc.undo()  # undo part creation

        FreeCADGui.updateGui()

        self.doc.openTransaction("Create body")
        body = self.doc.addObject("PartDesign::Body", "Body")
        FreeCADGui.activateView("Gui::View3DInventor", True)
        FreeCADGui.activeView().setActiveObject("pdbody", body)
        self.doc.commitTransaction()

        FreeCADGui.updateGui()

    def _createBooleanWithTwoTools(self):
        FreeCADGui.activateView("Gui::View3DInventor", True)

        tools = []
        for index in range(2):
            body = self.doc.addObject("PartDesign::Body", f"ToolBody{index}")
            box = self.doc.addObject("PartDesign::AdditiveBox", f"ToolBox{index}")
            body.addObject(box)
            tools.append(body)

        resultBody = self.doc.addObject("PartDesign::Body", "ResultBody")
        boolean = self.doc.addObject("PartDesign::Boolean", "Boolean")
        resultBody.addObject(boolean)
        boolean.Group = tools
        boolean.ViewObject.Display = "Result"
        self.doc.recompute()

        for tool in tools:
            tool.ViewObject.hide()
        boolean.ViewObject.show()
        FreeCADGui.updateGui()

        return boolean, tools

    @staticmethod
    def _countActiveSceneGraphPaths(viewObject):
        from pivy import coin

        search = coin.SoSearchAction()
        search.setNode(viewObject.RootNode)
        search.setInterest(coin.SoSearchAction.ALL)
        search.setSearchingAll(False)
        search.apply(FreeCADGui.activeView().getSceneGraph())
        return search.getPaths().getLength()

    def _nestInParts(self, documentObject, count):
        outerPart = self.doc.addObject("App::Part", "ToolPart0")
        parent = outerPart
        for index in range(1, count):
            child = self.doc.addObject("App::Part", f"ToolPart{index}")
            parent.addObject(child)
            parent = child
        parent.addObject(documentObject)
        self.doc.recompute()
        FreeCADGui.updateGui()
        return outerPart

    def testBooleanActiveBodyVisibilitySwitch(self):
        boolean, tools = self._createBooleanWithTwoTools()
        view = FreeCADGui.activeView()

        view.setActiveObject("pdbody", tools[0])
        self.assertTrue(tools[0].ViewObject.isVisible())
        self.assertFalse(tools[1].ViewObject.isVisible())

        view.setActiveObject("pdbody", tools[1])
        self.assertFalse(tools[0].ViewObject.isVisible())
        self.assertTrue(tools[1].ViewObject.isVisible())

        view.setActiveObject("pdbody", None)
        self.assertFalse(tools[0].ViewObject.isVisible())
        self.assertFalse(tools[1].ViewObject.isVisible())
        self.assertTrue(boolean.ViewObject.isVisible())

        view.setActiveObject("pdbody", tools[0])
        boolean.Group = [tools[1]]
        FreeCADGui.updateGui()
        self.assertFalse(tools[0].ViewObject.isVisible())
        self.assertTrue(boolean.ViewObject.isVisible())

    def testBooleanActiveBodyVisibilityRestoresState(self):
        boolean, tools = self._createBooleanWithTwoTools()
        view = FreeCADGui.activeView()
        booleanMode = boolean.ViewObject.SwitchNode.whichChild.getValue()

        tools[0].ViewObject.show()
        toolMode = tools[0].ViewObject.SwitchNode.whichChild.getValue()
        view.setActiveObject("pdbody", tools[0])
        view.setActiveObject("pdbody", None)
        self.assertTrue(tools[0].ViewObject.isVisible())
        self.assertEqual(boolean.ViewObject.SwitchNode.whichChild.getValue(), booleanMode)
        self.assertEqual(tools[0].ViewObject.SwitchNode.whichChild.getValue(), toolMode)

        tools[0].ViewObject.hide()
        view.setActiveObject("pdbody", tools[0])
        boolean.Visibility = False
        FreeCADGui.updateGui()
        self.assertTrue(tools[0].ViewObject.isVisible())
        self.assertFalse(boolean.ViewObject.Visibility)

        view.setActiveObject("pdbody", None)
        self.assertFalse(tools[0].ViewObject.isVisible())
        self.assertFalse(boolean.ViewObject.isVisible())

    def testBooleanActiveNestedBodyVisibility(self):
        innerBoolean, tools = self._createBooleanWithTwoTools()
        innerBody = innerBoolean.getParentGeoFeatureGroup()
        innerLaterFeature = self.doc.addObject("PartDesign::AdditiveBox", "InnerLaterFeature")
        innerBody.addObject(innerLaterFeature)

        outerBody = self.doc.addObject("PartDesign::Body", "OuterResultBody")
        outerBoolean = self.doc.addObject("PartDesign::Boolean", "OuterBoolean")
        outerBody.addObject(outerBoolean)
        outerBoolean.Group = [innerBody]
        outerLaterFeature = self.doc.addObject("PartDesign::AdditiveBox", "OuterLaterFeature")
        outerBody.addObject(outerLaterFeature)
        self.doc.recompute()

        innerBody.ViewObject.hide()
        outerBoolean.ViewObject.show()
        outerLaterFeature.ViewObject.show()
        view = FreeCADGui.activeView()

        view.setActiveObject("pdbody", tools[0])
        self.assertTrue(tools[0].ViewObject.isVisible())
        self.assertTrue(innerBody.ViewObject.isVisible())
        self.assertTrue(innerLaterFeature.ViewObject.isVisible())
        self.assertTrue(outerLaterFeature.ViewObject.isVisible())

        view.setActiveObject("pdbody", None)
        self.assertFalse(tools[0].ViewObject.isVisible())
        self.assertFalse(innerBody.ViewObject.isVisible())
        self.assertTrue(innerLaterFeature.ViewObject.isVisible())
        self.assertTrue(outerLaterFeature.ViewObject.isVisible())

    def testBooleanActiveBodyUsesSinglePlacementPath(self):
        _, tools = self._createBooleanWithTwoTools()
        self._nestInParts(tools[0], 3)

        FreeCADGui.activeView().setActiveObject("pdbody", tools[0])

        self.assertEqual(self._countActiveSceneGraphPaths(tools[0].ViewObject), 1)

    def testBooleanActiveBodyExposureRestoresAfterResync(self):
        boolean, tools = self._createBooleanWithTwoTools()
        view = FreeCADGui.activeView()
        view.setActiveObject("pdbody", tools[0])

        boolean.ViewObject.Visibility = False
        boolean.ViewObject.Visibility = True
        view.setActiveObject("pdbody", None)
        FreeCADGui.updateGui()

        self.assertEqual(self._countActiveSceneGraphPaths(tools[0].ViewObject), 0)

    def testBooleanActiveBodyExposureIsRemovedOnDelete(self):
        boolean, tools = self._createBooleanWithTwoTools()
        outerPart = self._nestInParts(tools[0], 3)
        view = FreeCADGui.activeView()
        view.setActiveObject("pdbody", tools[0])

        boolean.ViewObject.Visibility = False
        boolean.ViewObject.Visibility = True
        self.doc.removeObject(boolean.Name)
        outerPart.ViewObject.hide()
        FreeCADGui.updateGui()

        self.assertEqual(self._countActiveSceneGraphPaths(tools[0].ViewObject), 0)

    def testBooleanActiveBodyVisibilityWhenBooleanIsNotTip(self):
        boolean, tools = self._createBooleanWithTwoTools()
        resultBody = boolean.getParentGeoFeatureGroup()
        laterFeature = self.doc.addObject("PartDesign::AdditiveBox", "LaterFeature")
        resultBody.addObject(laterFeature)
        self.doc.recompute()
        FreeCADGui.updateGui()

        self.assertFalse(boolean.ViewObject.Visibility)
        self.assertTrue(laterFeature.ViewObject.isVisible())

        FreeCADGui.activeView().setActiveObject("pdbody", tools[0])
        self.assertTrue(tools[0].ViewObject.isVisible())
        self.assertFalse(boolean.ViewObject.Visibility)
        self.assertTrue(laterFeature.ViewObject.isVisible())

        FreeCADGui.activeView().setActiveObject("pdbody", None)
        self.assertFalse(tools[0].ViewObject.isVisible())
        self.assertFalse(boolean.ViewObject.isVisible())
        self.assertTrue(laterFeature.ViewObject.isVisible())

    def testBooleanActiveBodyVisibilityWhenBooleanBecomesNonTip(self):
        boolean, tools = self._createBooleanWithTwoTools()
        view = FreeCADGui.activeView()
        view.setActiveObject("pdbody", tools[0])

        resultBody = boolean.getParentGeoFeatureGroup()
        laterFeature = self.doc.addObject("PartDesign::AdditiveBox", "LaterFeature")
        resultBody.addObject(laterFeature)
        self.doc.recompute()
        FreeCADGui.updateGui()

        self.assertTrue(tools[0].ViewObject.isVisible())
        self.assertFalse(boolean.ViewObject.Visibility)
        self.assertTrue(laterFeature.ViewObject.isVisible())

        view.setActiveObject("pdbody", None)
        self.assertFalse(tools[0].ViewObject.isVisible())
        self.assertFalse(boolean.ViewObject.isVisible())
        self.assertTrue(laterFeature.ViewObject.isVisible())

    def testBooleanActiveBodyVisibilityRestoresModeWithOverride(self):
        boolean, tools = self._createBooleanWithTwoTools()
        view = FreeCADGui.activeView()
        viewer = view.getViewer()
        booleanMode = boolean.ViewObject.SwitchNode.whichChild.getValue()

        tools[0].ViewObject.show()
        toolMode = tools[0].ViewObject.SwitchNode.whichChild.getValue()
        tools[0].ViewObject.hide()

        try:
            viewer.setOverrideMode("Wireframe")
            view.setActiveObject("pdbody", tools[0])
            view.setActiveObject("pdbody", None)
        finally:
            viewer.setOverrideMode("As Is")

        self.assertEqual(boolean.ViewObject.SwitchNode.whichChild.getValue(), booleanMode)
        tools[0].ViewObject.show()
        self.assertEqual(tools[0].ViewObject.SwitchNode.whichChild.getValue(), toolMode)

    def testNewBodyUnderActiveAssembly(self):
        assembly = self.doc.addObject("Assembly::AssemblyObject", "Assembly")
        rootPart = self.doc.addObject("App::Part", "RootPart")
        FreeCADGui.activateView("Gui::View3DInventor", True)
        view = FreeCADGui.activeView()
        view.setActiveObject("assembly", assembly)
        # A stale active part outside the assembly must not receive the new body.
        view.setActiveObject("part", rootPart)
        view.setActiveObject("pdbody", None)

        FreeCADGui.runCommand("PartDesign_Body")

        assemblyParts = [obj for obj in assembly.Group if obj.TypeId == "App::Part"]
        self.assertEqual(len(assemblyParts), 1)
        newPart = assemblyParts[0]
        bodies = [obj for obj in newPart.Group if obj.TypeId == "PartDesign::Body"]
        self.assertEqual(len(bodies), 1)
        self.assertEqual([obj for obj in rootPart.Group if obj.TypeId == "PartDesign::Body"], [])
        self.assertIs(view.getActiveObject("part"), newPart)
        self.assertIs(view.getActiveObject("pdbody"), bodies[0])

    def testNewPartUnderActiveAssembly(self):
        assembly = self.doc.addObject("Assembly::AssemblyObject", "Assembly")
        existingPart = self.doc.addObject("App::Part", "ExistingPart")
        assembly.addObject(existingPart)
        FreeCADGui.activateView("Gui::View3DInventor", True)
        view = FreeCADGui.activeView()
        view.setActiveObject("assembly", assembly)
        # An active part inside the assembly must not become the parent of the new part.
        view.setActiveObject("part", existingPart)

        FreeCADGui.runCommand("Std_Part")

        assemblyParts = [obj for obj in assembly.Group if obj.TypeId == "App::Part"]
        self.assertEqual(len(assemblyParts), 2)
        self.assertEqual([obj for obj in existingPart.Group if obj.TypeId == "App::Part"], [])
        newParts = [obj for obj in assemblyParts if obj is not existingPart]
        self.assertEqual(len(newParts), 1)
        self.assertIs(view.getActiveObject("part"), newParts[0])

    def tearDown(self):
        FreeCAD.closeDocument("PartDesignTestSketch")
