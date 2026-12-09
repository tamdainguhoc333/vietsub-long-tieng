# Lỗi người dùng hay gặp và cách xử lý

| Lỗi trên màn hình | Nguyên nhân | Cách xử lý |
|---|---|---|
| `ModuleNotFoundError: No module named 'rapidocr_onnxruntime'` (hoặc `wordninja`, `vieneu`) | Thiếu thư viện | Chạy `CAI_DAT.bat`, hoặc `python -m pip install -r requirements.txt`. Các file .bat bản mới tự kiểm tra và cài. |
| `deep_translator.exceptions.TooManyRequests` | Google giới hạn tốc độ dịch | Công cụ đã tự chờ và thử lại. Cách tốt nhất là Claude tự dịch: lấy `zh.srt` về, viết `vi.srt` và `vi_dub.srt` rồi ghi vào thư mục `_work`. Dặn người dùng **đóng cửa sổ cmd đang chờ** để nó không ghi đè. |
| `edge_tts.exceptions.ConnectionClosedBeforeAudio` | Microsoft ngắt kết nối hoặc chặn tạm thời | `python -m pip install -U edge-tts`, đợi vài phút rồi chạy lại; công cụ làm tiếp từ `tts_cache`. Hoặc đổi sang giọng VieNeu / piper. |
| `[script] 0/0 dòng`, sau đó ffmpeg báo `Undefined constant ... for enable` | Bản cũ không tìm thấy phụ đề (phụ đề không nằm ở đáy) | Bản mới tự dò vị trí và báo rõ khi không thấy. Kiểm tra `region.json`, chỉ vùng bằng `--region`. File rỗng từ lần lỗi trước được coi như chưa có. |
| Video dọc bị thu nhỏ còn 608x1080 | Bản cũ thu phóng theo chiều cao | Bản mới thu phóng theo cạnh ngắn. |
| Phụ đề cũ còn lộ ở mép vùng mờ | Vùng mờ hẹp, hoặc viền mềm ăn vào | Nới `blur_box.json` rồi chạy lại. Chỉ bước render chạy lại. |
| Đổi giọng nhưng không thấy lồng lại | File `dub_*.wav` của giọng đó đã có | Mỗi giọng một file. Sửa `vi_dub.srt` thì công cụ tự lồng lại. |
| `Workspace unavailable ... hypervisor is not running` | Máy chưa bật ảo hoá trong BIOS | Không dùng được `device_bash`. Làm việc bằng `device_stage_files` và `device_commit_files`. |
| Không chuyển được file video | Tên file trên 255 byte (tên tiếng Trung + hashtag) | Nhờ người dùng đổi tên video ngắn lại. |
| Thư mục người dùng đã liên kết báo "does not exist" | Người dùng đã di chuyển hoặc đổi tên thư mục | Gửi file qua chat, hoặc nhờ người dùng liên kết lại thư mục. |
