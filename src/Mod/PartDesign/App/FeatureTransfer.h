// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   This file is part of the FreeCAD CAx development system.
 *
 *   This library is free software; you can redistribute it and/or
 *   modify it under the terms of the GNU Library General Public
 *   License as published by the Free Software Foundation; either
 *   version 2 of the License, or (at your option) any later version.
 *
 *   This library is distributed in the hope that it will be useful,
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *   GNU Library General Public License for more details.
 *
 *   You should have received a copy of the GNU Library General Public
 *   License along with this library; see the file COPYING.LIB. If not,
 *   write to the Free Software Foundation, Inc., 59 Temple Place,
 *   Suite 330, Boston, MA  02111-1307, USA.
 *
 ***************************************************************************/

#pragma once

#include <map>
#include <string>
#include <vector>

#include <Base/Placement.h>
#include <Base/Vector3D.h>
#include <Mod/PartDesign/PartDesignGlobal.h>

namespace App
{
class Document;
class DocumentObject;
}

namespace PartDesign
{

class Body;

struct FeatureTransferObject
{
    std::string exportName;
    std::string typeName;
    bool selected = false;
    bool solid = false;
    bool attached = false;
    bool bakeAttachment = false;
    long mapMode = 0;
    Base::Placement placement;
    Base::Placement worldPlacement;
};

struct FeatureTransferOriginEntry
{
    int index = 0;
    std::string role;
    std::string datumType;
    Base::Vector3d baseDirection;
    Base::Placement datumPlacement;
    std::vector<std::string> subValues;
};

struct FeatureTransferOriginProperty
{
    std::string objectName;
    std::string propertyName;
    std::string propertyKind;
    std::vector<FeatureTransferOriginEntry> entries;
};

struct FeatureTransferPayload
{
    int version = 1;
    std::string sourceDocument;
    Base::Placement sourceBodyWorldPlacement;
    std::vector<FeatureTransferObject> objects;
    std::vector<std::string> selectedObjects;
    std::vector<FeatureTransferOriginProperty> originProperties;
};

PartDesignExport std::string serializeFeatureTransfer(const FeatureTransferPayload& payload);
PartDesignExport bool deserializeFeatureTransfer(
    const std::string& data,
    FeatureTransferPayload& payload
);

/**
 * Collect the objects needed to transfer the selected objects from @p sourceBody.
 * The returned vector is ordered dependency-first. Origin datums and the source
 * Body itself are never included.
 */
PartDesignExport std::vector<App::DocumentObject*> collectFeatureTransferObjects(
    const std::vector<App::DocumentObject*>& selection,
    Body* sourceBody
);

PartDesignExport FeatureTransferPayload buildFeatureTransferPayload(
    const std::vector<App::DocumentObject*>& objects,
    const std::vector<App::DocumentObject*>& selection,
    Body* sourceBody
);

/**
 * Rebind imported objects, restore attachment/placement information and insert
 * them into @p targetBody. The caller owns the transaction and is responsible
 * for recomputing the document and rolling back on failure.
 */
PartDesignExport bool applyFeatureTransfer(
    App::Document* targetDocument,
    Body* targetBody,
    const FeatureTransferPayload& payload,
    const std::map<std::string, App::DocumentObject*>& importedByExportName,
    const std::vector<App::DocumentObject*>& importedObjects,
    std::string& errorMessage
);

/**
 * Move objects and their dependencies between two Bodies in the same document
 * while preserving their world placement.
 */
PartDesignExport bool moveFeatureObjectsToBody(
    const std::vector<App::DocumentObject*>& objects,
    Body* sourceBody,
    Body* targetBody,
    std::string& errorMessage
);

}  // namespace PartDesign
