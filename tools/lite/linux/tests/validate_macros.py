# -*- coding: utf-8 -*-
import os, traceback, time
import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtWidgets
from PySide6.QtTest import QTest

log = open('/tmp/opencode/test_lite_macros_gui.log', 'w')
def L(*a):
    print(*a, file=log); log.flush()

MACRO_DIR = '/home/pc/.local/share/FreeCAD/v27-1/Macro'

def exec_macro(name, ns=None):
    path = os.path.join(MACRO_DIR, name)
    code = compile(open(path, encoding='utf-8').read(), path, 'exec')
    g = {'__name__': '__main__', '__file__': path}
    if ns:
        g.update(ns)
    exec(code, g)

def find_tree():
    for w in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget):
        if w.metaObject().className() == 'Gui::TreeWidget':
            return w
    return None

def find_item(item, label):
    if item.text(0) == label:
        return item
    for i in range(item.childCount()):
        r = find_item(item.child(i), label)
        if r:
            return r
    return None

def tree_find(label):
    tree = find_tree()
    root = tree.invisibleRootItem()
    item = find_item(root, label)
    return tree, root, item

def select_tree_item(tree, label):
    tree = find_tree()
    root = tree.invisibleRootItem()
    item = find_item(root, label)
    tree.clearSelection()
    tree.setCurrentItem(item)
    item.setSelected(True)
    Gui.updateGui()

def get_expanded(label):
    tree, root, item = tree_find(label)
    return item.isExpanded()

def set_expanded(label, value):
    tree, root, item = tree_find(label)
    item.setExpanded(value)
    Gui.updateGui()

ok = True
def check(cond, msg):
    global ok
    L(('PASS ' if cond else 'FAIL ') + msg)
    if not cond:
        ok = False

