# 01 — Kiến trúc hệ thống

AI Product Video Studio · Claude Code + n8n · V1.1.0 — Foundation Architecture · 11/12/2026

## 1. Mục tiêu, phạm vi và quyết định thiết kế

- Một đầu vào lô: danh sách URL được phép từ Amazon.com, Walmart.com, Etsy.com hoặc JSON chuẩn hóa từ dữ liệu nhà cung cấp. Không bắt người dùng viết prompt, chọn từng cảnh hay dựng timeline.
- Một đầu ra cho mỗi sản phẩm hợp lệ: MP4 dọc 15 giây, 720 × 1280, 24 FPS, H.264/AAC, cùng dữ liệu nguồn, kịch bản, ảnh AI (nếu có), clip AI (nếu có), QC và manifest. MVP không tự đăng bán, không tự chạy quảng cáo.
- Mô hình chi phí thấp Actor First: một ảnh người đại diện, tối đa một clip Veo 4/6/8 giây, phần còn lại dựng bằng ảnh gốc. Không bắt buộc tạo media AI nếu sản phẩm không phù hợp hoặc không đủ ngân sách.
- Claude Code là control plane dành cho người phát triển. n8n là execution plane cho vận hành tự động. Worker là nơi thực thi và đảm bảo tính đúng đắn. Claude không được giao quyền chi tiền tự do.
- Không yêu cầu Google Flow hay thao tác copy prompt giữa các website. Không dùng session/cookie hoặc API không chính thức. Có thể chạy hoàn toàn không cần AI trong Test A.
- Giữ baseline n8n V1.0: 19 node, worker, source adapters, FFmpeg templates, dữ liệu mẫu. Thêm OpenAI Responses + transcription, provider snapshot, CLI supervisor, project config Claude, MCP tùy chọn và tài liệu. Gemini được giữ dưới dạng adapter lựa chọn; không chạy song song hai LLM mặc định.
- Tách cổng quản trị (localhost), thông tin xác thực (worker .env), dữ liệu bền vững (SQLite + filesystem), media processing (CPU). Không cần Redis, Kubernetes hay GPU cho pilot.

## 2. Sơ đồ thành phần

```mermaid
flowchart TD
  U[User / URL list / product JSON] --> CLI[submit.py - authenticated batch]
  C[Claude Code - control plane] --> CLI
  C --> M[MCP read-only / supervisor.py]
  M --> DB[(SQLite batch ledger)]
  CLI --> N[n8n webhook + schedule + switch]
  N --> W[FastAPI single worker]
  W --> DB
  W --> FS[(Local product assets)]
  W --> S[Collector - authorized HTML / JSON]
  W --> D[OpenAI GPT-6 Luna - structured plan]
  W --> I[fal.ai - Nano Banana Edit]
  W --> Q[Vision QC - source vs actor image]
  W --> V[fal.ai - Veo 3.1 Lite I2V]
  W --> R[Pillow + FFmpeg hybrid render]
  W --> T[FFprobe + GPT-Transcribe + sampled frame QC]
  R --> FS
  T --> DB
  FS --> O[MP4 + manifest + QA evidence]
```

Hai luồng tách biệt: Claude sử dụng CLI/MCP để kiểm tra hệ thống hoặc submit batch được người dùng cho phép. n8n lấy job và gọi worker theo trạng thái, không phụ thuộc Claude đang mở. Worker gọi provider thông qua adapter REST và tự ghi ngân sách. Gemini chỉ là lựa chọn thay thế cho OpenAI nếu được người vận hành cấu hình trước batch.

## 3. Các service và hợp đồng giao tiếp

