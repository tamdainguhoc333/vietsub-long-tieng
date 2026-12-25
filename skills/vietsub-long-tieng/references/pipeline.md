# Chi tiết pipeline `vietsub_dub.py`

## Các file trong thư mục làm việc (`W`)

| File | Ai tạo | Nội dung |
|---|---|---|
| `zh.srt` | `extract` | Phụ đề gốc (tiếng Trung hoặc tiếng Anh) đọc bằng OCR. Dùng để canh thời gian làm mờ. |
| `region.json` | `extract` | Vùng dò được: `{region, blur, fast}`. `fast` = phụ đề kiểu TikTok. |
| `blur_box.json` | `extract` | `{"blur_box": [x, y, w, h]}` theo tỉ lệ 0–1. Sửa tay được. |
| `ui_boxes.json` | `extract` / `render` | Danh sách vùng UI/watermark/disclaimer góc tự dò được (`{"version": 1, "regions": [...]}`). |
| `brand_badge.png` | `render` | Huy hiệu avatar + tên kênh render từ `scripts/brand/brand.json`. |
| `crops/` | `extract` | Ảnh cắt vùng phụ đề. Còn tồn tại thì `extract` không cắt lại. |
| `vi.srt` | `translate` hoặc Claude | Vietsub hiển thị. |
| `vi_dub.srt` | `script` hoặc Claude | Lời đọc: số viết thành chữ, tên đã phiên âm, không có ngoặc. |
| `dub_<engine>_<giọng>.wav` | `dub` | Track lồng tiếng. |
| `dub_*.log.json` | `dub` | Từng câu: `start`, `dur`, `slot`, `text`. Dùng để xem câu nào bị ép nhanh. |
| `dub_*.words.json` | `dub` | Thời điểm từng từ, dùng cho phụ đề karaoke. |
| `tts_cache/` | `dub` | Từng câu đã đọc. Chạy lại thì không phải đọc lại. |
| `overlays.json` | Claude | Chữ chú thích trên hình đã dịch. `all` tự dùng nếu có. |
| `cham_<k>x/` | `all --slow k` | Bản sao các SRT với mốc thời gian đã nhân k, kèm track lồng tiếng riêng. |

## Lệnh `all`: từng bước và khi nào bỏ qua

1. **`extract`**: chạy khi `zh.srt` chưa có hoặc rỗng.
   - Mặc định `--region auto`: quét 48 khung hình, tìm dải ngang cao 0.10 có nhiều dòng chữ khác nhau nhất.
   - Chữ lặp lại ở hơn 30% số khung hình bị coi là logo hoặc watermark và bỏ qua.
2. **`translate`**: chạy khi `vi.srt` chưa có. Dùng Google, nguồn `auto`.
   - Gộp 30 dòng mỗi lần gửi, tự chờ rồi thử lại khi bị chặn, lưu phần đã dịch vào `vi.srt.dang_dich.json`.
   - Có `--review` thì dừng lại cho người dùng sửa bản dịch.
3. **`script`**: chạy khi `vi_dub.srt` chưa có, hoặc `vi.srt` mới hơn nó.
   - Áp `lexicon.txt`, đọc số thành chữ, bỏ phần trong ngoặc, bỏ dòng chỉ có tiếng cười.
4. **`dub`**: chạy khi file lồng tiếng chưa có, hoặc `vi_dub.srt` mới hơn nó.
   - Gộp các dòng sát nhau (cách ≤ 0.35 giây, tổng ≤ 7 giây) thành một câu.
   - Câu dài hơn chỗ trống: đọc lại với tốc độ cao hơn (tối đa `--max-speed 1.4`), rồi tăng thêm bằng atempo (tối đa 1.25). Vẫn dài thì đẩy lùi câu sau.
