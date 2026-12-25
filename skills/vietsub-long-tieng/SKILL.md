---
name: "vietsub-long-tieng"
description: "Làm vietsub + lồng tiếng Việt cho video có phụ đề cứng (tiếng Trung, tiếng Anh, TikTok/Douyin dọc hoặc vlog ngang): đọc phụ đề bằng OCR, Claude tự dịch, làm mờ phụ đề cũ, lồng giọng Việt (VieNeu, Edge, piper), phụ đề kiểu TikTok tô sáng hoặc phát sáng từng từ, quy đổi tiền tệ sang VND, làm chậm video cho giọng đủ chỗ. Dùng cả khi người dùng gửi lỗi của bộ công cụ vietsub_dub, nhờ dịch file zh.srt, hoặc muốn render xong gửi thẳng lên chat."
---

# Vietsub + lồng tiếng Việt (bộ công cụ `vietsub_dub`)

> **Lưu ý khi chạy trên máy Windows này (Antigravity):**
> - Chạy trực tiếp `python "C:\Users\ngqmi\.gemini\config\plugins\vietsub-long-tieng\skills\vietsub-long-tieng\scripts\vietsub_dub.py" ...` trên file video cục bộ (không chạy trong Linux sandbox, không dùng `cloud_setup.sh`, không dùng `/mnt/user-data/uploads/` hay `device_stage_files`).
> - Model giọng VieNeu đã được cài sẵn trong `C:\Users\ngqmi\.cache\huggingface\hub\` (hỗ trợ chạy offline với `HF_HUB_OFFLINE=1` và `--engine vieneu --voice "Ngoc Huyen"`).

Bộ công cụ nằm trong `scripts/`:

| File | Vai trò |
|---|---|
| `vietsub_dub.py` | Chương trình chính, các lệnh: `extract`, `translate`, `script`, `dub`, `render`, `voices`, `get-voice`, `all` |
| `*.bat` | Các file kéo thả cho người dùng trên Windows |
| `CAI_DAT.bat` | Cài đặt trên máy mới |
| `README.md` | Hướng dẫn cho người dùng, bằng tiếng Việt |
| `cloud_setup.sh` | Chuẩn bị sandbox của Claude |

Đọc `references/pipeline.md` để biết chi tiết từng bước và các tuỳ chọn. Đọc `references/loi-thuong-gap.md` khi người dùng gửi ảnh lỗi.

## Lệnh nhanh: gọi skill + đính kèm video → gửi kết quả lên chat

Người dùng thường gọi skill kèm video đính kèm và vài dòng tuỳ chọn, ví dụ:

```
/vietsub-long-tieng
giọng: Ngọc Huyền
làm chậm: 1.25
phụ đề: TikTok
từ lóng: fuck = đụ má, genius = thần đằng
```

Khi đó **làm luôn theo cách A** (render trong sandbox và gửi lên chat), không hỏi lại. Dòng nào người dùng không ghi thì lấy mặc định:

| Tuỳ chọn | Cách ghi của người dùng | Mặc định |
|---|---|---|
| Giọng | `giọng: Ngọc Huyền` (hoặc tên giọng VieNeu khác), `giọng: piper` | Ngọc Huyền nếu có model trong `Real\vieneu_model` (xem mục "VieNeu trong sandbox"); không có thì piper và nói rõ trong câu trả lời |
| Làm chậm | `làm chậm: 1.2` / `không làm chậm` | Render thường trước. Nếu log có câu phải đọc nhanh quá 1.25 lần thì render bản `--slow 1.2` |
| Kiểu phụ đề | `phụ đề: TikTok` (karaoke) / `phụ đề: TikTok phát sáng không phóng to` (`karaoke-glow`) / `phụ đề: thường` | Video dọc: karaoke. Video ngang: thường |
| Từ lóng, cách dịch | `từ lóng: A = B`, `xưng hô: ...` | Theo mục "Dịch" bên dưới |
| Tiền tệ | `giữ nguyên tiền tệ gốc` | Tự động quy đổi mọi đơn vị tiền tệ (tệ/CNY, đô/USD, yên/JPY, won/KRW, euro/EUR…) sang VND theo tỉ giá hiện tại và làm tròn tự nhiên |
| Nhận diện kênh | `tắt logo kênh` (`--no-brand`) / `đặt góc ...` (`--brand-pos`) | Tự động nhớ bộ nhận diện kênh **NHỮNG ĐIỀU ÍT AI BIẾT** (`scripts/brand/`), chèn avatar tròn + tên kênh lên góc có UI/disclaimer (hoặc góc trên bên trái) |
| Làm mờ UI / disclaimer | `không làm mờ UI góc` (`--no-blur-ui`) | Tự dò watermark/logo/disclaimer góc (`即梦AI`, `可灵AI`, `本视频由…制作`, `仅供参考`, `剧情演绎`…), lưu `ui_boxes.json`, làm mờ mượt rồi chèn đè avatar + tên kênh |
| Phần quảng cáo | `vẫn dịch quảng cáo` (`--translate-ads`) | Không dịch và không lồng tiếng quảng cáo; vẫn làm mờ phụ đề gốc và hiện `Quảng Cáo Tạm Không Dịch` phát sáng nguyên dòng (karaoke-glow) |
| Vùng làm mờ | `làm mờ cố định` (`--blur-mode fixed`) | Mặc định làm mờ động ôm sát từng câu phụ đề gốc (`--blur-mode dynamic`) qua 1 mặt nạ xám động, gần như không làm chậm render |
| Gửi bản nào | `gửi kèm file srt`, `gửi cả bản không làm chậm` | Chỉ gửi video, kèm một dòng nói giọng nào, chậm bao nhiêu, kiểu phụ đề nào |
| Chép video vào thư mục máy | `video cuối cùng tải lên folder "Reel"` | Không chép. Khi được nhờ: `device_commit_files` với `fileUuid` của video đã gửi lên chat (hoặc `stagedPath` dưới `/mnt/user-data/outputs/`, ≤ 25 MB), đặt tên theo kiểu file đã có trong thư mục đó (hiện là `<tên video gốc>_vietsub_ThienMinh_1.25x.mp4`) |
| Duyệt bản dịch trước | `gửi tôi bản dịch trước` | Không duyệt. Khi người dùng xin duyệt: gửi bảng `# · giây · gốc · vietsub` ngay trong câu trả lời, kèm vài ghi chú chỗ nên xem (chửi thề, chơi chữ, xưng hô, số liệu), rồi dừng chờ "ok" hoặc chỗ sửa. Trong lúc chờ, chuẩn bị sẵn giọng (stage model VieNeu, `pip install vieneu`) |

