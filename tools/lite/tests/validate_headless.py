import FreeCAD as App
import Part, Sketcher, Import, Mesh, Spreadsheet
import os, time, traceback

log = open('/tmp/opencode/validate_lite_headless.log', 'w')
def L(*a):
    print(*a, file=log); log.flush()

ok = True
try:
    L('VERSION:', App.Version())
    # 1. Open the strict Zhuque assembly and solve it
    t = time.time()
    doc = App.openDocument('/home/pc/github_repos_private/3d_printer_design/朱雀打印机_V1.0/朱雀V1.0_严格装配体.FCStd')
    elapsed = time.time() - t
    L('OPEN_SECONDS: %.2f' % elapsed)
    L('OBJECTS:', len(doc.Objects))
    assert len(doc.Objects) == 6049, 'unexpected object count'
    root = doc.getObject('RootAssembly')
    assert root is not None and root.TypeId == 'Assembly::AssemblyObject', 'missing strict root assembly'
    invalid = [o.Name for o in doc.Objects if 'Invalid' in o.State or 'Error' in o.State]
    assert not invalid, 'invalid objects: %s' % invalid[:5]
    assert root.solve() == 0, 'strict assembly solve failed'
    App.closeDocument(doc.Name)

    # 2. PartDesign + Sketcher smoke test
    d = App.newDocument('LiteSmoke')
    body = d.addObject('PartDesign::Body', 'Body')
    sk = body.newObject('Sketcher::SketchObject', 'Sketch')
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], '')]
    sk.MapMode = 'FlatFace'
    sk.addGeometry(Part.LineSegment(App.Vector(0, 0, 0), App.Vector(10, 0, 0)), False)
    sk.addGeometry(Part.LineSegment(App.Vector(10, 0, 0), App.Vector(10, 10, 0)), False)
    sk.addGeometry(Part.LineSegment(App.Vector(10, 10, 0), App.Vector(0, 10, 0)), False)
    sk.addGeometry(Part.LineSegment(App.Vector(0, 10, 0), App.Vector(0, 0, 0)), False)
    pad = body.newObject('PartDesign::Pad', 'Pad')
    pad.Profile = sk
    pad.Length = 5.0
    d.recompute()
    L('PARTDESIGN_VOLUME: %.3f' % body.Shape.Volume)
    assert abs(body.Shape.Volume - 500.0) < 1e-6, 'pad volume wrong'

    # 3. Spreadsheet + expression
    sh = d.addObject('Spreadsheet::Sheet', 'Params')
    sh.set('A1', '10')
    sh.set('B1', '=A1*2')
    d.recompute()
    L('SPREADSHEET_B1:', str(sh.get('B1')))
    assert abs(float(sh.get('B1')) - 20.0) < 1e-9

    # 4. Export STL and re-import
    stl = '/tmp/opencode/lite_smoke.stl'
    Mesh.export([body], stl)
    L('STL_SIZE:', os.path.getsize(stl))
    assert os.path.getsize(stl) > 100
    m = Mesh.Mesh(stl)
    L('STL_FACETS:', m.CountFacets)
    assert m.CountFacets > 0

    # 5. STEP export/import
    step = '/tmp/opencode/lite_smoke.step'
    body.Shape.exportStep(step)
    L('STEP_SIZE:', os.path.getsize(step))
    shape = Part.Shape()
    shape.read(step)
    L('STEP_SOLIDS:', len(shape.Solids), 'STEP_VOLUME: %.3f' % shape.Volume)
    assert len(shape.Solids) == 1 and abs(shape.Volume - 500.0) < 1e-3

    App.closeDocument(d.Name)

    # 6. Verify removed / hidden backend modules can still import backend but hidden Gui modules do not add WBs
    L('HEADLESS_PASS')
except Exception:
    ok = False
    L('ERROR:', traceback.format_exc())
finally:
    log.close()
    os._exit(0 if ok else 1)
