// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Gui/Navigation/RotationCenterResolver.h>

namespace
{
Base::BoundBox3d makeBox(
    double minX,
    double minY,
    double minZ,
    double maxX,
    double maxY,
    double maxZ
)
{
    return Base::BoundBox3d(minX, minY, minZ, maxX, maxY, maxZ);
}
}  // namespace

TEST(RotationCenterResolver, combinesSelectedBoundingBoxes)
{
    const std::vector<Base::BoundBox3d> boxes {
        makeBox(0.0, 0.0, 0.0, 2.0, 2.0, 2.0),
        makeBox(4.0, 2.0, 0.0, 6.0, 4.0, 2.0),
    };

    SbVec3f center;
    ASSERT_TRUE(Gui::RotationCenterResolver::getCombinedCenter(boxes, center));
    EXPECT_FLOAT_EQ(center[0], 3.0F);
    EXPECT_FLOAT_EQ(center[1], 2.0F);
    EXPECT_FLOAT_EQ(center[2], 1.0F);
}

TEST(RotationCenterResolver, ignoresInvalidBoxes)
{
    Base::BoundBox3d voidBox;
    const std::vector<Base::BoundBox3d> boxes {
        voidBox,
        makeBox(-2.0, -4.0, 1.0, 2.0, 4.0, 3.0),
    };

    SbVec3f center;
    ASSERT_TRUE(Gui::RotationCenterResolver::getCombinedCenter(boxes, center));
    EXPECT_FLOAT_EQ(center[0], 0.0F);
    EXPECT_FLOAT_EQ(center[1], 0.0F);
    EXPECT_FLOAT_EQ(center[2], 2.0F);
}

TEST(RotationCenterResolver, returnsFalseWithoutValidBoxes)
{
    const std::vector<Base::BoundBox3d> boxes {Base::BoundBox3d()};

    SbVec3f center;
    EXPECT_FALSE(Gui::RotationCenterResolver::getCombinedCenter(boxes, center));
}
