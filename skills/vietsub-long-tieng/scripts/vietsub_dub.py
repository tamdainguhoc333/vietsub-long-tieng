#!/usr/bin/env python3
"""
vietsub_dub — Vietsub + lồng tiếng Việt cho video có phụ đề cứng (tiếng Trung…)

Các bước:
  extract   : đọc phụ đề cứng trong video (OCR) -> zh.srt + vùng phụ đề cần làm mờ
  translate : dịch zh.srt -> vi.srt (Google Translate, cần Internet)  — có thể tự sửa vi.srt
  script    : tạo kịch bản lồng tiếng (vi_dub.srt) từ vi.srt: đọc số thành chữ, thay từ theo lexicon
  dub       : đọc kịch bản lồng tiếng bằng TTS, căn đúng thời điểm -> dub.wav
              engine: piper (offline, CPU) | edge (Microsoft Edge TTS, cần Internet) | voicestudio (OmniVoice, GPU NVIDIA)
  render    : làm mờ phụ đề cũ + chèn vietsub + trộn giọng lồng tiếng -> video mp4
  all       : chạy tất cả các bước trên

Chạy `python vietsub_dub.py <lệnh> -h` để xem tuỳ chọn.
"""
import argparse
import asyncio
import difflib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DEFAULT_REGION = (0.10, 0.855, 0.80, 0.13)  # x, y, w, h (tỉ lệ khung hình) vùng tìm phụ đề cũ


# ----------------------------------------------------------------------------- tiện ích chung
def run(cmd, cwd=None, quiet=True):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE if quiet else None,
                       stderr=subprocess.PIPE if quiet else None, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        msg = (p.stderr or "")[-3000:]
        raise RuntimeError(f"Lệnh lỗi: {' '.join(map(str, cmd[:6]))} ...\n{msg}")
    return p


def need(tool):
    if shutil.which(tool) is None:
        sys.exit(f"Không tìm thấy '{tool}'. Hãy cài ffmpeg (Windows: winget install Gyan.FFmpeg) rồi mở lại cửa sổ lệnh.")


def probe_duration(path):
    p = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(p.stdout.strip())


def probe_video(path):
    p = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height,r_frame_rate", "-of", "json", str(path)])
    s = json.loads(p.stdout)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(num) / float(den)


def imread(path):
    import cv2
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def imwrite(path, img):
    import cv2
    ok, buf = cv2.imencode(Path(path).suffix or ".png", img)
    buf.tofile(str(path))


def ts_srt(t):
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_ts(s):
    s = s.strip().replace(".", ",")
    hms, ms = s.split(",")
    h, m, sec = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000


def read_srt(path):
    txt = Path(path).read_text(encoding="utf-8-sig")
    items = []
    for block in re.split(r"\n\s*\n", txt.replace("\r\n", "\n").strip()):
        lines = [l for l in block.split("\n") if l.strip() != ""]
        if len(lines) < 2:
            continue
        i = 0 if "-->" in lines[0] else 1
        if "-->" not in lines[i]:
            continue
        a, b = lines[i].split("-->")
        items.append({"start": parse_ts(a), "end": parse_ts(b), "text": "\n".join(lines[i + 1:]).strip()})
    return items


def write_srt(path, items, key="text"):
    with open(path, "w", encoding="utf-8") as f:
        for n, it in enumerate(items, 1):
            f.write(f"{n}\n{ts_srt(it['start'])} --> {ts_srt(it['end'])}\n{it[key]}\n\n")


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        data = w.readframes(w.getnframes())
    a = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(1)
    return a, sr


def write_wav(path, a, sr):
    a = np.clip(a, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def to_wav_mono(src, dst, sr):
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", str(sr), str(dst)])


def atempo(a, sr, factor, tmpdir):
    """Đổi tốc độ nói (giữ cao độ) bằng ffmpeg atempo."""
    if abs(factor - 1) < 0.01:
        return a
    src, dst = Path(tmpdir) / "_at_in.wav", Path(tmpdir) / "_at_out.wav"
    write_wav(src, a, sr)
    chain, f = [], factor
    while f > 2.0:
        chain.append("atempo=2.0"); f /= 2.0
    while f < 0.5:
        chain.append("atempo=0.5"); f /= 0.5
    chain.append(f"atempo={f:.4f}")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", ",".join(chain), str(dst)])
    return read_wav(dst)[0]


def trim_silence(a, sr, thresh=0.01):
    idx = np.where(np.abs(a) > thresh)[0]
    if len(idx) == 0:
        return a
    s = max(0, idx[0] - int(0.03 * sr))
    e = min(len(a), idx[-1] + int(0.06 * sr))
    return a[s:e]


# ----------------------------------------------------------------------------- 1) EXTRACT (OCR)
CJK = re.compile(r"[一-鿿]")
LAT = re.compile(r"[A-Za-z]")


def fix_glued_words(text):
    """OCR hay dính chữ tiếng Anh: 'INCHESTOOSHORT' -> 'INCHES TOO SHORT'; bỏ ký tự lẻ do nhiễu."""
    try:
        import wordninja
    except ImportError:
        return text
    out = []
    for tok in text.split():
        if len(tok) >= 7 and re.fullmatch(r"[A-Za-z']+", tok):
            pieces = tok.lower().split("'")
            words = wordninja.split(pieces[0]) if pieces[0] else []
            for r in pieces[1:]:  # phần sau dấu nháy: 's 've 're 'll 't 'd 'm rồi tới từ kế
                suf = next((x for x in ("ve", "re", "ll", "s", "t", "d", "m") if r.startswith(x)), r[:1])
                if words:
                    words[-1] += "'" + suf
                else:
                    words.append("'" + suf)
                if r[len(suf):]:
                    words += wordninja.split(r[len(suf):])
            fixed = " ".join(words)
            tok = fixed.upper() if tok.isupper() else fixed
        out.append(tok)
    words = " ".join(out).split()
    return " ".join(w for w in words if len(w) > 1 or w.lower() in ("a", "i") or w.isdigit())


def detect_region(video, eng, n=48):
    """Quét n khung hình rải đều, tìm dải ngang có nhiều dòng chữ khác nhau nhất = phụ đề.
    Bỏ qua chữ đứng yên suốt video (logo, watermark). Trả về (vùng OCR, vùng làm mờ) hoặc (None, None)."""
    from collections import Counter
    dur = probe_duration(video)
    tmp = Path(tempfile.mkdtemp(prefix="scan_"))
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", f"fps={n / max(dur, 1):.5f},scale=640:-2",
         "-q:v", "3", str(tmp / "s_%03d.jpg")])
    frames = sorted(tmp.glob("s_*.jpg"))
    boxes = []
    for k, f in enumerate(frames):
        im = imread(f)
        H0, W0 = im.shape[:2]
        r, _ = eng(im)
        for b, txt, c in (r or []):
            txt = txt.strip()
            if float(c) < 0.7 or (len(CJK.findall(txt)) < 2 and len(LAT.findall(txt)) < 3):
                continue
            xs, ys = [p[0] / W0 for p in b], [p[1] / H0 for p in b]
            boxes.append((k, txt, min(xs), max(xs), min(ys), max(ys)))
    shutil.rmtree(tmp, ignore_errors=True)
    cnt = Counter(b[1] for b in boxes)
    boxes = [b for b in boxes if cnt[b[1]] < max(3, 0.3 * len(frames))]  # bỏ logo/watermark
    best = (0, None)
    for y0 in np.arange(0, 0.91, 0.01):
        inb = [b for b in boxes if y0 <= (b[4] + b[5]) / 2 <= y0 + 0.10]
        score = len({(b[0], b[1]) for b in inb})
        if score > best[0]:
            best = (score, inb)
    if best[0] < 3:
        return None, None, False
    inb = best[1]
    ty0, ty1 = min(b[4] for b in inb), max(b[5] for b in inb)
    ry0, ry1 = max(0.0, ty0 - 0.02), min(1.0, ty1 + 0.02)
    region = (0.03, round(ry0, 4), 0.94, round(ry1 - ry0, 4))
    centered = [b for b in inb if abs((b[2] + b[3]) / 2 - 0.5) < 0.1]
    if len(centered) >= 0.6 * len(inb):  # phụ đề canh giữa: làm mờ đối xứng, bỏ qua chữ lạ lệch một bên
        half = max(max(0.5 - b[2], b[3] - 0.5) for b in centered) + 0.03
        bx0, bx1 = max(0.0, 0.5 - half), min(1.0, 0.5 + half)
    else:
        bx0 = max(0.0, float(np.percentile([b[2] for b in inb], 2)) - 0.03)
        bx1 = min(1.0, float(np.percentile([b[3] for b in inb], 98)) + 0.03)
    by0, by1 = max(0.0, ty0 - 0.035), min(1.0, ty1 + 0.035)
    blur = [round(bx0, 4), round(by0, 4), round(bx1 - bx0, 4), round(by1 - by0, 4)]
    latin = [b[1] for b in inb if not CJK.search(b[1])]
    fast = len(latin) > 0.8 * len(inb) and float(np.median([len(t.split()) for t in latin] or [9])) <= 4
    return region, blur, fast


