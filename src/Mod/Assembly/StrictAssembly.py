# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD contributors
# SPDX-FileNotice: Part of the FreeCAD project.

"""Strict part/assembly model helpers and legacy model converter.

Strict model rules
------------------
* A plain ``App::Part`` contains solid entities only (``Part::Feature``, imported STEP
  shapes, or ``PartDesign::Body``). Nested parts, assemblies, links and generic groups are
  rejected. Independent parts have an editable placement; a root-level part still
  referenced by a legacy ``App::Link`` keeps the fixed identity definition origin.
* An assembly (``Assembly::AssemblyObject``) may directly contain independent plain
  ``App::Part`` copies, legacy ``App::Link`` instances referencing plain ``App::Part``
  definitions, sub-assembly instances (``Assembly::AssemblyObject`` /
  ``Assembly::AssemblyLink``), and system objects such as joint/view groups. Bare geometry
  is rejected.
* Part-copy, part-instance and sub-assembly placements are local to their parent assembly.
  World placements are computed by multiplying the placement chain from the root assembly,
  whose own placement is fixed to Identity.

The converter reads legacy models with strict mode temporarily disabled, disassembles
their container/part hierarchy, splits multi-solid shapes into one entity per solid,
normalizes part origins, creates ``App::Link`` instances with local placements, rebuilds
sub-assemblies and joints, and validates geometry and (optionally) solver stability.
"""

import math
import os
import shutil

import FreeCAD as App
import Part


STRICT_PREF_GROUP = "User parameter:BaseApp/Preferences/Mod/Part"
ASM_PREF_GROUP = "User parameter:BaseApp/Preferences/Mod/Assembly"


def is_strict_mode():
    return App.ParamGet(STRICT_PREF_GROUP).GetBool("StrictAssembly", True)


def set_strict_mode(enabled):
    App.ParamGet(STRICT_PREF_GROUP).SetBool("StrictAssembly", bool(enabled))


def _placement_of(obj):
    try:
        plc = obj.Placement
        if plc is not None:
            return App.Placement(plc)
    except Exception:
        pass
    return App.Placement()


def _is_derived(obj, type_name):
    try:
        return obj.isDerivedFrom(type_name)
    except Exception:
        return False


def _is_container_part(obj):
    """Return True for a legacy App::Part that wraps parts/sub-assemblies/links."""
    if obj is None:
        return False
    if obj.TypeId in ("Assembly::AssemblyObject", "Assembly::AssemblyLink"):
        return True
    if obj.TypeId != "App::Part":
        return False
    for child in getattr(obj, "Group", []) or []:
        if child.TypeId in (
            "App::Part",
            "Assembly::AssemblyObject",
            "Assembly::AssemblyLink",
            "App::Link",
            "App::DocumentObjectGroup",
        ) or _is_derived(child, "App::DocumentObjectGroup"):
            return True
    return False


def _children(obj):
    try:
        return list(obj.Group)
    except Exception:
        return []


def _descendants_structural(root):
    """Depth-first walk of assembly/part structure (does not enter entities/bodies)."""
    result = []
    seen = set()

    def walk(obj):
        if obj is None or obj.Name in seen:
            return
        seen.add(obj.Name)
        result.append(obj)
        if obj.TypeId == "App::Part":
            if _is_container_part(obj):
                for child in _children(obj):
                    walk(child)
            return
        if obj.TypeId in ("Assembly::AssemblyObject", "Assembly::AssemblyLink"):
            for child in _children(obj):
                walk(child)
            return
        if _is_derived(obj, "App::DocumentObjectGroup"):
            for child in _children(obj):
                walk(child)

    walk(root)
    return result


def _build_parent_and_world(root):
    structural = _descendants_structural(root)
    structural_names = {o.Name for o in structural}
    parent = {}
    for obj in structural:
        for child in _children(obj):
            if child and child.Name in structural_names:
                parent.setdefault(child.Name, obj)

    world_cache = {}

    def world(obj):
        if obj is None:
            return App.Placement()
        if obj.Name in world_cache:
            return world_cache[obj.Name]
        if obj == root:
            plc = _placement_of(obj)
        else:
            p = parent.get(obj.Name)
            plc = world(p) * _placement_of(obj) if p is not None else _placement_of(obj)
        world_cache[obj.Name] = plc
        return plc

    return structural, parent, world


