# Kết quả kiểm thử W6-ML

## Bản W6-ML-Giam-Do-Tre

Lượt Windows với bản trước đã qua F01–F04 và đạt accuracy 100% trên 500 mẫu demo. Batch đầu mất 155,81 ms qua HTTP. Trong đó hàm inference mất 149,70 ms và toàn bộ API mất 154,10 ms. Chín batch còn lại đạt ngưỡng.

Bản này chuẩn bị bảng độ sâu của các lá trong 200 cây Isolation Forest khi nạp model. Khi nhận batch, dịch vụ dùng phép duyệt cây của scikit-learn và các tham số đã huấn luyện để tính điểm. Đối chiếu 500 mẫu AT 06 và 16.800 mẫu W3 cho thấy điểm Isolation Forest trùng từng mẫu với pipeline gốc. Qua 70 lượt đo cùng batch 50 trên Linux, trung vị thời gian xử lý model giảm từ 11,17 ms xuống 2,70 ms.

Hai lượt HTTP trên Linux giới hạn tiến trình vào một CPU đều đạt trên 500 mẫu demo AT 06. Batch chậm nhất lần đầu là 9,56 ms và lần sau là 8,63 ms. Cả hai lượt tính batch dự đoán đầu tiên. [Lần đầu](w6-fast-verification/single-cpu-first.json) · [Lần đo lại](w6-fast-verification/single-cpu-repeat.json)

Kiểm thử tích hợp trên Linux chạy đủ F01–F04 qua MQTT, AI, Backend và Web. F04 chờ đủ 180 giây. Sau F04, cả 10 batch 50 đạt ngưỡng, batch đầu cũng là batch chậm nhất ở 15,09 ms. Accuracy mã lỗi đạt 100% trên 500 mẫu AT 06. Lượt kiểm tra tương thích W3 đạt accuracy 95,04% trên 16.800 mẫu, batch chậm nhất 10,95 ms trong 336 batch. [Log tích hợp](w6-fast-verification/end-to-end.txt) · [Benchmark AT 06](w6-fast-verification/w6_api_evaluation.json) · [Benchmark W3](w6-fast-verification/w3-compatibility.json)

