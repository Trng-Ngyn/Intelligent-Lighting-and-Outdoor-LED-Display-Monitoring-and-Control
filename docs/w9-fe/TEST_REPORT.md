# W9-FE · Kiểm thử Web Operations Console

**26/12/2026 · Kiểm thử cục bộ đạt. Cần xác nhận trên Staging và ghi nhận PR đã merge.**

Mã gốc của nhóm là [main tại bcb4e1e](https://github.com/Trng-Ngyn/Intelligent-Lighting-and-Outdoor-LED-Display-Monitoring-and-Control/commit/bcb4e1e5f624ffddccc08ac81c8a1738ca50ef50). Thư mục FE ở commit này còn phiên bản trước SCRUM-61. Bản W9 tích hợp các thay đổi W8 của Bắc cho LED, xác thực hai lớp, kiểm toán, phiên đăng nhập và tệp khóa phụ thuộc. `deploy/staging/Dockerfile.web` lấy ứng dụng tại `src/frontend/pccom-frontend`. Cần build lại dịch vụ web để kiểm tra đúng bản. Ứng dụng React riêng ở gốc repo và các dịch vụ xử lý dữ liệu được giữ nguyên.

## Kết quả và minh chứng

| Kiểm tra | Kết quả | Tệp đối chiếu |
| --- | --- | --- |
| Cài sạch, TypeScript và Vite | Đạt. Build production hoàn tất. | [Frontend](evidence/frontend.txt) |
| Kiểm thử logic và API client | 19/19 đạt, 0 bỏ qua. | [Frontend](evidence/frontend.txt) |
| Playwright trên Chromium | 13/13 đạt, gồm một kịch bản quét axe trên 13 trạng thái giao diện. | [Trình duyệt](evidence/browser.txt) |
| FastAPI và PostgreSQL tạm | 3/3 bài kiểm thử API đạt. Kịch bản trình duyệt tích hợp đạt với 103 phản hồi API, 0 lỗi trang, console hoặc HTTP từ 400 trở lên. | [Tích hợp](evidence/integration.txt) |
| Đầu vào Dockerfile.web | Build riêng với bộ tệp được sao chép ở tầng Node. Toàn bộ tệp trong hai thư mục `dist` trùng khớp từng byte. | [Tích hợp](evidence/integration.txt) |
| Các bước kiểm tra của repo chạy cục bộ | 333 đạt, 25 bỏ qua trong 358 bài. Kiểm tra cú pháp JSON, phụ thuộc và lint đều đạt. | [Kiểm tra repo](evidence/repository.txt) |

Số phản hồi API có thể thay đổi theo thời điểm truy vấn định kỳ. Môi trường gồm Node.js 24.24.0, npm 11.21.3, TypeScript 5.7.3, Vite 6.4.6, Python 3.12.16, Playwright 1.62.0, Chromium 158.0.8127.0 và axe-core 4.11.4. Workflow GitHub dùng Python 3.11. Kết quả cục bộ chưa xác nhận trạng thái Actions của PR.

Npm cảnh báo Recharts 2.15.4 đã ngừng được duy trì, cấu hình proxy của máy và chính sách script cài đặt esbuild. Bản W9 giữ phiên bản biểu đồ hiện có. Pytest cảnh báo về thư viện phụ thuộc và thư mục chạy tạm. Các tệp minh chứng trích phần kết quả từng lệnh.

## Phạm vi RFP

Section 8, trang 10, đặt các luồng nghiệp vụ cần nghiệm thu. Yêu cầu điều hướng bàn phím, tiêu điểm rõ, nhãn chữ và công bố phạm vi kiểm thử nằm tại **Annex D, NFR 01, trang 26**, dòng *Latency and accessibility*.

| Luồng | Hành vi được kiểm tra | Giới hạn |
| --- | --- | --- |
| Sa bàn và GIS · AT 03 | Phân biệt thiết bị chưa có bản tin, đã mất kết nối, đang hoạt động và có lỗi. Bộ lọc, bảng thay thế bản đồ, liên kết đúng đèn và mã cảnh báo F01–F04. | Không suy ra độ đầy đủ 30 ngày. Bản đồ kiểm thử dùng lớp nền thay thế, tọa độ lấy từ dữ liệu thử. |
| Dimming · AT 01, AT 02 | Dùng phím mũi tên đổi mức, hủy xác nhận, khóa thao tác khi mất API. Giữ trạng thái lần đọc trước và chiếu quyền theo site. | Chưa đo ACK, độ trễ thiết bị hoặc độ sáng tại sa bàn. |
| Năng lượng · AT 07 | Lọc theo đèn, 1/6/24 giờ, kW và kWh. Thiếu chỉ số khác với số 0 đo được. Có bảng dữ liệu và mốc UTC+7. | Chỉ phản ánh số đo API trả về. Chưa đo tiết kiệm so với mức nền. |
| LED · AT 04 | Tạo, đổi thứ tự, xem ảnh, xem video WebM, xử lý lỗi tải, gửi duyệt, từ chối, chỉnh sửa, duyệt độc lập, lập lịch, thu hồi. | Chưa kiểm chứng lịch phát trên LED vật lý hoặc khả năng giải mã của từng máy. |
| Khẩn cấp | Banner chỉ đến đúng khu vực, xử lý lỗi kết nối, chờ máy chủ xác nhận hết hạn. Hộp thoại giữ Tab, trả tiêu điểm và báo trường sai. Tích hợp kiểm tra TOTP, người thứ hai xác nhận, hủy và xem nhật ký. | Lệnh có hiệu lực trên API chưa chứng minh màn hình đích đã hiển thị. |
| Hiển thị khi cập nhật | Mô phỏng 50 đèn và 2 LED qua 3 lượt đổi trạng thái. Kiểm tra cùng đối tượng bản đồ, vị trí cuộn và tiêu điểm trên nút làm mới. | Chưa đo FPS hoặc hiệu năng phần cứng tại buổi demo. |

**Bàn phím và trợ năng.** Dùng Tab, Shift+Tab, Enter, Space, Escape và phím mũi tên. Kiểm tra liên kết bỏ qua điều hướng, vị trí tiêu điểm sau chuyển trang, viền focus, bảng cuộn, nhãn và mô tả lỗi. Quét axe với nhóm quy tắc `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `wcag22aa` trên đăng nhập, chín trang, hộp thoại phát, trạng thái lệnh đang hoạt động và hộp thoại hủy. Không ghi nhận vi phạm tự động trong phạm vi đó. Chưa kiểm thử với trình đọc màn hình thật hoặc chứng nhận tuân thủ toàn bộ WCAG.

**Bố cục.** Đã sửa lỗi trang GIS cuộn ngang khi nhãn ẩn của liên kết đi ra ngoài bảng. Đã chạy lại tại 320, 390, 1024 và 1440 px với tùy chọn giảm chuyển động, cảnh báo dài 200 ký tự và 5 màn hình chính. Bảng rộng cuộn trong vùng riêng.

**Dữ liệu trước Observation.** Kiểm thử dựng lại tình huống ba thiết bị DEMO chưa gửi bản tin. UI không tăng bộ đếm mất kết nối cho trường hợp này, không hiển thị 0 kWh thay dữ liệu thiếu. API hiện có thể thiếu cờ `is_demo`. Khi đó UI nhận diện bộ W5 qua model `W5-TEST` và tiền tố vị trí `DEMO · `. Cần đối chiếu danh sách đăng ký để nhận diện thiết bị thật.

**Cách tính điện năng.** Truy vấn `operations-series` lấy dữ liệu đèn đường, theo thời gian nguồn. Cửa sổ gồm hai khoảng biên có thể chưa đủ phút. Với 1 giờ ở bước 60 giây có thể thấy 61 mốc, với 6 và 24 giờ ở bước 300 giây có 73 và 289 mốc. Tỷ số trên biểu đồ đếm khoảng có số đo bất kỳ, không phải tỷ lệ bản tin của AT 03. Các khoảng trống giữ nguyên. Tổng cộng theo `energy_interval_wh` do API trả về sau khi đổi sang kWh. Chất lượng và độ đầy đủ vẫn cần kiểm tra bằng công cụ Observation của DE.

## Cách chạy lại

Từ gốc repo trong bản sao sạch, dùng Node.js 24 và Chromium tương thích. Nếu có Chromium, đặt biến môi trường `CHROMIUM_PATH` đến tệp thực thi và bỏ bước tải trình duyệt.

```sh
cd src/frontend/pccom-frontend
npm ci
npm run typecheck
npm test
npx playwright install chromium
npm run test:ui
```

Lệnh cuối build và chạy bản preview trên cổng 4189. Các bài ở `tests/ui` dùng dữ liệu riêng trong trình duyệt và chặn thao tác ghi vào API nghiệp vụ. Dùng cấu hình mặc định, không nạp tệp môi trường của Staging.

Để thử luồng tích hợp sau khi build, dùng Linux hoặc WSL với tài khoản người dùng thông thường. Chạy từ gốc repo trong môi trường thử riêng.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-native-test.txt playwright==1.62.0
.venv/bin/python -m pytest -q tests/w5/test_w7_staging_api.py
RUN_W8_FE=1 .venv/bin/python -m pytest -q -s tests/w5/test_w8_fe_browser.py
```

Bài tích hợp dùng lại bộ thử W8 với bản build W9. PostgreSQL tạm dùng hàm SQL tương đương cho khâu chia khoảng. Tắt bộ gửi MQTT trong bài trình duyệt. Chưa chạy TimescaleDB thực, Docker Engine, Nginx với TLS trên Azure hoặc gửi lệnh tới thiết bị thật.

## Checklist bàn giao cho Bắc và QA

- [ ] Xác nhận nhánh, mã commit đã triển khai và thời điểm demo cùng Hào. Nếu Observation đã bắt đầu, thống nhất cửa sổ thay đổi trước khi thay bản web.
- [ ] Mở trang HTTPS, thử tải lại đường dẫn GIS, kiểm tra lớp nền và đối chiếu số đèn, LED, thời điểm cuối, mã lỗi với API và thiết bị thật. Xác nhận đúng nguồn DEMO hoặc thực tế.
- [ ] Dùng bàn phím từ đăng nhập qua GIS, điều khiển, bảng năng lượng, LED và khẩn cấp. Kiểm tra viền focus khi có banner, nhãn đọc bằng NVDA hoặc VoiceOver và màn chiếu thực.
- [ ] Đối soát kWh cùng DE, kiểm tra ảnh và video của nhóm. Chỉ thử ghi đè, hủy và khôi phục trên đích thử được phép. Ghi nhận ACK và hình ảnh thực tế riêng.
- [ ] Ghi trình duyệt, màn hình, thời gian, kết quả, lỗi còn mở, link PR, CI và SHA đã merge vào main. Loại thông tin đăng nhập và bí mật khỏi minh chứng.
