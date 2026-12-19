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

#include "FeatureTransfer.h"

#include <algorithm>
#include <cstring>
#include <exception>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "nlohmann/json.hpp"

#include <App/Datums.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/GeoFeature.h>
#include <App/Origin.h>
#include <App/PropertyGeo.h>
#include <App/PropertyLinks.h>
#include <Base/Console.h>
#include <Base/Exception.h>
#include <Mod/Part/App/AttachExtension.h>
#include <Mod/Part/App/DatumFeature.h>
#include <Mod/Part/App/Part2DObject.h>
#include <Mod/Part/App/PartFeature.h>

#include "Body.h"
#include "Feature.h"
#include "FeaturePrimitive.h"
#include "ShapeBinder.h"

using namespace PartDesign;

namespace
{

using json = nlohmann::json;

bool isOriginDatum(const App::DocumentObject* obj)
{
    if (!obj) {
        return false;
    }
    const auto* datum = dynamic_cast<const App::DatumElement*>(obj);
    return datum && datum->isOriginFeature();
}

bool isSolidGeometrySupport(const App::DocumentObject* obj)
{
    if (!obj) {
        return false;
    }
    if (Body::isSolidFeature(obj)) {
        return true;
    }
    if (obj->isDerivedFrom<Part::Datum>() || obj->isDerivedFrom<App::DatumElement>()
        || obj->isDerivedFrom<Part::Part2DObject>() || obj->isDerivedFrom<PartDesign::ShapeBinder>()
        || obj->isDerivedFrom<PartDesign::SubShapeBinder>()) {
        return false;
    }
    if (obj->isDerivedFrom<Part::Feature>()) {
        return true;
    }
    return false;
}

bool shouldBakeAttachmentForMove(
    App::DocumentObject* obj,
    const std::set<App::DocumentObject*>& movedSet
)
{
    if (!obj || !obj->hasExtension(Part::AttachExtension::getExtensionClassTypeId())) {
        return false;
    }
    auto* attach = obj->getExtensionByType<Part::AttachExtension>();
    if (!attach || attach->MapMode.getValue() == static_cast<long>(Attacher::mmDeactivated)) {
        return false;
    }
    const auto supports = attach->AttachmentSupport.getSubListValues();
    for (const auto& supportEntry : supports) {
        App::DocumentObject* support = supportEntry.first;
        if (!support || isOriginDatum(support)) {
            continue;
        }
        if (isSolidGeometrySupport(support) || !movedSet.count(support)) {
            return true;
        }
    }
    return false;
}

App::PropertyPlacement* getPlacementProperty(App::DocumentObject* obj)
{
    if (!obj) {
        return nullptr;
    }
    return freecad_cast<App::PropertyPlacement*>(obj->getPropertyByName("Placement"));
}

Base::Placement getLocalPlacement(App::DocumentObject* obj)
{
    if (auto* prop = getPlacementProperty(obj)) {
        return prop->getValue();
    }
    return Base::Placement();
}

void setLocalPlacement(App::DocumentObject* obj, const Base::Placement& placement)
{
    if (auto* prop = getPlacementProperty(obj)) {
        prop->setValue(placement);
    }
}

bool placementsNear(const Base::Placement& a, const Base::Placement& b, double tolerance = 1e-5)
{
    return a.getPosition().IsEqual(b.getPosition(), tolerance)
        && a.getRotation().isSame(b.getRotation(), tolerance);
}

bool isDerivedFeaturePlacement(const App::DocumentObject* obj)
{
    return obj && obj->isDerivedFrom<PartDesign::Feature>()
        && !obj->isDerivedFrom<PartDesign::FeaturePrimitive>();
}

void setPlacementIfNeeded(App::DocumentObject* obj, const Base::Placement& placement)
{
    if (!obj || isDerivedFeaturePlacement(obj)) {
        return;
    }
    setLocalPlacement(obj, placement);
}

void clearAttachmentSupport(Part::AttachExtension* attach)
{
    if (!attach) {
        return;
    }
    attach->AttachmentSupport.setValue(
        static_cast<App::DocumentObject*>(nullptr),
        std::vector<std::string>()
    );
}

void bakeAttachment(
    App::DocumentObject* obj,
    Part::AttachExtension* attach,
    const Base::Placement& desiredLocal
)
{
    if (attach) {
        attach->MapMode.setValue(static_cast<long>(Attacher::mmDeactivated));
        clearAttachmentSupport(attach);
        attach->AttachmentOffset.setValue(Base::Placement());
    }
    setLocalPlacement(obj, desiredLocal);
}

bool applyAttachmentPlacement(
    App::DocumentObject* obj,
    Part::AttachExtension* attach,
    const Base::Placement& desiredLocal
)
{
    if (!obj || !attach) {
        return false;
    }
    try {
        attach->AttachmentOffset.setValue(Base::Placement());
        if (!attach->positionBySupport()) {
            return false;
        }
        auto* placementProp = getPlacementProperty(obj);
        if (!placementProp) {
            return false;
        }
        Base::Placement frame = placementProp->getValue();
        if (attach->MapMode.getValue() == static_cast<long>(Attacher::mmTranslate)) {
            // Translate mode keeps the current Placement rotation and adds the offset
            // position to the support point, without applying the offset rotation.
            Base::Placement offset;
            offset.setPosition(desiredLocal.getPosition() - frame.getPosition());
            setLocalPlacement(obj, desiredLocal);
            attach->AttachmentOffset.setValue(offset);
            if (!attach->positionBySupport()) {
                return false;
            }
            return placementsNear(placementProp->getValue(), desiredLocal);
        }
        Base::Placement offset = frame.inverse() * desiredLocal;
        attach->AttachmentOffset.setValue(offset);
        attach->positionBySupport();
        return placementsNear(placementProp->getValue(), desiredLocal);
    }
    catch (const Base::Exception&) {
        return false;
    }
    catch (...) {
        return false;
    }
}

Base::Placement getObjectWorldPlacement(const App::DocumentObject* obj)
{
    if (!obj) {
        return Base::Placement();
    }
    return App::GeoFeature::getGlobalPlacement(obj);
}

std::string exportNameOf(const App::DocumentObject* obj)
{
    return obj ? obj->getExportName(true) : std::string();
}

void recordOriginProperty(
    App::DocumentObject* owner,
    App::Property* prop,
    std::vector<FeatureTransferOriginProperty>& result
)
{
    if (!owner || !prop || !prop->getName()) {
        return;
    }

    const std::string propName = prop->getName();
    FeatureTransferOriginProperty originProp;
    originProp.objectName = exportNameOf(owner);
    originProp.propertyName = propName;

    auto addEntry = [&originProp](
                        int index,
                        App::DocumentObject* dep,
                        const std::vector<std::string>& subValues
                    ) {
        if (!isOriginDatum(dep)) {
            return false;
        }
        const auto* datum = dynamic_cast<App::DatumElement*>(dep);
        if (!datum) {
            return false;
        }
        FeatureTransferOriginEntry entry;
        entry.index = index;
        entry.role = datum->Role.getValue();
        entry.datumType = dep->getTypeId().getName();
        entry.baseDirection = datum->getBaseDirection();
        entry.datumPlacement = datum->Placement.getValue();
        entry.subValues = subValues;
        originProp.entries.push_back(std::move(entry));
        return true;
    };

    if (auto* linkSubList = dynamic_cast<App::PropertyLinkSubList*>(prop)) {
        originProp.propertyKind = "LinkSubList";
        const auto values = linkSubList->getSubListValues();
        for (std::size_t i = 0; i < values.size(); ++i) {
            addEntry(static_cast<int>(i), values[i].first, values[i].second);
        }
    }
    else if (auto* linkList = dynamic_cast<App::PropertyLinkList*>(prop)) {
        originProp.propertyKind = "LinkList";
        const auto& values = linkList->getValues();
        for (std::size_t i = 0; i < values.size(); ++i) {
            addEntry(static_cast<int>(i), values[i], {});
        }
    }
    else if (auto* linkSub = dynamic_cast<App::PropertyLinkSub*>(prop)) {
        originProp.propertyKind = "LinkSub";
        addEntry(0, linkSub->getValue(), linkSub->getSubValues());
    }
    else if (auto* link = dynamic_cast<App::PropertyLink*>(prop)) {
        originProp.propertyKind = "Link";
        addEntry(0, link->getValue(), {});
    }
    else {
        return;
    }

    if (!originProp.entries.empty()) {
        result.push_back(std::move(originProp));
    }
}

void recordOriginProperties(
    App::DocumentObject* owner,
    std::vector<FeatureTransferOriginProperty>& result
)
{
    if (!owner) {
        return;
    }
    std::vector<App::Property*> props;
    owner->getPropertyList(props);
    for (App::Property* prop : props) {
        if (!prop || !prop->getName()) {
            continue;
        }
        recordOriginProperty(owner, prop, result);
    }
}

void collectDependencies(
    App::DocumentObject* obj,
    Body* sourceBody,
    std::set<App::DocumentObject*>& visited,
    std::vector<App::DocumentObject*>& ordered
)
{
    if (!obj || !sourceBody || visited.count(obj)) {
        return;
    }
    visited.insert(obj);

    std::vector<App::DocumentObject*> deps;
    std::vector<App::Property*> props;
    obj->getPropertyList(props);
    for (App::Property* prop : props) {
        if (!prop || !prop->getName()) {
            continue;
        }
        const char* propName = prop->getName();
        if (std::strcmp(propName, "_Body") == 0 || std::strcmp(propName, "BaseFeature") == 0
            || std::strcmp(propName, "_ObjectUUID") == 0) {
            continue;
        }
        auto* linkBase = dynamic_cast<App::PropertyLinkBase*>(prop);
        if (!linkBase) {
            continue;
        }

        const bool isAttachmentSupport = std::strcmp(propName, "AttachmentSupport") == 0
            && obj->hasExtension(Part::AttachExtension::getExtensionClassTypeId());

        std::vector<App::DocumentObject*> links;
        linkBase->getLinks(links, true);
        for (App::DocumentObject* dep : links) {
            if (!dep || dep == sourceBody || dep->getDocument() != obj->getDocument()) {
                continue;
            }
            if (dep->isDerivedFrom<Part::BodyBase>() || dep->isDerivedFrom<Body>()) {
                continue;
            }
            if (isOriginDatum(dep) || dep->isDerivedFrom<App::LocalCoordinateSystem>()) {
                continue;
            }
            if (isAttachmentSupport && isSolidGeometrySupport(dep)) {
                // A face/edge attachment must not pull the complete solid history of the
                // source body into the copied feature. The attachment is baked on paste.
                continue;
            }
            if (Body::findBodyOf(dep) != sourceBody) {
                continue;
            }
            deps.push_back(dep);
        }
    }

    std::set<App::DocumentObject*> seenDeps;
    for (App::DocumentObject* dep : deps) {
        if (seenDeps.insert(dep).second) {
            collectDependencies(dep, sourceBody, visited, ordered);
        }
    }
    ordered.push_back(obj);
}

std::size_t bodyGroupIndex(
    const App::DocumentObject* obj,
    const std::vector<App::DocumentObject*>& group
)
{
    auto it = std::find(group.begin(), group.end(), obj);
    if (it == group.end()) {
        return group.size();
    }
    return static_cast<std::size_t>(std::distance(group.begin(), it));
}

std::vector<App::DocumentObject*> sortByBodyGroup(
    const std::vector<App::DocumentObject*>& objects,
    Body* body
)
{
    std::vector<App::DocumentObject*> sorted = objects;
    if (!body) {
        return sorted;
    }
    const auto group = body->Group.getValues();
    std::stable_sort(
        sorted.begin(),
        sorted.end(),
        [&group](App::DocumentObject* a, App::DocumentObject* b) {
            return bodyGroupIndex(a, group) < bodyGroupIndex(b, group);
        }
    );
    return sorted;
}

std::vector<App::DocumentObject*> sortByDependencyOrder(
    const std::vector<App::DocumentObject*>& objects,
    Body* body
)
{
    const auto roots = sortByBodyGroup(objects, body);
    const std::set<App::DocumentObject*> objectSet(objects.begin(), objects.end());
    std::set<App::DocumentObject*> visited;
    std::vector<App::DocumentObject*> ordered;
    ordered.reserve(objects.size());

    std::function<void(App::DocumentObject*)> visit = [&](App::DocumentObject* obj) {
        if (!obj || !objectSet.count(obj) || !visited.insert(obj).second) {
            return;
        }
        std::vector<App::DocumentObject*> deps;
        std::vector<App::Property*> props;
        obj->getPropertyList(props);
        for (App::Property* prop : props) {
            if (!prop) {
                continue;
            }
            auto* linkBase = dynamic_cast<App::PropertyLinkBase*>(prop);
            if (!linkBase) {
                continue;
            }
            linkBase->getLinks(deps, true);
        }
        for (App::DocumentObject* dep : deps) {
            visit(dep);
        }
        ordered.push_back(obj);
    };

    for (App::DocumentObject* obj : roots) {
        visit(obj);
    }
    return ordered;
}

App::DocumentObject* resolveOriginTarget(
    Body* targetBody,
    const Base::Placement& targetWorld,
    const Base::Placement& sourceWorld,
    bool identityTransform,
    const FeatureTransferOriginEntry& entry,
    std::map<std::string, App::DocumentObject*>& cache,
    std::string& error
)
{
    if (!targetBody) {
        error = "No target Body";
        return nullptr;
    }
    if (identityTransform) {
        try {
            App::Origin* origin = targetBody->getOrigin();
            if (!origin) {
                error = "The target Body has no Origin";
                return nullptr;
            }
            App::DatumElement* datum = origin->getDatumElement(entry.role.c_str());
            if (!datum) {
                error = "Could not resolve origin reference '" + entry.role + "' in target Body";
                return nullptr;
            }
            return static_cast<App::DocumentObject*>(datum);
        }
        catch (const Base::Exception& e) {
            error = e.what();
            return nullptr;
        }
    }

    const std::string key = entry.role + "|" + entry.datumType;
    auto cached = cache.find(key);
    if (cached != cache.end()) {
        return cached->second;
    }

    const Base::Placement sourceToTarget = targetWorld.inverse() * sourceWorld;
    Base::Placement desired = sourceToTarget * entry.datumPlacement;

    std::string typeName = "PartDesign::Point";
    if (entry.datumType.find("Plane") != std::string::npos
        || entry.role.find("Plane") != std::string::npos) {
        typeName = "PartDesign::Plane";
    }
    else if (entry.datumType.find("Line") != std::string::npos
             || entry.role.find("Axis") != std::string::npos) {
        typeName = "PartDesign::Line";
    }

    if (typeName == "PartDesign::Line") {
        Base::Vector3d direction = desired.getRotation().multVec(entry.baseDirection);
        if (direction.Length() < 1e-12) {
            direction = Base::Vector3d(0, 0, 1);
        }
        desired = Base::Placement(
            desired.getPosition(),
            Base::Rotation(Base::Vector3d(0, 0, 1), direction)
        );
    }

    App::Document* doc = targetBody->getDocument();
    if (!doc) {
        error = "Target Body has no document";
        return nullptr;
    }
    const std::string proposedName = "Transformed_" + entry.role;
    const std::string uniqueName = doc->getUniqueObjectName(proposedName.c_str());
    App::DocumentObject* datum = nullptr;
    try {
        datum = doc->addObject(typeName.c_str(), uniqueName.c_str());
    }
    catch (const Base::Exception& e) {
        error = e.what();
        return nullptr;
    }
    catch (const std::exception& e) {
        error = e.what();
        return nullptr;
    }
    if (!datum) {
        error = "Could not create transformed origin datum for '" + entry.role + "'";
        return nullptr;
    }
    datum->Label.setValue((entry.role + " (transformed)").c_str());
    if (datum->hasExtension(Part::AttachExtension::getExtensionClassTypeId())) {
        if (auto* attach = datum->getExtensionByType<Part::AttachExtension>()) {
            attach->MapMode.setValue(static_cast<long>(Attacher::mmDeactivated));
        }
    }
    setLocalPlacement(datum, desired);
    datum->Visibility.setValue(false);
    targetBody->insertObject(datum, nullptr, false);
    cache[key] = datum;
    return datum;
}

void applyOriginProperties(
    Body* targetBody,
    const Base::Placement& targetWorld,
    const Base::Placement& sourceWorld,
    bool identityTransform,
    const FeatureTransferPayload& payload,
    const std::map<std::string, App::DocumentObject*>& resolved,
    std::string& error
)
{
    std::map<std::string, App::DocumentObject*> originCache;
    for (const auto& originProp : payload.originProperties) {
        auto ownerIt = resolved.find(originProp.objectName);
        if (ownerIt == resolved.end() || !ownerIt->second) {
            continue;
        }
        App::DocumentObject* owner = ownerIt->second;
        App::Property* prop = owner->getPropertyByName(originProp.propertyName.c_str());
        if (!prop) {
            continue;
        }

        auto resolveEntry = [&](const FeatureTransferOriginEntry& entry) {
            if (!error.empty()) {
                return static_cast<App::DocumentObject*>(nullptr);
            }
            return resolveOriginTarget(
                targetBody,
                targetWorld,
                sourceWorld,
                identityTransform,
                entry,
                originCache,
                error
            );
        };

        if (originProp.propertyKind == "Link") {
            if (auto* link = dynamic_cast<App::PropertyLink*>(prop)) {
                if (!originProp.entries.empty()) {
                    if (App::DocumentObject* target = resolveEntry(originProp.entries.front())) {
                        link->setValue(target);
                    }
                }
            }
        }
        else if (originProp.propertyKind == "LinkSub") {
            if (auto* linkSub = dynamic_cast<App::PropertyLinkSub*>(prop)) {
                if (!originProp.entries.empty()) {
                    const auto& entry = originProp.entries.front();
                    if (App::DocumentObject* target = resolveEntry(entry)) {
                        linkSub->setValue(target, entry.subValues);
                    }
                }
            }
        }
        else if (originProp.propertyKind == "LinkList") {
            if (auto* linkList = dynamic_cast<App::PropertyLinkList*>(prop)) {
                for (const auto& entry : originProp.entries) {
                    if (entry.index < 0) {
                        continue;
                    }
                    App::DocumentObject* target = resolveEntry(entry);
                    if (!target) {
                        continue;
                    }
                    if (entry.index >= linkList->getSize()) {
                        linkList->setSize(entry.index + 1);
                    }
                    linkList->set1Value(entry.index, target);
                }
            }
        }
        else if (originProp.propertyKind == "LinkSubList") {
            if (auto* linkSubList = dynamic_cast<App::PropertyLinkSubList*>(prop)) {
                auto values = linkSubList->getSubListValues();
                bool changed = false;
                for (const auto& entry : originProp.entries) {
                    if (entry.index < 0) {
                        continue;
                    }
                    App::DocumentObject* target = resolveEntry(entry);
                    if (!target) {
                        continue;
                    }
                    while (values.size() <= static_cast<std::size_t>(entry.index)) {
                        values.emplace_back(nullptr, std::vector<std::string>());
                    }
                    values[static_cast<std::size_t>(entry.index)].first = target;
                    values[static_cast<std::size_t>(entry.index)].second = entry.subValues;
                    changed = true;
                }
                if (changed) {
                    linkSubList->setSubListValues(values);
                }
            }
        }
        if (!error.empty()) {
            return;
        }
    }
}

void replaceOriginDatum(
    App::DocumentObject* owner,
    Part::AttachExtension* /*attach*/,
    std::function<App::DocumentObject*(App::DatumElement*)> resolver
)
{
    if (!owner || !resolver) {
        return;
    }
    std::vector<App::Property*> props;
    owner->getPropertyList(props);
    for (App::Property* prop : props) {
        if (!prop) {
            continue;
        }
        if (auto* linkSubList = dynamic_cast<App::PropertyLinkSubList*>(prop)) {
            auto values = linkSubList->getSubListValues();
            bool changed = false;
            for (auto& value : values) {
                auto* datum = dynamic_cast<App::DatumElement*>(value.first);
                if (isOriginDatum(value.first) && datum) {
                    if (App::DocumentObject* target = resolver(datum)) {
                        value.first = target;
                        changed = true;
                    }
                }
            }
            if (changed) {
                linkSubList->setSubListValues(values);
            }
        }
        else if (auto* linkList = dynamic_cast<App::PropertyLinkList*>(prop)) {
            auto values = linkList->getValues();
            bool changed = false;
            for (auto*& value : values) {
                auto* datum = dynamic_cast<App::DatumElement*>(value);
                if (isOriginDatum(value) && datum) {
                    if (App::DocumentObject* target = resolver(datum)) {
                        value = target;
                        changed = true;
                    }
                }
            }
            if (changed) {
                linkList->setValues(values);
            }
        }
        else if (auto* linkSub = dynamic_cast<App::PropertyLinkSub*>(prop)) {
            auto* datum = dynamic_cast<App::DatumElement*>(linkSub->getValue());
            if (isOriginDatum(linkSub->getValue()) && datum) {
                auto subValues = linkSub->getSubValues();
                if (App::DocumentObject* target = resolver(datum)) {
                    linkSub->setValue(target, subValues);
                }
            }
        }
        else if (auto* link = dynamic_cast<App::PropertyLink*>(prop)) {
            auto* datum = dynamic_cast<App::DatumElement*>(link->getValue());
            if (isOriginDatum(link->getValue()) && datum) {
                if (App::DocumentObject* target = resolver(datum)) {
                    link->setValue(target);
                }
            }
        }
    }
}

void applyAttachmentOrPlacement(
    App::DocumentObject* obj,
    const Base::Placement& desiredLocal,
    bool bakeAttachmentRequested
)
{
    if (!obj) {
        return;
    }
    if (obj->hasExtension(Part::AttachExtension::getExtensionClassTypeId())) {
        if (auto* attach = obj->getExtensionByType<Part::AttachExtension>()) {
            const bool active
                = attach->MapMode.getValue() != static_cast<long>(Attacher::mmDeactivated);
            if (active) {
                if (!bakeAttachmentRequested
                    && applyAttachmentPlacement(obj, attach, desiredLocal)) {
                    return;
                }
                bakeAttachment(obj, attach, desiredLocal);
                return;
            }
            setPlacementIfNeeded(obj, desiredLocal);
            return;
        }
    }
    setPlacementIfNeeded(obj, desiredLocal);
}

json placementToJson(const Base::Placement& placement)
{
    json result;
    result["x"] = placement.getPosition().x;
    result["y"] = placement.getPosition().y;
    result["z"] = placement.getPosition().z;
    double q[4];
    placement.getRotation().getValue(q[0], q[1], q[2], q[3]);
    json qJson = json::array();
    for (double value : q) {
        qJson.push_back(value);
    }
    result["q"] = std::move(qJson);
    return result;
}

Base::Placement placementFromJson(const json& value)
{
    if (!value.is_object()) {
        return Base::Placement();
    }
    auto getNumber = [](const json& object, const char* key, double fallback) {
        auto it = object.find(key);
        if (it != object.end() && it->is_number()) {
            return it->get<double>();
        }
        return fallback;
    };
    double q[4] = {0.0, 0.0, 0.0, 1.0};
    auto qIt = value.find("q");
    if (qIt != value.end() && qIt->is_array() && qIt->size() == 4) {
        int i = 0;
        for (const auto& v : *qIt) {
            if (v.is_number()) {
                q[i] = v.get<double>();
            }
            ++i;
        }
    }
    return Base::Placement(
        Base::Vector3d(
            getNumber(value, "x", 0.0),
            getNumber(value, "y", 0.0),
            getNumber(value, "z", 0.0)
        ),
        Base::Rotation(q[0], q[1], q[2], q[3])
    );
}

json vectorToJson(const Base::Vector3d& vector)
{
    json result = json::array();
    result.push_back(vector.x);
    result.push_back(vector.y);
    result.push_back(vector.z);
    return result;
}

Base::Vector3d vectorFromJson(const json& value, const Base::Vector3d& fallback)
{
    if (!value.is_array() || value.size() != 3) {
        return fallback;
    }
    Base::Vector3d result;
    int i = 0;
    for (const auto& v : value) {
        if (v.is_number()) {
            result[i] = v.get<double>();
        }
        ++i;
    }
    return result;
}

std::string getStringValue(const json& object, const char* key)
{
    auto it = object.find(key);
    if (it != object.end() && it->is_string()) {
        return it->get<std::string>();
    }
    return {};
}

bool getBoolValue(const json& object, const char* key, bool fallback)
{
    auto it = object.find(key);
    if (it != object.end() && it->is_boolean()) {
        return it->get<bool>();
    }
    return fallback;
}

int getIntValue(const json& object, const char* key, int fallback)
{
    auto it = object.find(key);
    if (it != object.end() && it->is_number()) {
        return static_cast<int>(it->get<double>());
    }
    return fallback;
}

long getLongValue(const json& object, const char* key, long fallback)
{
    auto it = object.find(key);
    if (it != object.end() && it->is_number()) {
        return static_cast<long>(it->get<double>());
    }
    return fallback;
}

}  // namespace

