# Source map — nơi sửa code khi có yêu cầu mới

**V1.1.0 — Foundation Architecture.** Các file dưới đây là source chính thức trong ZIP, không phụ thuộc lịch sử chat. Mục này giải thích trách nhiệm để AI khác không sửa nhầm hoặc viết lại hệ thống. Kiến trúc và contract chi tiết ở `ARCHITECTURE.md`, trạng thái ở `TEST_RESULTS.txt`.

## 1. Lớp triển khai và CLI

| File / thư mục | Trách nhiệm | Chỉ sửa khi |
|---|---|---|
| `docker-compose.yml` | n8n + worker, localhost port 5678, private worker, env, bind mount data, n8n volume | Có yêu cầu thay đổi môi trường triển khai |
| `worker/Dockerfile`, `worker/requirements.txt` | Worker Linux Python, FFmpeg, fonts, dependency | Cần dependency/runtime có test |
| `.env.example`, `setup_env.py` | Tạo `.env` local và secret nếu chưa tồn tại; Windows/Linux UID/GID | Thay đổi config chính thức |
| `manage.py` | install/start/stop/status/doctor, test-offline, configure-status, pin-n8n | Vấn đề cài đặt/khởi động/status |
| `*_ubuntu.sh`, `*_windows.bat` | Wrapper mỏng gọi `manage.py` theo từng OS | Vấn đề launcher hoặc host Python |
| `submit.py` | Đọc input và tham số CLI, xác nhận live, stable batch ID, polling | Thay đổi UX nhập batch |
| `client.py` | HTTP local có token, không redirect/proxy, JSON/TXT loader, status route legacy/static | Lỗi webhook, HTTP client hoặc input file |
| `workflows/product-video-batch.json` | POST/GET, scheduler, route stage (19 node) | Workflow routing hoặc endpoint cần thay đổi |

## 2. Lớp nghiệp vụ (giữ nguyên từ source V1.1.0 ban đầu trong gói Foundation)

| File | Trách nhiệm | Điểm mở rộng phù hợp |
|---|---|---|
| `worker/app.py` | Schema Batch/Item/Step, queue, SQLite, stage/status, `enqueue`, `reserve`, `public_batch`, `next_job`, stage handlers | Orchestration nghiệp vụ, state/budget; thay đổi phải có migration/test |
| `worker/sources.py` | Kiểm URL/marketplace identity, thu thập HTML, xử lý sản phẩm/ảnh | Source adapter đã được phép, fixture riêng |
| `worker/director.py` | Structured marketing Plan/Review, prompt, provider selection, validate claims/fidelity | Kịch bản và quality rules, không tự mở thêm provider |
| `worker/openai_provider.py` | OpenAI request schema, image input, frame sampling, transcription | Tương thích model thật sau khi chủ dự án phê duyệt |
| `worker/fal_api.py` | Media provider REST/queue/poll/download | Kiểm payload/endpoint và cost catalog trước đổi model |
| `worker/renderer.py` | Video scenes/clip/ảnh, FFmpeg, audio, caption, probe | Bố cục/hậu kỳ, giữ 15s và spec mặc định nếu không yêu cầu khác |
| `worker/studio.py` | Shared models/config, file paths và cấu trúc dựng video | Cấu trúc renderer; đây không phải UI riêng |
| `worker/pricing.py` | Catalog reserve, dự toán quote | Thay giá/model có xác minh, version catalog |

Mọi thao tác trả phí nằm trong worker và chỉ được thực hiện sau khi xác nhận theo stage. Không chuyển ledger/logic sang n8n tùy tiện. Prompt runtime nằm cùng schema ở `director.py`/`app.py` (xem `prompts/README.md`). `CLAUDE.md` không được gửi vào prompt quảng cáo.

## 3. Giám sát và phát triển

- `supervisor.py`: doctor/list/inspect/quote từ SQLite read-only. Không gọi API, không sửa DB.
- `mcp_server.py`: bốn công cụ stdio read-only bọc supervisor. `setup_mcp.py` tạo `.mcp.json` local với Python venv theo máy. Không phải runtime bắt buộc.
- `.claude/agents/`: workflow-reviewer, provider-reviewer, test-reviewer. Đây là hướng dẫn review, không phải các agent nền đang chạy hàng ngày.
- `tests/test_worker.py`, `tests/test_v110.py`: kiểm thử nghiệp vụ đã có; `tests/test_foundation.py`: 18 test lớp triển khai bổ sung.
- `offline_smoke.py`: tạo DB tạm, render MP4 thật qua FastAPI test client (không n8n), lưu output demo; không ghi đè DB vận hành.
- `examples/wallet.json`, `data/inbox/wallet/`: fixture demo local; `examples/urls.txt`: ví dụ cấu trúc input URL, không bảo đảm thu thập được sản phẩm live.

## 4. Cấu trúc thư mục runtime

```text
data/
  batch.sqlite3
  inbox/                         # ảnh nguồn được phép sử dụng
  requests/                      # batch input riêng của user
  assets/products/<job_id>/
    product.json
    original/
    script.json
    actor.jpg                    # nếu hybrid
    actor_clip.mp4               # nếu hybrid
    timeline.json
    image_qa.json                # nếu có
    transcript.json              # nếu có
    final_qa.json                # nếu có
    manifest.json
    output/video.mp4
    output/captions.srt          # nếu có
    rejected/                    # nếu có
```

`data/` runtime được mount vào worker. File DB thật chỉ xuất hiện khi chạy. Source ZIP không chứa `.env` live, database, volumes, `.mcp.json` local, virtualenv hay cache. Chỉ đóng gói ảnh ví fixture và kết quả demo, không đóng gói các batch đang vận hành. Để bàn giao AI, dùng chính source ZIP và `AI_HANDOFF.md`, không gửi thư mục runtime của máy đang chạy.

## 5. Hướng phân tích lỗi trước khi sửa

| Triệu chứng | Điểm kiểm tra trước |
|---|---|
| Docker chưa chạy / lỗi quyền | INSTALLATION, Docker logs, host OS; không sửa AI provider |
| POST 404 / GET 404 | Publish, node 01/04 Production URL, client.py, configure-status; dùng supervisor DB read-only |
| Job không chạy | Scheduler, `/next`, Switch, `jobs.stage/status/due`, worker log |
| Không tìm được ảnh / sai variant | `sources.py`, `worker/app.py` collect, `product.json`, original asset |
| Dự toán lỗi / lặp request | `reserve`, ledger, provider snapshot, request ID; tuyệt đối không reset |
| Chất lượng actor sai | Plan/image prompt, ảnh gốc, `image_qa`; không tăng chi phí tự động |
| Clip bị lỗi hoặc thoại không khớp | fal adapter, transcript, final QA, fallback; không re-bill khi chưa rõ trạng thái |
| Video không đúng spec | renderer, timeline, FFprobe, manifest; chạy offline smoke/test fixture |

Không sửa source ở giai đoạn bàn giao nếu người dùng chỉ yêu cầu đọc/hiểu. Những hướng nâng cấp nằm trong PLAN, chưa triển khai.
