# Hướng dẫn cài đặt và nghiệm thu — Windows / Ubuntu

**V1.1.0 — Foundation Architecture | 11/12/2026**

Mục tiêu duy nhất lúc này: chạy được hạ tầng cục bộ và Test A từ JSON mẫu đến MP4, không gọi AI. Mọi lệnh chạy ở thư mục chứa `docker-compose.yml`. Bản ZIP dùng chung hai hệ điều hành, không chứa dữ liệu thực tế hay API key. Các script cài đặt ứng dụng yêu cầu Docker và Python đã cài; chúng không cài hệ điều hành hay tự nâng quyền administrator/root.

## 1. Điều kiện chung

- Python 3.11 trở lên cho CLI (worker dùng Python 3.12 trong Docker).
- Docker Engine đang hoạt động, Docker Compose plugin (`docker compose`, không dùng legacy `docker-compose`). Linux containers.
- Khuyến nghị cho pilot: CPU 4 core, RAM 8GB tối thiểu gợi ý / 16GB thoải mái hơn, 20GB trống / 100GB nếu giữ nhiều media. Không cần GPU. Chưa benchmark tài nguyên.
- Internet để tải Docker image và build Python dependencies lần đầu. Sau khi cài, test dùng ảnh local không cần gọi AI. Offline là không gọi AI; URL/ảnh remote vẫn cần mạng.
- Cổng TCP 5678 trên localhost phải trống hoặc thuộc đúng dự án này. Không mở port 8000 của worker ra ngoài, không expose cổng 5678 lên Internet.

## 2. Windows — máy mới

### 2.1 WSL 2 và Docker Desktop

Kiểm tra máy Windows hỗ trợ WSL 2, bật virtualization nếu cần. Mở PowerShell với quyền Administrator để cài WSL:

```powershell
wsl --install
```

Khởi động lại nếu Windows yêu cầu; sau đó kiểm tra:

```powershell
wsl --update
wsl --version
```

Tài liệu WSL: https://learn.microsoft.com/windows/wsl/install . Nếu WSL đã có, không cần cài lại Ubuntu distro. Với máy bị quản lý, cần quyền của quản trị viên.

Tải Docker Desktop từ https://docs.docker.com/desktop/setup/install/windows-install/ . Chọn WSL 2 backend và Linux containers. Khởi động Docker Desktop, chờ Engine running. Kiểm tra điều khoản Docker Desktop nếu dùng cho công ty; n8n tự host và AI chưa kết nối không có nghĩa là mọi phần mềm/thuê bao đều miễn phí trong mọi điều kiện doanh nghiệp.

Tải Python cho Windows từ https://www.python.org/downloads/windows/ ; cài Python 3.11+, chọn launcher/PATH nếu trình cài có tùy chọn. Mở lại PowerShell:

```powershell
py -3 --version
docker --version
docker compose version
docker info --format '{{.OSType}}'
```

`OSType` phải là `linux`. Nếu không có `py`, dùng `python --version` rồi thay `py -3` bằng `python` trong các lệnh. Có thể kiểm tra Docker cơ bản bằng `docker run --rm hello-world` (tải image nếu chưa có).

### 2.2 Cài dự án

Giải nén toàn bộ ZIP bằng Explorer hoặc 7-Zip. Nên dùng thư mục ngắn, nằm trên ổ local không đồng bộ OneDrive/network share, ví dụ `C:\AIStudio\claude-n8n-video-v1.1.0`. Không chạy trực tiếp file bên trong ZIP. Nếu Windows chặn file tải về, chỉ cho phép chạy sau khi đã kiểm tra nguồn gói; không vô hiệu hóa antivirus.

Nhấp đúp `install_windows.bat`. Hoặc PowerShell tại project folder:

```powershell
.\install_windows.bat
```

Script kiểm tra Docker, tạo `.env` nếu chưa có, sinh secret riêng, xác nhận cờ AI tắt, validate Compose và chạy `docker compose up -d --build`. Không mua API, không cài Claude, không xóa volume. Build lần đầu phụ thuộc đường truyền và máy. Khi hoàn tất xem `docker compose ps` và mở http://localhost:5678.

### 2.3 Import, publish, test

Thực hiện mục 4 bên dưới, rồi nhấp đúp `test_offline_windows.bat`. Có thể dùng PowerShell:

```powershell
py -3 manage.py test-offline
py -3 supervisor.py inspect wallet-offline-001
Get-ChildItem .\data\assets\products -Recurse -Filter video.mp4
```

