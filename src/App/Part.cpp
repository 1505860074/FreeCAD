// SPDX-License-Identifier: LGPL-2.1-or-later
// SPDX-FileCopyrightText: 2014 Jürgen Riegel
// SPDX-FileNotice: Part of the FreeCAD project.

/******************************************************************************
 *                                                                            *
 *   FreeCAD is free software: you can redistribute it and/or modify          *
 *   it under the terms of the GNU Lesser General Public License as           *
 *   published by the Free Software Foundation, either version 2.1            *
 *   of the License, or (at your option) any later version.                   *
 *                                                                            *
 *   FreeCAD is distributed in the hope that it will be useful,               *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty              *
 *   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                  *
 *   See the GNU Lesser General Public License for more details.              *
 *                                                                            *
 *   You should have received a copy of the GNU Lesser General Public         *
 *   License along with FreeCAD. If not, see https://www.gnu.org/licenses     *
 *                                                                            *
 ******************************************************************************/



#include <string_view>

#include <App/Application.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/DocumentObjectGroup.h>
#include <App/GeoFeatureGroupExtension.h>
#include <App/Link.h>
#include <Base/Console.h>
#include <Base/Parameter.h>
#include <Base/Tools.h>

#include "Part.h"
#include "PartPy.h"


using namespace App;


PROPERTY_SOURCE_WITH_EXTENSIONS(App::Part, App::GeoFeature)


//===========================================================================
// Part
//===========================================================================


Part::Part()
{
    ADD_PROPERTY(Type, (""));
    ADD_PROPERTY_TYPE(Material, (nullptr), 0, App::Prop_None, "The Material for this Part");
    ADD_PROPERTY_TYPE(Meta, (), 0, App::Prop_None, "Map with additional meta information");

    // create the uuid for the document
    Base::Uuid id;
    ADD_PROPERTY_TYPE(Id, (""), 0, App::Prop_None, "ID (Part-Number) of the Item");
    ADD_PROPERTY_TYPE(Uid, (id), 0, App::Prop_None, "UUID of the Item");

    // license stuff (leave them empty to avoid confusion with imported 3rd party STEP/IGES files)
    ADD_PROPERTY_TYPE(License, (""), 0, App::Prop_None, "License string of the Item");
    ADD_PROPERTY_TYPE(LicenseURL, (""), 0, App::Prop_None, "URL to the license text/contract");
    // color and appearance
    ADD_PROPERTY(Color, (1.0, 1.0, 1.0, 0.0));  // set transparent -> not used

    GroupExtension::initExtension(this);

    // In strict mode independent plain parts keep an editable placement (copy-based
    // assemblies and standalone parts). A root-level part still referenced by an
    // App::Link is locked to the legacy fixed identity origin by refreshStrictPlacementState().
}

Part::~Part() = default;

bool Part::isStrictAssemblyMode()
{
    auto hGrp = App::GetApplication().GetParameterGroupByPath(
        "User parameter:BaseApp/Preferences/Mod/Part"
    );
    return hGrp->GetBool("StrictAssembly", true);
}

bool Part::isStrictPartDefinition() const
{
    if (!isStrictAssemblyMode()) {
        return false;
    }
    // Only the plain App::Part is a part container. AssemblyObject and AssemblyLink are
    // independent container/instance types and keep their own placement rules.
    return std::string_view(getTypeId().getName()) == "App::Part";
}

bool Part::isReferencedByLink() const
{
    for (auto* inObj : getInList()) {
        if (!inObj) {
            continue;
        }
        auto* link = dynamic_cast<App::Link*>(inObj);
        if (link && link->getDocument() && link->getDocument()->containsObject(link)
            && link->getLinkedObject(false) == this) {
            return true;
        }
    }
    return false;
}

bool Part::isInsideAssembly() const
{
    App::DocumentObject* group = GeoFeatureGroupExtension::getGroupOfObject(this);
    if (!group) {
        return false;
    }
    const Base::Type assemblyType = Base::Type::fromName("Assembly::AssemblyObject");
    return !assemblyType.isBad() && group->isDerivedFrom(assemblyType);
}

bool Part::shouldLockStrictPlacement() const
{
    if (!isStrictPartDefinition()) {
        return false;
    }
    // Parts placed inside an assembly are editable local copies (or legacy containers).
    // Root-level independent parts are editable; only legacy root definitions still
    // referenced by an App::Link keep the fixed identity origin.
    if (isInsideAssembly()) {
        return false;
    }
    return isReferencedByLink();
}

