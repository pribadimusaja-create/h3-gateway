#!/usr/bin/env python3
"""Isi placeholder "@template:<nama_template>#<judul node>" di gateway/workflows/*.api.json
dengan teks dari template resmi ComfyUI yang terpasang (paket comfyui-workflow-templates),
lalu simpan ke gateway/workflows/resolved/. Jalankan dengan python dari venv ComfyUI.

System prompt resmi (prompt expander H3-Image) sangat panjang & bisa diperbarui Comfy-Org,
jadi tidak disalin ke repo — selalu diambil dari versi terpasang.
"""
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../gateway/workflows"))


def template_dirs():
    import importlib.util
    dirs = []
    for mod in ("comfyui_workflow_templates_json", "comfyui_workflow_templates"):
        spec = importlib.util.find_spec(mod)
        if spec and spec.submodule_search_locations:
            for loc in spec.submodule_search_locations:
                dirs += glob.glob(os.path.join(loc, "**", "templates"), recursive=True) + [os.path.join(loc, "templates")]
    for sp in sys.path:
        dirs += glob.glob(os.path.join(sp, "comfyui_workflow_templates*", "**", "templates"), recursive=True)
    return [d for d in dict.fromkeys(dirs) if os.path.isdir(d)]


def find_template(name: str) -> dict:
    for d in template_dirs():
        p = os.path.join(d, f"{name}.json")
        if os.path.exists(p):
            return json.load(open(p))
    sys.exit(f"[resolve] template '{name}' tidak ditemukan. Pastikan ComfyUI & comfyui-workflow-templates terpasang.")


def find_widget(obj, title: str):
    if isinstance(obj, dict):
        if obj.get("title") == title and obj.get("widgets_values"):
            return obj["widgets_values"][0]
        for v in obj.values():
            r = find_widget(v, title)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_widget(v, title)
            if r is not None:
                return r
    return None


def main():
    out_dir = os.path.join(ROOT, "resolved")
    os.makedirs(out_dir, exist_ok=True)
    for path in sorted(glob.glob(os.path.join(ROOT, "*.api.json"))):
        wf = json.load(open(path))
        n = 0
        for node in wf.values():
            for k, v in node["inputs"].items():
                if isinstance(v, str) and v.startswith("@template:"):
                    tname, title = v[len("@template:"):].split("#", 1)
                    val = find_widget(find_template(tname), title)
                    if not isinstance(val, str):
                        sys.exit(f"[resolve] node '{title}' tidak ada di template {tname}")
                    node["inputs"][k] = val
                    n += 1
        dst = os.path.join(out_dir, os.path.basename(path))
        json.dump(wf, open(dst, "w"), indent=1, ensure_ascii=False)
        print(f"[resolve] {os.path.basename(path)}: {n} placeholder diisi -> resolved/")


if __name__ == "__main__":
    main()