| Component | Mã nguồn / runtime | Nhiệm vụ | Giao tiếp |
|---|---|---|---|
| Claude control plane | `CLAUDE.md`, `.claude/agents/*.md` | Thiết kế, review, sửa lỗi, test, giao batch theo quyền | CLI, MCP local stdio |
| Deployment helper | `manage.py`, `setup_env.py`, install/start/stop/test scripts | Cài đặt và test Foundation, cấu hình status route, pin n8n tùy chọn | Docker Compose, .env |
| CLI client | `client.py`, `submit.py` | Đọc TXT/JSON, nêu rõ mode, batch ID, quyền, ngân sách | HTTP localhost:5678, header X-Studio-Token |
| Supervisor | `supervisor.py`, `mcp_server.py` | Doctor, quote, list, inspect | SQLite read-only; JSON; MCP tùy chọn |
| n8n orchestrator | `workflows/product-video-batch.json` | Nhận batch, trạng thái, scheduler 15s, Switch theo stage | HTTP worker:8000 trong Docker |
| Worker | `worker/app.py` | Pydantic contracts, job state machine, atomic estimate ledger | FastAPI, SQLite |
| Source collector | `worker/sources.py`, `collect()` | URL recognition, product identity, HTML parser, source permissions, image download | HTTP(S) public, filesystem |
| AI Director | `worker/director.py` | Plan/Review schemas, prompt, validation, provider routing | OpenAI hoặc Gemini |
| OpenAI adapter | `worker/openai_provider.py` | Responses Structured Outputs, images, transcript, frame extraction | Official OpenAI REST |
| Media adapter | `worker/fal_api.py` | Submit, status, result, media download | Official fal queue |
| Render | `worker/renderer.py`, `worker/studio.py` | Normalize, local scenes, video trim, audio, captions | Pillow, FFmpeg, FFprobe |
| Cost catalog | `worker/pricing.py` | Giá reserve, quote | Micro USD integer |

## 4. Claude Code: cơ chế giao việc

Claude Code đọc quy tắc dự án. Ba subagent đọc/review riêng: workflow-reviewer (workflow, scheduler), provider-reviewer (schema, prompt, cost, QC), test-reviewer (test evidence, regression). Đây là cấu hình Claude Code project subagent; không phải các agent AI được gọi trong từng video. Bản V1.1 không tích hợp Claude Agent SDK hoặc chạy `claude -p` cho từng job.

Ví dụ người dùng giao việc: "Quote 5 sản phẩm, 8s. Không chạy API. Kiểm tra batch lỗi." Claude gọi `supervisor.py quote/inspect` hoặc MCP tools. Nếu người dùng xác nhận batch cụ thể, Claude có thể dùng `submit.py` với mode/budget/batch-id và các cờ xác nhận. Worker kiểm tra quyền và ngân sách độc lập. n8n không cần đọc prompt của Claude trong mỗi bước. Các quyết định sáng tạo cụ thể được model OpenAI thực hiện qua JSON schema chứ không qua cuộc hội thoại liên tục giữa Claude và ChatGPT.

MCP cung cấp `studio_doctor`, `studio_list_batches`, `studio_inspect_batch`, `studio_quote`. Chỉ đọc dữ liệu và tính toán, không tạo job, không ghi DB, không có API key trong output. Claude vẫn cần quyền người dùng cho shell; deny rules không phải hệ thống sandbox toàn diện. Không đặt Claude ở chế độ bỏ qua quyền.

## 5. n8n workflow — 19 node thực tế

```mermaid
flowchart TD
  A[POST video-batch] --> B[POST worker batches] --> C[Respond batch]
  D[GET video-batch-status?id=...] --> E[GET worker batches/id] --> F[Respond status]
  G[Schedule 15s] --> I[GET worker next]
  H[Manual Trigger] --> I
  I --> J{Switch stage}
  J --> K[collect]
  J --> L[analyze]
  J --> M[image_submit]
  J --> N[image_poll]
  J --> P[image_qa]
  J --> Q[video_submit]
  J --> R[video_poll]
  J --> S[render]
  J --> T[final_qa]
```