Video đính kèm nằm trong `/mnt/user-data/uploads/`. Nếu người dùng không đính kèm mà ghi tên video trong thư mục đã liên kết thì lấy bằng `device_stage_files`.

Trong lúc chạy, dùng task list (đọc phụ đề → dịch → lồng tiếng → render → kiểm tra) và chỉ nhắn người dùng khi có vấn đề làm thay đổi kết quả (ví dụ không đọc được phụ đề, không có model VieNeu).

## Quy trình

Có hai cách làm. Chọn theo việc người dùng đang ở đâu.

### A. Render trong sandbox rồi gửi lên chat

Dùng khi người dùng không ngồi máy tính, hoặc nhờ "chạy thử rồi gửi".

1. **Lấy video.** Video có thể là file đính kèm, hoặc nằm trong thư mục máy người dùng đã liên kết (`device_stage_files`).
   - Tên file trên 255 byte (tên tiếng Trung dài) sẽ không chuyển được. Khi đó nhờ người dùng đổi tên video.
   - Video dưới 400 MB mới chuyển được.
2. **Chuẩn bị môi trường:** `bash scripts/cloud_setup.sh ~/vietsub_dub`.
   - Sandbox chặn HuggingFace, Google Translate và Edge TTS. Giọng **piper** (nữ, offline) luôn chạy được. OmniVoice không chạy được (cần GPU).
   - VieNeu (ví dụ Ngọc Huyền) chạy được **chỉ khi** người dùng đã chép model vào `Real\vieneu_model`. Làm theo mục "VieNeu trong sandbox".
   - Nếu không có model thì dùng piper và phải nói rõ với người dùng là bản gửi lên chat dùng giọng piper.
3. **Đọc phụ đề:** `python3 vietsub_dub.py extract video.mp4 --workdir W --out W/zh.srt`.
   - Lệnh này tự dò vị trí phụ đề (đáy hoặc giữa) và bỏ qua watermark.
   - Phụ đề kiểu TikTok đổi nhanh thì tự đọc 10 khung hình/giây, tự gộp các cụm từ và tách chữ tiếng Anh bị dính liền.
   - Video ngắn (dưới 1 phút) nên đọc tay để kiểm tra lại: cắt ảnh vùng phụ đề ở 10 khung hình/giây rồi xem, cho đúng từng chữ.
