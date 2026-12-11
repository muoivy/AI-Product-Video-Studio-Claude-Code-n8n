# AI pilot — chỉ sử dụng khi chủ dự án quyết định mở rộng

**V1.1.0 — Foundation Architecture.** Tài liệu chuẩn bị cho giai đoạn sau. Không thực hiện các lệnh live trong thời gian đóng băng Foundation. Tất cả API mặc định tắt; không cần mua tài khoản để hoàn thành nghiệm thu offline. Các model, endpoint và giá là cấu hình được giữ lại từ baseline ngày 11/12/2026, chưa xác nhận live; phải kiểm tra tài liệu/giá/quyền truy cập trước khi bật.

## 1. Kết nối Claude Code (tùy chọn, sau Test A)

Cài Claude Code từ https://code.claude.com/docs/en/overview và đăng nhập bằng tài khoản được phép. Mở terminal ngay thư mục dự án, chạy `claude`. Claude tự đọc `CLAUDE.md`; ba subagent trong `.claude/agents/` phục vụ review kỹ thuật. Không cần đăng ký Claude để n8n vận hành.

Câu lệnh thử:

> Đọc CLAUDE.md, README.md, docs/ARCHITECTURE.md và TEST_RESULTS.txt. Chạy supervisor doctor, quote 5 sản phẩm 8 giây và kiểm tra batch wallet-offline-001. Chỉ sử dụng công cụ đọc trạng thái, không thay đổi code, không gọi API AI và không chạy batch trả phí. Báo cáo các bước cần xác minh.

Claude có thể gọi `python3 submit.py` để giao batch cho n8n khi người dùng yêu cầu và xác nhận đúng phạm vi. Bản mẫu không dùng Agent SDK hay Claude tự lập vòng lặp gọi model trong sản xuất. MCP là tùy chọn đọc trạng thái, không dùng để tạo video trực tiếp.

### MCP giám sát (không bắt buộc)

```bash
python3 -m venv .venv-mcp
source .venv-mcp/bin/activate
python -m pip install -r requirements-mcp.txt
python setup_mcp.py
claude
```

Script tạo `.mcp.json` dùng đường dẫn tuyệt đối của Python venv và `mcp_server.py`. Xem lại và chấp nhận project MCP khi Claude Code hỏi. Dùng `/mcp` xem kết nối. Bốn công cụ: `studio_doctor`, `studio_list_batches`, `studio_inspect_batch`, `studio_quote`. Chúng chỉ đọc DB hoặc cấu hình hiện diện, không trả API key, không ghi DB, không submit. Nếu MCP chưa được hỗ trợ trên máy, CLI `supervisor.py` là đường dự phòng đã được kiểm thử. Windows dùng Python venv tương ứng. Không mở MCP ra Internet.

## 2. Test B — OpenAI phân tích, render local

Tạo API key tại https://platform.openai.com/api-keys. Kiểm tra Billing/Credit grants; quyền lợi ChatGPT Business nếu có phải đã được liên kết và kích hoạt. Không mặc định gói chat bao gồm credit. Người dùng tự nhập key vào `.env` (không gửi trong chat).

```dotenv
AI_PROVIDER=openai
OPENAI_API_KEY=your_key_here
ENABLE_LLM=true
ENABLE_PAID_MEDIA=false
TOTAL_ESTIMATE_CAP_USD=5
MAX_BATCH_PRODUCTS=10
```

`gpt-6-luna` là model OpenAI pilot cố định để tránh đổi giá ngầm. Gemini vẫn là adapter kế thừa tùy chọn: `AI_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.1-flash-lite`; không tự chuyển provider. Kiểm tra model có quyền truy cập. Không chạy batch đang xử lý khi thay cấu hình.

```bash
docker compose up -d --build worker
python3 supervisor.py quote --mode local_ai --count 1
python3 submit.py examples/wallet.json --mode local_ai --budget 0.10 --batch-id wallet-openai-001 --rights-confirmed --authorize-ai --wait
```

Lệnh trên cho phép AI phân tích thật, có thể tính phí. Dự toán giữ chỗ $0.04 cho analysis + final QA (2 × $0.02), không gọi fal.ai. `completed_local` chỉ là pass tự động từ AI, chưa duyệt con người.

## 3. Test C — Hybrid Economy, ngân sách nhỏ

Tạo fal.ai API key và số dư tại https://fal.ai/dashboard/keys và https://fal.ai/dashboard/billing. Xác nhận bảng giá model, không cần Google AI Plus hoặc tài khoản Google Flow. Thêm `.env`:

```dotenv
ENABLE_PAID_MEDIA=true
FAL_KEY=your_key_here
```

```bash
docker compose up -d --build worker
python3 supervisor.py quote --mode hybrid --seconds 4 --count 1 --fallback
```

Chỉ sau khi xác nhận quyền sử dụng ảnh, ngân sách và API:

```bash
python3 submit.py examples/wallet.json --mode hybrid --seconds 4 --budget 0.40 --batch-id wallet-hybrid-001 --rights-confirmed --authorize-ai --wait
```

Dự toán media $0.24 (Nano Banana edit $0.04 + Veo 4s $0.20). Toàn luồng OpenAI + phiên âm reserve $0.302; thêm tối đa $0.02 nếu chạy QA local fallback. Ngân sách là giới hạn **dự toán**, không đảm bảo hóa đơn provider. Không tự retry paid. Nếu ảnh không đạt, hệ thống bỏ Veo và render local (nếu `fallback_local=true`). Nếu muốn test chất lượng UGC 8 giây, quote lại và dùng batch mới chủ đích với `--seconds 8 --budget 0.60`. Có thể sản xuất local ngay mà không nạp fal.ai.


## 4. Lưu ý khi chuyển từ Foundation sang pilot

- Dùng `docs/INSTALLATION.md` để kiểm tra hạ tầng và status route trước.
- Các script install/start Foundation cố ý từ chối cấu hình bật AI; khi triển khai pilot có phê duyệt, dùng lệnh Docker Compose được mô tả ở trên.
- Không mở cổng worker, không dùng cookie phiên Google Flow hay tự động gửi lại tác vụ tính phí.
- Test B/C là kế hoạch, không phải kết quả nghiệm thu thật.
