// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2026 FreeCAD contributors                               *
 *                                                                         *
 *   This file is part of the FreeCAD CAx development system.              *
 *                                                                         *
 *   FreeCAD is free software: you can redistribute it and/or modify       *
 *   it under the terms of the GNU Lesser General Public License as        *
 *   published by the Free Software Foundation, either version 2.1 of the  *
 *   License, or (at your option) any later version.                       *
 *                                                                         *
 *   FreeCAD is distributed in the hope that it will be useful,            *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of       *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the        *
 *   GNU Lesser General Public License for more details.                   *
 *                                                                         *
 *   You should have received a copy of the GNU Lesser General Public     *
 *   License along with FreeCAD; if not, write to the Free Software        *
 *   Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  *
 *   USA                                                                   *
 *                                                                         *
 ***************************************************************************/

#pragma once

#include <FCGlobal.h>

namespace App
{
class Document;
class DocumentObject;
class Part;
}  // namespace App

namespace Gui
{

/// Active containers read from the active 3D view's active-object keys.
struct GuiExport ActiveObjectContext
{
    App::Document* document = nullptr;
    /// Active Assembly::AssemblyObject, if any.
    App::DocumentObject* assembly = nullptr;
    /// Active plain App::Part usable as a container for solids. A part that does not belong
    /// to the active assembly (a stale PARTKEY) is ignored.
    App::Part* part = nullptr;
    /// Active PartDesign::Body, if any.
    App::DocumentObject* body = nullptr;
};

/** Resolve the active assembly, plain part and body from the active view.
 *
 * When \a doc is null the active document is used. The active part is only accepted when
 * it is inside the active assembly (if an assembly is active), so stale active-object keys
 * left from another container cannot redirect creation commands.
 */
GuiExport ActiveObjectContext getActiveObjectContext(App::Document* doc = nullptr);

/// Return the resolved plain part that can receive a new solid, or nullptr.
GuiExport App::Part* getActiveSolidPart(App::Document* doc = nullptr);

/** Resolve the container for a newly created solid object.
 *
 * If a valid active plain part exists it is returned. Otherwise, when an assembly is
 * active, a new plain App::Part is created inside that assembly, made the active part and
 * returned. Returns nullptr when no active part or assembly is available (the caller then
 * creates the object at the document root).
 */
GuiExport App::Part* getOrCreateSolidTargetPart(App::Document* doc = nullptr);

}  // namespace Gui