4. **Tự dịch, không dùng Google.** Viết `W/vi.srt` (chữ hiển thị) và `W/vi_dub.srt` (lời đọc). Xem mục "Dịch" bên dưới.
5. **Kiểm tra vùng làm mờ:** mở `W/blur_box.json` (và `W/blur_boxes.json` nếu có — chứa tọa độ từng câu cho chế độ làm mờ động) và xem vài khung hình. Phụ đề hai dòng (Trung trên, Anh dưới) cần vùng cao hơn. Chế độ mặc định `--blur-mode dynamic` tự co giãn khung mờ bo tròn ôm sát từng câu qua 1 luồng mặt nạ xám `blur_mask.mp4` nên câu ngắn không bị che dải dài và tốc độ render gần như không đổi; dùng `--blur-mode fixed` nếu muốn 1 khung cố định duy nhất.
6. **Render:**
   ```
   python3 vietsub_dub.py all video.mp4 --workdir W --engine piper --fps 30 --crf 23 [--slow 1.25] [--style karaoke]
   # giọng VieNeu (sau khi dựng cache):
   HF_HOME=~/hf_home HF_HUB_OFFLINE=1 python3 vietsub_dub.py all video.mp4 --workdir W --engine vieneu --voice "Ngoc Huyen" --fps 30 --crf 23
   ```
   - `--fps 30 --crf 23` cho file nhẹ, xem trên điện thoại được.
   - Video dọc tự dùng phụ đề karaoke, cỡ chữ mặc định `--karaoke-size 0.095` (to gần bằng phụ đề gốc kiểu TikTok), tối đa 5 từ mỗi cụm. Video ngang chọn karaoke thì tự dùng cỡ 0.062 và tối đa 9 từ mỗi cụm. Chỉnh thêm bằng `--karaoke-max-words`, `--karaoke-max-chars`, `--karaoke-scale`.
   - `--style karaoke-glow` (người dùng ghi `phụ đề: TikTok phát sáng không phóng to`): chữ đang đọc phát sáng vàng có hào quang, không phóng to.
   - Phụ đề karaoke đặt **từng chữ ở vị trí cố định** (mỗi chữ một dòng ASS với `\pos`, khoảng cách đo bằng fontTools theo đúng font), nên chữ đang đọc phóng to 120% tại chỗ mà các chữ khác không bị đẩy qua lại. Đừng quay lại cách để cả cụm trong một dòng rồi phóng to bằng `\t`: người dùng thấy chữ rung, rất khó chịu. Cụm quá rộng tự xuống 2 dòng. Câu dài được tách ở dấu câu trước, rồi chia thành các cụm đều nhau (`_balanced_split`): không để một chữ đứng lẻ ở cụm sau như "vãi | chưởng.", không cắt ngang từ ghép hay gặp (danh sách `_COMPOUNDS`, thêm từ khi gặp chỗ cắt xấu như "cha | xứ"), và cụm chỉ dài hơn giới hạn một chút (≤ 6 từ, ≤ 115% ký tự) thì giữ nguyên.
   - Vùng làm mờ tự dò thường cao hơn cần thiết (ví dụ khi có chữ đồ hoạ to như "BOOM!"). Đo lại chiều cao thật của phụ đề gốc bằng OCR trên các ảnh `W/crops/`, rồi ghi `W/blur_box.json` sát hơn (chừa khoảng 0.025 mỗi phía): khối mờ gọn thì chữ to trông đỡ trống.
   - Sau khi render, chuẩn hoá độ to: `ffmpeg -i out.mp4 -c:v copy -af loudnorm=I=-15:TP=-1.5:LRA=11 -c:a aac -b:a 160k -movflags +faststart final.mp4`.
   - Thêm `--slow 1.2`–`1.25` khi người nói nhanh: lời Việt dài hơn bản gốc, và log `dub_*.log.json` có câu phải đọc nhanh quá khoảng 1.25 lần.
7. **Kiểm tra trước khi gửi:**
   - Trích 3–4 khung hình: phụ đề cũ đã kín chưa, vietsub có tràn khỏi vùng mờ không, từ nào đang sáng.
   - `ffprobe` thời lượng.
   - Chạy `ebur128` xem độ to, khoảng −14 đến −16 LUFS là ổn.
   - Gửi bằng `SendUserFile`, tên file không dấu, chỉ chữ, số, khoảng trắng và `. _ -`.