def _collect_geometric_sources(old_part):
    """Return (source_object, shape, local_placement) for effective part entities.

    A legacy embedded part often stores both a body and its BaseFeature/source shape.
    The body is the effective entity; source features referenced as Base/Tool or by a
    Body's BaseFeature are skipped so geometry is not duplicated.
    """
    children = list(getattr(old_part, "Group", []) or [])
    bodies = [c for c in children if _is_derived(c, "PartDesign::Body")]
    consumed = set()

    for body in bodies:
        base = getattr(body, "BaseFeature", None)
        if base is not None:
            consumed.add(base.Name)
        tip = getattr(body, "Tip", None)
        # Features inside a Body are not direct part children, but keep the check harmlessly.
        if tip is not None:
            consumed.add(tip.Name)

    for child in children:
        for prop_name in ("Base", "Tool"):
            try:
                ref = getattr(child, prop_name, None)
            except Exception:
                ref = None
            if ref is not None:
                consumed.add(ref.Name)
        try:
            shapes = getattr(child, "Shapes", None)
        except Exception:
            shapes = None
        if shapes:
            for ref in shapes:
                if ref is not None:
                    consumed.add(ref.Name)

    sources = []
    for child in children:
        if child in bodies:
            sources.append(child)
        elif (
            _is_derived(child, "Part::Feature")
            and not _is_derived(child, "Part::Datum")
            and not _is_derived(child, "PartDesign::Feature")
            and child.Name not in consumed
        ):
            sources.append(child)
    return sources


def _split_shape_pieces(shape):
    if shape is None or shape.isNull():
        return []
    solids = list(shape.Solids)
    if len(solids) > 1:
        return [s.copy() for s in solids]
    if len(solids) == 1:
        return [shape.copy()] if shape.ShapeType == "Solid" else [solids[0].copy()]
    return [shape.copy()]


def _shape_signature(shape, world_plc=None):
    bb = shape.BoundBox
    vol = shape.Volume
    com = App.Vector(shape.CenterOfGravity)
    if world_plc is not None:
        com = world_plc.multVec(com)
        # Transform bbox corners to get a stable comparison between old and new worlds.
        mat = world_plc.toMatrix()
        corners = []
        for x in (bb.XMin, bb.XMax):
            for y in (bb.YMin, bb.YMax):
                for z in (bb.ZMin, bb.ZMax):
                    corners.append(mat.multVec(App.Vector(x, y, z)))
        xs = [p.x for p in corners]
        ys = [p.y for p in corners]
        zs = [p.z for p in corners]
        bb_world = (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))
    else:
        bb_world = (bb.XMin, bb.XMax, bb.YMin, bb.YMax, bb.ZMin, bb.ZMax)
    return {
        "volume": vol,
        "area": shape.Area,
        "com": com,
        "bbox": bb_world,
        "placement": App.Placement(world_plc) if world_plc is not None else App.Placement(),
    }


def _max_diff(sig_a, sig_b):
    diff = {
        "volume": abs(sig_a["volume"] - sig_b["volume"]),
        "area": abs(sig_a["area"] - sig_b["area"]),
        "com": (sig_a["com"] - sig_b["com"]).Length,
        "bbox": max(abs(a - b) for a, b in zip(sig_a["bbox"], sig_b["bbox"])),
    }
    return diff


def _collect_joint_references(joints):
    ref_names = ("Reference1", "Reference2")
    refs = []
    for joint in joints:
        for name in ref_names:
            if hasattr(joint, name):
                try:
                    value = getattr(joint, name)
                except Exception:
                    value = None
                if value and value[0] is not None:
                    refs.append(value[0])
        if hasattr(joint, "ObjectToGround"):
            try:
                ref = joint.ObjectToGround
            except Exception:
                ref = None
            if ref is not None:
                refs.append(ref)
    return refs


