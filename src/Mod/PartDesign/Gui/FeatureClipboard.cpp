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

#include "FeatureClipboard.h"

#include <algorithm>
#include <cstring>
#include <exception>
#include <istream>
#include <map>
#include <new>
#include <ostream>
#include <set>
#include <string>
#include <vector>

#include <QApplication>
#include <QByteArray>
#include <QClipboard>
#include <QMimeData>
#include <QString>

#include <App/Application.h>
#include <App/Datums.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/MergeDocuments.h>
#include <App/PropertyLinks.h>
#include <Base/Console.h>
#include <Base/Exception.h>
#include <Base/Stream.h>
#include <Gui/Selection/Selection.h>
#include <Mod/PartDesign/App/Body.h>
#include <Mod/PartDesign/App/Feature.h>
#include <Mod/PartDesign/App/FeatureTransfer.h>

namespace PartDesignGui
{

namespace
{

constexpr const char* PartDesignTransferDataMime = "application/x-freecad-partdesign-transfer";
constexpr const char* PartDesignTransferMetaMime = "application/x-freecad-partdesign-transfer+json";

bool getSourceSelection(
    const std::vector<App::DocumentObject*>& selection,
    PartDesign::Body*& sourceBody
)
{
    sourceBody = nullptr;
    if (selection.empty() || !selection.front()) {
        return false;
    }
    App::Document* doc = selection.front()->getDocument();
    if (!doc) {
        return false;
    }

    for (App::DocumentObject* obj : selection) {
        if (!obj || obj->getDocument() != doc || !PartDesign::Body::isAllowed(obj)) {
            return false;
        }
        if (auto* datum = dynamic_cast<App::DatumElement*>(obj)) {
            if (datum->isOriginFeature()) {
                return false;
            }
        }
        PartDesign::Body* body = PartDesign::Body::findBodyOf(obj);
        if (!body) {
            return false;
        }
        if (sourceBody && sourceBody != body) {
            return false;
        }
        sourceBody = body;
    }
    return sourceBody != nullptr;
}

QMimeData* buildMimeData(
    const std::vector<App::DocumentObject*>& selection,
    PartDesign::Body* sourceBody
)
{
    auto objects = PartDesign::collectFeatureTransferObjects(selection, sourceBody);
    if (objects.empty() || !sourceBody) {
        return nullptr;
    }

    auto payload = PartDesign::buildFeatureTransferPayload(objects, selection, sourceBody);
    std::string metadata;
    try {
        metadata = PartDesign::serializeFeatureTransfer(payload);
    }
    catch (const std::exception& e) {
        Base::Console().error("Copy PartDesign features failed: {}\n", e.what());
        return nullptr;
    }
    catch (...) {
        Base::Console().error("Copy PartDesign features failed.\n");
        return nullptr;
    }
    if (metadata.empty()) {
        return nullptr;
    }

    App::Document* doc = sourceBody->getDocument();
    if (!doc) {
        return nullptr;
    }

    unsigned int memsize = 1000;
    for (App::DocumentObject* obj : objects) {
        memsize += obj->getMemSize();
    }

    std::string buffer;
    try {
        buffer.reserve(memsize);
    }
    catch (const std::bad_alloc&) {
        return nullptr;
    }

    try {
        Base::StringOStreambuf streambuf(buffer);
        std::ostream stream(&streambuf);
        App::MergeDocuments mimeView(doc);
        doc->exportObjects(objects, stream);
    }
    catch (const Base::Exception& e) {
        Base::Console().error("Copy PartDesign features failed: {}\n", e.what());
        return nullptr;
    }
    catch (const std::exception& e) {
        Base::Console().error("Copy PartDesign features failed: {}\n", e.what());
        return nullptr;
    }
    catch (...) {
        Base::Console().error("Copy PartDesign features failed.\n");
        return nullptr;
    }

    auto* mimeData = new QMimeData();
    mimeData->setData(
        QString::fromLatin1(PartDesignTransferDataMime),
        QByteArray(buffer.data(), static_cast<int>(buffer.size()))
    );
    mimeData->setData(
        QString::fromLatin1(PartDesignTransferMetaMime),
        QByteArray(metadata.data(), static_cast<int>(metadata.size()))
    );
    return mimeData;
}

bool referencesObject(
    App::DocumentObject* owner,
    App::DocumentObject* candidate,
    PartDesign::Body* sourceBody
)
{
    if (!owner || !candidate) {
        return false;
    }
    std::vector<App::Property*> props;
    owner->getPropertyList(props);
    for (App::Property* prop : props) {
        if (!prop || !prop->getName()) {
            continue;
        }
        auto* linkBase = dynamic_cast<App::PropertyLinkBase*>(prop);
        if (!linkBase) {
            continue;
        }
        std::vector<App::DocumentObject*> links;
        linkBase->getLinks(links, true);
        if (std::find(links.begin(), links.end(), candidate) == links.end()) {
            continue;
        }

        const char* name = prop->getName();
        if (owner == sourceBody) {
            if (std::strcmp(name, "Group") == 0 || std::strcmp(name, "Tip") == 0
                || std::strcmp(name, "BaseFeature") == 0) {
                continue;
            }
        }
        if (std::strcmp(name, "BaseFeature") == 0
            && owner->isDerivedFrom<PartDesign::Feature>()) {
            continue;
        }
        if (std::strcmp(name, "_Body") == 0) {
            continue;
        }
        return true;
    }
    return false;
}

std::vector<App::DocumentObject*> computeRemovableObjects(
    const std::vector<App::DocumentObject*>& closure,
    PartDesign::Body* sourceBody
)
{
    App::Document* doc = sourceBody ? sourceBody->getDocument() : nullptr;
    if (!doc) {
        return {};
    }

    std::set<App::DocumentObject*> removeSet(closure.begin(), closure.end());
    bool changed = true;
    while (changed) {
        changed = false;
        for (auto it = removeSet.begin(); it != removeSet.end();) {
            App::DocumentObject* candidate = *it;
            bool keep = false;
            for (App::DocumentObject* other : doc->getObjects()) {
                if (!other || other == candidate || removeSet.count(other)) {
                    continue;
                }
                if (other->getDocument() != doc) {
                    continue;
                }
                if (referencesObject(other, candidate, sourceBody)) {
                    keep = true;
                    break;
                }
            }
            if (keep) {
                it = removeSet.erase(it);
                changed = true;
            }
            else {
                ++it;
            }
        }
    }

    std::vector<App::DocumentObject*> removable;
    removable.reserve(closure.size());
    for (App::DocumentObject* obj : closure) {
        if (removeSet.count(obj)) {
            removable.push_back(obj);
        }
    }
    return removable;
}

}  // namespace

FeatureClipboardHandler& FeatureClipboardHandler::instance()
{
    static FeatureClipboardHandler handler;
    return handler;
}

bool FeatureClipboardHandler::canHandleSelection(
    const std::vector<App::DocumentObject*>& selection
) const
{
    PartDesign::Body* sourceBody = nullptr;
    return getSourceSelection(selection, sourceBody);
}

QMimeData* FeatureClipboardHandler::copy(
    const std::vector<App::DocumentObject*>& selection
) const
{
    PartDesign::Body* sourceBody = nullptr;
    if (!getSourceSelection(selection, sourceBody)) {
        return nullptr;
    }
    return buildMimeData(selection, sourceBody);
}

bool FeatureClipboardHandler::cut(
    const std::vector<App::DocumentObject*>& selection
) const
{
    PartDesign::Body* sourceBody = nullptr;
    if (!getSourceSelection(selection, sourceBody)) {
        return false;
    }

    QMimeData* rawMimeData = buildMimeData(selection, sourceBody);
    if (!rawMimeData) {
        return false;
    }

    const auto closure = PartDesign::collectFeatureTransferObjects(selection, sourceBody);
    const std::set<App::DocumentObject*> selectedSet(selection.begin(), selection.end());
    const auto removable = computeRemovableObjects(closure, sourceBody);
    const std::set<App::DocumentObject*> removableSet(removable.begin(), removable.end());

    const bool allSelectedRemovable = std::all_of(
        selectedSet.begin(),
        selectedSet.end(),
        [&removableSet](App::DocumentObject* obj) { return removableSet.count(obj) > 0; }
    );
    if (!allSelectedRemovable) {
        delete rawMimeData;
        Base::Console().warning(
            "Cannot cut the selected PartDesign feature(s): another object still depends on them.\n"
        );
        return true;
    }

    QClipboard* clipboard = QApplication::clipboard();
    clipboard->setMimeData(rawMimeData);

    App::Document* doc = sourceBody->getDocument();
    if (!doc) {
        return true;
    }

    doc->openTransaction("Cut PartDesign features");
    try {
        for (auto it = closure.rbegin(); it != closure.rend(); ++it) {
            App::DocumentObject* obj = *it;
            if (!removableSet.count(obj)) {
                continue;
            }
            if (sourceBody->hasObject(obj)) {
                sourceBody->removeObject(obj);
            }
        }
        for (auto it = closure.rbegin(); it != closure.rend(); ++it) {
            App::DocumentObject* obj = *it;
            if (!removableSet.count(obj)) {
                continue;
            }
            if (obj->isAttachedToDocument()) {
                doc->removeObject(obj);
            }
        }
        doc->recompute();
        doc->commitTransaction();
    }
    catch (const Base::Exception& e) {
        doc->abortTransaction();
        Base::Console().error("Cut PartDesign features failed: {}\n", e.what());
    }
    catch (...) {
        doc->abortTransaction();
        Base::Console().error("Cut PartDesign features failed.\n");
    }
    return true;
}

bool FeatureClipboardHandler::canPaste(const QMimeData* mimeData) const
{
    if (!mimeData) {
        return false;
    }
    return mimeData->hasFormat(QString::fromLatin1(PartDesignTransferDataMime))
        && mimeData->hasFormat(QString::fromLatin1(PartDesignTransferMetaMime));
}

bool FeatureClipboardHandler::paste(const QMimeData* mimeData) const
{
    if (!canPaste(mimeData)) {
        return false;
    }

    const QByteArray metadataBytes = mimeData->data(QString::fromLatin1(PartDesignTransferMetaMime));
    const std::string metadata(metadataBytes.constData(), static_cast<std::size_t>(metadataBytes.size()));
    PartDesign::FeatureTransferPayload payload;
    if (!PartDesign::deserializeFeatureTransfer(metadata, payload)) {
        Base::Console().warning("Cannot paste PartDesign features: invalid clipboard metadata.\n");
        return true;
    }

    std::set<App::DocumentObject*> selectedBodies;
    for (const auto& selection : Gui::Selection().getCompleteSelection(
             Gui::ResolveMode::NoResolve
         )) {
        App::DocumentObject* obj = selection.pObject;
        if (!obj || !obj->isAttachedToDocument()) {
            continue;
        }
        if (selection.SubName && selection.SubName[0] != '\0') {
            continue;
        }
        if (obj->isDerivedFrom(PartDesign::Body::getClassTypeId())) {
            selectedBodies.insert(obj);
        }
    }
    auto* targetBody = selectedBodies.size() == 1
        ? dynamic_cast<PartDesign::Body*>(*selectedBodies.begin())
        : nullptr;
    if (!targetBody) {
        Base::Console().warning(
            "Select exactly one target Body to paste PartDesign features.\n"
        );
        return true;
    }

    App::Document* targetDoc = targetBody->getDocument();
    if (!targetDoc) {
        Base::Console().warning("The selected target Body has no document.\n");
        return true;
    }

    const QByteArray dataBytes = mimeData->data(QString::fromLatin1(PartDesignTransferDataMime));
    const std::string buffer(dataBytes.constData(), static_cast<std::size_t>(dataBytes.size()));
    if (buffer.empty()) {
        Base::Console().warning("Cannot paste PartDesign features: clipboard data is empty.\n");
        return true;
    }

    targetDoc->openTransaction("Paste PartDesign features");
    bool transactionOpen = true;
    try {
        Base::StringIStreambuf streambuf(buffer);
        std::istream input(nullptr);
        input.rdbuf(&streambuf);

        App::MergeDocuments mimeView(targetDoc);
        // Unresolved origin/solid support links are expected and are handled
        // explicitly by applyFeatureTransfer().
        mimeView.setVerbose(false);
        std::vector<App::DocumentObject*> imported = mimeView.importObjects(input);
        if (imported.empty()) {
            throw Base::RuntimeError("No objects were imported from the clipboard");
        }

        const auto& nameMap = mimeView.getNameMap();
        std::map<std::string, App::DocumentObject*> importedByExportName;
        for (const auto& info : payload.objects) {
            auto it = nameMap.find(info.exportName);
            if (it == nameMap.end()) {
                continue;
            }
            if (App::DocumentObject* obj = targetDoc->getObject(it->second.c_str())) {
                importedByExportName[info.exportName] = obj;
            }
        }

        std::string error;
        if (!PartDesign::applyFeatureTransfer(
                targetDoc,
                targetBody,
                payload,
                importedByExportName,
                imported,
                error
            )) {
            throw Base::RuntimeError(error.empty() ? "Paste failed" : error.c_str());
        }

        targetDoc->recompute();

        std::string failedObjects;
        for (App::DocumentObject* obj : imported) {
            if (!obj || !obj->isError()) {
                continue;
            }
            if (!failedObjects.empty()) {
                failedObjects += ", ";
            }
            failedObjects += obj->getNameInDocument() ? obj->getNameInDocument() : "<unnamed>";
        }
        if (!failedObjects.empty()) {
            throw Base::RuntimeError(
                std::string("Recompute failed for pasted object(s): ") + failedObjects
            );
        }

        targetDoc->commitTransaction();
        transactionOpen = false;
    }
    catch (const Base::Exception& e) {
        if (transactionOpen) {
            targetDoc->abortTransaction();
        }
        Base::Console().error("Paste PartDesign features failed: {}\n", e.what());
        return true;
    }
    catch (const std::exception& e) {
        if (transactionOpen) {
            targetDoc->abortTransaction();
        }
        Base::Console().error("Paste PartDesign features failed: {}\n", e.what());
        return true;
    }
    catch (...) {
        if (transactionOpen) {
            targetDoc->abortTransaction();
        }
        Base::Console().error("Paste PartDesign features failed.\n");
        return true;
    }

    return true;
}

}  // namespace PartDesignGui
