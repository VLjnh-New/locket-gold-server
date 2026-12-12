# LOCKET-GOLD-PTB-FULL — Phân tích dự án

> **Phạm vi và cách đọc:** đã khảo sát cây thư mục đến độ sâu 3; phân tích toàn bộ file Python bằng AST (imports, symbols, duplicate definitions, routes), đồng thời đọc trực tiếp các luồng xử lý then chốt; đọc toàn bộ templates và parse toàn bộ JSON/plist để xác định schema/count. `tree` không được cài đặt trong môi trường nên cấu trúc được dựng lại bằng `find`/Python. Thư mục ảnh chỉ được thống kê, không mở nội dung. Giá trị credential, token, dữ liệu cá nhân và nội dung private key không được chép vào báo cáo. Không thấy bộ test trong cấu trúc hiện tại.

## Mục lục

1. [Tổng quan dự án](#1-tổng-quan-dự-án)
2. [Cấu trúc thư mục](#2-cấu-trúc-thư-mục)
3. [Phân tích chi tiết từng file](#3-phân-tích-chi-tiết-từng-file)
4. [Sơ đồ luồng hoạt động](#4-sơ-đồ-luồng-hoạt-động)
5. [Phân tích bảo mật](#5-phân-tích-bảo-mật)
6. [Đánh giá chất lượng và nợ kỹ thuật](#6-đánh-giá-chất-lượng-và-nợ-kỹ-thuật)
7. [Roadmap cải thiện](#7-roadmap-cải-thiện)
8. [Phụ lục](#8-phụ-lục)

## 1. Tổng quan dự án

Đây là một dịch vụ Python ghép nhiều vai trò: API FastAPI/uvicorn, DNS-over-HTTPS và reverse relay cho một ứng dụng Locket, cổng quản trị/người dùng, render filter và photobooth, lưu dữ liệu JSON, cùng bot Telegram để quản lý CTV, đơn hàng, tài khoản, lượt AI và đăng nội dung video. Dự án cũng tạo/chạy HTTPS trên cổng 443 và chứa cấu hình iOS cài DNS-over-HTTPS cùng chứng chỉ CA.

| Thành phần | Công nghệ/đặc điểm quan sát được |
|---|---|
| Web/API | FastAPI, uvicorn, middleware CORS và middleware relay |
| Bot | `python-telegram-bot` chạy polling |
| Ảnh | Pillow, NumPy, OpenCV Haar cascade; xử lý video bằng các tiện ích Python/FFmpeg tùy luồng |
| Gọi mạng | `requests`, `httpx`, `urllib`; `dnspython` cho DoH/DNS |
| Dữ liệu | JSON trên đĩa; state photobooth và một số session nằm trong RAM |
| Đồng bộ ngoài | Kira AI, Gemini API, Pollinations/Flux, Cloudflare Worker và SSH/SFTP |
| Client profile | iOS managed DNS-over-HTTPS profile và root certificate; **không phải VPN** |

`run_all.py` là launcher thông thường: khởi chạy server trước, chờ cổng HTTP phản hồi tối đa 15 giây rồi khởi chạy bot. Có các chế độ chỉ chạy server/bot, restart tiến trình lỗi, và dừng tiến trình con khi nhận SIGINT/SIGTERM. Nếu server được chạy riêng, `sever.py` chạy HTTPS trên cổng 443 trong thread nền và HTTP trên `PORT` (mặc định 8080) ở tiến trình chính.

## 2. Cấu trúc thư mục

```text
.
├── run_all.py
├── sever.py
├── bot.py
├── ai_filter_engine.py
├── gemini_filter.py
├── photobooth_manager.py
├── kira_token_manager.py
├── requirements.txt
├── ai_config.json
├── remote_config.json
├── sources.json
├── current_source.txt
├── filters.json
├── gallery_frames.json
├── ctv_db.json
├── users_db.json
├── locket_sessions.json
├── kira_tokens.json
├── Locket_Gold.mobileconfig
├── certs/
│   ├── ca.crt
│   ├── ca.key
│   ├── server.crt
│   └── server.key
├── templates/
│   ├── photobooth.html
│   ├── user_captions.html
│   └── user_frames.html
├── assets/                 [845 file; chỉ thống kê nhóm]
├── static/                 [2 file; chỉ thống kê nhóm]
├── LocketCloud/
│   ├── ai-filter/2026-12-06/ [0 file hiện có]
│   └── ai-filters/           [1 file hiện có]
└── user_frames/            [0 file hiện có]
```

### 2.1. Inventory theo phần mở rộng

Các file `.py`, `.json`, `.txt`, `.html`, `.mobileconfig`, `.crt`, `.key` tìm thấy bên ngoài `assets/`, `static/`, `LocketCloud/`:

| Nhóm | File |
|---|---|
| Python | [run_all.py](./run_all.py), [sever.py](./sever.py), [bot.py](./bot.py), [ai_filter_engine.py](./ai_filter_engine.py), [gemini_filter.py](./gemini_filter.py), [photobooth_manager.py](./photobooth_manager.py), [kira_token_manager.py](./kira_token_manager.py) |
| JSON/TXT | [ai_config.json](./ai_config.json), [remote_config.json](./remote_config.json), [sources.json](./sources.json), [current_source.txt](./current_source.txt), [filters.json](./filters.json), [gallery_frames.json](./gallery_frames.json), [ctv_db.json](./ctv_db.json), [users_db.json](./users_db.json), [locket_sessions.json](./locket_sessions.json), [kira_tokens.json](./kira_tokens.json) |
| HTML | [templates/photobooth.html](./templates/photobooth.html), [templates/user_captions.html](./templates/user_captions.html), [templates/user_frames.html](./templates/user_frames.html) |
| Profile/chứng chỉ | [Locket_Gold.mobileconfig](./Locket_Gold.mobileconfig), `certs/ca.crt`, `certs/ca.key`, `certs/server.crt`, `certs/server.key` |
| Dependency | [requirements.txt](./requirements.txt) |

### 2.2. Tài nguyên ảnh (không mở ảnh)

- `assets/`: **845 file**. Các nhóm chính theo prefix: `icon_*` 347, `stk_*` 135, `frame_*` 84, `pb_*` 66, `icon_pb_style_*` 66, `khung_*` 61, `photobooth_*` 21, `user_*` 15, `asset_*` 10; còn lại là các prefix nhỏ như `idol_*`, `cute_*`, `20-11*`, `filter_*`, fonts và các tên khác.
- `static/`: **2 file** — một ảnh sản phẩm/thumbnail và một ảnh thông báo hết lượt AI.
- `LocketCloud/`: **1 file** — ảnh thông báo hết lượt AI trong `ai-filters/`; thư mục `ai-filter/2026-12-06/` hiện rỗng. Theo code, ảnh kết quả AI mới được ghi theo ngày dưới `LocketCloud/ai-filters/YYYY-MM-DD/`, còn `ai-filter/` là nhánh input/ảnh upload.
- `user_frames/`: hiện rỗng; code tạo thư mục con theo UID khi có upload khung riêng.

### 2.3. Dependencies

`requirements.txt` khai báo FastAPI/uvicorn, `cryptography`, `requests`, `httpx`, Pydantic, `dnspython`, multipart, `python-telegram-bot`, `psutil`, Pillow, NumPy, OpenCV headless, `av` và Paramiko. Pillow/NumPy/OpenCV hỗ trợ xử lý ảnh; Paramiko dùng cho đồng bộ qua SSH. Nên rà soát dependency thực sự được dùng và khóa phiên bản để có build lặp lại; hiện nhiều gói chỉ có lower-bound, không có lockfile.

## 3. Phân tích chi tiết từng file

### 3.1. [run_all.py](./run_all.py)

**Chức năng/cách hoạt động**

- Tạo process con chạy `sever.py` và/hoặc `bot.py` bằng cùng Python interpreter, cùng working directory và environment.
- Đặt `PORT`, `SERVER_API_URL`, `PYTHONIOENCODING`, `PYTHONUNBUFFERED`; `--host` truyền thêm `SERVER_HOST` và `DOH_TARGET_IP`.
- Khi chạy cả hai, server được spawn trước; launcher thử TCP loopback để chờ server rồi mới chạy bot.
- Theo dõi exit code; mặc định restart process lỗi sau 3 giây. Bot lỗi 5 lần/60 giây bị vô hiệu hóa nhưng giữ server; server lỗi 5 lần thì dừng launcher. `--no-restart` tắt restart.
- Stream stdout/stderr của child ra console; xử lý SIGINT/SIGTERM và terminate rồi kill nếu cần.

```python
procs["SERVER"] = _spawn_service("SERVER", "sever.py", child_env, stop_event)
ready = _wait_for_port("127.0.0.1", args.port, timeout_sec=15.0, stop_event=stop_event)
if run_bot and not stop_event.is_set():
    procs["BOT"] = _spawn_service("BOT", "bot.py", child_env, stop_event)
```

**Điểm mạnh:** tách tiến trình, có giới hạn restart và xử lý shutdown, có chế độ vận hành từng service.

**Vấn đề/đề xuất:** `_stream_output` và terminate có catch rộng nên có thể che lỗi của launcher; readiness chỉ kiểm tra TCP chứ không kiểm tra health endpoint; HTTPS listener 443 do server tự tạo thread nên launcher không biết listener đó đã sẵn sàng hay chưa. Thêm health check có timeout, log cấu trúc, restart backoff/jitter và kiểm tra readiness riêng cho HTTP/HTTPS.

### 3.2. [sever.py](./sever.py)

**Framework, startup và TLS**

- FastAPI với `CORSMiddleware`, `uvicorn`, `httpx`/`requests`, `dnspython`, `cryptography`; file dài khoảng 6.2k dòng, tập hợp proxy, subscription mock, DNS, admin, user portals và filter renderer.
- Khi import module, gọi `generate_certificates()`: dùng cert/key đang có nếu hợp lệ hoặc tự sinh RSA CA và server certificate; ghi key không mã hóa xuống `certs/`. CA certificate được đóng gói vào mobileconfig do các API cấp.
- `run_servers()` chạy HTTPS 443 với `server.crt`/`server.key` trong thread daemon và HTTP tại `PORT` (mặc định 8080) trong thread chính. HTTP không tự redirect sang HTTPS.
- Middleware đặt header no-cache. Middleware relay nhìn hostname/path: route filter về renderer nội bộ, chuyển tiếp một số request Locket đến upstream; tài nguyên nội bộ được bỏ qua proxy.
- CORS được cấu hình wildcard cho origin/method/header cùng credentials. Đây là cấu hình rộng, không nên dùng cho cổng quản trị.

**Luồng request/response**

1. DoH: `/dns-query` đọc wire-format DNS từ POST hoặc tham số GET, kiểm tra entitlement/token theo helper, trả lời một số domain mock bằng IP server; truy vấn khác forward tới upstream DNS.
2. RevenueCat/Firebase: một nhóm `/v1/...` trả payload subscription/config giả lập theo record người dùng, nhóm còn lại forward tới upstream thật khi cần.
3. Filter: route aliases đi vào `handle_generate_filtered_image`, đọc JSON/URL ảnh/filter ID, xác định user và mode, kiểm tra AI credits, chạy cloud/local renderer, ghi file ảnh rồi trả URL trong JSON.
4. Web: endpoints admin, Gold/DNS, frame/caption riêng, credits và photobooth dùng JSON file làm persistence.

**Các endpoint chính** được liệt kê ở [Phụ lục B](#phụ-lục-b-nhóm-endpoint). Nhiều alias filter cùng trỏ về một handler; danh sách không lặp mọi alias tương đương.

**Điểm mạnh:** chia helper theo nhóm nghiệp vụ; xử lý thời hạn user; hỗ trợ async upstream, retry có giới hạn ở relay; kiểm tra định dạng/alpha của frame upload; có fallback khi upstream/filter lỗi; cấp ảnh theo `FileResponse`.

**Vấn đề/đề xuất**

- Nhiều mutation/admin route không gọi `is_admin_authenticated` (ví dụ nguồn Gold, user list/reset IP, cộng credits, sync DB/config và API photobooth). Đây là rủi ro **Critical**; bắt buộc xác thực/ủy quyền ở dependency dùng chung cho mọi route ghi/đọc dữ liệu nhạy cảm.
- `ADMIN_PASSWORD` có default trong source; token session được tính deterministic từ password, trả về body login, cookie không HttpOnly/Secure; auth chấp nhận cả loopback và nhiều dạng header. Dùng secret từ secret manager, token ngẫu nhiên có expiry/rotation, cookie HttpOnly+Secure, rate-limit và bỏ password/token tương đương trong header.
- `/api/photobooth/upload`, `/create-ai`, `/delete` không có guard quản trị; thao tác cập nhật `remote_config.json`/xóa file vì vậy không được giới hạn bằng role. ID xóa cần allowlist/Path.resolve containment, ảnh cần giới hạn kích thước/format và tất cả API cần auth.
- `delete_photobooth_frame()` ghép `frame_id` trực tiếp vào đường dẫn file; endpoint xóa không xác thực/chuẩn hóa ID. Cùng với quyền xóa tùy ý trong thư mục cha, đây là rủi ro path traversal/file deletion. Chỉ nhận ID theo regex cố định, resolve path và xác minh nằm dưới `FRAMES_DIR`.
- `/dns-query` không token có nhánh trả `True` cho endpoint dùng chung. Xác thực theo IP/token cần mặc định deny, có rate limit, giới hạn query size và metrics.
- `handle_generate_filtered_image` lấy URL ảnh do request cung cấp rồi tải ảnh; helper `extract_photo_bytes` cũng tải URL HTTP(S) tùy ý và tắt kiểm tra TLS. Đây là bề mặt SSRF/DoS; chỉ cho phép host tin cậy, chặn IP private/loopback/link-local sau DNS resolution, giới hạn bytes/time/redirect và bắt buộc TLS verify.
- Nhiều đường lỗi vẫn trả HTTP 200 với payload “unlocked/success-shaped” hoặc URL ảnh gốc; làm client tưởng đã xử lý thành công. Chuẩn hóa status code và schema lỗi.
- JSON read-modify-write chỉ khóa ở một số luồng; các request song song có thể ghi đè nhau. Chuyển persistence sang SQLite với transaction hoặc kho có atomic update.
- Tên file `sever.py` sai chính tả; đổi tên cần cập nhật launcher/service entrypoint, đường dẫn và tài liệu đồng thời.

### 3.3. [bot.py](./bot.py)

**Chức năng/cách hoạt động**

- Telegram bot dùng `python-telegram-bot` polling và handler command/callback/message.
- Quản lý CTV/điểm/order nạp, đơn nâng Gold, AI credits, xác thực tài khoản Locket, đăng video và nhận ảnh/PNG để cài khung.
- Đăng nhập Locket gọi Firebase Identity Toolkit, lưu `id_token`, `refresh_token`, UID/email/expiry trong `locket_sessions.json`; refresh khi gần hết hạn.
- Upload video xử lý thumbnail, duration/compression rồi gửi tới Firebase Storage/Locket. Bot đồng bộ user và AI credits tới server API nội bộ qua `SERVER_API_URL` (mặc định loopback cổng 8080).
- `main()` đăng ký lệnh như `/gold`, `/login`, `/upload`, `/ai`, `/checkai`, `/token`, `/nap` và các callback duyệt order, rồi `run_polling(drop_pending_updates=True)`.

**Điểm mạnh:** handler tách theo luồng; có refresh Firebase token, kiểm tra thời lượng/kích thước media, luồng admin/CTV và error handler tổng thể.

**Vấn đề/đề xuất:** bot token, Firebase/App Check credential và thông tin thanh toán được khai báo cứng trong source; xoay token/credential, chuyển sang secret store và không ghi dữ liệu nhạy cảm vào log. JSON session chứa refresh token/email ở dạng đọc được, không có mã hóa/expiry cleanup rõ ràng. Một số HTTP đồng bộ tới server bỏ qua status code hoặc bắt exception rồi tiếp tục, nên CTV DB và server DB có thể lệch. Đặt timeout/status handling, retry idempotent và audit trail. Cần kiểm tra quyền admin/CTV tập trung thay vì lặp logic từng handler.

### 3.4. [ai_filter_engine.py](./ai_filter_engine.py)

**Kiến trúc/hàm chính**

- Engine Pillow cho overlay frame, filter màu/LUT, sticker và hiệu ứng local; OpenCV Haar cascade dùng nhận diện mặt/đôi mắt; có registry idol, Spotify overlay và frame alias.
- `extract_photo_bytes()` nhận JPEG/PNG/GIF/WebP/HEIF raw, JSON base64/URL hoặc multipart. URL được tải để lấy ảnh.
- `get_cached_frame()` cache tối đa 50 ảnh RGBA, kiểm tra `mtime`; trả bản copy. `PHOTOBOOTH_SESSIONS` trong RAM giữ các shot, `PHOTOBOOTH_TIMEOUT_SECONDS` là 300 giây.
- `render_filter()` chuẩn hóa ảnh/EXIF, chọn loại filter, cache/tải frame, xử lý photobooth, face sticker/face swap, idol/Spotify, AI cloud rồi fallback local; ghi JPEG và trả URL.
- Cloud path dùng Kira trước, sau đó Google Gemini để viết prompt tiếng Anh và Pollinations Flux để sinh ảnh; cuối cùng chọn stylizer Pillow. Luồng Gemini→Flux hiện chỉ gửi prompt, không gửi ảnh gốc vào model sinh ảnh, nên kết quả có thể không phải phép chỉnh sửa ảnh đầu vào.

**Điểm mạnh:** nhiều nhánh fallback, giữ ICC/EXIF ở một số luồng, kích thước ảnh có chuẩn hóa, dùng SHA-256 trên bytes + filter ID để tạo tên output ổn định, xử lý nhiều định dạng request.

**Vấn đề/đề xuất**

- Có **43 cặp định nghĩa hàm trùng lặp** trong module; phần lớn AST/body giống hệt nhau và định nghĩa sau ghi đè định nghĩa trước. Nên xóa bản lặp, giữ một implementation và test compatibility trước refactor.
- Cache frame mô tả là LRU nhưng thực tế xóa phần tử đầu dictionary, không cập nhật thứ tự khi hit; không có lock. Dùng `OrderedDict`/cache chuẩn có giới hạn và đồng bộ.
- Có hai triển khai session photobooth trong server/engine với schema và TTL khác nhau; state chỉ trong RAM nên restart/multi-worker làm mất hoặc phân mảnh session. Hợp nhất qua một interface, khóa theo session, lưu Redis nếu scale.
- Tắt xác thực TLS khi tải overlay/ảnh và không giới hạn host/size; thay bằng allowlist và verify chứng chỉ.
- Haar cascade không ổn định với góc mặt/ánh sáng; fallback vị trí mặt mặc định có thể tạo overlay lệch. Thêm timeout/giới hạn ảnh và test fixture cho nhiều trường hợp.
- Một số nhánh broad catch trả ảnh xám/ảnh gốc hoặc chuỗi rỗng; log có thể chứa URL/prompt. Chuẩn hóa error result, không log URL chứa token query và giữ trace ID.

### 3.5. [gemini_filter.py](./gemini_filter.py)

- Dù tên module là `gemini_filter`, implementation chính gọi **Kira AI** qua `call_kira_ai_image()`; gửi prompt và ảnh JPEG/base64, có thể kèm ảnh asset tham chiếu; xoay vòng/xóa token hết quota thông qua `kira_token_mgr`.
- `process_locket_ai_filter()` ghi ảnh vào `assets/filters/YYYY-MM-DD/` và `LocketCloud/ai-filters/YYYY-MM-DD/`, đồng thời tạo bản tương thích ngược trong `assets/filters/`.
- Khi Kira lỗi, `apply_artistic_filter_pil()` áp dụng hiệu ứng Pillow theo filter ID; chuẩn hóa ảnh vuông 1024×1024; trả metadata có URL/path/size/model/processing time.
- `LOCKET_FILTER_PROMPTS` là bảng prompt mặc định; không phải Gemini client. Fallback PIL là điều chỉnh màu/contrast theo nhóm từ khóa, không phải sinh ảnh AI.

**Điểm mạnh:** timeout, resize trước khi gửi, hỗ trợ URL/base64 response, fallback local và đầu ra theo cấu trúc thống nhất.

**Vấn đề/đề xuất:** tên module/định danh gây hiểu nhầm; chuyển tích hợp Kira thành module riêng hoặc đổi tên rõ ràng. Module có fallback token hardcode, trùng nguồn credential với token manager; loại bỏ và chỉ dùng secret store. Fallback tạo ảnh biến đổi màu đơn giản nhưng metadata vẫn báo model Kira và usage/limit cố định; cần trả đúng provider/fallback, usage thực tế và lỗi nếu không có ảnh hợp lệ. Thư mục dated output và compatibility copy không có chính sách retention.

### 3.6. [photobooth_manager.py](./photobooth_manager.py)

**Chức năng/API nội bộ**

- `auto_transparent_photobooth()` tách vùng viền tối/sáng bằng flood fill từ biên, sau đó phát hiện vùng ảnh trong suốt; hỗ trợ frame đơn và photobooth nhiều ô.
- `detect_slots_from_rgba()` tìm connected components của vùng alpha trong suốt; `build_filter_meta_dict()` tạo metadata filter Locket.
- `get_photobooth_catalog()` đọc `camera_filter_config` từ remote config, tìm frame theo ID/category và trả danh sách slot.
- `add_photobooth_frame()` làm sạch ID, lưu PNG và biến thể @3x, cập nhật remote config, đồng bộ Cloudflare và tùy chọn VPS.
- `delete_photobooth_frame()` gỡ metadata/xóa file và đồng bộ ra ngoài. Các hàm `sync_frame_to_vps`/`sync_delete_to_vps` dùng Paramiko/SFTP/remote systemctl khi không chạy trên VPS.
- Module này quản lý **catalog, asset và đồng bộ**, không quản lý session chụp người dùng; session ở `sever.py`/`ai_filter_engine.py`.

**Điểm mạnh:** tự phát hiện lỗ trong suốt và số slot, tạo metadata tương thích client, hỗ trợ cập nhật cloud/VPS.

**Vấn đề/đề xuất:** token Cloudflare và thông tin SSH root được hardcode; Paramiko dùng `AutoAddPolicy` nên tự tin cậy host key chưa xác minh. Xoay credential, chuyển sang secret manager, dùng SSH key giới hạn quyền và pin host key. `add_photobooth_frame()` có thể trả `success=True` dù đồng bộ/config thất bại; xóa cũng bỏ qua lỗi từng bước. Trả trạng thái từng bước rõ ràng, transaction/rollback và atomic write remote config. `numpy` bị đặt thành `None` khi import lỗi nhưng thuật toán dùng `np` trực tiếp; fail-fast/kiểm tra dependency thay vì crash giữa thao tác.

### 3.7. [kira_token_manager.py](./kira_token_manager.py)

- `KiraTokenManager` đọc/ghi `kira_tokens.json`; giữ `model`, `active_token`, `tokens`, `exhausted_tokens`, timestamp.
- Các API chính: `get_active_token`, `get_all_tokens`, `add_tokens`, `remove_token`, `rotate_next_token`, `mark_token_exhausted`, `test_token_live`, `clear_all`, `get_dashboard_html`.
- Khi nhận lỗi quota/401/402/403/429, luồng Kira đánh dấu/xóa token khỏi danh sách active, ghi lịch sử hết hạn, chọn token tiếp theo và gửi Telegram admin.
- Không có refresh token OAuth: token Kira là credential API được xoay thủ công/luân phiên, không có cơ chế refresh riêng.

**Điểm mạnh:** có lock cho thao tác file, ghi `users_db.json` bằng temporary file + `os.replace` ở một luồng, hỗ trợ token pool và thông báo quản trị.

**Vấn đề/đề xuất:** Telegram bot credential và fallback Kira token hardcode; rotate và chuyển secrets. File token chính bị ghi trực tiếp không atomic; lock không bao trùm toàn bộ read-modify-write ở mọi method nên có thể mất cập nhật giữa thread/process. `save_data()`/sync bắt lỗi nhưng có thể trả về hình thức thành công; dùng transaction, file lock liên tiến trình, atomic replace và báo lỗi rõ. `add_tokens()` kiểm tra độ dài/prefix đơn giản, không validate token qua provider trước lưu. `test_token_live()` diễn giải một số mã HTTP như token hợp lệ/hết quota dựa trên giả định; kiểm tra theo contract chính thức.

### 3.8. File cấu hình và dữ liệu

| File | Schema/nội dung quan sát | Vai trò và nhận xét |
|---|---|---|
| [requirements.txt](./requirements.txt) | 15 dependency/nhóm dependency | Stack đã nêu ở mục 2.3; chưa có lockfile và không thấy test runner khai báo. |
| [ai_config.json](./ai_config.json) | `provider`, `gemini_api_key`, `openai_api_key`, `timeout_seconds`, `description` | Provider hiện chọn Gemini; timeout 8 giây. **Gemini API key có mặt dạng plaintext**; không ghi giá trị vào báo cáo, cần revoke/rotate và chuyển sang secret manager/.env không được commit. |
| [remote_config.json](./remote_config.json) | Root: `entries`, `state`, `templateVersion`, `appName`; `entries` có 467 key | Snapshot cấu hình/feature flags của app, chủ yếu value là chuỗi; `state` hiện `UPDATE`, `appName` là bundle ID Locket. `camera_filter_config` là JSON lồng trong string. Không có bằng chứng đây là kill switch riêng; server sửa cờ filter và version khi phục vụ/cập nhật. File khoảng 3.76 MB. |
| [sources.json](./sources.json) | Mảng 28 record; field gồm `uid`, `username`, `gold`, `product`, `expiry`, `slot`, `avatar`, `updated_at` | Dữ liệu tài khoản/nguồn entitlement Gold, **không phải danh sách CDN/mirror** theo schema hiện tại. Có UID/username và hạn dùng nên là dữ liệu cá nhân. |
| [current_source.txt](./current_source.txt) | Một selector text ngắn (`z007`) | Code đọc giá trị này như username nguồn đang chọn; cần kiểm tra nó có khớp record `sources.json` hay không. Không suy diễn thành version/mirror. |
| [filters.json](./filters.json) | `version`, `updated_at`, `total`, `filters[]`; 342 entry | Entry có ID/UID, tên, category, type, prompt, cờ unlock/Gold, URL ảnh/icon/overlay và style. Type: `normal` 176, `lut` 93, `cutout` 41, `ai` 21, `frame` 11; 21 category. Prompt có thể dài. |
| [gallery_frames.json](./gallery_frames.json) | Root `frames[]`; 99 entry với `id`, `name`, `file`, `category`, `is_default` | Catalog frame gallery; asset thực tế nằm ở `assets/frames/`. |
| [ctv_db.json](./ctv_db.json) | `admin_ids`, `ctvs`, `topup_orders`, `video_orders`; 30 CTV, 20 đơn top-up, 0 đơn video | CTV keyed theo Telegram ID, có tên/username/points/total_spent/admin/created_at; order liên hệ CTV qua `ctv_id`, kèm amount/status/timestamp. Chứa PII và dữ liệu giao dịch dạng plaintext. |
| [users_db.json](./users_db.json) | `config` và `users`; hiện 1 user record. Config có mode và các field Kira; user có status/package/expiry/IP/credits/dns token/custom frames/captions tùy record | Không thấy trường password trong record hiện tại, nên không thể đánh giá password hash từ file này. Các token DNS/Kira nếu có được lưu trực tiếp; chứa IP và metadata người dùng. |
| [locket_sessions.json](./locket_sessions.json) | Object keyed theo user/bot ID; hiện 8 session. Record có email, UID, `id_token`, `refresh_token`, `expires_at`, `updated_at` và một số credit | Firebase token được lưu plaintext; có expiry epoch nhưng không có TTL policy trong schema. Bot refresh token gần hết hạn, nhưng không thấy cơ chế dọn record hết hạn/đăng xuất cũ tự động. |
| [kira_tokens.json](./kira_tokens.json) | `model`, `active_token`, `tokens`, `exhausted_tokens`; hiện 2 token active, 0 exhausted | Credential Kira plaintext; không có refresh token. Hạn chế quyền truy cập file và chuyển token ra secret store. |

### 3.9. Templates HTML

Ba trang dùng HTML/CSS/JavaScript thuần, không thấy React/Vue/Angular; nạp Google Fonts và Font Awesome từ CDN.

| Template | Chức năng/API chính | Nhận xét |
|---|---|---|
| [photobooth.html](./templates/photobooth.html) | Catalog `/api/photobooth/catalog`; upload `/api/photobooth/upload`; tạo AI `/api/photobooth/create-ai`; xóa `/api/photobooth/delete` | UI studio frame/AI filter; map dữ liệu vào `innerHTML` với `name/id` chưa escape. Kết hợp endpoint không auth tạo nguy cơ stored XSS/ghi/xóa cấu hình. |
| [user_captions.html](./templates/user_captions.html) | my-ip, login, logout, list, create/update/delete dưới `/api/user-captions/*` | Tạo caption gradient, emoji, màu và số dòng. Dùng `textContent`/`escHtml` ở nhiều điểm; token lưu `localStorage`, do đó vẫn phụ thuộc việc ngăn XSS. |
| [user_frames.html](./templates/user_frames.html) | login, logout, list, upload, delete dưới `/api/user-frames/*` | Upload PNG trong suốt và liệt kê frame theo user; token lưu `localStorage`. Tên frame đưa vào template `innerHTML` không escape. |

### 3.10. Profile iOS, chứng chỉ và lưu trữ AI

- [Locket_Gold.mobileconfig](./Locket_Gold.mobileconfig) là profile iOS gồm hai payload: root certificate (`com.apple.security.root`) và managed DNS settings với `DNSProtocol=HTTPS`, On-Demand cho Wi-Fi và cellular. Profile có thể gỡ; cài DNS-over-HTTPS và CA, **không cấu hình VPN tunnel**.
- `certs/ca.crt`: root CA tự ký; `certs/server.crt`: server certificate do CA đó ký, subject `dns.nodns.vn`. Metadata thời hạn lần lượt khoảng 10 năm và 1 năm; không đưa nội dung key/certificate vào báo cáo.
- `certs/ca.key` và `certs/server.key` là private key PEM, được lưu không mã hóa; mode file quan sát được là `664` (group/other có quyền đọc). `sever.py` có logic tự sinh key không encryption và certificate SAN chứa nhiều hostname/IP thuộc các dịch vụ liên quan. Đây là rủi ro rất nghiêm trọng nếu root CA được cài trên thiết bị: key CA phải được bảo vệ offline và không nằm trong workspace/server app.
- `LocketCloud/ai-filter/2026-12-06/` hiện rỗng; code dùng `ai-filter/` cho input path. Output AI được ghi theo ngày vào `LocketCloud/ai-filters/YYYY-MM-DD/`; hiện chỉ thấy một ảnh fallback nằm ở `ai-filters/`.

## 4. Sơ đồ luồng hoạt động

### 4.1. Kiến trúc tổng thể

```mermaid
flowchart LR
  I[iOS Locket] --> P[Profile iOS]
  P -->|DoH HTTPS + Root CA| D[DoH endpoint / DNS routing]
  I -->|HTTPS / HTTP requests| S[FastAPI: sever.py]
  D --> S
  S -->|filter render| F[ai_filter_engine.py]
  S -->|AI integration| G[gemini_filter.py]
  G --> K[kira_token_manager.py]
  S -->|catalog/config/upload| B[photobooth_manager.py]
  S -->|orders/admin/user sync| T[Telegram bot.py]
  T -->|HTTP localhost API| S
  S -->|quota/token notices| TG[Telegram Bot API]
  S --> J[(JSON files)]
  T --> J
  F --> A[(assets/)]
  F --> C[(LocketCloud/ai-filters/)]
  G --> C
  B --> W[Cloudflare Worker / optional VPS sync]
```

`mobileconfig` chỉ chứng minh cấu hình DoH và cài root CA; việc route/proxy thực tế được thực hiện trong `sever.py`. Không nên hiểu diagram này là VPN.

### 4.2. Luồng filter

```mermaid
sequenceDiagram
  participant I as iOS Locket
  participant S as sever.py
  participant E as ai_filter_engine
  participant G as Kira/Gemini/worker
  participant FS as assets/LocketCloud
  I->>S: Filter request (body/URL, filter ID)
  S->>S: Parse photo URL + filter ID, xác định UID/mode
  S->>S: Kiểm tra entitlement và AI credits (nếu là AI)
  alt AI filter
    S->>G: Gửi ảnh/prompt tới Kira hoặc worker
    G-->>S: bytes ảnh hoặc lỗi
  end
  alt Không có kết quả cloud
    S->>E: extract_photo_bytes / render filter local
    E-->>S: bytes đã render
  end
  S->>FS: Lưu output và tạo URL
  S-->>I: JSON outputUrl/imageUrl
```

**Lưu ý:** request có thể chứa ảnh raw, JSON base64 hoặc URL. URL do client cung cấp hiện được tải phía server; phải bổ sung host allowlist, TLS verify, giới hạn kích thước và timeout để tránh truy cập ngoài ý muốn.

### 4.3. Luồng photobooth

```mermaid
sequenceDiagram
  participant U as Người dùng/Locket
  participant S as sever.py
  participant M as photobooth_manager.py
  participant RAM as Session RAM
  U->>S: Chụp tấm 1, chọn frame nhiều slot
  S->>RAM: Lưu ảnh theo client key + filter ID
  S-->>U: Preview có slot đã chụp và placeholder
  U->>S: Chụp tấm tiếp theo
  S->>RAM: Bổ sung shot; chống retry ảnh URL trùng trong thời gian ngắn
  S->>M: Đọc tọa độ slot/cache asset frame
  M-->>S: Slot locations
  S->>S: Ghép/crop ảnh vào từng ô và overlay frame
  S-->>U: Ảnh kết quả; reset/đánh dấu session hoàn tất
```

Session ở `sever.py`/`ai_filter_engine.py` chỉ nằm trong RAM, có timestamp/TTL; restart hoặc chạy nhiều worker có thể làm mất/chia session. `photobooth_manager.py` giữ catalog/asset và đồng bộ config, không giữ chuỗi shot.

### 4.4. Luồng AI cloud

```mermaid
flowchart TD
  P[Prompt + ảnh đầu vào] --> K{Kira API khả dụng?}
  K -->|Có| KI[Kira image generation; ảnh có thể gửi kèm]
  KI -->|Thành công| O[Chuẩn hóa/ghi ảnh output]
  KI -->|Lỗi/quota| C{Caller}
  K -->|Không có kết quả| C
  C -->|ai_filter_engine.py| G[Gemini viết lại prompt tiếng Anh]
  C -->|sever.py| W[Cloudflare filter worker]
  G -->|API lỗi hoặc không có key| D[Prompt trực tiếp]
  G -->|Prompt| F[Pollinations Flux sinh ảnh từ prompt]
  D --> F
  F -->|Thành công| O
  F -->|Lỗi| L[Pillow local stylizer/filter]
  W -->|Thành công| O
  W -->|Lỗi| L
  L --> O
```

Các caller có đường cloud khác nhau: `gemini_filter.py` gọi Kira và fallback Pillow; `ai_filter_engine.py` có Google Gemini→Pollinations Flux; route filter chính trong `sever.py` gọi Kira rồi Cloudflare worker và local renderer. Trong nhánh Gemini→Flux, code không gửi ảnh gốc vào model sinh ảnh, nên không đảm bảo giữ nguyên người/khung cảnh.

### 4.5. Luồng bot

```mermaid
flowchart LR
  TG[Telegram user/admin/CTV] --> B[bot.py polling handlers]
  B -->|Lưu CTV/orders/session| J[(JSON data)]
  B -->|Firebase login/refresh| FB[Firebase Auth]
  B -->|Upload media| L[Firebase Storage / Locket]
  B -->|Sync user, credits| S[sever.py localhost API]
  S -->|Cấp trạng thái, credits, filter| I[iOS Locket]
  B -->|Thông báo token/quota| TG
```

## 5. Phân tích bảo mật

**Mức tổng thể: Critical — không nên public/deploy nguyên trạng trước khi xử lý credential và authorization.** Các phát hiện dưới đây chỉ mô tả rủi ro và biện pháp khắc phục; không sao chép giá trị bí mật hoặc dữ liệu cá nhân.

1. **Credential lộ trong source/config:** Gemini key trong `ai_config.json`; Telegram bot credential và fallback Kira token trong code; RevenueCat bearer/default admin password ở server; Cloudflare admin token và SSH root password trong photobooth manager; bot có Firebase/App Check configuration. Cần coi credential thật đã bị lộ, revoke/rotate, dùng secret manager/env và rà soát lịch sử phát hành/backup.
2. **Private key CA/server:** `ca.key`/`server.key` ở workspace với permission `664`, không mã hóa; profile cài root CA. Rủi ro rất cao cho mọi thiết bị đã tin CA. Thu hồi/đổi CA, gỡ CA khỏi thiết bị, tạo key mới, giữ CA private key offline và permission tối thiểu.
3. **Thiếu authorization:** nhiều route admin/mutation và photobooth không xác thực quản trị; có khả năng đọc/sửa database, config, credits và frame. Áp dụng auth dependency mặc định-deny cho mọi route, kiểm tra role và test quyền theo từng endpoint.
4. **Đăng nhập portal theo username/UID:** `/api/user-frames/login` và luồng caption xác định user từ target, không thấy proof-of-possession tài khoản Locket. Frame chỉ ràng buộc IP khi `strict_ip_lock` bật; caption so IP với `bound_ip/last_ip`, nhưng IP không thay thế xác thực danh tính. Bắt buộc xác minh quyền kiểm soát tài khoản, không dùng username làm bí mật.
5. **File riêng có thể bị lộ/session không hết hạn:** route `/user-frames/{uid}/{filename}` chỉ đòi user active và kiểm tra IP có điều kiện; không bắt buộc session portal nếu `strict_ip_lock` tắt. Session frame lưu `created_at` nhưng guard không kiểm tra expiry; cookie max-age không giới hạn token gửi qua header. Dùng session owner-bound có TTL server-side cho mọi lần tải file.
6. **DoH endpoint công khai:** nhánh endpoint không có token trả allowed mặc định. Bắt buộc credential hợp lệ hoặc allowlist; rate limit, giới hạn request size và giám sát abuse.
7. **SSRF/TLS:** tải URL ảnh từ request; có luồng dùng TLS verify tắt. Allowlist host, resolve/chặn IP nội bộ sau redirect, giới hạn bytes/redirect và timeout, chỉ dùng TLS verification mặc định.
8. **XSS/token browser:** photobooth và user-frames render tên/id qua `innerHTML`; token session nằm trong `localStorage` và cookie không HttpOnly ở một số luồng. Escape/DOM `textContent`, validate dữ liệu ở server, dùng cookie HttpOnly+Secure+SameSite và CSP.
9. **Session/token plaintext:** `locket_sessions.json`, `kira_tokens.json`, `users_db.json` chứa credential/API token/IP/email; `ctv_db.json` có PII và order data. Hạn chế quyền file, mã hóa/envelope encryption, retention/cleanup, không export/log và chuyển sang DB có access control.
10. **HTTP rõ:** cổng HTTP 8080 bind `0.0.0.0`, trong khi HTTPS 443 là listener riêng. Không gửi token/admin API qua HTTP ngoài loopback; cấu hình HTTPS reverse proxy và redirect/disable HTTP public.
11. **Bot/SSH:** tự tin cậy host key SSH và dùng credential root từ source; giới hạn quyền SFTP, pin host key, dùng key riêng có rotation, không cho bot chạy shell/systemctl bằng root.
12. **Kiểm toán dữ liệu:** không có test bảo mật/authorization trong workspace; workspace không phải Git repository nên không thể xác nhận credential đã từng được commit hay chưa. Nếu từng push/chia sẻ, phải xem như đã lộ.

## 6. Đánh giá chất lượng và nợ kỹ thuật

| File/nhóm | Vấn đề | Mức độ | Đề xuất |
|---|---|---:|---|
| `sever.py` | Mutation/admin và photobooth endpoints thiếu auth; public DoH allowed mặc định | Critical | AuthZ dependency mặc định-deny, rate limit, integration tests |
| `sever.py` + `photobooth_manager.py` | Xóa frame ghép ID thô vào path; portal login không xác minh quyền sở hữu Locket; file riêng chỉ kiểm tra IP tùy chọn | Critical | Path containment, owner-bound auth/session bắt buộc, authorization tests |
| `sever.py` | Default admin password, session token deterministic, CORS rộng, HTTP public | Critical | Secret manager, random session token, secure cookie, HTTPS-only |
| `sever.py` + `ai_filter_engine.py` | Ảnh URL có thể SSRF; một nhánh tắt TLS verification | Critical | URL allowlist, SSRF guard, TLS verify, body-size limit |
| `certs/` + mobileconfig | CA private key ở workspace; mode 664; CA được cài lên iOS | Critical | Rotate/revoke CA, remove deployed profile, offline private key |
| `bot.py` + `kira_token_manager.py` | Telegram/Auth token hardcode; session Locket plaintext | Critical | Rotate secrets, DB mã hóa, session TTL/revoke |
| `photobooth_manager.py` | Cloudflare token + root SSH credential; AutoAddPolicy | Critical | Secret store, least privilege, pin host key |
| `sever.py` photobooth API | Upload/create/delete không auth; dữ liệu ghi vào config/file | Critical | Admin dependency, validate ID/name/file, atomic update |
| `ai_filter_engine.py` | 43 cặp hàm trùng lặp; một cặp `render_idol_selfie` khác nhau | High | Xóa duplicate có kiểm thử regression |
| `ai_filter_engine.py` | Cache không phải LRU và thiếu lock; photobooth state chỉ trong RAM | High | Cache chuẩn, session store dùng chung có TTL |
| `gemini_filter.py` | Tên gây nhầm; fallback màu giả lập được báo metadata model/usage cố định | High | Tách provider, metadata chính xác, retention |
| `photobooth_manager.py` | Báo success kể cả sync/config thất bại; ghi JSON không atomic | High | Transaction/atomic replace, trả kết quả từng stage |
| `users_db.json`, `ctv_db.json`, `locket_sessions.json` | JSON plaintext có PII/token, multi-process read-modify-write | High | SQLite transaction, encryption, permission/retention |
| `templates/*.html` | `innerHTML` với dữ liệu động, token localStorage | High | Escape/DOM API, CSP, HttpOnly cookie |
| `run_all.py` | Readiness chỉ TCP; catches rộng trong stream/terminate | Medium | Health endpoint, typed logging, backoff |
| `sever.py` | Tập hợp quá nhiều trách nhiệm; tên `sever.py` sai chính tả | Medium | Tách router/service/repository; rename có migration |
| Toàn dự án | Không thấy tests, CI, lockfile hay migration strategy | High | Pytest, CI, pinned dependencies, migration/checklist |

## 7. Roadmap cải thiện

### Ngắn hạn (1–2 tuần)

1. Revoke/rotate toàn bộ bot/API/Cloudflare/SSH/admin/Kira credentials; chuyển sang env/secret manager và loại khỏi artifacts.
2. Cách ly CA private key khỏi server/workspace; đánh giá thu hồi CA/profile và triển khai CA/server cert mới; đặt permission `600`.
3. Khóa tất cả admin/mutation/photobooth endpoints; kiểm thử unauthenticated access; đặt `/dns-query` mặc định deny.
4. Chặn SSRF, bật TLS verification, validate image MIME/dimension/size, thêm rate limit.
5. Fix `innerHTML` XSS, cookie flags và HTTP public exposure; rà soát JSON file permissions và backup.
6. Thêm smoke tests cho startup, auth, quota, filter fallback và photobooth upload/delete; báo lỗi thật thay vì success-shaped 200.

### Trung hạn (1–2 tháng)

1. Tách FastAPI routers/services theo auth, subscriber, DNS, filter, photobooth, admin; đưa file I/O vào repository layer.
2. Chuyển JSON mutable data sang SQLite transaction; session/token phù hợp sang Redis/secret store; bổ sung schema/version/migration.
3. Gỡ 43 cặp hàm trùng trong engine, hợp nhất session/cache và type các interface provider.
4. Thêm pytest + fixtures ảnh an toàn; test concurrency, TTL, upload validation, proxy behavior, API authorization và JSON migration.
5. Thiết lập CI: lint/type-check/test, dependency scanning, secret scanning, build reproducible/pinned dependencies.
6. Chuẩn hóa error model, structured logs có redaction, request ID, metrics theo provider/latency/fallback/quota.

### Dài hạn (3–6 tháng)

1. Tách bot, API, render worker và DNS/proxy thành service độc lập; queue xử lý ảnh nặng và object storage có lifecycle.
2. Thiết kế multi-tenant identity, token rotation/revocation, audit log, role-based access và policy cho dữ liệu cá nhân.
3. Monitoring/alerting, tracing, SLO, backup/restore drills, quota/cost budgets cho provider AI.
4. Tạo chiến lược triển khai staging/canary/rollback và quản lý profile/certificate theo vòng đời.
5. Hỗ trợ đa nền tảng qua API ổn định, contract tests và client versioning thay vì phụ thuộc nhiều alias/response mock.

## 8. Phụ lục

### Phụ lục A — Filter ID → asset (tóm tắt)

`filters.json` có **342** record và mỗi record có trường URL asset. Mapping đầy đủ theo từng ID nằm trong `filters[].id` (hoặc `uid`) → `imageUrl`/`iconUrl`/`overlayImageUrl`; không có trường hợp thiếu URL trong lần parse này. Các mẫu URL và số lượng:

| Nhóm asset | Mẫu đường dẫn | Số record |
|---|---|---:|
| AI worker | `.../assets/ai/{id}.png` | 6 |
| Frame worker | `.../assets/frames/{id}.png` | 30 |
| Frame Cloud Functions | `.../assets/frames/{id}.png` | 278 |
| Frame Cloud Functions versioned | `.../assets/frames/{id}.png?v=2` | 1 |
| Sticker Cloud Functions | `.../assets/stickers/{id}.png` | 27 |

Prefix ID trong file: `stk` 69, `lut` 86, `frame` 61, `pb` 20, `khung` 18, `photobooth` 9, `custom` 9, `ai` 8, `tone` 7, `spotify` 5, `idol` 4, nhóm prefix còn lại 1–2 record. `ai_filter_engine.py` bổ sung alias map cho frame/sticker/photobooth; `sever.py` tạo mapping runtime từ `remote_config.json` và dò file local. Nguồn gốc chuẩn để lấy mapping từng ID là [filters.json](./filters.json), tránh sao chép 342 dòng dữ liệu biến động vào tài liệu.

### Phụ lục B — Nhóm endpoint

Các route dưới là nhóm chức năng; nhiều route nhận cả GET/POST hoặc có alias tương thích như `/v1`, `/v2`.

| Nhóm | Endpoint chính |
|---|---|
| Subscription/RevenueCat | `/v1/subscribers/identify`, `/v1/subscribers/{uid}`, `/v1/receipts`, `/v1/subscribers/{uid}/offerings`, `/v1/subscribers/{uid}/targeting`, `/v1/product_entitlement_mapping` |
| Firebase Remote Config | `/v1/projects/{project_id}/namespaces/{subpath:path}` |
| Filter catalog/render | `/getFilters`, `/v1/getFilters`, `/generateFilteredImage`, `/applyFilter`, `/tryFilter`, `/selectFilter`, `/filterMoment`, `/createFilterMoment`, `/aiFilter`, `/v1/filters/*`, `/v1/camera/*`, `/v2/camera/*` |
| DNS-over-HTTPS | `/dns-query`, `/dns-query/{dns_token}` (GET/POST) |
| Gold/DNS user | `/gold`, `/tai-dns`, `/api/gold/claim-dns`, `/api/gold/download-dns` |
| Admin | `/admin`, `/api/admin/login`, `/api/admin/auth-check`, `/api/admin/logout`, `/api/admin/sources*`, `/api/admin/users*`, `/api/admin/config*`, `/api/admin/stats`, `/api/admin/ctvs`, `/api/admin/export-users`, `/api/admin/test-kira` |
| Private frames | `/khung-rieng`, `/my-frame`, `/user-frames`, `/api/user-frames/{login,logout,list,upload,delete}`, `/user-frames/{uid}/{filename:path}` |
| Private captions | `/cap-mau`, `/cap-rieng`, `/api/user-captions/{my-ip,login,logout,list,create,update,delete}` |
| Photobooth studio | `/photobooth`, `/api/photobooth/catalog`, `/api/photobooth/upload`, `/api/photobooth/create-ai`, `/api/photobooth/delete` |
| Credits/assets | `/api/ai-credits`, `/api/admin/users/ai-credits`, `/assets/frames/*`, `/assets/stickers/*`, `/ai-filters/*`, `/LocketCloud/ai-filter/*`, `/static/*` |
| Locket relay | Middleware hostname-based relay cho request không phải asset/filter, bao gồm request moments/friends/auth tương thích client |

**Ghi chú:** đây là inventory route theo source, không khẳng định mọi endpoint hiện được expose an toàn qua reverse proxy. Các endpoint quản trị/photoroom chưa được bảo vệ cần xem là phải khóa trước khi public.