def cmd_extract(args):
    need("ffmpeg")
    import cv2
    from rapidocr_onnxruntime import RapidOCR

    video = Path(args.video)
    work = Path(args.workdir)
    crops = work / "crops"
    crops.mkdir(parents=True, exist_ok=True)
    eng = RapidOCR(
        use_angle_cls=False,
        det_model_path=None,  # rapidocr bản cũ (sandbox Claude) báo KeyError nếu thiếu
        det_limit_side_len=480,
        intra_op_num_threads=int(os.environ.get("OCR_THREADS", "2")),
        inter_op_num_threads=1,
    )
    det_blur, fast = None, False
    region_file = work / "region.json"
    if args.region == "auto":
        if region_file.exists():
            saved = json.loads(region_file.read_text(encoding="utf-8"))
            args.region, det_blur, fast = tuple(saved["region"]), saved.get("blur"), saved.get("fast", False)
        else:
            print("[extract] Đang dò vị trí phụ đề trong video…")
            reg, det_blur, fast = detect_region(video, eng)
            if reg is None:
                print("  ! Không tự dò được, dùng vùng mặc định ở đáy khung hình.")
                reg = DEFAULT_REGION
            else:
                print(f"  Phụ đề nằm trong dải y = {reg[1]:.2f}–{reg[1] + reg[3]:.2f} của khung hình")
            args.region = tuple(reg)
            region_file.write_text(json.dumps({"region": list(args.region), "blur": det_blur, "fast": fast}),
                                   encoding="utf-8")
    x, y, w, h = args.region
    fps = max(args.fps, 10) if fast else args.fps  # chữ hiện vài từ một lúc, đổi nhanh -> đọc dày hơn
    if fast:
        print("  Phụ đề kiểu hiện từng cụm từ -> đọc 10 khung/giây")
    if not glob.glob(str(crops / "c_*.jpg")):
        print(f"[extract] Cắt vùng phụ đề {fps} khung/giây…")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf",
             f"fps={fps},crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},scale=1024:-2", "-q:v", "3",
             str(crops / "c_%05d.jpg")])
    files = sorted(glob.glob(str(crops / "c_*.jpg")))

    def read(img, pad=0):
        read.spaced = ""
        read.box = None
        r, _ = eng(img)
        if not r:
            return "", 0.0
        parts = [p for p in r if len(CJK.findall(p[1])) >= 2 or (len(LAT.findall(p[1])) >= 2 and float(p[2]) > 0.6)]
        if not parts:
            return "", 0.0
        parts.sort(key=lambda p: (round(p[0][0][1] / 20), p[0][0][0]))  # trên xuống, trái sang
        read.spaced = " ".join(p[1] for p in parts).strip()
        ih, iw = img.shape[:2]
        cw0, ch0 = max(1, iw - 2 * pad), max(1, ih - 2 * pad)
        px0 = max(0.0, min(p[0][0][0] for p in parts) - pad)
        py0 = max(0.0, min(p[0][0][1] for p in parts) - pad)
        px1 = min(float(cw0), max(max(pt[0] for pt in p[0]) for p in parts) - pad)
        py1 = min(float(ch0), max(max(pt[1] for pt in p[0]) for p in parts) - pad)
        # Quy đổi về tọa độ tỉ lệ khung hình gốc [0..1]
        read.box = (x + w * (px0 / cw0), y + h * (py0 / ch0),
                    x + w * (px1 / cw0), y + h * (py1 / ch0))
        return "".join(p[1] for p in parts).strip(), min(float(p[2]) for p in parts)

    def binarize_from_mask(mask):
        out = cv2.copyMakeBorder(255 - mask * 255, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
        return cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)

    print(f"[extract] OCR {len(files)} khung hình…")
    raw, extents, dump = [], [], []
    prev_small, prev_wmask, prev_res, prev_spaced, prev_box = None, None, ("", 0.0), "", None
    for i, f in enumerate(files):
        im = imread(f)
        hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
        white_mask = ((hsv[..., 2] > 205) & (hsv[..., 1] < 50)).astype(np.uint8)
        wsum = int(white_mask.sum())
        cur_small = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (128, 24), interpolation=cv2.INTER_AREA)

        reused = False
        if prev_small is not None:
            mean_diff = float(np.mean(np.abs(cur_small.astype(np.int16) - prev_small.astype(np.int16))))
            if prev_res[0]:
                prev_sum = int(prev_wmask.sum()) if prev_wmask is not None else 0
                w_iou = 0.0
                if prev_sum >= 60 and wsum >= 60:
                    inter = int((white_mask & prev_wmask).sum())
                    union = int((white_mask | prev_wmask).sum())
                    w_iou = inter / union if union else 0.0
                if w_iou > 0.90 or mean_diff < 3.5:
                    txt, conf = prev_res
                    cur_box = prev_box
                    reused = True
            elif mean_diff < 2.5 and wsum < 60:
                txt, conf, cur_box = "", 0.0, None
                reused = True

        if not reused:
            read.spaced = ""
            read.box = None
            t1, c1 = read(im, pad=0)
            if t1:
                txt, conf, cur_box = t1, c1, read.box
            elif wsum >= 60:
                txt, conf = read(binarize_from_mask(white_mask), pad=10)
                cur_box = read.box if txt else None
            else:
                txt, conf, cur_box = "", 0.0, None
            prev_small, prev_wmask, prev_res = cur_small, white_mask, (txt, conf)
            prev_spaced = read.spaced if txt else ""
            prev_box = cur_box

        raw.append((i / fps, txt, conf, cur_box))
        dump.append((round(i / fps, 2), prev_spaced if txt else ""))
        if txt:
            m = ((hsv[..., 2] > 215) & (hsv[..., 1] < 40)).astype(np.uint8)
            rows, cols = np.where(m.sum(1) > 8)[0], np.where(m.sum(0) >= 2)[0]
            if len(rows) and len(cols):
                extents.append((cols.min() / m.shape[1], cols.max() / m.shape[1],
                                rows.min() / m.shape[0], rows.max() / m.shape[0], len(txt)))
        if i % 200 == 0:
            print(f"  {i}/{len(files)}", flush=True)

    # lưu chữ đọc được ở từng khung (có dấu cách) để dịch tay theo đúng nhịp từng cụm
    (work / "ocr_frames.json").write_text(json.dumps(dump, ensure_ascii=False), encoding="utf-8")

    def clean(s):
        s = re.sub(r'^[，。、！？·～—“”"\'#★●【】）\s　,.!~．]+', "", s.strip())
        return re.sub(r'[，。、！？·～—“”"\'#★●【】（\s　,.!~．]+$', "", s)

    # gom các khung liên tiếp có cùng nội dung
    def union_box(a, b):
        if not a:
            return b
        if not b:
            return a
        x0, y0 = min(a[0], b[0]), min(a[1], b[1])
        x1, y1 = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
        return [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)]

    def tight_cue_box(boxes):
        if not boxes:
            return None
        arr = np.array(boxes, dtype=np.float32)
        bx0 = max(0.0, float(np.percentile(arr[:, 0], 5)) - 0.014)
        by0 = max(0.0, float(np.percentile(arr[:, 1], 5)) - 0.010)
        bx1 = min(1.0, float(np.percentile(arr[:, 2], 95)) + 0.014)
        by1 = min(1.0, float(np.percentile(arr[:, 3], 95)) + 0.010)
        return [round(bx0, 4), round(by0, 4), round(max(0.02, bx1 - bx0), 4), round(max(0.02, by1 - by0), 4)]

    groups = []
    for t, txt, conf, b in raw:
        txt = clean(txt)
        if not txt:
            groups.append(None); continue
        g = groups[-1] if groups else None
        if g is not None and difflib.SequenceMatcher(None, g["texts"][-1], txt).ratio() > 0.6:
            g["texts"].append(txt); g["end"] = t + 1 / fps
            if b:
                g["boxes"].append(b)
        else:
            groups.append({"start": t, "end": t + 1 / fps, "texts": [txt], "conf": conf, "boxes": [b] if b else []})
    lines = []
    for g in groups:
        if g is None:
            continue
        best = max(set(g["texts"]), key=lambda s: (g["texts"].count(s), len(s)))
        stem = best[:-1] if len(best) > 3 else best
        for v in set(g["texts"]):  # chữ hiện dần từng từ: lấy bản đầy đủ nhất
            if len(v) > len(best) and v.startswith(stem):
                best = v
        if len(g["texts"]) < 2 and not ((len(CJK.findall(best)) >= 4 and g["conf"] > 0.85) or
                                        (len(LAT.findall(best)) >= 2 and g["conf"] > 0.9)):
            continue
        tb = tight_cue_box(g["boxes"])
        if lines and g["start"] - lines[-1]["end"] <= 1.3 and \
                difflib.SequenceMatcher(None, lines[-1]["text"], best).ratio() > 0.6:
            lines[-1]["end"] = g["end"]
            lines[-1]["box"] = union_box(lines[-1].get("box"), tb)
            continue
        lines.append({"start": round(g["start"], 2), "end": round(g["end"], 2), "text": best, "box": tb})
    # phụ đề kiểu TikTok hiện vài từ một lúc -> gộp thành cụm câu để dịch cho đúng nghĩa
    if lines and sum(1 for l in lines if CJK.search(l["text"])) < 0.2 * len(lines) and \
            np.median([len(l["text"].split()) for l in lines]) <= 4:
        merged = []
        for l in lines:
            m = merged[-1] if merged else None
            if m and l["start"] - m["end"] <= 0.6 and l["end"] - m["start"] <= 4.0 and \
                    len((m["text"] + " " + l["text"]).split()) <= 12 and not re.search(r"[.?!]$", m["text"]):
                m["text"] += " " + l["text"]; m["end"] = l["end"]
                m["box"] = union_box(m.get("box"), l.get("box"))
            else:
                merged.append(dict(l))
        print(f"[extract] Phụ đề hiện từng cụm từ: gộp {len(lines)} cụm thành {len(merged)} câu")
        lines = merged
    if lines and not any(CJK.search(l["text"]) for l in lines):
        for l in lines:
            l["text"] = fix_glued_words(l["text"])
    out = Path(args.out)
    if not lines:
        sys.exit(f"[extract] Không tìm thấy phụ đề nào trong vùng x,y,w,h = {tuple(round(v, 3) for v in args.region)}.\n"
                 f"Phụ đề có thể nằm ở chỗ khác. Hãy chỉ vùng bằng --region x,y,w,h (tỉ lệ 0–1), "
                 f"rồi xoá thư mục {work.name} và chạy lại.")
    write_srt(out, lines)
    print(f"[extract] {len(lines)} dòng phụ đề -> {out}")
    cue_boxes = [{"start": l["start"], "end": l["end"], "box": l["box"]} for l in lines if l.get("box")]
    if cue_boxes:
        (work / "blur_boxes.json").write_text(json.dumps(cue_boxes, ensure_ascii=False), encoding="utf-8")
        print(f"[extract] Đã lưu {len(cue_boxes)} khung mờ ôm sát từng câu -> {work / 'blur_boxes.json'}")

    # vùng cần làm mờ (tỉ lệ khung hình gốc), lấy rộng nhất trong các dòng + lề
    if len(extents) >= 5:
        e = np.array(extents)
        # bề rộng 1 chữ (trung vị) x số chữ của dòng dài nhất -> bề rộng phụ đề; nền sáng gây nhiễu nên dùng trung vị
        cw = np.median((e[:, 1] - e[:, 0]) / np.maximum(e[:, 4], 1))
        half = min(0.5, np.percentile(e[:, 4], 98) * cw / 2 + 0.05)  # phụ đề canh giữa
        cy0, cy1 = np.median(e[:, 2]), np.median(e[:, 3])
        bx0, bx1 = x + w * (0.5 - half), x + w * (0.5 + half)
        by0 = y + h * max(0.0, cy0 - 0.25)
        by1 = y + h * min(1.0, cy1 + 0.25)
        box = [round(float(bx0), 4), round(float(by0), 4), round(float(bx1 - bx0), 4), round(float(by1 - by0), 4)]
    else:
        box = None
    if det_blur and box:  # hợp hai cách đo cho chắc
        x0, y0 = min(box[0], det_blur[0]), min(box[1], det_blur[1])
        x1, y1 = max(box[0] + box[2], det_blur[0] + det_blur[2]), max(box[1] + box[3], det_blur[1] + det_blur[3])
        box = [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)]
    box = box or det_blur or [x, y, w, h]
    (work / "blur_box.json").write_text(json.dumps({"blur_box": box}), encoding="utf-8")
    print(f"[extract] vùng làm mờ đề xuất (x,y,w,h): {box}")


# ----------------------------------------------------------------------------- 2) TRANSLATE + CURRENCY -> VND
DEFAULT_VND_RATES = {
    "CNY": 3900.0, "USD": 25400.0, "EUR": 27500.0, "JPY": 170.0, "KRW": 18.0,
    "GBP": 32500.0, "HKD": 3260.0, "TWD": 790.0, "SGD": 19000.0, "AUD": 16500.0, "THB": 740.0,
}
_VND_RATES_CACHE = None


