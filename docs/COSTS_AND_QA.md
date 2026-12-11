# 03 — Chi phí, kiểm định và kế hoạch tối ưu

## A. Catalog và đơn giá tham khảo ngày 11/12/2026

- OpenAI GPT-6 Luna (`gpt-6-luna`), $0.10/triệu token input và $0.50/triệu token output, hỗ trợ image input và Structured Outputs. Token ảnh có thể thay đổi; không coi đây là giá cố định mỗi sản phẩm.
- GPT-Transcribe (`gpt-transcribe`), $0.0045/phút; video 15s khoảng $0.001125 theo thời lượng, reserve $0.002. API riêng, không dùng audio stream input của model vision.
- fal.ai Nano Banana Edit `fal-ai/nano-banana/edit`: giá tham khảo $0.0398/ảnh, reserve làm tròn $0.040. Một ảnh/lượt.
- fal.ai Veo 3.1 Lite I2V `fal-ai/veo3.1/lite/image-to-video`: 720p có audio $0.05/s. 4s $0.20; 6s $0.30; 8s $0.40. Chọn đúng endpoint, không nhầm standard. Không dùng upscale tự động.
- n8n Community self-hosted cho use case nội bộ: không phí Cloud thuê bao. Python/Pillow/FFmpeg local: không phí gọi API (máy, điện, storage vẫn có chi phí). Claude Code sử dụng theo gói/phiên làm việc; không nằm trong vòng lặp từng sản phẩm. ChatGPT subscription credits nếu thực sự được cấp có thể thanh toán OpenAI; không dùng credits Google Flow cho fal.

Nguồn chính thức:
- https://developers.openai.com/api/docs/models/gpt-6-luna
- https://developers.openai.com/api/docs/models/gpt-transcribe
- https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses
- https://developers.openai.com/api/reference/resources/responses/methods/create
- https://fal.ai/pricing
- https://fal.ai/models/fal-ai/nano-banana/edit/api
- https://fal.ai/models/fal-ai/veo3.1/lite/image-to-video
- https://code.claude.com/docs/en/how-claude-code-works
- https://code.claude.com/docs/en/mcp
- https://code.claude.com/docs/en/sub-agents
- https://support.n8n.io/article/migrating-from-cloud-to-self-hosted
- https://docs.n8n.io/

Kiểm lại model availability, giá tài khoản, thuế và chính sách provider trước bật API. Giá không được fetch live bởi worker. Không khẳng định credit gói thuê bao còn đủ nếu chưa kiểm tra dashboard.

## B. Budget guard: phân biệt media và reserve

Mỗi call LLM giữ chỗ $0.02: analysis, image_qa, final_qa (và final_qa_local nếu cần fallback). Dùng mức bảo thủ thay vì giả định token thực tế. `worker/pricing.py` là catalog chung cho ledger và quote. Ledger ghi reserve trước call; không tự refund, không quy đổi thành actual invoice. Tổng cap installation mặc định $10 và mỗi batch có budget riêng; cả hai được kiểm dưới transaction. Model snapshot cố định theo batch, không tự đổi. Sử dụng `python supervisor.py quote --count 5 --seconds 8 --fallback` để xem dự toán có thêm QA fallback. Chi phí thực tế thấp hơn hoặc cao hơn tùy giá/quota/usage; không có hard cap billing provider. Cần đặt cap bên nhà cung cấp nếu hỗ trợ và audit invoice. Nếu lô gồm lỗi source hoặc dùng local thay thế, dự toán dùng thực tế các stage đã chạy, không giả định tất cả media được tạo.

| Mode | Media/sản phẩm | Reserve bình thường mỗi sản phẩm | Reserve gồm QA fallback |
|---|---:|---:|---:|
| offline | $0 | $0 | $0 |
| local_ai (OpenAI) | $0 | $0.040 | $0.040 |
| Hybrid 4s | $0.240 | $0.302 | $0.322 |
| Hybrid 6s | $0.340 | $0.402 | $0.422 |
| Hybrid 8s | $0.440 | $0.502 | $0.522 |

Ba lần LLM + 1 transcript = reserve $0.062. Fallback chỉ thêm tối đa một final QA local $0.02; nếu reject actor, không trả tiền clip. Reserve Gemini khác $0.002 do không phiên âm riêng. Dòng $0.24/0.44 là media, không phải toàn pipeline. Local có thể không có lời thoại. Không tính dữ liệu trả phí, file storage, điện, thuế, thuê bao hay lượt rerun chủ đích.

| Lô | Hybrid 4s media | 4s reserve (fallback) | Hybrid 8s media | 8s reserve (fallback) |
|---:|---:|---:|---:|---:|
| 1 | $0.24 | $0.322 | $0.44 | $0.522 |
| 5 | $1.20 | $1.61 | $2.20 | $2.61 |
| 10 | $2.40 | $3.22 | $4.40 | $5.22 |
| 100 | $24 | $32.20 | $44 | $52.20 |
| 1000 | $240 | $322 | $440 | $522 |

