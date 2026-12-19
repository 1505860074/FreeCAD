// SPDX-License-Identifier: LGPL-2.1-or-later
// SPDX-FileCopyrightText: 2026 FreeCAD contributors
// SPDX-FileNotice: Part of the FreeCAD project.

/******************************************************************************
 *                                                                            *
 *   FreeCAD is free software: you can redistribute it and/or modify          *
 *   it under the terms of the GNU Lesser General Public License as           *
 *   published by the Free Software Foundation, either version 2.1            *
 *   of the License, or (at your option) any later version.                   *
 *                                                                            *
 *   FreeCAD is distributed in the hope that it will be useful,               *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of            *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the             *
 *   GNU Lesser General Public License for more details.                     *
 *                                                                            *
 *   You should have received a copy of the GNU Lesser General Public         *
 *   License along with FreeCAD. If not, see https://www.gnu.org/licenses    *
 *                                                                            *
 ******************************************************************************/

#pragma once

#include <optional>

#include <Mod/Sketcher/App/Constraint.h>

namespace SketcherGui
{

struct DatumRoundingOptions
{
    bool enabled = true;
    double maxRelativeError = 0.10;
    double angleCommonToleranceDeg = 3.0;
    double angleRoundingStepDeg = 1.0;
};

DatumRoundingOptions getDatumRoundingOptions();

/// Returns a rounded default value for a newly created driving dimensional constraint.
/// The returned value uses the same internal representation as Constraint::getValue()
/// (millimetres for lengths and radians for angles).
std::optional<double> suggestDatumValue(
    const Sketcher::Constraint& constraint,
    const DatumRoundingOptions& options
);

/// Convenience overload that loads the rounding options from user parameters.
std::optional<double> suggestDatumValue(const Sketcher::Constraint& constraint);

}  // namespace SketcherGui
