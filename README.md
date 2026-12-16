# Vietsub + Lồng Tiếng Việt (`vietsub-long-tieng`)

Plugin đóng gói skill làm vietsub và lồng tiếng Việt cho video có phụ đề cứng (tiếng Trung, tiếng Anh, video dọc TikTok/Douyin hoặc vlog ngang): trích xuất phụ đề bằng OCR, dịch tự nhiên (tự động quy đổi đơn vị tiền tệ sang VND theo tỉ giá hiện tại), làm mờ động ôm sát từng câu phụ đề cũ (`--blur-mode dynamic`), lồng giọng Việt (VieNeu-TTS, Edge TTS, Piper offline), phụ đề karaoke kiểu TikTok và làm chậm video khi cần.

## Thành phần
- **Skill:** `skills/vietsub-long-tieng/SKILL.md`
- **Tài liệu tham khảo:** `skills/vietsub-long-tieng/references/`
- **Script chính:** `skills/vietsub-long-tieng/scripts/vietsub_dub.py`

## Đường dẫn model & công cụ trên máy
- **Script chính:** `skills/vietsub-long-tieng/scripts/vietsub_dub.py`
- **Model Piper offline:** `skills/vietsub-long-tieng/scripts/models/` (`vi_VN-vais1000-medium.onnx`)
- **Cache model VieNeu (HuggingFace Hub):** `C:\Users\ngqmi\.cache\huggingface\hub\` (chứa `models--pnnbao-ump--VieNeu-TTS-v3-Turbo` và `models--OpenMOSS-Team--MOSS-Audio-Tokenizer-Nano-ONNX`)

## Phiên bản 1.2.0 (13/12/2026)
- Hợp nhất với bản skill của Claude: chia cụm phụ đề karaoke đều nhau, không để một chữ đứng lẻ, không cắt ngang từ ghép; các dòng nối tiếp được đọc liền, không tự chèn dấu phẩy; lưu `ocr_frames.json` khi đọc phụ đề.
- Quy đổi tiền tệ không còn đổi nhầm từ ghép ("3 đô thị", "2 yên xe", "3 tệ nạn"…).
- Đọc phụ đề chạy được với rapidocr bản cũ (thêm `det_model_path=None`).
- Kiểu `karaoke-glow`: chữ cách nhau thoáng như kiểu karaoke thường.
- Các file `.bat` dùng lại xuống dòng kiểu Windows (CRLF).
