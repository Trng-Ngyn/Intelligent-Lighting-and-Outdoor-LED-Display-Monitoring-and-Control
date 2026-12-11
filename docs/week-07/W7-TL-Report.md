# [W7-TL] Báo cáo triển khai Cloud Staging

## 1. Thông tin nhiệm vụ

- Jira: SCRUM-46.
- Vai trò: Technical Lead & DevOps.
- Tuần thực hiện: Week 07.
- Thời gian cập nhật: 11/12/2026.
- Nhiệm vụ: Vận hành Cloud Staging 24/7,
  tối ưu TLS/Docker Compose và hỗ trợ LED Workflow.

## 2. Công việc đã thực hiện

- Triển khai Cloud Staging trên Microsoft Azure.
- Chuyển môi trường chạy từ laptop sang Ubuntu Server.
- Cấu hình Docker Engine và Docker Compose.
- Duy trì 15 container hoạt động ở trạng thái ổn định.
- Cấu hình HTTPS/TLS và MQTT mTLS.
- Kiểm tra MQTT certificate authentication và ACL.
- Sửa cấu hình Docker Socket Proxy phục vụ Alloy.
- Cấu hình persistent storage cho LED media.
- Kiểm tra khả năng lưu trữ qua lần tạo lại container.
- Khắc phục lỗi build TypeScript.
- Cấu hình systemd tự động khởi động Cloud Staging.
- Kiểm tra hoạt động sau khi reboot máy chủ.
- Kiểm tra Cloud Staging khi laptop tắt.
- Thiết lập giám sát uptime khoảng mỗi phút.
- Kiểm tra Grafana, Prometheus và Loki.

## 3. Tích hợp SCRUM-50

Backend SCRUM-50 do thành viên Backend phát triển.

Technical Lead thực hiện rà soát, build, kiểm thử,
tích hợp và triển khai lên Cloud Staging.

- PR: #28.
- Branch: SCRUM50.
- Commit: 8747902.
- GitHub Actions của PR #28: PASS tại thời điểm kiểm tra.

Đã thực hiện:

- Build backend riêng biệt.
- Tạo môi trường kiểm thử cách ly.
- Kiểm thử LED approval workflow.
- Kiểm thử chống tự phê duyệt nội dung.
- Kiểm thử Emergency Broadcast với TOTP.
- Kiểm thử tự động hết hạn và khôi phục playlist.
- Kiểm thử MQTT dimming E2E với thiết bị mô phỏng.
- Kiểm tra audit hash chain với 22 audit events.
- Sao lưu source, runtime, database và LED storage.
- Kiểm thử phục hồi TimescaleDB.
- Kiểm thử migration 005 và chạy lại migration.
- Nâng cấp MQTT ACL và MFA secret.
- Giữ nguyên TLS CA và signing secret hiện có.
- Triển khai SCRUM-50 lên Cloud Staging chính.

Kết quả: W7 STAGING ACCEPTANCE PASS trong môi trường
kiểm thử cách ly và DEPLOYMENT PASS trên Staging chính.

## 4. Kết quả kiểm thử

| Hạng mục | Kết quả |
|---|---|
| Cloud hoạt động độc lập với laptop | PASS |
| Tự khởi động sau reboot | PASS |
| HTTPS TLS | PASS |
| MQTT mTLS | PASS |
| MQTT ACL negative test ban đầu | PASS |
| LED storage persistence | PASS |
| Database backup và restore | PASS |
| Database migration 005 | PASS |
| Migration re-run | PASS |
| LED approval workflow mô phỏng | PASS |
| Emergency Broadcast 2FA mô phỏng | PASS |
| MQTT dimming E2E mô phỏng | PASS |
| Audit hash chain | PASS |
| Backend SCRUM-50 deployment | PASS |
| Grafana và Prometheus | PASS |
| Loki readiness cuối cùng | HTTP 200 |
| Loki query | PASS |

Database nguồn và database phục hồi có 3 assets,
2 hypertables và chưa có bản ghi telemetry thực tế.

## 5. Thống kê vận hành

Tại thời điểm 13:12 ngày 11/12/2026 (UTC+7):

- Tổng số lần kiểm tra: 940.
- PASS: 939.
- FAIL: 1.
- Tỷ lệ mẫu PASS: 99.89%.

Một mẫu FAIL xuất hiện trong thời gian nâng cấp SCRUM-50.

Thời gian bảo trì:

- Bắt đầu: 13:09:44.
- Kết thúc: 13:10:26.
- Tổng thời gian bảo trì: 42 giây.

Hệ thống ghi nhận PASS trở lại lúc 13:11:15.

Thời gian bảo trì không đồng nghĩa với thời gian
downtime chính xác. Tỷ lệ mẫu PASS không phải tỷ lệ
uptime liên tục được đo chính xác.

Tài nguyên sau triển khai:

- RAM sử dụng: khoảng 1.5/3.8 GiB.
- RAM khả dụng: khoảng 2.2 GiB.
- Ổ đĩa còn trống: khoảng 49 GB.

## 6. Hạn chế và công việc còn lại

- Tiếp tục theo dõi đủ 168 giờ.
- Phối hợp kiểm thử ESP32 thật.
- Phối hợp tích hợp Frontend LED với Backend mới.
- Kiểm thử upload và playback media thực tế.
- Theo dõi cảnh báo unexpected EOF của Alloy.
- Rà soát các PR còn mở và lịch sử CI chưa đạt.
- Hoàn thiện kiểm thử các script đã chuẩn hóa để nộp.

Không tuyên bố toàn bộ PR lịch sử đều PASS.

## 7. Kết luận

Phần triển khai hạ tầng Cloud Staging và tích hợp
Backend SCRUM-50 đã được thực hiện thành công.

Hệ thống được cấu hình hoạt động độc lập với laptop,
tự khởi động sau reboot và tiếp tục ghi nhận uptime.

Nghiệm thu đầy đủ vẫn phụ thuộc vào thời gian theo dõi,
thiết bị thật và tích hợp Frontend LED của các thành viên.
