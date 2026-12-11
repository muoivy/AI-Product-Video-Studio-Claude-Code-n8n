# 02 — Triển khai, vận hành và Claude Code

## A. Cấu hình môi trường

Bản mẫu self-hosted chạy trên máy nội bộ. Docker Compose tạo worker (Python 3.12, FastAPI, FFmpeg) và n8n (port host 127.0.0.1:5678, volume n8n_data). Worker không publish port. Worker mount `./data:/data`; UID/GID lấy từ host trong setup_env.py (Windows mặc định 1000/1000). Chỉ một worker process. File `.env` do owner giữ, không commit; không dùng key trong n8n node expression. N8N_ENCRYPTION_KEY bảo vệ credential store n8n; STUDIO_TOKEN xác thực batch webhook riêng.

| Biến | Mặc định / tác dụng |
|---|---|
| STUDIO_TOKEN | Random secret, header X-Studio-Token |
| N8N_ENCRYPTION_KEY | Random secret, lưu an toàn với backup |
| AI_PROVIDER | openai; tùy chọn gemini |
| OPENAI_API_KEY | Trống, owner nhập nếu dùng |
| ENABLE_LLM | false (offline không gọi provider) |
| ENABLE_PAID_MEDIA | false (không tạo actor/video) |
| GEMINI_API_KEY / GEMINI_MODEL | Trống / gemini-3.1-flash-lite; optional |
| FAL_KEY | Trống |
| TOTAL_ESTIMATE_CAP_USD | 10, cap tích lũy installation |
| MAX_BATCH_PRODUCTS | 10, pilot limit |
| N8N_IMAGE | latest khi cài mới; dùng `manage.py pin-n8n` sau khi xác nhận runtime |
| STUDIO_STATUS_WEBHOOK_ID | Trống cho workflow mới; UUID Production của node 04 nếu giữ workflow cũ |
| HOST_UID/GID | từ máy cài (Windows fallback 1000) |

Không đổi model/provider giữa lô. OpenAI model pilot cố định trong code `openai_provider.py`; Gemini model configurable nên cần xem giá trước, reserve không tự điều chỉnh theo model. Khi muốn đổi cấu hình, xử lý xong/đánh giá các job, backup DB, update `.env`, recreate worker. Job AI lưu snapshot provider/model và kiểm tra trước gọi API. Nâng cap không làm job terminal tự chạy lại. Không sửa ledger.

## B. Kiểm thử và cài đặt

Thực hiện `docs/INSTALLATION.md`. Foundation chỉ cần Test A, không kết nối AI. `docs/FUTURE_AI_PILOT.md` là tài liệu tham khảo cho giai đoạn sau. Nếu Docker chưa có, dùng offline_smoke. Để kiểm tra container:

```bash
docker compose ps
docker compose logs --tail=100 worker
docker compose logs --tail=100 n8n
docker compose exec worker python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
```

Health chỉ xác nhận cấu hình hiện diện, FFmpeg trong container, không verify key/quota. Không share log có bí mật. Nếu n8n import không hợp version, dừng trước khi bật AI, kiểm từng node payload/typeVersion trong JSON. Save, publish và xác nhận webhook production `/webhook/` (không `/webhook-test/`). Dùng Manual Trigger để chạy một stage khi cần; schedule 15s tự chạy khi publish. `--wait` CLI chỉ poll status, không tự gọi media. Đóng CLI không hủy batch; máy và Docker phải còn chạy. `docker compose down` không xóa data (không `-v`); pause bằng dừng n8n chỉ ngừng dispatch mới, stage worker đang thực thi có thể vẫn chạy, không phải cancellation/provider refund.

## C. Trình tự giao việc bằng Claude Code

1. Cài và login Claude Code theo trang chính thức, mở project folder (không cần API Claude riêng cho runtime). Dùng gói Claude hiện có nếu đủ điều kiện. Chi phí Claude trong buổi phát triển vẫn phụ thuộc gói.
2. Đọc CLAUDE.md và tài liệu, chạy doctor/quote/list. Claude review workflow, worker và test. Không cho quyền bỏ qua xác nhận. Các subagent chỉ đọc.
3. Khi cần, dùng các lệnh sau (không mất phí AI ngoài phiên Claude):

```
Đọc CLAUDE.md và docs/ARCHITECTURE.md. Dùng workflow-reviewer để kiểm tra 19 node và hợp đồng endpoint. Không chỉnh sửa, không gọi AI provider, báo cáo rủi ro.
```

```
Dùng supervisor quote để tính 5 sản phẩm với mode hybrid, clip 8s, tính cả fallback QA. Chưa submit. Trình bày ngân sách cần đặt và điều kiện phải xác nhận.
```

```
Kiểm tra batch wallet-offline-001 bằng MCP hoặc supervisor CLI. Liệt kê job lỗi, stage, request ID nếu có, đề xuất cách xử lý. Không reset ledger và không tự gửi lại request.
```