void Part::refreshStrictPlacementState(bool resetPlacement)
{
    if (!isStrictPartDefinition()) {
        return;
    }

    const bool lock = shouldLockStrictPlacement();
    if (lock) {
        if (!Placement.isReadOnly()) {
            Placement.setReadOnly(true);
        }
        strictDefinitionPlacementLocked = true;
        if (!Placement.getValue().isIdentity(1e-12)) {
            const bool importing = getDocument()
                && getDocument()->testStatus(Document::Importing);
            if (resetPlacement && !importing) {
                Base::Console().warning(
                    "Strict assembly mode: linked part definition '{}' has a fixed identity "
                    "origin; resetting Placement.\n",
                    getFullName()
                );
                Placement.setValue(Base::Placement());
            }
        }
    }
    else {
        // Only clear the lock strict mode put on the shared definition; never clear a lock
        // that came from a grounded joint or another user action.
        if (strictDefinitionPlacementLocked && Placement.isReadOnly()) {
            Placement.setReadOnly(false);
        }
        strictDefinitionPlacementLocked = false;
    }
}

void Part::refreshStrictPlacementStates(App::Document* doc, bool resetPlacement)
{
    if (!doc) {
        return;
    }
    for (App::Part* part : doc->getObjectsOfType<App::Part>()) {
        if (part) {
            part->refreshStrictPlacementState(resetPlacement);
        }
    }
}

bool Part::allowObject(DocumentObject* obj)
{
    if (!obj) {
        return false;
    }
    if (!isStrictPartDefinition()) {
        return OriginGroupExtension::allowObject(obj);
    }

    auto isDerivedFromType = [obj](std::string_view typeName) {
        Base::Type type = Base::Type::fromName(typeName);
        return !type.isBad() && obj->isDerivedFrom(type);
    };

    // A part definition may not contain nested parts, assemblies, groups or links.
    if (obj->isDerivedFrom<App::Part>() || obj->isDerivedFrom<App::DocumentObjectGroup>()
        || obj->isDerivedFrom<App::Link>() || isDerivedFromType("App::DatumElement")
        || isDerivedFromType("Part::Datum")) {
        return false;
    }

    // Only solid entities are allowed: a plain Part::Feature (including imported STEP
    // shapes) or a PartDesign::Body.  PartDesign features belong inside a Body.
    if (isDerivedFromType("PartDesign::Body")) {
        return true;
    }
    if (isDerivedFromType("PartDesign::Feature")) {
        return false;
    }
    return isDerivedFromType("Part::Feature");
}

bool Part::validateStrictGroup(bool reportOnly)
{
    if (!isStrictPartDefinition()) {
        return true;
    }

    auto* groupProp = dynamic_cast<App::PropertyLinkList*>(getPropertyByName("Group"));
    if (!groupProp) {
        return true;
    }

    const auto values = groupProp->getValues();
    std::vector<DocumentObject*> kept;
    kept.reserve(values.size());
    std::vector<DocumentObject*> invalid;
    for (auto* obj : values) {
        if (obj && allowObject(obj)) {
            kept.push_back(obj);
        }
        else {
            invalid.push_back(obj);
        }
    }

    if (invalid.empty()) {
        return true;
    }

    for (auto* obj : invalid) {
        if (obj) {
            Base::Console().error(
                "Strict assembly mode: part definition '{}' cannot contain '{}' ({}). "
                "Part definitions may only contain solid entities. "
                "Run the old-model conversion tool to disassemble and rebuild this model.\n",
                getFullName(),
                obj->getFullName(),
                obj->getTypeId().getName()
            );
        }
    }

    if (reportOnly) {
        setStatus(ObjectStatus::Error, true);
        return false;
    }

    {
        Base::ObjectStatusLocker<Property::Status, Property> guard(Property::User3, groupProp);
        groupProp->setValues(kept);
    }
    throw Base::RuntimeError(
        "Strict assembly mode: invalid object in part definition '" + getFullName() + "'"
    );
}