try:
    Gui.showMainWindow(); mw = Gui.getMainWindow(); Gui.updateGui(); QTest.qWait(200)
    doc = App.newDocument('MacroTest')
    g1 = doc.addObject('App::DocumentObjectGroup', 'Group1')
    b1 = doc.addObject('Part::Box', 'Box1'); b1.Length = 10; b1.Width = 10; b1.Height = 10
    g1.addObject(b1)
    sub = doc.addObject('App::DocumentObjectGroup', 'Sub1'); g1.addObject(sub)
    bsub = doc.addObject('Part::Box', 'BoxSub'); sub.addObject(bsub)
    g2 = doc.addObject('App::DocumentObjectGroup', 'Group2')
    b2 = doc.addObject('Part::Box', 'Box2'); b2.Length = 20; b2.Width = 10; b2.Height = 5; g2.addObject(b2)
    g3 = doc.addObject('App::DocumentObjectGroup', 'Group3')
    b3 = doc.addObject('Part::Box', 'Box3'); g3.addObject(b3)
    doc.recompute(); Gui.updateGui(); QTest.qWait(800); Gui.updateGui()
    tree = find_tree()
    check(tree is not None, 'model tree present')
    select_tree_item(tree, 'Group1')
    set_expanded('Group1', True); QTest.qWait(50)
    set_expanded('Sub1', True); QTest.qWait(50)
    set_expanded('Group2', True); QTest.qWait(50)
    set_expanded('Group3', True); QTest.qWait(50)
    select_tree_item(tree, 'Group2')
    exec_macro('CollapseSiblings.FCMacro'); QTest.qWait(50)
    check(not get_expanded('Group1') and not get_expanded('Group3') and get_expanded('Group2'), 'CollapseSiblings collapses other expanded groups only')
    set_expanded('Group1', False); set_expanded('Group1', True); set_expanded('Sub1', True)
    select_tree_item(tree, 'Group1')
    exec_macro('ExpandOneLevel.FCMacro'); QTest.qWait(50)
    check(get_expanded('Group1') and not get_expanded('Sub1'), 'ExpandOneLevel expands only one level')
    exec_macro('TreeCollapseAll.FCMacro'); QTest.qWait(50)
    check(not get_expanded('Group1') and not get_expanded('Group2') and not get_expanded('Group3'), 'TreeCollapseAll collapses groups')

    Gui.Selection.clearSelection(); Gui.Selection.addSelection(b1); Gui.updateGui()
    exec_macro('ShowOnlySelected.FCMacro')
    check(b1.ViewObject.Visibility and not b2.ViewObject.Visibility and not b3.ViewObject.Visibility, 'ShowOnlySelected shows only selected box')
    exec_macro('HideSelected.FCMacro')
    check(not b1.ViewObject.Visibility, 'HideSelected hides selected box')
    Gui.Selection.clearSelection(); Gui.Selection.addSelection(b1)
    exec_macro('ShowOnlySelected.FCMacro')
    exec_macro('ShowAllObjects.FCMacro')
    check(b1.ViewObject.Visibility and b2.ViewObject.Visibility and b3.ViewObject.Visibility, 'ShowAllObjects shows all boxes')

    frozen0 = doc.RecomputesFrozen
    exec_macro('ToggleAutoRecompute.FCMacro')
    check(doc.RecomputesFrozen != frozen0, 'ToggleAutoRecompute toggles frozen state')
    exec_macro('ToggleAutoRecompute.FCMacro')
    check(doc.RecomputesFrozen == frozen0, 'ToggleAutoRecompute restores state')

    # patched dialogs
    captured = []
    orig_info = QtWidgets.QMessageBox.information
    orig_warn = QtWidgets.QMessageBox.warning
    orig_crit = QtWidgets.QMessageBox.critical
    orig_gettext = QtWidgets.QInputDialog.getText
    orig_getitem = QtWidgets.QInputDialog.getItem
    orig_save = QtWidgets.QFileDialog.getSaveFileName
    QtWidgets.QMessageBox.information = staticmethod(lambda *a, **k: captured.append(('info', a[1:])) or QtWidgets.QMessageBox.Ok)
    QtWidgets.QMessageBox.warning = staticmethod(lambda *a, **k: captured.append(('warn', a[1:])) or QtWidgets.QMessageBox.Ok)
    QtWidgets.QMessageBox.critical = staticmethod(lambda *a, **k: captured.append(('crit', a[1:])) or QtWidgets.QMessageBox.Ok)
    try:
        # FindObject
        QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: ('Box2', True))
        Gui.Selection.clearSelection(); Gui.updateGui()
        exec_macro('FindObject.FCMacro')
        sel = Gui.Selection.getSelection()
        check(len(sel) == 1 and sel[0].Name == 'Box2', 'FindObject selects matching object')

        # MeasureSelection
        captured.clear()
        Gui.Selection.clearSelection(); Gui.Selection.addSelection(b1); Gui.updateGui()
        exec_macro('MeasureSelection.FCMacro')
        text = str(captured[-1][1]) if captured else ''
        check('1000.000' in text or '1000' in text, 'MeasureSelection reports volume 1000: ' + text[:120])

        # Export STL/STEP
        stl_path = '/tmp/opencode/macro_export.stl'
        step_path = '/tmp/opencode/macro_export.step'
        for p in (stl_path, step_path):
            if os.path.exists(p): os.remove(p)
        Gui.Selection.clearSelection(); Gui.Selection.addSelection(b1); Gui.updateGui()
        QtWidgets.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (stl_path, 'STL (*.stl)'))
        captured.clear()
        exec_macro('ExportSTL.FCMacro')
        check(os.path.exists(stl_path) and os.path.getsize(stl_path) > 50, 'ExportSTL writes STL file')
        QtWidgets.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (step_path, 'STEP (*.step)'))
        captured.clear()
        exec_macro('ExportSTEP.FCMacro')
        check(os.path.exists(step_path) and os.path.getsize(step_path) > 100, 'ExportSTEP writes STEP file')

        # NewFromTemplate
        new_path = '/tmp/opencode/new_from_template.FCStd'
        if os.path.exists(new_path): os.remove(new_path)
        QtWidgets.QInputDialog.getItem = staticmethod(lambda *a, **k: ('朱雀_零件模板', True))
        QtWidgets.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (new_path, 'FreeCAD Document (*.FCStd)'))
        captured.clear()
        exec_macro('NewFromTemplate.FCMacro')
        check(os.path.exists(new_path) and os.path.getsize(new_path) > 100, 'NewFromTemplate creates file')
        check(App.ActiveDocument is not None and App.ActiveDocument.Name != doc.Name, 'NewFromTemplate opens new doc')
        if App.ActiveDocument is not None and App.ActiveDocument.Name != doc.Name:
            names = [o.Name for o in App.ActiveDocument.Objects]
            check('零件' in names and '参数' in names, 'Template contains 零件 and 参数: ' + str(names))
            App.closeDocument(App.ActiveDocument.Name)
    finally:
        QtWidgets.QMessageBox.information = orig_info
        QtWidgets.QMessageBox.warning = orig_warn
        QtWidgets.QMessageBox.critical = orig_crit
        QtWidgets.QInputDialog.getText = orig_gettext
        QtWidgets.QInputDialog.getItem = orig_getitem
        QtWidgets.QFileDialog.getSaveFileName = orig_save

    App.closeDocument(doc.Name)
    L('OVERALL', 'PASS' if ok else 'FAIL')
except Exception:
    ok = False
    L('ERROR:', traceback.format_exc())
finally:
    log.close()
    os._exit(0 if ok else 1)
