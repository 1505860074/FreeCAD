// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <Inventor/SbVec3f.h>

#include <Base/BoundBox.h>
#include <FCGlobal.h>
#include <memory>
#include <optional>
#include <vector>

namespace Gui
{

class View3DInventorViewer;

/**
 * Resolves the rotation center from the current selection.
 *
 * Every selected object or sub-element contributes its world-space bounding box. The
 * combined bounding box center is used as the rotation pivot so that orbiting keeps
 * the selected geometry in place. Results are cached because SpaceMouse motion events
 * can arrive at a high rate; the cache is invalidated whenever the selection changes.
 */
class GuiExport RotationCenterResolver
{
public:
    RotationCenterResolver();
    ~RotationCenterResolver();

    RotationCenterResolver(const RotationCenterResolver&) = delete;
    RotationCenterResolver& operator=(const RotationCenterResolver&) = delete;

    /**
     * Returns the combined world-space center of all valid selected bounding boxes.
     *
     * @param viewer The viewer whose document selection should be used.
     * @param center Receives the rotation center when a selection is available.
     * @param forceRefresh Recomputes the bounding boxes even if the cache is valid.
     * @return true if a usable selection center was found.
     */
    bool resolveSelectionCenter(
        View3DInventorViewer* viewer,
        SbVec3f& center,
        bool forceRefresh = false
    );

    /** Marks the cached selection center as stale. */
    void invalidate();

    /**
     * Combines valid bounding boxes and returns their common center.
     * Exposed separately for unit testing.
     */
    static bool getCombinedCenter(const std::vector<Base::BoundBox3d>& boxes, SbVec3f& center);

private:
    class SelectionObserver;

    std::unique_ptr<SelectionObserver> selectionObserver;
    std::optional<SbVec3f> cachedCenter;
    bool cacheValid {false};
};

}  // namespace Gui