def fetch_vnd_rates():
    """Lấy tỉ giá ngoại tệ -> VND trực tuyến (lưu cache trong phiên chạy, lỗi mạng dùng tỉ giá mặc định)."""
    global _VND_RATES_CACHE
    if _VND_RATES_CACHE is not None:
        return _VND_RATES_CACHE
    import urllib.request
    rates = dict(DEFAULT_VND_RATES)
    try:
        req = urllib.request.Request("https://open.er-api.com/v6/latest/VND", headers={"User-Agent": "vietsub_dub/1.1"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        api_rates = data.get("rates") or {}
        for code in list(rates):
            val = api_rates.get(code)
            if val and val > 0:
                rates[code] = 1.0 / float(val)
    except Exception:
        pass
    _VND_RATES_CACHE = rates
    return rates


def _parse_num(raw):
    s = raw.strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s):
        return float(s.replace(".", "").replace(",", ""))
    return float(s.replace(",", "."))


def round_vnd_natural(amount_vnd):
    """Làm tròn số tiền VND tự nhiên theo độ lớn để đọc và hiển thị gọn."""
    v = max(0.0, float(amount_vnd))
    if v < 10_000:
        n = max(1_000, int(v / 1_000 + 0.5) * 1_000)
        return f"{n:,}".replace(",", ".") + " đồng"
    if v < 100_000:
        n = int(v / 5_000 + 0.5) * 5_000
        return f"{n // 1000} nghìn"
    if v < 500_000:
        n = int(v / 10_000 + 0.5) * 10_000
        return f"{n // 1000} nghìn"
    if v < 1_000_000:
        n = int(v / 50_000 + 0.5) * 50_000
        return "1 triệu" if n >= 1_000_000 else f"{n // 1000} nghìn"
    if v < 1_000_000_000:
        n = int(v / 100_000 + 0.5) * 100_000
        if n >= 1_000_000_000:
            return "1 tỷ"
        m = n / 1_000_000
        return f"{int(m)} triệu" if n % 1_000_000 == 0 else f"{m:.1f}".replace(".", ",") + " triệu"
    n = int(v / 100_000_000 + 0.5) * 100_000_000
    b = n / 1_000_000_000
    return f"{int(b)} tỷ" if n % 1_000_000_000 == 0 else f"{b:.1f}".replace(".", ",") + " tỷ"


_SCALE_WORDS = {"nghìn": 1_000, "ngàn": 1_000, "triệu": 1_000_000, "tỷ": 1_000_000_000, "tỉ": 1_000_000_000}
_UNIT_CODES = {
    "nhân dân tệ": "CNY", "tệ": "CNY", "cny": "CNY", "rmb": "CNY", "yuan": "CNY",
    "đô la mỹ": "USD", "đô la": "USD", "đô": "USD", "usd": "USD",
    "euro": "EUR", "eur": "EUR",
    "yên nhật": "JPY", "yên": "JPY", "jpy": "JPY",
    "won": "KRW", "krw": "KRW",
    "bảng anh": "GBP", "gbp": "GBP",
    "đô hồng kông": "HKD", "hkd": "HKD",
    "đài tệ": "TWD", "twd": "TWD",
    "đô sing": "SGD", "sgd": "SGD",
    "đô úc": "AUD", "aud": "AUD",
    "baht": "THB", "bạt": "THB", "thb": "THB",
}
# đơn vị trùng chữ tiếng Việt thường: bỏ qua khi chữ sau tạo thành từ ghép (3 đô thị, 2 yên xe, 3 tệ nạn…)
_AMBIGUOUS_NEXT = {
    "đô": {"thị", "vật", "con", "đốc", "hộ", "hội", "thành", "trưởng", "đô"},
    "yên": {"xe", "ngựa", "tâm", "lặng", "ổn", "bình", "tĩnh", "ả", "vui", "giấc", "nghỉ", "trí"},
    "bạt": {"che", "ngàn", "mạng", "tai", "nhún", "lều", "phủ", "nhựa", "mưa"},
    "tệ": {"hại", "nạn", "bạc", "quá", "lắm", "thật", "vậy", "nhất", "hơn"},
    "won": set(),
}
_SYM_CODES = {"us$": "USD", "$": "USD", "¥": "CNY", "￥": "CNY", "€": "EUR", "£": "GBP", "₩": "KRW", "฿": "THB"}
_NUM_RE = r"\d+(?:[.,]\d+)*"
_SCALE_RE = r"(?:nghìn|ngàn|triệu|tỷ|tỉ)"
_UNIT_RE = "|".join(sorted((re.escape(k) for k in _UNIT_CODES), key=len, reverse=True))
_CURRENCY_RE = re.compile(
    rf"(?P<sym>US\$|[$¥￥€£₩฿])\s*(?P<snum>{_NUM_RE})(?:\s+(?P<sscale>{_SCALE_RE})(?![\wÀ-ỹ]))?"
    rf"|(?<![\wÀ-ỹ.])(?P<num>{_NUM_RE})(?:\s+(?P<scale>{_SCALE_RE}))?\s*(?P<unit>{_UNIT_RE})(?![\wÀ-ỹ])",
    re.IGNORECASE,
)


def convert_currencies_to_vnd(text, rates=None):
    """Quy đổi đơn vị tiền tệ nước ngoài trong câu dịch sang VND làm tròn tự nhiên."""
    rates = rates or fetch_vnd_rates()

    def repl(m):
        unit = (m.group("unit") or "").lower()
        if unit in _AMBIGUOUS_NEXT:
            nxt = re.match(r"\s+([\wÀ-ỹ]+)", text[m.end():])
            if nxt and nxt.group(1).lower() in _AMBIGUOUS_NEXT[unit]:
                return m.group(0)
        if m.group("sym"):
            code = _SYM_CODES[m.group("sym").lower()]
            num = _parse_num(m.group("snum"))
            scale = _SCALE_WORDS.get((m.group("sscale") or "").lower(), 1)
        else:
            code = _UNIT_CODES[m.group("unit").lower()]
            num = _parse_num(m.group("num"))
            scale = _SCALE_WORDS.get((m.group("scale") or "").lower(), 1)
        return round_vnd_natural(num * scale * rates[code])

    return _CURRENCY_RE.sub(repl, text)


def cmd_translate(args):
    import time
    try:
        from deep_translator import GoogleTranslator
    except ImportError:
        sys.exit("Cần cài: python -m pip install deep-translator")
    items = read_srt(args.srt)
    texts = [it["text"].replace("\n", " ").strip() for it in items]
    texts = [t.lower().capitalize() if t.isupper() else t for t in texts]  # CHỮ IN HOA -> câu thường
    tr = GoogleTranslator(source=args.source, target="vi")

    # lưu tiến độ để chạy lại không phải dịch từ đầu
    cache_path = Path(str(args.out) + ".dang_dich.json")
    cache = {}
    if cache_path.exists():
        try:
            cache = {int(k): v for k, v in json.loads(cache_path.read_text(encoding="utf-8")).items()}
        except Exception:
            cache = {}

    def save():
        cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

    def call(text):
        """Gọi Google, tự chờ rồi thử lại khi bị giới hạn tốc độ / lỗi mạng."""
        waits = [5, 10, 20, 40, 60, 90]
        for k, w in enumerate(waits + [None]):
            try:
                return tr.translate(text) or ""
            except Exception as e:  # TooManyRequests, RequestError, lỗi mạng…
                if w is None:
                    save()
                    sys.exit(f"Google Translate vẫn từ chối ({type(e).__name__}). Đã lưu phần dịch được, "
                             f"đợi 10–15 phút rồi chạy lại để dịch tiếp.")
                print(f"  Google báo {type(e).__name__}, chờ {w} giây rồi thử lại…", flush=True)
                time.sleep(w)

    todo = [i for i in range(len(texts)) if i not in cache]
    print(f"[translate] Dịch {len(todo)}/{len(texts)} dòng bằng Google Translate (gộp nhiều dòng mỗi lần gửi)…")
    k = 0
    while k < len(todo):
        # gộp tối đa 30 dòng liên tiếp / ~1000 ký tự vào một yêu cầu, mỗi dòng một hàng
        chunk, size = [], 0
        while k < len(todo) and len(chunk) < 30 and size + len(texts[todo[k]]) < 1000 and \
                (not chunk or todo[k] == chunk[-1] + 1):
            chunk.append(todo[k]); size += len(texts[todo[k]]) + 1; k += 1
        if not chunk:  # một dòng quá dài
            chunk = [todo[k]]; k += 1
        res = [l.strip() for l in call("\n".join(texts[i] for i in chunk)).split("\n") if l.strip()]
        if len(res) == len(chunk):
            for i, v in zip(chunk, res):
                cache[i] = v
        else:  # Google gộp/tách dòng -> dịch lại từng dòng, chậm rãi
            for i in chunk:
                cache[i] = call(texts[i]).strip()
                time.sleep(0.4)
        save()
        print(f"  {len(cache)}/{len(texts)}", flush=True)
        time.sleep(1.0)

    rates = None if getattr(args, "keep_currency", False) else fetch_vnd_rates()
    for i, it in enumerate(items):
        txt = cache.get(i, it["text"])
        if rates is not None:
            txt = convert_currencies_to_vnd(txt, rates)
        it["text"] = txt
    write_srt(args.out, items)
    cache_path.unlink(missing_ok=True)
    print(f"[translate] -> {args.out}  (nên đọc lại và sửa cho tự nhiên trước khi lồng tiếng)")


# ----------------------------------------------------------------------------- 3) SCRIPT (chuẩn hoá chữ để đọc)
DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _read3(n, full):
    h, t, u = n // 100, n // 10 % 10, n % 10
    w = []
    if full or h:
        w += [DIGITS[h], "trăm"]
    if t == 0:
        if u and (full or h):
            w.append("linh")
    elif t == 1:
        w.append("mười")
    else:
        w += [DIGITS[t], "mươi"]
    if u:
        if u == 1 and t > 1:
            w.append("mốt")
        elif u == 5 and t >= 1:
            w.append("lăm")
        else:
            w.append(DIGITS[u])
    return w


def num_to_vi(n):
    if n == 0:
        return "không"
    units = ["", "nghìn", "triệu", "tỷ"]
    groups = []
    while n:
        groups.append(n % 1000); n //= 1000
    w = []
    for gi in range(len(groups) - 1, -1, -1):
        g = groups[gi]
        if g == 0:
            continue
        w += _read3(g, full=gi != len(groups) - 1)
        if units[gi]:
            w.append(units[gi])
    return " ".join(w)


def load_lexicon(path):
    lex = []
    if path and Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            a, b = line.split("=", 1)
            lex.append((a.strip(), b.strip()))
    lex.sort(key=lambda p: -len(p[0]))
    return lex


def to_speech_text(text, lex):
    s = text.replace("\n", " ")
    s = re.sub(r"\([^)]*\)|（[^）]*）", " ", s)          # bỏ chú thích trong ngoặc
    for a, b in lex:
        s = re.sub(rf"(?<!\w){re.escape(a)}(?!\w)", b, s)
    s = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", s)       # bỏ dấu chấm hàng nghìn: 10.000 -> 10000
    s = re.sub(r"(\d+),(\d+)", lambda m: f"{num_to_vi(int(m.group(1)))} phẩy {num_to_vi(int(m.group(2)))}", s)
    s = re.sub(r"\d+", lambda m: num_to_vi(int(m.group())), s)
    s = re.sub(r"\s+-\s+", " ", s)
    s = s.replace('"', "").replace("“", "").replace("”", "")
    s = re.sub(r"\s+", " ", s).strip(" ,")
    if re.fullmatch(r"(?i)[\s,.!…]*((ha|hi|he|hì|hà)[\s,.!]*)+", s or "ha"):
        return ""  # tiếng cười -> giữ tiếng gốc
    return s


def cmd_script(args):
    lex = load_lexicon(args.lexicon)
    items = read_srt(args.srt)
    out = []
    for it in items:
        s = to_speech_text(it["text"], lex)
        if s:
            out.append({"start": it["start"], "end": it["end"], "text": s})
    write_srt(args.out, out)
    print(f"[script] {len(out)}/{len(items)} dòng sẽ được lồng tiếng -> {args.out}")


# ----------------------------------------------------------------------------- 4) DUB (TTS)
class TTSUnavailable(Exception):
    pass


class CachedEngine:
    """Lưu từng câu đã đọc ra đĩa: chạy lại sau khi lỗi sẽ không phải đọc lại từ đầu."""

    def __init__(self, eng, cache_dir, tag):
        import hashlib
        self.eng, self.dir, self.tag, self._h = eng, Path(cache_dir), tag, hashlib.sha1
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sr, self.native_speed = eng.sr, eng.native_speed

    def synth(self, text, speed=1.0, target=None):
        key = self._h(f"{self.tag}|{text}|{speed:.3f}|{target}".encode("utf-8")).hexdigest()[:20]
        f = self.dir / f"{key}.wav"
        if f.exists():
            return read_wav(f)
        a, sr = self.eng.synth(text, speed=speed, target=target)
        write_wav(f, a, sr)
        return read_wav(f)


class PiperEngine:
    """Giọng Việt offline chạy CPU (piper). Model mặc định: vi_VN-vais1000-medium."""

    def __init__(self, model):
        try:
            from piper_tts import PiperVoice
        except ImportError:
            from piper import PiperVoice
        self.voice = PiperVoice.load(model, config_path=model + ".json")
        self.sr = self.voice.config.sample_rate

    def synth(self, text, speed=1.0, target=None):
        try:
            from piper_tts import SynthesisConfig
        except ImportError:
            from piper import SynthesisConfig
        cfg = SynthesisConfig(length_scale=1.0 / speed)
        chunks = [c.audio_float_array for c in self.voice.synthesize(text, cfg)]
        return (np.concatenate(chunks) if chunks else np.zeros(1, np.float32)), self.sr

    native_speed = True


class EdgeEngine:
    """Giọng Microsoft Edge (miễn phí, cần Internet): vi-VN-NamMinhNeural (nam), vi-VN-HoaiMyNeural (nữ)."""

    def __init__(self, voice, tmpdir):
        import edge_tts  # noqa: F401
        self.voice, self.tmp, self.sr = voice, Path(tmpdir), 24000

    def synth(self, text, speed=1.0, target=None):
        import time
        import edge_tts
        mp3 = self.tmp / "_edge.mp3"
        rate = f"{int(round((speed - 1) * 100)):+d}%"
        waits = [3, 6, 12, 20, 30, 45, 60]  # Microsoft hay ngắt kết nối khi gửi dồn dập -> chờ rồi thử lại
        for attempt, w in enumerate(waits + [None]):
            # lần thử thứ 3 trở đi thêm dấu chấm cuối câu (vài câu quá ngắn bị dịch vụ từ chối)
            t = text if attempt < 2 or text.endswith((".", "?", "!")) else text + "."
            try:
                if mp3.exists():
                    mp3.unlink()

                async def go():
                    await edge_tts.Communicate(t, self.voice, rate=rate).save(str(mp3))
                asyncio.run(go())
                if mp3.exists() and mp3.stat().st_size > 500:
                    break
                raise RuntimeError("không nhận được âm thanh")
            except Exception as e:
                if w is None:
                    raise TTSUnavailable(f"Edge TTS từ chối liên tục ({type(e).__name__})")
                print(f"  Edge TTS lỗi ({type(e).__name__}), chờ {w} giây rồi thử lại…", flush=True)
                time.sleep(w)
        time.sleep(0.3)  # giãn nhịp gửi để tránh bị chặn
        wav = self.tmp / "_edge.wav"
        to_wav_mono(mp3, wav, self.sr)
        return read_wav(wav)

    native_speed = True


def slug(s):
    """'Ngọc Huyền' -> 'ngochuyen' (bỏ dấu, chữ thường) — để gõ tên giọng không dấu cũng được."""
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s.lower())


