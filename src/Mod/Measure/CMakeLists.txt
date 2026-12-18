# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileNotice: Part of the FreeCAD project.

disable_occt8_deprecation_warnings()

add_subdirectory(App)

set(Measure_Scripts
    Init.py
    MassProperties.py
    UtilsMeasure.py
)

if(BUILD_GUI)
    list(APPEND Measure_Scripts InitGui.py)
endif(BUILD_GUI)
# Lite build: Measure is kept as a backend dependency only; do not build its GUI.

add_custom_target(MeasureScripts ALL
    SOURCES ${Measure_Scripts}
)

fc_target_copy_resource(MeasureScripts
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_BINARY_DIR}/Mod/Measure
    ${Measure_Scripts})

INSTALL(
    FILES
    ${Measure_Scripts}
    DESTINATION
        Mod/Measure
)
