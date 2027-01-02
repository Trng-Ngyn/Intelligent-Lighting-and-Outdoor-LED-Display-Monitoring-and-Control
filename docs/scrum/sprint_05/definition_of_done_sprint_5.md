# Definition of Done (DoD) – Sprint 5

* **Chịu trách nhiệm:** Lê Hoàng Thanh (`thanhlh05`) – Scrum Master
* **Áp dụng:** Sprint 5 (Tuần 9 & 10) – Observation 30 Ngày & Gate G3
* **Ngày cập nhật:** 21/12/2026

## 1. Definition of Done chung (áp dụng mọi ticket)

Một ticket chỉ được kéo sang trạng thái **Done** khi thỏa mãn đầy đủ:

* [ ] Code sạch, tuân thủ quy chuẩn đặt tên, có comment rõ ràng cho logic phức tạp.
* [ ] Đã chạy thử nghiệm trên máy / giả lập / phần cứng thật / sa bàn (nếu liên quan), không còn lỗi runtime/compile.
* [ ] Được ít nhất 1 thành viên (hoặc TL / PO) review và phê duyệt.
* [ ] Tài liệu liên quan (README, báo cáo, schema, biên bản đo) đã được cập nhật.
* [ ] Commit message chứa mã Jira (ví dụ: `docs(qa): update HIL report [SCRUM-83]`).
* [ ] Tương thích CI/CD, không làm hỏng nhánh `main`.
* [ ] Trạng thái Jira và thời gian làm việc được cập nhật đúng ngày thực tế.

## 2. DoD bổ sung riêng cho Sprint 5 – Observation 30 ngày & Gate G3

Vì Sprint 5 tập trung vào vận hành quan sát dài hạn + hoàn tất HIL + sa bàn Demo + chuẩn bị hồ sơ Gate G3, mỗi sản phẩm phải đạt thêm:

* [ ] Có bằng chứng chạy ổn định trên sa bàn thực tế hoặc Cloud Staging đóng băng (log, ảnh, video, số liệu đo).
* [ ] Các chỉ số Observation (uptime $\ge 99.5\%$, HIL latency, Offline/Reconnect) được ghi nhận theo AT 02, AT 03, AT 04, AT 05, AT 06, AT 07, AT 08.
* [ ] Sa bàn (ESP32 + cảm biến + MAX7219 + đèn) phản hồi đúng khi có sự kiện (xe qua, thay đổi ánh sáng, lệnh từ Cloud).
* [ ] Được đưa vào Defect Register và Ma trận RTM (nếu liên quan).
* [ ] PO chấp nhận theo Acceptance Criteria của ticket.

## 3. Tiêu chí hoàn thành theo nhóm công việc chính

| Nhóm / Ticket tiêu biểu | Người nhận chính | Tiêu chí hoàn thành chính |
| :--- | :--- | :--- |
| **PO (SCRUM-64)** | Trần Đình Trọng | Observation 30 ngày được khởi động; Demo chính thức với PCCOM & GVHD đã tổ chức; khung hồ sơ Gate G3 được cập nhật. |
| **SM (SCRUM-65 + W10-SM)** | Lê Hoàng Thanh | Biên bản Planning 5 + DoD Sprint 5 đã lưu; Daily Scrum 100% thành viên; Burndown Chart được theo dõi; Biên bản Review & Retro sẵn sàng. |
| **TL (SCRUM-66)** | Trần Nhật Hào | Cloud Staging đóng băng chạy liên tục $\ge 99.5\%$; backup tự động hoạt động; log uptime đầy đủ. |
| **IoT (SCRUM-67 và tương đương)** | Kiệt / Vượng | Sa bàn lắp đặt hoàn chỉnh (ESP32 + BH1750 + Hall A3144 + MAX7219); xe đi qua cảm biến báo đúng; LED hiển thị cảnh báo từ Cloud. |
| **QA (SCRUM-83)** | Nguyễn Đại Phước | Báo cáo HIL (AT 02, AT 04, AT 05) hoàn tất; Defect Register & RTM cập nhật; đủ bằng chứng đóng các ticket tồn. |
| **Các vai trò khác (BE/FE/DE/ML)** | Các thành viên | Hỗ trợ ổn định luồng dữ liệu, AI, Frontend phục vụ Observation và Demo. |

## 4. Quy chế họp & cập nhật

* **Daily Scrum:** Trả lời 3 câu hỏi mỗi ngày.
* **Cập nhật Jira:** Trước **23:59** hàng ngày.
* **Burndown Chart:** SM cập nhật và cảnh báo sớm nếu có nguy cơ lệch tiến độ.