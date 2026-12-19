# SCRUM-59 · Đối soát Energy Baseline và chất lượng dữ liệu

**Lê Tiến Công · W8-DE · 18/12/2026 · Mã nguồn nền `54a36d7`**

Đã kiểm thử trên Docker Desktop với dữ liệu mô phỏng. Đèn đường và màn hình LED khớp 48/48 nhóm giờ. **Còn chờ kiểm tra DB trên Staging và xác nhận mốc bắt đầu Observation.** Chưa có kết luận về mức tiết kiệm điện thực tế.

## AT 07 · Điện năng theo từng loại tải

Trong ngày mẫu, một đèn và một màn hình gửi dữ liệu mỗi 60 giây. Kỳ đo theo UTC là `(2026-12-15 00:00, 2026-12-16 00:00]`. Mẫu đúng đầu giờ thuộc giờ vừa kết thúc. Sau khi làm mới thủ công các bảng tổng hợp giờ trong DB thử nghiệm, từng nhóm khớp với dữ liệu gốc.

| Dữ liệu theo giờ | Bản tin duy nhất / dự kiến | Biên nhận | Tổng kWh | Giờ khớp |
|---|---:|---:|---:|---:|
| [Đèn đường](evidence/baseline_lighting.csv) | 1.440 / 1.440 | 1.440 | 1,44 | 24/24 |
| [Màn hình LED](evidence/baseline_led.csv) | 1.440 / 1.440 | 1.440 | 2,88 | 24/24 |

Mỗi dòng CSV giữ mã đơn vị, địa điểm, thiết bị, loại tải và giờ UTC. Tổng Wh hợp lệ chia 1.000 cho ra kWh. Hai cột `measured_wh` và `estimated_wh` tách số đo và số ước tính. Giờ thiếu dữ liệu để trống, giờ đo được 0 giữ giá trị 0. Các mẫu mang nhãn `DEMO` và `NOT_VERIFIED`.

Khi có dữ liệu thật, cần duyệt nguồn đo, hiệu chuẩn, giờ vận hành, điều kiện thời tiết, mức chiếu sáng và cách xử lý kỳ thiếu. Chỉ tính tỷ lệ tiết kiệm chiếu sáng trên các kỳ so sánh được với mức nền dương, theo công thức `100 × (kWh nền chuẩn hóa − kWh quan sát) / kWh nền chuẩn hóa`. Báo cáo điện năng LED riêng.

## DAT 02/03 · Lưu trữ và chất lượng dữ liệu

| Phép kiểm tra | Kết quả trên DB thử nghiệm |
|---|---|
| Telemetry và biên nhận | Khớp 2.880/2.880 ID nguồn với biên nhận. Hai bảng telemetry có tổng cộng 2.880 dòng, không có dòng trùng. |
| Gửi lặp và xung đột | Bỏ qua 2/2 lần gửi lại cùng nội dung. Chuyển 1 bản tin dùng lại ID với nội dung khác vào hàng đợi lỗi (DLQ). |
| Lịch sử AI | Truy được bản tin nguồn của 4/4 cảnh báo F01–F04. Gửi lại F04 vẫn còn 4 dòng. Cảnh báo mẫu được ghi trực tiếp để kiểm tra lưu trữ. |
| Thiết bị mất liên lạc | Đúng 180 giây chưa đánh dấu stale. Tại 181 giây đã đánh dấu. Phân biệt thiết bị chưa từng gửi dữ liệu. |
| Công tơ | Thử bản tin trễ, sai thứ tự và đặt lại công tơ. Tách riêng 9 Wh ước tính ngoài kỳ baseline. |

[Chi tiết đối chứng trong summary.json](evidence/summary.json) và hai CSV đến từ lần chạy độc lập trên PostgreSQL 17.11 và TimescaleDB 2.32.0 với cùng bộ dữ liệu mẫu. Không cộng kết quả hai lần chạy. Cờ `REVIEW_GLOBAL_DLQ` xuất hiện do ca xung đột chủ động. Cần kiểm tra riêng các cờ nguồn đo, DLQ và thời hạn lưu trên DB thật. Bài thử này chưa đánh giá truyền MQTT hay chất lượng mô hình AI.

## Observation · Chạy thử lịch 30 ngày

