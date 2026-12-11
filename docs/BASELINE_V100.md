# AI Product Video Studio — n8n Edition V1.0 (Pilot)

Hệ thống tự động xử lý danh sách URL sản phẩm hoặc JSON, dùng n8n điều phối và một worker Python để thu thập, gọi AI, kiểm soát ngân sách, lưu trạng thái và render MP4. Không cần sử dụng Google Flow UI, không có timeline editor, không cần API video khi chạy thử offline.

## 1. Kiến trúc và phạm vi

- n8n Community tự host: webhook nhận batch, webhook xem kết quả, Schedule Trigger mỗi 15 giây, Switch điều phối 9 bước.
- Worker FastAPI: một process, SQLite lưu trạng thái và các khoản dự toán trước khi gọi API; không tự gửi lại yêu cầu trả phí bị gián đoạn.
- Thu thập: tái sử dụng module nguồn v0.5.1, nhận dạng ASIN Amazon US, Item ID Walmart US, Listing ID Etsy; kiểm tra robots.txt, chống SSRF, kiểm tra chuyển hướng/canonical và mã sản phẩm, tải tối đa 3 ảnh khác nhau. Không vượt CAPTCHA hoặc đăng nhập. Chỉ nhập nguồn có bằng chứng đúng mã và quyền sử dụng nội dung. Nếu trang từ chối hoặc ảnh bị chặn, job thất bại riêng; các job khác tiếp tục.
- Gemini 3.1 Flash-Lite: phân tích đa ảnh, đề xuất một concept, lời thoại, prompt ảnh người mẫu và prompt chuyển động; output JSON được kiểm tra cấu trúc. AI QC ảnh trước khi tốn phí video và AI QC video thành phẩm.
- fal.ai: `fal-ai/nano-banana/edit` (1 ảnh), `fal-ai/veo3.1/lite/image-to-video` (1 clip 4/6/8s, 720p 9:16, audio). Không đổi model hoặc tự tạo lại.
- Pillow/FFmpeg: tái sử dụng bộ render v0.7.0; tự ghép clip với ảnh nguồn và tiêu đề/CTA; xuất MP4 15s, 720×1280, 24 FPS, H.264/AAC. SRT chứa lời thoại dự kiến theo phân cảnh (không phải transcript xác thực word-by-word). Video local hiện không có lời đọc; Hybrid dùng audio gốc của clip, đoạn local có audio im lặng. Không tự thêm nhạc chưa được cấp quyền.
- Kết quả lưu trên máy. Không tự đăng quảng cáo.

## 2. Cài đặt trên Ubuntu / Windows

Cần Docker Engine + Docker Compose v2 (Ubuntu) hoặc Docker Desktop + Compose (Windows), Python 3 để chạy script gửi batch. Máy gợi ý 4 CPU threads, 8 GB RAM, 10 GB disk trống. Không cần GPU cho render cục bộ. Docker sẽ tải n8n và build worker; cần internet để tải dependency. Dùng localhost, không đưa port ra Internet.

Giải nén ZIP, mở Terminal trong thư mục `n8n-product-video-v1.0`:

```bash
python3 setup_env.py
docker compose up -d --build
docker compose ps
```

Trên Windows thay `python3` bằng `py` hoặc `python`. Script tạo `.env` và hai secret ngẫu nhiên. Không chia sẻ file này. Không chạy lại nếu đã có `.env`. Chỉ n8n được publish port 127.0.0.1:5678; worker không publish port host. `N8N_SECURE_COOKIE=false` chỉ vì HTTP localhost; không sử dụng cấu hình này cho server public. Không nhập workflow không tin cậy vào cùng instance.

1. Mở http://localhost:5678 và thiết lập tài khoản owner cục bộ của n8n.
2. Tạo workflow, menu `...` → Import from File; chọn `workflows/product-video-batch.json`.
3. Kiểm tra các node HTTP Request trỏ đến `http://worker:8000` (đây là DNS Docker, không phải địa chỉ Chrome).
4. Save và Publish/Activate workflow (tùy phiên bản n8n). Production webhook chỉ hoạt động khi workflow đã publish/active. Schedule Trigger sẽ tự lấy và xử lý các job; không cần bấm từng node. Manual Trigger chỉ để thử một bước điều phối.
5. n8n mặc định dùng tag `latest` vì chưa kiểm chứng được một bản runtime cụ thể trong môi trường build. Sau khi test import thành công, ghi lại phiên bản và pin `N8N_IMAGE` trong `.env` trước khi đưa vào sản xuất. Nếu n8n báo node schema không tương thích, chưa gọi API; kiểm tra phiên bản/node và sửa workflow trước.