def _copy_joint(src_joint, target_doc, target_jg, mapping):
    import JointObject

    def resolve_ref(old_obj, attr):
        new_obj = mapping.get(old_obj.Name)
        if new_obj is None:
            raise RuntimeError(
                "关节 %s 的 %s 引用了无法映射的对象 %s"
                % (src_joint.Name, attr, old_obj.Name)
            )
        return new_obj

    def resolve_ground():
        try:
            old_ground = src_joint.ObjectToGround
        except Exception:
            old_ground = None
        if old_ground is None:
            return None
        return resolve_ref(old_ground, "ObjectToGround")

    if hasattr(src_joint, "ObjectToGround"):
        new_joint = target_jg.newObject("App::FeaturePython", src_joint.Name)
        new_joint.Label = src_joint.Label
        ground = resolve_ground()
        if ground is not None:
            JointObject.GroundedJoint(new_joint, ground)
        return new_joint

    joint_type = getattr(src_joint, "JointType", "Fixed")
    try:
        type_index = list(JointObject.JointTypes).index(joint_type)
    except ValueError:
        type_index = 0
    new_joint = target_jg.newObject("App::FeaturePython", src_joint.Name)
    JointObject.Joint(new_joint, type_index)
    new_joint.Label = src_joint.Label

    skip = {
        "Proxy",
        "ExpressionEngine",
        "Label",
        "Label2",
        "Reference1",
        "Reference2",
        "ObjectToGround",
    }
    for prop in src_joint.PropertiesList:
        if prop in skip:
            continue
        try:
            value = getattr(src_joint, prop)
        except Exception:
            continue
        try:
            setattr(new_joint, prop, value)
        except Exception:
            pass

    for name in ("Reference1", "Reference2"):
        if not hasattr(src_joint, name):
            continue
        try:
            value = getattr(src_joint, name)
        except Exception:
            value = None
        if not value or value[0] is None:
            continue
        old_obj, old_subs = value[0], value[1]
        new_obj = resolve_ref(old_obj, name)
        setattr(new_joint, name, (new_obj, list(old_subs)))
    return new_joint

