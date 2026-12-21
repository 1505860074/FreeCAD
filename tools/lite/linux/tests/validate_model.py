# -*- coding: utf-8 -*-
import traceback
import FreeCAD as App

log = open('/tmp/opencode/validate_model.log', 'w')
def L(*a):
    print(*a, file=log); log.flush()

ok = True
def check(cond, msg):
    global ok
    L(('PASS ' if cond else 'FAIL ') + msg)
    if not cond:
        ok = False


try:
    import LegacyAssemblyConverter
    import StrictAssembly
    L('LegacyAssemblyConverter:', LegacyAssemblyConverter.__file__)
    check(hasattr(LegacyAssemblyConverter, 'convert_document'), 'converter API available')
    check(
        StrictAssembly.convert_document is LegacyAssemblyConverter.convert_document,
        'StrictAssembly compatibility alias delegates to LegacyAssemblyConverter',
    )
    check(not hasattr(LegacyAssemblyConverter, 'set_strict_mode'), 'no runtime mode switch')

    d = App.newDocument('ModelAudit')
    try:
        part = d.addObject('App::Part', 'PartDef')
        box = d.addObject('Part::Box', 'Box')
        part.addObject(box)
        check(box in part.Group, 'part accepts a solid entity')
        part.Placement = App.Placement(App.Vector(1, 2, 3), App.Rotation())
        check(part.Placement.isSame(App.Placement(App.Vector(1, 2, 3), App.Rotation()), 1e-9),
              'independent part placement is editable')
        check('ReadOnly' not in part.getPropertyStatus('Placement'),
              'independent part placement is not read-only')

        nested = d.addObject('App::Part', 'NestedPart')
        try:
            part.Group = [box, nested]
            check(False, 'part rejects nested App::Part')
        except Exception:
            check(True, 'part rejects nested App::Part')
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

        copy_part = d.addObject('App::Part', 'PartCopy')
        copy_box = d.addObject('Part::Box', 'CopyBox')
        copy_part.addObject(copy_box)
        asm.addObject(copy_part)
        check(copy_part in asm.Group, 'assembly accepts a direct plain App::Part copy')
        copy_part.Placement = App.Placement(App.Vector(10, 0, 0), App.Rotation())
        check(copy_part.Placement.Base.x == 10.0, 'part copy local placement is editable')

        inst = asm.newObject('App::Link', 'PartInstance')
        inst.LinkedObject = part
        inst.Placement = App.Placement(App.Vector(10, 0, 0), App.Rotation())
        check(inst in asm.Group and inst.LinkedObject == part, 'assembly accepts legacy Link to plain App::Part definition')
        check(inst.Placement.Base.x == 10.0, 'legacy part instance local placement is editable')
        check(part.Placement.isSame(App.Placement(), 1e-9),
              'root part referenced by a legacy Link resets to Identity')
        check('ReadOnly' in part.getPropertyStatus('Placement'),
              'root part referenced by a legacy Link keeps a read-only Identity origin')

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
            check(False, 'LinkArray is rejected in assembly')
        except Exception:
            check(True, 'LinkArray is rejected in assembly')
        check(arr.ElementCount == 0, 'invalid LinkArray ElementCount is rolled back')

        arr.LinkedObject = None
        d.removeObject(inst.Name)
        check('ReadOnly' not in part.getPropertyStatus('Placement'),
              'deleting the last legacy Link unlocks the root part')
    finally:
        App.closeDocument(d.Name)
    L('MODEL', 'PASS' if ok else 'FAIL')
except Exception:
    ok = False
    L('ERROR:', traceback.format_exc())
finally:
    log.close()
    import os
    os._exit(0 if ok else 1)
