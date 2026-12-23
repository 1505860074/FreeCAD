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

#include "ActiveObjectTarget.h"

#include <string_view>

#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/GroupExtension.h>
#include <App/Part.h>
#include <Base/Type.h>

#include "ActiveObjectList.h"
#include "Application.h"
#include "Document.h"
#include "MDIView.h"
#include "View3DInventor.h"

namespace Gui
{

namespace
{

bool isDerivedFrom(const App::DocumentObject* obj, const char* typeName)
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

bool isInsideContainer(const App::DocumentObject* container, const App::DocumentObject* obj)
{
    if (!container || !obj) {
        return false;
    }
    auto* group = container->getExtensionByType<App::GroupExtension>(true, true);
    return group && group->hasObject(obj, true);
}

MDIView* activeViewFor(App::Document* doc)
{
    auto* app = Application::Instance;
    if (!app) {
        return nullptr;
    }

    MDIView* view = app->activeView();
    if (view && (!doc || view->getAppDocument() == doc)) {
        return view;
    }

    if (!doc) {
        return nullptr;
    }

    Gui::Document* guiDoc = app->getDocument(doc);
    if (!guiDoc) {
        return nullptr;
    }
    view = guiDoc->getActiveView();
    if (view && view->isDerivedFrom(View3DInventor::getClassTypeId())) {
        return view;
    }
    const auto views = guiDoc->getMDIViewsOfType(View3DInventor::getClassTypeId());
    return views.empty() ? nullptr : views.front();
}

}  // namespace

ActiveObjectContext getActiveObjectContext(App::Document* doc)
{
    ActiveObjectContext ctx;

    MDIView* view = activeViewFor(doc);
    if (!view) {
        return ctx;
    }
    ctx.document = view->getAppDocument();
    if (!ctx.document) {
        return ctx;
    }

    auto getActive = [&ctx, view](const char* key) -> App::DocumentObject* {
        App::DocumentObject* obj = view->getActiveObject<App::DocumentObject*>(key);
        if (!obj || !obj->isAttachedToDocument() || obj->getDocument() != ctx.document) {
            return nullptr;
        }
        return obj;
    };

    App::DocumentObject* assembly = getActive(ASSEMBLYKEY);
    if (isDerivedFrom(assembly, "Assembly::AssemblyObject")) {
        ctx.assembly = assembly;
    }

    App::DocumentObject* part = getActive(PARTKEY);
    if (isPlainPart(part) && (!ctx.assembly || isInsideContainer(ctx.assembly, part))) {
        ctx.part = static_cast<App::Part*>(part);
    }

    App::DocumentObject* body = getActive(PDBODYKEY);
    if (isDerivedFrom(body, "PartDesign::Body")) {
        ctx.body = body;
    }

    return ctx;
}

App::Part* getActiveSolidPart(App::Document* doc)
{
    return getActiveObjectContext(doc).part;
}

App::Part* getOrCreateSolidTargetPart(App::Document* doc)
{
    ActiveObjectContext ctx = getActiveObjectContext(doc);
    if (ctx.part) {
        return ctx.part;
    }
    if (!ctx.assembly) {
        return nullptr;
    }

    App::Document* targetDoc = ctx.assembly->getDocument();
    if (!targetDoc) {
        return nullptr;
    }

    auto* assemblyGroup = ctx.assembly->getExtensionByType<App::GroupExtension>(true, true);
    if (!assemblyGroup) {
        return nullptr;
    }

    const std::string partName = targetDoc->getUniqueObjectName("Part");
    App::DocumentObject* obj = targetDoc->addObject("App::Part", partName.c_str());
    auto* part = dynamic_cast<App::Part*>(obj);
    if (!part) {
        return nullptr;
    }

    if (assemblyGroup->addObject(part).empty()) {
        targetDoc->removeObject(part);
        return nullptr;
    }

    if (MDIView* view = activeViewFor(targetDoc)) {
        view->setActiveObject(part, PARTKEY);
    }
    return part;
}

}  // namespace Gui