def convert_document(
    source_doc,
    target_doc_name="StrictAssembly",
    root_name=None,
    report=None,
):
    """Convert an open legacy document into a new strict document.

    Strict mode is expected to be enabled while the target document is built.
    Returns ``(target_doc, report_dict)``.
    """
    if report is None:
        report = {}
    report.setdefault("warnings", [])
    report.setdefault("entities", {})
    report.setdefault("rigid_units", [])
    report.setdefault("joints", [])

    root = None
    if root_name:
        root = source_doc.getObject(root_name)
    if root is None:
        asms = [
            o
            for o in source_doc.Objects
            if o.TypeId == "Assembly::AssemblyObject"
        ]
        # Prefer the root that is not contained in another assembly/part group.
        parents = set()
        for o in source_doc.Objects:
            for c in _children(o):
                if c is not None:
                    parents.add(c.Name)
        roots = [o for o in asms if o.Name not in parents]
        if roots:
            root = max(roots, key=lambda o: len(_descendants_structural(o)))
        elif asms:
            root = max(asms, key=lambda o: len(_descendants_structural(o)))
    if root is None:
        raise RuntimeError("源文档里找不到 Assembly::AssemblyObject 根装配体")

    structural, parent, world_of = _build_parent_and_world(root)
    structural_set = {o.Name for o in structural}

    # Legacy joints and their referenced rigid containers.
    old_joint_groups = [
        o for o in structural if o.TypeId == "Assembly::JointGroup"
    ]
    old_joints = []
    for jg in old_joint_groups:
        old_joints.extend(list(getattr(jg, "Group", []) or []))
    ref_objects = _collect_joint_references(old_joints)

    rigid_units = []
    seen_rigid = set()
    for ref in ref_objects:
        if ref is None or ref.Name not in structural_set:
            continue
        if ref == root:
            continue
        if _is_container_part(ref) and ref.Name not in seen_rigid:
            rigid_units.append(ref)
            seen_rigid.add(ref.Name)

    leaf_parts = [
        o
        for o in structural
        if o.TypeId == "App::Part" and not _is_container_part(o)
    ]

    # Bare geometry objects directly placed in structural containers/assemblies.
    bare_geometry = []
    for obj in structural:
        if obj == root:
            continue
        # We only inspect direct members of structural containers.
        if obj.TypeId == "App::Part" or _is_container_part(obj):
            continue
        if obj.TypeId in ("Assembly::AssemblyObject", "Assembly::AssemblyLink"):
            continue
        parent_obj = parent.get(obj.Name)
        if parent_obj is None or parent_obj.Name not in structural_set:
            continue
        if parent_obj.TypeId == "App::Part" and not _is_container_part(parent_obj):
            continue
        if _is_derived(obj, "Part::Feature") or _is_derived(obj, "PartDesign::Body"):
            if not _is_derived(obj, "Part::Datum"):
                bare_geometry.append(obj)

    # Also handle direct children not reached because bare objects may not recurse;
    # inspect direct children of all structural containers for geometry objects.
    for container in structural:
        if container.TypeId == "App::Part" and not _is_container_part(container):
            continue
        for child in _children(container):
            if child is None:
                continue
            if child.TypeId in ("App::Part", "Assembly::AssemblyObject", "Assembly::AssemblyLink"):
                continue
            if _is_derived(child, "Part::Feature") or _is_derived(child, "PartDesign::Body"):
                if not _is_derived(child, "Part::Datum") and child not in bare_geometry:
                    bare_geometry.append(child)

    def owner_for(old_obj):
        p = parent.get(old_obj.Name)
        while p is not None:
            if p.Name in seen_rigid:
                return p
            p = parent.get(p.Name)
        return root

    if target_doc_name in App.listDocuments():
        App.closeDocument(target_doc_name)
    target = App.newDocument(target_doc_name)

    # Create new root with fixed identity origin.
    new_root = target.addObject("Assembly::AssemblyObject", "RootAssembly")
    new_root.Label = root.Label

    new_units = {}
    for old_unit in rigid_units:
        sub_name = "Sub_" + old_unit.Name
        sub = new_root.newObject("Assembly::AssemblyObject", sub_name)
        sub.Label = old_unit.Label
        sub.Placement = world_of(old_unit)
        new_units[old_unit.Name] = sub
        report.setdefault("rigid_units", []).append(
            {
                "old": old_unit.Name,
                "new": sub.Name,
                "label": sub.Label,
                "placement": tuple(sub.Placement.Base),
            }
        )

    mapping = {root.Name: new_root}
    mapping.update({old_name: obj for old_name, obj in new_units.items()})

    # Helper that creates a strict part definition and a link instance.
    def create_part_and_instance(old_obj, owner_old, sources, default_label):
        owner_new = new_units.get(owner_old.Name, new_root)
        owner_world = world_of(owner_old) if owner_old != root else world_of(root)

        def_name = old_obj.Name if old_obj.Name else default_label
        part = target.addObject("App::Part", def_name)
        part.Label = getattr(old_obj, "Label", default_label)
        try:
            old_type = getattr(old_obj, "Type", None)
            if old_type:
                part.Type = old_type
        except Exception:
            pass

        # Instance placement is local to its owning assembly level.
        old_obj_world = world_of(old_obj)
        link = owner_new.newObject("App::Link", def_name + "_Inst")
        link.Label = getattr(old_obj, "Label", default_label)
        link.LinkedObject = part
        link.Placement = owner_world.inverse() * old_obj_world
        mapping[old_obj.Name] = link

        entity_index = 0
        for source in sources:
            shape = getattr(source, "Shape", None)
            if shape is None or shape.isNull():
                continue
            # For a bare geometry object wrapped into a part definition, the old object's
            # Placement is the instance placement (already used by the link), not an internal
            # entity placement.  Part::Feature.Shape keeps a copy of the object placement;
            # always strip it so the geometry stored in the entity is purely local.
            if source == old_obj:
                local_plc = App.Placement()
            else:
                local_plc = _placement_of(source)
            shape = shape.copy()
            shape.Placement = App.Placement()
            pieces = _split_shape_pieces(shape)
            for piece in pieces:
                entity_index += 1
                entity_name = source.Name if len(pieces) == 1 else "%s_%d" % (source.Name, entity_index)
                if not entity_name or not entity_name[0].isalpha():
                    entity_name = "E_" + entity_name
                entity = target.addObject("Part::Feature", entity_name)
                entity.Label = (
                    getattr(source, "Label", entity_name)
                    if len(pieces) == 1
                    else "%s_实体%d" % (getattr(source, "Label", entity_name), entity_index)
                )
                entity.Shape = piece.copy()
                entity.Placement = local_plc
                part.addObject(entity)

                old_world_plc = old_obj_world * local_plc
                expected = _shape_signature(piece, old_world_plc)
                report["entities"][entity.Name] = {
                    "old_part": old_obj.Name,
                    "old_source": source.Name,
                    "owner": owner_new.Name,
                    "link": link.Name,
                    "part_def": part.Name,
                    "world_placement": old_world_plc,
                    "expected": expected,
                }
        return link

    # Leaf part definitions.
    for old_part in leaf_parts:
        sources = _collect_geometric_sources(old_part)
        if not sources:
            report["warnings"].append("零件 %s 没有可转换的实体，跳过" % old_part.Name)
            continue
        owner_old = owner_for(old_part)
        create_part_and_instance(old_part, owner_old, sources, old_part.Label)

    # Bare geometry (e.g. old embed assembly) wrapped into single-entity part definitions.
    for old_feat in bare_geometry:
        owner_old = owner_for(old_feat)
        create_part_and_instance(old_feat, owner_old, [old_feat], old_feat.Label)

    # Rebuild joints in the new root.
    new_jg = new_root.newObject("Assembly::JointGroup", "Joints")
    for old_joint in old_joints:
        _copy_joint(old_joint, target, new_jg, mapping)
        report["joints"].append(old_joint.Name)

    target.recompute()
    return target, report