4. Sau khi chủ sở hữu đã xác nhận input, model, chi phí và rights, Claude có thể chạy CLI batch chính xác theo README; hoặc chủ sở hữu chạy trực tiếp. Không để Claude tự bật API hoặc tăng budget. Batch sau khi được enqueue chạy tự động từ collect đến terminal status. Không phải approve từng clip.
5. Sau pilot, yêu cầu Claude review lỗi, viết patch mới, chạy tests mock/offline, tạo phiên bản mới. Không đổi code đang xử lý lô.

## D. API contract ví dụ cho tích hợp JSON tự động

`submit.py` dùng standard library; chỉ loopback, no proxy/no redirect. Kết nối tích hợp riêng nên tạo JSON file rồi gọi CLI. Với server webhook local, truyền header xác thực từ secret store; không đặt token vào URL, không hard-code. Yêu cầu JSON:

```
POST http://127.0.0.1:5678/webhook/video-batch
Content-Type: application/json
X-Studio-Token: <secret>
```

Response mẫu minh họa (không phải kết quả live):

```json
{"batch_id":"pilot-001","mode":"offline","budget_usd":0,"reserved_estimate_usd":0,"done":false,"jobs":[{"job_id":"example-id","stage":"collect","status":"queued","output":null}]}
```

HTTP 401 token sai; 400 rights/mode/key/budget hoặc pilot limit; 422 input schema; 409 batch ID dùng với input khác. GET `/webhook/video-batch-status?id=<batch_id>` dùng cùng header; workflow cũ xem cách cấu hình UUID trong `docs/INSTALLATION.md`. Không tự sinh ID khác khi POST timeout; GET ID đã gửi, nếu không có job xác minh qua log trước khi submit cùng ID.

## E. Xử lý sự cố

| Dấu hiệu | Xử lý |
|---|---|
| Cổng 5678 bận | Dừng instance cũ sau backup; chạy một project. Nếu đổi port cần sửa Compose/client đồng bộ. |
| Webhook 404 | Kiểm tra Production URL node 04, Publish/Activate, dùng `manage.py configure-status` với URL cũ nếu cần. Xem chi tiết trong INSTALLATION.md. Không submit ID mới. |
| Worker unhealthy | `docker compose logs worker`, quyền thư mục, biến môi trường, FFmpeg. |
| Source blocked / CAPTCHA / mismatch | Dùng catalog JSON được phép của đúng SKU; không bypass. |
| Missing images | Đặt ảnh dưới `data/inbox`, JSON path relative; kiểm tra file/quyền. |
| 401/403/429 từ AI | Kiểm tra key/quota/model ở dashboard. Job terminal; không tự retry. |
| budget_blocked | Kiểm tra ledger và actual billing; không sửa DB. Tạo batch mới có chủ đích chỉ sau khi đối chiếu chi phí và quyền. |
| needs_review, có request ID | Tra provider dashboard, tải/đối chiếu thủ công nếu cần. V1.1 không tự resume unknown paid job. |
| needs_review, không request ID | Trạng thái không chắc sau crash/timeout; tra lịch sử provider trước khi quyết định rerun. |
| completed_local | Thành phẩm local, không phải hybrid success. Xem fallback_reason và QC. |
| demo_complete | Chỉ test kỹ thuật; không xác nhận chất lượng quảng cáo. |
| needs_review có candidate_output | Không đưa vào pipeline đăng hàng loạt. Xem manifest/QA và đối chiếu nguồn. |

## F. Backup và nâng cấp

Dừng nhận lô mới, đợi terminal hoặc xử lý riêng job đang chạy. Sao lưu nguyên `data/` khi worker đã dừng (kể cả SQLite journal/WAL nếu có). Lưu `.env` riêng an toàn và volume n8n (giữ encryption key). Lưu workflow JSON, version code, catalog date. Không commit dữ liệu riêng. V1.1 dùng thư mục mới, không tự migrate in-flight DB V1.0; copy các ảnh đầu vào được phép, import workflow mới một lần. Nếu cần giữ lịch sử cũ, giữ archive nguyên vẹn, không copy DB cũ để reset cap. Restore vào môi trường tách biệt với AI disabled, kiểm `supervisor list` trước khi publish. Đừng dùng bản sao DB để chạy lại batch đang có request paid.

## G. Môi trường production tương lai

Sau khi đạt benchmark 20–30 sản phẩm: khóa version dependency + image digest, backup định kỳ, PostgreSQL cho state/ledger, Redis nếu cần queue mode, distributed lock, idempotency/remote reconciliation, rate limit theo provider, S3-compatible storage, monitoring, quyền owner/operator, ingress TLS và secrets manager. Chỉ dùng n8n Community theo điều khoản phù hợp với use case nội bộ; nếu cung cấp dịch vụ cho bên ngoài xem xét license. Không mở pilot local ra public Internet. Cần test restoration, cost reconciliation, incident response, concurrency trước mở rộng.