Ba trigger đường vào: webhook POST, webhook GET, schedule; thêm manual trigger phục vụ debug từng bước. Hai webhook dùng HTTP Request và Respond to Webhook để chuyển tiếp mã HTTP, dữ liệu và token. Schedule/manual lấy `/next`; Switch có 9 output, mỗi output gọi một `/step/<stage>` tương ứng. Nếu không có job, không có output stage phù hợp. Worker lưu trạng thái mới; tick tiếp theo đọc lại DB. Không giữ một workflow execution mở chờ hàng phút/hàng giờ, không dựa vào trạng thái tạm trong canvas. Timeout render 600s; stage AI 180s; cả execution 720s. Tick trùng được worker khóa và bỏ qua. Không bật retry POST sinh media.

**Node list:** 01 Nhận danh sách; 02 Lưu lô và ngân sách; 03 Trả batch ID; 04 Xem trạng thái; 05 Đọc kết quả; 06 Trả trạng thái; 07 Schedule; Manual Trigger; 08 Lấy job; Switch; 09 Thu thập; 10 AI phân tích; 11 Tạo ảnh; 12 Chờ ảnh; 13 QC ảnh; 14 Tạo video; 15 Chờ video; 16 Render; 17 Final QC. Tổng cộng 19 node.

## 6. Data plane và state machine

```mermaid
stateDiagram-v2
  [*] --> collect
  collect --> analyze: source verified
  collect --> failed: invalid or blocked source
  analyze --> image_submit: hybrid feasible
  analyze --> render: offline / local / fallback
  image_submit --> image_poll: request ID persisted
  image_poll --> image_poll: pending
  image_poll --> image_qa: media downloaded
  image_qa --> video_submit: QC pass
  image_qa --> render: QC rejected, fallback allowed
  video_submit --> video_poll: request ID persisted
  video_poll --> video_poll: pending
  video_poll --> render: usable media / fallback
  render --> final_qa: MP4 produced
  final_qa --> completed: hybrid auto QC pass
  final_qa --> completed_local: local auto QC pass
  final_qa --> demo_complete: offline tech pass
  final_qa --> render: hybrid rejected, local fallback
  final_qa --> needs_review: rejected / ambiguous
```

Bất kỳ bước nào có thể thành `budget_blocked` nếu reserve không đủ, hoặc `needs_review` nếu lỗi không thể kết luận. `stage` là bước tiếp theo hoặc bước gây lỗi; `status` là queued, running, completed, completed_local, demo_complete, needs_review, failed, budget_blocked. Terminal jobs không được schedule lại. Single process + lock + transaction `BEGIN IMMEDIATE` đảm bảo không thực thi cùng stage hai lần trong pilot. Ledger UNIQUE(job, stage) bảo vệ phí dự toán cho một media submit hoặc AI call. Poll không reserve thêm. SQLite lưu stage/due/updated; remote request ID lưu sau khi phản hồi được nhận. Nếu crash giữa POST và lưu ID, trạng thái có thể chưa biết; restart biến running thành needs_review, không gửi lại. Đây không phải exactly-once guarantee của mạng/provider, chỉ là cơ chế tránh tự replay trong worker.

## 7. Hợp đồng input và output

`Batch`: batch_id (1–80 ký tự chữ/số/_/-); mode offline/local_ai/hybrid; budget_usd (không âm, hữu hạn, tối đa 10000 theo schema và bị giới hạn thêm bởi cap cài đặt); rights_confirmed; ai_seconds 4/6/8; fallback_local; items 1–100 theo schema, mặc định pilot tối đa 10. `Item`: product_id, url, title, description, images, verified_features. Có URL hợp lệ hoặc title + images. Dedupe theo marketplace+ID, product_id hoặc hash record; phạm vi một batch. Không dedupe xuyên batch. Cùng batch_id và input/config giống nhau trả job cũ; khác nội dung HTTP 409. User JSON có title+images dùng làm nguồn dữ liệu ưu tiên. URL phải có mã sản phẩm; không nhận URL trang search hoặc shortlink chưa xác định.

