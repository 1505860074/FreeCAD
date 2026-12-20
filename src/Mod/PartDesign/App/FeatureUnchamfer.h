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


#pragma once

#include <App/PropertyStandard.h>
#include <App/PropertyUnits.h>
#include "FeatureDressUp.h"

namespace PartDesign
{

class PartDesignExport Unchamfer: public DressUp
{
    PROPERTY_HEADER_WITH_OVERRIDE(PartDesign::Unchamfer);

public:
    Unchamfer();

    /// Inferred form of the restored chamfer (Equal distance, Two distances, ...).
    App::PropertyEnumeration DetectedType;
    /// Size along the reference side face of the first restored chamfer face.
    App::PropertyLength DetectedSize;
    /// Size along the second side face (or equivalent second size).
    App::PropertyLength DetectedSize2;
    /// Angle between the chamfer face and the reference side face.
    App::PropertyAngle DetectedAngle;
    /// Human readable detection result, one line per restored face.
    App::PropertyString DetectedDetails;

    App::DocumentObjectExecReturn* execute() override;
    short mustExecute() const override;
    void updatePreviewShape() override;

    const char* getViewProviderName() const override
    {
        return "PartDesignGui::ViewProviderUnchamfer";
    }

private:
    TopoShape refineShapeIfActive(
        const TopoShape& oldShape,
        const RefineErrorPolicy onError = RefineErrorPolicy::Warn
    ) const override;

    /// Tool wedge built by the explicit reconstruction path, used for a lightweight preview.
    Part::TopoShape previewToolShape;
};

}  // namespace PartDesign
