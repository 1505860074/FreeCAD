// SPDX-License-Identifier: LGPL-2.1-or-later
/***************************************************************************
 *   Copyright (c) 2026 FreeCAD contributors                               *
 *                                                                         *
 *   This file is part of the FreeCADCAx development system.               *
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

#include "AutoTransform.h"

#include "Application.h"
#include "BitmapFactory.h"
#include "Control.h"
#include "Document.h"
#include "MainWindow.h"
#include "QuantitySpinBox.h"
#include "TaskView/TaskView.h"
#include "ViewProviderDragger.h"

#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/GeoFeature.h>
#include <App/GeoFeatureGroupExtension.h>
#include <App/GroupExtension.h>
#include <App/Link.h>
#include <App/PropertyStandard.h>
#include <App/Services.h>
#include <Base/Console.h>
#include <Base/Converter.h>
#include <Base/Exception.h>
#include <Base/Rotation.h>
#include <Base/ServiceProvider.h>
#include <Base/Tools.h>
#include <Base/Type.h>

#include <Inventor/draggers/SoDragger.h>
#include <Inventor/nodes/SoTransform.h>

#include "Inventor/Draggers/SoTransformDragger.h"

#include <QAbstractSpinBox>
#include <QDialogButtonBox>
#include <QGridLayout>
#include <QGroupBox>
#include <QLabel>
#include <QSignalBlocker>
#include <QWidget>

#include <algorithm>
#include <cstring>
#include <set>
#include <string_view>
#include <utility>

using namespace Gui;

namespace
{

bool isObjectType(const App::DocumentObject* object, const char* typeName)
{
    if (!object) {
        return false;
    }
    const Base::Type type = Base::Type::fromName(typeName);
    return !type.isBad() && object->isDerivedFrom(type);
}

bool hasAutoTransformGeometry(
    App::DocumentObject* object,
    std::set<App::DocumentObject*>& visited
)
{
    if (!object || !object->isAttachedToDocument() || !object->getDocument()) {
        return false;
    }
    if (!visited.insert(object).second) {
        return false;
    }

    if (isObjectType(object, "PartDesign::Body") || isObjectType(object, "Assembly::AssemblyObject")
        || isObjectType(object, "Assembly::AssemblyLink")) {
        return true;
    }

    if (isObjectType(object, "App::Part")) {
        return std::string_view(object->getTypeId().getName()) == "App::Part";
    }

    if (auto* link = freecad_cast<App::Link*>(object)) {
        auto* linked = link->getLinkedObject(true);
        return linked && linked != object && hasAutoTransformGeometry(linked, visited);
    }

    if (isObjectType(object, "Part::Feature")) {
        // PartDesign features (pads/pockets) are not whole part/solid objects; their owning
        // Body is. Datum, sketch and 2D objects are also not movable solid objects.
        if (isObjectType(object, "PartDesign::Feature")
            || isObjectType(object, "Part::Part2DObject")
            || isObjectType(object, "Sketcher::SketchObject")
            || isObjectType(object, "Part::Datum")
            || isObjectType(object, "App::DatumElement")) {
            return false;
        }
        return true;
    }

    return false;
}

bool isAutoTransformTarget(App::DocumentObject* object)
{
    if (!object || !object->isAttachedToDocument() || !object->getDocument()) {
        return false;
    }
    if (object->isFreezed() || object->testStatus(App::ObjectStatus::Remove)) {
        return false;
    }

    auto* placement = object->getPlacementProperty();
    if (!placement || placement->isReadOnly()) {
        return false;
    }

    std::set<App::DocumentObject*> visited;
    return hasAutoTransformGeometry(object, visited);
}

App::DocumentObject* getParentGroup(App::DocumentObject* object)
{
    if (!object) {
        return nullptr;
    }
    if (auto* group = App::GeoFeatureGroupExtension::getGroupOfObject(object)) {
        return group;
    }
    return App::GroupExtension::getGroupOfObject(object);
}

std::vector<App::DocumentObject*> pruneNestedTargets(
    const std::vector<App::DocumentObject*>& objects
)
{
    std::vector<App::DocumentObject*> unique;
    for (auto* object : objects) {
        if (std::find(unique.begin(), unique.end(), object) == unique.end()) {
            unique.push_back(object);
        }
    }

    // Transforming both a container and one of its children would move the child twice.
    // Keep the outermost selected container and let it carry the child along.
    std::vector<App::DocumentObject*> result;
    for (auto* object : unique) {
        bool nested = false;
        std::set<App::DocumentObject*> visited;
        for (auto* parent = getParentGroup(object); parent && visited.insert(parent).second;
             parent = getParentGroup(parent)) {
            if (std::find(unique.begin(), unique.end(), parent) != unique.end()) {
                nested = true;
                break;
            }
        }
        if (!nested) {
            result.push_back(object);
        }
    }
    return result;
}

struct BoolGuard
{
    bool& flag;
    explicit BoolGuard(bool& value)
        : flag(value)
    {}
    ~BoolGuard()
    {
        flag = false;
    }
};

Base::Vector3d transformPoint(const Base::Placement& placement, const Base::Vector3d& point)
{
    Base::Vector3d result;
    placement.multVec(point, result);
    return result;
}

void setPreviewPlacement(ViewProvider* viewProvider, const Base::Placement& placement)
{
    if (!viewProvider) {
        return;
    }
    if (SoTransform* node = viewProvider->getTransformNode()) {
        node->rotation.setValue(Base::convertTo<SbRotation>(placement.getRotation()));
        node->translation.setValue(Base::convertTo<SbVec3f>(placement.getPosition()));
    }
}

}  // namespace

AutoTransformDialog::AutoTransformDialog(
    ViewProviderDragger* primary,
    SoTransformDragger* dragger_,
    std::vector<App::DocumentObject*> targets_,
    App::CenterOfMassProvider* centerOfMassProvider_
)
    : primaryVp(primary)
    , dragger(dragger_)
    , targets(pruneNestedTargets(targets_))
    , centerOfMassProvider(centerOfMassProvider_)
{
    buildUi();

    if (dragger) {
        dragger->addStartCallback(dragStartCallback, this);
        dragger->addMotionCallback(dragMotionCallback, this);
        dragger->addFinishCallback(dragFinishCallback, this);
    }

    rebaseSession();
    resetInputs();
    updateInfoLabel();

    AutoTransformController::instance().onAutoDialogOpened(this);
}

AutoTransformDialog::~AutoTransformDialog()
{
    if (dragger) {
        dragger->removeStartCallback(dragStartCallback, this);
        dragger->removeMotionCallback(dragMotionCallback, this);
        dragger->removeFinishCallback(dragFinishCallback, this);
    }

    if (!closedHandled) {
        closedHandled = true;
        finishGesture(true);
        if (auto* vp = primaryViewProvider()) {
            vp->resetTransformOrigin();
        }
        AutoTransformController::notifyDialogClosed(this);
    }
}

ViewProviderDragger* AutoTransformDialog::primaryViewProvider() const
{
    return primaryVp.get<ViewProviderDragger>();
}

App::DocumentObject* AutoTransformDialog::primaryObject() const
{
    if (auto* vp = primaryViewProvider()) {
        return vp->getObject();
    }
    return nullptr;
}

Gui::Document* AutoTransformDialog::primaryDocument() const
{
    if (auto* vp = primaryViewProvider()) {
        return vp->getDocument();
    }
    return nullptr;
}

bool AutoTransformDialog::hasSameTargets(const std::vector<App::DocumentObject*>& objects) const
{
    const auto normalized = pruneNestedTargets(objects);
    if (normalized.size() != targets.size()) {
        return false;
    }
    for (auto* object : normalized) {
        if (std::find(targets.begin(), targets.end(), object) == targets.end()) {
            return false;
        }
    }
    return true;
}

void AutoTransformDialog::setTargets(std::vector<App::DocumentObject*> objects)
{
    if (gesture.active) {
        finishGesture(false);
    }
    targets = pruneNestedTargets(objects);
    updateInfoLabel();
    rebaseSession();
    resetInputs();
}

Base::Placement AutoTransformDialog::makeWorldDelta(
    const Base::Vector3d& pivot,
    const Base::Vector3d& translation,
    const Base::Rotation& rotation
)
{
    // Rotation around the temporary pivot followed by a world-space translation:
    // x' = R * (x - pivot) + pivot + translation.
    const Base::Vector3d rotatedPivot = rotation.multVec(pivot);
    return Base::Placement(pivot + translation - rotatedPivot, rotation);
}

void AutoTransformDialog::buildUi()
{
    auto* box = new TaskView::TaskBox(
        BitmapFactory().pixmap("Std_TransformManip.svg"),
        tr("Transform"),
        false
    );
    auto* panel = new QWidget(box);
    auto* layout = new QGridLayout(panel);
    layout->setColumnStretch(1, 1);

    infoLabel = new QLabel(panel);
    infoLabel->setWordWrap(true);
    layout->addWidget(infoLabel, 0, 0, 1, 2);

    auto* hint = new QLabel(
        tr("Drag the gizmo or enter an incremental move. Inputs reset after each move. "
           "Esc closes the panel and keeps changes."),
        panel
    );
    hint->setWordWrap(true);
    layout->addWidget(hint, 1, 0, 1, 2);

    const auto addFieldGroup = [&](const QString& title,
                                   const Base::Unit& unit,
                                   std::array<QuantitySpinBox*, 3>& boxes) {
        auto* group = new QGroupBox(title, panel);
        auto* groupLayout = new QGridLayout(group);
        const char* axisLabels[] = {"X", "Y", "Z"};
        for (int i = 0; i < 3; ++i) {
            auto* label = new QLabel(QString::fromLatin1(axisLabels[i]), group);
            auto* spin = new QuantitySpinBox(group);
            spin->setUnit(unit);
            spin->setRange(-1.0e7, 1.0e7);
            spin->setDecimals(3);
            spin->setSingleStep(1.0);
            label->setBuddy(spin);
            groupLayout->addWidget(label, i, 0);
            groupLayout->addWidget(spin, i, 1);
            boxes[static_cast<std::size_t>(i)] = spin;

            connect(
                spin,
                qOverload<double>(&QuantitySpinBox::valueChanged),
                this,
                [this](double) { onIncrementalInputChanged(); }
            );
            connect(
                spin,
                &QAbstractSpinBox::editingFinished,
                this,
                [this]() { onIncrementalInputFinished(); }
            );
        }
        return group;
    };

    auto* translationGroup = addFieldGroup(
        tr("Incremental translation"),
        Base::Unit::Length,
        translationBoxes
    );
    layout->addWidget(translationGroup, 2, 0, 1, 2);

    auto* rotationGroup = addFieldGroup(tr("Incremental rotation"), Base::Unit::Angle, rotationBoxes);
    layout->addWidget(rotationGroup, 3, 0, 1, 2);

    box->groupLayout()->addWidget(panel);
    Content.push_back(box);
}

void AutoTransformDialog::updateInfoLabel()
{
    if (!infoLabel) {
        return;
    }
    infoLabel->setText(tr("%1 object(s) selected").arg(static_cast<int>(targets.size())));
}

void AutoTransformDialog::resetInputs()
{
    BoolGuard guard(updatingInputs);
    for (auto* spin : translationBoxes) {
        if (spin) {
            QSignalBlocker blocker(spin);
            spin->setValue(0.0);
        }
    }
    for (auto* spin : rotationBoxes) {
        if (spin) {
            QSignalBlocker blocker(spin);
            spin->setValue(0.0);
        }
    }
}

std::optional<Base::Vector3d> AutoTransformDialog::currentInputTranslation() const
{
    if (!translationBoxes[0] || !translationBoxes[1] || !translationBoxes[2]) {
        return std::nullopt;
    }
    return Base::Vector3d(
        translationBoxes[0]->rawValue(),
        translationBoxes[1]->rawValue(),
        translationBoxes[2]->rawValue()
    );
}

std::optional<Base::Rotation> AutoTransformDialog::currentInputRotation() const
{
    if (!rotationBoxes[0] || !rotationBoxes[1] || !rotationBoxes[2]) {
        return std::nullopt;
    }
    return Base::Rotation::fromEulerAngles(
        Base::Rotation::Extrinsic_XYZ,
        rotationBoxes[0]->rawValue(),
        rotationBoxes[1]->rawValue(),
        rotationBoxes[2]->rawValue()
    );
}

void AutoTransformDialog::onIncrementalInputChanged()
{
    if (updatingInputs || closedHandled) {
        return;
    }
    if (!gesture.active) {
        beginGesture(false);
    }
    if (!gesture.active) {
        return;
    }

    const auto translation = currentInputTranslation();
    const auto rotation = currentInputRotation();
    if (!translation || !rotation) {
        return;
    }

    const auto deltaWorld = makeWorldDelta(gesture.pivot, *translation, *rotation);
    applyWorldDelta(deltaWorld);
    updateDraggerForSpinbox(deltaWorld);
}

void AutoTransformDialog::onIncrementalInputFinished()
{
    if (updatingInputs || closedHandled) {
        return;
    }
    if (gesture.active) {
        finishGesture(false);
    }
    else {
        resetInputs();
    }
}

void AutoTransformDialog::onDraggerStart()
{
    if (closedHandled) {
        return;
    }
    if (gesture.active) {
        finishGesture(false);
    }
    beginGesture(true);
}

void AutoTransformDialog::onDraggerMotion()
{
    if (!gesture.active || !gesture.drag) {
        return;
    }
    auto* vp = primaryViewProvider();
    if (!vp) {
        return;
    }

    const Base::Placement newDraggerLocal = vp->getDraggerPlacement();
    const Base::Placement deltaParent
        = newDraggerLocal * gesture.initialDraggerLocal.inverse();
    const Base::Placement parentWorld
        = gesture.initialPrimaryGlobal * gesture.initialPrimaryLocal.inverse();
    const Base::Placement deltaWorld
        = parentWorld * deltaParent * parentWorld.inverse();

    previewWorldDelta(deltaWorld);
}

void AutoTransformDialog::onDraggerFinish()
{
    if (!gesture.active || !gesture.drag) {
        return;
    }

    // Read the final transform before committing, then let the common finish path recompute
    // the next pivot from the resulting absolute poses.
    onDraggerMotion();
    finishGesture(false);
}

void AutoTransformDialog::dragStartCallback(void* data, SoDragger*)
{
    static_cast<AutoTransformDialog*>(data)->onDraggerStart();
}

void AutoTransformDialog::dragMotionCallback(void* data, SoDragger*)
{
    static_cast<AutoTransformDialog*>(data)->onDraggerMotion();
}

void AutoTransformDialog::dragFinishCallback(void* data, SoDragger*)
{
    static_cast<AutoTransformDialog*>(data)->onDraggerFinish();
}

Base::Vector3d AutoTransformDialog::targetWorldCenter(App::DocumentObject* object) const
{
    if (!object || !object->isAttachedToDocument()) {
        return Base::Vector3d();
    }
    const Base::Placement global = App::GeoFeature::getGlobalPlacement(object);
    if (centerOfMassProvider && centerOfMassProvider->supports(object)) {
        if (const auto localCenter = centerOfMassProvider->ofDocumentObject(object)) {
            return transformPoint(global, *localCenter);
        }
    }
    return global.getPosition();
}

Base::Vector3d AutoTransformDialog::computeGroupPivot() const
{
    Base::Vector3d sum;
    int count = 0;
    for (auto* object : targets) {
        if (!object || !object->isAttachedToDocument()) {
            continue;
        }
        sum += targetWorldCenter(object);
        ++count;
    }
    if (count == 0) {
        return Base::Vector3d();
    }
    return sum / static_cast<double>(count);
}

void AutoTransformDialog::beginGesture(bool isDrag)
{
    if (gesture.active) {
        finishGesture(false);
    }
    gesture = GestureState {};
    gesture.drag = isDrag;

    auto* vp = primaryViewProvider();
    if (!vp || !vp->getObject() || !vp->getObject()->getDocument() || targets.empty()) {
        return;
    }

    for (auto* object : targets) {
        if (!object || !object->isAttachedToDocument()) {
            continue;
        }
        auto* placement = object->getPlacementProperty();
        if (!placement) {
            continue;
        }
        GestureTarget target;
        target.object = object;
        target.placement = placement;
        target.viewProvider = Application::Instance
            ? Application::Instance->getViewProvider(object)
            : nullptr;
        target.initialLocal = placement->getValue();
        target.initialGlobal = App::GeoFeature::getGlobalPlacement(object);
        target.parentInverse = target.initialLocal * target.initialGlobal.inverse();
        gesture.targets.push_back(target);
    }
    if (gesture.targets.empty()) {
        return;
    }

    gesture.pivot = computeGroupPivot();

    auto* primaryObject = vp->getObject();
    for (const auto& target : gesture.targets) {
        if (target.object == primaryObject) {
            gesture.initialPrimaryLocal = target.initialLocal;
            gesture.initialPrimaryGlobal = target.initialGlobal;
            break;
        }
    }
    if (isDrag) {
        gesture.initialDraggerLocal = vp->getDraggerPlacement();
    }

    if (auto* guiDoc = vp->getDocument()) {
        if (!guiDoc->hasPendingCommand()) {
            const int id = guiDoc->openCommand(QT_TRANSLATE_NOOP("Command", "Transform"));
            gesture.transactionOpened = (id != 0);
        }
    }
    gesture.active = true;
}

void AutoTransformDialog::applyWorldDelta(const Base::Placement& deltaWorld)
{
    if (!gesture.active) {
        return;
    }
    gesture.lastDeltaWorld = deltaWorld;
    for (const auto& target : gesture.targets) {
        if (!target.object || !target.object->isAttachedToDocument() || !target.placement) {
            continue;
        }
        const Base::Placement newGlobal = deltaWorld * target.initialGlobal;
        const Base::Placement newLocal = target.parentInverse * newGlobal;
        if (!target.placement->getValue().isSame(newLocal, 1e-12)) {
            target.placement->setValue(newLocal);
        }
    }
}

void AutoTransformDialog::previewWorldDelta(const Base::Placement& deltaWorld)
{
    if (!gesture.active) {
        return;
    }
    gesture.lastDeltaWorld = deltaWorld;
    gesture.previewed = true;
    for (const auto& target : gesture.targets) {
        if (!target.object || !target.object->isAttachedToDocument()) {
            continue;
        }
        const Base::Placement newGlobal = deltaWorld * target.initialGlobal;
        const Base::Placement newLocal = target.parentInverse * newGlobal;
        setPreviewPlacement(target.viewProvider, newLocal);
    }
    updateInputsFromDeltaWorld(deltaWorld);
}

void AutoTransformDialog::updateInputsFromDeltaWorld(const Base::Placement& deltaWorld)
{
    if (closedHandled) {
        return;
    }
    const Base::Rotation rotation = deltaWorld.getRotation();
    const Base::Vector3d rotatedPivot = rotation.multVec(gesture.pivot);
    const Base::Vector3d translation = deltaWorld.getPosition() - gesture.pivot + rotatedPivot;

    double alpha = 0.0;
    double beta = 0.0;
    double gamma = 0.0;
    rotation.getEulerAngles(Base::Rotation::Extrinsic_XYZ, alpha, beta, gamma);

    const std::array<double, 3> translations {translation.x, translation.y, translation.z};
    const std::array<double, 3> rotations {alpha, beta, gamma};
    BoolGuard guard(updatingInputs);
    for (std::size_t i = 0; i < 3; ++i) {
        if (translationBoxes[i]) {
            QSignalBlocker blocker(translationBoxes[i]);
            translationBoxes[i]->setValue(translations[i]);
        }
        if (rotationBoxes[i]) {
            QSignalBlocker blocker(rotationBoxes[i]);
            rotationBoxes[i]->setValue(rotations[i]);
        }
    }
}

void AutoTransformDialog::updateDraggerForSpinbox(const Base::Placement& deltaWorld)
{
    auto* vp = primaryViewProvider();
    if (!vp || !vp->getObject()) {
        return;
    }
    const Base::Placement primaryGlobal = App::GeoFeature::getGlobalPlacement(vp->getObject());
    const Base::Vector3d newPivot = transformPoint(deltaWorld, gesture.pivot);
    const Base::Placement origin = primaryGlobal.inverse()
        * Base::Placement(newPivot, Base::Rotation());

    vp->setTransformOrigin(origin);
}

void AutoTransformDialog::finishGesture(bool closing)
{
    if (!gesture.active) {
        return;
    }
    gesture.active = false;

    auto* vp = primaryViewProvider();
    Gui::Document* guiDoc = vp ? vp->getDocument() : nullptr;

    // A dragged gesture only previews the Coin scene graph; write the final placements once.
    if (gesture.previewed) {
        for (const auto& target : gesture.targets) {
            if (!target.object || !target.object->isAttachedToDocument() || !target.placement) {
                continue;
            }
            const Base::Placement newGlobal = gesture.lastDeltaWorld * target.initialGlobal;
            const Base::Placement newLocal = target.parentInverse * newGlobal;
            if (!target.placement->getValue().isSame(newLocal, 1e-12)) {
                target.placement->setValue(newLocal);
            }
        }
    }

    bool changed = false;
    for (const auto& target : gesture.targets) {
        if (target.object && target.object->isAttachedToDocument() && target.placement
            && !target.placement->getValue().isSame(target.initialLocal, 1e-12)) {
            changed = true;
            break;
        }
    }

    if (gesture.transactionOpened && guiDoc) {
        if (changed) {
            if (guiDoc->hasPendingCommand()) {
                guiDoc->commitCommand();
            }
        }
        else if (guiDoc->hasPendingCommand()) {
            guiDoc->abortCommand();
        }
    }

    if (changed && guiDoc && guiDoc->getDocument()) {
        guiDoc->getDocument()->recompute();
    }

    if (gesture.previewed) {
        for (const auto& target : gesture.targets) {
            if (target.object && target.object->isAttachedToDocument() && target.placement) {
                setPreviewPlacement(target.viewProvider, target.placement->getValue());
            }
        }
    }

    if (!closing) {
        // The targets moved rigidly during the gesture, so the group pivot simply follows the
        // last delta. Avoid an expensive center-of-mass query at the end of every drag.
        const Base::Vector3d nextPivot = transformPoint(gesture.lastDeltaWorld, gesture.pivot);
        rebaseSession(nextPivot);
        resetInputs();
    }

    gesture = GestureState {};
}

void AutoTransformDialog::rebaseSession(const std::optional<Base::Vector3d>& knownPivot)
{
    auto* vp = primaryViewProvider();
    if (!vp || !vp->getObject() || targets.empty()) {
        return;
    }
    auto* placement = vp->getObject()->getPlacementProperty();
    if (!placement) {
        return;
    }

    const Base::Vector3d pivot = knownPivot ? *knownPivot : computeGroupPivot();
    const Base::Placement primaryGlobal = App::GeoFeature::getGlobalPlacement(vp->getObject());
    const Base::Placement origin = primaryGlobal.inverse()
        * Base::Placement(pivot, Base::Rotation());

    vp->setTransformOrigin(origin);
}

void AutoTransformDialog::open()
{
    TaskDialog::open();
}

void AutoTransformDialog::closed()
{
    if (closedHandled) {
        return;
    }
    closedHandled = true;

    finishGesture(true);

    auto* vp = primaryViewProvider();
    if (vp) {
        vp->resetTransformOrigin();
        if (!viewProviderUnsetting && !AutoTransformController::isSessionClosing()) {
            if (auto* guiDoc = vp->getDocument()) {
                if (guiDoc->getEditViewProvider() == vp) {
                    guiDoc->resetEdit();
                }
            }
        }
    }

    AutoTransformController::notifyDialogClosed(this);
}

bool AutoTransformDialog::accept()
{
    finishGesture(true);
    if (auto* vp = primaryViewProvider()) {
        if (auto* guiDoc = vp->getDocument()) {
            if (guiDoc->getEditViewProvider() == vp) {
                guiDoc->resetEdit();
            }
        }
    }
    return TaskDialog::accept();
}

bool AutoTransformDialog::reject()
{
    // There is no cancel: closing always keeps the current real-time result.
    return accept();
}

void AutoTransformDialog::onUndo()
{
    if (!gesture.active) {
        rebaseSession();
        resetInputs();
    }
}

void AutoTransformDialog::onRedo()
{
    if (!gesture.active) {
        rebaseSession();
        resetInputs();
    }
}

// ============================================================================
// AutoTransformController
// ============================================================================

namespace
{
AutoTransformController* controllerInstance = nullptr;
}

AutoTransformController& AutoTransformController::instance()
{
    if (!controllerInstance) {
        controllerInstance = new AutoTransformController();
    }
    return *controllerInstance;
}

void AutoTransformController::init()
{
    instance().ensureApplicationConnections();
}

void AutoTransformController::destruct()
{
    delete controllerInstance;
    controllerInstance = nullptr;
}

void AutoTransformController::notifyDialogClosed(AutoTransformDialog* dialog)
{
    if (controllerInstance) {
        controllerInstance->onAutoDialogClosed(dialog);
    }
}

bool AutoTransformController::isSessionClosing()
{
    return controllerInstance && controllerInstance->closingSession;
}

AutoTransformController::AutoTransformController()
    : SelectionObserver(true, ResolveMode::NoResolve)
{}

void AutoTransformController::ensureApplicationConnections()
{
    if (!Application::Instance || activeDocumentConnection.connected()) {
        return;
    }
    try {
        activeDocumentConnection = Application::Instance->signalActiveDocument.connect(
            [this](const Gui::Document&) { onActiveDocumentChanged(); }
        );
        deleteDocumentConnection = Application::Instance->signalDeleteDocument.connect(
            [this](const Gui::Document& document) {
                if (activeDialog && activeDialog->primaryDocument() == &document) {
                    activeDialog->notifyViewProviderUnsetting();
                    activeDialog.clear();
                }
            }
        );
    }
    catch (const Base::Exception& e) {
        Base::Console().warning(
            "AutoTransformController: could not connect application signals: {}\n",
            e.what()
        );
    }
}

void AutoTransformController::onAutoDialogOpened(AutoTransformDialog* dialog)
{
    activeDialog = dialog;
}

void AutoTransformController::onAutoDialogClosed(AutoTransformDialog* dialog)
{
    if (activeDialog && activeDialog.data() == dialog) {
        activeDialog.clear();
    }
}

void AutoTransformController::onSelectionChanged(const SelectionChanges& msg)
{
    switch (msg.Type) {
        case SelectionChanges::AddSelection:
        case SelectionChanges::RmvSelection:
        case SelectionChanges::SetSelection:
        case SelectionChanges::ClrSelection:
            break;
        default:
            return;
    }

    if (updating) {
        return;
    }
    updateFromSelection();
}

bool AutoTransformController::collectTargets(
    App::Document* document,
    std::vector<App::DocumentObject*>& targets
)
{
    targets.clear();
    if (!document) {
        return false;
    }

    const auto selection = Selection().getSelection("*", ResolveMode::NoResolve);
    for (const auto& selected : selection) {
        if (!selected.pDoc || selected.pDoc != document) {
            return false;
        }
        const char* subName = selected.SubName ? selected.SubName : "";
        if (subName[0] != '\0') {
            const std::size_t length = std::strlen(subName);
            if (length == 0 || subName[length - 1] != '.') {
                // A face/edge/vertex selection is not a whole object selection.
                return false;
            }
        }

        App::DocumentObject* object = selected.pResolvedObject ? selected.pResolvedObject
                                                               : selected.pObject;
        if (!object || object->getDocument() != document || !isAutoTransformTarget(object)) {
            return false;
        }
        if (std::find(targets.begin(), targets.end(), object) == targets.end()) {
            targets.push_back(object);
        }
    }

    targets = pruneNestedTargets(targets);
    return true;
}

bool AutoTransformController::openForTargets(
    Gui::Document* guiDoc,
    const std::vector<App::DocumentObject*>& targets
)
{
    if (!guiDoc || !guiDoc->getDocument() || targets.empty() || !Application::Instance) {
        return false;
    }

    ViewProviderDragger* primary = nullptr;
    for (auto* object : targets) {
        auto* vp = dynamic_cast<ViewProviderDragger*>(
            Application::Instance->getViewProvider(object)
        );
        if (vp) {
            primary = vp;
            break;
        }
    }
    if (!primary) {
        return false;
    }

    return primary->startAutoTransform(targets);
}

void AutoTransformController::closeActiveSession()
{
    if (!activeDialog) {
        return;
    }

    QPointer<AutoTransformDialog> dialog = activeDialog;
    activeDialog.clear();
    BoolGuard guard(closingSession);
    closingSession = true;

    auto* vp = dialog->primaryViewProvider();
    Gui::Document* guiDoc = vp ? vp->getDocument() : nullptr;
    if (guiDoc && guiDoc->getDocument() && guiDoc->getEditViewProvider() == vp) {
        guiDoc->resetEdit();
        return;
    }

    if (!Application::Instance || !getMainWindow() || !Control().taskPanel()
        || dialog->getDocumentName().empty()) {
        return;
    }
    App::Document* appDoc = Application::Instance->getDocument(
        dialog->getDocumentName().c_str()
    )
        ? Application::Instance->getDocument(dialog->getDocumentName().c_str())->getDocument()
        : nullptr;
    if (appDoc && Control().activeDialog(appDoc) == dialog.data()) {
        Control().closeDialog(appDoc);
    }
}

void AutoTransformController::onActiveDocumentChanged()
{
    if (updating) {
        return;
    }
    if (activeDialog) {
        auto* newDocument = Application::Instance ? Application::Instance->activeDocument()
                                                  : nullptr;
        if (activeDialog->primaryDocument() != newDocument) {
            updating = true;
            BoolGuard guard(updating);
            closeActiveSession();
        }
    }
    updateFromSelection();
}

void AutoTransformController::updateFromSelection()
{
    if (updating) {
        return;
    }
    updating = true;
    BoolGuard guard(updating);

    if (!Application::Instance || !getMainWindow() || !Control().taskPanel()) {
        return;
    }

    Gui::Document* guiDoc = Application::Instance->activeDocument();
    if (!guiDoc) {
        closeActiveSession();
        return;
    }
    App::Document* appDoc = guiDoc->getDocument();
    if (!appDoc) {
        closeActiveSession();
        return;
    }

    if (App::GetApplication().isRestoring()
        || appDoc->testStatus(App::Document::Restoring)
        || appDoc->testStatus(App::Document::Importing)) {
        return;
    }

    std::vector<App::DocumentObject*> targets;
    if (!collectTargets(appDoc, targets) || targets.empty()) {
        closeActiveSession();
        return;
    }

    ViewProvider* editVp = guiDoc->getEditViewProvider();
    TaskView::TaskDialog* activeTask = Control().activeDialog(appDoc);

    if (activeDialog && activeDialog->primaryDocument() != guiDoc) {
        closeActiveSession();
    }

    if (!activeDialog) {
        if (editVp || activeTask || guiDoc->hasPendingCommand()) {
            // Suspend while a sketch/feature edit, another task dialog, or another command
            // transaction is active.
            return;
        }
        openForTargets(guiDoc, targets);
        return;
    }

    auto* dialog = activeDialog.data();
    if (!dialog) {
        return;
    }
    if (!dialog->primaryViewProvider()) {
        closeActiveSession();
        return;
    }

    if (editVp != dialog->primaryViewProvider() || (activeTask && activeTask != dialog)) {
        closeActiveSession();
        if (!editVp && !activeTask) {
            openForTargets(guiDoc, targets);
        }
        return;
    }

    if (!dialog->hasSameTargets(targets)) {
        auto* primary = dialog->primaryObject();
        if (!primary
            || std::find(targets.begin(), targets.end(), primary) == targets.end()) {
            closeActiveSession();
            openForTargets(guiDoc, targets);
            return;
        }
        dialog->setTargets(targets);
    }
}

#include "moc_AutoTransform.cpp"