namespace PartDesign
{

std::string serializeFeatureTransfer(const FeatureTransferPayload& payload)
{
    json root;
    root["version"] = payload.version;
    root["sourceDocument"] = payload.sourceDocument;
    root["sourceBodyWorldPlacement"] = placementToJson(payload.sourceBodyWorldPlacement);

    json selected = json::array();
    for (const auto& name : payload.selectedObjects) {
        selected.push_back(name);
    }
    root["selectedObjects"] = std::move(selected);

    json objects = json::array();
    for (const auto& info : payload.objects) {
        json obj;
        obj["exportName"] = info.exportName;
        obj["typeName"] = info.typeName;
        obj["selected"] = info.selected;
        obj["solid"] = info.solid;
        obj["attached"] = info.attached;
        obj["bakeAttachment"] = info.bakeAttachment;
        obj["mapMode"] = info.mapMode;
        obj["placement"] = placementToJson(info.placement);
        obj["worldPlacement"] = placementToJson(info.worldPlacement);
        objects.push_back(std::move(obj));
    }
    root["objects"] = std::move(objects);

    json originProperties = json::array();
    for (const auto& originProp : payload.originProperties) {
        json prop;
        prop["objectName"] = originProp.objectName;
        prop["propertyName"] = originProp.propertyName;
        prop["propertyKind"] = originProp.propertyKind;
        json entries = json::array();
        for (const auto& entry : originProp.entries) {
            json entryJson;
            entryJson["index"] = entry.index;
            entryJson["role"] = entry.role;
            entryJson["datumType"] = entry.datumType;
            entryJson["baseDirection"] = vectorToJson(entry.baseDirection);
            entryJson["datumPlacement"] = placementToJson(entry.datumPlacement);
            json subs = json::array();
            for (const auto& sub : entry.subValues) {
                subs.push_back(sub);
            }
            entryJson["subValues"] = std::move(subs);
            entries.push_back(std::move(entryJson));
        }
        prop["entries"] = std::move(entries);
        originProperties.push_back(std::move(prop));
    }
    root["originProperties"] = std::move(originProperties);

    return root.dump();
}

bool deserializeFeatureTransfer(const std::string& data, FeatureTransferPayload& payload)
{
    try {
        json root = json::parse(data);
        if (!root.is_object()) {
            return false;
        }
        payload = FeatureTransferPayload();
        payload.version = getIntValue(root, "version", 1);
        payload.sourceDocument = getStringValue(root, "sourceDocument");
        auto sourcePlacement = root.find("sourceBodyWorldPlacement");
        if (sourcePlacement != root.end()) {
            payload.sourceBodyWorldPlacement = placementFromJson(*sourcePlacement);
        }

        auto selectedIt = root.find("selectedObjects");
        if (selectedIt != root.end() && selectedIt->is_array()) {
            for (const auto& value : *selectedIt) {
                if (value.is_string()) {
                    payload.selectedObjects.push_back(value.get<std::string>());
                }
            }
        }

        auto objectsIt = root.find("objects");
        if (objectsIt != root.end() && objectsIt->is_array()) {
            for (const auto& objValue : *objectsIt) {
                if (!objValue.is_object()) {
                    continue;
                }
                FeatureTransferObject info;
                info.exportName = getStringValue(objValue, "exportName");
                info.typeName = getStringValue(objValue, "typeName");
                info.selected = getBoolValue(objValue, "selected", false);
                info.solid = getBoolValue(objValue, "solid", false);
                info.attached = getBoolValue(objValue, "attached", false);
                info.bakeAttachment = getBoolValue(objValue, "bakeAttachment", false);
                info.mapMode = getLongValue(objValue, "mapMode", 0);
                auto placementIt = objValue.find("placement");
                if (placementIt != objValue.end()) {
                    info.placement = placementFromJson(*placementIt);
                }
                auto worldIt = objValue.find("worldPlacement");
                if (worldIt != objValue.end()) {
                    info.worldPlacement = placementFromJson(*worldIt);
                }
                payload.objects.push_back(std::move(info));
            }
        }

        auto originIt = root.find("originProperties");
        if (originIt != root.end() && originIt->is_array()) {
            for (const auto& propValue : *originIt) {
                if (!propValue.is_object()) {
                    continue;
                }
                FeatureTransferOriginProperty originProp;
                originProp.objectName = getStringValue(propValue, "objectName");
                originProp.propertyName = getStringValue(propValue, "propertyName");
                originProp.propertyKind = getStringValue(propValue, "propertyKind");
                auto entriesIt = propValue.find("entries");
                if (entriesIt != propValue.end() && entriesIt->is_array()) {
                    for (const auto& entryValue : *entriesIt) {
                        if (!entryValue.is_object()) {
                            continue;
                        }
                        FeatureTransferOriginEntry entry;
                        entry.index = getIntValue(entryValue, "index", 0);
                        entry.role = getStringValue(entryValue, "role");
                        entry.datumType = getStringValue(entryValue, "datumType");
                        entry.baseDirection = Base::Vector3d(0, 0, 1);
                        auto dirIt = entryValue.find("baseDirection");
                        if (dirIt != entryValue.end()) {
                            entry.baseDirection
                                = vectorFromJson(*dirIt, Base::Vector3d(0, 0, 1));
                        }
                        auto placementIt = entryValue.find("datumPlacement");
                        if (placementIt != entryValue.end()) {
                            entry.datumPlacement = placementFromJson(*placementIt);
                        }
                        auto subsIt = entryValue.find("subValues");
                        if (subsIt != entryValue.end() && subsIt->is_array()) {
                            for (const auto& subValue : *subsIt) {
                                if (subValue.is_string()) {
                                    entry.subValues.push_back(subValue.get<std::string>());
                                }
                            }
                        }
                        originProp.entries.push_back(std::move(entry));
                    }
                }
                payload.originProperties.push_back(std::move(originProp));
            }
        }
        return true;
    }
    catch (const std::exception&) {
        return false;
    }
}

std::vector<App::DocumentObject*> collectFeatureTransferObjects(
    const std::vector<App::DocumentObject*>& selection,
    Body* sourceBody
)
{
    if (!sourceBody || selection.empty()) {
        return {};
    }
    for (App::DocumentObject* obj : selection) {
        if (!obj || obj->getDocument() != sourceBody->getDocument()
            || Body::findBodyOf(obj) != sourceBody || isOriginDatum(obj)) {
            return {};
        }
    }

    const auto orderedSelection = sortByBodyGroup(selection, sourceBody);
    std::set<App::DocumentObject*> visited;
    std::vector<App::DocumentObject*> ordered;
    for (App::DocumentObject* obj : orderedSelection) {
        collectDependencies(obj, sourceBody, visited, ordered);
    }
    return ordered;
}

FeatureTransferPayload buildFeatureTransferPayload(
    const std::vector<App::DocumentObject*>& objects,
    const std::vector<App::DocumentObject*>& selection,
    Body* sourceBody
)
{
    FeatureTransferPayload payload;
    if (!sourceBody) {
        return payload;
    }
    payload.sourceDocument = sourceBody->getDocument()->getName();
    payload.sourceBodyWorldPlacement = getObjectWorldPlacement(sourceBody);

    std::set<App::DocumentObject*> objectSet(objects.begin(), objects.end());
    std::set<App::DocumentObject*> selectionSet(selection.begin(), selection.end());

    for (App::DocumentObject* obj : objects) {
        FeatureTransferObject info;
        info.exportName = exportNameOf(obj);
        info.typeName = obj->getTypeId().getName();
        info.selected = selectionSet.count(obj) > 0;
        info.solid = Body::isSolidFeature(obj);
        info.placement = getLocalPlacement(obj);
        info.worldPlacement = getObjectWorldPlacement(obj);

        if (obj->hasExtension(Part::AttachExtension::getExtensionClassTypeId())) {
            if (auto* attach = obj->getExtensionByType<Part::AttachExtension>()) {
                info.attached = true;
                info.mapMode = attach->MapMode.getValue();
                if (info.mapMode != static_cast<long>(Attacher::mmDeactivated)) {
                    const auto supports = attach->AttachmentSupport.getSubListValues();
                    for (const auto& supportEntry : supports) {
                        App::DocumentObject* support = supportEntry.first;
                        if (!support || isOriginDatum(support)) {
                            continue;
                        }
                        if (!objectSet.count(support) || isSolidGeometrySupport(support)) {
                            info.bakeAttachment = true;
                        }
                    }
                }
            }
        }
        payload.objects.push_back(std::move(info));
    }

    for (App::DocumentObject* obj : selection) {
        if (selectionSet.count(obj) > 0) {
            payload.selectedObjects.push_back(exportNameOf(obj));
        }
    }

    for (App::DocumentObject* obj : objects) {
        recordOriginProperties(obj, payload.originProperties);
    }
    return payload;
}

bool applyFeatureTransfer(
    App::Document* targetDocument,
    Body* targetBody,
    const FeatureTransferPayload& payload,
    const std::map<std::string, App::DocumentObject*>& importedByExportName,
    const std::vector<App::DocumentObject*>& importedObjects,
    std::string& errorMessage
)
{
    errorMessage.clear();
    if (!targetDocument || !targetBody || targetBody->getDocument() != targetDocument) {
        errorMessage = "No valid target Body";
        return false;
    }

    std::map<std::string, App::DocumentObject*> resolved;
    for (std::size_t i = 0; i < payload.objects.size(); ++i) {
        const auto& info = payload.objects[i];
        App::DocumentObject* obj = nullptr;
        auto mapIt = importedByExportName.find(info.exportName);
        if (mapIt != importedByExportName.end()) {
            obj = mapIt->second;
        }
        else if (i < importedObjects.size()) {
            obj = importedObjects[i];
        }
        if (!obj || !obj->isAttachedToDocument()) {
            errorMessage = "Could not resolve imported object '" + info.exportName + "'";
            return false;
        }
        resolved[info.exportName] = obj;
    }

    for (const auto& info : payload.objects) {
        App::DocumentObject* obj = resolved[info.exportName];
        if (obj->isDerivedFrom<PartDesign::Feature>()) {
            auto* feature = static_cast<PartDesign::Feature*>(obj);
            feature->BaseFeature.setValue(nullptr);
            feature->_Body.setValue(nullptr);
        }
    }

    const Base::Placement targetWorld = getObjectWorldPlacement(targetBody);
    const Base::Placement sourceWorld = payload.sourceBodyWorldPlacement;
    const Base::Placement sourceToTarget = targetWorld.inverse() * sourceWorld;
    const bool identityTransform = sourceToTarget.isIdentity(1e-7);

    applyOriginProperties(
        targetBody,
        targetWorld,
        sourceWorld,
        identityTransform,
        payload,
        resolved,
        errorMessage
    );
    if (!errorMessage.empty()) {
        return false;
    }

    for (const auto& info : payload.objects) {
        App::DocumentObject* obj = resolved[info.exportName];
        const Base::Placement desiredLocal = targetWorld.inverse() * info.worldPlacement;
        applyAttachmentOrPlacement(obj, desiredLocal, info.bakeAttachment);
    }

    App::DocumentObject* lastSolid = nullptr;
    for (const auto& info : payload.objects) {
        App::DocumentObject* obj = resolved[info.exportName];
        if (!Body::isAllowed(obj)) {
            errorMessage = std::string("Object '") + obj->getNameInDocument()
                + "' is not allowed in a PartDesign Body";
            return false;
        }
        targetBody->insertObject(obj, nullptr, false);
        if (Body::isSolidFeature(obj)) {
            lastSolid = obj;
        }
    }

    if (lastSolid) {
        targetBody->Tip.setValue(lastSolid);
    }

    for (const auto& info : payload.objects) {
        App::DocumentObject* obj = resolved[info.exportName];
        bool visible = false;
        if (lastSolid) {
            visible = (obj == lastSolid);
        }
        else {
            visible = info.selected && !info.solid;
        }
        obj->Visibility.setValue(visible);
    }

    if (lastSolid) {
        for (App::DocumentObject* obj : targetBody->Group.getValues()) {
            if (obj == lastSolid) {
                continue;
            }
            if (Body::isSolidFeature(obj) && obj->Visibility.getValue()) {
                obj->Visibility.setValue(false);
            }
        }
        lastSolid->Visibility.setValue(true);
    }

    for (const auto& info : payload.objects) {
        if (App::DocumentObject* obj = resolved[info.exportName]) {
            obj->enforceRecompute();
        }
    }
    targetBody->enforceRecompute();

    return true;
}

bool moveFeatureObjectsToBody(
    const std::vector<App::DocumentObject*>& inputObjects,
    Body* sourceBody,
    Body* targetBody,
    std::string& errorMessage
)
{
    errorMessage.clear();
    if (!targetBody || inputObjects.empty()) {
        errorMessage = "No objects to move or no target Body";
        return false;
    }

    App::Document* doc = targetBody->getDocument();
    if (!doc) {
        errorMessage = "Target Body has no document";
        return false;
    }
    if (sourceBody && sourceBody->getDocument() != doc) {
        errorMessage = "Source and target Bodies must belong to the same document";
        return false;
    }

    std::set<App::DocumentObject*> uniqueInputs;
    std::vector<App::DocumentObject*> uniqueObjects;
    for (App::DocumentObject* obj : inputObjects) {
        if (!obj || !obj->isAttachedToDocument() || obj->getDocument() != doc) {
            errorMessage = "All objects must belong to the same document as the target Body";
            return false;
        }
        if (!Body::isAllowed(obj)) {
            errorMessage = "Object is not allowed in a PartDesign Body";
            return false;
        }
        Body* ownerBody = PartDesign::Body::findBodyOf(obj);
        if (ownerBody != sourceBody) {
            errorMessage = "All objects must belong to the source Body";
            return false;
        }
        if (uniqueInputs.insert(obj).second) {
            uniqueObjects.push_back(obj);
        }
    }

    if (sourceBody == targetBody) {
        return true;
    }

    try {
        const auto objects = sortByDependencyOrder(uniqueObjects, sourceBody);
        const std::set<App::DocumentObject*> objectSet(objects.begin(), objects.end());
        std::vector<Base::Placement> desiredPlacements;
        desiredPlacements.reserve(objects.size());
        for (App::DocumentObject* obj : objects) {
            desiredPlacements.push_back(getObjectWorldPlacement(obj));
        }

        const Base::Placement targetWorld = getObjectWorldPlacement(targetBody);
        for (std::size_t i = 0; i < desiredPlacements.size(); ++i) {
            desiredPlacements[i] = targetWorld.inverse() * desiredPlacements[i];
        }

        const Base::Placement sourceWorld = sourceBody ? getObjectWorldPlacement(sourceBody)
                                                       : Base::Placement();
        const Base::Placement sourceToTarget = targetWorld.inverse() * sourceWorld;
        const bool identityTransform = sourceToTarget.isIdentity(1e-7);

        std::map<std::string, App::DocumentObject*> originCache;
        for (std::size_t i = 0; i < objects.size(); ++i) {
            App::DocumentObject* obj = objects[i];
            const bool bakeAttachment = shouldBakeAttachmentForMove(obj, objectSet);
            replaceOriginDatum(
                obj,
                nullptr,
                [&](App::DatumElement* sourceDatum) -> App::DocumentObject* {
                    FeatureTransferOriginEntry entry;
                    entry.role = sourceDatum->Role.getValue();
                    entry.datumType = sourceDatum->getTypeId().getName();
                    entry.baseDirection = sourceDatum->getBaseDirection();
                    entry.datumPlacement = sourceDatum->Placement.getValue();
                    return resolveOriginTarget(
                        targetBody,
                        targetWorld,
                        sourceWorld,
                        identityTransform,
                        entry,
                        originCache,
                        errorMessage
                    );
                }
            );
            if (!errorMessage.empty()) {
                return false;
            }
            applyAttachmentOrPlacement(obj, desiredPlacements[i], bakeAttachment);
        }

        for (auto it = objects.rbegin(); it != objects.rend(); ++it) {
            App::DocumentObject* obj = *it;
            if (sourceBody && sourceBody->hasObject(obj)) {
                sourceBody->removeObject(obj);
            }
        }

        bool movedSolid = false;
        for (App::DocumentObject* obj : objects) {
            targetBody->addObject(obj);
            if (Body::isSolidFeature(obj)) {
                movedSolid = true;
            }
        }

        if (movedSolid) {
            if (App::DocumentObject* newTip = targetBody->Tip.getValue()) {
                for (App::DocumentObject* obj : targetBody->Group.getValues()) {
                    if (obj != newTip && Body::isSolidFeature(obj) && obj->Visibility.getValue()) {
                        obj->Visibility.setValue(false);
                    }
                }
                newTip->Visibility.setValue(true);
            }
        }

        for (App::DocumentObject* obj : objects) {
            obj->enforceRecompute();
        }
        if (sourceBody) {
            sourceBody->enforceRecompute();
        }
        targetBody->enforceRecompute();
    }
    catch (const Base::Exception& e) {
        errorMessage = e.what();
        return false;
    }
    catch (const std::exception& e) {
        errorMessage = e.what();
        return false;
    }
    catch (...) {
        errorMessage = "Unexpected error while moving objects into the target Body";
        return false;
    }

    return true;
}

}  // namespace PartDesign