### Làm hàng loạt cả thư mục

Khi người dùng đưa cả thư mục video ("tự lấy hết các video"):

- `device_list_dir` rồi `device_stage_files` (≤ 50 file mỗi lần). Mỗi video một thư mục riêng (`src.mp4` trỏ tới file đã stage, `W/` là thư mục làm việc).
- Sandbox chỉ có 2 CPU: đọc phụ đề 2 video song song (`xargs -P 2`), và một tiến trình nền render lần lượt video nào đã có bản dịch. Không bao giờ để 2 tiến trình render cùng một video: file ra bị hỏng.
- Dịch theo `W/ocr_frames.json` (chữ đọc được ở từng khung, có dấu cách) để chia dòng đúng nhịp từng cụm. Chỗ OCR không rõ thì cắt ảnh vùng phụ đề ở các mốc đó ra xem.
- `all` ghi video ra **cạnh file video gốc thật** (đường dẫn sau khi phân giải symlink), không ghi vào thư mục làm việc: lấy đường dẫn ở dòng `Xong:` trong log.
- Mỗi video xong: chuẩn hoá độ to, kiểm tra (số lỗi giải mã, thời lượng, LUFS, câu phải đọc nhanh quá chỗ, 4 khung hình), rồi chép vào thư mục đích theo từng cặp. Khi in lỗi `ffprobe`, chỉ đếm số dòng, đừng in hết.

### VieNeu trong sandbox

Sandbox không tải được model từ HuggingFace, nên phải lấy model người dùng đã tải sẵn trên máy.

