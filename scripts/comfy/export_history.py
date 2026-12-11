#!/usr/bin/env python3
"""Ambil workflow format API dari riwayat ComfyUI (/history) dan simpan ke gateway/workflows/.

Jalankan satu workflow dari UI (template resmi) sampai sukses, lalu:
    python scripts/comfy/export_history.py [--url http://127.0.0.1:8188] [--out gateway/workflows]
Workflow terakhir per jenis (h3_image_t2i, h3_image_edit, fasth3_t2v, fasth3_i2v, fasth3_r2v, h3_t2v, ...)
disimpan sebagai <nama>.api.json, plus ringkasan node penting untuk membuat binding.
"""
import argparse, json, os, urllib.request

KEYS = ("text", "prompt", "value", "seed", "noise_seed", "image", "width", "height", "length",
        "megapixels", "aspect_ratio", "unet_name", "clip_name", "vae_name", "enable_PE", "frame_rate",
        "duration", "audio", "video", "filename_prefix")


def classify(p: dict) -> str:
    types = {n.get("class_type", "") for n in p.values()}
    blob = json.dumps(p).lower()
    loads_img = any(t in types for t in ("LoadImage", "LoadImageMask"))
    if "minimax_h3_image" in blob:
        return "h3_image_edit" if loads_img else "h3_image_t2i"
    if "fasth3_omniref" in blob:
        return "fasth3_r2v"
    if "fastvideo_fasth3" in blob:
        return "fasth3_i2v" if loads_img else "fasth3_t2v"
    if "ref2va" in blob:
        return "h3_r2v"
    if "fl2va" in blob:
        return "h3_i2v" if loads_img else "h3_t2v"
    return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8188")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "../../gateway/workflows"))
    a = ap.parse_args()
    hist = json.load(urllib.request.urlopen(f"{a.url}/history?max_items=200"))
    os.makedirs(a.out, exist_ok=True)
    latest = {}
    for pid, h in hist.items():
        if h.get("status", {}).get("status_str") != "success":
            continue
        num, _, prompt = h["prompt"][0], h["prompt"][1], h["prompt"][2]
        name = classify(prompt)
        if name not in latest or num > latest[name][0]:
            latest[name] = (num, prompt)
    for name, (_, prompt) in sorted(latest.items()):
        path = os.path.join(a.out, f"{name}.api.json")
        json.dump(prompt, open(path, "w"), indent=1, ensure_ascii=False)
        print(f"== {name} -> {path} ({len(prompt)} node)")
        for nid, n in sorted(prompt.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0):
            ins = {k: v for k, v in n.get("inputs", {}).items() if k in KEYS and not isinstance(v, list)}
            if ins:
                short = {k: (v[:60] + "…" if isinstance(v, str) and len(v) > 60 else v) for k, v in ins.items()}
                print(f"  [{nid}] {n['class_type']}: {short}")


if __name__ == "__main__":
    main()
