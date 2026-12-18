# LiteTools - startup helpers for the FreeCAD Lite build (GUI only).
# The implementation lives in lite_tools_impl.py so its Qt timer and state
# survive after this InitGui script finishes executing.

import os
import sys

import FreeCAD as App

if getattr(App, "GuiUp", False):
    _mod_dir = os.path.join(App.getResourceDir(), "Mod", "LiteTools")
    if _mod_dir not in sys.path:
        sys.path.insert(0, _mod_dir)
    import lite_tools_impl

    lite_tools_impl.start()
