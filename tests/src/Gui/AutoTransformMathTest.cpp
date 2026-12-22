// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Gui/AutoTransform.h>

#include <Base/Placement.h>
#include <Base/Rotation.h>
#include <Base/Vector3D.h>

#include <cmath>

namespace
{
constexpr double pi = 3.14159265358979323846;
}

TEST(AutoTransformMath, RotationUsesTemporaryPivot)
{
    const Base::Vector3d pivot {10.0, 0.0, 0.0};
    const Base::Rotation rotation {Base::Vector3d {0.0, 0.0, 1.0}, pi / 2.0};
    const Base::Placement delta = Gui::AutoTransformDialog::makeWorldDelta(
        pivot,
        Base::Vector3d {},
        rotation
    );

    Base::Vector3d mappedPivot;
    delta.multVec(pivot, mappedPivot);
    EXPECT_NEAR(mappedPivot.x, 10.0, 1e-9);
    EXPECT_NEAR(mappedPivot.y, 0.0, 1e-9);
    EXPECT_NEAR(mappedPivot.z, 0.0, 1e-9);

    Base::Vector3d mappedPoint;
    delta.multVec(Base::Vector3d {11.0, 0.0, 0.0}, mappedPoint);
    EXPECT_NEAR(mappedPoint.x, 10.0, 1e-9);
    EXPECT_NEAR(mappedPoint.y, 1.0, 1e-9);
    EXPECT_NEAR(mappedPoint.z, 0.0, 1e-9);
}

TEST(AutoTransformMath, TranslationIsAppliedAfterRotation)
{
    const Base::Vector3d pivot {10.0, 0.0, 0.0};
    const Base::Rotation rotation {Base::Vector3d {0.0, 0.0, 1.0}, pi / 2.0};
    const Base::Placement delta = Gui::AutoTransformDialog::makeWorldDelta(
        pivot,
        Base::Vector3d {0.0, 5.0, 0.0},
        rotation
    );

    Base::Vector3d mapped;
    delta.multVec(Base::Vector3d {11.0, 0.0, 0.0}, mapped);
    EXPECT_NEAR(mapped.x, 10.0, 1e-9);
    EXPECT_NEAR(mapped.y, 6.0, 1e-9);
    EXPECT_NEAR(mapped.z, 0.0, 1e-9);
}

TEST(AutoTransformMath, IdentityDeltaKeepsPlacement)
{
    const Base::Vector3d point {1.5, -2.0, 3.25};
    const Base::Placement delta = Gui::AutoTransformDialog::makeWorldDelta(
        Base::Vector3d {4.0, 5.0, 6.0},
        Base::Vector3d {},
        Base::Rotation {}
    );

    Base::Vector3d mapped;
    delta.multVec(point, mapped);
    EXPECT_NEAR(mapped.x, point.x, 1e-12);
    EXPECT_NEAR(mapped.y, point.y, 1e-12);
    EXPECT_NEAR(mapped.z, point.z, 1e-12);
}

TEST(AutoTransformMath, MultiObjectRotationKeepsRelativeArrangement)
{
    const Base::Vector3d groupPivot {5.0, 0.0, 0.0};
    const Base::Rotation halfTurn {Base::Vector3d {0.0, 0.0, 1.0}, pi};
    const Base::Placement delta = Gui::AutoTransformDialog::makeWorldDelta(
        groupPivot,
        Base::Vector3d {},
        halfTurn
    );

    const Base::Placement firstOld {Base::Vector3d {0.0, 0.0, 0.0}, Base::Rotation {}};
    const Base::Placement secondOld {Base::Vector3d {10.0, 0.0, 0.0}, Base::Rotation {}};
    const Base::Placement firstNew = delta * firstOld;
    const Base::Placement secondNew = delta * secondOld;

    EXPECT_NEAR(firstNew.getPosition().x, 10.0, 1e-9);
    EXPECT_NEAR(secondNew.getPosition().x, 0.0, 1e-9);
    EXPECT_TRUE((firstNew.inverse() * secondNew).isSame(
        firstOld.inverse() * secondOld,
        1e-9
    ));
}