def validate_conversion(target_doc, root_obj, report):
    """Validate entity geometry/poses in the converted document and return a report."""
    max_volume = 0.0
    max_area = 0.0
    max_com = 0.0
    max_bbox = 0.0
    max_placement = 0.0
    errors = []

    for entity_name, info in report["entities"].items():
        entity = target_doc.getObject(entity_name)
        if entity is None:
            errors.append("缺少实体: %s" % entity_name)
            continue
        link = target_doc.getObject(info["link"])
        owner = target_doc.getObject(info["owner"])
        if link is None or owner is None:
            errors.append("实体 %s 缺少所属实例" % entity_name)
            continue
        if owner == root_obj:
            path = "%s.%s" % (link.Name, entity.Name)
        else:
            path = "%s.%s.%s" % (owner.Name, link.Name, entity.Name)
        actual_plc = root_obj.getPlacementOf(path)
        expected = info["expected"]
        sig = _shape_signature(entity.Shape, actual_plc)
        diff = _max_diff(expected, sig)
        max_volume = max(max_volume, diff["volume"])
        max_area = max(max_area, diff["area"])
        max_com = max(max_com, diff["com"])
        max_bbox = max(max_bbox, diff["bbox"])
        plc_diff = max(
            (expected["placement"].Base - actual_plc.Base).Length,
            (expected["placement"].Rotation.Axis - actual_plc.Rotation.Axis).Length,
            abs(expected["placement"].Rotation.Angle - actual_plc.Rotation.Angle),
        )
        max_placement = max(max_placement, plc_diff)
        entity_max = max(diff.values())
        if entity_max > 1e-5 or plc_diff > 1e-5:
            errors.append(
                "实体 %s 几何/位姿不一致: %s placement_diff=%.3g"
                % (entity_name, diff, plc_diff)
            )

    summary = {
        "entity_count": len(report["entities"]),
        "max_volume_diff": max_volume,
        "max_area_diff": max_area,
        "max_com_diff": max_com,
        "max_bbox_diff": max_bbox,
        "max_placement_diff": max_placement,
        "errors": errors,
    }
    report["validation"] = summary
    return summary


