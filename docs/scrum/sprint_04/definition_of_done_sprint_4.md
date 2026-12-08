# Definition of Done (DoD) – Sprint 4

* **Chịu trách nhiệm:** Lê Hoàng Thanh (`thanhlh05`) – Scrum Master
* **Áp dụng:** Sprint 4 (Tuần 7 & 8) – Gate G3 System Readiness & LED Workflow
* **Ngày cập nhật:** 07/12/2026

---

## 1. Definition of Done chung (áp dụng mọi ticket)

Một ticket chỉ được kéo sang trạng thái **Done** khi thỏa mãn đầy đủ các tiêu chí sau:

- [ ] Code sạch, tuân thủ quy chuẩn đặt tên, có comment rõ ràng cho logic phức tạp.
- [ ] Đã chạy thử nghiệm trên máy / giả lập / phần cứng thật (nếu liên quan), không còn lỗi runtime/compile.
- [ ] Được ít nhất 1 thành viên (hoặc TL / PO) review và phê duyệt.
- [ ] Tài liệu liên quan (README, đặc tả, schema, báo cáo) đã được cập nhật.
- [ ] Commit message chứa mã Jira (ví dụ: `feat(qa): complete HIL report [SCRUM-63]`).
- [ ] Tương thích CI/CD, không làm hỏng nhánh `main`.
- [ ] Trạng thái Jira và thời gian làm việc (worklog) được cập nhật đúng ngày thực tế.

---

## 2. DoD bổ sung riêng cho Sprint 3 – Gate G2 (tích hợp phần cứng)

Vì Sprint 4 tập trung vào LED Workflow + hoàn tất HIL End-to-End + sẵn sàng nghiệm thu Gate G3, mỗi sản phẩm phải đạt thêm:

- [ ] Có bằng chứng chạy trên phần cứng thật hoặc môi trường Staging (log, ảnh chụp, video, số liệu đo).
- [ ] Luồng duyệt – phát nội dung LED (`Author -> Approver -> Publisher`) hoạt động đúng phân quyền, có hash, hết hạn và rollback.
- [ ] HIL Test End-to-End đạt độ trễ điều khiển dưới 1.5s (cục bộ) và dưới 5s (ACK WAN) theo AT 02.
- [ ] Được đưa vào ma trận RTM và Defect Register (nếu liên quan).
- [ ] Các chỉ số SLA cốt lõi được đo và ghi nhận đầy đủ.
- [ ] PO chấp nhận theo Acceptance Criteria của ticket.

---

## 3. Tiêu chí hoàn thành theo từng ticket Sprint 3

| Nhóm / Ticket tiêu biểu | Người nhận chính | Tiêu chí hoàn thành chính |
| :--- | :--- | :--- |
| PO (SCRUM-44 và tương đương) | Trần Đình Trọng | Biên bản Gate G2 hoàn tất; Sprint 4 được kích hoạt; kịch bản Demo tổng hợp được thông qua |
| SM (W7-SM & W8-SM) | Lê Hoàng Thanh | Biên bản Planning 4 + DoD Sprint 4 đã push; 100% thành viên cập nhật Daily đúng hạn; Biên bản Review 4 & Retro 4 được lưu trên `main` |
| IoT (tiếp tục SCRUM-28 / 38) | Nguyễn Tấn Vượng + Kiệt | Đèn LED thật phản hồi mượt theo lệnh; Thermal Derating & Offline Fallback kích hoạt đúng; có biên bản đo kiểm |
| QA (SCRUM-43 + SCRUM-63) | Nguyễn Đại Phước | HIL End-to-End hoàn tất; 30 test cases LED Workflow (AT 04) PASS; Defect Register không còn Severity 1/2; Báo cáo Gate G3 sẵn sàng |
| BE / FE / DE / ML / TL | Các thành viên tương ứng | API LED Workflow, Frontend quản lý nội dung, Ingestion ổn định, AI tích hợp Staging (nếu còn), hạ tầng giám sát hoạt động tốt |

---

## 4. Quy chế họp & cập nhật (giữ nguyên + điều chỉnh nhẹ)

* **Daily Scrum:** Trả lời 3 câu hỏi mỗi ngày.
* **Cập nhật Jira:** Hoàn tất trước 23:59 hàng ngày.
* **Burndown Chart:** SM cập nhật và cảnh báo sớm nếu có dấu hiệu lệch tiến độ.
