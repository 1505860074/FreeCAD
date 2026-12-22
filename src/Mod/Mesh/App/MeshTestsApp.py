# SPDX-License-Identifier: LGPL-2.1-or-later

#  Copyright (c) 2007 Jürgen Riegel <juergen.riegel@web.de>
#  LGPL

import os
import sys
import io
import FreeCAD, unittest, Mesh
import MeshEnums
import MeshImport
from FreeCAD import Base
import time, tempfile, math

# http://python-kurs.eu/threads.php
try:
    import _thread as thread
except Exception:
    import thread

from os.path import join

# ---------------------------------------------------------------------------
# define the functions to test the FreeCAD mesh module
# ---------------------------------------------------------------------------


class MeshTopoTestCases(unittest.TestCase):
    def setUp(self):
        # set up a planar face with 18 triangles
        self.planarMesh = []
        for x in range(3):
            for y in range(3):
                self.planarMesh.append([0.0 + x, 0.0 + y, 0.0000])
                self.planarMesh.append([1.0 + x, 1.0 + y, 0.0000])
                self.planarMesh.append([0.0 + x, 1.0 + y, 0.0000])
                self.planarMesh.append([0.0 + x, 0.0 + y, 0.0000])
                self.planarMesh.append([1.0 + x, 0.0 + y, 0.0000])
                self.planarMesh.append([1.0 + x, 1.0 + y, 0.0000])

    def testCollapseFacetsSingle(self):
        for i in range(18):
            planarMeshObject = Mesh.Mesh(self.planarMesh)
            planarMeshObject.collapseFacets([i])

    def testCollapseFacetsMultible(self):
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        planarMeshObject.collapseFacets(range(7))

    def testCollapseFacetsAll(self):
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        planarMeshObject.collapseFacets(range(18))

    # fmt: off
    def testCorruptedFacet(self):
        v = FreeCAD.Vector
        mesh = Mesh.Mesh()
        mesh.addFacet(
        v(1.0e1, -1.0e1, 1.0e1),
        v(1.0e1, +1.0e1, 1.0e1),
        v(0.0e0, 0.0e0, 1.0e1))

        mesh.addFacet(
        v(-1.0e1, -1.0e1, 1.0e1),
        v(-1.0e1, +1.0e1, 1.0e1),
        v(0e0, 0.0e0, 1.0e1))

        mesh.addFacet(
        v(+1.0e1, +1.0e1, 1.0e1),
        v(-1.0e1, +1.0e1, 1.0e1),
        v(.0e0, 0.0e0, 1.0e1))

        mesh.addFacet(
        v(+1.0e1, -1.0e1, 1.0e1),
        v(-1.0e1, -1.0e1, 1.0e1),
        v(.0e0, 0.0e0, 1.0e1))

        mesh.addFacet(
        v(-1.0e1, +1.0e1, 1.0e1),
        v(+1.0e1, +1.0e1, 1.0e1),
        v(+1.0e1, +1.0e1, 1.0e1))

        mesh.addFacet(
        v(+1.0e1, +1.0e1, 1.0e1),
        v(+1.0e1, 00.0e1, 1.0e1),
        v(+1.0e1, -1.0e1, 1.0e1))

        self.assertEqual(mesh.CountFacets, 6)
        mesh.fixIndices()
        self.assertEqual(mesh.CountFacets, 5)


# fmt: on


