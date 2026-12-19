// SPDX-License-Identifier: LGPL-2.1-or-later

#include "Navigation/RotationCenterResolver.h"

#include <App/Document.h>
#include <App/DocumentObject.h>

#include "Application.h"
#include "Document.h"
#include "Selection.h"
#include "View3DInventorViewer.h"
#include "ViewProvider.h"

namespace Gui
{

namespace
{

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

    const auto selection
        = Gui::Selection().getSelection(document->getName(), ResolveMode::OldStyleElement);
    boxes.reserve(selection.size());

    for (const auto& selected : selection) {
        if (!selected.pObject || selected.pObject->getDocument() != document) {
            continue;
        }

        auto* viewProvider = Gui::Application::Instance->getViewProvider(selected.pObject);
        if (!viewProvider) {
            continue;
        }

        const char* subName = selected.SubName ? selected.SubName : "";
        auto box = viewProvider->getBoundingBox(subName, nullptr, true, viewer);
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
