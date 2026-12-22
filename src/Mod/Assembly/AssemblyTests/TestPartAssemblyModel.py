# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD contributors
# SPDX-FileNotice: Part of the FreeCAD project.

################################################################################
#                                                                              #
#   FreeCAD is free software: you can redistribute it and/or modify            #
#   it under the terms of the GNU Lesser General Public License as             #
#   published by the Free Software Foundation, either version 2.1              #
#   of the License, or (at your option) any later version.                     #
#                                                                              #
#   FreeCAD is distributed in the hope that it will be useful,                 #
#   but WITHOUT ANY WARRANTY; without even the implied warranty of            #
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the               #
#   GNU Lesser General Public License for more details.                        #
#                                                                              #
################################################################################

import os
import unittest

import FreeCAD as App
import Part


def _move(x=0.0, y=0.0, z=0.0):
    return App.Placement(App.Vector(x, y, z), App.Rotation())


class TestPartAssemblyModel(unittest.TestCase):
    def setUp(self):
        doc_name = "PartAssemblyModel_" + self._testMethodName
        if doc_name in App.listDocuments():
            App.closeDocument(doc_name)
        self.doc = App.newDocument(doc_name)

    def tearDown(self):
        if self.doc:
            App.closeDocument(self.doc.Name)

    def _make_part_definition(self, name="PartDef", local_x=0.0, with_body=False):
        part = self.doc.addObject("App::Part", name)
        box = self.doc.addObject("Part::Box", name + "_Box")
        box.Placement = _move(local_x)
        part.addObject(box)
        entities = [box]
        if with_body:
            body = self.doc.addObject("PartDesign::Body", name + "_Body")
            part.addObject(body)
            entities.append(body)
        return part, entities

    def _reject_in_group(self, group_obj, obj):
        try:
            group_obj.Group = list(group_obj.Group) + [obj]
        except Exception:
            pass
        self.assertNotIn(obj, group_obj.Group)

    def test_part_allows_only_entities_and_independent_placement_is_editable(self):
        part, entities = self._make_part_definition("P", local_x=3.0, with_body=True)
        self.assertEqual(len(part.Group), 2)
        self.assertEqual(part.Placement, App.Placement())

        # Independent parts (copy-based model) have an editable placement.
        part.Placement = _move(10, 20, 30)
        self.assertTrue(part.Placement.isSame(_move(10, 20, 30), 1e-9))
        self.assertNotIn("ReadOnly", part.getPropertyStatus("Placement"))

        # Entities keep editable local placements inside the part.
        entities[0].Placement.Base = App.Vector(7.0, 0.0, 0.0)
        self.assertAlmostEqual(entities[0].Placement.Base.x, 7.0)

        nested_part = self.doc.addObject("App::Part", "NestedPart")
        nested_asm = self.doc.addObject("Assembly::AssemblyObject", "NestedAsm")
        link = self.doc.addObject("App::Link", "LinkToPart")
        link.LinkedObject = part
        plain_group = self.doc.addObject("App::DocumentObjectGroup", "PlainGroup")
        datum = self.doc.addObject("App::Plane", "DatumPlane")
        for bad in (nested_part, nested_asm, link, plain_group, datum):
            self._reject_in_group(part, bad)

        # The addObject() API uses the same whitelist.
        self.assertEqual(part.addObject(nested_part), [])
        self.assertNotIn(nested_part, part.Group)

    def test_linked_root_part_keeps_fixed_identity_origin_for_compatibility(self):
        part, _ = self._make_part_definition("PartDef", local_x=3.0)
        part.Placement = _move(7, 8, 9)
        self.assertTrue(part.Placement.isSame(_move(7, 8, 9), 1e-9))

        root = self.doc.addObject("Assembly::AssemblyObject", "Root")
        instance = root.newObject("App::Link", "PartInstance")
        instance.LinkedObject = part
        self.assertTrue(part.Placement.isSame(App.Placement(), 1e-9))
        self.assertIn("ReadOnly", part.getPropertyStatus("Placement"))
        instance.Placement = _move(5, 0, 0)
        self.assertAlmostEqual(instance.Placement.Base.x, 5.0)

        # Clearing the Link releases the compatibility lock again.
        instance.LinkedObject = None
        self.assertNotIn("ReadOnly", part.getPropertyStatus("Placement"))
        part.Placement = _move(1, 2, 3)
        self.assertTrue(part.Placement.isSame(_move(1, 2, 3), 1e-9))

        # Deleting the last Link object also releases the compatibility lock.
        instance2 = root.newObject("App::Link", "PartInstance2")
        instance2.LinkedObject = part
        self.assertIn("ReadOnly", part.getPropertyStatus("Placement"))
        self.assertTrue(part.Placement.isSame(App.Placement(), 1e-9))
        self.doc.removeObject(instance2.Name)
        self.assertNotIn("ReadOnly", part.getPropertyStatus("Placement"))
        part.Placement = _move(2, 3, 4)
        self.assertTrue(part.Placement.isSame(_move(2, 3, 4), 1e-9))

    def test_assembly_accepts_part_copies_and_rejects_bare_geometry(self):
        root = self.doc.addObject("Assembly::AssemblyObject", "Root")
        root.Placement = _move(1, 2, 3)
        self.assertTrue(root.Placement.isSame(_move(1, 2, 3), 1e-9))
        self.assertNotIn("ReadOnly", root.getPropertyStatus("Placement"))

        part, _ = self._make_part_definition("PartDef")
        self.assertIn(part, root.addObject(part))
        self.assertIn(part, root.Group)
        part.Placement = _move(5, 0, 0)
        self.assertAlmostEqual(part.Placement.Base.x, 5.0)

        box_bad = self.doc.addObject("Part::Box", "BareBox")
        body_bad = self.doc.addObject("PartDesign::Body", "BareBody")
        for bad in (box_bad, body_bad):
            self._reject_in_group(root, bad)

        # A Link to a Part::Feature is also not a valid part instance.
        link = root.newObject("App::Link", "BadLink")
        with self.assertRaises(Exception):
            link.LinkedObject = box_bad
        self.assertIsNone(link.LinkedObject)

        # Link arrays are rejected in assemblies.
        array = root.newObject("App::Link", "ArrayLink")
        array.LinkedObject = part
        with self.assertRaises(Exception):
            array.ElementCount = 2
        self.assertEqual(array.ElementCount, 0)
        with self.assertRaises(Exception):
            root.newObject("Part::LinkArrayLinear", "PatternArray")
        self.assertNotIn("PatternArray", [o.Name for o in root.Group])

        # A Link to a plain App::Part definition remains supported for legacy models.
        instance = root.newObject("App::Link", "PartInstance")
        instance.LinkedObject = part
        instance.Placement = _move(8, 0, 0)
        self.assertIn(instance, root.Group)
        self.assertAlmostEqual(instance.Placement.Base.x, 8.0)

    def test_nested_subassembly_uses_local_placements_and_world_chain(self):
        root = self.doc.addObject("Assembly::AssemblyObject", "Root")
        part, entities = self._make_part_definition("PartDef", local_x=2.0)
        # linked part definition origin is fixed identity, entity placement is local
        entities[0].Placement = _move(2.0, 0, 0)

        sub = root.newObject("Assembly::AssemblyObject", "Sub")
        self.assertIn(sub, root.Group)
        sub.Placement = _move(10, 0, 0)
        self.assertAlmostEqual(sub.Placement.Base.x, 10.0)

        link = sub.newObject("App::Link", "PartInstance")
        link.LinkedObject = part
        link.Placement = _move(0, 20, 0)
        self.doc.recompute()

        # World pose is root(identity) * Sub * Link = (10, 20, 0)
        world_link = root.getPlacementOf("Sub.PartInstance")
        self.assertTrue(world_link.isSame(_move(10, 20, 0), 1e-7))
        # Entity inside the part definition is included in the parent chain.
        world_entity = root.getPlacementOf("Sub.PartInstance.PartDef_Box")
        self.assertTrue(world_entity.isSame(_move(12, 20, 0), 1e-7))

        # Moving only the part instance leaves the definition and subassembly place intact.
        link.Placement = _move(0, 25, 0)
        self.doc.recompute()
        self.assertTrue(sub.Placement.isSame(_move(10, 0, 0), 1e-7))
        self.assertTrue(part.Placement.isSame(App.Placement(), 1e-9))
        self.assertTrue(
            root.getPlacementOf("Sub.PartInstance.PartDef_Box").isSame(_move(12, 25, 0), 1e-7)
        )

        # Sub-assemblies are allowed; their local placement is editable, and their
        # internal part instances are the movable items.
        movable = __import__("UtilsAssembly").getMovablePartsWithin(root)
        self.assertEqual(movable, [sub])

    def test_root_assembly_placement_is_editable(self):
        root = self.doc.addObject("Assembly::AssemblyObject", "Root")
        self.assertNotIn("ReadOnly", root.getPropertyStatus("Placement"))
        root.Placement = _move(3, 4, 5)
        self.assertTrue(root.Placement.isSame(_move(3, 4, 5), 1e-9))

        part, _ = self._make_part_definition("PartDef", local_x=2.0)
        root.addObject(part)
        part.Placement = _move(10, 0, 0)
        self.doc.recompute()
        self.assertTrue(
            root.getPlacementOf("PartDef.PartDef_Box").isSame(_move(15, 4, 5), 1e-7)
        )

        # Moving the root moves every component with it without modifying local placements.
        root.Placement = _move(0, 1, 0)
        self.doc.recompute()
        self.assertTrue(part.Placement.isSame(_move(10, 0, 0), 1e-9))
        self.assertTrue(
            root.getPlacementOf("PartDef.PartDef_Box").isSame(_move(12, 1, 0), 1e-7)
        )

    def test_source_subassembly_is_root_in_its_own_document(self):
        # A source assembly not contained in a parent can also be moved in its own document.
        source = self.doc.addObject("Assembly::AssemblyObject", "SourceAssembly")
        source.Placement = _move(3, 4, 5)
        self.assertTrue(source.Placement.isSame(_move(3, 4, 5), 1e-9))
        self.assertNotIn("ReadOnly", source.getPropertyStatus("Placement"))

        # Referencing it through an AssemblyLink in a parent gives a local instance pose.
        parent = self.doc.addObject("Assembly::AssemblyObject", "ParentAssembly")
        inst = parent.newObject("Assembly::AssemblyLink", "SubInstance")
        inst.LinkedObject = source
        inst.Placement = _move(100, 0, 0)
        self.assertAlmostEqual(inst.Placement.Base.x, 100.0)
        self.assertTrue(source.Placement.isSame(_move(3, 4, 5), 1e-9))

    def test_legacy_document_is_not_silently_repaired_on_load(self):
        import tempfile

        # Build a legacy model with the internal migration bypass: an App::Part container
        # with a non-identity placement containing a nested part, plus an assembly holding
        # a link to bare geometry (invalid under the unified model).
        doc_name = "LegacyFixture_" + self._testMethodName
        if doc_name in App.listDocuments():
            App.closeDocument(doc_name)
        legacy = App.newDocument(doc_name, legacy=True)
        try:
            part = legacy.addObject("App::Part", "LegacyPart")
            part.Placement = _move(3, 4, 5)
            nested = legacy.addObject("App::Part", "NestedLegacyPart")
            part.addObject(nested)
            box = legacy.addObject("Part::Box", "LegacyBox")
            nested.addObject(box)
            asm = legacy.addObject("Assembly::AssemblyObject", "LegacyAsm")
            bad_link = asm.newObject("App::Link", "BareGeometryLink")
            bad_link.LinkedObject = box
            with tempfile.TemporaryDirectory() as temp_dir:
                path = os.path.join(temp_dir, "legacy_model.FCStd")
                legacy.saveAs(path)
                App.closeDocument(legacy.Name)
                legacy = None

                reopened = App.openDocument(path)
                try:
                    loaded_part = reopened.getObject("LegacyPart")
                    loaded_nested = reopened.getObject("NestedLegacyPart")
                    loaded_asm = reopened.getObject("LegacyAsm")
                    loaded_link = reopened.getObject("BareGeometryLink")
                    # Invalid children stay in place (reported as Error), never silently filtered.
                    self.assertIn(loaded_nested.Name, [o.Name for o in loaded_part.Group])
                    self.assertIn(loaded_link.Name, [o.Name for o in loaded_asm.Group])
                    self.assertIn("Invalid", loaded_part.State)
                    self.assertIn("Invalid", loaded_asm.State)
                    # An independent part (not referenced by a Link) keeps its editable placement.
                    self.assertTrue(loaded_part.Placement.isSame(_move(3, 4, 5), 1e-9))
                    self.assertNotIn("ReadOnly", loaded_part.getPropertyStatus("Placement"))
                finally:
                    App.closeDocument(reopened.Name)

                # Opening the source with the migration bypass preserves legacy state.
                preserved = App.openDocument(path, legacy=True)
                try:
                    preserved_part = preserved.getObject("LegacyPart")
                    self.assertTrue(preserved_part.Placement.isSame(_move(3, 4, 5), 1e-9))
                    self.assertNotIn("Invalid", preserved_part.State)
                finally:
                    App.closeDocument(preserved.Name)
        finally:
            if legacy is not None and legacy.Name in App.listDocuments():
                App.closeDocument(legacy.Name)

    def test_direct_part_copies_world_chain_and_movable_components(self):
        import UtilsAssembly

        root = self.doc.addObject("Assembly::AssemblyObject", "Root")
        p1, _ = self._make_part_definition("P1", local_x=2.0)
        p2, _ = self._make_part_definition("P2", local_x=1.0)
        root.addObject(p1)
        rot = App.Rotation(App.Vector(0, 0, 1), 90)
        p1.Placement = App.Placement(App.Vector(10, 0, 0), rot)
        # World pose includes rotation: P1 placement * (2, 0, 0) = (10, 2, 0).
        self.assertTrue(
            root.getPlacementOf("P1.P1_Box").isSame(
                App.Placement(App.Vector(10, 2, 0), rot), 1e-7
            )
        )

        sub = root.newObject("Assembly::AssemblyObject", "Sub")
        sub.Placement = _move(0, 20, 0)
        sub.addObject(p2)
        p2.Placement = _move(5, 0, 0)
        self.assertTrue(
            root.getPlacementOf("Sub.P2.P2_Box").isSame(_move(6, 20, 0), 1e-7)
        )

        movable = UtilsAssembly.getMovablePartsWithin(root)
        self.assertIn(p1, movable)
        self.assertIn(sub, movable)
        self.assertNotIn(p1.Group[0], movable)

        # A direct part copy can be grounded and solved as an assembly component.
        import JointObject

        jg = UtilsAssembly.getJointGroup(root)
        ground = jg.newObject("App::FeaturePython", "GroundedCopy")
        JointObject.GroundedJoint(ground, p1)
        self.doc.recompute()
        self.assertEqual(root.solve(), 0)
        self.assertTrue(p1.Placement.isSame(App.Placement(App.Vector(10, 0, 0), rot), 1e-7))
        self.assertAlmostEqual(p2.Placement.Base.x, 5.0)

    def test_direct_part_copy_joint_solver_and_reference(self):
        import JointObject
        import UtilsAssembly

        root = self.doc.addObject("Assembly::AssemblyObject", "Root")
        p1, _ = self._make_part_definition("P1")
        p2, _ = self._make_part_definition("P2")
        root.addObject(p1)
        root.addObject(p2)
        p1.Placement = _move(20, 0, 0)
        p2.Placement = _move(0, 0, 0)
        self.doc.recompute()

        # Selection/joint references resolve a direct part copy as the moving part.
        comp, rel = UtilsAssembly.getComponentReference(root, root, "P1.P1_Box.Vertex1")
        self.assertEqual(comp, p1)
        self.assertEqual(rel, "P1_Box.Vertex1")

        jg = UtilsAssembly.getJointGroup(root)
        ground = jg.newObject("App::FeaturePython", "GroundP2")
        JointObject.GroundedJoint(ground, p2)
        joint = jg.newObject("App::FeaturePython", "FixedJoint")
        JointObject.Joint(joint, 0)
        joint.Proxy.setJointConnectors(
            joint,
            [
                (p2, ["P2_Box.Face6", "P2_Box.Vertex7"]),
                (p1, ["P1_Box.Face6", "P1_Box.Vertex7"]),
            ],
        )
        self.doc.recompute()
        self.assertEqual(root.solve(), 0)
        self.assertTrue(p1.Placement.isSame(p2.Placement, 1e-7))
        self.assertTrue(
            root.getPlacementOf("P1.P1_Box").isSame(
                root.getPlacementOf("P2.P2_Box"), 1e-7
            )
        )

    def test_joint_solver_moves_link_instance_in_nested_subassembly(self):
        import JointObject
        import UtilsAssembly

        root = self.doc.addObject("Assembly::AssemblyObject", "Root")
        sub = root.newObject("Assembly::AssemblyObject", "Sub")
        sub.Placement = _move(0, 0, 0)

        p1, _ = self._make_part_definition("P1", local_x=0.0)
        p2, _ = self._make_part_definition("P2", local_x=0.0)
        l1 = sub.newObject("App::Link", "L1")
        l1.LinkedObject = p1
        l2 = sub.newObject("App::Link", "L2")
        l2.LinkedObject = p2
        l1.Placement = _move(0, 0, 0)
        l2.Placement = _move(10, 0, 0)
        self.doc.recompute()

        jg = UtilsAssembly.getJointGroup(root)
        ground = jg.newObject("App::FeaturePython", "Grounded")
        JointObject.GroundedJoint(ground, sub)
        self.doc.recompute()

        # Grounding a nested subassembly and solving the parent keeps its local pose.
        ret = root.solve()
        self.assertEqual(ret, 0)
        self.assertTrue(sub.Placement.isSame(_move(0, 0, 0), 1e-7))
        self.assertTrue(l1.Placement.isSame(_move(0, 0, 0), 1e-7))
        self.assertTrue(l2.Placement.isSame(_move(10, 0, 0), 1e-7))


if __name__ == "__main__":
    unittest.main()
