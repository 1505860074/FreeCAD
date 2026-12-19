// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2026 FreeCAD contributors                               *
 *                                                                         *
 *   This file is part of the FreeCAD CAx development system.              *
 *                                                                         *
 *   FreeCAD is free software; you can redistribute it and/or modify       *
 *   it under the terms of the GNU Lesser General Public License as        *
 *   published by the Free Software Foundation; either version 2.1 of the  *
 *   License, or (at your option) any later version.                       *
 ***************************************************************************/

#pragma once

#include <QByteArray>
#include <QString>

#include <map>
#include <string>
#include <vector>

#include <Base/Placement.h>

namespace App
{
class Document;
class DocumentObject;
}

namespace Gui
{
namespace DocumentClipboard
{

/// MIME format carrying structural metadata alongside the existing document object data.
inline constexpr const char* MetaMimeType = "application/x-documentobject-meta+json";

enum class ObjectKind
{
    Other,
    Solid,
    Part,
    Assembly,
};

struct Entry
{
    std::string exportName;
    ObjectKind kind = ObjectKind::Other;
    Base::Placement worldPlacement;
    bool hasWorldPlacement = false;
};

struct PreparedCopy
{
    std::vector<App::DocumentObject*> exportObjects;
    std::map<App::DocumentObject*, Entry> overrides;
};

ObjectKind classifyObject(const App::DocumentObject* obj);
Base::Placement worldPlacementOf(const App::DocumentObject* obj);

/// Normalize the selected objects for clipboard export. A legacy App::Link part instance is
/// replaced by its linked plain App::Part definition and remembers the instance's world pose.
PreparedCopy prepareCopySelection(const std::vector<App::DocumentObject*>& selection);

/// Build serialized metadata for the final exported object list.
std::vector<Entry> buildEntries(
    const std::vector<App::DocumentObject*>& objects,
    const std::map<App::DocumentObject*, Entry>& overrides
);

QByteArray serializeMeta(const std::vector<Entry>& entries);
bool parseMeta(const QByteArray& data, std::vector<Entry>& entries);

/// Route imported roots to their active Part/Assembly targets, append copies, and preserve
/// world placements. Returns false only on a hard validation failure (caller aborts the
/// enclosing transaction). Non-fatal fallbacks and warnings are appended to message.
bool applyPaste(
    App::Document* targetDoc,
    const std::vector<App::DocumentObject*>& imported,
    const std::map<std::string, std::string>& nameMap,
    const std::vector<Entry>& entries,
    std::string& message
);

}  // namespace DocumentClipboard
}  // namespace Gui