1. **Người dùng làm một lần:** chép nguyên 2 thư mục từ `C:\Users\<tên>\.cache\huggingface\hub\` vào `Real\vieneu_model\`:
   - `models--pnnbao-ump--VieNeu-TTS-v3-Turbo`
   - `models--OpenMOSS-Team--MOSS-Audio-Tokenizer-Nano-ONNX`

   Thư mục `.cache` chỉ có sau khi người dùng đã chạy VieNeu trên máy ít nhất một lần (`long_tieng_vieneu.bat` hoặc `xem_giong_vieneu.bat`). **Không tự xin quyền đọc `.cache`** của người dùng: lần trước yêu cầu đó đã bị chặn. Chỉ dùng `Real\vieneu_model`.
2. **Claude:** `device_list_dir` thư mục `Real\vieneu_model` (recursive), rồi `device_stage_files` mọi file trong đó (tối đa 50 file và 500 MB mỗi lần gọi, chia nhiều lần nếu cần). File nằm ở `/mnt/user-data/uploads/vieneu_model/...`.
3. `pip install vieneu --break-system-packages` (pip vẫn chạy được trong sandbox).
4. `python3 scripts/vieneu_cloud_cache.py /mnt/user-data/uploads/vieneu_model ~/hf_home`. Script dựng lại cache HuggingFace và in lệnh chạy.
5. Đã chạy thật: 2 thư mục model khoảng 580 MB; file lớn nhất `vieneu_backbone_shared.data` (415 MB) stage được, nhưng phải stage riêng một lần gọi. Nạp model mất khoảng 4 giây, đọc một câu khoảng 6 giây trên CPU sandbox. Không cần thư mục `faster-whisper` nếu người dùng chép nhầm vào.
6. Chạy `vietsub_dub.py` với `HF_HOME=~/hf_home HF_HUB_OFFLINE=1` và `--engine vieneu --voice "Ngoc Huyen"`. Thử trước `voices` hoặc một câu ngắn; nếu báo thiếu file thì xem tên file bị thiếu, nhờ người dùng chép lại đủ thư mục.

Model đã stage sẽ mất khi sandbox bị dọn (khoảng 30 ngày hoặc sớm hơn). Lần sau chỉ cần stage lại từ `Real\vieneu_model`, người dùng không phải làm gì thêm.

### B. Chuẩn bị để người dùng tự chạy trên Windows

Dùng khi người dùng có máy tính và thư mục đã liên kết, thường là `...\Real\vietsub_dub`.

Nếu có shell chạy thẳng trên máy Windows (ví dụ `device_bash` chạy được), chạy `python vietsub_dub.py ...` ngay trên video ở máy, không cần sandbox hay `cloud_setup.sh`. Trên máy, VieNeu đọc model từ cache HuggingFace đã tải sẵn và chạy offline được với `HF_HUB_OFFLINE=1`.


- Thư mục làm việc của mỗi video là `<40 ký tự đầu tên video>_work` nằm cạnh video. Nếu video nằm trong thư mục dự án đã có `vi.srt` hoặc `zh.srt` thì dùng luôn thư mục đó.
- Lấy `zh.srt` bằng `device_stage_files`, dịch xong thì ghi lại bằng `device_commit_files`:
  - **ghi `vi.srt` trước, đợi vài giây rồi mới ghi `vi_dub.srt` trong một lần gọi riêng**. Công cụ dựa vào thời gian sửa file: `vi.srt` mới hơn `vi_dub.srt` thì tạo lại lời đọc, `vi_dub.srt` mới hơn file lồng tiếng thì lồng lại.
  - File đã có trên máy phải truyền `expectedMtimeMs`, lấy từ `device_list_dir`.
- `device_bash` thường không chạy được vì máy chưa bật ảo hoá. Chỉ dùng `stage` và `commit`, không xoá được file.
- Bảo người dùng kéo thả video vào file .bat:

  | File | Giọng |
  |---|---|
  | `long_tieng_vieneu.bat` | VieNeu. Đổi giọng ở dòng `set GIONG=Ngoc Huyen` |
  | `chay_tat_ca.bat` | Edge (nam) |
  | `long_tieng_offline.bat` | piper |

  Muốn làm chậm hoặc chọn kiểu phụ đề thì đưa lệnh `python vietsub_dub.py all "<video>" --engine vieneu --voice "Ngoc Huyen" --slow 1.25`.
- Sửa bộ công cụ xong thì ghi đè `vietsub_dub.py` trong thư mục người dùng, và cập nhật file `BACKUP_vietsub_dub_*.zip` trong `Real` nếu có.

## Dịch

- **Giọng văn:** văn nói vlog, xưng "mình / tụi mình", gọi khán giả là "các bạn". Video TikTok thì dùng "bạn", nói kiểu đời thường.
- **Mỗi dòng phải đọc vừa thời lượng của nó.** Số âm tiết tiếng Việt nên ≤ khoảng 1.2 lần số chữ Hán của dòng gốc. Câu bị cắt qua nhiều dòng thì dịch sao cho đọc liền vẫn xuôi.
- **Tên riêng:** địa danh Trung Quốc dùng âm Hán Việt (Tuân Nghĩa, Quý Châu…). Địa danh quen theo tiếng Anh thì giữ (Vladivostok). Không đoán bừa tên sản phẩm: ví dụ 傲雷行者 không phải "Seeker", nên ghi "Olight Hành Giả".
- **Sai sót trong phụ đề gốc:** sửa số liệu sai rõ ràng (ví dụ "57000千牛顿" là 57.000 Newton) và báo cho người dùng biết.
- **Quy đổi tiền tệ sang VND:**
  - Luôn tra tỉ giá hiện tại bằng tìm kiếm web trước khi dịch, không dùng tỉ giá cũ.
  - Lệnh `translate` (dịch máy) tự quy đổi bằng trang tỉ giá open.er-api.com. Sandbox của Claude chặn trang này, nên lệnh đó dùng tỉ giá cố định ghi trong code (`DEFAULT_VND_RATES`). Code bỏ qua từ ghép trùng tên tiền ("3 đô thị", "2 yên xe", "3 tệ nạn"…), nhưng bản dịch máy vẫn phải đọc lại.
  - Tự động quy đổi mọi đơn vị tiền tệ nước ngoài (`CNY / tệ / nhân dân tệ / 块 / 元`, `USD / đô / $`, `EUR / euro`, `JPY / yên`, `KRW / won`, `GBP / bảng Anh`…) sang **VND** và làm tròn tự nhiên cho văn nói tiếng Việt:
    - Ví dụ: *"Vì sao tài xế lâu năm chỉ đổ xăng 200 tệ"* → ở tỉ giá ~3.900 đ/tệ (`200 tệ ≈ 780 nghìn`), có thể dịch thành `780 nghìn` hoặc làm tròn gọn thành **`800 nghìn`** (*"chỉ đổ xăng 800 nghìn"*).
    - Quy tắc làm tròn theo độ lớn: `< 100 nghìn` làm tròn tới `5–10 nghìn`; `100 nghìn – < 1 triệu` làm tròn tới `10–50 nghìn` (hoặc tròn trăm nghìn với ước lượng như `780 nghìn → 800 nghìn`); `≥ 1 triệu` làm tròn tới `100 nghìn` hoặc nửa triệu (`2,5 triệu` / `2 triệu rưỡi`).
  - Cách ghi giữa hai file SRT:
    - `vi.srt`: ngắn gọn để hiện chữ (`800 nghìn`, `780 nghìn`, `2,5 triệu`, `50 nghìn`; thêm `đồng` / `VND` khi cần rõ ngữ cảnh).
    - `vi_dub.srt`: viết thành chữ đọc tự nhiên (`tám trăm nghìn`, `bảy trăm tám mươi nghìn`, `hai triệu rưỡi`), ưu tiên đọc `nghìn / triệu / tỷ / đồng` thay vì đọc `VND`.
  - Ngoại lệ: chỉ giữ nguyên tiền tệ gốc nếu ngữ cảnh nói đích danh về tờ tiền/mệnh giá vật lý, hoặc khi người dùng yêu cầu `giữ nguyên tiền tệ gốc` (hoặc `--keep-currency`).
  - Khi gửi bảng dịch cho người dùng duyệt trước, ghi chú ngắn tỉ giá đã dùng và các mốc tiền đã làm tròn.
- **`vi_dub.srt` là lời để đọc thành tiếng:**
  - viết số thành chữ ("hai mét rưỡi", "một phần trăm");
  - phiên âm tên riêng (Vla-đi-vô-xtốc, Rút-xki, Ô lai, ô kê, Choan Choan);
  - bỏ phần chú thích trong ngoặc;
  - dòng nào không muốn lồng tiếng (tiếng cười, câu nói tiếng Anh tại chỗ, "(phụ đề tạm nghỉ)") thì bỏ khỏi `vi_dub.srt`, chỉ giữ trong `vi.srt`.
- **Tiếng lóng và chửi thề:** làm theo người dùng. Bảng từ người dùng đã chốt (áp dụng mặc định cho mọi video):

  | Gốc | Vietsub (chữ hiện) | Lời đọc |
  |---|---|---|
  | "Fuck" đứng thành câu riêng | Đụ má. | đụ má |
  | semi-genius | thiên tài nửa mùa | thiên tài nửa mùa |
  | Genius! (đứng riêng, khen mỉa) | Xuất chúng! | xuất chúng |
  | Fucking genius | Thiên cmn tài. | Thiên con mẹ nó tài. |

  Các chữ "fucking" chỉ để nhấn mạnh thì không chèn chửi thề mỗi câu (có thể dùng "vãi chưởng" một hai chỗ). Chữ hiện khác lời đọc (như "cmn") vẫn tô sáng đúng từ khi chạy karaoke.
- **Chữ chú thích trên hình** (không phải lời thoại): quét toàn khung hình mỗi giây một lần bằng OCR, rồi ghi vào `overlays.json`, mỗi mục gồm `[{start, end, box:[x, y, w, h], zh, text}]`. Thêm lề cho `box` (y bớt 0.012, cao thêm 0.03). Bỏ qua khung tiêu đề đồ hoạ lớn.
- **Bộ nhận diện kênh gắn sẵn (`scripts/brand/`):**
  - Plugin đã lưu sẵn bộ nhận diện kênh **NHỮNG ĐIỀU ÍT AI BIẾT** (`avatar_nhung_dieu_it_ai_biet.jpg`, `anh_bia_nhung_dieu_it_ai_biet.jpg`, `brand.json`) nên mỗi lần dựng video sẽ tự động nhớ và chèn huy hiệu avatar tròn + tên kênh (phong cách navy mờ + viền vàng + chữ trắng-vàng bóng).
  - Tùy chỉnh nhanh bằng `--brand-pos auto|top-left|top-right|bottom-left|bottom-right`, `--brand-config <file.json>`, hoặc tắt bằng `--no-brand`.
- **Tự động nhận diện & làm mờ UI / disclaimer góc màn hình:**
  - `extract` và `render` tự dò watermark AI / nền tảng / disclaimer ở dải trên và dưới khung hình (`即梦AI`, `可灵AI`, `剪映`, `抖音`, `本视频由…制作`, `AI生成`, `仅供参考`, `剧情演绎`, `请勿模仿`…), bỏ qua vùng phụ đề chính, lưu vào `ui_boxes.json`.
  - Khi render, công cụ tự làm mờ mượt các vùng này và với `--brand-pos auto` sẽ chèn đè avatar + tên kênh lên đúng góc đó (nếu không phát hiện UI thì chèn mặc định ở góc trên bên trái). Tắt bằng `--no-blur-ui`.
- **Xử lý phần quảng cáo:**
  - Các câu quảng cáo / tài trợ / bán hàng **không cần dịch và không lồng tiếng**.
  - Giữ nguyên mốc phụ đề gốc trong `zh.srt` để công cụ **vẫn làm mờ phụ đề cũ** ở đoạn quảng cáo.
  - Ghi đúng `Quảng Cáo Tạm Không Dịch` vào `vi.srt` (có thể gộp các dòng quảng cáo liên tiếp thành 1 khối cho mượt).
  - Bỏ hoàn toàn các dòng quảng cáo khỏi `vi_dub.srt` (`script` / `to_speech_text` tự động bỏ qua `Quảng Cáo Tạm Không Dịch`, `[AD]`, `[QC]`).
  - Khi render, dòng `Quảng Cáo Tạm Không Dịch` tự động phát sáng highlight **nguyên dòng** theo hiệu ứng `karaoke-glow` ở cả 3 kiểu phụ đề (`classic`, `karaoke`, `karaoke-glow`).
- **Dấu câu quyết định chỗ nghỉ của giọng đọc:** các dòng nối tiếp (dòng sau viết thường) được đọc liền, không tự chèn dấu phẩy. Muốn giọng nghỉ ở đâu thì đặt dấu phẩy ở cuối dòng đó trong bản dịch. Dòng sau viết hoa là câu mới.
- **Sửa code xong muốn lồng lại** dù `vi_dub.srt` không đổi: xoá `W/cham_<k>x/dub_<giọng>.wav` (và `.log.json`, `.words.json`) rồi chạy lại `all`.

## Giọng đọc

| Giọng | Ở đâu chạy được | Ghi chú |
|---|---|---|
| VieNeu-TTS | Máy người dùng; sandbox nếu có `Real\vieneu_model` | 25 giọng, ví dụ "Ngọc Huyền". Nhân bản giọng bằng `--ref-audio` từ mẫu 3–8 giây. |
| Edge | Máy người dùng | Cần mạng. Microsoft hay ngắt kết nối; công cụ tự thử lại và lưu từng câu đã đọc. |
| piper | Ở đâu cũng chạy được | Giọng nữ, hơi máy. |
| OmniVoice qua VoiceStudio | Máy có card NVIDIA | Chưa chạy thử. |

- Giọng của Vbee như "HN - Ngọc Huyền" là giọng đám mây, không tải về máy được. Chỉ dùng qua web hoặc API trả phí.
- Không đi tìm hay tải model giọng nhân bản giọng của người thật, diễn viên lồng tiếng hay nhân vật (ví dụ Ngộ Không, Bát Giới bản RVC) khi không có quyền dùng. Thay vào đó gợi ý người dùng tự nhại giọng rồi nhân bản bằng VieNeu, hoặc chỉnh cao độ và tốc độ từ một giọng có sẵn.

## Khi sửa `vietsub_dub.py`

- Sau mỗi lần sửa:
  - chạy `python3 -m pyflakes`;
  - chạy lại `all` trên một đoạn ngắn (`render --limit 30`, hoặc video ngắn) và xem khung hình;
  - thử lại tình huống lỗi mà người dùng gặp.
- rapidocr trong sandbox là bản cũ (1.2.x): khi truyền tham số `det_*` cho `RapidOCR(...)` phải kèm `det_model_path=None`, nếu không sẽ báo `KeyError: 'model_path'`.
- Đóng gói skill: không kèm `__pycache__`, file .bat giữ nguyên CRLF.
- File .bat chỉ được chứa ký tự ASCII và xuống dòng kiểu CRLF. Khi viết bằng shell, chuỗi `>nul` có thể bị đổi thành `>/dev/null`: kiểm tra lại bằng grep.
- Đường dẫn Windows có dấu (ví dụ "Máy tính"): đọc và ghi ảnh bằng `imdecode` / `imencode`, không dùng `cv2.imread` trực tiếp. ffmpeg chạy với `cwd` là thư mục làm việc để bộ lọc `subtitles` nhận đường dẫn tương đối.