def load_vieneu(mode="v3turbo"):
    try:
        from vieneu import Vieneu
    except ImportError:
        sys.exit("Chưa cài VieNeu-TTS. Chạy: python -m pip install vieneu")
    print("  Đang nạp VieNeu-TTS (lần đầu sẽ tải model từ HuggingFace, cần mạng và chờ vài phút)…", flush=True)
    return Vieneu(mode=mode)


def vieneu_voice_names(tts):
    return [name for _, name in tts.list_preset_voices()]


def match_vieneu_voice(tts, wanted):
    names = vieneu_voice_names(tts)
    if wanted in names:
        return wanted
    hit = [n for n in names if slug(n) == slug(wanted)]
    if hit:
        return hit[0]
    sys.exit(f"Không có giọng '{wanted}' trong VieNeu. Các giọng có sẵn:\n  " + "\n  ".join(names))


class VieNeuEngine:
    """VieNeu-TTS (github.com/pnnbao97/VieNeu-TTS): giọng Việt miễn phí, chạy được bằng CPU,
    25 giọng có sẵn (--voice "Ngọc Huyền") hoặc nhân bản giọng từ đoạn mẫu 3–8 giây (--ref-audio)."""

    def __init__(self, voice=None, ref_audio=None, tmpdir=None, mode="v3turbo"):
        self.tts = load_vieneu(mode)
        self.sr = int(getattr(self.tts, "sample_rate", 48000))
        self.ref = str(Path(ref_audio).resolve()) if ref_audio else None
        self.voice = None if self.ref else (match_vieneu_voice(self.tts, voice) if voice else None)
        self.tmp = Path(tmpdir or tempfile.mkdtemp())
        self._last = {}
        print(f"  Giọng: {'nhân bản từ ' + Path(self.ref).name if self.ref else (self.voice or 'mặc định')}")

    def synth(self, text, speed=1.0, target=None):
        a = self._last.get(text)
        if a is None:  # VieNeu không có tham số tốc độ -> đọc 1 lần, chỉnh nhanh/chậm bằng atempo
            kw = {"ref_audio": self.ref} if self.ref else ({"voice": self.voice} if self.voice else {})
            a = np.asarray(self.tts.infer(text, **kw), dtype=np.float32).reshape(-1)
            self._last = {text: a}
        f = speed
        if target:
            f = max(f, (len(a) / self.sr) / float(target))
        f = min(max(f, 0.7), 1.5)
        return (atempo(a, self.sr, f, self.tmp) if abs(f - 1) > 0.01 else a), self.sr

    native_speed = False


class VoiceStudioEngine:
    """OmniVoice qua VoiceStudio (github.com/LatentForge/VoiceStudio). Cần GPU NVIDIA.
    Có thể nhân bản giọng: --ref-audio đoạn 5–15 giây giọng gốc sạch + --ref-text đúng lời đoạn đó."""

    def __init__(self, model_id, ref_audio=None, ref_text=None, instruct=None, device=None):
        import torch
        from voicestudio.models.ommivoice import OmniVoiceForConditionalGeneration, OmniVoiceProcessor
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        if self.device == "cpu":
            print("  ! Không thấy GPU CUDA — OmniVoice chạy CPU sẽ rất chậm.")
        self.proc = OmniVoiceProcessor.from_pretrained(model_id)
        self.model = OmniVoiceForConditionalGeneration.from_pretrained(model_id).to(self.device).eval()
        try:
            self.proc.audio_tokenizer.to(self.device)
        except Exception:
            pass
        self.sr = self.proc.sampling_rate
        self.ref = None
        if ref_audio:
            tmp = Path(tempfile.mkdtemp()) / "ref.wav"
            to_wav_mono(ref_audio, tmp, 24000)  # mọi định dạng -> wav mono 24 kHz
            a, sr = read_wav(tmp)
            # mã hoá giọng mẫu một lần, dùng lại cho mọi câu
            self.ref = {"reference_audio_codes": self.proc.encode_audio(a, sampling_rate=sr)}
            if ref_text:
                self.ref["reference_text"] = ref_text
            else:
                print("  ! Nên truyền --ref-text (lời của giọng mẫu); nếu thiếu, OmniVoice sẽ tự nhận dạng.")
        self.instruct = None if self.ref else instruct

    def synth(self, text, speed=1.0, target=None):
        kw = dict(text=text, language="vi")
        if self.ref:
            kw.update(self.ref)
        if self.instruct:
            kw["instruct"] = self.instruct
        if target:
            kw["duration"] = float(target)
        elif speed != 1.0:
            kw["speed"] = float(speed)
        inputs = self.proc(**kw)
        codes = self.model.generate(**inputs)
        wav = self.proc.batch_decode(codes)[0]
        wav = np.asarray(wav, dtype=np.float32).reshape(-1)
        return wav, self.sr

    native_speed = False


def word_times(text, a, sr, offset):
    """Ước lượng thời điểm từng từ trong câu vừa đọc: chia thời lượng tiếng nói theo độ dài âm tiết,
    cộng thêm khoảng nghỉ ở dấu phẩy/chấm. Giọng TTS đọc đều nên đủ khớp để tô sáng từng từ."""
    toks = text.split()
    if not toks or len(a) == 0:
        return []
    env = np.abs(a)
    idx = np.where(env > max(0.02, 0.08 * float(env.max())))[0]
    t0, t1 = (idx[0] / sr, idx[-1] / sr) if len(idx) else (0.0, len(a) / sr)
    w = []
    for t in toks:
        w.append(1.0 + 0.15 * len(re.sub(r"\W", "", t)))
        w.append(2.2 if re.search(r"[.?!…—]$", t) else (1.3 if re.search(r"[,;:]$", t) else 0.0))
    total = sum(w) - w[-1]  # khoảng nghỉ sau từ cuối không tính
    scale = (t1 - t0) / total if total > 0 else 0
    out, t = [], t0
    for i, tok in enumerate(toks):
        d = w[2 * i] * scale
        out.append({"w": tok, "s": round(offset + t, 3), "e": round(offset + t + d, 3)})
        t += d + w[2 * i + 1] * scale
    return out


def build_units(items, max_gap=0.35, max_len=7.0):
    """Gộp các dòng phụ đề sát nhau thành một câu nói để giọng đọc liền mạch."""
    units = []
    for it in items:
        if units:
            u = units[-1]
            gap = it["start"] - u["end"]
            if gap <= max_gap and it["end"] - u["start"] <= max_len and not re.search(r"[.?!…]$", u["text"]):
                # dòng sau viết hoa = câu mới -> ngắt bằng dấu chấm cho giọng nghỉ tự nhiên
                if it["text"][:1].isupper():
                    sep = " " if re.search(r"[.?!…]$", u["text"]) else ". "
                else:  # câu nối tiếp: đọc liền, chỉ nghỉ ở dấu phẩy có sẵn trong bản dịch
                    sep = " "
                u["text"] += sep + it["text"]; u["end"] = it["end"]
                continue
        units.append(dict(it))
    return units