void Part::onChanged(const App::Property* prop)
{
    if (isStrictPartDefinition()) {
        const bool restoring = isRestoring() || !getDocument()
            || getDocument()->testStatus(Document::Restoring)
            || getDocument()->testStatus(Document::Importing);
        if (prop == &Placement) {
            if (shouldLockStrictPlacement()) {
                if (!Placement.isReadOnly()) {
                    Placement.setReadOnly(true);
                }
                strictDefinitionPlacementLocked = true;
                if (!restoring && !Placement.getValue().isIdentity(1e-12)) {
                    Base::Console().warning(
                        "Strict assembly mode: linked part definition '{}' has a fixed identity "
                        "origin; ignoring Placement change.\n",
                        getFullName()
                    );
                    Placement.setValue(Base::Placement());
                }
            }
            else {
                if (strictDefinitionPlacementLocked && Placement.isReadOnly()) {
                    Placement.setReadOnly(false);
                }
                strictDefinitionPlacementLocked = false;
            }
        }
        else if (prop == &Group && !restoring) {
            validateStrictGroup(false);
        }
    }
    GeoFeature::onChanged(prop);
}

void Part::onDocumentRestored()
{
    GeoFeature::onDocumentRestored();
    if (isStrictPartDefinition()) {
        // Older strict builds persisted an automatic ReadOnly status on the Placement of
        // every plain part. Independent root parts are editable in the copy-based model,
        // so drop that stale lock unless a legacy Link still shares this definition.
        if (!isInsideAssembly() && !isReferencedByLink()) {
            if (Placement.isReadOnly()) {
                Placement.setReadOnly(false);
            }
            strictDefinitionPlacementLocked = false;
        }
        refreshStrictPlacementState(true);
        if (validateStrictGroup(true)) {
            // clear a stale error marker if the definition is valid
            setStatus(ObjectStatus::Error, false);
        }
    }
}

static App::Part* _getPartOfObject(const DocumentObject* obj,
                                   std::set<const DocumentObject*>* objset)
{
    // as a Part is a geofeaturegroup it must directly link to all
    // objects it contains, even if they are in additional groups etc.
    // But we still must call 'hasObject()' to exclude link brought in by
    // expressions.
    for (auto inObj : obj->getInList()) {
        if (objset && !objset->insert(inObj).second) {
            continue;
        }
        auto group = inObj->getExtensionByType<GeoFeatureGroupExtension>(true);
        if (group && group->hasObject(obj)) {
            if (inObj->isDerivedFrom<App::Part>()) {
                return static_cast<App::Part*>(inObj);
            }
            if (objset) {
                return _getPartOfObject(inObj, objset);
            }
            // Only one parent geofeature group per object, so break
            break;
        }
    }

    return nullptr;
}

App::Part* Part::getPartOfObject(const DocumentObject* obj, bool recursive)
{
    if (!recursive) {
        return _getPartOfObject(obj, nullptr);
    }
    std::set<const DocumentObject*> objset;
    objset.insert(obj);
    return _getPartOfObject(obj, &objset);
}


PyObject* Part::getPyObject()
{
    if (PythonObject.is(Py::_None())) {
        // ref counter is set to 1
        PythonObject = Py::Object(new PartPy(this), true);
    }
    return Py::new_reference_to(PythonObject);
}

void Part::handleChangedPropertyType(Base::XMLReader& reader,
                                     const char* TypeName,
                                     App::Property* prop)
{
    // Migrate Material from App::PropertyMap to App::PropertyLink
    if (!strcmp(TypeName, "App::PropertyMap")) {
        App::PropertyMap oldvalue;
        oldvalue.Restore(reader);
        if (oldvalue.getSize()) {
            auto oldprop = static_cast<App::PropertyMap*>(
                addDynamicProperty("App::PropertyMap", "Material_old", "Base"));
            oldprop->setValues(oldvalue.getValues());
        }
    }
    else {
        App::GeoFeature::handleChangedPropertyType(reader, TypeName, prop);
    }
}

// Python feature ---------------------------------------------------------

// Not quite sure yet making Part derivable in Python is good Idea!
// JR 2014

// namespace App {
///// @cond DOXERR
// PROPERTY_SOURCE_TEMPLATE(App::PartPython, App::Part)
// template<> const char* App::PartPython::getViewProviderName(void) const {
//     return "Gui::ViewProviderPartPython";
// }
// template<> PyObject* App::PartPython::getPyObject(void) {
//     if (PythonObject.is(Py::_None())) {
//         // ref counter is set to 1
//         PythonObject = Py::Object(new FeaturePythonPyT<App::PartPy>(this),true);
//     }
//     return Py::new_reference_to(PythonObject);
// }
///// @endcond
//
//// explicit template instantiation
// template class AppExport FeaturePythonT<App::Part>;
// }
