import FreeCAD as App
import FreeCADGui as Gui
import os, time, traceback
from PySide6 import QtWidgets, QtCore
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest

log = open('/tmp/opencode/validate_lite_gui.log', 'w')
def L(*a):
    print(*a, file=log); log.flush()

ok = True
try:
    Gui.showMainWindow()
    mw = Gui.getMainWindow()
    Gui.updateGui()

    # Workbenches
    wb_dict = Gui.listWorkbenches()
    wbs = sorted(wb_dict.keys())
    L('WORKBENCHES:', wbs)
    allowed = {'PartDesignWorkbench', 'PartWorkbench', 'SketcherWorkbench',
               'AssemblyWorkbench', 'SpreadsheetWorkbench', 'MeshWorkbench'}
    extra = [w for w in wbs if w not in allowed and w not in ('NoneWorkbench',)]
    L('EXTRA_WORKBENCHES:', extra)
    if extra:
        ok = False

    # Menus recursively
    texts = []
    def walk_menu(menu, path=''):
        if not menu:
            return
        for act in menu.actions():
            txt = act.text().strip()
            if not txt:
                continue
            clean = txt.replace('&', '')
            texts.append(path + '/' + clean)
            if act.menu():
                walk_menu(act.menu(), path + '/' + clean)
    walk_menu(mw.menuBar())
    banned = ['FEM', 'CAM', 'BIM', 'Robot', 'Reverse', 'Inspection', 'Points', 'Plot',
              'Web', 'Help', 'Start', 'Tux', 'Test', 'OpenSCAD', 'Surface', 'TechDraw',
              'Draft', 'Measure', 'Material', 'JtReader', 'Addon']
    bad_menus = [t for t in texts if any(b.lower() in t.lower() for b in ['FEM_', 'CAM_', '/Fem', '/Cam', '/BIM', '/Robot', '/Inspection', '/Points', '/Plot', '/Web', '/Help', '/Start', '/Tux', '/Test', '/OpenSCAD', '/Surface', '/TechDraw', '/Draft', '/Measure', '/Material'])]
    L('MENU_ENTRIES_COUNT:', len(texts))
    L('BAD_MENU_HITS:', bad_menus[:20])

    # Toolbars
    toolbars = []
    for tb in mw.findChildren(QtWidgets.QToolBar):
        acts = [a.text().replace('&', '') for a in tb.actions() if a.text()]
        toolbars.append((tb.windowTitle(), tb.isVisible(), acts[:8]))
    L('TOOLBARS:')
    for t in toolbars:
        L('  ', t)
    L('TREE_COLLAPSE_TOOLBAR:', [(t.windowTitle(), t.isVisible()) for t in mw.findChildren(QtWidgets.QToolBar) if '树折叠' in t.windowTitle()])
    zq = [(t.windowTitle(), t.isVisible(), len(t.actions())) for t in mw.findChildren(QtWidgets.QToolBar) if '朱雀常用' in t.windowTitle()]
    L('ZHUQUE_TOOLBAR:', zq)
    if not zq or not zq[0][1] or zq[0][2] < 10:
        ok = False

    # Commands
    try:
        cmds = Gui.Command.listAll()
        banned_cmds = [c for c in cmds if any(c.startswith(p) for p in [
            'FEM_', 'CAM_', 'BIM_', 'Robot_', 'Inspection_', 'Points_', 'Plot_', 'Web_',
            'Start_', 'Tux_', 'Test_', 'OpenSCAD_', 'Surface_', 'TechDraw_', 'Draft_',
            'Measure_', 'Material_', 'JtReader_'])]
        L('BANNED_COMMANDS:', banned_cmds[:30])
        if banned_cmds:
            ok = False
        for c in ['Std_SetMaterial', 'Std_SetAppearance']:
            L('CMD', c, 'exists=', Gui.Command.get(c) is not None)
    except Exception:
        L('COMMAND_ENUM_ERROR:', traceback.format_exc())

    # Preferences pages (run modal dialog with a timer to inspect and close it)
    pref_result = {'pages': []}
    try:
        def inspect_and_close():
            try:
                for w in QtWidgets.QApplication.topLevelWidgets():
                    if isinstance(w, QtWidgets.QDialog) and w.isVisible():
                        for tv in w.findChildren(QtWidgets.QTreeView):
                            if tv.objectName() == 'groupsTreeView':
                                m = tv.model()
                                pref_result['pages'] = [str(m.data(m.index(r, 0))) for r in range(m.rowCount())]
                        labels = []
                        for lab in w.findChildren(QtWidgets.QLabel):
                            if lab.isVisible() and lab.text().strip():
                                labels.append(lab.text().strip())
                        pref_result['visible_labels'] = labels
                        for lw in w.findChildren(QtWidgets.QListWidget):
                            names = []
                            for i in range(lw.count()):
                                it = lw.item(i)
                                wdg = lw.itemWidget(it)
                                if wdg:
                                    lbls = [c.text() for c in wdg.findChildren(QtWidgets.QLabel) if c.text()]
                                    names.append(' | '.join(lbls))
                                else:
                                    names.append(it.text())
                            if any('Assembly' in x or 'Part' in x for x in names):
                                pref_result['workbenches'] = names
                        w.reject()
                        return
            except Exception:
                pref_result['err'] = traceback.format_exc()
        QtCore.QTimer.singleShot(800, inspect_and_close)
        Gui.runCommand('Std_DlgPreferences', 0)
        Gui.updateGui()
        pages = pref_result.get('pages', [])
        wb_pages = pref_result.get('workbenches', [])
        L('PREF_GROUPS:', pages)
        L('PREF_WORKBENCH_PAGES:', wb_pages)
        labels_text = ' '.join(pref_result.get('visible_labels', []))
        L('PREF_ADDON_MENTION:', any(k in labels_text for k in ['Addon', '附加组件']))
        if any(k in labels_text for k in ['Addon', '附加组件']):
            ok = False
        bad_pref = [p for p in pages + wb_pages if any(b.lower() in p.lower() for b in [
            'FEM', 'CAM', 'BIM', 'Robot', 'Inspection', 'Points', 'Plot', 'Web', 'Help',
            'Start', 'Tux', 'Test', 'OpenSCAD', 'Surface', 'TechDraw', 'Draft', 'Measure', 'Material'])]
        L('BAD_PREF_PAGES:', bad_pref)
        if bad_pref or not pages or not wb_pages:
            ok = False
    except Exception:
        L('PREF_ERROR:', traceback.format_exc())

    # Shortcut actions
    for n in ['Std_Macro_0', 'Std_Macro_1']:
        c = Gui.Command.get(n)
        L(n, 'shortcut=', repr(c.getShortcut()) if c else None)
    for i in range(2, 13):
        n = 'Std_Macro_%d' % i
        c = Gui.Command.get(n)
        L(n, 'menu=', c.getInfo().get('menuText') if c else None, 'shortcut=', repr(c.getShortcut()) if c else None)

    # Open Zhuque assembly and screenshot
    doc = App.openDocument('/home/pc/github_repos_private/3d_printer_design/朱雀打印机_V1.0/朱雀V1.0_严格装配体.FCStd')
    Gui.updateGui()
    L('OPENED_OBJECTS:', len(doc.Objects))
    QTest.qWait(3000)
    Gui.updateGui()
    L('LITE_TOOLS_FROZEN:', doc.RecomputesFrozen)
    if not doc.RecomputesFrozen:
        ok = False
    # check tree collapsed by LiteTools
    def tree_collapsed_count():
        n = 0
        def walk(it):
            nonlocal n
            if it.isExpanded():
                n += 1
            for i in range(it.childCount()):
                walk(it.child(i))
        for w in mw.findChildren(QtWidgets.QTreeWidget):
            if w.metaObject().className() == 'Gui::TreeWidget':
                root = w.invisibleRootItem()
                for i in range(root.childCount()):
                    top = root.child(i)
                    for j in range(top.childCount()):
                        walk(top.child(j))
        return n
    expanded_n = tree_collapsed_count()
    L('LITE_TOOLS_EXPANDED_ITEMS_AFTER_COLLAPSE:', expanded_n)
    if expanded_n != 0:
        ok = False
    Gui.activateWorkbench('PartWorkbench')
    Gui.activeDocument().activeView().viewAxonometric()
    Gui.activeDocument().activeView().fitAll()
    Gui.updateGui()
    time.sleep(1.0)
    pix = mw.grab()
    path = '/tmp/opencode/validate_lite_gui.png'
    pix.save(path)
    L('SCREENSHOT_SIZE:', os.path.getsize(path))
    App.closeDocument(doc.Name)
    Gui.updateGui()

    # Key shortcuts work with existing macros
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    def find_tree():
        for w in mw.findChildren(QtWidgets.QTreeWidget):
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
    d = App.newDocument('KeyTest')
    g = d.addObject('App::DocumentObjectGroup', 'Group1')
    b = d.addObject('Part::Box', 'Box1'); g.addObject(b)
    sub = d.addObject('App::DocumentObjectGroup', 'Group2')
    b2 = d.addObject('Part::Box', 'Box2'); sub.addObject(b2); g.addObject(sub)
    d.recompute(); Gui.updateGui(); QTest.qWait(200); Gui.updateGui()
    tree = find_tree(); root = tree.invisibleRootItem()
    g1 = find_item(root, 'Group1'); g1.setExpanded(True); Gui.updateGui()
    g2 = find_item(g1, 'Group2'); g2.setExpanded(True); Gui.updateGui()
    b2i = find_item(root, 'Box2'); tree.clearSelection(); tree.setCurrentItem(b2i); b2i.setSelected(True); Gui.updateGui()
    mw.activateWindow(); mw.raise_(); tree.setFocus(); Gui.updateGui()
    QTest.keyClick(tree, Qt.Key_P, Qt.ControlModifier | Qt.AltModifier); QTest.qWait(80); Gui.updateGui()
    L('AFTER_CTRL_ALT_P: g2=', g2.isExpanded(), 'g1=', g1.isExpanded())
    g1.setExpanded(True); Gui.updateGui(); g2 = find_item(g1, 'Group2'); g2.setExpanded(True); Gui.updateGui()
    b2i = find_item(root, 'Box2'); tree.clearSelection(); tree.setCurrentItem(b2i); b2i.setSelected(True); Gui.updateGui()
    QTest.keyClick(tree, Qt.Key_A, Qt.ControlModifier | Qt.AltModifier); QTest.qWait(80); Gui.updateGui()
    L('AFTER_CTRL_ALT_A: g1=', g1.isExpanded(), 'g2=', g2.isExpanded())

    L('GUI_AUDIT_DONE', 'ok=', ok)
except Exception:
    ok = False
    L('ERROR:', traceback.format_exc())
finally:
    log.close()
    os._exit(0 if ok else 1)