100/1000 sản phẩm là phép chiếu ngân sách, chưa chạy được trong giới hạn pilot một batch 10; không nâng cap hoặc parallel trước khi test. Cost per accepted hybrid = tổng chi phí tất cả attempts / số video hybrid được chấp nhận. Ví dụ 80% pass, $0.44 media/lượt → $0.55/accepted nếu những lượt thất bại cũng trả đủ media; local fallback không được tính vào hybrid pass. Lượt tạo lại phải là quyết định chủ đích. Không tối ưu bằng cách giảm QA đến mức chấp nhận sản phẩm sai.

## C. Chiến lược pilot tối thiểu

1. Test A: 1 ví mẫu local từ file, 5 record JSON có ảnh đủ góc, 0 USD; test cả input lỗi, idempotency, n8n schedule, reboot khi rảnh. Sau đó test source URL (không AI) 1–2 link mỗi sàn, có quyền dùng, ghi rõ blocked/mismatch; dùng JSON nếu fail.
2. Test B: 1 sản phẩm local_ai, OpenAI budget $0.10. Đánh giá Plan, sản phẩm, caption, QC. 5 sản phẩm nếu ổn, reserve $0.20, không fal.ai.
3. Test C: 1 hybrid 4s, budget $0.40. Actor image đủ fidelity trước Veo. Nếu pass, 5 sản phẩm đại diện category, media dự kiến $1.20, reserve $1.61, batch budget khoảng $2. Chưa auto retry.
4. Test D: 5 sản phẩm hybrid 8s (đánh giá chất lượng, tốc độ và thoại), media $2.20, reserve $2.61, batch budget khoảng $3. Tổng pilot media dự kiến $3.4 cho hai batch 5; một lượt riêng 4s $0.24 và text reserve có thể đưa tổng dự toán lên khoảng $5–6. Đặt cap nhỏ và kiểm billing. Mức nạp tối thiểu tùy provider, không đồng nghĩa chi phí thực tế.
5. Sau pilot, so sánh pass rate, chất lượng ảnh, độ chính xác, cost per accepted. Chỉ nâng ngân sách khi kết quả thực tế được chấp nhận. 4s tiết kiệm nhưng ít thời gian thoại; 8s có thể hiệu quả hơn nếu giảm tỷ lệ lỗi hoặc tăng conversion. Không kết luận nếu chưa benchmark.

## D. Quality rubric

| Hạng mục | Điểm tối đa | Cách kiểm |
|---|---:|---|
| Product fidelity | 40 | Đúng hình dáng, bố cục, màu, nhãn, số lượng, vật thể, kích thước tương đối |
| Video motion & hands | 15 | Tự nhiên, không morph, không sai ngón, không thừa chi tiết |
| Script/claims | 15 | Không bịa chứng nhận, giá, công dụng, testimonial; khớp source |
| Speech/audio | 15 | Nghe hiểu, khớp lời, không méo, phát âm và khẩu hình hợp lý |
| Marketing pace | 10 | Hook rõ, sản phẩm đủ lớn, CTA phù hợp |
| Technical | 5 | Đúng ratio, duration, codecs, file phát được |

**Critical reject:** sai sản phẩm/biến thể, claims chưa xác minh, clip corrupt, không có audio khi yêu cầu, lời thoại sai material, actor biến dạng. Đánh giá con người cho pilot: điểm >=80/100 và không critical reject; auto pass không thay được người duyệt. Tự động: review.pass_check=true, confidence>=0.85, issues=[]; transcript exact normalized words cho hybrid OpenAI; technical check. Đây là heuristic nghiêm ngặt; có thể false reject hoặc false accept. Tập kiểm thử thực tế gồm ví, kitchen, phụ kiện ô tô, pet, đồ gia dụng; không dùng claim y tế/an toàn chưa được xác nhận. Đánh giá source identity riêng. Không đưa video needs_review vào quảng cáo.

## E. KPI trước mở rộng (mục tiêu, không phải kết quả đã đo)

- 20–30 sản phẩm hợp lệ đa category, human audit từng sản phẩm; tỷ lệ fidelity đúng critical details >=95%.
- Hybrid pass first attempt >=80%; báo cáo tách hybrid/local fallback/failed; không coi offline demo là AI pass.
- Duplicate paid requests do retry = 0 trong fault tests; reconcile actual provider request IDs/invoices.
- 100% job có status/manifest/output hoặc lý do lỗi, không mất dữ liệu sau restart được kiểm thử.
- Chi phí media 4s <=~$0.24 và 8s <=~$0.44 theo catalog, cost per accepted theo invoice. P95 latency và RAM/disk phải đo từ máy thực.
- Không thao tác thủ công mỗi sản phẩm hợp lệ sau một lần cấp quyền batch; human audit pilot là ngoại lệ kiểm định trước khi tăng quy mô.
