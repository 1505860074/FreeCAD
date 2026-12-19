// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2026                                                    *
 *                                                                         *
 *   This file is part of the FreeCAD CAx development system.              *
 *                                                                         *
 *   This library is free software; you can redistribute it and/or         *
 *   modify it under the terms of the GNU Library General Public           *
 *   License as published by the Free Software Foundation; either          *
 *   version 2 of the License, or (at your option) any later version.      *
 *                                                                         *
 *   This library  is distributed in the hope that it will be useful,      *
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


#include <QAction>
#include <QListWidget>
#include <QTextEdit>
#include <QToolButton>

#include <Base/Console.h>
#include <Base/Interpreter.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <Gui/Selection/Selection.h>
#include <Mod/PartDesign/App/FeatureUnchamfer.h>

#include "ui_TaskUnchamferParameters.h"
#include "TaskUnchamferParameters.h"


using namespace PartDesignGui;
using namespace Gui;

/* TRANSLATOR PartDesignGui::TaskUnchamferParameters */

TaskUnchamferParameters::TaskUnchamferParameters(
    ViewProviderUnchamfer* UnchamferView,
    QWidget* parent
)
    : TaskDressUpParameters(UnchamferView, false, true, false, true, parent)
    , ui(new Ui_TaskUnchamferParameters)
{
    proxy = new QWidget(this);
    ui->setupUi(proxy);
    this->groupLayout()->addWidget(proxy);

    auto* unchamfer = UnchamferView->getObject<PartDesign::Unchamfer>();

    const std::vector<std::string> strings = unchamfer->Base.getSubValues();
    for (const auto& string : strings) {
        ui->listWidgetReferences->addItem(QString::fromStdString(string));
    }

    // clang-format off
    connect(ui->buttonRefSel, &QToolButton::toggled,
            this, &TaskUnchamferParameters::onButtonRefSel);

    createDeleteAction(ui->listWidgetReferences);
    connect(deleteAction, &QAction::triggered, this, &TaskUnchamferParameters::onRefDeleted);

    connect(ui->listWidgetReferences, &QListWidget::currentItemChanged,
            this, &TaskUnchamferParameters::setSelection);
    connect(ui->listWidgetReferences, &QListWidget::itemClicked,
            this, &TaskUnchamferParameters::setSelection);
    connect(ui->listWidgetReferences, &QListWidget::itemDoubleClicked,
            this, &TaskUnchamferParameters::doubleClicked);
    // clang-format on

    if (strings.empty()) {
        setSelectionMode(refSel);
    }
    else {
        hideOnError();
    }
    updateDetectionInfo();
}

void TaskUnchamferParameters::onSelectionChanged(const Gui::SelectionChanges& msg)
{
    if (msg.Type == Gui::SelectionChanges::AddSelection) {
        if (selectionMode == refSel) {
            referenceSelected(msg, ui->listWidgetReferences);
            updateDetectionInfo();
        }
    }
}

void TaskUnchamferParameters::setButtons(const selectionModes mode)
{
    ui->buttonRefSel->setChecked(mode == refSel);
    ui->buttonRefSel->setText(mode == refSel ? stopSelectionLabel() : startSelectionLabel());
}

void TaskUnchamferParameters::onRefDeleted()
{
    TaskDressUpParameters::deleteRef(ui->listWidgetReferences);
    updateDetectionInfo();
}

void TaskUnchamferParameters::updateDetectionInfo()
{
    auto* unchamfer = getObject<PartDesign::Unchamfer>();
    if (!unchamfer) {
        ui->textEditDetected->clear();
        return;
    }

    QString text;
    if (unchamfer->isError()) {
        text = tr("Detection failed. See the report view for details.");
    }
    else {
        const std::string details = unchamfer->DetectedDetails.getStrValue();
        if (details.empty()) {
            if (unchamfer->Base.getSubValues().empty()) {
                text = tr("Select one or more chamfer faces.");
            }
            else {
                text = tr("No chamfer detected.");
            }
        }
        else {
            const QString type = QString::fromUtf8(unchamfer->DetectedType.getValueAsString());
            text = tr("Type: %1\n%2")
                       .arg(type, QString::fromUtf8(details.c_str()).trimmed());
        }
    }
    ui->textEditDetected->setPlainText(text);
}

TaskUnchamferParameters::~TaskUnchamferParameters()
{
    try {
        Gui::Selection().clearSelection();
        Gui::Selection().rmvSelectionGate();
    }
    catch (const Py::Exception&) {
        Base::PyException e;
        e.reportException();
    }
}

void TaskUnchamferParameters::changeEvent(QEvent* e)
{
    TaskBox::changeEvent(e);
    if (e->type() == QEvent::LanguageChange) {
        ui->retranslateUi(proxy);
        updateDetectionInfo();
    }
}

void TaskUnchamferParameters::apply()
{
    if (ui->listWidgetReferences->count() == 0) {
        std::string text = tr("Empty unchamfer created").toStdString();
        Base::Console().warning("{}\n", text);
    }
}

//**************************************************************************
// TaskDialog
//**************************************************************************

TaskDlgUnchamferParameters::TaskDlgUnchamferParameters(ViewProviderUnchamfer* UnchamferView)
    : TaskDlgDressUpParameters(UnchamferView)
{
    parameter = new TaskUnchamferParameters(UnchamferView);

    Content.push_back(parameter);
    Content.push_back(preview);
}

TaskDlgUnchamferParameters::~TaskDlgUnchamferParameters() = default;

bool TaskDlgUnchamferParameters::accept()
{
    auto obj = getObject();
    if (!obj->isError()) {
        getViewObject()->showPreviousFeature(false);
    }

    return TaskDlgDressUpParameters::accept();
}

#include "moc_TaskUnchamferParameters.cpp"
