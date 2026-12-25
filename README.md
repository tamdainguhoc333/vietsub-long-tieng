# Vietsub + Lồng Tiếng Việt (`vietsub-long-tieng`)

Plugin đóng gói skill làm vietsub và lồng tiếng Việt cho video có phụ đề cứng (tiếng Trung, tiếng Anh, video dọc TikTok/Douyin hoặc vlog ngang): trích xuất phụ đề bằng OCR, dịch tự nhiên (tự động quy đổi đơn vị tiền tệ sang VND theo tỉ giá hiện tại), làm mờ động ôm sát từng câu phụ đề cũ (`--blur-mode dynamic`), lồng giọng Việt (VieNeu-TTS, Edge TTS, Piper offline), phụ đề karaoke kiểu TikTok và làm chậm video khi cần.

## Thành phần
- **Skill:** `skills/vietsub-long-tieng/SKILL.md`
- **Tài liệu tham khảo:** `skills/vietsub-long-tieng/references/`
- **Script chính:** `skills/vietsub-long-tieng/scripts/vietsub_dub.py`
- **Bộ nhận diện kênh gắn sẵn:** `skills/vietsub-long-tieng/scripts/brand/` (`brand.json`, avatar và ảnh bìa kênh **NHỮNG ĐIỀU ÍT AI BIẾT**)

## Đường dẫn model & công cụ trên máy
- **Script chính:** `skills/vietsub-long-tieng/scripts/vietsub_dub.py`
- **Model Piper offline:** `skills/vietsub-long-tieng/scripts/models/` (`vi_VN-vais1000-medium.onnx`)
- **Cache model VieNeu (HuggingFace Hub):** `C:\Users\ngqmi\.cache\huggingface\hub\` (chứa `models--pnnbao-ump--VieNeu-TTS-v3-Turbo` và `models--OpenMOSS-Team--MOSS-Audio-Tokenizer-Nano-ONNX`)

## Phiên bản 1.4.0 (25/12/2026)
- Gắn sẵn bộ nhận diện kênh **NHỮNG ĐIỀU ÍT AI BIẾT** trong `scripts/brand/` (`brand.json`, avatar, ảnh bìa) để tự nhớ mỗi khi dựng video.
- Tự động nhận diện watermark / logo / disclaimer góc màn hình (`ui_boxes.json`), làm mờ mượt và chèn đè huy hiệu avatar + tên kênh (`--brand-pos auto`, `--no-brand`, `--no-blur-ui`).
- Phần quảng cáo tự bỏ dịch và không lồng tiếng, vẫn làm mờ phụ đề gốc và hiển thị `Quảng Cáo Tạm Không Dịch` phát sáng nguyên dòng theo hiệu ứng `karaoke-glow` (`--translate-ads` để dịch lại nếu muốn).

## Phiên bản 1.2.0 (13/12/2026)
- Hợp nhất với bản skill của Claude: chia cụm phụ đề karaoke đều nhau, không để một chữ đứng lẻ, không cắt ngang từ ghép; các dòng nối tiếp được đọc liền, không tự chèn dấu phẩy; lưu `ocr_frames.json` khi đọc phụ đề.
- Quy đổi tiền tệ không còn đổi nhầm từ ghép ("3 đô thị", "2 yên xe", "3 tệ nạn"…).
- Đọc phụ đề chạy được với rapidocr bản cũ (thêm `det_model_path=None`).
- Kiểu `karaoke-glow`: chữ cách nhau thoáng như kiểu karaoke thường.
- Các file `.bat` dùng lại xuống dòng kiểu Windows (CRLF).
