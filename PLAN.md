# Kế hoạch thực hiện — Claude Code + n8n

## V1.1.0 — Foundation Architecture (baseline đóng băng)

- Baseline n8n V1.0 giữ nguyên collector, scheduler/router, SQLite ledger, fal adapter, renderer; bổ sung OpenAI Responses và GPT-Transcribe, snapshot, CLI, Claude project/subagents, MCP read-only, docs.
- Deliverables: code ZIP, n8n JSON 19 node, Docker Compose, .env.example, wallet sample, offline smoke, tests, CLAUDE.md, architecture/ops/cost docs, report kiểm thử và MP4 mẫu.
- Ubuntu của chủ dự án: Docker/n8n đã nhận JSON và render MP4 15s, supervisor xác nhận demo_complete. Claude Code đã cài; login/MCP runtime chưa nghiệm thu.
- Gói Foundation: chuẩn hóa installer hai hệ điều hành, status webhook cố định + legacy compatibility; 51 kiểm thử đạt. Windows và route mới cần test end-to-end.
- Dừng phát triển chức năng tại đây theo yêu cầu. Không tự chạy các mục roadmap dưới đây; chỉ mở lại khi chủ dự án yêu cầu.

## V1.1.1 — Deployment verification

- Người dùng cài Docker, import, publish, test offline JSON → MP4. Ghi version/digest n8n, sửa payload compatibility nếu cần. Kiểm thử restart, backup, token, schedule, output folder. Kiểm tra Claude/MCP local, không có API media. Test nguồn 1–2 URL/sàn với dữ liệu được phép; ghi lỗi theo loại.
- Gate: workflow chạy end-to-end thật trên n8n, status terminal, 0 AI fee, dữ liệu còn nguyên, không lỗi khi lặp batch ID.

## V1.2 — Live AI pilot

- Chọn OpenAI model rẻ, one text plan + vision QA + speech transcript. Test local_ai rồi Hybrid 4s và 8s. Media qua fal.ai, không dùng Google Flow credit. Test 5–10 SKU; audit fidelity, audio, cost per accepted. Sửa prompt, scene planning và QC từ dữ liệu thật. Duy trì chỉ một ảnh + một clip mỗi sản phẩm. Chưa tự retry paid.
- Gate: actual invoice đối chiếu ledger; xác minh QA với người thật; không đổi model hoặc chạy duplicate khi lỗi.

## V1.3 — Product fidelity, source adapter, voice

- Cải thiện ảnh tham chiếu theo category, chọn góc ảnh, tách source / synthetic, kiểm tra claim mạnh hơn. Tùy chọn character profiles; giữ identity/voice consistency không bảo đảm bằng prompt. Nếu cần TTS, chọn provider theo benchmark và thêm reserve. Bổ sung source partner APIs / supplier JSON khi có quyền; không bypass sàn.
- Gate: benchmark >=20–30 SKU theo docs/COSTS_AND_QA.md; benchmark cost và chất lượng.

## V1.4 — Batch production và supervision

- Queue durable PostgreSQL/Redis, multi-worker distributed lock, rate limits, idempotency và provider request reconciliation. Migrate data với backup; dashboard minimal hoặc Google Sheets input. Claude supervisor tùy chọn chỉ xử lý exception, đọc báo cáo; nếu dùng Agent SDK tính chi phí riêng, giới hạn quyền và token, không auto approve spending.
- Gate: load test 100 SKU, restart/cancel/reconcile, test SLA latency, budget audit, rollback và license. Không dùng SQLite single-process như distributed queue.

## V2.0 — Sản xuất quy mô lớn

- Scheduler theo shop, input Google Sheets/supplier feed, reuse media được phép, versioned prompts/catalog, worker scaling, storage retention, monitoring, access control, QA sampling. Batch 500/1000 SKU chỉ sau khi đạt gate. Không tự publish quảng cáo trong prototype; nếu mở rộng cần quy tắc platform, disclosure nội dung AI và kiểm chứng claims.
