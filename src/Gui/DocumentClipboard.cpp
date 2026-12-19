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

#include "DocumentClipboard.h"

#include <algorithm>
#include <set>
#include <string_view>

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonParseError>

#include <App/Application.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/GeoFeature.h>
#include <App/GeoFeatureGroupExtension.h>
#include <App/GroupExtension.h>
#include <App/Link.h>
#include <App/Part.h>
#include <App/PropertyGeo.h>
#include <App/PropertyLinks.h>
#include <Base/Console.h>
#include <Base/Exception.h>
#include <Base/Type.h>
#include <Base/Vector3D.h>

#include "ActiveObjectList.h"
#include "Application.h"
#include "Document.h"
#include "MDIView.h"
#include "View3DInventor.h"
#include "ViewProvider.h"

namespace Gui::DocumentClipboard
{

namespace
{

bool isDerived(const App::DocumentObject* obj, const char* typeName)
{
    if (!obj) {
        return false;
    }
    const Base::Type type = Base::Type::fromName(typeName);
    return !type.isBad() && obj->isDerivedFrom(type);
}

bool isPlainPart(const App::DocumentObject* obj)
{
    return obj && std::string_view(obj->getTypeId().getName()) == "App::Part";
}

bool isAssembly(const App::DocumentObject* obj)
{
    return isDerived(obj, "Assembly::AssemblyObject");
}

bool isSolidEntity(const App::DocumentObject* obj)
{
    if (!obj) {
        return false;
    }
    if (isDerived(obj, "PartDesign::Body")) {
        return true;
    }
    if (!isDerived(obj, "Part::Feature")) {
        return false;
    }
    // Bodies and PartDesign features are not standalone solid entities in a Part.
    if (isDerived(obj, "PartDesign::Feature")) {
        return false;
    }
    // Datum geometry does not represent a solid entity.
    if (isDerived(obj, "App::DatumElement") || isDerived(obj, "Part::Datum")) {
        return false;
    }
    return true;
}

Base::Placement currentPlacementOf(const App::DocumentObject* obj)
{
    if (!obj) {
        return {};
    }
    if (const auto* prop = obj->getPlacementProperty()) {
        return prop->getValue();
    }
    return {};
}

void setPlacement(App::DocumentObject* obj, const Base::Placement& placement)
{
    if (!obj) {
        return;
    }
    if (auto* prop = obj->getPlacementProperty()) {
        prop->setValue(placement);
    }
}

void makePlacementEditable(App::DocumentObject* obj)
{
    if (!obj) {
        return;
    }
    if (auto* prop = obj->getPlacementProperty(); prop && prop->isReadOnly()) {
        // A copied legacy definition may carry the persisted strict-mode lock of the
        // source definition. The new independent copy owns its placement.
        prop->setReadOnly(false);
    }
}

QString kindToText(ObjectKind kind)
{
    switch (kind) {
        case ObjectKind::Solid:
            return QStringLiteral("solid");
        case ObjectKind::Part:
            return QStringLiteral("part");
        case ObjectKind::Assembly:
            return QStringLiteral("assembly");
        case ObjectKind::Other:
        default:
            return QStringLiteral("other");
    }
}

ObjectKind kindFromText(const QString& text)
{
    if (text == QLatin1String("solid")) {
        return ObjectKind::Solid;
    }
    if (text == QLatin1String("part")) {
        return ObjectKind::Part;
    }
    if (text == QLatin1String("assembly")) {
        return ObjectKind::Assembly;
    }
    return ObjectKind::Other;
}

struct TargetContext
{
    App::DocumentObject* part = nullptr;
    App::DocumentObject* assembly = nullptr;
    App::DocumentObject* body = nullptr;
};

TargetContext getTargetContext(App::Document* doc)
{
    TargetContext ctx;
    if (!doc) {
        return ctx;
    }
    Gui::Document* guiDoc = Gui::Application::Instance->getDocument(doc);
    if (!guiDoc) {
        return ctx;
    }
    Gui::MDIView* view = guiDoc->getActiveView();
    if (!view || !view->isDerivedFrom(View3DInventor::getClassTypeId())) {
        const auto views = guiDoc->getMDIViewsOfType(View3DInventor::getClassTypeId());
        view = views.empty() ? nullptr : views.front();
    }
    if (!view) {
        return ctx;
    }

    auto getActive = [doc, view](const char* key) -> App::DocumentObject* {
        App::DocumentObject* obj = view->getActiveObject<App::DocumentObject*>(key);
        if (!obj || !obj->isAttachedToDocument() || obj->getDocument() != doc) {
            return nullptr;
        }
        return obj;
    };

    App::DocumentObject* part = getActive(PARTKEY);
    if (isPlainPart(part)) {
        ctx.part = part;
    }
    App::DocumentObject* assembly = getActive(ASSEMBLYKEY);
    if (isAssembly(assembly)) {
        ctx.assembly = assembly;
    }
    App::DocumentObject* body = getActive(PDBODYKEY);
    if (isDerived(body, "PartDesign::Body")) {
        ctx.body = body;
    }
    return ctx;
}

App::DocumentObject* findOwningPart(App::Document* doc, App::DocumentObject* obj)
{
    if (!doc || !obj) {
        return nullptr;
    }
    for (App::Part* part : doc->getObjectsOfType<App::Part>()) {
        if (isPlainPart(part) && part->hasObject(obj, true)) {
            return part;
        }
    }
    return nullptr;
}

bool isStructuralChild(const App::DocumentObject* obj)
{
    if (!obj) {
        return false;
    }
    if (isDerived(obj, "App::Origin") || isDerived(obj, "Assembly::JointGroup")
        || isDerived(obj, "Assembly::ViewGroup") || isDerived(obj, "App::DatumElement")
        || isDerived(obj, "App::LocalCoordinateSystem")) {
        return false;
    }
    return true;
}

App::DocumentObject* findLastLeafPart(App::DocumentObject* container)
{
    if (!container) {
        return nullptr;
    }
    auto* groupExt = container->getExtensionByType<App::GroupExtension>(true, true);
    if (!groupExt) {
        return nullptr;
    }
    const auto children = groupExt->Group.getValues();
    for (auto it = children.rbegin(); it != children.rend(); ++it) {
        App::DocumentObject* child = *it;
        if (!isStructuralChild(child)) {
            continue;
        }
        if (isPlainPart(child)) {
            return child;
        }
        if (isAssembly(child)) {
            if (App::DocumentObject* nested = findLastLeafPart(child)) {
                return nested;
            }
            continue;
        }
        if (auto* link = dynamic_cast<App::Link*>(child)) {
            if (!link->isLinkGroup()) {
                App::DocumentObject* linked = link->getLinkedObject(false);
                if (isPlainPart(linked)) {
                    return linked;
                }
            }
        }
    }
    return nullptr;
}

App::DocumentObject* resolveSolidTarget(App::Document* doc, const TargetContext& ctx)
{
    if (ctx.part) {
        return ctx.part;
    }
    if (ctx.body) {
        if (App::DocumentObject* owning = findOwningPart(doc, ctx.body)) {
            return owning;
        }
    }
    if (ctx.assembly) {
        return findLastLeafPart(ctx.assembly);
    }
    return nullptr;
}

std::vector<App::DocumentObject*> computeImportedRoots(
    App::Document* doc,
    const std::vector<App::DocumentObject*>& imported
)
{
    std::set<App::DocumentObject*> importedSet;
    for (auto* obj : imported) {
        if (obj) {
            importedSet.insert(obj);
        }
    }

    std::set<App::DocumentObject*> children;
    Gui::Document* guiDoc = Gui::Application::Instance->getDocument(doc);
    for (auto* obj : imported) {
        if (!obj) {
            continue;
        }
        if (auto* geoParent = App::GeoFeatureGroupExtension::getGroupOfObject(obj)) {
            if (importedSet.count(geoParent)) {
                children.insert(obj);
            }
        }
        if (auto* normalParent = App::GroupExtension::getGroupOfObject(obj)) {
            if (importedSet.count(normalParent)) {
                children.insert(obj);
            }
        }
        if (guiDoc) {
            if (Gui::ViewProvider* vp = guiDoc->getViewProvider(obj)) {
                for (auto* child : vp->claimChildren()) {
                    if (child && importedSet.count(child)) {
                        children.insert(child);
                    }
                }
            }
        }
    }

    std::vector<App::DocumentObject*> roots;
    roots.reserve(imported.size());
    for (auto* obj : imported) {
        if (obj && !children.count(obj)) {
            roots.push_back(obj);
        }
    }
    return roots;
}

bool addToContainer(App::DocumentObject* container, App::DocumentObject* child, std::string& message)
{
    if (!container || !child) {
        message = "Invalid paste target or object";
        return false;
    }
    auto* part = dynamic_cast<App::Part*>(container);
    if (!part) {
        message = std::string("Target '") + container->getFullName() + "' is not a Part container";
        return false;
    }
    if (!part->allowObject(child)) {
        message = std::string("Target '") + container->getFullName() + "' cannot contain '"
            + child->getFullName() + "' in the current strict assembly model";
        return false;
    }
    const auto added = part->addObject(child);
    if (added.empty()) {
        message = std::string("Failed to add '") + child->getFullName() + "' to '"
            + container->getFullName() + "'";
        return false;
    }
    return true;
}

}  // namespace

ObjectKind classifyObject(const App::DocumentObject* obj)
{
    if (!obj) {
        return ObjectKind::Other;
    }
    if (isPlainPart(obj)) {
        return ObjectKind::Part;
    }
    if (isAssembly(obj)) {
        return ObjectKind::Assembly;
    }
    if (isSolidEntity(obj)) {
        return ObjectKind::Solid;
    }
    return ObjectKind::Other;
}

Base::Placement worldPlacementOf(const App::DocumentObject* obj)
{
    if (!obj) {
        return {};
    }
    if (!obj->getPlacementProperty()) {
        return {};
    }
    return App::GeoFeature::getGlobalPlacement(obj);
}

PreparedCopy prepareCopySelection(const std::vector<App::DocumentObject*>& selection)
{
    PreparedCopy result;
    std::set<App::DocumentObject*> seen;
    for (App::DocumentObject* raw : selection) {
        if (!raw || !raw->isAttachedToDocument()) {
            continue;
        }

        App::DocumentObject* exportObj = raw;
        ObjectKind kind = classifyObject(raw);
        Base::Placement world = worldPlacementOf(raw);

        if (auto* link = dynamic_cast<App::Link*>(raw)) {
            if (!link->isLinkGroup()) {
                App::DocumentObject* linked = link->getLinkedObject(false);
                if (isPlainPart(linked)) {
                    exportObj = linked;
                    kind = ObjectKind::Part;
                    // Preserve the visible instance placement when the part is pasted as a copy.
                    // The instance world transform includes the link placement and the linked
                    // definition's own placement (the latter is identity in strict legacy models).
                    world = worldPlacementOf(raw) * currentPlacementOf(linked);
                }
            }
        }

        if (!exportObj || !seen.insert(exportObj).second) {
            continue;
        }

        result.exportObjects.push_back(exportObj);

        Entry entry;
        entry.kind = kind;
        entry.worldPlacement = world;
        entry.hasWorldPlacement = true;
        result.overrides.emplace(exportObj, entry);
    }
    return result;
}

std::vector<Entry> buildEntries(
    const std::vector<App::DocumentObject*>& objects,
    const std::map<App::DocumentObject*, Entry>& overrides
)
{
    std::vector<Entry> entries;
    entries.reserve(objects.size());
    for (App::DocumentObject* obj : objects) {
        if (!obj || !obj->isAttachedToDocument()) {
            continue;
        }
        Entry entry;
        auto it = overrides.find(obj);
        if (it != overrides.end()) {
            entry = it->second;
        }
        else {
            entry.kind = classifyObject(obj);
            if (obj->getPlacementProperty()) {
                entry.worldPlacement = worldPlacementOf(obj);
                entry.hasWorldPlacement = true;
            }
        }
        entry.exportName = obj->getExportName(true);
        entries.push_back(std::move(entry));
    }
    return entries;
}

QByteArray serializeMeta(const std::vector<Entry>& entries)
{
    QJsonArray objects;
    for (const Entry& entry : entries) {
        QJsonObject obj;
        obj.insert(QStringLiteral("exportName"), QString::fromStdString(entry.exportName));
        obj.insert(QStringLiteral("kind"), kindToText(entry.kind));
        if (entry.hasWorldPlacement) {
            const Base::Vector3d pos = entry.worldPlacement.getPosition();
            double q[4] = {0.0, 0.0, 0.0, 1.0};
            entry.worldPlacement.getRotation().getValue(q[0], q[1], q[2], q[3]);
            QJsonArray p;
            p.append(pos.x);
            p.append(pos.y);
            p.append(pos.z);
            QJsonArray rotation;
            rotation.append(q[0]);
            rotation.append(q[1]);
            rotation.append(q[2]);
            rotation.append(q[3]);
            QJsonObject world;
            world.insert(QStringLiteral("p"), p);
            world.insert(QStringLiteral("q"), rotation);
            obj.insert(QStringLiteral("world"), world);
        }
        objects.append(obj);
    }

    QJsonObject root;
    root.insert(QStringLiteral("version"), 1);
    root.insert(QStringLiteral("objects"), objects);
    return QJsonDocument(root).toJson(QJsonDocument::Compact);
}

bool parseMeta(const QByteArray& data, std::vector<Entry>& entries)
{
    entries.clear();
    if (data.isEmpty()) {
        return false;
    }
    QJsonParseError error {};
    const QJsonDocument doc = QJsonDocument::fromJson(data, &error);
    if (error.error != QJsonParseError::NoError || !doc.isObject()) {
        return false;
    }
    const QJsonObject root = doc.object();
    if (root.value(QStringLiteral("version")).toInt() != 1) {
        return false;
    }
    const QJsonArray objects = root.value(QStringLiteral("objects")).toArray();
    for (const auto& value : objects) {
        if (!value.isObject()) {
            continue;
        }
        const QJsonObject obj = value.toObject();
        Entry entry;
        entry.exportName = obj.value(QStringLiteral("exportName")).toString().toStdString();
        entry.kind = kindFromText(obj.value(QStringLiteral("kind")).toString());
        const QJsonObject world = obj.value(QStringLiteral("world")).toObject();
        const QJsonArray p = world.value(QStringLiteral("p")).toArray();
        const QJsonArray q = world.value(QStringLiteral("q")).toArray();
        if (p.size() == 3 && q.size() == 4) {
            const Base::Vector3d pos(p.at(0).toDouble(), p.at(1).toDouble(), p.at(2).toDouble());
            const Base::Rotation rot(
                q.at(0).toDouble(),
                q.at(1).toDouble(),
                q.at(2).toDouble(),
                q.at(3).toDouble()
            );
            entry.worldPlacement = Base::Placement(pos, rot);
            entry.hasWorldPlacement = true;
        }
        if (!entry.exportName.empty()) {
            entries.push_back(std::move(entry));
        }
    }
    return !entries.empty();
}

bool applyPaste(
    App::Document* targetDoc,
    const std::vector<App::DocumentObject*>& imported,
    const std::map<std::string, std::string>& nameMap,
    const std::vector<Entry>& entries,
    std::string& message
)
{
    message.clear();
    if (!targetDoc || imported.empty()) {
        return true;
    }

    std::map<std::string, Entry> entriesByExport;
    for (const Entry& entry : entries) {
        entriesByExport.emplace(entry.exportName, entry);
    }

    std::map<App::DocumentObject*, Entry> entryByObject;
    for (const auto& [exportName, entry] : entriesByExport) {
        auto it = nameMap.find(exportName);
        if (it == nameMap.end()) {
            continue;
        }
        if (App::DocumentObject* obj = targetDoc->getObject(it->second.c_str())) {
            entryByObject.emplace(obj, entry);
        }
    }

    // Definitions or source assemblies referenced by imported links are dependencies of the
    // copied hierarchy (for example an assembly containing legacy Link instances). They must
    // stay in place as linked definitions instead of being routed as additional copies.
    std::set<App::DocumentObject*> importedSet;
    for (App::DocumentObject* obj : imported) {
        if (obj) {
            importedSet.insert(obj);
        }
    }
    std::set<App::DocumentObject*> linkedDefinitions;
    for (App::DocumentObject* obj : imported) {
        if (!obj) {
            continue;
        }
        if (auto* link = dynamic_cast<App::Link*>(obj)) {
            App::DocumentObject* target = link->getLinkedObject(false);
            if (target && target != obj && importedSet.count(target)) {
                linkedDefinitions.insert(target);
            }
        }
        else if (isDerived(obj, "Assembly::AssemblyLink")) {
            if (auto* linkProp = obj->getPropertyByName<App::PropertyXLink>("LinkedObject")) {
                App::DocumentObject* target = linkProp->getValue();
                if (target && importedSet.count(target)) {
                    linkedDefinitions.insert(target);
                }
            }
        }
    }

    const auto roots = computeImportedRoots(targetDoc, imported);
    const TargetContext ctx = getTargetContext(targetDoc);

    std::vector<std::string> warnings;

    for (App::DocumentObject* root : roots) {
        if (!root || !root->isAttachedToDocument() || linkedDefinitions.count(root)) {
            continue;
        }
        Entry entry;
        auto entryIt = entryByObject.find(root);
        if (entryIt != entryByObject.end()) {
            entry = entryIt->second;
        }
        else {
            entry.kind = classifyObject(root);
            if (root->getPlacementProperty()) {
                entry.worldPlacement = worldPlacementOf(root);
                entry.hasWorldPlacement = true;
            }
        }

        const Base::Placement sourceWorld = entry.hasWorldPlacement
            ? entry.worldPlacement
            : currentPlacementOf(root);

        switch (entry.kind) {
            case ObjectKind::Solid: {
                App::DocumentObject* targetPart = resolveSolidTarget(targetDoc, ctx);
                if (targetPart) {
                    const Base::Placement targetWorld = worldPlacementOf(targetPart);
                    setPlacement(root, targetWorld.inverse() * sourceWorld);
                    if (!addToContainer(targetPart, root, message)) {
                        return false;
                    }
                }
                else {
                    setPlacement(root, sourceWorld);
                    warnings.emplace_back(
                        "No active Part was found; pasted solid entity at the document root."
                    );
                }
                break;
            }
            case ObjectKind::Part: {
                App::DocumentObject* targetAssembly = ctx.assembly;
                makePlacementEditable(root);
                if (targetAssembly) {
                    const Base::Placement targetWorld = worldPlacementOf(targetAssembly);
                    setPlacement(root, targetWorld.inverse() * sourceWorld);
                    if (!addToContainer(targetAssembly, root, message)) {
                        return false;
                    }
                }
                else {
                    setPlacement(root, sourceWorld);
                    warnings.emplace_back(
                        "No active Assembly was found; pasted independent Part at the document root."
                    );
                }
                break;
            }
            case ObjectKind::Assembly: {
                App::DocumentObject* targetAssembly = ctx.assembly;
                if (targetAssembly) {
                    // Add first so a copied assembly is no longer treated as a root (locked)
                    // assembly, then set its local placement relative to the target assembly.
                    if (!addToContainer(targetAssembly, root, message)) {
                        return false;
                    }
                    makePlacementEditable(root);
                    const Base::Placement targetWorld = worldPlacementOf(targetAssembly);
                    setPlacement(root, targetWorld.inverse() * sourceWorld);
                }
                else {
                    if (auto* placementProp = root->getPlacementProperty();
                        placementProp && !placementProp->isReadOnly()) {
                        setPlacement(root, sourceWorld);
                    }
                    warnings.emplace_back(
                        "No active Assembly was found; pasted assembly at the document root."
                    );
                }
                break;
            }
            case ObjectKind::Other:
            default:
                break;
        }
    }

    if (!warnings.empty()) {
        for (const std::string& warning : warnings) {
            Base::Console().warning("{}\n", warning);
        }
        message = warnings.front();
    }
    return true;
}

}  // namespace Gui::DocumentClipboard