def cmd_dub(args):
    need("ffmpeg")
    items = read_srt(args.script)
    slow = float(getattr(args, "slow", 1.0) or 1.0)
    total = probe_duration(args.video) * slow if args.video else (items[-1]["end"] + 2 if items else 1)
    tmp = Path(tempfile.mkdtemp(prefix="dub_"))
    if args.engine == "piper":
        model = args.piper_model or str(HERE / "models" / "vi_VN-vais1000-medium.onnx")
        if not Path(model).exists():
            sys.exit(f"Không thấy model piper: {model}\nChạy: python vietsub_dub.py get-voice")
        eng = PiperEngine(model)
    elif args.engine == "edge":
        eng = EdgeEngine(args.voice or "vi-VN-NamMinhNeural", tmp)
    elif args.engine == "vieneu":
        eng = VieNeuEngine(args.voice, getattr(args, "ref_audio", None), tmp, getattr(args, "vieneu_mode", "v3turbo"))
    else:
        eng = VoiceStudioEngine(args.vs_model, args.ref_audio, args.ref_text, args.vs_instruct)
    tag = f"{args.engine}|{getattr(args, 'voice', None)}|{getattr(args, 'ref_audio', None)}"
    cache_dir = Path(args.out).resolve().parent / "tts_cache"
    eng = CachedEngine(eng, cache_dir, tag)
    sr = eng.sr
    units = build_units(items)
    print(f"[dub] {len(units)} câu, engine={args.engine} (câu đã đọc được lưu ở {cache_dir.name})")
    track = np.zeros(int((total + 5) * sr), np.float32)
    cursor = 0.0
    report, words = [], []
    k = 0
    try:
        for k, u in enumerate(units):
            start = max(u["start"], cursor)
            nxt = units[k + 1]["start"] if k + 1 < len(units) else total
            slot = max(0.4, nxt - start - 0.08)
            a, _ = eng.synth(u["text"], speed=args.speed, target=None)
            a = trim_silence(a, sr)
            d = len(a) / sr
            if d > slot:
                need_f = d / slot
                if eng.native_speed:
                    f1 = min(need_f, args.max_speed)
                    a, _ = eng.synth(u["text"], speed=args.speed * f1)
                else:
                    a, _ = eng.synth(u["text"], target=max(slot, d / args.max_speed))
                a = trim_silence(a, sr)
                d = len(a) / sr
                if d > slot:  # vẫn dài: tăng tốc thêm bằng atempo (tối đa 1.25x)
                    a = atempo(a, sr, min(d / slot, 1.25), tmp)
                    d = len(a) / sr
            i0 = int(start * sr)
            if i0 + len(a) > len(track):
                track = np.concatenate([track, np.zeros(i0 + len(a) - len(track), np.float32)])
            track[i0:i0 + len(a)] += a * args.gain
            cursor = start + d + 0.06
            report.append({"start": round(start, 2), "dur": round(d, 2), "slot": round(slot, 2), "text": u["text"]})
            words += word_times(u["text"], a, sr, start)
            if k % 20 == 0:
                print(f"  {k}/{len(units)}", flush=True)
    except TTSUnavailable as e:
        sys.exit(f"\n[dub] {e}. Đã lưu {k}/{len(units)} câu vào {cache_dir.name}. Đợi 5–10 phút rồi chạy lại, "
                 f"công cụ sẽ làm tiếp từ câu {k + 1}.\n"
                 f"Hoặc dùng giọng offline: chạy 'python vietsub_dub.py get-voice' rồi thêm --engine piper.")
    track = track[: int(total * sr)]
    peak = float(np.max(np.abs(track))) or 1.0
    track = track * min(1.0, 0.95 / peak)
    write_wav(args.out, track, sr)
    over = [r for r in report if r["dur"] > r["slot"] + 0.05]
    Path(args.out).with_suffix(".log.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    Path(args.out).with_suffix(".words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    print(f"[dub] -> {args.out}  ({len(over)} câu dài hơn chỗ trống, đã đẩy lùi câu sau)")
    shutil.rmtree(tmp, ignore_errors=True)


# ----------------------------------------------------------------------------- 5) RENDER
def ass_time(t):
    cs = int(round(max(0, t) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def write_ass(path, items, W, H, box, font, size_ratio, notes=()):
    fs = int(round(min(W, H) * size_ratio * (1.15 if H > W else 1.0)))  # video dọc: chữ to hơn chút
    box_cx, box_cy = W / 2, (box[1] + box[3] / 2) * H
    margin_v = int(round(H - box_cy - fs * 0.5))
    out = Path(path)
    with open(out, "w", encoding="utf-8") as f:
        f.write("[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n")
        f.write(f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n")
        f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding\n")
        f.write(f"Style: VI,{font},{fs},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,"
                f"{max(2, fs // 16)},{max(1, fs // 40)},2,{W // 20},{W // 20},{margin_v},1\n")
        f.write(f"Style: NOTE,{font},{fs},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,"
                f"{max(2, fs // 16)},{max(1, fs // 40)},5,0,0,0,1\n\n")
        f.write("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        for it in items:
            txt = it["text"].replace("\n", "\\N")
            # canh giữa vùng làm mờ (dòng dài tự xuống 2 dòng vẫn nằm giữa vùng mờ)
            f.write(f"Dialogue: 0,{ass_time(it['start'])},{ass_time(it['end'])},VI,,0,0,0,,"
                    f"{{\\an5\\pos({box_cx:.0f},{box_cy:.0f})}}{txt}\n")
        for n in notes:  # chữ chú thích trên hình (không phải lời thoại), đặt đúng chỗ chữ gốc
            x, y, w, h = n["box"]
            avail = max(w * W, 0.8 * W)  # chữ Việt được phép rộng hơn vùng chữ gốc
            nfs = int(round(min(h * H * 0.75, fs * 0.9, avail / (max(len(n["text"]), 1) * 0.5))))
            txt = n["text"].replace("\n", "\\N")
            f.write(f"Dialogue: 1,{ass_time(n['start'])},{ass_time(n['end'])},NOTE,,0,0,0,,"
                    f"{{\\pos({(x + w / 2) * W:.0f},{(y + h / 2) * H:.0f})\\fs{nfs}\\q2}}{txt}\n")


def _norm_tok(t):
    return re.sub(r"[^\w%]", "", t.lower())


# Từ ghép hay gặp: tránh cắt ngang khi chia cụm phụ đề TikTok (vd "Hai hòn cha | xứ cũng vậy")
_COMPOUNDS = {
    "cha xứ", "nhà thờ", "ngón chân", "ngón tay", "thiên tài", "nửa mùa", "bóng bay", "xưng tội", "mái vòm",
    "nhà máy", "tương cà", "máy bơm", "thành phố", "thị trấn", "vũ trụ", "trái đất", "kim cương", "chửi thề",
    "cúc áo", "bánh mì", "máy phát", "phát điện", "bạn gái", "bạn trai", "chong chóng", "tân tinh", "ma sát",
    "đụ má", "đậu má", "con mẹ", "mẹ nó", "vãi chưởng", "xuất chúng", "cảnh sát", "điện thoại", "máy tính",
    "khoai tây", "tủ lạnh", "nhà vệ sinh", "bồn cầu", "xe hơi", "ô tô", "máy bay", "lều tuyết", "que diêm",
    "xà lim", "mọt gông", "trượt tuyết", "kim hoàn", "lắc sơn", "bàn ăn", "nhà hàng", "bác sĩ", "bệnh viện",
}


def _breaks_compound(toks, cut):
    """Cắt giữa toks[cut-1] và toks[cut] có làm đứt từ ghép không."""
    import unicodedata
    if cut <= 0 or cut >= len(toks):
        return False

    def norm(t):
        return unicodedata.normalize("NFC", re.sub(r"[^\w]", "", t.lower()))
    return f"{norm(toks[cut - 1])} {norm(toks[cut])}" in _COMPOUNDS


def _balanced_split(ids, toks, max_words, max_chars):
    """Chia 1 đoạn thành ít cụm nhất có thể (mỗi cụm ≤ max_words từ, ≤ max_chars ký tự),
    các cụm dài gần bằng nhau, tránh cụm chỉ có 1 từ (vd "Điện miễn phí | vãi chưởng." thay vì "… vãi | chưởng.")."""
    n = len(ids)

    def clen(a, b):
        return len(" ".join(toks[a:b]))

    def ok(a, b):
        return b - a <= max_words and (clen(a, b) <= max_chars or b - a == 1)
    # hơi dài hơn giới hạn một chút thì vẫn để nguyên cụm (khi vẽ sẽ tự xuống 2 dòng),
    # tránh cắt ngang từ ghép như "một thiên | tài nửa mùa"
    if ok(0, n) or (n <= max_words + 1 and clen(0, n) <= max_chars * 1.15):
        return [ids]
    for k in range(2, n + 1):
        # best[j][m] = (điểm, các mốc cắt) cho j từ đầu chia thành m cụm;
        # điểm = (số cụm 1 từ, số từ ghép bị cắt, cụm dài nhất)
        best = {(0, 0): ((0, 0, 0), [])}
        for m in range(1, k + 1):
            for j in range(1, n + 1):
                cand = None
                for i in range(m - 1, j):
                    if (i, m - 1) not in best or not ok(i, j):
                        continue
                    (sing, brk, mx), cuts = best[(i, m - 1)]
                    sc = (sing + (j - i == 1), brk + _breaks_compound(toks, i), max(mx, clen(i, j)))
                    if cand is None or sc < cand[0]:
                        cand = (sc, cuts + [j])
                if cand:
                    best[(j, m)] = cand
        if (n, k) in best:
            cuts = [0] + best[(n, k)][1]
            return [ids[a:b] for a, b in zip(cuts, cuts[1:])]
    return [[i] for i in ids]


def karaoke_chunks(subs, words, max_words=5, max_chars=26):
    """Gán thời điểm cho từng từ của vietsub (theo giọng lồng tiếng nếu có), rồi cắt thành cụm đều nhau,
    không để chữ đứng lẻ, không cắt ngang từ ghép."""
    disp = [(li, tok) for li, it in enumerate(subs) for tok in it["text"].replace("\n", " ").split()]
    times = [None] * len(disp)
    if words:
        a = [_norm_tok(t) for _, t in disp]
        b = [_norm_tok(w["w"]) for w in words]
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "equal":
                for k in range(i2 - i1):
                    times[i1 + k] = (words[j1 + k]["s"], words[j1 + k]["e"])
            elif op == "replace":  # vd "5" <-> "năm": chia đều khoảng thời gian của phần đọc tương ứng
                s0, e0 = words[j1]["s"], words[j2 - 1]["e"]
                n = i2 - i1
                for k in range(n):
                    times[i1 + k] = (s0 + (e0 - s0) * k / n, s0 + (e0 - s0) * (k + 1) / n)

    chunks = []
    for li, it in enumerate(subs):
        ids = [i for i, (l, _) in enumerate(disp) if l == li]
        if not ids:
            continue
        timed = [i for i in ids if times[i] is not None]
        # dòng không lồng tiếng (tiếng cười, tiếng Anh…) hoặc không khớp: chia đều theo thời gian của phụ đề
        if len(timed) < max(1, len(ids) // 2) or not (it["start"] - 1.5 <= times[timed[0]][0] <= it["end"] + 3):
            n = len(ids)
            for k, i in enumerate(ids):
                times[i] = (it["start"] + (it["end"] - it["start"]) * k / n,
                            it["start"] + (it["end"] - it["start"]) * (k + 1) / n)
        else:  # từ có trên phụ đề nhưng giọng không đọc: không tô sáng, giữ theo từ trước
            last = times[timed[0]]
            for i in ids:
                if times[i] is None:
                    times[i] = (last[1], last[1])
                last = times[i]
        full_chars = len(" ".join(disp[j][1] for j in ids))
        if len(ids) <= max_words and full_chars <= max_chars:
            chunks.append(ids)
        else:
            # Ưu tiên tách tại dấu câu nếu hai nửa đều đủ dài, sau đó chia cân phần còn lại
            segs, cur = [], []
            for pos_i, i in enumerate(ids):
                cur.append(i)
                rem_after = len(ids) - pos_i - 1
                if rem_after >= 2 and len(cur) >= 3 and re.search(r"[.?!…,;:—]$", disp[i][1]):
                    segs.append(cur)
                    cur = []
            if cur:
                if len(cur) == 1 and segs:
                    segs[-1].extend(cur)
                else:
                    segs.append(cur)
            for seg in segs:
                chunks.extend(_balanced_split(seg, [disp[i][1] for i in seg], max_words, max_chars))
    events = []
    for k, c in enumerate(chunks):
        s0 = times[c[0]][0]
        e0 = max(times[c[-1]][1], s0 + 0.4) + 0.25
        if k + 1 < len(chunks):
            nxt = times[chunks[k + 1][0]][0]
            e0 = min(e0, nxt) if nxt > s0 else e0
            if 0 < nxt - e0 < 0.5:
                e0 = nxt  # nối liền cụm sau, tránh nháy
        events.append({"start": s0, "end": max(e0, s0 + 0.3),
                       "words": [(disp[i][1], times[i][0], times[i][1]) for i in c]})
    return events


def text_width_fn(fontpath):
    """Hàm đo bề rộng chữ (px) theo đúng cách libass đặt cỡ chữ: Fontsize = winAscent + winDescent."""
    import unicodedata
    try:
        from fontTools.ttLib import TTFont
        tt = TTFont(str(fontpath))
        cmap, hmtx, os2 = tt.getBestCmap(), tt["hmtx"], tt["OS/2"]
        k = 1.0 / ((os2.usWinAscent + os2.usWinDescent) or tt["head"].unitsPerEm)

        def width(text, fs):
            t = unicodedata.normalize("NFC", text)
            return sum(hmtx[cmap.get(ord(c), ".notdef")][0] for c in t) * k * fs
    except Exception:  # không có fontTools: ước lượng thô
        def width(text, fs):
            return sum(0.62 if c.isupper() else 0.25 if c == " " else 0.5 for c in text) * fs * 0.82
    return width


def layout_karaoke(words, fs, width, avail, scale, allow_shrink_1line=False):
    """Xếp chữ cố định cho 1 cụm: trả [(x_tâm, dòng)], số dòng và hệ số thu gọn.
    Khoảng cách giữa các chữ đủ rộng để chữ đang sáng (kể cả khi phóng to) không chạm chữ bên cạnh."""
    ws = [width(w, fs) for w in words]
    sp = width(" ", fs)
    # khoảng cách như khi phóng to 120%, kể cả kiểu phát sáng không phóng to (cho chữ thoáng, dễ đọc)
    gap = max(1.15 * sp, 0.7 * sp + (max(scale, 1.2) - 1) / 2 * max(ws))

    def line_w(seg):
        return sum(ws[i] for i in seg) + gap * (len(seg) - 1)

    idx = list(range(len(words)))
    lines = [idx]
    wrap_limit = (avail / 0.84) if allow_shrink_1line else avail
    if len(idx) > 1 and line_w(idx) > wrap_limit:  # quá rộng -> 2 dòng, chia cho cân
        cut = min(range(1, len(idx)), key=lambda c: max(line_w(idx[:c]), line_w(idx[c:])))
        lines = [idx[:cut], idx[cut:]]
    shrink = min(1.0, avail / max(line_w(seg) for seg in lines))
    out = [None] * len(words)
    for li, seg in enumerate(lines):
        x = -line_w(seg) * shrink / 2
        for i in seg:
            out[i] = (x + ws[i] * shrink / 2, li)
            x += (ws[i] + gap) * shrink
    return out, len(lines), shrink


def write_ass_karaoke(path, events, W, H, box, font, size_ratio, notes=(), fontpath=None, scale=1.2, glow=False):
    """Phụ đề kiểu TikTok: mỗi chữ là một dòng ASS riêng đặt bằng \\pos cố định.
    Nếu glow=True: từ đang đọc phát sáng vàng rực (hào quang KAGLOW + đổi màu, không phóng to).
    Nếu glow=False: từ đang đọc đổi màu vàng và phóng to theo scale."""
    fs = int(round(min(W, H) * size_ratio))
    cx, base_cy = W / 2, (box[1] + box[3] / 2) * H
    width = text_width_fn(fontpath) if fontpath and Path(fontpath).exists() else text_width_fn("")
    avail = W - 2 * (W // 16)
    lh = fs * 1.12
    if glow:
        scale = 1.0
    sc = int(round(scale * 100))
    allow_1line = W > H
    with open(path, "w", encoding="utf-8") as f:
        f.write("[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n")
        f.write(f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n")
        f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding\n")
        glow_bord = max(6, fs // 7)
        glow_blur = max(6, fs // 6)
        f.write(f"Style: KAGLOW,{font},{fs},&H00EEFF,&H000000FF,&H00C8FF,&H00000000,0,0,0,0,100,100,0,0,1,"
                f"{glow_bord},0,5,0,0,0,1\n")
        f.write(f"Style: KA,{font},{fs},&H00FFFFFF,&H000000FF,&H00000000,&H99000000,0,0,0,0,100,100,0,0,1,"
                f"{max(3, fs // 11)},{max(2, fs // 28)},5,0,0,0,1\n")
        nfs = int(round(min(W, H) * 0.055))
        f.write(f"Style: NOTE,{font},{nfs},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,"
                f"{max(2, nfs // 16)},{max(1, nfs // 40)},5,0,0,0,1\n\n")
        f.write("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        for ev in events:
            words = [w for w, _, _ in ev["words"]]
            pos, nl, shrink = layout_karaoke(words, fs, width, avail, scale, allow_shrink_1line=allow_1line)
            fs_tag = f"\\fs{fs * shrink:.0f}" if shrink < 0.999 else ""
            cy = min(base_cy, H - (nl * lh * shrink) / 2 - max(10, H * 0.01))
            t0, t1 = ass_time(ev["start"]), ass_time(ev["end"])
            for (w, s, e), (x, li) in zip(ev["words"], pos):
                a = int(round((s - ev["start"]) * 1000))
                b = int(round((e - ev["start"]) * 1000))
                y = cy + (li - (nl - 1) / 2) * lh * shrink
                tag = f"{{\\an5\\pos({cx + x:.1f},{y:.1f}){fs_tag}"
                if b - a >= 40:  # từ được đọc: nổi bật khi tới lượt, rồi trở lại trắng
                    off = max(b - 40, a + 70)  # tắt ngay trước khi từ sau sáng lên -> chỉ 1 từ nổi bật
                    if glow:
                        gs0 = ass_time(s)
                        gs1 = ass_time(max(e, s + 0.08))
                        f.write(f"Dialogue: 0,{gs0},{gs1},KAGLOW,,0,0,0,,"
                                f"{{\\an5\\pos({cx + x:.1f},{y:.1f}){fs_tag}\\blur{glow_blur}\\1a&H55&\\3a&H28&\\fad(55,55)}}{w}\n")
                        tag += (f"\\t({a},{a + 60},\\1c&H00EEFF&)"
                                f"\\t({off},{off + 60},\\1c&HFFFFFF&)")
                    else:
                        if abs(scale - 1.0) > 1e-3:
                            tag += (f"\\t({a},{a + 70},\\fscx{sc}\\fscy{sc}\\1c&H00E6FF&)"
                                    f"\\t({off},{off + 60},\\fscx100\\fscy100\\1c&HFFFFFF&)")
                        else:
                            tag += (f"\\t({a},{a + 70},\\1c&H00E6FF&)"
                                    f"\\t({off},{off + 60},\\1c&HFFFFFF&)")
                f.write(f"Dialogue: 1,{t0},{t1},KA,,0,0,0,,{tag}}}{w}\n")
        for n in notes:
            x, y, w, h = n["box"]
            avail_n = max(w * W, 0.8 * W)
            nf = int(round(min(h * H * 0.75, nfs * 0.9, avail_n / (max(len(n["text"]), 1) * 0.5))))
            f.write(f"Dialogue: 1,{ass_time(n['start'])},{ass_time(n['end'])},NOTE,,0,0,0,,"
                    f"{{\\pos({(x + w / 2) * W:.0f},{(y + h / 2) * H:.0f})\\fs{nf}\\q2}}{n['text']}\n")


def merge_intervals(items, pad=0.25, join=0.6):
    iv = sorted((max(0, it["start"] - pad), it["end"] + pad) for it in items)
    out = []
    for a, b in iv:
        if out and a - out[-1][1] <= join:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _visual_len(text):
    """Ước lượng bề rộng tương đối của 1 dòng phụ đề để co giãn vùng mờ khi không có blur_boxes.json."""
    total = 0.0
    for ch in text.replace("\n", " "):
        if CJK.match(ch):
            total += 1.0
        elif ch == " ":
            total += 0.28
        elif ch.isupper():
            total += 0.62
        else:
            total += 0.50
    return max(1.0, total)


def _estimate_cue_boxes(blur_items, overall_box):
    """Ước lượng khung mờ ôm sát từng câu từ số ký tự khi không có blur_boxes.json từ OCR."""
    ox, oy, ow, oh = overall_box
    cx, cy = ox + ow * 0.5, oy + oh * 0.5
    is_single_cjk = any(CJK.search(it["text"]) for it in blur_items) and all("\n" not in it["text"] for it in blur_items)
    # Làm gọn chiều cao cho phụ đề 1 dòng nếu hộp tổng quá cao (thường do lề cũ dư thừa)
    ch = min(oh, 0.088) if (is_single_cjk and oh > 0.095) else oh
    lens = [_visual_len(it["text"]) for it in blur_items]
    ref_len = max(float(np.percentile(lens, 98)), 6.0) if lens else 10.0
    cues = []
    for it, vl in zip(blur_items, lens):
        ratio = min(1.0, max(0.16, (vl + 1.0) / (ref_len + 1.0)))
        cw = max(0.08, ow * ratio)
        cues.append({
            "start": it["start"],
            "end": it["end"],
            "box": [round(max(0.0, cx - cw * 0.5), 4), round(max(0.0, cy - ch * 0.5), 4),
                    round(min(1.0, cw), 4), round(min(1.0, ch), 4)],
        })
    return cues


def make_pill_mask(ew, eh, rx, ry, rw, rh, feather):
    """Tạo mặt nạ bo tròn ôm sát chữ với viền mờ gọn (không phình to ra ngoài cảnh nền)."""
    inset = int(round(feather * 0.2))
    ix0 = float(rx + min(inset, max(0, rw // 6)))
    iy0 = float(ry + min(inset, max(0, rh // 6)))
    ix1 = float(rx + rw - min(inset, max(0, rw // 6)))
    iy1 = float(ry + rh - min(inset, max(0, rh // 6)))
    cx, cy = 0.5 * (ix0 + ix1), 0.5 * (iy0 + iy1)
    hx, hy = max(1.0, 0.5 * (ix1 - ix0)), max(1.0, 0.5 * (iy1 - iy0))
    r = min(hx, hy, max(8.0, hy * 0.45))
    yy, xx = np.mgrid[0:eh, 0:ew].astype(np.float32)
    qx = np.abs(xx - cx) - (hx - r)
    qy = np.abs(yy - cy) - (hy - r)
    dist = np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0)) + np.minimum(np.maximum(qx, qy), 0.0) - r
    t = np.clip(dist / float(max(1, feather)), 0.0, 1.0)
    smooth = 1.0 - (t * t * t * (t * (t * 6.0 - 15.0) + 10.0))
    return np.clip(np.round(np.power(np.clip(smooth, 0.0, 1.0), 1.1) * 255.0), 0, 255).astype(np.uint8)


def build_dynamic_mask_video(path, cue_boxes, W, H, ex, ey, ew, eh, dur, mask_fps=10.0):
    """Xuất 1 video mặt nạ xám nhẹ (ew x eh) co giãn theo từng câu hội thoại -> ffmpeg chỉ chạy 1 lần gblur."""
    pad_t = 0.14
    fade_t = 0.10
    events = []
    for c in cue_boxes:
        s0, e0 = max(0.0, float(c["start"]) - pad_t), float(c["end"]) + pad_t
        bx0, by0, bw, bh = c["box"]
        events.append((s0, e0, bx0 * W, by0 * H, (bx0 + bw) * W, (by0 + bh) * H))
    events.sort(key=lambda e: e[0])
    # Gom khoảng có chữ để chỉ fade khi bắt đầu/kết thúc đoạn im lặng
    active_iv = []
    for s0, e0, *_ in events:
        if active_iv and s0 <= active_iv[-1][1] + 0.25:
            active_iv[-1][1] = max(active_iv[-1][1], e0)
        else:
            active_iv.append([s0, e0])

    n_frames = max(1, int(np.ceil(dur * mask_fps)) + 1)
    empty = np.zeros((eh, ew), dtype=np.uint8).tobytes()
    cache = {}
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{ew}x{eh}", "-r", f"{mask_fps}",
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
        str(path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    ei = 0
    ai = 0
    try:
        for k in range(n_frames):
            t = k / mask_fps
            while ei < len(events) and events[ei][1] < t:
                ei += 1
            active = []
            j = ei
            while j < len(events) and events[j][0] <= t:
                if events[j][1] >= t:
                    active.append(events[j])
                j += 1
            if not active:
                proc.stdin.write(empty)
                continue
            x0 = min(a[2] for a in active)
            y0 = min(a[3] for a in active)
            x1 = max(a[4] for a in active)
            y1 = max(a[5] for a in active)
            rx = max(0, int(round((x0 - ex) / 4.0)) * 4)
            ry = max(0, int(round((y0 - ey) / 4.0)) * 4)
            rw = min(ew - rx, max(12, int(round((x1 - x0) / 4.0)) * 4))
            rh = min(eh - ry, max(12, int(round((y1 - y0) / 4.0)) * 4))
            feather = max(8, min(int(round(H * 0.015)), int(round(rh * 0.35)), int(round(rw * 0.20))))
            key = (rx, ry, rw, rh, feather)
            mask = cache.get(key)
            if mask is None:
                mask = make_pill_mask(ew, eh, rx, ry, rw, rh, feather)
                cache[key] = mask
            while ai < len(active_iv) and active_iv[ai][1] < t:
                ai += 1
            alpha_s = 1.0
            if ai < len(active_iv):
                a0, a1 = active_iv[ai]
                if t - a0 < fade_t:
                    alpha_s = max(0.0, (t - a0) / fade_t)
                elif a1 - t < fade_t:
                    alpha_s = max(0.0, (a1 - t) / fade_t)
            if alpha_s < 0.99:
                proc.stdin.write(np.clip(np.round(mask.astype(np.float32) * alpha_s), 0, 255).astype(np.uint8).tobytes())
            else:
                proc.stdin.write(mask.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg không tạo được mặt nạ động (exit {rc})")


def cmd_render(args):
    need("ffmpeg")
    video = Path(args.video).resolve()
    work = Path(args.workdir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    srcW, srcH, srcFps = probe_video(video)
    slow = float(getattr(args, "slow", 1.0) or 1.0)  # >1: làm chậm video gốc để giọng Việt đủ chỗ
    dur = probe_duration(video) * slow
    short = min(srcW, srcH)  # --height áp cho cạnh ngắn: video dọc 1080 -> 1080x1920
    k = (args.height or short) / short
    W, H = int(round(srcW * k / 2)) * 2, int(round(srcH * k / 2)) * 2
    fps = args.fps or srcFps

    if args.blur_box == "auto":
        bj = work / "blur_box.json"
        box = json.loads(bj.read_text())["blur_box"] if bj.exists() else [0.1875, 0.876, 0.625, 0.096]
    else:
        box = [float(v) for v in args.blur_box.split(",")]
    bx, by = int(box[0] * W) // 2 * 2, int(box[1] * H) // 2 * 2
    bw, bh = int(box[2] * W) // 2 * 2, int(box[3] * H) // 2 * 2

    subs = read_srt(args.subs)
    blur_items = read_srt(args.blur_srt) if args.blur_srt else subs
    blur_mode = getattr(args, "blur_mode", "dynamic") or "dynamic"
    render_dur = min(dur, args.limit) if args.limit else dur

    def soft_mask(path, x, y, w, h):
        """Mặt nạ bo tròn 4 góc với viền mờ translucent giảm dần đều ra ngoài (không bị cắt cứng ở mép)."""
        feather = max(12, min(int(round(H * 0.022)), int(round(h * 0.42)), int(round(w * 0.25))))
        inset = int(round(feather * 0.25))
        out_pad = feather - inset + 4
        ex = max(0, ((x - out_pad) // 2) * 2)
        ey = max(0, ((y - out_pad) // 2) * 2)
        ex2 = min(W, ((x + w + out_pad + 1) // 2) * 2)
        ey2 = min(H, ((y + h + out_pad + 1) // 2) * 2)
        ew, eh = max(2, ex2 - ex), max(2, ey2 - ey)
        imwrite(path, make_pill_mask(ew, eh, x - ex, y - ey, w, h, feather))
        return ex, ey, ew, eh

    use_dynamic = (blur_mode == "dynamic" and args.blur_when != "always" and bool(blur_items))
    if use_dynamic:
        bb_path = work / "blur_boxes.json"
        if bb_path.exists():
            cue_boxes = json.loads(bb_path.read_text(encoding="utf-8"))
        else:
            cue_boxes = _estimate_cue_boxes(blur_items, box)
        if cue_boxes:
            out_pad = max(14, int(round(H * 0.018)))
            ux0 = min(c["box"][0] for c in cue_boxes) * W
            uy0 = min(c["box"][1] for c in cue_boxes) * H
            ux1 = max(c["box"][0] + c["box"][2] for c in cue_boxes) * W
            uy1 = max(c["box"][1] + c["box"][3] for c in cue_boxes) * H
            ex = max(0, (int(ux0 - out_pad) // 2) * 2)
            ey = max(0, (int(uy0 - out_pad) // 2) * 2)
            ex2 = min(W, (int(ux1 + out_pad + 1) // 2) * 2)
            ey2 = min(H, (int(uy1 + out_pad + 1) // 2) * 2)
            ew, eh = max(2, ex2 - ex), max(2, ey2 - ey)
            build_dynamic_mask_video(work / "blur_mask.mp4", cue_boxes, W, H, ex, ey, ew, eh, render_dur)
            avg_bh = float(np.median([c["box"][3] * H for c in cue_boxes]))
            sigma = max(10, avg_bh / 2.2)
            mask_input = ["-i", "blur_mask.mp4"]
            mask_filter = f"[2:v]fps={fps},format=gray,scale={ew}:{eh}[m];[b][m]alphamerge[ba];[base][ba]overlay={ex}:{ey}[v1];"
            print(f"  Làm mờ động ôm sát {len(cue_boxes)} câu trong dải {ew}x{eh} tại ({ex},{ey})"
                  + ("" if bb_path.exists() else " (ước lượng theo độ dài câu)"))
        else:
            use_dynamic = False
    if not use_dynamic:
        if args.blur_when == "always":
            enable = ""
        else:
            iv = merge_intervals(blur_items)
            if iv:
                enable = ":enable='" + "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in iv) + "'"
            else:
                print("  ! Không có dòng phụ đề nào -> không làm mờ.")
                enable = ":enable='0'"
        ex, ey, ew, eh = soft_mask(work / "blur_mask.png", bx, by, bw, bh)
        sigma = max(10, bh / 2.4)
        mask_input = ["-loop", "1", "-framerate", f"{fps}", "-t", f"{dur:.3f}", "-i", "blur_mask.png"]
        mask_filter = f"[2:v]format=gray,scale={ew}:{eh}[m];[b][m]alphamerge[ba];[base][ba]overlay={ex}:{ey}{enable}[v1];"

    fontfile = Path(args.font) if args.font else HERE / "fonts" / "BeVietnamPro-Bold.ttf"
    fontsdir = work / "fonts"
    fontsdir.mkdir(exist_ok=True)
    fontname = "Be Vietnam Pro"
    if fontfile.exists():
        shutil.copy(fontfile, fontsdir / fontfile.name)
        if args.font:
            fontname = args.font_name or fontfile.stem
    notes = json.loads(Path(args.overlays).read_text(encoding="utf-8")) if getattr(args, "overlays", None) else []
    style = getattr(args, "style", "auto") or "auto"
    if style == "auto":
        style = "karaoke" if H > W else "classic"  # video dọc -> phụ đề kiểu TikTok
    if style in ("karaoke", "karaoke-glow"):
        is_glow = style == "karaoke-glow"
        wf = Path(args.dub).with_suffix(".words.json") if getattr(args, "dub", None) else None
        words = json.loads(wf.read_text(encoding="utf-8")) if wf and wf.exists() else []
        ks = getattr(args, "karaoke_size", 0.0) or (0.095 if H > W else 0.062)
        k_scale = getattr(args, "karaoke_scale", 0.0) or (1.0 if is_glow else 1.2)
        max_words = getattr(args, "karaoke_max_words", 0) or (5 if H > W else 9)
        max_chars = getattr(args, "karaoke_max_chars", 0) or (
            max(14, int(round(26 * 0.075 / ks))) if H > W else max(46, int(round(max_words * 6.0)))
        )
        events = karaoke_chunks(subs, words, max_words=max_words, max_chars=max_chars)
        write_ass_karaoke(work / "vietsub.ass", events, W, H, [bx / W, by / H, bw / W, bh / H], fontname,
                          ks, notes, fontpath=fontfile, scale=k_scale, glow=is_glow)
        mode_desc = "phát sáng không phóng to" if is_glow else "tô sáng từng từ"
        print(f"  Phụ đề kiểu TikTok ({mode_desc}): {len(events)} cụm, tối đa {max_words} từ/cụm"
              + ("" if words else " (ước lượng theo phụ đề)"))
    else:
        write_ass(work / "vietsub.ass", subs, W, H, [bx / W, by / H, bw / W, bh / H], fontname, args.font_size, notes)

    pts = f"setpts={slow:.4f}*PTS," if abs(slow - 1) > 1e-3 else ""
    vf = (f"[0:v]{pts}scale={W}:{H}:flags=bicubic,fps={fps},format=yuv420p,split[base][t];"
          f"[t]crop={ew}:{eh}:{ex}:{ey},gblur=sigma={sigma:.1f}:steps=3[b];"
          + mask_filter)
    last = "v1"
    note_inputs = []
    for k, n in enumerate(notes):  # làm mờ chữ chú thích gốc
        x, y, w, h = n["box"]
        nx, ny = max(0, int(x * W) // 2 * 2), max(0, int(y * H) // 2 * 2)
        nw, nh = min(W - nx, int(w * W) // 2 * 2), min(H - ny, int(h * H) // 2 * 2)
        nex, ney, new_, neh = soft_mask(work / f"note_mask_{k}.png", nx, ny, nw, nh)
        note_inputs += ["-loop", "1", "-framerate", f"{fps}", "-t", f"{dur:.3f}", "-i", f"note_mask_{k}.png"]
        vf += (f"[{last}]split[n{k}a][n{k}b];[n{k}b]crop={new_}:{neh}:{nex}:{ney},"
               f"gblur=sigma={max(8, nh / 2.4):.1f}:steps=3[n{k}c];[{3 + k}:v]format=gray,scale={new_}:{neh}[n{k}m];"
               f"[n{k}c][n{k}m]alphamerge[n{k}d];"
               f"[n{k}a][n{k}d]overlay={nex}:{ney}:enable='between(t,{n['start']:.2f},{n['end']:.2f})'[n{k}];")
        last = f"n{k}"
    vf += f"[{last}]subtitles=vietsub.ass:fontsdir=fonts,format=yuv420p[vout]"

    inputs = ["-i", str(video)]
    if args.dub:
        inputs += ["-i", str(Path(args.dub).resolve())]
    else:
        inputs += ["-f", "lavfi", "-t", "1", "-i", "anullsrc=r=48000:cl=stereo"]
    inputs += mask_input + note_inputs
    if args.dub:
        tempo = f"atempo={1 / slow:.4f}," if abs(slow - 1) > 1e-3 else ""
        af = (f"[0:a]{tempo}aresample=48000,aformat=channel_layouts=stereo,volume={args.orig_volume}[o];"
              f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={args.dub_volume},asplit[d1][d2];"
              f"[o][d1]sidechaincompress=threshold=0.015:ratio={args.duck}:attack=20:release=600:makeup=1[od];"
              f"[od][d2]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]")
    else:
        af = "[0:a]anull[aout]"
    out = Path(args.out).resolve()
    cmd = ["ffmpeg", "-y", "-v", "error", "-stats", *inputs,
           "-filter_complex", vf + ";" + af, "-map", "[vout]", "-map", "[aout]",
           "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf), "-pix_fmt", "yuv420p",
           *(["-maxrate", args.maxrate, "-bufsize", getattr(args, "bufsize", None) or args.maxrate]
             if getattr(args, "maxrate", None) else []),
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
           "-t", f"{min(dur, args.limit) if args.limit else dur:.3f}", str(out)]
    print(f"[render] {W}x{H} @ {fps:g}fps, làm mờ vùng {bw}x{bh} tại ({bx},{by}) -> {out}")
    run(cmd, cwd=work, quiet=False)
    print(f"[render] Xong: {out}")


# ----------------------------------------------------------------------------- nghe thử giọng VieNeu
def cmd_voices(args):
    tts = load_vieneu(args.vieneu_mode)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    items = tts.list_preset_voices()
    print(f"VieNeu có {len(items)} giọng (tên dùng cho --voice, gõ không dấu cũng được):")
    for label, name in items:
        print("  -", label)
    if args.no_samples:
        return
    print(f"\nĐang tạo file nghe thử vào {out} …")
    for k, (_, name) in enumerate(items, 1):
        f = out / f"{slug(name)}.wav"
        if f.exists():
            continue
        a = np.asarray(tts.infer(args.text, voice=name), dtype=np.float32).reshape(-1)
        write_wav(f, a, int(getattr(tts, "sample_rate", 48000)))
        print(f"  [{k}/{len(items)}] {name} -> {f.name}", flush=True)
    print("Xong. Mở thư mục trên để nghe và chọn giọng.")


# ----------------------------------------------------------------------------- tải giọng piper
def cmd_get_voice(args):
    import tarfile
    import urllib.request
    d = HERE / "models"
    d.mkdir(exist_ok=True)
    if (d / "vi_VN-vais1000-medium.onnx").exists() and (d / "vi_VN-vais1000-medium.onnx.json").exists():
        print("Giọng tiếng Việt offline đã có sẵn:", d / "vi_VN-vais1000-medium.onnx")
        return
    url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-vi_VN-vais1000-medium.tar.bz2"
    tgz = d / "voice.tar.bz2"
    print("Đang tải giọng tiếng Việt (≈64MB)…")
    urllib.request.urlretrieve(url, tgz)
    with tarfile.open(tgz) as t:
        for m in t.getmembers():
            if m.name.endswith((".onnx", ".onnx.json")):
                m.name = Path(m.name).name
                t.extract(m, d)
    tgz.unlink()
    print("Xong:", d / "vi_VN-vais1000-medium.onnx")


# ----------------------------------------------------------------------------- ALL
def scaled_srt(path, k):
    items = read_srt(path)
    lines = []
    for n, it in enumerate(items, 1):
        lines.append(f"{n}\n{ts_srt(it['start'] * k)} --> {ts_srt(it['end'] * k)}\n{it['text']}\n")
    return "\n".join(lines) + "\n"


def write_if_changed(path, text):
    path = Path(path)
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


def has(f):
    """File có tồn tại và không rỗng (file rỗng do lần chạy lỗi trước coi như chưa có)."""
    return Path(f).exists() and Path(f).stat().st_size > 0


def newer(a, b):
    return has(a) and Path(b).exists() and Path(a).stat().st_mtime > Path(b).stat().st_mtime + 1


def cmd_all(args):
    video = Path(args.video).resolve()
    if args.workdir:
        work = Path(args.workdir)
    elif has(video.parent / "vi.srt") or has(video.parent / "zh.srt"):
        work = video.parent  # video nằm trong thư mục dự án có sẵn phụ đề -> dùng luôn thư mục đó
    else:
        work = video.with_name(video.stem[:40] + "_work")
    work.mkdir(parents=True, exist_ok=True)
    print(f"[all] Thư mục làm việc: {work}")
    zh, vi, script = work / "zh.srt", work / "vi.srt", work / "vi_dub.srt"
    tag = args.engine + ("_clone" if args.ref_audio else (f"_{slug(args.voice)}" if args.voice else ""))
    dub = work / f"dub_{tag}.wav"  # mỗi giọng một file -> đổi giọng không cần xoá gì
    if not has(zh):
        cmd_extract(argparse.Namespace(video=str(video), workdir=str(work), out=str(zh),
                                       region=args.region, fps=5))
    if not has(vi):
        cmd_translate(argparse.Namespace(srt=str(zh), out=str(vi), source="auto",
                                         keep_currency=getattr(args, "keep_currency", False)))
        if args.review:
            input(f"\n>>> Hãy mở {vi} để sửa bản dịch, lưu lại rồi nhấn Enter để tiếp tục…")
    if not has(script) or newer(vi, script):  # sửa vi.srt -> làm lại lời đọc
        cmd_script(argparse.Namespace(srt=str(vi), out=str(script), lexicon=args.lexicon))
    if abs(float(args.slow or 1.0) - 1) <= 1e-3 and (not has(dub) or newer(script, dub)):  # sửa lời đọc -> lồng lại
        cmd_dub(argparse.Namespace(script=str(script), video=str(video), out=str(dub), engine=args.engine,
                                   voice=args.voice, piper_model=None, speed=args.speed, max_speed=1.4,
                                   gain=1.0, vs_model=args.vs_model, ref_audio=args.ref_audio,
                                   ref_text=args.ref_text, vs_instruct=args.vs_instruct,
                                   vieneu_mode=args.vieneu_mode))
    slow = float(args.slow or 1.0)
    rwork, rvi, rzh, rdub = work, vi, zh, dub
    overlays = work / "overlays.json"
    if abs(slow - 1) > 1e-3:  # làm chậm: nhân thời gian mọi phụ đề, lồng tiếng lại theo mốc mới
        rwork = work / f"cham_{slow:g}x"
        rwork.mkdir(exist_ok=True)
        for src in (zh, vi, script):
            write_if_changed(rwork / src.name, scaled_srt(src, slow))
        if has(work / "blur_box.json"):
            write_if_changed(rwork / "blur_box.json", (work / "blur_box.json").read_text(encoding="utf-8"))
        if has(work / "blur_boxes.json"):
            bb = json.loads((work / "blur_boxes.json").read_text(encoding="utf-8"))
            for c in bb:
                c["start"], c["end"] = round(c["start"] * slow, 2), round(c["end"] * slow, 2)
            write_if_changed(rwork / "blur_boxes.json", json.dumps(bb, ensure_ascii=False))
        if has(overlays):
            ov = json.loads(overlays.read_text(encoding="utf-8"))
            for o in ov:
                o["start"], o["end"] = o["start"] * slow, o["end"] * slow
            write_if_changed(rwork / "overlays.json", json.dumps(ov, ensure_ascii=False, indent=1))
        overlays = rwork / "overlays.json"
        rvi, rzh, rdub = rwork / "vi.srt", rwork / "zh.srt", rwork / dub.name
        if not has(rdub) or newer(rwork / "vi_dub.srt", rdub):
            cmd_dub(argparse.Namespace(script=str(rwork / "vi_dub.srt"), video=str(video), out=str(rdub),
                                       engine=args.engine, voice=args.voice, piper_model=None, speed=args.speed,
                                       max_speed=1.4, gain=1.0, vs_model=args.vs_model, ref_audio=args.ref_audio,
                                       ref_text=args.ref_text, vs_instruct=args.vs_instruct,
                                       vieneu_mode=args.vieneu_mode, slow=slow))
        tag += f"_cham{slow:g}x"
    out = args.out or str(video.with_name(video.stem[:40] + f"_vietsub_{tag}.mp4"))
    cmd_render(argparse.Namespace(video=str(video), workdir=str(rwork), subs=str(rvi), blur_srt=str(rzh),
                                  dub=str(rdub), out=out, height=args.height, fps=args.fps, blur_box="auto",
                                  blur_mode=getattr(args, "blur_mode", "dynamic"),
                                  blur_when="subs", font=None, font_name=None, font_size=0.055,
                                  orig_volume=0.65, dub_volume=1.0, duck=12, preset=args.preset, crf=args.crf,
                                  maxrate=None, limit=None,
                                  overlays=str(overlays) if has(overlays) else None, slow=slow, style=args.style,
                                  karaoke_size=args.karaoke_size, karaoke_scale=args.karaoke_scale,
                                  karaoke_max_words=args.karaoke_max_words, karaoke_max_chars=args.karaoke_max_chars))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    region = lambda s: "auto" if s == "auto" else tuple(float(v) for v in s.split(","))  # noqa: E731

    p = sp.add_parser("extract", help="OCR phụ đề cứng -> zh.srt")
    p.add_argument("video"); p.add_argument("--out", default="zh.srt"); p.add_argument("--workdir", default="_work")
    p.add_argument("--region", type=region, default="auto",
                   help='"auto" (tự dò) hoặc x,y,w,h vùng có phụ đề (tỉ lệ 0–1)')
    p.add_argument("--fps", type=float, default=5)
    p.set_defaults(fn=cmd_extract)

    p = sp.add_parser("translate", help="dịch zh.srt -> vi.srt (Google)")
    p.add_argument("srt"); p.add_argument("--out", default="vi.srt")
    p.add_argument("--source", default="auto", help="ngôn ngữ gốc: auto (tự nhận), zh-CN, en…")
    p.add_argument("--keep-currency", action="store_true", help="giữ nguyên đơn vị tiền tệ gốc, không quy đổi sang VND")
    p.set_defaults(fn=cmd_translate)

    p = sp.add_parser("script", help="vi.srt -> kịch bản lồng tiếng vi_dub.srt")
    p.add_argument("srt"); p.add_argument("--out", default="vi_dub.srt")
    p.add_argument("--lexicon", default=str(HERE / "lexicon.txt"))
    p.set_defaults(fn=cmd_script)

    p = sp.add_parser("dub", help="đọc kịch bản thành dub.wav")
    p.add_argument("script"); p.add_argument("--video"); p.add_argument("--out", default="dub.wav")
    p.add_argument("--engine", choices=["piper", "edge", "vieneu", "voicestudio"], default="piper")
    p.add_argument("--voice", help='edge: vi-VN-NamMinhNeural | vi-VN-HoaiMyNeural; vieneu: tên giọng, vd "Ngoc Huyen"')
    p.add_argument("--vieneu-mode", default="v3turbo", help="vieneu: v3turbo (hay nhất) | v3nano (cho máy yếu)")
    p.add_argument("--piper-model")
    p.add_argument("--speed", type=float, default=1.05, help="tốc độ đọc cơ bản")
    p.add_argument("--max-speed", type=float, default=1.4, help="tăng tốc tối đa khi câu dài hơn chỗ trống")
    p.add_argument("--gain", type=float, default=1.0)
    p.add_argument("--vs-model", default="k2-fsa/OmniVoice")
    p.add_argument("--ref-audio", help="vieneu/voicestudio: file giọng mẫu để nhân bản (vieneu 3–8 giây)")
    p.add_argument("--ref-text", help="voicestudio: lời thoại đúng của giọng mẫu")
    p.add_argument("--vs-instruct", default="male", help='voicestudio khi không có giọng mẫu, vd "male, low pitch"')
    p.set_defaults(fn=cmd_dub)

    p = sp.add_parser("render", help="làm mờ + vietsub + lồng tiếng -> mp4")
    p.add_argument("video"); p.add_argument("--subs", required=True); p.add_argument("--blur-srt")
    p.add_argument("--dub"); p.add_argument("--out", default="output.mp4"); p.add_argument("--workdir", default="_work")
    p.add_argument("--overlays", help="file JSON chữ chú thích trên hình: [{start,end,box:[x,y,w,h],text}]")
    p.add_argument("--height", type=int, default=1080, help="0 = giữ nguyên độ phân giải gốc")
    p.add_argument("--fps", type=float, default=0, help="0 = giữ nguyên")
    p.add_argument("--blur-box", default="auto", help='"auto" hoặc x,y,w,h (tỉ lệ 0–1)')
    p.add_argument("--blur-mode", choices=["dynamic", "fixed"], default="dynamic",
                   help="dynamic = làm mờ ôm sát từng câu phụ đề (mặc định); fixed = 1 khung cố định")
    p.add_argument("--blur-when", choices=["subs", "always"], default="subs")
    p.add_argument("--font"); p.add_argument("--font-name"); p.add_argument("--font-size", type=float, default=0.055,
                   help="cỡ chữ vietsub theo tỉ lệ chiều cao khung hình")
    p.add_argument("--orig-volume", type=float, default=0.65); p.add_argument("--dub-volume", type=float, default=1.0)
    p.add_argument("--duck", type=float, default=12, help="mức hạ tiếng gốc khi có giọng lồng (1–20)")
    p.add_argument("--preset", default="veryfast"); p.add_argument("--crf", type=int, default=21)
    p.add_argument("--maxrate", help="giới hạn bitrate video, vd 5M (để file nhẹ hơn)")
    p.add_argument("--bufsize", help="bộ đệm bitrate, nên gấp đôi maxrate, vd 10M")
    p.add_argument("--limit", type=float, help="chỉ render N giây đầu (để thử)")
    p.add_argument("--slow", type=float, default=1.0, help="làm chậm video (phụ đề + lồng tiếng phải theo mốc đã nhân)")
    p.add_argument("--style", choices=["auto", "classic", "karaoke", "karaoke-glow"], default="auto",
                   help="karaoke = chữ to kiểu TikTok, tô sáng + phóng to; karaoke-glow = phát sáng không phóng to; auto = karaoke cho video dọc")
    p.add_argument("--karaoke-size", type=float, default=0.0,
                   help="cỡ chữ phụ đề TikTok theo cạnh ngắn (0 = tự động: 0.095 dọc, 0.062 ngang)")
    p.add_argument("--karaoke-scale", type=float, default=0.0,
                   help="hệ số phóng to chữ đang đọc (0 = tự động: 1.0 cho karaoke-glow, 1.2 cho karaoke)")
    p.add_argument("--karaoke-max-words", type=int, default=0,
                   help="số từ tối đa mỗi cụm/dòng (0 = tự động: 5 dọc, 9 ngang)")
    p.add_argument("--karaoke-max-chars", type=int, default=0,
                   help="số ký tự tối đa mỗi cụm/dòng (0 = tự động)")
    p.set_defaults(fn=cmd_render)

    p = sp.add_parser("voices", help="liệt kê + tạo file nghe thử các giọng VieNeu")
    p.add_argument("--out", default=str(HERE / "giong_mau_vieneu"))
    p.add_argument("--text", default="Xin chào các bạn, hôm nay mình sẽ review cho các bạn một bộ phim cực kỳ hấp dẫn.")
    p.add_argument("--vieneu-mode", default="v3turbo")
    p.add_argument("--no-samples", action="store_true", help="chỉ in danh sách, không tạo file nghe thử")
    p.set_defaults(fn=cmd_voices)

    p = sp.add_parser("get-voice", help="tải giọng piper tiếng Việt")
    p.set_defaults(fn=cmd_get_voice)

    p = sp.add_parser("all", help="chạy trọn bộ")
    p.add_argument("video"); p.add_argument("--out"); p.add_argument("--workdir")
    p.add_argument("--region", type=region, default="auto", help='"auto" hoặc x,y,w,h')
    p.add_argument("--engine", choices=["piper", "edge", "vieneu", "voicestudio"], default="edge")
    p.add_argument("--voice", help='edge: vi-VN-NamMinhNeural; vieneu: tên giọng, vd "Ngoc Huyen"')
    p.add_argument("--speed", type=float, default=1.05)
    p.add_argument("--vieneu-mode", default="v3turbo", help="vieneu: v3turbo | v3nano (máy yếu)")
    p.add_argument("--lexicon", default=str(HERE / "lexicon.txt"))
    p.add_argument("--vs-model", default="k2-fsa/OmniVoice")
    p.add_argument("--ref-audio"); p.add_argument("--ref-text"); p.add_argument("--vs-instruct", default="male")
    p.add_argument("--height", type=int, default=1080); p.add_argument("--fps", type=float, default=0)
    p.add_argument("--blur-mode", choices=["dynamic", "fixed"], default="dynamic",
                   help="dynamic = làm mờ ôm sát từng câu phụ đề (mặc định); fixed = 1 khung cố định")
    p.add_argument("--preset", default="veryfast"); p.add_argument("--crf", type=int, default=21)
    p.add_argument("--review", action="store_true", help="dừng lại cho bạn sửa bản dịch trước khi lồng tiếng")
    p.add_argument("--keep-currency", action="store_true", help="giữ nguyên đơn vị tiền tệ gốc, không quy đổi sang VND")
    p.add_argument("--slow", type=float, default=1.0,
                   help="làm chậm video gốc để giọng Việt đủ chỗ, vd 1.25 = dài hơn 25%% (video 35s -> 44s)")
    p.add_argument("--style", choices=["auto", "classic", "karaoke", "karaoke-glow"], default="auto",
                   help="karaoke = chữ to kiểu TikTok, tô sáng + phóng to; karaoke-glow = phát sáng không phóng to; auto = karaoke cho video dọc")
    p.add_argument("--karaoke-size", type=float, default=0.0,
                   help="cỡ chữ phụ đề TikTok theo cạnh ngắn (0 = tự động: 0.095 dọc, 0.062 ngang)")
    p.add_argument("--karaoke-scale", type=float, default=0.0,
                   help="hệ số phóng to chữ đang đọc (0 = tự động: 1.0 cho karaoke-glow, 1.2 cho karaoke)")
    p.add_argument("--karaoke-max-words", type=int, default=0,
                   help="số từ tối đa mỗi cụm/dòng (0 = tự động: 5 dọc, 9 ngang)")
    p.add_argument("--karaoke-max-chars", type=int, default=0,
                   help="số ký tự tối đa mỗi cụm/dòng (0 = tự động)")
    p.set_defaults(fn=cmd_all)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
