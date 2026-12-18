# -*- coding: utf-8 -*-
import traceback
import FreeCAD as App

log = open('/tmp/opencode/validate_strict.log', 'w')
def L(*a):
    print(*a, file=log); log.flush()

ok = True
def check(cond, msg):
    global ok
    L(('PASS ' if cond else 'FAIL ') + msg)
    if not cond:
        ok = False


try:
    import StrictAssembly
    L('StrictAssembly:', StrictAssembly.__file__)
    pref = App.ParamGet('User parameter:BaseApp/Preferences/Mod/Part')
    check(pref.GetBool('StrictAssembly', True), 'strict mode default is true')

    d = App.newDocument('StrictAudit')
    try:
        part = d.addObject('App::Part', 'PartDef')
        box = d.addObject('Part::Box', 'Box')
        part.addObject(box)
        check(box in part.Group, 'part definition accepts a solid entity')
        part.Placement = App.Placement(App.Vector(1, 2, 3), App.Rotation())
        check(part.Placement.isSame(App.Placement(), 1e-9), 'part placement forced to Identity')
        check('ReadOnly' in part.getPropertyStatus('Placement'), 'part placement is read-only')

        nested = d.addObject('App::Part', 'NestedPart')
        try:
            part.Group = [box, nested]
            check(False, 'part definition rejects nested App::Part')
        except Exception:
            check(True, 'part definition rejects nested App::Part')
        check(nested not in part.Group, 'invalid nested part is filtered out')

        asm = d.addObject('Assembly::AssemblyObject', 'Root')
        asm.Placement = App.Placement(App.Vector(4, 5, 6), App.Rotation())
        check(asm.Placement.isSame(App.Placement(), 1e-9), 'root assembly placement forced to Identity')
        try:
            asm.Group = [box]
            check(False, 'assembly rejects bare geometry')
        except Exception:
            check(True, 'assembly rejects bare geometry')
        check(box not in asm.Group, 'invalid bare geometry is filtered out')

        inst = asm.newObject('App::Link', 'PartInstance')
        inst.LinkedObject = part
        inst.Placement = App.Placement(App.Vector(10, 0, 0), App.Rotation())
        check(inst in asm.Group and inst.LinkedObject == part, 'assembly accepts Link to plain App::Part definition')
        check(inst.Placement.Base.x == 10.0, 'part instance local placement is editable')

        bad = asm.newObject('App::Link', 'BadLink')
        try:
            bad.LinkedObject = box
            check(False, 'Link to bare Part::Feature is rejected')
        except Exception:
            check(True, 'Link to bare Part::Feature is rejected')
        check(bad.LinkedObject is None, 'invalid Link target is rolled back')

        arr = asm.newObject('App::Link', 'ArrayLink')
        arr.LinkedObject = part
        try:
            arr.ElementCount = 2
            check(False, 'LinkArray is rejected in strict assembly')
        except Exception:
            check(True, 'LinkArray is rejected in strict assembly')
        check(arr.ElementCount == 0, 'invalid LinkArray ElementCount is rolled back')
    finally:
        App.closeDocument(d.Name)
    L('STRICT', 'PASS' if ok else 'FAIL')
except Exception:
    ok = False
    L('ERROR:', traceback.format_exc())
finally:
    log.close()
    import os
    os._exit(0 if ok else 1)