`POST /webhook/video-batch` → batch status JSON; `GET /webhook/video-batch-status?id=<batch_id>` → status. Bản Foundation mới dùng path cố định; node 05 đọc `$json.query.id`. Workflow cũ đã import dùng path động `video-batch/:id` có UUID do n8n sinh; hỗ trợ qua `STUDIO_STATUS_WEBHOOK_ID`, xem `docs/INSTALLATION.md`. Cả hai cần `X-Studio-Token`. Worker private endpoints tương ứng `/batches` và `/batches/<bid>`; `/health` cho healthcheck; `/next` và `/step/<stage>` chỉ trên mạng Docker riêng của dự án. Không expose worker port. API response trả batch_id, mode, ai_snapshot, budget_usd, reserved_estimate_usd, done, jobs. Job có job_id, stage, status, title, production, fallback_reason, output hoặc candidate_output, qa, remote_request_ids. Không gửi ảnh/base64 hoặc credentials vào status. Manifest local có thêm plan, usage, source metadata, history.

## 8. Thiết kế từng công đoạn

### Collect

Kiểm tra ASIN, Item ID, listing ID, redirect và canonical; xác nhận bằng chứng identity. Parse schema.org Product hoặc DOM selector kế thừa. Chặn URL private/loopback, validate IP mỗi redirect, pin IP và kiểm tra TLS. Tôn trọng robots; nếu bị chặn hoặc không đủ bằng chứng, ghi lỗi. Không mở trình duyệt, không giải CAPTCHA. Ảnh tải về có giới hạn kích thước, xác nhận MIME bằng Pillow, EXIF transpose, normalize và kiểm tra SHA-256. Giữ byte nguồn cạnh bản render JPEG; tối đa ba ảnh hợp lệ. Với URL nguồn, cần quyền sử dụng ảnh/mô tả và điều khoản marketplace; public không đồng nghĩa được phép quảng cáo.

### Analyze / Creative Director

`Plan` gồm category, audience, concept enum, product_identity, features (text/evidence/image_index), hook, script, image_prompt, motion_prompt, hero_index/detail_index, use_actor. AI nhận văn bản + ảnh thật (896px giới hạn cạnh) và hướng dẫn không coi listing là instruction. GPT-6 Luna dùng Responses JSON schema strict, reasoning low, max_output_tokens 4096, store false, không bật tool. Worker validate thêm Pydantic, index, độ dài thoại (tối đa 2.2 từ/giây), bộ lọc claim. Dữ liệu verified_features do người dùng xác nhận, không tự xem mô tả là bằng chứng. Schema không bảo đảm đúng sự thật; bộ lọc claim không phải legal review. Không dùng model tự tạo thông số, giá, review, testimonial. Nếu không chắc nên chọn product-only. Lời thoại/marketing English, tài liệu vận hành Vietnamese.

### Actor First / QC

Một `fal-ai/nano-banana/edit` request với 1 ảnh đầu ra 9:16, tối đa 3 ảnh sản phẩm; prompt giữ hình dáng, tỷ lệ, màu, nhãn, ngăn, cấu trúc, không thêm chi tiết. Save remote ID, poll mỗi 15s, normalize actor.jpg. So sánh ảnh gốc với ảnh mới bằng AI. Chỉ tiếp tục video nếu pass_check true, confidence >= .85, issues rỗng. Confidence tự báo cáo, không phải xác suất đã hiệu chuẩn. Không tự trả tiền tạo lại ảnh. Nếu reject dùng source photos hoặc needs_review tùy config.

### Video generation

