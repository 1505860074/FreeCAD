// SPDX-License-Identifier: LGPL-2.1-or-later
/***************************************************************************
 *   Copyright (c) 2026 FreeCAD contributors                               *
 *                                                                         *
 *   This file is part of the FreeCAD CAx development system.              *
 *                                                                         *
 *   This library is free software; you can redistribute it and/or         *
 *   modify it under the terms of the GNU Library General Public           *
 *   License as published by the Free Software Foundation; either          *
 *   version 2 of the License, or (at your option) any later version.      *
 *                                                                         *
 *   This library is distributed in the hope that it will be useful,        *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
 *   GNU Library General Public License for more details.                  *
 *                                                                         *
 *   You should have received a copy of the GNU Library General Public     *
 *   License along with this library; see the file COPYING.LIB. If not,    *
 *   write to the Free Software Foundation, Inc., 59 Temple Place,         *
 *   Suite 330, Boston, MA  02111-1307, USA                                *
 *                                                                         *
 ***************************************************************************/

#pragma once

#include "DocumentObserver.h"
#include "Selection/Selection.h"
#include "TaskView/TaskDialog.h"
#include "TaskView/TaskView.h"
#include "ViewProvider.h"

#include <App/Services.h>
#include <Base/Placement.h>
#include <Base/ServiceProvider.h>
#include <Base/Vector3D.h>

#include <QPointer>

#include <array>
#include <optional>
#include <vector>

class SoDragger;
class QLabel;

namespace App
{
class Document;
class DocumentObject;
class PropertyPlacement;
}  // namespace App

namespace Gui
{
class Document;
class QuantitySpinBox;
class SoTransformDragger;
class ViewProviderDragger;

/**
 * Simplified real-time transform panel for the current whole-object selection.
 *
 * The panel has no OK/Cancel buttons: every drag/input writes placements immediately and is
 * committed as its own undo step. Closing the panel (including pressing Esc or deselecting the
 * object) keeps all changes. The rotation/translation pivot is recomputed from the current
 * geometric centers before every gesture and is never stored as a model origin.
 */
class GuiExport AutoTransformDialog: public Gui::TaskView::TaskDialog
{
    Q_OBJECT

public:
    AutoTransformDialog(
        ViewProviderDragger* primary,
        SoTransformDragger* dragger,
        std::vector<App::DocumentObject*> targets,
        App::CenterOfMassProvider* centerOfMassProvider = Base::provideService<
            App::CenterOfMassProvider>()
    );
    ~AutoTransformDialog() override;

    QDialogButtonBox::StandardButtons getStandardButtons() const override
    {
        return QDialogButtonBox::NoButton;
    }
    void modifyStandardButtons(QDialogButtonBox* buttons) override
    {
        if (buttons) {
            buttons->hide();
        }
    }

    bool isAllowedAlterDocument() const override
    {
        return true;
    }
    bool isAllowedAlterView() const override
    {
        return true;
    }
    bool isAllowedAlterSelection() const override
    {
        return true;
    }

    void open() override;
    void closed() override;
    bool accept() override;
    bool reject() override;
    void onUndo() override;
    void onRedo() override;

    ViewProviderDragger* primaryViewProvider() const;
    App::DocumentObject* primaryObject() const;
    Gui::Document* primaryDocument() const;
    const std::vector<App::DocumentObject*>& targetObjects() const
    {
        return targets;
    }

    bool hasSameTargets(const std::vector<App::DocumentObject*>& objects) const;
    void setTargets(std::vector<App::DocumentObject*> objects);
    void notifyViewProviderUnsetting()
    {
        viewProviderUnsetting = true;
    }

    /// Builds the world-space rigid transform (rotation about pivot followed by translation).
    static Base::Placement makeWorldDelta(
        const Base::Vector3d& pivot,
        const Base::Vector3d& translation,
        const Base::Rotation& rotation
    );

private:
    struct GestureTarget
    {
        App::DocumentObject* object {nullptr};
        App::PropertyPlacement* placement {nullptr};
        ViewProvider* viewProvider {nullptr};
        Base::Placement initialLocal;
        Base::Placement initialGlobal;
        Base::Placement parentInverse;
    };

    struct GestureState
    {
        bool active {false};
        bool drag {false};
        bool transactionOpened {false};
        bool previewed {false};
        Base::Placement initialDraggerLocal;
        Base::Placement initialPrimaryGlobal;
        Base::Placement initialPrimaryLocal;
        Base::Placement lastDeltaWorld;
        Base::Vector3d pivot {0.0, 0.0, 0.0};
        std::vector<GestureTarget> targets;
    };

    static void dragStartCallback(void* data, SoDragger* dragger);
    static void dragMotionCallback(void* data, SoDragger* dragger);
    static void dragFinishCallback(void* data, SoDragger* dragger);

    void buildUi();
    void updateInfoLabel();
    void resetInputs();

    void onDraggerStart();
    void onDraggerMotion();
    void onDraggerFinish();
    void onIncrementalInputChanged();
    void onIncrementalInputFinished();

    void beginGesture(bool isDrag);
    void applyWorldDelta(const Base::Placement& deltaWorld);
    void previewWorldDelta(const Base::Placement& deltaWorld);
    void updateInputsFromDeltaWorld(const Base::Placement& deltaWorld);
    void updateDraggerForSpinbox(const Base::Placement& deltaWorld);
    void finishGesture(bool closing);
    void rebaseSession(const std::optional<Base::Vector3d>& knownPivot = std::nullopt);

    Base::Vector3d computeGroupPivot() const;
    Base::Vector3d targetWorldCenter(App::DocumentObject* object) const;
    std::optional<Base::Rotation> currentInputRotation() const;
    std::optional<Base::Vector3d> currentInputTranslation() const;

    ViewProviderWeakPtrT primaryVp;
    CoinPtr<SoTransformDragger> dragger;
    std::vector<App::DocumentObject*> targets;
    const App::CenterOfMassProvider* centerOfMassProvider {nullptr};

    std::array<QuantitySpinBox*, 3> translationBoxes {};
    std::array<QuantitySpinBox*, 3> rotationBoxes {};
    QLabel* infoLabel {nullptr};

    GestureState gesture;
    bool updatingInputs {false};
    bool viewProviderUnsetting {false};
    bool closedHandled {false};
};

/**
 * Application-wide selection watcher that opens/updates/closes the automatic transform panel.
 * It is deliberately suspended while another edit mode or another task dialog is active.
 */
class GuiExport AutoTransformController: public Gui::SelectionObserver
{
public:
    static AutoTransformController& instance();
    static void init();
    static void destruct();

    static void notifyDialogClosed(AutoTransformDialog* dialog);
    static bool isSessionClosing();

    void onAutoDialogOpened(AutoTransformDialog* dialog);
    void onAutoDialogClosed(AutoTransformDialog* dialog);

    bool isClosingSession() const
    {
        return closingSession;
    }

    void onSelectionChanged(const SelectionChanges& msg) override;

private:
    AutoTransformController();
    ~AutoTransformController() override = default;

    void updateFromSelection();
    void closeActiveSession();
    void onActiveDocumentChanged();
    void ensureApplicationConnections();

    static bool collectTargets(
        App::Document* document,
        std::vector<App::DocumentObject*>& targets
    );
    bool openForTargets(
        Gui::Document* guiDoc,
        const std::vector<App::DocumentObject*>& targets
    );

    QPointer<AutoTransformDialog> activeDialog;
    bool updating {false};
    bool closingSession {false};
    fastsignals::connection activeDocumentConnection;
    fastsignals::connection deleteDocumentConnection;
};

}  // namespace Gui
