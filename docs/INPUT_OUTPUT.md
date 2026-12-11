# Hợp đồng đầu vào và đầu ra

**V1.1.0 — Foundation Architecture**

## 1. Input danh sách thật

### URL
File TXT mỗi dòng một URL sản phẩm hợp lệ. `examples/urls.txt` chứa hướng dẫn; thay bằng link có quyền dùng. Ví dụ chạy không AI:

```bash
python3 submit.py examples/urls.txt --mode offline --batch-id source-test-001 --rights-confirmed --wait
```

Quét HTML công khai tuân thủ robots; có thể bị chặn. Không vượt CAPTCHA/đăng nhập. Nếu URL thất bại, job `failed`, các sản phẩm còn lại tiếp tục. Sử dụng JSON được cấp quyền từ supplier/catalog khi nguồn không cho đọc. Offline nghĩa là không gọi AI, vẫn có thể truy cập mạng nếu input là URL hoặc ảnh remote.

### JSON
File ảnh đặt dưới `data/inbox/` (hoặc URL ảnh công khai có quyền sử dụng). Mỗi sản phẩm tối đa 12 refs đầu vào, worker lấy tối đa 3 ảnh hợp lệ không trùng hash, không trộn biến thể. Thông tin người dùng có cả title+images là nguồn ưu tiên, URL nếu có dùng làm provenance.

```json
{
  "batch_id": "pilot-001",
  "mode": "offline",
  "budget_usd": 0,
  "rights_confirmed": true,
  "ai_seconds": 8,
  "fallback_local": true,
  "items": [
    {
      "product_id": "SKU-001",
      "title": "Slim Brown Bifold Wallet",
      "description": "Brown wallet with visible ID window and metal clip.",
      "images": ["wallet/closed.png", "wallet/inside.png", "wallet/outside.png"],
      "verified_features": ["ID window", "Metal money clip"]
    }
  ]
}
```

Đầu vào cũng nhận array các URL hoặc object sản phẩm. CLI live yêu cầu cờ mode, budget, batch-id, rights-confirmed, authorize-ai rõ ràng. Với tích hợp riêng, POST JSON tới webhook local `/webhook/video-batch`, header `X-Studio-Token` từ `.env`. GET `/webhook/video-batch-status?id=<batch_id>` xem trạng thái (workflow Foundation mới). Nếu đang dùng workflow V1.1.0 cũ, cấu hình URL Production của node 04 theo `docs/INSTALLATION.md`. Không công khai webhook ra Internet. Backend xác minh token, mode, quyền, key config, budget, job ID. Không yêu cầu n8n API key.


## 2. Output và trạng thái

File kết quả nằm ở `data/assets/products/<job_id>/output/video.mp4`. Các file đi kèm tùy mode: `original/`, `product.json`, `script.json`, `actor.jpg`, `actor_clip.mp4`, `image_qa.json`, `transcript.json`, `timeline.json`, `output/captions.srt`, `final_qa.json`, `manifest.json`, `rejected/`. Một số stage bỏ qua ở chế độ offline. Xem `docs/ARCHITECTURE.md` để biết schema và state machine.

| Trạng thái cuối | Ý nghĩa |
|---|---|
| demo_complete | Kiểm tra kỹ thuật offline; không có AI QA |
| completed | Hybrid đạt QC tự động, vẫn cần audit pilot |
| completed_local | Dựng local có AI phân tích/QC; không coi là Hybrid |
| needs_review | Dừng kiểm tra; candidate chưa được chấp nhận |
| failed | Lỗi kết thúc job |
| budget_blocked | Không được tiếp tục vì không đủ reserve |

Cùng batch ID và cùng input trả lại batch cũ. Khác input với ID cũ trả lỗi 409. Không tự reset ID, ledger hoặc replay remote request khi trạng thái chưa rõ.
