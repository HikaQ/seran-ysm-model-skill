"""Read-only inspection of Blockbench JSON and ordinary YSM spec=2 player packs."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_json(data, label):
    if data.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"{label} contains a UTF-8 BOM")
    return json.loads(data.decode("utf-8"))


def relative_name(name):
    if not isinstance(name, str) or not name or "\\" in name or ":" in name:
        raise ValueError(f"Invalid portable pack path {name!r}")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in (".", "..", "") for part in name.split("/")):
        raise ValueError(f"Invalid relative pack path {name!r}")
    return name


def load_pack(path):
    if path.is_dir():
        root = path.resolve()
        if not (root / "ysm.json").is_file():
            raise ValueError("Point directory input at the pack root containing ysm.json")
        files = {}
        for file in sorted(root.rglob("*")):
            if file.is_file():
                if not file.resolve().is_relative_to(root):
                    raise ValueError(f"Linked resource escapes pack directory {file}")
                files[relative_name(file.relative_to(root).as_posix())] = file.read_bytes()
        return files, root.name
    if path.suffix.lower() != ".zip":
        raise ValueError("Supported input is a .bbmodel, ordinary .zip, or pack directory")
    with ZipFile(path) as archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        names = [relative_name(info.filename) for info in infos]
        if len(set(names)) != len(names):
            raise ValueError("ZIP contains duplicate file entries")
        roots = [name for name in names if PurePosixPath(name).name == "ysm.json"]
        if len(roots) != 1:
            raise ValueError(f"Expected one pack manifest in ZIP, found {len(roots)}")
        prefix = roots[0][:-len("ysm.json")]
        outside = [name for name in names if not name.startswith(prefix)]
        if outside:
            raise ValueError(f"ZIP has files outside its pack root {outside[:5]}")
        files = {name[len(prefix):]: archive.read(name) for name in names}
        return files, prefix.rstrip("/") or path.stem


def report_for(path, kind):
    return {"input": str(path.resolve()), "kind": kind, "errors": [], "warnings": []}


def duplicates(values):
    return [name for name, count in Counter(values).items() if count > 1]


def check_parents(parents, report, label):
    completed = set()
    for name in parents:
        current, visiting = name, set()
        while current is not None and current not in completed:
            if current in visiting:
                report["errors"].append(f"{label} parent cycle at {current}")
                break
            visiting.add(current)
            if current not in parents:
                report["errors"].append(f"{label} missing parent {current}")
                break
            current = parents[current]
        completed.update(visiting)


def inspect_editor(path):
    doc = read_json(path.read_bytes(), path.name)
    if not isinstance(doc, dict):
        raise ValueError("Blockbench project JSON must be an object")
    report = report_for(path, "bbmodel")
    elements = doc.get("elements", [])
    groups = {group["uuid"]: group for group in doc.get("groups", [])}
    if duplicates(group["uuid"] for group in doc.get("groups", [])):
        report["errors"].append("Duplicate group UUIDs")
    element_ids = [element["uuid"] for element in elements]
    known_elements = set(element_ids)
    if duplicates(element_ids):
        report["errors"].append("Duplicate element UUIDs")
    seen, parents = Counter(), {}

    def visit(nodes, parent=None):
        for node in nodes:
            uid = node if isinstance(node, str) else node["uuid"]
            seen[uid] += 1
            parents[uid] = parent
            if isinstance(node, dict):
                if uid not in groups:
                    if "name" not in node:
                        report["errors"].append(f"Missing group definition {uid}")
                    else:
                        groups[uid] = node
                visit(node.get("children", []), uid)
            elif uid not in known_elements:
                report["errors"].append(f"Unknown outliner element {uid}")

    visit(doc.get("outliner", []))
    for uid in set(element_ids) | set(groups):
        if seen[uid] != 1:
            report["errors"].append(f"Outliner must reference UUID once, found {seen[uid]} for {uid}")
    if set(element_ids) & set(groups):
        report["errors"].append("An element and a group share a UUID")
    hidden = [
        {"name": node.get("name"), "uuid": node["uuid"]}
        for node in [*elements, *groups.values()]
        if not node.get("visibility", True) and node.get("export", True)
    ]
    if hidden:
        report["warnings"].append("Hidden nodes have export enabled; inspect the chosen exporter")
    animations = doc.get("animations", [])
    missing = {
        uid for clip in animations for uid, animator in clip.get("animators", {}).items()
        if animator.get("type", "bone") == "bone" and uid not in groups
    }
    if missing:
        report["errors"].append(f"Animation references missing groups {sorted(missing)}")
    report.update(
        name=doc.get("name"), format=doc.get("meta"), identifier=doc.get("model_identifier"),
        elements=len(elements), cubes=sum(e.get("type", "cube") == "cube" for e in elements),
        export_enabled_elements=sum(e.get("export", True) for e in elements),
        groups=len(groups), animations=len(animations), hidden_export_enabled=hidden,
        keyframes=sum(len(a.get("keyframes", [])) for c in animations for a in c.get("animators", {}).values()),
        textures=len(doc.get("textures", [])),
    )
    return report


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from strings(child)


def inspect_pack(path, files, root):
    report = report_for(path, "ysm-pack")
    parsed = {}
    for name, data in files.items():
        if name.endswith(".json"):
            try:
                parsed[name] = read_json(data, name)
            except (ValueError, UnicodeError) as exc:
                report["errors"].append(f"Invalid JSON in {name} ({exc})")
    manifest = parsed.get("ysm.json", {})
    if not isinstance(manifest, dict):
        raise ValueError("ysm.json must contain an object")
    report.update(root=root, files=len(files), spec=manifest.get("spec"), metadata=manifest.get("metadata"))
    if manifest.get("spec") != 2:
        report["errors"].append("This inspector supports spec=2 player manifests")
        return report
    player = manifest.get("files", {}).get("player")
    if not isinstance(player, dict):
        report["errors"].append("Missing files.player map")
        return report
    references = set(strings(player))
    props = manifest.get("properties", {})
    references.update(props[k] for k in ("gui_background", "gui_foreground") if props.get(k))
    references.update(a["avatar"] for a in manifest.get("metadata", {}).get("authors", []) if a.get("avatar"))
    for name in sorted(references):
        relative_name(name)
        if name not in files:
            report["errors"].append(f"Missing referenced file {name}")
    models = {}
    for name in sorted(set(strings(player.get("model", {})))):
        geometries = parsed.get(name, {}).get("minecraft:geometry", [])
        if name in files and not geometries:
            report["errors"].append(f"No minecraft:geometry entries in {name}")
        models[name] = []
        for geo in geometries:
            bones = geo.get("bones", [])
            dupes = duplicates(bone["name"] for bone in bones)
            if dupes:
                report["errors"].append(f"Duplicate bones in {name} {dupes}")
            check_parents({b["name"]: b.get("parent") for b in bones}, report, name)
            models[name].append({
                "identifier": geo.get("description", {}).get("identifier"), "bones": len(bones),
                "cubes": sum(len(b.get("cubes", [])) for b in bones),
            })
    animations = {}
    for name in sorted(set(strings(player.get("animation", {})))):
        animations[name] = list(parsed.get(name, {}).get("animations", {}))
    all_clips = [clip for names in animations.values() for clip in names]
    preview = props.get("preview_animation")
    if preview and preview not in all_clips:
        report["errors"].append(f"Preview animation is absent from referenced animation files {preview}")
    report.update(models=models, animation_files=animations, animations=len(set(all_clips)))
    report["scope"] = "Read-only structure and reference checks; runtime Molang, UV appearance and game poses require separate validation"
    return report


def compare_packs(first, second):
    left, left_root = load_pack(first)
    right, right_root = load_pack(second)
    changed = sorted(name for name in left.keys() & right.keys() if sha256(left[name]) != sha256(right[name]))
    added, removed = sorted(right.keys() - left.keys()), sorted(left.keys() - right.keys())
    return {"roots": [left_root, right_root], "same_content": not (changed or added or removed),
            "changed": changed, "only_in_first": removed, "only_in_second": added}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--compare", type=Path, help="Compare relative file contents of two ordinary packs")
    args = parser.parse_args()
    try:
        if args.input.suffix.lower() == ".bbmodel":
            if args.compare:
                raise ValueError("--compare supports pack directories and ZIP files; compare editor geometry by UUID")
            report = inspect_editor(args.input)
        else:
            data, root = load_pack(args.input)
            report = inspect_pack(args.input, data, root)
            if args.compare:
                report["comparison"] = compare_packs(args.input, args.compare)
                if not report["comparison"]["same_content"]:
                    report["errors"].append("Compared pack contents differ")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, BadZipFile, RuntimeError, RecursionError) as exc:
        report = report_for(args.input, "unreadable-or-unsupported")
        report["errors"].append(f"{type(exc).__name__} {exc}")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