## 3. Test A — Offline, không có API Key

Mặc định `ENABLE_LLM=false`, `ENABLE_PAID_MEDIA=false`. ZIP đã có ba ảnh ví do người dùng cung cấp trong `data/inbox/wallet/` và `examples/wallet.json`.

```bash
python3 submit.py examples/wallet.json --wait
```

Script gửi JSON tới production webhook của n8n, nhận batch ID, đọc trạng thái mỗi 10 giây. Ctrl-C chỉ dừng theo dõi, không hủy batch. Sau khi chạy xong, tìm đường dẫn `output` trả về trong thư mục `data/`.

Kết quả mong đợi: `demo_complete`, `reserved_estimate_usd = 0`, MP4 15s. Đây là test dữ liệu và render thực sự, không phải AI phân tích, không có người mẫu AI hoặc lời thoại. Chạy lại cùng batch ID và cùng JSON sẽ trả batch cũ, không tạo thêm job. Dùng `--batch-id wallet-offline-002` để tạo lượt kiểm thử mới có chủ đích.

Xem lại kết quả:

```bash
python3 submit.py --status wallet-offline-001
```

## 4. Test B — AI phân tích với Gemini (chưa tạo ảnh/video AI)

1. Tạo API key ở https://aistudio.google.com/api-keys. Dùng project thử nghiệm riêng. Kiểm tra model `gemini-3.1-flash-lite` và hạn mức Free tier trên tài khoản. Free tier không bảo đảm có sẵn ở mọi project; dữ liệu gửi lên free tier có thể được dùng cải thiện dịch vụ. Chỉ gửi tài liệu bạn có quyền xử lý.
2. Sửa `.env`:

```dotenv
ENABLE_LLM=true
GEMINI_API_KEY=YOUR_KEY
GEMINI_MODEL=gemini-3.1-flash-lite
ENABLE_PAID_MEDIA=false
```

3. Áp dụng cấu hình:

```bash
docker compose up -d --force-recreate worker
python3 submit.py examples/wallet.json --mode local_ai --budget 0.10 --batch-id wallet-ai-001 --wait
```

AI sẽ viết plan, render 15s từ ảnh gốc, kiểm tra thành phẩm bằng Gemini. `completed_local` khi AI QC đạt; `needs_review` khi không đạt/không đọc được dữ liệu. Worker dự phòng $0.02 cho mỗi lượt Gemini, hai lượt ở chế độ local (phân tích + QA). Đây là dự toán bảo thủ chứ không phải hóa đơn. Nếu đang dùng Free tier, có thể không bị tính phí token. Không tự động nâng cấp billing hoặc đổi model.

## 5. Test C — Hybrid tự động, ngân sách thấp

Sau khi Test A và B hoạt động, đăng ký fal.ai, kiểm tra bảng giá endpoint và mức nạp tối thiểu thực tế trong dashboard. Tạo API key tại https://fal.ai/dashboard/keys. Không cần thuê bao Google AI Plus, Pro hay Flow.

Trong `.env` giữ Gemini cấu hình như Test B, bổ sung:

```dotenv
ENABLE_PAID_MEDIA=true
FAL_KEY=YOUR_FAL_KEY
TOTAL_ESTIMATE_CAP_USD=10
MAX_BATCH_PRODUCTS=10
```

```bash
docker compose up -d --force-recreate worker
python3 submit.py examples/wallet.json --mode hybrid --seconds 4 --budget 0.40 --batch-id wallet-hybrid-001 --wait
```

Đây là yêu cầu **tạo media trả phí thực tế**. Người chạy đặt ngân sách toàn lô và xác nhận quyền sử dụng một lần; không cần duyệt từng ảnh/video. Tối đa 1 ảnh AI và 1 clip AI mỗi sản phẩm. Nếu AI đánh giá ảnh chưa đúng thì không tạo video AI, chuyển sang local nếu `fallback_local=true`; nếu video thành phẩm không đạt, có thể render local từ ảnh thật và đánh giá lại trong phần ngân sách còn lại. Không tự tạo lại clip. Lỗi mạng lúc submit, kết quả chưa xác định, model từ chối, hết quota/budget => trạng thái lỗi hoặc cần kiểm tra, các job khác tiếp tục. Dùng 8 giây sau khi test 4 giây thành công:

