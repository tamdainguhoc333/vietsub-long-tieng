#!/usr/bin/env bash
# Chuẩn bị môi trường cloud (sandbox Linux của Claude) để chạy vietsub_dub.py.
# Dùng: bash cloud_setup.sh <thư mục làm việc>   (mặc định ~/vietsub_dub)
set -e
SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
WORK="${1:-$HOME/vietsub_dub}"
mkdir -p "$WORK"
cp -r "$SKILL_DIR"/vietsub_dub.py "$SKILL_DIR"/vieneu_cloud_cache.py "$SKILL_DIR"/lexicon.txt "$SKILL_DIR"/fonts "$WORK"/
pip install --break-system-packages -q rapidocr_onnxruntime piper-tts wordninja opencv-python-headless soundfile 2>&1 | grep -v -i warn || true
which ffmpeg >/dev/null || { echo "THIẾU ffmpeg"; exit 1; }
cd "$WORK" && python3 vietsub_dub.py get-voice   # giọng piper tiếng Việt từ GitHub (HuggingFace bị chặn trong sandbox)
echo "OK -> $WORK/vietsub_dub.py"