class MeshSplitTestCases(unittest.TestCase):
    def setUp(self):
        self.mesh = Mesh.createBox(1.0, 1.0, 1.0)

    def testSplitFacetOnOneEdge(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, p1, (p2 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_21(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p1 + p3) / 2, (p2 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_12(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p2 + p3) / 2, (p1 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_01(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p1 + p2) / 2, (p2 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_10(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p2 + p3) / 2, (p1 + p2) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_02(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p1 + p2) / 2, (p1 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_20(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p1 + p3) / 2, (p1 + p2) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_5teps(self):
        Vec3d = FreeCAD.Vector
        for i in range(5):
            f = self.mesh.Facets[0]
            p1 = Vec3d(f.Points[0])
            p2 = Vec3d(f.Points[1])
            p3 = Vec3d(f.Points[2])
            self.mesh.splitFacet(0, (p1 + p3) / 2, (p2 + p3) / 2)

        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testFindNearest(self):
        self.assertEqual(len(self.mesh.nearestFacetOnRay((-2, 2, -6), (0, 0, 1))), 0)
        self.assertEqual(len(self.mesh.nearestFacetOnRay((0.5, 0.5, 0.5), (0, 0, 1))), 1)
        self.assertEqual(
            len(self.mesh.nearestFacetOnRay((0.5, 0.5, 0.5), (0, 0, 1), -math.pi / 2)), 0
        )
        self.assertEqual(
            len(self.mesh.nearestFacetOnRay((0.2, 0.1, 0.2), (0, 0, 1))),
            len(self.mesh.nearestFacetOnRay((0.2, 0.1, 0.2), (0, 0, -1))),
        )
        self.assertEqual(
            len(self.mesh.nearestFacetOnRay((0.2, 0.1, 0.2), (0, 0, 1), math.pi / 2)),
            len(self.mesh.nearestFacetOnRay((0.2, 0.1, 0.2), (0, 0, -1), math.pi / 2)),
        )
        # Apply placement to mesh
        plm = Base.Placement(Base.Vector(1, 2, 3), Base.Rotation(1, 1, 1, 1))
        pnt = Base.Vector(0.5, 0.5, 0.5)
        vec = Base.Vector(0.0, 0.0, 1.0)

        self.mesh.Placement = plm
        self.assertEqual(len(self.mesh.nearestFacetOnRay(pnt, vec)), 0)

        # Apply the placement on the ray as well
        pnt = plm.multVec(pnt)
        vec = plm.Rotation.multVec(vec)
        self.assertEqual(len(self.mesh.nearestFacetOnRay(pnt, vec)), 1)

    def testForaminate(self):
        class FilterAngle:
            def __init__(self, mesh, vec, limit):
                self.myMesh = mesh
                self.vec = vec
                self.limit = limit

            def check_angle(self, item):
                angle = self.myMesh.Facets[item].Normal.getAngle(self.vec)
                return angle < self.limit

        results = self.mesh.foraminate((0.0, 0.0, 0.0), (0, 1, 1))
        filtered_result = list(
            filter(
                FilterAngle(self.mesh, FreeCAD.Vector(0, 1, 1), math.pi / 2).check_angle,
                results.keys(),
            )
        )

        self.assertEqual(
            filtered_result, list(self.mesh.foraminate((0.0, 0.0, 0.0), (0, 1, 1), math.pi / 2))
        )

    def testForaminatePlacement(self):
        pnt = Base.Vector(0.0, 0.0, 0.0)
        vec = Base.Vector(0.0, 1.0, 1.0)
        results = self.mesh.foraminate(pnt, vec)
        self.assertEqual(len(results), 4)

        # Apply placement to mesh
        plm = Base.Placement(Base.Vector(1, 2, 3), Base.Rotation(1, 1, 1, 1))
        self.mesh.Placement = plm
        self.assertEqual(len(self.mesh.foraminate(pnt, vec)), 0)

        # Apply the placement on the ray as well
        pnt = plm.multVec(pnt)
        vec = plm.Rotation.multVec(vec)
        results2 = self.mesh.foraminate(pnt, vec)
        self.assertEqual(len(results2), 4)
        self.assertEqual(list(results), list(results2))


class MeshGeoTestCases(unittest.TestCase):
    def setUp(self):
        # set up a planar face with 2 triangles
        self.planarMesh = []

    def testIntersection(self):
        self.planarMesh.append([0.9961, 1.5413, 4.3943])
        self.planarMesh.append([9.4796, 10.024, -3.0937])
        self.planarMesh.append([1.4308, 11.3841, 2.6829])
        self.planarMesh.append([2.6493, 2.2536, 3.0679])
        self.planarMesh.append([13.1126, 0.4857, -4.4417])
        self.planarMesh.append([10.2410, 8.9040, -3.5002])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 0)

    def testIntersection2(self):
        self.planarMesh.append([-16.097176, -29.891157, 15.987688])
        self.planarMesh.append([-16.176304, -29.859991, 15.947966])
        self.planarMesh.append([-16.071451, -29.900553, 15.912505])
        self.planarMesh.append([-16.092241, -29.893408, 16.020439])
        self.planarMesh.append([-16.007210, -29.926180, 15.967641])
        self.planarMesh.append([-16.064457, -29.904951, 16.090832])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        # does definitely NOT intersect
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 0)

    def testIntersectionOfTransformedMesh(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.0])
        self.planarMesh.append([16.0, 8.0, 10.0])
        self.planarMesh.append([6.0, 18.0, 10.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        mat = Base.Matrix()
        mat.rotateX(1.0)
        mat.rotateY(1.0)
        mat.rotateZ(1.0)
        planarMeshObject.transformGeometry(mat)

        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertEqual(len(res), 2)

    def testIntersectionOfParallelTriangles(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.1])
        self.planarMesh.append([16.0, 8.0, 10.1])
        self.planarMesh.append([6.0, 18.0, 10.1])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        mat = Base.Matrix()
        mat.rotateX(1.0)
        mat.rotateY(1.0)
        mat.rotateZ(1.0)
        planarMeshObject.transformGeometry(mat)

        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 0)

    def testIntersectionOnEdge(self):
        self.planarMesh.append([5.0, -1.9371663331985474, 0.49737977981567383])
        self.planarMesh.append([4.0, -1.9371663331985474, 0.49737977981567383])
        self.planarMesh.append([5.0, -1.9842294454574585, 0.25066646933555603])
        self.planarMesh.append([4.6488823890686035, -1.7827962636947632, 0.4577442705631256])
        self.planarMesh.append([4.524135112762451, -2.0620131492614746, 0.5294350385665894])
        self.planarMesh.append([4.6488823890686035, -1.8261089324951172, 0.23069120943546295])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertEqual(len(res), 2)

    def testIntersectionCoplanar(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.0])
        self.planarMesh.append([16.0, 8.0, 10.0])
        self.planarMesh.append([6.0, 18.0, 10.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 2)

    def testIntersectionOverlap(self):
        self.planarMesh.append([0.0, 0.0, 0.0])
        self.planarMesh.append([5.0, 0.0, 0.0])
        self.planarMesh.append([8.0, 5.0, 0.0])
        self.planarMesh.append([4.0, 0.0, 0.0])
        self.planarMesh.append([10.0, 0.0, 0.0])
        self.planarMesh.append([9.0, 5.0, 0.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 2)

    def testIntersectionOfIntersectingEdges(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.0])
        self.planarMesh.append([16.0, 8.0, 10.0])
        self.planarMesh.append([6.0, 18.0, 10.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        edge1 = planarMeshObject.Facets[0].getEdge(2)
        edge2 = planarMeshObject.Facets[1].getEdge(2)
        res = edge1.intersectWithEdge(edge2)
        self.assertTrue(len(res) == 1)
        self.assertEqual(res[0][0], 6.0)
        self.assertEqual(res[0][1], 10.0)
        self.assertEqual(res[0][2], 10.0)

    def testIntersectionOfParallelEdges(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.0])
        self.planarMesh.append([16.0, 8.0, 10.0])
        self.planarMesh.append([6.0, 18.0, 10.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        edge1 = planarMeshObject.Facets[0].getEdge(2)
        edge2 = planarMeshObject.Facets[1].getEdge(0)
        res = edge1.intersectWithEdge(edge2)
        self.assertTrue(len(res) == 0)

    def testIntersectionOfCollinearEdges(self):
        self.planarMesh.append([0.0, 0.0, 0.0])
        self.planarMesh.append([6.0, 0.0, 0.0])
        self.planarMesh.append([3.0, 4.0, 0.0])
        self.planarMesh.append([7.0, 0.0, 0.0])
        self.planarMesh.append([13.0, 0.0, 0.0])
        self.planarMesh.append([10.0, 4.0, 0.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        edge1 = planarMeshObject.Facets[0].getEdge(0)
        edge2 = planarMeshObject.Facets[1].getEdge(0)
        res = edge1.intersectWithEdge(edge2)
        self.assertTrue(len(res) == 0)

    def testIntersectionOfWarpedEdges(self):
        self.planarMesh.append([0.0, 0.0, 0.0])
        self.planarMesh.append([6.0, 0.0, 0.0])
        self.planarMesh.append([3.0, 4.0, 0.0])
        self.planarMesh.append([2.0, 2.0, 1.0])
        self.planarMesh.append([8.0, 2.0, 1.0])
        self.planarMesh.append([5.0, 6.0, 1.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        edge1 = planarMeshObject.Facets[0].getEdge(1)
        edge2 = planarMeshObject.Facets[1].getEdge(0)
        res = edge1.intersectWithEdge(edge2)
        self.assertTrue(len(res) == 0)

    def testSelfIntersection(self):
        s = b"""solid Simple
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.0e1 0.0e1 1.0e1
        vertex 0.0e1 +1.0e1 1.0e1
        vertex +1.0e1 0.0e1 1.0e1
    endloop
endfacet
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.0e1 +1.0e1 1.0e1
        vertex +1.0e1 0.0e1 1.0e1
        vertex 1.0e1 1.0e1 1.0e1
    endloop
endfacet
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.0e1 0.0e1 1.0e1
        vertex 0.0e1 +1.0e1 1.0e1
        vertex -1.0e1 1.0e1 1.0e1
    endloop
endfacet
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.0e1 0.0e1 1.0e1
        vertex +1.0e1 0.0e1 1.0e1
        vertex +1.0e1 -1.0e1 1.0e1
    endloop
endfacet
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.6e1 0.8e1 1.0e1
        vertex +1.6e1 0.8e1 1.0e1
        vertex +0.6e1 1.8e1 1.0e1
    endloop
endfacet
endsolid Simple"""
        mesh = Mesh.Mesh()
        data = io.BytesIO(s)
        mesh.read(Stream=data, Format="AST")
        self.assertTrue(mesh.hasSelfIntersections())


# Threads


def loadFile(name):
    # lock.acquire()
    mesh = Mesh.Mesh()
    # FreeCAD.Console.PrintMessage("Create mesh instance\n")
    # lock.release()
    mesh.read(name)
    # FreeCAD.Console.PrintMessage("Mesh loaded successfully.\n")


def createMesh(r, s):
    # FreeCAD.Console.PrintMessage("Create sphere (%s,%s)...\n"%(r,s))
    mesh = Mesh.createSphere(r, s)
    # FreeCAD.Console.PrintMessage("... destroy sphere\n")


class LoadMeshInThreadsCases(unittest.TestCase):
    def setUp(self):
        pass

    def testSphereMesh(self):
        for i in range(6, 8):
            thread.start_new(createMesh, (10.0, (i + 1) * 20))
        time.sleep(10)

    def testLoadMesh(self):
        mesh = Mesh.createSphere(10.0, 100)  # a fine sphere
        name = tempfile.gettempdir() + os.sep + "mesh.stl"
        mesh.write(name)
        # FreeCAD.Console.PrintMessage("Write mesh to %s\n"%(name))
        # lock=thread.allocate_lock()
        for i in range(2):
            thread.start_new(loadFile, (name,))
        time.sleep(1)

    def tearDown(self):
        pass


class PolynomialFitCases(unittest.TestCase):
    def setUp(self):
        pass

    def testFitGood(self):
        # symmetric
        v = []
        v.append(FreeCAD.Vector(0, 0, 0.0))
        v.append(FreeCAD.Vector(1, 0, 0.5))
        v.append(FreeCAD.Vector(2, 0, 0.0))
        v.append(FreeCAD.Vector(0, 1, 0.5))
        v.append(FreeCAD.Vector(1, 1, 1.0))
        v.append(FreeCAD.Vector(2, 1, 0.5))
        v.append(FreeCAD.Vector(0, 2, 0.0))
        v.append(FreeCAD.Vector(1, 2, 0.5))
        v.append(FreeCAD.Vector(2, 2, 0.0))
        d = Mesh.polynomialFit(v)
        c = d["Coefficients"]
        # print ("Polynomial: f(x,y)=%f*x^2%+f*y^2%+f*x*y%+f*x%+f*y%+f" % (c[0],c[1],c[2],c[3],c[4],c[5]))
        for i in d["Residuals"]:
            self.assertTrue(math.fabs(i) < 0.0001, "Too high residual %f" % math.fabs(i))

    def testFitExact(self):
        # symmetric
        v = []
        v.append(FreeCAD.Vector(0, 0, 0.0))
        v.append(FreeCAD.Vector(1, 0, 0.0))
        v.append(FreeCAD.Vector(2, 0, 0.0))
        v.append(FreeCAD.Vector(0, 1, 0.0))
        v.append(FreeCAD.Vector(1, 1, 1.0))
        v.append(FreeCAD.Vector(2, 1, 0.0))
        d = Mesh.polynomialFit(v)
        c = d["Coefficients"]
        # print ("Polynomial: f(x,y)=%f*x^2%+f*y^2%+f*x*y%+f*x%+f*y%+f" % (c[0],c[1],c[2],c[3],c[4],c[5]))
        for i in d["Residuals"]:
            self.assertTrue(math.fabs(i) < 0.0001, "Too high residual %f" % math.fabs(i))

    def testFitBad(self):
        # symmetric
        v = []
        v.append(FreeCAD.Vector(0, 0, 0.0))
        v.append(FreeCAD.Vector(1, 0, 0.0))
        v.append(FreeCAD.Vector(2, 0, 0.0))
        v.append(FreeCAD.Vector(0, 1, 0.0))
        v.append(FreeCAD.Vector(1, 1, 1.0))
        v.append(FreeCAD.Vector(2, 1, 0.0))
        v.append(FreeCAD.Vector(0, 2, 0.0))
        v.append(FreeCAD.Vector(1, 2, 0.0))
        v.append(FreeCAD.Vector(2, 2, 0.0))
        d = Mesh.polynomialFit(v)
        c = d["Coefficients"]
        # print ("Polynomial: f(x,y)=%f*x^2%+f*y^2%+f*x*y%+f*x%+f*y%+f" % (c[0],c[1],c[2],c[3],c[4],c[5]))
        for i in d["Residuals"]:
            self.assertFalse(math.fabs(i) < 0.0001, "Residual %f must be higher" % math.fabs(i))

    def tearDown(self):
        pass


class NastranReader(unittest.TestCase):
    def setUp(self):
        self.test_dir = join(FreeCAD.getHomePath(), "Mod", "Mesh", "App", "TestData")

    def testEightCharGRIDElement(self):
        m = Mesh.read(f"{self.test_dir}/NASTRAN_Test_GRID_CQUAD4.bdf")
        self.assertEqual(m.CountPoints, 10)
        self.assertEqual(m.CountFacets, 8)  # Quads split into two triangles

    def testDelimitedGRIDElement(self):
        m = Mesh.read(f"{self.test_dir}/NASTRAN_Test_Delimited_GRID_CQUAD4.bdf")
        self.assertEqual(m.CountPoints, 10)
        self.assertEqual(m.CountFacets, 8)  # Quads split into two triangles

    def testSixteenCharGRIDElement(self):
        m = Mesh.read(f"{self.test_dir}/NASTRAN_Test_GRIDSTAR_CQUAD4.bdf")
        self.assertEqual(m.CountPoints, 4)
        self.assertEqual(m.CountFacets, 2)  # Quads split into two triangles

    def testCTRIA3Element(self):
        m = Mesh.read(f"{self.test_dir}/NASTRAN_Test_GRID_CTRIA3.bdf")
        self.assertEqual(m.CountPoints, 3)
        self.assertEqual(m.CountFacets, 1)

    def tearDown(self):
        pass


class MeshSubElement(unittest.TestCase):
    def setUp(self):
        self.mesh = Mesh.createBox(1.0, 1.0, 1.0)

    def testCenterOfGravity(self):
        c = self.mesh.CenterOfGravity
        self.assertEqual(c, Base.Vector(0.0, 0.0, 0.0))

    def testSubElements(self):
        types = self.mesh.getElementTypes()
        self.assertIn("Mesh", types)
        self.assertIn("Segment", types)

    def testCountSubElements(self):
        self.assertEqual(self.mesh.countSubElements("Mesh"), 1)
        self.assertEqual(self.mesh.countSubElements("Segment"), 0)

    def testFacesFromSubElement(self):
        element = self.mesh.getFacesFromSubElement("Mesh", 0)
        self.assertIsInstance(element, tuple)
        self.assertEqual(len(element), 2)
        self.assertEqual(len(element[0]), 8)
        self.assertEqual(len(element[1]), 12)

    def testSegmentSubElement(self):
        self.mesh.addSegment([0, 2, 4, 6, 8])
        self.assertEqual(self.mesh.countSegments(), 1)
        self.assertEqual(self.mesh.countSubElements("Segment"), 1)
        element = self.mesh.getFacesFromSubElement("Segment", 0)
        self.assertIsInstance(element, tuple)
        self.assertEqual(len(element), 2)
        self.assertEqual(len(element[0]), 7)
        self.assertEqual(len(element[1]), 5)
        segment = self.mesh.meshFromSegment(self.mesh.getSegment(0))
        self.assertEqual(segment.CountPoints, 7)
        self.assertEqual(segment.CountFacets, 5)

    def tearDown(self):
        pass


class StlImportTestCases(unittest.TestCase):
    def setUp(self):
        self.tempDir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempDir.cleanup)
        self.stlFile = os.path.join(self.tempDir.name, "cube.stl")
        mesh = Mesh.createBox(10.0, 20.0, 5.0)
        mesh.write(self.stlFile)

        self.prefs = FreeCAD.ParamGet(MeshImport.PREF_GROUP)
        self.oldAutoConvert = self.prefs.GetBool(MeshImport.AUTO_CONVERT_PREF, True)
        self.oldTolerance = self.prefs.GetFloat(
            MeshImport.TOLERANCE_PREF, MeshImport.DEFAULT_TOLERANCE
        )
        self.oldMaxFacets = self.prefs.GetInt(
            MeshImport.MAX_FACETS_PREF, MeshImport.DEFAULT_MAX_FACETS
        )
        self.oldDecimate = self.prefs.GetBool(MeshImport.DECIMATE_PREF, True)
        self.oldDecimateTarget = self.prefs.GetInt(
            MeshImport.DECIMATE_TARGET_PREF, MeshImport.DEFAULT_DECIMATE_TARGET
        )
        self.prefs.SetBool(MeshImport.AUTO_CONVERT_PREF, True)
        self.prefs.SetFloat(MeshImport.TOLERANCE_PREF, 0.1)
        self.prefs.SetInt(MeshImport.MAX_FACETS_PREF, MeshImport.DEFAULT_MAX_FACETS)
        self.prefs.SetBool(MeshImport.DECIMATE_PREF, True)
        self.prefs.SetInt(
            MeshImport.DECIMATE_TARGET_PREF, MeshImport.DEFAULT_DECIMATE_TARGET
        )

        self.doc = FreeCAD.newDocument("StlImportTest")

    def tearDown(self):
        self.prefs.SetBool(MeshImport.AUTO_CONVERT_PREF, self.oldAutoConvert)
        self.prefs.SetFloat(MeshImport.TOLERANCE_PREF, self.oldTolerance)
        self.prefs.SetInt(MeshImport.MAX_FACETS_PREF, self.oldMaxFacets)
        self.prefs.SetBool(MeshImport.DECIMATE_PREF, self.oldDecimate)
        self.prefs.SetInt(MeshImport.DECIMATE_TARGET_PREF, self.oldDecimateTarget)
        if self.doc.Name in FreeCAD.listDocuments():
            FreeCAD.closeDocument(self.doc.Name)

    def testInsertCreatesSolidAndBody(self):
        MeshImport.insert(self.stlFile, self.doc.Name)
        self.doc.recompute()

        meshes = [o for o in self.doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        solids = [o for o in self.doc.Objects if o.TypeId == "Part::Feature"]
        bodies = [o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"]

        self.assertEqual(len(meshes), 1)
        self.assertEqual(len(solids), 1)
        self.assertEqual(len(bodies), 1)
        self.assertFalse(meshes[0].Visibility)
        self.assertFalse(solids[0].Visibility)
        self.assertTrue(bodies[0].Visibility)

        solid = solids[0].Shape
        self.assertEqual(solid.ShapeType, "Solid")
        self.assertTrue(solid.isValid())
        self.assertTrue(solid.isClosed())
        self.assertEqual(len(solid.Faces), 6)
        self.assertAlmostEqual(solid.Volume, 1000.0, places=3)

        body = bodies[0]
        self.assertEqual(body.BaseFeature, solids[0])
        self.assertFalse(body.Shape.isNull())
        self.assertAlmostEqual(body.Shape.Volume, 1000.0, places=3)
        feature_bases = [o for o in body.Group if o.TypeId == "PartDesign::FeatureBase"]
        self.assertEqual(len(feature_bases), 1)
        self.assertEqual(feature_bases[0].BaseFeature, solids[0])

    def testOpenCreatesSolidAndBodyInNewDocument(self):
        docsBefore = set(FreeCAD.listDocuments())
        MeshImport.open(self.stlFile)
        newDocs = set(FreeCAD.listDocuments()) - docsBefore
        self.assertEqual(len(newDocs), 1)
        doc = FreeCAD.getDocument(newDocs.pop())
        self.addCleanup(FreeCAD.closeDocument, doc.Name)
        doc.recompute()

        meshes = [o for o in doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        solids = [o for o in doc.Objects if o.TypeId == "Part::Feature"]
        bodies = [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]
        self.assertEqual(len(meshes), 1)
        self.assertEqual(len(solids), 1)
        self.assertEqual(len(bodies), 1)
        self.assertFalse(meshes[0].Visibility)
        self.assertEqual(bodies[0].BaseFeature, solids[0])
        self.assertEqual(solids[0].Shape.ShapeType, "Solid")
        self.assertAlmostEqual(solids[0].Shape.Volume, 1000.0, places=3)

    def testDisabledPreferenceKeepsMeshOnly(self):
        self.prefs.SetBool(MeshImport.AUTO_CONVERT_PREF, False)
        MeshImport.insert(self.stlFile, self.doc.Name)
        self.doc.recompute()

        meshes = [o for o in self.doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        self.assertEqual(len(meshes), 1)
        self.assertTrue(meshes[0].Visibility)
        self.assertEqual(len([o for o in self.doc.Objects if o.TypeId == "Part::Feature"]), 0)
        self.assertEqual(len([o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"]), 0)

    def testMultipleComponentsCreateSeparateBodies(self):
        mesh = Mesh.createBox(10.0, 20.0, 5.0)
        second = Mesh.createBox(10.0, 20.0, 5.0)
        second.translate(50.0, 0.0, 0.0)
        mesh.addMesh(second)
        multiStl = os.path.join(self.tempDir.name, "two.stl")
        mesh.write(multiStl)
        MeshImport.insert(multiStl, self.doc.Name)
        self.doc.recompute()

        bodies = [o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"]
        self.assertEqual(len(bodies), 2)
        for body in bodies:
            self.assertFalse(body.Shape.isNull())
            self.assertAlmostEqual(body.Shape.Volume, 1000.0, places=3)

    def testMeshAboveFacetLimitKeepsMeshOnlyWhenDecimationDisabled(self):
        self.prefs.SetInt(MeshImport.MAX_FACETS_PREF, 10)
        self.prefs.SetBool(MeshImport.DECIMATE_PREF, False)
        MeshImport.insert(self.stlFile, self.doc.Name)
        self.doc.recompute()

        meshes = [o for o in self.doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        self.assertEqual(len(meshes), 1)
        self.assertTrue(meshes[0].Visibility)
        self.assertEqual(len([o for o in self.doc.Objects if o.TypeId == "Part::Feature"]), 0)
        self.assertEqual(len([o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"]), 0)

    def testMeshAboveFacetLimitIsDecimatedAndConverted(self):
        import Part

        sphere = Part.makeSphere(10.0)
        vertices, facets = sphere.tessellate(1.0)
        mesh = Mesh.Mesh((vertices, facets))
        facetCount = mesh.CountFacets
        self.assertGreater(facetCount, 300)
        sphereStl = os.path.join(self.tempDir.name, "sphere.stl")
        mesh.write(sphereStl)

        target = max(facetCount // 4, 300)
        self.prefs.SetInt(MeshImport.MAX_FACETS_PREF, facetCount // 2)
        self.prefs.SetInt(MeshImport.DECIMATE_TARGET_PREF, target)
        MeshImport.insert(sphereStl, self.doc.Name)
        self.doc.recompute()

        meshes = [o for o in self.doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        solids = [o for o in self.doc.Objects if o.TypeId == "Part::Feature"]
        bodies = [o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"]
        self.assertEqual(len(meshes), 1)
        self.assertEqual(meshes[0].Mesh.CountFacets, facetCount)
        self.assertFalse(meshes[0].Visibility)
        self.assertEqual(len(solids), 1)
        self.assertEqual(len(bodies), 1)
        self.assertTrue(bodies[0].Visibility)

        shape = solids[0].Shape
        self.assertTrue(shape.isValid())
        self.assertTrue(shape.isClosed())
        self.assertLess(len(shape.Faces), facetCount)
        self.assertAlmostEqual(shape.Volume, sphere.Volume, delta=0.05 * sphere.Volume)
        self.assertEqual(bodies[0].BaseFeature, solids[0])

    def testMeshAtFacetLimitIsConverted(self):
        self.prefs.SetInt(MeshImport.MAX_FACETS_PREF, 12)
        MeshImport.insert(self.stlFile, self.doc.Name)
        self.doc.recompute()

        bodies = [o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"]
        self.assertEqual(len(bodies), 1)
        self.assertAlmostEqual(bodies[0].Shape.Volume, 1000.0, places=3)

    def testAnalyticRebuildOfChamferedBoxSTL(self):
        import Part

        box = Part.makeBox(30.0, 20.0, 10.0)
        chamfered = box.makeChamfer(1.0, box.Edges)
        vertices, facets = chamfered.tessellate(0.1)
        mesh = Mesh.Mesh((vertices, facets))
        chamferStl = os.path.join(self.tempDir.name, "chamfered_box.stl")
        mesh.write(chamferStl)
        MeshImport.insert(chamferStl, self.doc.Name)
        self.doc.recompute()

        solids = [o for o in self.doc.Objects if o.TypeId == "Part::Feature"]
        self.assertEqual(len(solids), 1)
        shape = solids[0].Shape
        self.assertTrue(shape.isValid())
        self.assertTrue(shape.isClosed())
        self.assertEqual(len(shape.Faces), 26)
        self.assertTrue(all(f.Surface.__class__.__name__ == "Plane" for f in shape.Faces))
        self.assertAlmostEqual(shape.Volume, chamfered.Volume, places=2)

    def testAnalyticRebuildOfChamferedBossSTL(self):
        import Part

        box = Part.makeBox(30.0, 20.0, 10.0)
        boss = Part.makeCylinder(5.0, 8.0, Base.Vector(15.0, 10.0, 10.0))
        base = box.fuse(boss)
        edges = [e for e in base.Edges if e.Length > 1e-7]
        chamfered = base.makeChamfer(1.0, edges)
        vertices, facets = chamfered.tessellate(0.1)
        mesh = Mesh.Mesh((vertices, facets))
        chamferStl = os.path.join(self.tempDir.name, "chamfered_boss.stl")
        mesh.write(chamferStl)
        MeshImport.insert(chamferStl, self.doc.Name)
        self.doc.recompute()

        solids = [o for o in self.doc.Objects if o.TypeId == "Part::Feature"]
        self.assertEqual(len(solids), 1)
        shape = solids[0].Shape
        self.assertTrue(shape.isValid())
        self.assertTrue(shape.isClosed())
        self.assertEqual(len(shape.Faces), 30)
        kinds = {}
        for face in shape.Faces:
            name = face.Surface.__class__.__name__
            kinds[name] = kinds.get(name, 0) + 1
        self.assertEqual(kinds.get("Cone"), 2)
        self.assertEqual(kinds.get("Cylinder"), 1)
        self.assertAlmostEqual(shape.Volume, chamfered.Volume, places=2)

    def testAnalyticRebuildOfFilletedBoxSTL(self):
        import Part

        box = Part.makeBox(30.0, 20.0, 10.0)
        edges = [e for e in box.Edges if e.Length > 1e-7]
        filleted = box.makeFillet(1.0, edges)
        vertices, facets = filleted.tessellate(0.1)
        mesh = Mesh.Mesh((vertices, facets))
        filletStl = os.path.join(self.tempDir.name, "filleted_box.stl")
        mesh.write(filletStl)
        MeshImport.insert(filletStl, self.doc.Name)
        self.doc.recompute()

        solids = [o for o in self.doc.Objects if o.TypeId == "Part::Feature"]
        self.assertEqual(len(solids), 1)
        shape = solids[0].Shape
        self.assertTrue(shape.isValid())
        self.assertTrue(shape.isClosed())
        self.assertEqual(len(shape.Faces), 26)
        kinds = {}
        for face in shape.Faces:
            name = face.Surface.__class__.__name__
            kinds[name] = kinds.get(name, 0) + 1
        self.assertEqual(kinds.get("Plane"), 6)
        self.assertEqual(kinds.get("Cylinder"), 12)
        self.assertEqual(kinds.get("Sphere"), 8)
        self.assertAlmostEqual(shape.Volume, filleted.Volume, places=2)

    def testOpenMeshIsNotConverted(self):
        mesh = Mesh.createBox(10.0, 20.0, 5.0)
        mesh.removeFacets([0])
        openStl = os.path.join(self.tempDir.name, "open.stl")
        mesh.write(openStl)
        MeshImport.insert(openStl, self.doc.Name)
        self.doc.recompute()

        meshes = [o for o in self.doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        self.assertEqual(len(meshes), 1)
        self.assertTrue(meshes[0].Visibility)
        self.assertEqual(len([o for o in self.doc.Objects if o.TypeId == "Part::Feature"]), 0)
        self.assertEqual(len([o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"]), 0)


class ExportQualityTestCases(unittest.TestCase):
    PREF_GROUP = "User parameter:BaseApp/Preferences/Mod/Mesh"

    def setUp(self):
        import Part

        self.tempDir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempDir.cleanup)
        self.doc = FreeCAD.newDocument("MeshExportQualityTest")
        box = Part.makeBox(12.0, 8.0, 6.0)
        edges = [e for e in box.Edges if e.Length > 1e-7]
        filleted = box.makeFillet(1.0, edges)
        self.source = self.doc.addObject("Part::Feature", "FilletSource")
        self.source.Shape = filleted
        self.doc.recompute()

        self.prefs = FreeCAD.ParamGet(self.PREF_GROUP)
        self.oldValues = {
            "MaxDeviationExport": self.prefs.GetFloat("MaxDeviationExport", 0.1),
            "ExportAngularDeflection": self.prefs.GetFloat("ExportAngularDeflection", 15.0),
            "ExportMaxFacets": self.prefs.GetInt("ExportMaxFacets", 30000),
            "ExportMinFacetArea": self.prefs.GetFloat("ExportMinFacetArea", 1e-4),
            "ExportMinFacetEdge": self.prefs.GetFloat("ExportMinFacetEdge", 1e-4),
            "ExportStrictQuality": self.prefs.GetBool("ExportStrictQuality", True),
        }
        self.prefs.SetFloat("MaxDeviationExport", 0.05)
        self.prefs.SetFloat("ExportAngularDeflection", 15.0)
        self.prefs.SetInt("ExportMaxFacets", 30000)
        self.prefs.SetFloat("ExportMinFacetArea", 1e-4)
        self.prefs.SetFloat("ExportMinFacetEdge", 1e-4)
        self.prefs.SetBool("ExportStrictQuality", True)

    def tearDown(self):
        self.prefs.SetFloat("MaxDeviationExport", self.oldValues["MaxDeviationExport"])
        self.prefs.SetFloat(
            "ExportAngularDeflection", self.oldValues["ExportAngularDeflection"]
        )
        self.prefs.SetInt("ExportMaxFacets", self.oldValues["ExportMaxFacets"])
        self.prefs.SetFloat("ExportMinFacetArea", self.oldValues["ExportMinFacetArea"])
        self.prefs.SetFloat("ExportMinFacetEdge", self.oldValues["ExportMinFacetEdge"])
        self.prefs.SetBool("ExportStrictQuality", self.oldValues["ExportStrictQuality"])
        if self.doc.Name in FreeCAD.listDocuments():
            FreeCAD.closeDocument(self.doc.Name)

    @staticmethod
    def _qualityStats(mesh):
        points = [point.Vector for point in mesh.Points]
        minArea = None
        minEdge = None
        for facet in mesh.Facets:
            i0, i1, i2 = facet.PointIndices
            p0, p1, p2 = points[i0], points[i1], points[i2]
            e01 = p1 - p0
            e12 = p2 - p1
            e20 = p0 - p2
            area = 0.5 * (p1 - p0).cross(p2 - p0).Length
            edge = min(e01.Length, e12.Length, e20.Length)
            minArea = area if minArea is None else min(minArea, area)
            minEdge = edge if minEdge is None else min(minEdge, edge)
        return minArea, minEdge

    def testExportFilletRespectsQualityLimits(self):
        output = os.path.join(self.tempDir.name, "fillet.stl")
        Mesh.export([self.source], output)
        self.assertTrue(os.path.exists(output))
        mesh = Mesh.Mesh(output)
        self.assertGreater(mesh.CountFacets, 0)
        self.assertLessEqual(mesh.CountFacets, 30000)
        minArea, minEdge = self._qualityStats(mesh)
        self.assertGreaterEqual(minArea, 1e-4 * 0.98)
        self.assertGreaterEqual(minEdge, 1e-4 * 0.98)

    def testExportAngularDeflectionControlsDensity(self):
        fine = os.path.join(self.tempDir.name, "fine.stl")
        coarse = os.path.join(self.tempDir.name, "coarse.stl")
        self.prefs.SetFloat("ExportAngularDeflection", 15.0)
        Mesh.export([self.source], fine)
        self.prefs.SetFloat("ExportAngularDeflection", 90.0)
        Mesh.export([self.source], coarse)
        fineCount = Mesh.Mesh(fine).CountFacets
        coarseCount = Mesh.Mesh(coarse).CountFacets
        self.assertGreater(fineCount, coarseCount)

    def testStrictExportRejectsTooManyFacets(self):
        self.prefs.SetInt("ExportMaxFacets", 4)
        self.prefs.SetBool("ExportStrictQuality", True)
        output = os.path.join(self.tempDir.name, "too_many.stl")
        with self.assertRaises(Exception):
            Mesh.export([self.source], output)
        self.assertFalse(os.path.exists(output))

    def testStrictExportRejectsTinyFacetThreshold(self):
        self.prefs.SetFloat("ExportMinFacetArea", 1000.0)
        self.prefs.SetBool("ExportStrictQuality", True)
        output = os.path.join(self.tempDir.name, "tiny_area.stl")
        with self.assertRaises(Exception):
            Mesh.export([self.source], output)
        self.assertFalse(os.path.exists(output))

    def testNonStrictExportWarnsAndWrites(self):
        self.prefs.SetInt("ExportMaxFacets", 4)
        self.prefs.SetBool("ExportStrictQuality", False)
        output = os.path.join(self.tempDir.name, "warn.stl")
        Mesh.export([self.source], output)
        self.assertTrue(os.path.exists(output))
        self.assertGreater(Mesh.Mesh(output).CountFacets, 4)


class MeshProperty(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("MeshTest")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def testMaterial(self):
        mesh = self.doc.addObject("Mesh::Feature", "Sphere")
        mesh.Mesh = Mesh.createBox(1.0, 1.0, 1.0)
        len1 = int(mesh.Mesh.CountFacets / 2)
        len2 = int(mesh.Mesh.CountFacets - len1)
        material = {"transparency": [0.2] * len1 + [0.8] * len2}
        material["binding"] = MeshEnums.Binding.PER_FACE
        material["ambientColor"] = [(1, 0, 0)] * (len1 + len2)
        material["diffuseColor"] = [(0, 1, 0)] * (len1 + len2)
        material["specularColor"] = [(0, 0, 1)] * (len1 + len2)
        material["emissiveColor"] = [(1, 1, 1)] * (len1 + len2)
        material["shininess"] = [0.3] * (len1 + len2)

        mesh.addProperty("Mesh::PropertyMaterial", "Material")
        mesh.Material = material

        TempPath = tempfile.gettempdir()
        SaveName = TempPath + os.sep + "mesh_with_material.FCStd"
        self.doc.saveAs(SaveName)
        FreeCAD.closeDocument(self.doc.Name)

        self.doc = FreeCAD.openDocument(SaveName)
        mesh2 = self.doc.Sphere
        material2 = mesh2.Material

        self.assertEqual(int(material2["binding"]), int(MeshEnums.Binding.PER_FACE))
        self.assertEqual(len(material2["ambientColor"]), len1 + len2)
        self.assertEqual(len(material2["diffuseColor"]), len1 + len2)
        self.assertEqual(len(material2["specularColor"]), len1 + len2)
        self.assertEqual(len(material2["emissiveColor"]), len1 + len2)
        self.assertEqual(len(material2["shininess"]), len1 + len2)
        self.assertEqual(len(material2["transparency"]), len1 + len2)
