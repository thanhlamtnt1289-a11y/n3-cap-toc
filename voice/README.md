# Giọng đọc Muse cho Giảng đường

1. `python3 tools/voice-scripts.py` (thêm `--kana` nếu giọng Việt của Muse đọc sai chữ Hán) soạn kịch bản:
   `voice/muse/*.txt` để dán vào Muse, `voice/scripts/*.json` để công cụ cắt khớp câu.
2. Trong Muse: `gd-thay-*` dùng giọng nam (thầy), `gd-tro-*` dùng giọng nữ (trò).
   Lưu file âm thanh trùng tên tệp kịch bản, ví dụ `gd-thay-01.m4a`, rồi nén tất cả thành một zip.
3. Trên Mac: `python3 tools/voice-align.py <file zip>` cắt từng câu vào `audio/`, ghi `audio/manifest.json`
   và báo cáo `voice/bao-cao-nhan-chu.md`.
4. App đọc `audio/manifest.json`: câu nào có file thì phát giọng Muse, chưa có thì đọc bằng giọng máy.
