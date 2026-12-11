# Release notes — V1.1.0 Foundation Architecture

**Ngày chốt: 11/12/2026.** Đây là gói hoàn thiện đóng gói của baseline V1.1.0, không nâng phiên bản chức năng. Bản Ubuntu đã chạy offline trước khi đóng gói. Chủ dự án yêu cầu dừng phát triển và không mua API.

## Thay đổi trong lần đóng gói

- Thêm `manage.py` và 8 launcher: cài đặt, khởi động, dừng, test offline cho Windows/Ubuntu. Tạo cấu hình local an toàn; không tự cài Docker/Python, không tự import/publish workflow, không tự bật AI.
- Tối ưu `client.py` và `setup_env.py`: format dễ đọc, chuẩn hóa HTTP loopback/status, tạo secret riêng, bảo toàn `.env` đã có. Không lưu UUID webhook của máy người dùng trong source.
- Sửa GET status webhook ở node 04/05 sang đường dẫn cố định `video-batch-status` + query `id`. POST endpoint, 19 node, scheduler và logic xử lý giữ nguyên. Nếu giữ workflow cũ, dùng `manage.py configure-status` với Production URL cũ. Không cần migrate database nghiệp vụ.
- Bổ sung `manage.py pin-n8n` để lưu digest image đang chạy sau khi nghiệm thu từng máy. Không áp đặt digest chưa xác minh; mặc định lần đầu vẫn dùng `latest`.
- Bổ sung 18 bài kiểm thử Foundation. Tổng 51 test pass trong môi trường xây dựng, gồm 33 bài trước đó. Không gọi AI trả phí.
- Chuẩn hóa tài liệu cài đặt, vận hành, source map, changelog, AI handoff, instructions dùng chung các AI (`AGENTS.md`) và Claude (`CLAUDE.md`). Tách lệnh API live sang tài liệu tương lai.
- Mặc định an toàn: hai AI flag tắt, key trống, không đưa `.env`, DB live, `.mcp.json` local, private data, cache/venv/volume vào ZIP.

## Không thay đổi

Toàn bộ `worker/` (collector, FastAPI, database schema/state machine, AI adapters, cost catalog, rendering), `docker-compose.yml`, CLI submit, supervisor, MCP server và setup, các bài test nghiệp vụ và ảnh fixture ví giữ nguyên từ source V1.1.0 ban đầu. Không thay model, endpoint AI, prompt, giới hạn chi phí, output spec, không thêm provider/tính năng mới. Giữ dữ liệu và workflow đang chạy trên máy hiện hữu; cách cập nhật tùy chọn trong INSTALLATION.

## Phần còn cần xác minh trên máy thật

Windows/Docker Desktop, luồng import/publish GET route cố định mới trên n8n, pin image thực tế, và Claude login/MCP. AI live và marketplace live vẫn chưa nghiệm thu. Backend/mock tests không đồng nghĩa đã xác nhận runtime các provider. Bộ cài là script ứng dụng, cần Docker/Python sẵn và Internet lúc build đầu. Không có trình cài đặt EXE bao gồm Docker hoặc bộ Docker image offline. Hai máy vận hành độc lập, chưa sync.

**Baseline frozen: V1.1.0 — Foundation Architecture.** Không tự thực hiện roadmap hoặc bật API.