CLI trả đúng đường dẫn MP4, mở bằng trình phát video của Windows. Không cài FFmpeg, Python libs hoặc SQLite riêng ngoài Docker để chạy pipeline bình thường. Nếu Windows chưa pass, ghi lại `docker compose ps`, lỗi CLI và log đã bỏ thông tin bí mật; không báo hệ thống đã tương thích hoàn toàn.

## 3. Ubuntu — máy mới

Nếu chưa cài Docker Engine + Compose, dùng tài liệu cài đặt chính thức phù hợp bản Ubuntu: https://docs.docker.com/engine/install/ubuntu/ . Không chạy script cài Docker lạ hoặc trộn Docker Engine cài từ nhiều nguồn. Với kho chính thức đã được cấu hình, các gói tương ứng là `docker-ce`, `docker-ce-cli`, `containerd.io`, `docker-buildx-plugin`, `docker-compose-plugin`. Nếu chưa cấu hình kho, làm theo tài liệu chính thức trước.

```bash
sudo apt update
sudo apt install -y python3 python3-venv
python3 --version
docker --version
docker compose version
docker info --format '{{.OSType}}'
```

Nếu Python nhỏ hơn 3.11, cài phiên bản phù hợp distro theo nguồn tin cậy. Nếu lỗi quyền Docker, xem https://docs.docker.com/engine/install/linux-postinstall/ ; quyền nhóm docker tương đương quyền root trên máy, chỉ cấp cho người được phép, đăng xuất/đăng nhập lại sau khi đổi nhóm. Tránh `chmod 777` socket/thư mục.

Giải nén ZIP, mở Terminal trong project folder và chạy dưới tài khoản người dùng bình thường:

```bash
bash install_ubuntu.sh
docker compose ps
```

Mở http://localhost:5678. Thực hiện mục 4, sau đó:

```bash
bash test_offline_ubuntu.sh
python3 supervisor.py inspect wallet-offline-001
```

Không cần chạy `sudo` cho script ứng dụng nếu Docker đã được cấp quyền đúng. `setup_env.py` lấy UID/GID của tài khoản Linux để worker ghi được vào `data/`; Windows dùng default 1000/1000. Nếu gặp permission error, xác minh mount và UID/GID, không xóa database.

## 4. Thiết lập n8n một lần trên mỗi máy

1. Vào http://localhost:5678. Tạo tài khoản owner của instance n8n local nếu lần đầu. Không cần đăng ký n8n Cloud trả phí hay AI key.
2. Chọn tạo workflow mới, menu **Import from File**, chọn `workflows/product-video-batch.json` trong thư mục dự án.
3. Kiểm tra 19 node. Node 01 là POST `video-batch`; node 04 là GET `video-batch-status`; node 05 đọc `id` từ query; node 07 schedule 15 giây. Đường gọi nội bộ luôn là `http://worker:8000`, không thay bằng localhost trong container n8n.
4. Save rồi Publish/Activate (tên nút tùy phiên bản n8n). Chỉ publish một workflow có cùng POST endpoint. Không chạy manual trigger để thay cho publish. Production webhook không phải Test URL (`/webhook-test/`).
5. Xem node 04 → Production URL. Bản Foundation mới dùng `http://localhost:5678/webhook/video-batch-status`. Nếu path đúng, `.env` để `STUDIO_STATUS_WEBHOOK_ID=` trống. Có thể reset về route mới bằng `python3 manage.py configure-status static` (Windows `py -3`).
6. Chạy script Test Offline. Nếu thành công, có thể khóa image đang chạy theo mục 7. Nếu không, xem mục 6.

Nếu bạn dùng n8n đã import workflow V1.1.0 trước đây, **không cần import thêm workflow mới**. Xem mục 5 để giữ DB và dùng URL cũ. Việc import JSON mới không tự cập nhật workflow đã publish trong n8n volume.

## 5. Cập nhật máy Ubuntu đang chạy V1.1.0 (hoặc giữ bản đã nghiệm thu)

Máy Ubuntu của chủ dự án đã có pipeline offline hoạt động. Không bắt buộc cài lại. Có thể giữ nguyên bản đang chạy và dùng ZIP Foundation làm source chuẩn để cài Windows, phát triển sau. Nếu muốn dùng launcher và sửa status route trên Ubuntu hiện hữu:

1. Không nhận batch mới. Dùng `python3 supervisor.py list` và `inspect` xác nhận các job đã terminal, sau đó `docker compose stop`.
2. Sao lưu riêng thư mục `data/`, `.env`, code, file workflow đã export và n8n volume. Giữ secret và backup ở nơi riêng tư. Không `docker compose down -v`, không xóa DB/ledger. Xem `docs/OPERATIONS.md` mục backup. Nên giữ nguyên đường dẫn project/Compose project name để giữ volume n8n cũ.
3. Giải nén Foundation ở thư mục tạm khác. Chép vào thư mục cũ: `client.py`, `manage.py`, `setup_env.py`, `.env.example`, 8 script install/start/stop/test, `README.md`, `AI_HANDOFF.md`, `AGENTS.md`, `CLAUDE.md`, `VERSION`, `RELEASE_NOTES.md`, `PLAN.md`, `TEST_RESULTS.txt`, thư mục `docs/` và test mới nếu muốn. Không ghi đè `.env`, `data/`, `.mcp.json` local hoặc Docker volume. Không cần build lại worker cho sửa CLI. Giữ workflow đã publish hiện có.
4. Mở lại `bash start_ubuntu.sh`, vào node 04 của workflow cũ và sao chép **toàn bộ Production URL**. Ví dụ định dạng (UUID chỉ minh họa):

```bash
python3 manage.py configure-status 'http://localhost:5678/webhook/01234567-89ab-cdef-0123-456789abcdef/video-batch/:id'
```

Windows PowerShell nếu tương tự: `py -3 manage.py configure-status 'URL_PRODUCTION_CUA_BAN'`.

Lệnh chỉ lưu `STUDIO_STATUS_WEBHOOK_ID` vào `.env`, không in token, không restart. UUID trong ví dụ không phải ID trên máy bạn; dùng chính URL node 04 trên máy đó. Cách này tránh hardcode trong `client.py` và không yêu cầu đổi workflow hiện có. Nếu chủ động chuyển hẳn workflow sang bản mới, phải tắt workflow cũ trước, import/publish một workflow mới và chạy `configure-status static`. Backup trước; không có migration DB nghiệp vụ trong bản Foundation.

5. Kiểm tra `python3 submit.py --status wallet-offline-001` và `bash test_offline_ubuntu.sh`. Batch ID cũ chỉ trả job cũ nếu input giống hệt; muốn test scheduler thực sự chạy mới dùng ID mới có chủ đích, ví dụ `python3 manage.py test-offline --batch-id wallet-foundation-002`. Không gửi lại batch AI bị lỗi.

## 6. Test A và xử lý lỗi thường gặp

Test Offline luôn dùng ảnh ví mẫu trong `data/inbox/wallet/`, JSON `examples/wallet.json`, mode `offline`, budget 0. Nó chờ kết quả tối đa 240 giây theo mặc định (thời gian mỗi HTTP request riêng). Nếu quá thời gian, không kết luận pipeline thất bại; job có thể tiếp tục trong n8n. Kiểm tra cùng ID trước khi làm gì khác.

```bash
python3 submit.py --status wallet-offline-001
python3 supervisor.py inspect wallet-offline-001
docker compose ps
docker compose logs --tail=100 worker
docker compose logs --tail=100 n8n
```

Trên Windows thay `python3` bằng `py -3`. Kỳ vọng:

| Kiểm tra | Giá trị đạt |
|---|---|
| Worker | running / healthy |
| n8n | mở được localhost:5678; workflow đã publish |
| Batch status | done=true, job `demo_complete` |
| technical_pass | true |
| reserved_estimate_usd | 0 |
| File | video.mp4 tồn tại, phát được, 15s, 720×1280 |
| AI review | not performed; bình thường ở offline |

`test-offline` kiểm tra terminal status, technical_pass và file tồn tại. Đánh giá trực quan bằng cách phát video; FFprobe do worker đã chạy trước technical_pass.