def convert_assembly_file(
    source_path,
    target_path,
    root_name=None,
    report_path=None,
    keep_source_open=False,
    validation=True,
    solve_check=True,
):
    """Convert a legacy FCStd file into a strict-model FCStd file."""
    old_strict = is_strict_mode()
    asm_prefs = App.ParamGet(ASM_PREF_GROUP)
    old_solve_on_recompute = asm_prefs.GetBool("SolveOnRecompute", True)
    source_doc = None
    target_doc = None

    report = {"source": source_path, "target": target_path}
    set_strict_mode(False)
    try:
        source_doc = App.openDocument(source_path)
        set_strict_mode(True)
        asm_prefs.SetBool("SolveOnRecompute", False)
        try:
            target_doc, report = convert_document(
                source_doc, target_doc_name="StrictAssembly", root_name=root_name, report=report
            )
            if validation:
                summary = validate_conversion(target_doc, target_doc.getObject("RootAssembly"), report)
                if summary["errors"]:
                    raise RuntimeError(
                        "转换几何校验失败: %s" % "; ".join(summary["errors"][:5])
                    )
            if solve_check:
                asm_prefs.SetBool("SolveOnRecompute", True)
                root = target_doc.getObject("RootAssembly")
                before = {}
                for obj in root.Group:
                    if hasattr(obj, "Placement") and obj.TypeId != "Assembly::JointGroup":
                        before[obj.Name] = App.Placement(obj.Placement)
                ret = root.solve()
                report["solve_result"] = ret
                max_move = 0.0
                for name, plc in before.items():
                    obj = target_doc.getObject(name)
                    if obj is not None and hasattr(obj, "Placement"):
                        max_move = max(max_move, (obj.Placement.Base - plc.Base).Length)
                report["solve_max_initial_move"] = max_move
                if ret != 0:
                    raise RuntimeError("转换后装配体求解失败: solve()=%s" % ret)
                if max_move > 1e-5:
                    raise RuntimeError("转换后初始求解移动了零件: %.6g mm" % max_move)
            target_doc.saveAs(target_path)
        finally:
            asm_prefs.SetBool("SolveOnRecompute", old_solve_on_recompute)
            if report_path:
                _write_report(report_path, report)
            if target_doc is not None and not keep_source_open:
                App.closeDocument(target_doc.Name)
                target_doc = None
            if source_doc is not None and not keep_source_open:
                App.closeDocument(source_doc.Name)
                source_doc = None
        return report
    finally:
        set_strict_mode(old_strict)


def _write_report(path, report):
    lines = []
    lines.append("=== 严格零件/装配模型转换报告 ===")
    lines.append("源文件: %s" % report.get("source", ""))
    lines.append("目标文件: %s" % report.get("target", ""))
    lines.append("零件实例/实体数: %d" % len(report.get("entities", {})))
    lines.append("子装配体数: %d" % len(report.get("rigid_units", [])))
    lines.append("关节数: %d" % len(report.get("joints", [])))
    if "validation" in report:
        v = report["validation"]
        lines.append("--- 几何校验 ---")
        lines.append("最大体积差: %.3g mm^3" % v["max_volume_diff"])
        lines.append("最大表面积差: %.3g mm^2" % v["max_area_diff"])
        lines.append("最大质心差: %.3g mm" % v["max_com_diff"])
        lines.append("最大包围盒差: %.3g mm" % v["max_bbox_diff"])
        lines.append("最大位姿差: %.3g" % v["max_placement_diff"])
        lines.append("校验错误数: %d" % len(v["errors"]))
        for err in v["errors"]:
            lines.append("  ERROR: " + err)
    if "solve_result" in report:
        lines.append("--- 求解校验 ---")
        lines.append("root.solve() 返回: %s" % report["solve_result"])
        lines.append("初始求解最大移动: %.3g mm" % report.get("solve_max_initial_move", 0.0))
    if report.get("warnings"):
        lines.append("--- 提示 ---")
        lines.extend("  WARN: " + w for w in report["warnings"])
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
