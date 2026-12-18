# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileNotice: Part of the FreeCAD project.
#
# Lite build: Measure is kept only as a backend dependency. Load the backend
# so its measurement types remain available, but do not load MeasureGui or
# register any workbench, commands, toolbars or preference pages.

import Measure