5. **`render`**: luôn chạy.
   - Thu phóng theo cạnh ngắn: `--height 1080` cho video ngang ra 1920x1080, video dọc ra 1080x1920.
   - Làm mờ bằng `gblur` với mặt nạ bo tròn 4 góc và viền mờ translucent giảm dần đều ra ngoài (vùng crop được mở rộng vừa đủ để không cắt cứng ở mép), chỉ trong khoảng thời gian có phụ đề gốc (cộng thêm 0.25 giây hai đầu).
   - Tiếng gốc ×0.65, tự nhỏ lại khi có giọng Việt (`sidechaincompress` ratio 12).
   - Tự dò và làm mờ UI/watermark/disclaimer góc (`ui_boxes.json`, trừ khi `--no-blur-ui`).
   - Tự chèn huy hiệu avatar + tên kênh từ `scripts/brand/brand.json` đè lên góc có UI/disclaimer (hoặc `top-left`, trừ khi `--no-brand`).
   - Phụ đề:
     - **classic**: một dòng, canh giữa vùng mờ. Dòng `Quảng Cáo Tạm Không Dịch` tự phát sáng nguyên dòng.
     - **karaoke**: cụm ≤ 5 từ (dọc) hoặc ≤ 9 từ (ngang), từ đang đọc vàng `&H00E6FF&` và phóng to 120%. Dòng `Quảng Cáo Tạm Không Dịch` tự phát sáng nguyên dòng.
     - **karaoke-glow**: giống `karaoke` nhưng từ đang đọc chỉ phát sáng vàng với lớp hào quang (`KAGLOW`) và **không phóng to** (`--karaoke-scale 1.0`), hỗ trợ `--karaoke-max-words` (mặc định 9 cho video ngang) và `--karaoke-max-chars`. Dòng `Quảng Cáo Tạm Không Dịch` phát sáng nguyên dòng.

## Tuỳ chọn hay dùng

```
all VIDEO [--engine vieneu|edge|piper|voicestudio] [--voice "Ngoc Huyen"] [--slow 1.25]
          [--style auto|classic|karaoke|karaoke-glow] [--karaoke-max-words 9] [--fps 30 --crf 23] [--height 0] [--region x,y,w,h] [--review]
          [--brand-pos auto|top-left|top-right|bottom-left|bottom-right] [--brand-config brand.json] [--no-brand] [--no-blur-ui]
render VIDEO --subs vi.srt --blur-srt zh.srt --dub dub.wav --workdir W [--limit 30] [--overlays overlays.json]
             [--brand-pos auto] [--brand-config brand.json] [--no-brand] [--no-blur-ui]
translate zh.srt --out vi.srt [--keep-currency] [--translate-ads]
dub vi_dub.srt --video VIDEO --engine ... [--ref-audio mau.wav --ref-text "..."]
voices            # liệt kê 25 giọng VieNeu và tạo file nghe thử
get-voice         # tải giọng piper tiếng Việt (vi_VN-vais1000-medium) từ GitHub sherpa-onnx
```

## Kiểm tra nhanh trong sandbox

```bash
# ảnh vùng phụ đề 10 khung hình/giây để tự đọc
ffmpeg -i v.mp4 -vf "fps=10,crop=iw*0.9:ih*0.16:iw*0.05:ih*0.56,scale=900:-2" c/c_%04d.jpg
# khung hình kiểm tra
for t in 2 10 20; do ffmpeg -v error -ss $t -i out.mp4 -frames:v 1 -y k_$t.jpg; done
# độ to
ffmpeg -nostats -i out.mp4 -af ebur128 -f null - 2>&1 | grep -A1 Integrated
# câu bị ép nhanh: so độ dài khi đọc tự nhiên với cột dur trong dub_*.log.json
```

## Kinh nghiệm về vùng phụ đề

| Kiểu video | Vị trí phụ đề | Vùng làm mờ |
|---|---|---|
| Vlog Trung, ngang | Đáy, khoảng y 0.88–0.97 | Vùng tự dò, đối xứng quanh giữa, ví dụ `[0.218, 0.868, 0.564, 0.112]` |
| Phụ đề song ngữ (Trung trên, Anh dưới) | Khoảng y 0.84–0.96 | `[0.08, 0.811, 0.84, 0.174]` |
| TikTok dọc, tiếng Anh | Giữa, khoảng y 0.595–0.69, chữ vàng/trắng 1–4 từ | `[0.025, 0.557, 0.957, 0.166]` |
