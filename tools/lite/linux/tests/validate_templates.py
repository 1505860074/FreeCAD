# -*- coding: utf-8 -*-
import os, traceback
import FreeCAD as App

log = open('/tmp/opencode/validate_templates.log', 'w')
def L(*a):
    print(*a, file=log); log.flush()

tdir = os.environ.get('LITE_TEMPLATES_DIR', '/home/pc/github_repos_private/3d_printer_design/templates')

ok = True
def check(cond, msg):
    global ok
    L(('PASS ' if cond else 'FAIL ') + msg)
    if not cond:
        ok = False


def no_invalid(doc):
    return [o.Name for o in doc.Objects if 'Invalid' in o.State or 'Error' in o.State]


def check_part_template(path, parametric=False):
    d = App.openDocument(path)
    try:
        part = d.getObject('PartDef')
        body = d.getObject('零件')
        sheet = d.getObject('参数')
        check(part is not None and part.TypeId == 'App::Part', 'part definition exists: ' + os.path.basename(path))
        check(body is not None and body.TypeId == 'PartDesign::Body', 'body exists: ' + os.path.basename(path))
        check(part is not None and body is not None and body in part.Group, 'body is inside App::Part: ' + os.path.basename(path))
        check(sheet is not None and sheet not in part.Group, 'spreadsheet stays outside part definition: ' + os.path.basename(path))
        check(part.Placement.isSame(App.Placement(), 1e-9), 'independent part origin starts at Identity: ' + os.path.basename(path))
        check('ReadOnly' not in part.getPropertyStatus('Placement'), 'independent part placement is editable: ' + os.path.basename(path))
        check(not no_invalid(d), 'no Invalid objects: ' + os.path.basename(path))
        if not parametric:
            check(sheet.getAlias('B2') == 'thickness', 'part template has parameter aliases')
        else:
            sk = d.getObject('草图')
            check(sk is not None and abs(sk.Shape.BoundBox.XLength - 60.0) < 1e-6, 'parametric template initial length 60')
            sheet.set('B2', '80 mm')
            d.recompute()
            check(abs(sk.Shape.BoundBox.XLength - 80.0) < 1e-6, 'parametric template length follows spreadsheet -> 80')
    finally:
        App.closeDocument(d.Name)


try:
    for fn in ['朱雀_零件模板.FCStd', '朱雀_参数化模板.FCStd', '朱雀_装配体模板.FCStd']:
        p = os.path.join(tdir, fn)
        check(os.path.isfile(p), 'template exists: ' + fn)

    check_part_template(os.path.join(tdir, '朱雀_零件模板.FCStd'), parametric=False)
    check_part_template(os.path.join(tdir, '朱雀_参数化模板.FCStd'), parametric=True)

    d = App.openDocument(os.path.join(tdir, '朱雀_装配体模板.FCStd'))
    try:
        asm = d.getObject('装配体')
        part = d.getObject('PartDef')
        body = d.getObject('Body')
        link = d.getObject('PartInstance')
        check(asm is not None and asm.TypeId == 'Assembly::AssemblyObject', 'assembly template has root assembly')
        check(asm.Placement.isSame(App.Placement(), 1e-9), 'assembly root origin is Identity')
        check(part is not None and part.TypeId == 'App::Part', 'assembly template has top-level App::Part definition')
        check(part is not None and part not in asm.Group, 'part definition is not embedded in assembly')
        check(body is not None and part is not None and body in part.Group, 'body is inside part definition')
        check(link is not None and link.TypeId == 'App::Link', 'assembly contains a part Link instance')
        check(link is not None and link in asm.Group, 'Link instance is inside assembly')
        check(link is not None and part is not None and link.LinkedObject == part, 'Link targets the App::Part definition')
        check(link is not None and link.ElementCount == 0, 'Link is a plain instance (not array/group)')
        check(len([o for o in asm.Group if o.TypeId in ('App::Link', 'Assembly::AssemblyObject', 'Assembly::AssemblyLink')]) == 1, 'assembly template has one legacy part instance')
        check(part.Placement.isSame(App.Placement(), 1e-9), 'linked root part definition origin stays Identity')
        check('ReadOnly' in part.getPropertyStatus('Placement'), 'linked root part definition placement is read-only')
        check(not no_invalid(d), 'no Invalid objects: assembly template')
    finally:
        App.closeDocument(d.Name)
    L('TEMPLATES', 'PASS' if ok else 'FAIL')
except Exception:
    ok = False
    L('ERROR:', traceback.format_exc())
finally:
    log.close()
    os._exit(0 if ok else 1)
