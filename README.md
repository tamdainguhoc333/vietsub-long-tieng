# Vietsub + Lồng Tiếng Việt (`vietsub-long-tieng`)

Plugin đóng gói skill làm vietsub và lồng tiếng Việt cho video có phụ đề cứng (tiếng Trung, tiếng Anh, video dọc TikTok/Douyin hoặc vlog ngang): trích xuất phụ đề bằng OCR, dịch tự nhiên, làm mờ phụ đề cũ, lồng giọng Việt (VieNeu-TTS, Edge TTS, Piper offline), phụ đề karaoke kiểu TikTok và làm chậm video khi cần.

## Thành phần
- **Skill:** `skills/vietsub-long-tieng/SKILL.md`
- **Tài liệu tham khảo:** `skills/vietsub-long-tieng/references/`
- **Script chính:** `skills/vietsub-long-tieng/scripts/vietsub_dub.py`

## Đường dẫn model & công cụ trên máy
- **Script chính:** `skills/vietsub-long-tieng/scripts/vietsub_dub.py`
- **Model Piper offline:** `skills/vietsub-long-tieng/scripts/models/` (`vi_VN-vais1000-medium.onnx`)
- **Cache model VieNeu (HuggingFace Hub):** `C:\Users\HUNG MUOT\.cache\huggingface\hub\` (chứa `models--pnnbao-ump--VieNeu-TTS-v3-Turbo` và `models--OpenMOSS-Team--MOSS-Audio-Tokenizer-Nano-ONNX`)
