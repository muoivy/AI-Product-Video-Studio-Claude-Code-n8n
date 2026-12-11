# AI Product Video Studio — Claude Code + n8n

**V1.1.0 — Foundation Architecture | Bản baseline chính thức | 11/12/2026**

Dây chuyền sản xuất video quảng cáo sản phẩm US E-commerce. Nhập JSON hoặc danh sách URL được phép, n8n điều phối, Python xử lý và FFmpeg xuất video. Claude Code là lớp phát triển/giám sát tùy chọn. AI chỉ được kết nối khi chủ dự án yêu cầu ở giai đoạn sau.

## Bắt đầu tại đây

| Tình huống | Đọc / chạy |
|---|---|
| Cài mới trên Windows | `docs/INSTALLATION.md` → `install_windows.bat` |
| Cài mới trên Ubuntu | `docs/INSTALLATION.md` → `bash install_ubuntu.sh` |
| Ubuntu đã chạy V1.1.0 | Mục cập nhật bảo toàn dữ liệu trong `docs/INSTALLATION.md` |
| Chuyển dự án sang một AI khác | `AI_HANDOFF.md` + toàn bộ source ZIP; đọc `AGENTS.md` |
| Muốn hiểu cấu trúc | `docs/ARCHITECTURE.md`, `docs/SOURCE_MAP.md` |
| Muốn chạy hằng ngày / xử lý lỗi | `docs/OPERATIONS.md` |
| Muốn thêm sản phẩm | `docs/INPUT_OUTPUT.md` |
| Muốn kết nối AI sau này | `docs/FUTURE_AI_PILOT.md`, `docs/COSTS_AND_QA.md`, `PLAN.md` |
| Muốn kiểm tra bằng chứng | `TEST_RESULTS.txt`, `RELEASE_NOTES.md`, `examples/verification/` |

## 1. Trạng thái hiện tại

- Đã chạy thật trên máy Ubuntu của người dùng: Docker + n8n + worker, nhận JSON mẫu, `demo_complete`, MP4 và SRT, dự toán API $0. Điều này xác minh pipeline kỹ thuật của bản trước khi đóng gói Foundation.
- Foundation giữ nguyên worker, provider adapters, FFmpeg renderer, SQLite và workflow 19 node. Chỉ tối ưu lớp triển khai, sửa cấu hình GET webhook và bổ sung bộ cài, tài liệu, kiểm thử.
- 51/51 bài backend/CLI/mock đạt trong môi trường xây dựng. Không có cuộc gọi API trả phí.
- Chưa kiểm thử thực tế Windows, import/publish route mới trong n8n, đăng nhập Claude Code/MCP end-to-end, marketplace live hoặc AI live. Không gọi bản này là production-ready. Xem `TEST_RESULTS.txt`.

## 2. Cài đặt lần đầu

Yêu cầu: Python 3.11+, Docker Engine + Compose v2 (Ubuntu) hoặc Docker Desktop với Linux containers/WSL 2 (Windows). Bộ cài là script tự động thiết lập **ứng dụng**, không phải file EXE offline chứa Docker/Python; cần cài các điều kiện này trước và có Internet để pull/build lần đầu. Không cần Claude Pro, OpenAI, fal.ai, Gemini hay n8n Cloud.

Ubuntu: mở Terminal tại thư mục chứa docker-compose.yml:

```bash
bash install_ubuntu.sh
```

Windows: mở Docker Desktop, giải nén vào một thư mục riêng trên ổ cứng (ví dụ `C:\AIStudio\claude-n8n-video-v1.1.0`), chạy `install_windows.bat`. Nếu chạy từ PowerShell: `.\install_windows.bat`.

Vào http://localhost:5678. Tạo owner n8n cục bộ nếu lần đầu; import `workflows/product-video-batch.json` → Save → Publish/Activate. Kiểm tra node 04 Production URL là `/webhook/video-batch-status`. Không import song song hai workflow trùng POST route. Xem hướng dẫn chi tiết nếu đang dùng workflow cũ.

## 3. Test A — không gọi AI

Ubuntu: `bash test_offline_ubuntu.sh`. Windows: `test_offline_windows.bat`.

Kỳ vọng: `PASS: demo_complete, technical_pass=true, $0 AI estimate.`; video 15s 720×1280, 24 FPS, H.264/AAC (âm thanh local im lặng). Script in đường dẫn file thật sau khi kiểm tra tồn tại. Batch mẫu `wallet-offline-001` có tính idempotent. Muốn nghiệm thu một lượt mới chủ đích, dùng `python3 manage.py test-offline --batch-id wallet-foundation-002` (Windows: `py -3` thay `python3`).

Nếu GET báo 404, **không tạo lại batch ID mới**. Dùng `python3 supervisor.py inspect wallet-offline-001` để đọc trạng thái trực tiếp từ SQLite, sau đó sửa status route theo INSTALLATION. Không đồng nghĩa render bị lỗi.

Sau khi test thật thành công, có thể dùng `python3 manage.py pin-n8n` (Windows: `py -3`) để lưu digest image n8n đang chạy vào `.env`, không restart. Gói không áp đặt một digest chưa nghiệm thu. Image mặc định lần cài mới vẫn là `latest`, các dependency worker vẫn dùng constraints của baseline.

## 4. Vận hành thông thường

| Công việc | Ubuntu | Windows |
|---|---|---|
| Cài đặt / build | `bash install_ubuntu.sh` | `install_windows.bat` |
| Mở lại | `bash start_ubuntu.sh` | `start_windows.bat` |
| Dừng (khi không còn job chạy) | `bash stop_ubuntu.sh` | `stop_windows.bat` |
| Test offline | `bash test_offline_ubuntu.sh` | `test_offline_windows.bat` |
| Kiểm tra dịch vụ | `python3 manage.py status` | `py -3 manage.py status` |
| Kiểm tra batch | `python3 supervisor.py list` | `py -3 supervisor.py list` |

Hệ thống chạy khi máy/Docker còn hoạt động. Đóng Chrome/Terminal không hủy batch. Hai máy có data và n8n volume riêng, không tự đồng bộ. `ENABLE_LLM=false`, `ENABLE_PAID_MEDIA=false` phải giữ nguyên ở Foundation. Launchers từ chối nếu cờ AI được bật trong cấu hình hoặc môi trường shell; không tự ghi đè key/config đã có.

## 5. Chốt và bàn giao

Không nâng version, thêm dashboard, provider, batch song song hay chạy thử API thật ở giai đoạn này. Bảo toàn source ZIP và `VERSION`. Khi chuyển chat, tải ZIP + `AI_HANDOFF.md`, không đính kèm `.env`, `.mcp.json` local, SQLite thực tế, n8n volume hoặc dữ liệu khách hàng. AI phải đọc baseline trước khi đề xuất, không giả định đã chạy API live.
