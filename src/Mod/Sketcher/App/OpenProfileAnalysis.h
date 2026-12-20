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
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of           *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                      *
 *   See the GNU Lesser General Public License for more details.              *
 *                                                                            *
 *   You should have received a copy of the GNU Lesser General Public         *
 *   License along with FreeCAD. If not, see https://www.gnu.org/licenses     *
 *                                                                            *
 ******************************************************************************/

#pragma once

#include <set>
#include <vector>

#include <Precision.hxx>

#include <Base/Vector3D.h>

#include <Mod/Sketcher/SketcherGlobal.h>

#include "GeoList.h"


namespace Sketcher
{

/** @brief Result of analysing open endpoints and unclosed profile curves in a sketch.
 *
 *  openVertices contains the positions of vertices whose incident open-curve ends do not add up
 *  to two (dangling endpoints and branching vertices).
 *
 *  openCurveGeoIds contains the GeoIds of open curves which do not belong to a closed loop of
 *  connected curves (for example a dangling line, a bridge between two loops, or a chain with a
 *  gap). Curves which are part of a closed loop within a larger branched shape are not included.
 */
struct OpenProfileResult
{
    std::vector<Base::Vector3d> openVertices;
    std::set<int> openCurveGeoIds;

    bool isEmpty() const
    {
        return openVertices.empty() && openCurveGeoIds.empty();
    }
};

/** @brief Lightweight analyser for open endpoints and unclosed profiles.
 *
 *  This analyser works directly on solved geometry (a GeoListFacade) rather than on the OCC
 *  Shape of SketchObject, so that it can be evaluated while editing, including during dragging.
 *  Construction geometry, internal alignment geometry and external geometry are ignored.
 */
class SketcherExport OpenProfileAnalyzer
{
public:
    /// Analyze solved sketch geometry. The default tolerance matches the tolerance used when
    /// building sketch wires, so geometric closure agrees with the resulting sketch Shape.
    static OpenProfileResult analyze(
        const GeoListFacade& geolistfacade,
        double tolerance = Precision::Confusion()
    );
};

}  // namespace Sketcher
