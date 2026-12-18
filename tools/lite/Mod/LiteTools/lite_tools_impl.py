# -*- coding: utf-8 -*-
"""LiteTools implementation - imported from InitGui.py.

Keeps large assemblies responsive:
  * large documents are frozen from automatic recompute (toggle Ctrl+Alt+R)
  * their model tree is collapsed after loading
  * small documents keep normal FreeCAD behavior

Preferences (BaseApp > Preferences > LiteTools):
  AutoCollapseLargeDocs    (bool, default True)
  LargeDocThreshold        (int,  default 1000)
  FreezeLargeDocRecompute  (bool, default True)
"""

import FreeCAD as App
import FreeCADGui as Gui

try:
    from PySide6 import QtCore, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtWidgets

PREF_PATH = "User parameter:BaseApp/Preferences/LiteTools"
POLL_MS = 500
STABLE_TICKS_REQUIRED = 2

_last_counts = {}
_stable_ticks = {}
_processed = set()
_timer = None


def _get_model_trees():
    mw = Gui.getMainWindow()
    if mw is None:
        return []
    trees = []
    for w in mw.findChildren(QtWidgets.QTreeWidget):
        cls = w.metaObject().className()
        if cls == "Gui::TreeWidget" or cls.endswith("::TreeWidget"):
            trees.append(w)
    return trees


def _collapse_item(item):
    for i in range(item.childCount()):
        _collapse_item(item.child(i))
    if item.isExpanded():
        item.setExpanded(False)


def _collapse_tree_when_ready(attempt=0):
    DOCUMENT_TYPE = 1000
    ready = False
    for tree in _get_model_trees():
        root = tree.invisibleRootItem()
        for i in range(root.childCount()):
            top = root.child(i)
            if top.type() == DOCUMENT_TYPE:
                if top.childCount() == 0:
                    continue
                for j in range(top.childCount()):
                    _collapse_item(top.child(j))
                ready = True
            else:
                _collapse_item(top)
                ready = True
    if ready:
        Gui.updateGui()
        return
    if attempt < 15:
        QtCore.QTimer.singleShot(300, lambda a=attempt + 1: _collapse_tree_when_ready(a))


def _apply_policy(doc, prefs):
    if prefs.GetBool("FreezeLargeDocRecompute", True) and not doc.RecomputesFrozen:
        doc.RecomputesFrozen = True
        App.Console.PrintMessage(
            "LiteTools: 大文档已冻结自动重算（Ctrl+Alt+R 可切换，Ctrl+R 手动重算）\n"
        )
    if prefs.GetBool("AutoCollapseLargeDocs", True):
        _collapse_tree_when_ready()


def _poll():
    try:
        prefs = App.ParamGet(PREF_PATH)
        docs = App.listDocuments()
        alive = set(docs.keys())
        for name in list(_last_counts):
            if name not in alive:
                _last_counts.pop(name, None)
                _stable_ticks.pop(name, None)
        _processed.intersection_update(alive)
        doc = App.ActiveDocument
        if doc is None:
            return
        name = doc.Name
        count = len(doc.Objects)
        if count != _last_counts.get(name, -1):
            _last_counts[name] = count
            _stable_ticks[name] = 0
            return
        _stable_ticks[name] = _stable_ticks.get(name, 0) + 1
        if _stable_ticks[name] < STABLE_TICKS_REQUIRED:
            return
        if name in _processed:
            return
        threshold = int(prefs.GetInt("LargeDocThreshold", 1000))
        if count < threshold:
            return
        _processed.add(name)
        _apply_policy(doc, prefs)
    except Exception as exc:
        App.Console.PrintWarning("LiteTools: %s\n" % exc)


def start():
    global _timer
    if _timer is not None:
        return
    _timer = QtCore.QTimer()
    _timer.setInterval(POLL_MS)
    _timer.timeout.connect(_poll)
    _timer.start()
