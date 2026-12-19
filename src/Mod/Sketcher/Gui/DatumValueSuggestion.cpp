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
 *   License along with FreeCAD. If not, see https://www.gnu.org/licenses   *
 *                                                                            *
 ******************************************************************************/

#include "DatumValueSuggestion.h"

#include <algorithm>
#include <cmath>
#include <string>

#include <App/Application.h>
#include <Base/Exception.h>
#include <Base/Parameter.h>
#include <Base/Quantity.h>
#include <Base/Tools.h>
#include <Base/UnitsApi.h>

namespace SketcherGui
{

namespace
{

constexpr double kComparisonEpsilon = 1e-12;
constexpr int kMaxSignificantDigits = 15;

double relativeError(double actual, double suggested)
{
    if (actual == 0.0) {
        return std::abs(suggested);
    }
    return std::abs(suggested - actual) / std::abs(actual);
}

double roundToSignificantDigits(double value, int digits)
{
    if (!std::isfinite(value) || value == 0.0) {
        return value;
    }

    const double magnitude = std::floor(std::log10(std::abs(value)));
    const double scale = std::pow(10.0, magnitude - (digits - 1));
    if (!std::isfinite(scale) || scale == 0.0) {
        return value;
    }

    const double rounded = std::round(value / scale) * scale;
    return std::isfinite(rounded) ? rounded : value;
}

double roundLengthValue(double value, const DatumRoundingOptions& options)
{
    if (!std::isfinite(value) || value == 0.0 || options.maxRelativeError <= 0.0) {
        return value;
    }

    // Lengths are stored in millimetres internally, but users expect rounded values
    // in the unit shown by the current unit schema (for example inches).
    double schemaFactor = 1.0;
    try {
        const Base::Quantity quantity(value, Base::Unit::Length);
        std::string unitString;
        double factor = 1.0;
        Base::UnitsApi::schemaTranslate(quantity, factor, unitString);
        if (std::isfinite(factor) && factor > kComparisonEpsilon) {
            schemaFactor = factor;
        }
    }
    catch (const Base::Exception&) {
        schemaFactor = 1.0;
    }

    const double displayValue = value / schemaFactor;
    double roundedDisplay = displayValue;
    for (int digits = 1; digits <= kMaxSignificantDigits; ++digits) {
        const double candidate = roundToSignificantDigits(displayValue, digits);
        if (!std::isfinite(candidate)) {
            break;
        }
        roundedDisplay = candidate;
        if (candidate != 0.0
            && relativeError(displayValue, candidate)
                <= options.maxRelativeError + kComparisonEpsilon) {
            break;
        }
    }

    const double rounded = roundedDisplay * schemaFactor;
    if (!std::isfinite(rounded) || rounded == 0.0) {
        return value;
    }
    if ((value > 0.0 && rounded <= 0.0) || (value < 0.0 && rounded >= 0.0)) {
        return value;
    }
    return rounded;
}

double roundAngleValue(double value, const DatumRoundingOptions& options)
{
    if (!std::isfinite(value) || value == 0.0) {
        return value;
    }

    const double degrees = Base::toDegrees<double>(value);
    const double sign = degrees < 0.0 ? -1.0 : 1.0;
    const double magnitude = std::abs(degrees);

    double roundedMagnitude = magnitude;
    const double tolerance = std::max(0.0, options.angleCommonToleranceDeg);
    const double commonAngle = std::round(magnitude / 15.0) * 15.0;

    if (tolerance > 0.0 && commonAngle > 0.0
        && std::abs(magnitude - commonAngle) <= tolerance + kComparisonEpsilon) {
        roundedMagnitude = commonAngle;
    }
    else {
        double step = options.angleRoundingStepDeg;
        if (!std::isfinite(step) || step <= 0.0) {
            step = 1.0;
        }
        roundedMagnitude = std::round(magnitude / step) * step;
    }

    // A non-zero angle must never be rounded to zero as that can create degenerate geometry.
    if (roundedMagnitude <= 0.0 && magnitude > 0.0) {
        return value;
    }

    return Base::toRadians<double>(sign * roundedMagnitude);
}

}  // namespace

DatumRoundingOptions getDatumRoundingOptions()
{
    DatumRoundingOptions options;

    ParameterGrp::handle hGrp = App::GetApplication().GetParameterGroupByPath(
        "User parameter:BaseApp/Preferences/Mod/Sketcher/dimensioning"
    );

    options.enabled = hGrp->GetBool("DatumRoundingEnabled", true);
    const double maxErrorPercent = hGrp->GetFloat("DatumRoundingMaxErrorPercent", 10.0);
    options.maxRelativeError = std::clamp(maxErrorPercent / 100.0, 0.0, 1.0);
    options.angleCommonToleranceDeg
        = hGrp->GetFloat("DatumAngleCommonToleranceDeg", 3.0);
    options.angleRoundingStepDeg = hGrp->GetFloat("DatumAngleRoundingStepDeg", 1.0);

    return options;
}

std::optional<double> suggestDatumValue(
    const Sketcher::Constraint& constraint,
    const DatumRoundingOptions& options
)
{
    if (!options.enabled || !constraint.isDriving) {
        return std::nullopt;
    }

    const double actual = constraint.getValue();
    if (!std::isfinite(actual) || actual == 0.0) {
        return std::nullopt;
    }

    double suggested = actual;
    switch (constraint.Type) {
        case Sketcher::Distance:
        case Sketcher::DistanceX:
        case Sketcher::DistanceY:
        case Sketcher::Radius:
        case Sketcher::Diameter:
            suggested = roundLengthValue(actual, options);
            break;
        case Sketcher::Angle:
            suggested = roundAngleValue(actual, options);
            break;
        default:
            // Weight, SnellsLaw and non-dimensional constraints keep their measured value.
            return std::nullopt;
    }

    if (!std::isfinite(suggested) || suggested == 0.0) {
        return std::nullopt;
    }

    const double scale = std::max(std::abs(actual), std::abs(suggested));
    if (std::abs(suggested - actual) <= kComparisonEpsilon * scale) {
        return std::nullopt;
    }

    return suggested;
}

std::optional<double> suggestDatumValue(const Sketcher::Constraint& constraint)
{
    return suggestDatumValue(constraint, getDatumRoundingOptions());
}

}  // namespace SketcherGui
