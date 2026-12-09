#!/usr/bin/env python3
"""Dựng lại cache HuggingFace trong sandbox từ các thư mục model đã chép từ máy người dùng,
để VieNeu-TTS chạy offline (sandbox chặn HuggingFace).

Người dùng chép nguyên 2 thư mục từ C:\\Users\\<tên>\\.cache\\huggingface\\hub\\ vào Real\\vieneu_model\\:
  models--pnnbao-ump--VieNeu-TTS-v3-Turbo
  models--OpenMOSS-Team--MOSS-Audio-Tokenizer-Nano-ONNX
Claude stage các file trong đó (device_stage_files, ≤400 MB/file, ≤500 MB/lần gọi), rồi chạy:

  python3 vieneu_cloud_cache.py <thư mục chứa các models--*> [HF_HOME]

Sau đó chạy vietsub_dub.py với biến môi trường in ra ở cuối (HF_HOME=..., HF_HUB_OFFLINE=1).
"""
import shutil
import sys
from pathlib import Path


def main():
    src = Path(sys.argv[1])
    home = Path(sys.argv[2] if len(sys.argv) > 2 else Path.home() / "hf_home")
    hub = home / "hub"
    hub.mkdir(parents=True, exist_ok=True)
    found = sorted(p for p in src.rglob("models--*") if p.is_dir() and p.parent.name != "snapshots")
    if not found:
        sys.exit(f"Không thấy thư mục models--* trong {src}")
    for m in found:
        snaps = m / "snapshots"
        revs = [d for d in snaps.iterdir() if d.is_dir()] if snaps.exists() else []
        if not revs:
            print(f"! {m.name}: thiếu snapshots/, bỏ qua")
            continue
        dst = hub / m.name
        for rev in revs:
            # Windows không có symlink: file thật nằm trong snapshots/<rev>/ -> chép nguyên
            shutil.copytree(rev, dst / "snapshots" / rev.name, dirs_exist_ok=True)
        # .no_exist/<rev>/<file> (file rỗng): báo cho huggingface_hub biết file đó không có trên repo,
        # để chế độ offline trả "không có" thay vì lỗi thiếu cache
        if (m / ".no_exist").exists():
            shutil.copytree(m / ".no_exist", dst / ".no_exist", dirs_exist_ok=True)
        ref = m / "refs" / "main"
        rev_main = ref.read_text().strip() if ref.exists() else max(revs, key=lambda d: d.stat().st_mtime).name
        (dst / "refs").mkdir(parents=True, exist_ok=True)
        (dst / "refs" / "main").write_text(rev_main)
        n = sum(1 for f in (dst / "snapshots" / rev_main).rglob("*") if f.is_file())
        print(f"OK {m.name}: {n} file, bản {rev_main[:10]}")
    print(f"\nChạy với:  HF_HOME={home} HF_HUB_OFFLINE=1 python3 vietsub_dub.py ... --engine vieneu --voice \"Ngoc Huyen\"")


if __name__ == "__main__":
    main()