Trong lần chạy `w8-lab-83269c30` trên Windows, 6/6 bài kiểm thử W8 đạt. Với đồng hồ mô phỏng, công cụ đã xuất 30 kỳ ngày và kiểm tra lại 30 lần, đối soát 86.400 bản tin duy nhất và 1.440/1.440 nhóm giờ. Tổng điện năng mô phỏng là 43,2 kWh đèn đường và 86,4 kWh LED, đã bao gồm ngày mẫu. Bảng tổng hợp giữ 60 dòng, mỗi ngày một dòng cho từng loại tải. Thử nghiệm này chưa xác nhận thời gian hoạt động liên tục trên Staging.

```text
PASS | synthetic fixture only | receipts 2880/2880 | energy 48/48 | AI rows 4/4
PASS | simulated calendar only | 30 first + 30 rechecks | 86400 rows
PASS | counter 9 Wh estimated | never seen, late, out-of-order, reset
```

<details>
<summary>Chạy lại trên PowerShell từ thư mục gốc của dự án</summary>

Mở Docker Desktop ở chế độ Linux. Các lệnh dưới đây dùng một DB tạm và xuất kết quả vào một thư mục mới trong `artifacts/`. Khi đã có môi trường Python và thư viện, có thể bỏ qua hai dòng đầu.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\src\ingestion\requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_w8_de.py" -v
.\.venv\Scripts\python.exe -X utf8 .\tools\data\w8\demo.py --replay-30
```

</details>

## Kiểm tra trước khi bắt đầu trên Staging

1. TL và DE xác nhận đúng phiên bản, container, thiết bị và chu kỳ gửi. Kiểm tra dữ liệu mới ở cả hai bảng telemetry và đối chiếu cảnh báo với nhật ký nguồn.
2. Chạy [công cụ chỉ đọc](../../tools/data/w8/observe.py) trên máy được cấp quyền. Kiểm tra các cờ trong `summary.json`, lịch tổng hợp, dung lượng, thời hạn lưu và khả năng khôi phục. Ghi lại kết quả trước khi xác nhận DB sẵn sàng.
3. Khi đã duyệt mốc bắt đầu UTC (T0), cấu hình [lịch đối soát](../../tools/data/w8/scheduled.sh) trên máy thu thập. Dịch vụ ingestion hiện có tiếp tục nhận dữ liệu. Việc đưa các tệp này lên GitHub không tự bật lịch.

<details>
<summary>Lệnh kiểm tra và cấu hình lịch trên Linux</summary>

Dùng tên container thực tế và tài khoản đọc đã cấp. Lệnh sau đọc 24 giờ trọn vẹn với ít nhất một giờ đệm. Giữ kết quả chi tiết ngoài kho mã nguồn.

```sh
umask 077
docker ps --format '{{.Names}}' | grep timescaledb
db=pccom-staging-timescaledb-1
printf 'Nhập tên tài khoản DB chỉ đọc rồi nhấn Enter\n'
read -r W8_USER
dest="$HOME/pccom-w8-private/check-$(date -u +%Y%m%dT%H%M%SZ)"
python3 tools/data/w8/observe.py check --container "$db" --user "$W8_USER" --out "$dest"
cat "$dest/report.md"
```

Thay tên container ví dụ nếu cần. Chế độ `check` mặc định dùng DB `pccom_staging`. Xuất được báo cáo vẫn cần đọc các cảnh báo trong đó.

Sau phê duyệt, khai báo các biến trong môi trường chạy lịch. Dùng `W8_START` là T0 tròn giờ UTC theo dạng `YYYY-MM-DDTHH:00:00Z`, `W8_RELEASE` là bản phát hành, `W8_APPROVAL` là mã phê duyệt, `W8_CONTAINER` là tên container, `W8_USER` là tài khoản đọc và `W8_OUT` là đường dẫn tuyệt đối tới thư mục lưu riêng. Trên máy có Python 3.11+ và `flock`, đặt cron chạy `/bin/sh /duong-dan-du-an/tools/data/w8/scheduled.sh` vào phút 35 mỗi giờ, thay đường dẫn bằng đường dẫn thực.

Bản chụp trước T0 nằm ngoài tổng. Sau mỗi kỳ, công cụ đợi 30 phút rồi xuất và kiểm tra lại sau 24 giờ. Giữ lịch thêm một ngày để kiểm tra lại kỳ cuối. Khi đủ 30/30 lần kiểm tra lại, đối chiếu 60 dòng trong `progress.csv` và dừng lịch riêng. Nếu có gián đoạn, ghi nhận sự cố và chạy lại cùng kế hoạch để xuất các kỳ còn thiếu từ dữ liệu còn lưu.

</details>
