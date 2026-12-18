# -*- coding: utf-8 -*-
"""Generate the FreeCAD Lite project templates.

Run with the lite FreeCADCmd:
  /opt/freecad-lite/bin/FreeCADCmd tools/lite/make_templates.py [output_dir]
"""

import os
import sys

import FreeCAD as App
import Part
import Sketcher


def out_dir():
    env_dir = os.environ.get("FREECAD_LITE_TEMPLATES_DIR")
    if env_dir:
        return os.path.abspath(env_dir)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")


def make_part_template(target):
    doc = App.newDocument("朱雀_零件模板")
    part = doc.addObject("App::Part", "PartDef")
    part.Label = "零件定义"
    body = doc.addObject("PartDesign::Body", "零件")
    body.Label = "零件"
    part.addObject(body)
    sheet = doc.addObject("Spreadsheet::Sheet", "参数")
    sheet.set("A1", "参数名称")
    sheet.set("B1", "值")
    sheet.set("C1", "单位")
    sheet.set("D1", "别名")
    rows = [
        ("板厚", "3", "mm", "thickness"),
        ("孔径", "3.2", "mm", "hole_dia"),
        ("长度", "60", "mm", "length"),
        ("宽度", "40", "mm", "width"),
    ]
    for i, (name, value, unit, alias) in enumerate(rows, start=2):
        sheet.set(f"A{i}", name)
        sheet.set(f"B{i}", value)
        sheet.set(f"C{i}", unit)
        sheet.set(f"D{i}", alias)
        sheet.setAlias(f"B{i}", alias)
    doc.recompute()
    doc.saveAs(target)
    App.closeDocument(doc.Name)


def make_parametric_template(target):
    doc = App.newDocument("朱雀_参数化模板")
    part = doc.addObject("App::Part", "PartDef")
    part.Label = "零件定义"
    body = doc.addObject("PartDesign::Body", "零件")
    sheet = doc.addObject("Spreadsheet::Sheet", "参数")
    sheet.set("A1", "参数名称")
    sheet.set("B1", "值")
    sheet.set("C1", "说明")
    rows = [
        ("part_length", "60 mm", "长度（草图自动联动）"),
        ("part_width", "40 mm", "宽度（草图自动联动）"),
        ("board_thickness", "3 mm", "板厚"),
        ("hole_dia", "3.2 mm", "螺丝过孔"),
        ("part_height", "8 mm", "厚度"),
    ]
    for i, (alias, value, note) in enumerate(rows, start=2):
        sheet.set(f"A{i}", alias)
        sheet.set(f"B{i}", value)
        sheet.set(f"C{i}", note)
        sheet.setAlias(f"B{i}", alias)

    sketch = body.newObject("Sketcher::SketchObject", "草图")
    sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    sketch.MapMode = "FlatFace"
    pts = [
        App.Vector(0, 0, 0),
        App.Vector(60, 0, 0),
        App.Vector(60, 40, 0),
        App.Vector(0, 40, 0),
    ]
    for i in range(4):
        sketch.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]), False)
    constraints = [Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1) for i in range(4)]
    constraints += [
        Sketcher.Constraint("Horizontal", 0),
        Sketcher.Constraint("Horizontal", 2),
        Sketcher.Constraint("Vertical", 1),
        Sketcher.Constraint("Vertical", 3),
        Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 60.0),
        Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 40.0),
        Sketcher.Constraint("DistanceX", -1, 1, 0, 1, 0.0),
        Sketcher.Constraint("DistanceY", -1, 1, 0, 1, 0.0),
    ]
    sketch.addConstraint(constraints)
    sketch.setExpression("Constraints[8]", "<<参数>>.part_length")
    sketch.setExpression("Constraints[9]", "<<参数>>.part_width")
    part.addObject(body)
    doc.recompute()
    doc.saveAs(target)
    App.closeDocument(doc.Name)


def make_assembly_template(target):
    doc = App.newDocument("朱雀_装配体模板")
    assembly = doc.addObject("Assembly::AssemblyObject", "装配体")
    part = doc.addObject("App::Part", "PartDef")
    part.Label = "示例零件定义"
    body = doc.addObject("PartDesign::Body", "Body")
    part.addObject(body)
    link = assembly.newObject("App::Link", "PartInstance")
    link.Label = "示例零件实例"
    link.LinkedObject = part
    link.Placement = App.Placement()
    doc.recompute()
    doc.saveAs(target)
    App.closeDocument(doc.Name)


def main():
    target_dir = out_dir()
    os.makedirs(target_dir, exist_ok=True)
    make_part_template(os.path.join(target_dir, "朱雀_零件模板.FCStd"))
    make_parametric_template(os.path.join(target_dir, "朱雀_参数化模板.FCStd"))
    make_assembly_template(os.path.join(target_dir, "朱雀_装配体模板.FCStd"))
    print("Templates generated in", target_dir)


main()