```bash
python3 submit.py examples/wallet.json --mode hybrid --seconds 8 --budget 0.60 --batch-id wallet-hybrid-002 --wait
```

Không đổi model sang giá khác nếu chưa sửa catalog, dự toán và kiểm thử payload. `TOTAL_ESTIMATE_CAP_USD` là trần dự toán cộng dồn suốt đời database của bản cài (không phải cap hàng tháng). Không xóa database để né cap; kiểm tra billing trước khi tăng trần. Không chạy nhiều worker process chia sẻ DB trong V1.0.

## 6. Đầu vào theo lô (không cần chỉnh workflow)

### Danh sách URL

Tạo `products.txt` gồm URL sản phẩm thực tế, một URL mỗi dòng. Chỉ hỗ trợ URL chuẩn có ASIN / Item ID / Listing ID; không dùng trang kết quả tìm kiếm, redirect rút gọn hoặc URL không rõ biến thể. Không thêm link không có quyền sử dụng ảnh/mô tả để làm quảng cáo.

```bash
python3 submit.py products.txt --rights-confirmed --mode offline --batch-id sources-check-001 --wait
```

Test nguồn trước khi tiêu tiền AI. Sau đó dùng mode `hybrid`, budget và batch ID khác có chủ đích.

### JSON

JSON có thể là mảng sản phẩm, mảng URL, hoặc object bao ngoài có cấu hình batch. Có thể trộn URL string và object sản phẩm. Ví dụ cấu trúc:

```json
{
  "batch_id": "my-batch-001",
  "mode": "hybrid",
  "budget_usd": 2.0,
  "ai_seconds": 4,
  "rights_confirmed": true,
  "fallback_local": true,
  "items": [
    {
      "product_id": "SKU-001",
      "title": "Slim Brown Bifold Wallet",
      "description": "Brown bifold wallet with ID window.",
      "verified_features": ["ID window"],
      "images": ["wallet/inside.png", "wallet/closed.png"]
    }
  ]
}
```

Ảnh JSON: URL HTTP(S) công khai được phép thu thập, hoặc path tương đối nằm trong `data/inbox`. Nếu object có đủ title + images thì dùng JSON là dữ liệu chính, URL nếu có chỉ là nguồn tham chiếu. `verified_features` tùy chọn, chỉ khai báo những đặc điểm bạn thực sự xác nhận. Không tự coi listing nguồn là bằng chứng cho claim khó xác minh. Không tự bịa giá, đánh giá, thông số hoặc trải nghiệm khách hàng.

Gửi bằng `python3 submit.py products.json --wait`. Có thể gửi từ hệ thống khác qua POST `http://127.0.0.1:5678/webhook/video-batch` với header `X-Studio-Token` từ `.env`, body như trên. GET `/webhook/video-batch/{batch_id}` đọc trạng thái. Dùng batch ID ổn định để chống gửi trùng; không retry POST bằng ID mới khi chưa rõ kết quả. Trùng mã trong cùng batch sẽ được bỏ qua. Chưa có cache chống tạo lại cùng sản phẩm ở các batch khác; mỗi batch ID mới được coi là một yêu cầu sản xuất mới.

## 7. Trạng thái và dữ liệu

- `queued`, `running`: đang chờ hoặc xử lý.
- `demo_complete`: video test local được xuất; chưa AI QC.
- `completed`: Hybrid đã qua QC tự động; vẫn nên kiểm tra mẫu trước khi đăng.
- `completed_local`: video ảnh gốc đã qua QC tự động (có thể là fallback; xem `fallback_reason`).
- `needs_review`: kết quả cần kiểm tra hoặc lỗi API chưa rõ. Không tự resubmit.
- `failed`: lỗi thu thập dữ liệu.
- `budget_blocked`: không đủ phần ngân sách dự toán.