Đã chạy lại 23 test AI, 15 test Backend W5, 285 test offline và build Web. Docker Compose 5.7.1 xác thực cấu hình demo chính và cấu hình khôi phục sau khi giải nén. Bản này cần xác nhận trên Docker Desktop Windows và Staging thật. [Hướng dẫn Windows](../W6-HUONG-DAN.md#windows-từ-cmd)

## Bản W6-ML-Toi-Uu-Do-Tre

Lượt Docker Desktop Windows trên bản trước đã build và chạy đủ F01–F04. Accuracy AT 06 là 100% trên 500 mẫu demo. Batch đầu mất 355,953 ms. Chín batch sau lần lượt là 28,586, 25,576, 25,351, 30,368, 25,018, 23,719, 24,604, 25,073 và 29,262 ms. Log lúc đó chỉ ghi tổng HTTP nên chưa xác định được độ trễ nằm ở phía AI hay phần còn lại của request.

Bản này chuẩn bị graph Autoencoder và đường xử lý của batch 50 trước khi API báo sẵn sàng. Client benchmark mở kết nối dùng lại, gọi `GET /health`, lưu số đo đó riêng rồi ghi cả 10 request dự đoán, tính từ batch đầu. Báo cáo bổ sung thời gian xử lý trong API và trong hàm inference. Điều kiện latency vẫn là tổng thời gian HTTP nhỏ hơn 150 ms cho từng batch. Bài kiểm tra tạo độ trễ có chủ đích ở batch đầu đã xác nhận báo cáo giữ đủ 10 batch và trả lỗi khi batch đầu vượt ngưỡng.

Đã chạy lại 21 test AI, 15 test Backend W5, 285 test offline có bật characterization và build Web. Đối chiếu Autoencoder cũ với graph mới trên 500 mẫu AT 06 và 16.800 mẫu W3 cho thấy các cờ theo ngưỡng giữ nguyên. Một graph xử lý các batch khác kích thước.

| Lượt đo với bản tối ưu trên Linux | Batch đủ 50 mẫu | Batch đầu | Batch chậm nhất | Accuracy mã lỗi |
|---|---:|---:|---:|---:|
| API vừa khởi động | 10 | 29,02 ms | 48,17 ms | 100,00% |
| Đo lại trên cùng API | 10 | 47,62 ms | 47,62 ms | 100,00% |
| Luồng tích hợp chạy đủ F01–F04 trước benchmark | 10 | 36,76 ms | 41,88 ms | 100,00% |

Ba lượt dùng cùng 500 mẫu demo AT 06. Ở lượt tích hợp, F04 xuất hiện sau khi chờ đủ 180 giây. Backend ghi đủ bốn mã vào PostgreSQL/TimescaleDB. Chromium đăng nhập qua Nginx và hiển thị đủ bốn cảnh báo từ dữ liệu đã ghi của lượt này. [Benchmark tích hợp](w6-latency-verification/w6_api_evaluation.json) · [Log F01–F04](w6-latency-verification/alert-smoke.txt) · [Kiểm tra Web](w6-latency-verification/web.txt)

Các lượt chẩn đoán trước bản cuối giữ số đo 258,24 ms khi mở kết nối theo từng request và 223,02 ms ở lượt khởi động trước khi làm nóng toàn bộ route. Batch 223,02 ms ghi 221,52 ms trong API và 28,04 ms trong hàm inference. [Lượt mở kết nối theo request](w6-latency-verification/before-connection-reuse.json) · [Lượt trước khi làm nóng route](w6-latency-verification/before-route-warmup.json)

Lượt Windows sau bản sửa và nghiệm thu trên Staging thật cần chạy ở các môi trường tương ứng. Khi kiểm tra Windows, dùng `RUN-W6.cmd` trong thư mục vừa giải nén. [Hướng dẫn Windows](../W6-HUONG-DAN.md#windows-từ-cmd)

## Bản ZIP W6-ML-Hoan-Chinh

| Kiểm tra | Kết quả |
|---|---|
| Test AI | 21/21 |
| Test Backend, ingestion, PKI và Compose thuộc W5 | 15/15 |
| Test offline toàn repo, bật cả `PCCOM_RUN_CHARACTERIZATION=1` | 285/285 |
| Kiểm tra JSON, lint CI và chương trình test Safety Supervisor C++ | Qua khi chạy từ mã đã giải nén |
| Frontend | `npm ci`, kiểm tra TypeScript và build production thành công |
| Docker Compose v5.7.1 | Cấu hình Staging, AI local và hai cấu hình Windows hợp lệ sau khi giải nén ZIP. Compose đọc được dotenv LF và CRLF. |
| MQTT, inference và Backend | Mosquitto mTLS nhận telemetry có chữ ký. Backend lưu và trả đúng F01–F04 qua Nginx. F04 chờ đủ 180 giây. |
| PostgreSQL 17.11 và TimescaleDB 2.32.0 | Migration và cấp quyền thành công. Ingestion lưu telemetry đèn và LED. |
| Web Chromium | Đăng nhập và hiển thị đúng bốn cảnh báo trong màn Alarms. |

Luồng tích hợp chạy local bằng các tiến trình thật và bản tin thiết bị demo. Bản ZIP dùng bản sửa CI từ commit `66646b33` của repo để giữ các bài kiểm tra MQTT và API hoạt động.

## Benchmark HTTP trên bộ demo AT 06

| Lượt chạy | Số mẫu | Batch đủ 50 mẫu | Batch đầu | P95 | Max | Accuracy mã lỗi |
|---|---:|---:|---:|---:|---:|---:|
| Cùng các dịch vụ tích hợp | 500 | 10 | 61,12 ms | 73,26 ms | 73,26 ms | 100,00% |
| Inference từ mã giải nén, khởi động lại | 500 | 10 | 95,55 ms | 95,55 ms | 95,55 ms | 100,00% |

Inference khởi tạo bộ xử lý và chạy model một lượt trước khi báo sẵn sàng. Mỗi lượt đo tính từ request đầu tiên sau khi `/health` báo `ok` và ghi đủ 10 lần gọi. Cả 500 mẫu có đủ đặc trưng cho hai model. Accuracy trong bảng đo kết quả phân loại mã F01–F04 và NORMAL. Tín hiệu anomaly tổng quát của hai model được ghi riêng và xuất hiện trên cả 100 mẫu NORMAL của bộ demo.

[Số đo lần tích hợp](w6-final-verification/w6_api_evaluation.json) · [Số đo lần giải nén](w6-final-verification/at06-extracted.json) · [Log F01–F04 và Web](w6-final-verification/end-to-end.txt) · [Tóm tắt các bộ test](w6-final-verification/test-summary.txt)

API tương thích W3 trả đúng mã trên 95,04% trong 16.800 mẫu demo W3. Có 4 trên 336 batch W3 từ 150 ms trở lên, cao nhất 193,24 ms. [Số đo tương thích W3](w6-final-verification/w3-extracted.json)

## Nghiệm thu Staging của nhóm

- Trình chạy CMD đã có trong ZIP. Bài kiểm tra Compose xác thực cấu hình và cách đọc tệp dotenv. Việc build và chạy container bằng Docker Desktop trên Windows cần thực hiện trên máy có Docker Engine.
- Deploy vào Staging của nhóm. Đối chiếu bản tin ký từ thiết bị thật, trạng thái lệnh dimming và bốn cảnh báo trong Backend/Web.
- Chạy benchmark trên Staging với tải dự kiến và CSV được QA gắn nhãn độc lập. Ghi đủ latency từng batch và accuracy. [Các lệnh deploy và benchmark](../W6-HUONG-DAN.md#triển-khai-staging-của-nhóm)

Thư mục `w6-local-verification` giữ bằng chứng các lần thử trước. Báo cáo `w6_api_evaluation.md` cùng cấp trang này là số đo W3 từ gói đầu vào, trong đó có một batch 1.034,72 ms.
