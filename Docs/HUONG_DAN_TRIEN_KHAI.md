# Kiểm kê và hướng dẫn an toàn cho project

> **Giới hạn vận hành:** Source hiện có các luồng chuyển hướng DNS/proxy cho endpoint của ứng dụng bên thứ ba và trả dữ liệu entitlement Gold giả lập. Vì vậy tài liệu này không đưa lệnh triển khai VPS, cấu hình Nginx/Certbot, hoặc hướng dẫn cài profile DNS để kích hoạt các luồng đó. Chỉ triển khai tích hợp với hệ thống bạn sở hữu hoặc môi trường sandbox được nhà cung cấp cho phép.

## 1. Phạm vi kiểm kê

Project có 880 file: 7 file Python và 9 file JSON ở thư mục gốc. Phần lớn file còn lại là ảnh, font, frame, template và dữ liệu media; không liệt kê từng binary ở đây. Không in giá trị token, cookie, khóa hoặc dữ liệu đăng nhập.

### Python

| File | Chức năng |
|---|---|
| [ai_filter_engine.py](./ai_filter_engine.py) | Engine xử lý ảnh: ghép frame/sticker, hiệu ứng và filter cục bộ; có nhánh gọi AI cloud tùy cấu hình. |
| [bot.py](./bot.py) | Telegram bot cho thao tác người dùng và quản trị: tài khoản/session, ảnh-video, gói Gold/AI, cộng tác viên và đơn nạp. |
| [gemini_filter.py](./gemini_filter.py) | Tích hợp tạo/chỉnh ảnh qua dịch vụ AI, chuyển đổi payload và lưu kết quả vào thư mục asset. |
| [kira_token_manager.py](./kira_token_manager.py) | Đọc/ghi kho token dịch vụ AI, luân chuyển token và gửi thông báo Telegram khi trạng thái token thay đổi. |
| [photobooth_manager.py](./photobooth_manager.py) | Quản lý frame photobooth, xử lý ảnh/ô trong suốt và đồng bộ asset tới dịch vụ ngoài hoặc VPS được cấu hình. |
| [run_all.py](./run_all.py) | Launcher chạy đồng thời tiến trình server và bot, theo dõi lỗi và khởi động lại tiến trình con. |
| [sever.py](./sever.py) | FastAPI: giao diện/quản trị, API nội bộ, xử lý ảnh, DoH và proxy/giả lập một số phản hồi của dịch vụ bên thứ ba. Đây là điểm cần rà soát trước mọi thử nghiệm có outbound traffic. |

### JSON

| File | Chức năng / tình trạng |
|---|---|
| [ai_config.json](./ai_config.json) | Cấu hình provider AI, timeout và trường API key. Xử lý như secret; không đưa vào log hoặc repo công khai. |
| [ctv_db.json](./ctv_db.json) | Dữ liệu cộng tác viên và đơn nạp. Hiện file rỗng (0 byte), không phải JSON hợp lệ; bot có nhánh khởi tạo cấu trúc mặc định khi đọc lỗi. |
| [filters.json](./filters.json) | Danh mục metadata filter; hiện có 342 mục. |
| [gallery_frames.json](./gallery_frames.json) | Danh mục frame hiển thị; hiện có 99 mục. |
| [kira_tokens.json](./kira_tokens.json) | Kho token AI đang dùng và trạng thái luân chuyển. Có dữ liệu nhạy cảm; không chia sẻ hoặc đưa vào log. |
| [locket_sessions.json](./locket_sessions.json) | Session tài khoản, gồm thông tin xác thực/refresh; hiện có 8 bản ghi. Coi toàn bộ file như credential. |
| [remote_config.json](./remote_config.json) | Dữ liệu remote config lớn (467 entry), được dùng làm nguồn cấu hình/dữ liệu tĩnh. |
| [sources.json](./sources.json) | Danh sách nguồn Gold; hiện file rỗng (0 byte), không phải JSON hợp lệ; server trả danh sách rỗng khi không đọc được. |
| [users_db.json](./users_db.json) | Cấu hình và dữ liệu người dùng; có thể chứa khóa/token và thông tin định danh. Không xuất nội dung ra báo cáo. |

## 2. Sơ đồ kiến trúc mức cao