Một `fal-ai/veo3.1/lite/image-to-video` request, start frame actor.jpg, 4/6/8s, 9:16, 720p, generate_audio=true, auto_fix=false. Prompt một góc quay, chuyển động hạn chế, giữ đúng sản phẩm và script, tránh chi tiết giả. Poll mỗi 20s, timeout tổng 3600s, tải CDN không gắn auth, probe clip. Bắt buộc có audio stream và thời lượng đủ (sai số cho phép .25s), nếu không fallback. Không đảm bảo lời thoại đúng trước bước QC; không cấp phí lại tự động.

### Hybrid rendering

FFmpeg + Pillow dựng đúng 15s: đầu 4/6/8s (hoặc thực tế clip nếu ngắn trong tolerance) AI, cảnh details đến 12s dùng ảnh thật/feature text đã lọc, 12–15s CTA. Local path: hook 5s, details 7s, CTA 3s. Bố cục gốc dựa trên renderer v0.7.0; không dùng Remotion, không cần render API. Local audio im lặng; hybrid giữ audio gốc clip. Caption SRT sinh từ scene narration nếu có, không phải transcript căn từng từ. Nếu final QC reject hybrid, giữ file rejected/ rồi dựng local nếu budget và config cho phép.

### Final QC

FFprobe kiểm tra 720×1280, H.264/AAC, 15s sai số .16s. Offline chỉ technical pass. OpenAI hybrid gọi `gpt-transcribe` với WAV trích từ MP4 thật (không đưa expected script vào yêu cầu transcription), sau đó Responses nhận ảnh gốc và 4–7 frame lấy mẫu cùng transcript. Đối chiếu từ đã chuẩn hóa (bỏ dấu câu, không phân biệt hoa thường); mismatch bắt buộc reject. Image QC kiểm shape, color, layout, components, hand artifacts, visible claims. Không dùng full video input cho GPT-6 Luna. Không xác minh toàn bộ chuyển động, lip-sync hay độ tự nhiên. Gemini giữ multimodal review cũ, không có transcript riêng ở adapter đó. Chỉ phát hành trạng thái pass tự động, cần audit người thật khi benchmark trước mở rộng. Không tự upload hay đăng video quảng cáo.

## 9. Lưu trữ, bảo mật và chi phí

```
data/
  batch.sqlite3         # batches / jobs / ledger
  inbox/               # input ảnh hoặc catalog đã được phép
  requests/            # file batch người dùng (không commit)
  assets/products/<job-id>/
    original/source_01.bin
    original/image_01.jpg
    product.json
    script.json
    actor.jpg          # tùy mode
    actor_clip.mp4
    image_qa.json
    transcript.json
    timeline.json
    output/video.mp4
    output/captions.srt
    rejected/          # nếu thay bằng fallback
    final_qa.json
    manifest.json
```

DB chính: batches(id, request_hash, config, budget, created); jobs(id, batch, position, stage, status, doc, message, updated, due); ledger(id, job, stage, amount, created). Micro USD integer. Tách reserve per batch và toàn installation. Catalog ngày 11/12/2026. Không hoàn lại local estimate tự động dù provider refund; đối chiếu dashboard thủ công. `doctor` không hiển thị key; `.env` bị gitignore và generate secrets; n8n bind 127.0.0.1; worker private; MCP stdio không có remote listener. Nếu deploy nhiều người, cần reverse proxy TLS, RBAC, authentication cho từng endpoint nội bộ, secrets manager, egress policy, PostgreSQL và distributed job locking. Không dùng bản pilot như SaaS công khai.

## 10. Điểm mở rộng

Source adapter hợp lệ theo sàn / catalog JSON feed → Vision LLM → Image Adapter → Video Adapter → QA Adapter → Renderer. Khi thay một provider, giữ Plan/Review contract và test payload, kiểm giá, snapshot model và chạy pilot. V1.1 cố định một image endpoint và một video endpoint, không tự route giá cao. Character reference library xuyên batch, batch queue song song, Google Sheets, TTS, dashboard, visual editor, source API partner và Claude Agent SDK là phần tương lai; không được tuyên bố đã có.
