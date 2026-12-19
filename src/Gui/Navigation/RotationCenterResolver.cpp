// SPDX-License-Identifier: LGPL-2.1-or-later

#include "Navigation/RotationCenterResolver.h"

#include <App/ComplexGeoData.h>
#include <App/ComplexGeoDataPy.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/ElementNamingUtils.h>
#include <Base/Interpreter.h>

#include "Application.h"
#include "Document.h"
#include "Selection.h"
#include "View3DInventorViewer.h"
#include "ViewProvider.h"

namespace Gui
{

namespace
{

/**
 * Resolve the selected object path and return its world-space geometry bounding box.
 *
 * Part::Feature applies the accumulated placement chain (including parent containers and
 * Link rules) to the returned ComplexGeoData, so the resulting bounding box is already in
 * world coordinates and can represent an individual face, edge or vertex.
 */
Base::BoundBox3d getTransformedGeometryBox(
    App::DocumentObject* object,
    const char* subName,
    App::DocumentObject*& resolvedObject,
    Base::Matrix4D& transform
)
{
    resolvedObject = nullptr;
    transform = Base::Matrix4D();

    if (!object) {
        return Base::BoundBox3d();
    }

    Base::PyGILStateLocker lock;
    PyObject* pyObject = nullptr;
    resolvedObject = object->getSubObject(subName, &pyObject, &transform, true, 0);
    if (!pyObject) {
        return Base::BoundBox3d();
    }

    Py::Object owned(pyObject, true);
    if (!PyObject_TypeCheck(pyObject, &Data::ComplexGeoDataPy::Type)) {
        return Base::BoundBox3d();
    }

    auto* data = static_cast<Data::ComplexGeoDataPy*>(pyObject)->getComplexGeoDataPtr();
    return data ? data->getBoundBox() : Base::BoundBox3d();
}

std::vector<Base::BoundBox3d> collectSelectionBoxes(View3DInventorViewer* viewer)
{
    std::vector<Base::BoundBox3d> boxes;
    if (!viewer) {
        return boxes;
    }

    auto* guiDocument = viewer->getDocument();
    auto* document = guiDocument ? guiDocument->getDocument() : nullptr;
    if (!document || !Gui::Application::Instance) {
        return boxes;
    }

    // Keep the top-level object together with the complete subname path. The old-style
    // resolution collapses this to a leaf object plus a bare element name, which loses
    // all parent placements and makes view-provider bounding boxes fall back to local
    // coordinates.
    const auto selection
        = Gui::Selection().getSelection(document->getName(), ResolveMode::NoResolve);
    boxes.reserve(selection.size());

    for (const auto& selected : selection) {
        if (!selected.pObject || selected.pObject->getDocument() != document) {
            continue;
        }

        const char* subName = selected.SubName ? selected.SubName : "";

        App::DocumentObject* resolvedObject = nullptr;
        Base::Matrix4D transform;
        auto box = getTransformedGeometryBox(selected.pObject, subName, resolvedObject, transform);
        if (!box.IsValid()) {
            // Containers (for example App::Part) and view providers without geometry data
            // have no ComplexGeoDataPy result. Fall back to the view provider bounding box,
            // applying the accumulated transform we resolved above.
            auto* resolvedViewProvider
                = resolvedObject ? Gui::Application::Instance->getViewProvider(resolvedObject)
                                 : nullptr;
            if (resolvedViewProvider) {
                const char* element = Data::findElementName(subName);
                box = resolvedViewProvider->getBoundingBox(element, &transform, false, viewer);
            }
            else if (auto* viewProvider
                     = Gui::Application::Instance->getViewProvider(selected.pObject)) {
                box = viewProvider->getBoundingBox(subName, nullptr, true, viewer);
            }
        }

        if (box.IsValid()) {
            boxes.push_back(box);
        }
    }

    return boxes;
}

}  // namespace

class RotationCenterResolver::SelectionObserver: public Gui::SelectionObserver
{
public:
    explicit SelectionObserver(RotationCenterResolver& resolver)
        : Gui::SelectionObserver(true, ResolveMode::NoResolve)
        , resolver(resolver)
    {}

private:
    void onSelectionChanged(const SelectionChanges& msg) override
    {
        switch (msg.Type) {
            case SelectionChanges::AddSelection:
            case SelectionChanges::RmvSelection:
            case SelectionChanges::SetSelection:
            case SelectionChanges::ClrSelection:
            case SelectionChanges::ShowSelection:
            case SelectionChanges::HideSelection:
                resolver.invalidate();
                break;
            default:
                break;
        }
    }

    RotationCenterResolver& resolver;
};

RotationCenterResolver::RotationCenterResolver()
    : selectionObserver(std::make_unique<SelectionObserver>(*this))
{}

RotationCenterResolver::~RotationCenterResolver() = default;

void RotationCenterResolver::invalidate()
{
    cacheValid = false;
    cachedCenter.reset();
}

bool RotationCenterResolver::resolveSelectionCenter(
    View3DInventorViewer* viewer,
    SbVec3f& center,
    bool forceRefresh
)
{
    if (!viewer) {
        return false;
    }

    if (!cacheValid || forceRefresh) {
        cachedCenter.reset();
        const auto boxes = collectSelectionBoxes(viewer);
        SbVec3f computed;
        if (getCombinedCenter(boxes, computed)) {
            cachedCenter = computed;
        }
        cacheValid = true;
    }

    if (!cachedCenter) {
        return false;
    }

    center = *cachedCenter;
    return true;
}

bool RotationCenterResolver::getCombinedCenter(
    const std::vector<Base::BoundBox3d>& boxes,
    SbVec3f& center
)
{
    Base::BoundBox3d combined;
    bool hasValidBox = false;

    for (const auto& box : boxes) {
        if (!box.IsValid()) {
            continue;
        }
        combined.Add(box);
        hasValidBox = true;
    }

    if (!hasValidBox) {
        return false;
    }

    const auto combinedCenter = combined.GetCenter();
    center.setValue(
        static_cast<float>(combinedCenter.x),
        static_cast<float>(combinedCenter.y),
        static_cast<float>(combinedCenter.z)
    );
    return true;
}

}  // namespace Gui