| Lỗi | Cách xử lý |
|---|---|
| docker not found / daemon unavailable | Cài hoặc mở Docker, kiểm tra WSL 2/Engine và quyền user |
| port 5678 already in use | Xác định instance hiện hữu; dừng đúng project sau backup, không kill ngẫu nhiên |
| webhook POST 404 | Workflow chưa Publish/Activate, sai route, dùng test URL hoặc n8n chưa sẵn sàng |
| webhook GET 404, POST OK | Lỗi đã gặp ở V1.1.0 cũ. Kiểm tra node 04 Production URL; cấu hình status như mục 5. Dùng supervisor đọc DB. Không submit mới |
| HTTP 401 | Secret STUDIO_TOKEN giữa .env và worker không khớp; kiểm tra môi trường, không in token lên chat |
| permission denied trên data | Xác minh mount, quyền thư mục và UID/GID. Windows chọn thư mục local, không share mạng |
| workflow không có job tiến triển | Kiểm tra publish, schedule 15s, HTTP node 08, log worker; không thêm Execute Command |
| Python không có module | CLI chỉ cần stdlib. Nếu chạy test riêng hoặc MCP, cài đúng requirements trong venv tương ứng |
| needs_review / budget_blocked | Không retry tự động hoặc sửa ledger; xem manifest và lý do. Offline không đáng lẽ gọi AI |

Nếu muốn chẩn đoán không dùng webhook: `python3 supervisor.py doctor`, `python3 supervisor.py list`. `doctor` chỉ trả cờ cấu hình, không xác minh quyền truy cập model/key.

## 7. Khóa runtime, khởi động và dừng

Sau khi Test A đạt trên từng máy, có thể pin digest n8n đang chạy:

```bash
python3 manage.py pin-n8n
```

Windows: `py -3 manage.py pin-n8n`. Lệnh ghi `N8N_IMAGE` vào `.env` khi tìm thấy digest registry n8n chính thức của container đang chạy; không tự restart. Đây là công cụ mới đã test mock, chưa chạy trên Docker thật trong môi trường xây dựng. Nếu không tìm được digest, giữ config; chạy `docker compose exec -T n8n n8n --version` và ghi lại phiên bản thực tế. Không tuyên bố đã pin image nào khi chưa thực hiện. Image lần cài mới mặc định `latest`; freeze version source khác với pin toàn bộ dependency. Không pull/upgrade giữa lô.

| Thao tác | Ubuntu | Windows |
|---|---|---|
| Mở | `bash start_ubuntu.sh` | `start_windows.bat` |
| Dừng khi idle | `bash stop_ubuntu.sh` | `stop_windows.bat` |
| Rebuild khi cần (sau backup) | `bash install_ubuntu.sh` | `install_windows.bat` |
| Kiểm tra | `python3 manage.py status` | `py -3 manage.py status` |

Stop giữ container/volume/data, không phải lệnh hủy hay refund provider. Kể cả offline, nên đợi job terminal để tránh mất kết quả đang render. Không dùng `down -v`.

## 8. Test worker riêng (tùy chọn, không thay Test A n8n)

Chỉ cho phát triển: cài FFmpeg + FFprobe và font DejaVu ở host; Ubuntu: `sudo apt install ffmpeg fonts-dejavu-core python3-venv`. Windows: cài FFmpeg vào PATH và font tương thích nếu muốn chạy renderer ngoài Docker. Không cần nếu chỉ vận hành bằng Docker.

Ubuntu:

```bash
python3 -m venv .venv-test
source .venv-test/bin/activate
python -m pip install -r requirements-test.txt
python offline_smoke.py
python -m pytest -q --disable-warnings
```

Windows PowerShell không cần thay execution policy:

```powershell
py -3 -m venv .venv-test
.\.venv-test\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv-test\Scripts\python.exe offline_smoke.py
.\.venv-test\Scripts\python.exe -m pytest -q --disable-warnings
```

`offline_smoke.py` dùng DB tạm, xuất `demo-output/`; tests provider mô phỏng. Kết quả Linux môi trường xây dựng 51/51, chưa chạy pytest/installer trên máy Windows. Nếu môi trường host khác FFmpeg/font, ưu tiên test pipeline Docker.

## 9. Sao lưu và dùng nhiều máy

Hai máy độc lập. Source giống nhau, nhưng `.env`, secrets, DB, thư viện ảnh, kết quả và n8n volume khác nhau. Không tự đồng bộ DB đang hoạt động; không copy `.mcp.json` vì path tuyệt đối của venv phụ thuộc máy. Khi chuyển máy, có thể dùng JSON và ảnh đầu vào đã được phép, hoặc kế hoạch restore hoàn chỉnh khi worker đã dừng và biết rõ trạng thái các job. Giữ encryption key cùng backup n8n, cất riêng. Chưa triển khai dịch vụ public, sync, cloud database hay multi-worker.

**Foundation hoàn thành khi Test A trên máy cần dùng đạt. Dừng tại đây; không cần đăng nhập Claude hoặc nạp API.**
