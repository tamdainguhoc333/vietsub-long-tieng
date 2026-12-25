# vietsub_dub: Vietsub và lồng tiếng Việt cho video có phụ đề cứng

Bộ công cụ này xử lý video có phụ đề tiếng Trung in cứng trên hình qua các bước:

1. **Đọc phụ đề**: tự dò vị trí phụ đề (ở đáy, hoặc giữa khung hình kiểu TikTok), rồi dùng OCR đọc phụ đề tiếng Trung hoặc tiếng Anh, kèm thời gian của từng câu. Video ngang hay dọc đều được.
2. **Dịch**: dịch sang tiếng Việt bằng Google Translate, rồi dừng lại cho bạn sửa.
3. **Lồng tiếng Việt**: khớp từng câu với thời điểm trong video.
4. **Xuất video**: làm mờ phụ đề cũ, chèn vietsub, trộn giọng lồng tiếng. Tiếng gốc tự nhỏ lại khi có giọng Việt.

---

## 1. Cài đặt (máy mới)

1. Cài **Python 3.12** từ https://www.python.org/downloads/windows/. Khi cài, **tick ô "Add python.exe to PATH"**.
2. Bấm đúp **`CAI_DAT.bat`**. File này sẽ:
   - cài **ffmpeg** bằng winget nếu máy chưa có. Sau bước này, đóng cửa sổ rồi chạy lại `CAI_DAT.bat`.
   - cài các thư viện Python cần thiết;
   - tải giọng Việt offline (khoảng 64 MB);
   - hỏi bạn có muốn cài thêm **VieNeu-TTS** không (giọng hay, nhiều lựa chọn).

## 2. Sử dụng: kéo thả video vào một file .bat

| File | Giọng lồng tiếng | Ghi chú |
|---|---|---|
| `long_tieng_vieneu.bat` | **VieNeu-TTS**, 25 giọng | Đổi giọng ở dòng `set GIONG=Ngoc Huyen` (mở bằng Notepad). Không cần mạng sau lần tải đầu. |
| `chay_tat_ca.bat` | **Edge** (giọng nam NamMinh) | Cần Internet. Microsoft đôi khi chặn tạm thời; khi đó đợi vài phút rồi chạy lại, công cụ làm tiếp chỗ đang dở. |
| `long_tieng_offline.bat` | **Piper** (giọng nữ) | Chạy offline hoàn toàn, nhanh, nhưng giọng hơi máy. |
| `xem_giong_vieneu.bat` | — | Tạo file nghe thử cho từng giọng VieNeu trong thư mục `giong_mau_vieneu`. |

Với video mới, công cụ sẽ:
- tự dò vị trí phụ đề, đọc rồi dịch bằng Google. Phụ đề kiểu TikTok hiện vài từ một lúc sẽ được gộp thành câu trước khi dịch;
- **dừng lại để bạn sửa `vi.srt`**, sửa xong nhấn Enter;
- lồng tiếng rồi xuất `<tên video>_vietsub_<giọng>.mp4` cạnh video gốc.

Mỗi giọng ra một file riêng, nên muốn đổi giọng chỉ cần kéo thả lại, không phải xoá gì. Các file trung gian nằm trong thư mục `<tên video>_work`.

**Thư mục dự án.** Nếu thư mục chứa video đã có sẵn `vi.srt` hoặc `zh.srt` (ví dụ các thư mục trong `du_an`), công cụ dùng luôn thư mục đó:
- bỏ qua bước đọc phụ đề và bước dịch;
- tự dùng `overlays.json` nếu có, tức là dịch luôn chữ chú thích trên hình.

## 3. Các file có thể chỉnh

| File | Tác dụng |
|---|---|
| `vi.srt` | Bản dịch hiển thị trên video. Sửa bằng Notepad hoặc Subtitle Edit. |
| `vi_dub.srt` | Lời sẽ được đọc. Xoá dòng nào thì dòng đó giữ tiếng gốc. |
| `lexicon.txt` | Cách đọc tên riêng, ví dụ `Vladivostok=Vla-đi-vô-xtốc`. Các con số được tự đọc thành chữ. |
| `blur_box.json` | Vùng làm mờ phụ đề cũ `[x, y, rộng, cao]`, tính theo tỉ lệ khung hình. |
| `ui_boxes.json` | Vùng UI/watermark/disclaimer góc tự dò được để làm mờ và chèn đè nhận diện kênh. |
| `brand/brand.json` | Bộ nhận diện kênh gắn sẵn (**NHỮNG ĐIỀU ÍT AI BIẾT**: avatar, ảnh bìa, màu sắc, câu báo quảng cáo). |
| `overlays.json` | Chữ chú thích trên hình cần dịch: `[{"start","end","box":[x,y,w,h],"text"}]`. |

**Mẹo dịch hay hơn Google:** gửi `zh.srt` cho Claude, nhờ dịch theo văn nói, giữ nguyên số dòng và thời gian. Đặt `vi.srt` nhận được vào thư mục `_work` rồi chạy lại file .bat.

