# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD contributors
# SPDX-FileNotice: Part of the FreeCAD project.

"""Legacy compatibility alias for :mod:`LegacyAssemblyConverter`.

The part/assembly model no longer has a strict/normal mode switch. Existing migration
scripts may still import ``StrictAssembly`` for ``convert_document`` and
``convert_assembly_file``; new code should import ``LegacyAssemblyConverter`` directly.
"""

from LegacyAssemblyConverter import *  # noqa: F401,F403
