import json
import sys
import traceback
from pathlib import Path

import FreeCAD as App


def try_import_module(name):
    try:
        return __import__(name), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def object_names(doc):
    return [obj.Name for obj in getattr(doc, "Objects", [])]


def close_doc(doc):
    try:
        App.closeDocument(doc.Name)
    except Exception:
        pass


def try_open_document(path):
    result = {"method": "FreeCAD.openDocument", "ok": False}
    try:
        doc = App.openDocument(str(path))
        result.update(
            ok=True,
            document_name=doc.Name,
            object_count=len(getattr(doc, "Objects", [])),
            objects=object_names(doc)[:20],
        )
        return result, doc
    except Exception as exc:
        result.update(error=f"{type(exc).__name__}: {exc}")
        return result, None


def try_import_open(path):
    result = {"method": "Import.open", "ok": False}
    Import, error = try_import_module("Import")
    if Import is None:
        result["error"] = error
        return result, None
    try:
        before = set(App.listDocuments().keys())
        doc = Import.open(str(path))
        if doc is None:
            after = set(App.listDocuments().keys())
            created = list(after - before)
            doc = App.getDocument(created[0]) if created else App.ActiveDocument
        result.update(
            ok=doc is not None,
            document_name=getattr(doc, "Name", None),
            object_count=len(getattr(doc, "Objects", [])) if doc else 0,
            objects=object_names(doc)[:20] if doc else [],
        )
        return result, doc
    except Exception as exc:
        result.update(error=f"{type(exc).__name__}: {exc}")
        return result, None


def try_export(doc, source_path, export_dir):
    export_result = {"attempted": False, "outputs": []}
    objects = list(getattr(doc, "Objects", []))
    if not objects:
        export_result["reason"] = "document_has_no_objects"
        return export_result

    stem = source_path.stem
    Import, import_error = try_import_module("Import")
    Mesh, mesh_error = try_import_module("Mesh")

    export_result["attempted"] = True
    if Import is not None:
        step_path = export_dir / f"{stem}.step"
        try:
            Import.export(objects, str(step_path))
            export_result["outputs"].append({"format": "step", "path": str(step_path), "ok": step_path.exists()})
        except Exception as exc:
            export_result["outputs"].append({"format": "step", "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    else:
        export_result["outputs"].append({"format": "step", "ok": False, "error": import_error})

    if Mesh is not None:
        stl_path = export_dir / f"{stem}.stl"
        try:
            Mesh.export(objects, str(stl_path))
            export_result["outputs"].append({"format": "stl", "path": str(stl_path), "ok": stl_path.exists()})
        except Exception as exc:
            export_result["outputs"].append({"format": "stl", "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    else:
        export_result["outputs"].append({"format": "stl", "ok": False, "error": mesh_error})

    return export_result


def test_file(path, export_dir):
    entry = {"source": str(path), "exists": path.exists(), "tests": []}
    if not path.exists():
        return entry

    for opener in (try_open_document, try_import_open):
        open_result, doc = opener(path)
        if doc is not None:
            open_result["export"] = try_export(doc, path, export_dir)
            close_doc(doc)
        entry["tests"].append(open_result)
    return entry


def main():
    if len(sys.argv) < 4:
        print("usage: test_freecad_solidworks_export.py REPORT_JSON EXPORT_DIR FILE [FILE...]", file=sys.stderr)
        return 2

    report_path = Path(sys.argv[1])
    export_dir = Path(sys.argv[2])
    files = [Path(arg) for arg in sys.argv[3:]]
    export_dir.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    report = {
        "freecad_version": App.Version(),
        "export_dir": str(export_dir),
        "files": [],
        "fatal_error": None,
    }

    try:
        report["files"] = [test_file(path, export_dir) for path in files]
    except Exception:
        report["fatal_error"] = traceback.format_exc()

    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["fatal_error"] is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