## 4. Dùng bằng dòng lệnh (mở cmd trong thư mục `vietsub_dub`)

```
python vietsub_dub.py all "video.mp4" --engine vieneu --voice "Ngoc Huyen"
python vietsub_dub.py all "video.mp4" --engine edge --voice vi-VN-HoaiMyNeural
python vietsub_dub.py all "video.mp4" --engine piper --fps 30 --crf 23
python vietsub_dub.py voices
```
Lệnh cuối liệt kê các giọng VieNeu và tạo file nghe thử.

Tuỳ chọn hay dùng:

| Tuỳ chọn | Ý nghĩa |
|---|---|
| `--fps 30 --crf 23` | File nhẹ hơn khoảng 3 lần, hình vẫn nét. |
| `--slow 1.25` | Làm chậm video gốc (35 giây thành 44 giây) để giọng Việt đọc đủ câu, không phải đọc vội. Hợp với video TikTok nói nhanh. |
| `--style karaoke` / `karaoke-glow` / `classic` | Kiểu phụ đề. `karaoke` là chữ kiểu TikTok, từ đang đọc sáng vàng và phóng to; `karaoke-glow` chỉ phát sáng chữ không phóng to. Tuỳ chỉnh thêm với `--karaoke-max-words` (mặc định 5 dọc / 9 ngang), `--karaoke-max-chars`, `--karaoke-scale`. |
| `--brand-pos auto` / `top-left` / `top-right` / `bottom-left` / `bottom-right` | Vị trí chèn avatar + tên kênh (`auto` = đè lên UI/disclaimer góc vừa dò, hoặc `top-left`). |
| `--no-brand` / `--no-blur-ui` | Tắt chèn nhận diện kênh / tắt tự dò và làm mờ UI, disclaimer ở các góc. |
| `--translate-ads` | (lệnh `translate`) Vẫn dịch quảng cáo thay vì thay bằng `Quảng Cáo Tạm Không Dịch`. |
| `--height 0` | Giữ nguyên độ phân giải gốc. Mặc định là 1080p. |
| `--ref-audio mau.wav` | VieNeu nhân bản giọng từ đoạn mẫu 3–8 giây. Chỉ dùng giọng bạn được phép dùng. |
| `--vieneu-mode v3nano` | VieNeu bản nhẹ, dành cho máy yếu. |
| `--region x,y,w,h` | Chỉ định tay vùng có phụ đề cũ. Mặc định công cụ tự dò. |
| `--review` | Dừng lại cho bạn sửa bản dịch. Các file .bat đã bật sẵn tuỳ chọn này. |

Có thể chạy từng bước riêng: `extract`, `translate`, `script`, `dub`, `render`. Gõ `python vietsub_dub.py <lệnh> -h` để xem chi tiết.

`render` có thêm các tuỳ chọn:
- `--limit 30`: chỉ xuất 30 giây đầu để xem thử;
- `--blur-box x,y,w,h`: chỉnh vùng làm mờ;
- `--overlays overlays.json`: dịch chữ chú thích trên hình;
- `--orig-volume 0.65 --duck 12`: âm lượng tiếng gốc, và mức hạ tiếng gốc khi có giọng Việt.

**VoiceStudio / OmniVoice** (cần card NVIDIA, nhân bản giọng): cài theo https://github.com/LatentForge/VoiceStudio, rồi chạy bước `dub` với `--engine voicestudio --ref-audio <mẫu> --ref-text "<lời của mẫu>"`. Phần này chưa được chạy thử trên GPU.

## 5. Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| `No module named ...` | Chạy `CAI_DAT.bat`, hoặc `python -m pip install -r requirements.txt`. |
| `Không tìm thấy 'ffmpeg'` | Chạy `winget install Gyan.FFmpeg`, rồi mở lại cửa sổ lệnh. |
| Google `TooManyRequests` | Công cụ tự chờ rồi thử lại, và lưu phần đã dịch. Nếu vẫn lỗi, đợi 10–15 phút rồi chạy lại. |
| Edge `ConnectionClosedBeforeAudio` | Chạy `python -m pip install -U edge-tts`, đợi vài phút rồi chạy lại. Công cụ làm tiếp chỗ đang dở. |
| Phụ đề cũ vẫn lộ ở mép | Nới rộng `blur_box.json`, rồi chạy lại. Chỉ bước xuất video chạy lại, không phải lồng tiếng lại. |
| `Không tìm thấy phụ đề nào` | Công cụ không dò ra phụ đề. Chỉ vùng bằng `--region x,y,w,h`, xoá thư mục `_work` rồi chạy lại. |
| Sửa `vi.srt` / `vi_dub.srt` xong muốn lồng lại | Chỉ cần chạy lại file .bat: công cụ thấy file mới sửa sẽ tự làm lại lời đọc và lồng tiếng. |

Font phụ đề: Be Vietnam Pro, giấy phép SIL OFL (`fonts/OFL.txt`).
