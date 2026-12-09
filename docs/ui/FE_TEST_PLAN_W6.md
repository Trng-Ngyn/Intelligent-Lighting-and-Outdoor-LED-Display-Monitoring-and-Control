# Kế hoạch kiểm thử giao diện Web Operations Console (W6, Gate G2)

Dùng cho buổi phối hợp kiểm thử với Backend/IoT/ML. Cột **Kết quả** để trống, điền Đạt / Không đạt / Chặn (kèm ghi chú) khi chạy thật trên Staging.

**Chuẩn bị:** backend Staging đang chạy, migration 001 + 002 đã áp dụng, có dữ liệu đèn Pilot (tọa độ + telemetry), `.env` frontend trỏ đúng backend, tài khoản role ADMIN hoặc OPERATOR và một tài khoản không có quyền điều khiển (nếu có).
**Chạy trước:** `npm run build` phải thành công.

| ID | Hạng mục | Các bước | Kết quả mong đợi | Phụ thuộc | Kết quả |
| --- | --- | --- | --- | --- | --- |
| TC-01 | Đăng nhập | Nhập đúng tài khoản | Vào Console, góc trên hiện "● API Staging" | Backend | |
| TC-02 | Đăng nhập sai | Nhập sai mật khẩu | Hiện thông báo lỗi `HTTP 401 · …`, vẫn ở màn hình đăng nhập, không bị vòng lặp | Backend | |
| TC-03 | Hết phiên | Để phiên mở quá 30 phút rồi thao tác | Tự làm mới token, không mất dữ liệu. Nếu refresh hỏng thì về đăng nhập kèm thông báo hết hạn | Backend | |
| TC-04 | Dữ liệu thật, không mock | Mở Tổng quan, so số "Tổng cột đèn" với số bản ghi của `/assets` | Khớp. Dừng backend thì UI báo lỗi/khóa điều khiển, không hiển thị số cũ như dữ liệu mới | Backend, DB | |
| TC-05 | Marker bản đồ | Mở Bản đồ GIS | Số marker bằng số đèn có tọa độ ("x/y có tọa độ" ở chú thích). Vị trí đúng thực địa | Dữ liệu tọa độ | |
| TC-06 | Màu trạng thái | Đối chiếu từng màu với cột Trạng thái | Xanh = Online, đỏ = Lỗi, xám = Mất kết nối | Backend | |
| TC-07 | Cập nhật trạng thái thời gian thực | Làm một đèn đổi trạng thái (tắt thiết bị/simulator hoặc đổi dữ liệu telemetry) | Trong ≤ 10 giây màu marker đổi và có dòng mới ở "Thay đổi trạng thái gần đây" | IoT/DB | |
| TC-08 | Từ bản đồ sang điều khiển | Bấm marker, chọn "Điều khiển độ sáng →" | Trang Điều khiển mở với đúng cột đèn đã được chọn | | |
| TC-09 | Dimming một đèn | Chọn đèn Online, kéo thanh trượt (hoặc bấm mức nhanh), Áp dụng, xác nhận | HTTP 202, hiện `command_id`, trạng thái lệnh được tra cứu và cập nhật | Backend, MQTT | |
| TC-10 | Dimming theo nhóm | Tab "Nhóm theo mạch / site", chọn nhóm, Áp dụng | Mỗi đèn Online nhận một lệnh riêng; đèn Lỗi/Mất kết nối bị bỏ qua và ghi rõ số lượng | Backend, MQTT | |
| TC-11 | Độ sáng đèn thật đổi | Sau TC-09, quan sát đèn và `/assets` | **Đèn thật đổi độ sáng; command chuyển `executed`/`verified`; telemetry mới khớp mức yêu cầu.** Đây là tiêu chí G2 | **IoT phải hỗ trợ topic `commands/v1/…/dim`** | |
| TC-12 | Phân quyền | Đăng nhập tài khoản không có OPERATOR/ADMIN | Thanh trượt và nút Áp dụng bị khóa, có thông báo thiếu quyền | Backend | |
| TC-13 | Khóa khi mất đồng bộ | Dừng backend khi đang ở trang Điều khiển | Sau tối đa 15 giây hiện "chưa được cập nhật", khóa gửi lệnh | | |
| TC-14 | Biểu đồ năng lượng | Mở Giám sát năng lượng, chọn "Tất cả đèn", đổi khoảng 1h/24h | Biểu đồ kW/kWh hiển thị, **không lỗi 422**. Số liệu khớp truy vấn TimescaleDB do Data Engineering cung cấp | Backend, DB | |
| TC-15 | Cảnh báo, chưa có API | Mở Cảnh báo AI khi backend chưa có `/api/v1/alerts` | Thông báo "chưa có API cảnh báo AI", bốn thẻ F01–F04 hiện "—", không có dòng dữ liệu nào, không polling lặp | (hiện tại) | |
| TC-16 | Cảnh báo, có API | Khi backend có API: mở Cảnh báo AI | Đếm đúng theo F01–F04, bảng hiện mã đèn/vị trí, mức độ, độ tin cậy, mô hình; huy hiệu số trên menu; vòng cam trên marker | **Backend + ML** | |
| TC-17 | Lọc cảnh báo | Đổi bộ lọc Đang hiệu lực / Đã xử lý / Tất cả, loại lỗi, ô tìm kiếm | Danh sách và bộ đếm "x/y cảnh báo" đúng | TC-16 | |
| TC-18 | Mã lỗi lạ | Backend trả `fault_code` ngoài F01–F04 | Hiển thị nguyên văn kèm "ngoài danh mục", không làm hỏng trang | TC-16 | |
| TC-19 | Kích thước màn hình | Thu cửa sổ về ~375 px và ~1280 px | Không vỡ bố cục, bảng cuộn ngang trong khung | | |
| TC-20 | Console trình duyệt | Mở DevTools khi thao tác các mục trên | Không có lỗi đỏ ngoài các lỗi HTTP đã dự kiến | | |

**Quy ước báo lỗi:** ghi ID test, ảnh chụp màn hình, dòng thông báo `HTTP xxx · …` trên giao diện, và log backend cùng thời điểm.