```mermaid
flowchart TD
    IPhone["Ứng dụng iOS / profile DNS"] -->|"DNS-over-HTTPS"| API["FastAPI: sever.py"]
    IPhone -->|"API ứng dụng"| API
    Telegram["Người dùng / quản trị Telegram"] --> Bot["bot.py"]
    Bot -->|"API nội bộ"| API
    Bot --> Sessions["locket_sessions.json"]
    Bot --> UserDB["users_db.json / ctv_db.json"]
    API --> Sources["sources.json / current_source.txt"]
    API --> Catalogs["filters.json / gallery_frames.json / remote_config.json"]
    API --> Media["assets / static / templates / user_frames"]
    API --> ImageEngine["ai_filter_engine.py"]
    ImageEngine --> AIAdapter["gemini_filter.py / kira_token_manager.py"]
    AIAdapter --> AIProvider["Nhà cung cấp AI bên ngoài"]
    API --> PhotoBooth["photobooth_manager.py"]
    PhotoBooth --> Worker["Dịch vụ lưu trữ/worker được cấu hình"]
    Launcher["run_all.py"] --> Bot
    Launcher --> API
```

Sơ đồ chỉ mô tả các thành phần trong source, không phải khuyến nghị đưa luồng chuyển hướng hoặc giả lập dịch vụ bên thứ ba lên môi trường công khai.

## 3. Kiểm tra IP/domain hard-code

Đã quét chuỗi URL, IPv4 và domain trong source/config dạng text. Để không phát tán cấu hình hạ tầng hoặc hỗ trợ kích hoạt luồng chuyển hướng nói trên, giá trị IP/domain cụ thể được lược khỏi tài liệu này. Các vị trí cần chủ dự án rà soát thủ công:

| File | Vị trí / loại tham chiếu |
|---|---|
| `sever.py` | Giá trị mặc định `SERVER_HOST` và `DOH_TARGET_IP`; upstream DNS công cộng; các URL/provider cho Locket, Firebase, RevenueCat, AI và worker. |
| `photobooth_manager.py` | Host/đường dẫn SSH VPS, thông tin đăng nhập nhúng trong source và URL/token worker. Không dùng thông tin đăng nhập hiện có; thay bằng credential mới an toàn. |
| `Locket_Gold.mobileconfig` | Địa chỉ máy chủ và URL DoH trong payload DNS; profile còn chứa payload cài Root CA riêng. |
| `bot.py` | URL server nội bộ mặc định, URL tải profile/nhóm và các endpoint Firebase/Locket. |
| `gemini_filter.py`, `kira_token_manager.py`, `ai_filter_engine.py` | Endpoint dịch vụ AI, Telegram và các dịch vụ ảnh. |
| `run_all.py` | Địa chỉ loopback nội bộ; đây là kết nối nội bộ, không phải IP VPS cần thay. |
| `sever.py` giao diện quản trị | Có một ví dụ IP trong placeholder nhập liệu; không phải cấu hình server. |

Các domain trong danh sách `SupplementalMatchDomains` của profile là tên miền dịch vụ được nhắm tới, không phải domain VPS. Không thay các domain dịch vụ đó bằng domain VPS. Với mục đích hợp pháp, hãy bỏ cơ chế giả lập/chuyển hướng và dùng endpoint, SDK hoặc sandbox chính thức của nhà cung cấp.

## 4. Rà soát bảo mật trước khi dùng

- Source và các file dữ liệu có chứa credential thật (token/API key/SSH/worker), session đăng nhập và khóa chứng chỉ. Không đưa chúng vào issue, chat, log hoặc repo công khai.
- Vì các credential đã nằm trong source/config, coi chúng là đã lộ: thu hồi/rotate token bot, API key, credential SSH/worker và session liên quan; tạo thông tin mới qua nhà cung cấp tương ứng.
- Không cài profile có Root CA lạ trên iPhone. Root CA có thể cho phép thiết bị tin cậy chứng chỉ do bên giữ khóa CA phát hành. Chỉ dùng CA do tổ chức của bạn kiểm soát, có quy trình phân phối/thu hồi rõ ràng.
- Không sao chép `ca.key`, `server.key`, session/token JSON hoặc dữ liệu người dùng sang máy khác. Giữ bản sao lưu được mã hóa và giới hạn quyền đọc.
- `ctv_db.json` và `sources.json` hiện rỗng/không hợp lệ; sao lưu trước khi khởi tạo lại. Không dùng dữ liệu tài khoản thật trong kiểm thử.
- Kiểm thử an toàn nên dùng dữ liệu tổng hợp, tài khoản sandbox do bạn sở hữu và chặn outbound tới dịch vụ thật nếu không được cho phép.

## 5. Hướng hỗ trợ an toàn

Có thể xây dựng hướng dẫn triển khai cho một dịch vụ web/DoH độc lập thuộc quyền quản lý của bạn, hoặc giúp thay các luồng proxy/entitlement giả lập bằng API sandbox/chính thức. Khi đó cần xác định hostname và địa chỉ VPS, đồng thời xác nhận domain/API đích thuộc quyền kiểm soát của bạn.