```text
data/
  inbox/
  batch.sqlite3
  assets/products/<job_id>/
    original/             # ảnh gốc lưu nguyên bytes (.bin) + bản JPG chuẩn hóa
    product.json          # dữ liệu và provenance
    script.json           # kịch bản JSON
    actor.jpg             # nếu đã tạo
    actor_clip.mp4        # nếu đã tạo
    image_qa.json
    timeline.json
    final_qa.json
    output/video.mp4
    output/captions.srt
    rejected/             # candidate trước đó nếu đã fallback
    manifest.json         # trạng thái, lịch sử, API ID, usage, dự toán
```

Không gọi `candidate_output` là video đã duyệt. Giữ nguyên database để duy trì chống gửi trùng và ledger. Lưu `data` và volume n8n khi backup. Không chạy `docker compose down -v` nếu muốn giữ lịch sử n8n.

## 8. Chi phí và chiến lược

Giá tham khảo 27/11/2026 (USD):

- Gemini 3.1 Flash-Lite: miễn phí nếu đủ quota free; paid $0.25/M input (text/image/video) và $1.50/M output. Free tier có thể dùng dữ liệu cải thiện dịch vụ.
- Nano Banana Edit: $0.039/ảnh.
- Veo 3.1 Lite 720p có audio: $0.05/giây.
- Hybrid 15s với clip 4s: $0.239 phí media; clip 8s: $0.439 phí media.
- Dự toán ledger thêm $0.02/lượt Gemini (3 lượt cho đường thành công Hybrid). Tương ứng trần dự toán cho một lượt hoàn chỉnh: $0.299 hoặc $0.499; nếu fallback sau QA có thể thêm $0.02 cho QA local. Đây không phải hard cap phía provider, giá có thể thay đổi. Kiểm tra bảng giá và dùng billing controls của provider. Chi phí dữ liệu trả phí, thuế, lưu trữ, điện, retry không bao gồm.

Thử 5 sản phẩm JSON qua chế độ offline rồi local_ai. Tiếp theo dùng 5 clip 4 giây, media khoảng $1.195, dự trù $1.50–2 cho ledger; 5 clip 8 giây, media khoảng $2.195, dự trù $2.50–3. Nạp tối thiểu theo quy định provider; không cần dùng hết số dư. Chỉ tăng lên 20–100 sản phẩm sau khi đo tỷ lệ source thành công, fidelity ảnh và clip, chi phí trên video đạt chuẩn, số lỗi audio, tốc độ xử lý. Giữ concurrency 1 ở pilot.

Nguồn chính thức:
- https://ai.google.dev/gemini-api/docs/pricing
- https://fal.ai/models/fal-ai/nano-banana/edit/api
- https://fal.ai/models/fal-ai/veo3.1/lite/image-to-video/api
- https://docs.n8n.io/hosting/installation/docker/
- https://affiliate-program.amazon.com/creatorsapi/docs/en-us/introduction
- https://walmart.io/
- https://developer.etsy.com/documentation/

## 9. Kiểm thử / giới hạn

Đã kiểm thử 20 trường hợp offline qua FastAPI TestClient, sử dụng FFmpeg thật. Test hybrid dùng kết quả provider mô phỏng, không phải API trả phí thật; QA mô phỏng không phải chứng nhận nội dung. Tạo thật MP4 local từ ba ảnh ví, 15.000s, 720×1280, H.264/AAC. Đã xác minh JSON workflow có 19 node, route đủ 9 stage và các cạnh tồn tại. Môi trường build không có Docker/n8n runtime, chưa import/publish hoặc chạy scheduler thật; chưa xác minh trực tiếp trên Ubuntu/Windows người dùng; chưa gọi Gemini/fal thật hoặc lấy URL marketplace thật. Kiểm thử nguồn bằng fixture HTML và lỗi mô phỏng. AI QC không bảo đảm tuyệt đối tính chính xác, an toàn, quyền sở hữu hoặc compliance. Link marketplace có thể bị chặn; không có API chính thức marketplace hoặc provider dữ liệu trả phí được tích hợp ở V1.0. Mở rộng nguồn phải có quyền truy cập và quyền sử dụng media. Không tự đăng video.

Test source trực tiếp (cài ffmpeg, font DejaVu, Python dependencies và pytest):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r worker/requirements.txt pytest
pytest -q tests/test_worker.py
```

Đọc `PLAN.md` để biết các mốc mở rộng. V1.0 là baseline mới cho hệ thống n8n, không phải bản vá giao diện v0.7.0; database cũ không bị thay đổi.
