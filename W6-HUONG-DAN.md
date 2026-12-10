# Chạy lại W6-ML

## Windows từ CMD

Giải nén toàn bộ `W6-ML-Giam-Do-Tre.zip` vào một thư mục mới, ví dụ `D:\W6.2\W6-ML-Giam-Do-Tre`. Mở Docker Desktop và đợi Linux engine sẵn sàng. Mở CMD ở thư mục chứa cả `RUN-W6.cmd` và `docker-compose.staging.yml`, sau đó chạy lệnh dưới đây.

```cmd
.\RUN-W6.cmd
```

Lệnh mặc định kiểm tra đủ F01–F04 từ MQTT đến API có đăng nhập qua Web và đo độ trễ batch 50. Lần đầu Docker tải và build image. Bài kiểm tra F04 chờ thiết bị demo mất kết nối đủ 180 giây. `--quick` chỉ chạy F01–F03 và benchmark.

- Web demo mặc định ở `http://127.0.0.1:18086/alarms`. Đăng nhập bằng `staging-operator` và mật khẩu ở `artifacts/w6-fast-runtime/secrets/operator_password`.
- Log `alert-smoke.txt` và báo cáo `w6_api_evaluation.json` / `w6_api_evaluation.md` nằm trong `reports/w6-fast-demo`. Báo cáo ghi thời gian HTTP của từng batch, kể cả batch đầu, cùng thời gian trong API và hàm inference.
- Nếu trình chạy phải tạo lại cấu hình demo trong thư mục riêng, cổng Web là `18087`. CMD in đường dẫn mật khẩu và thư mục báo cáo của lần chạy.

## Linux hoặc Ubuntu trong WSL2

Chuẩn bị Docker Engine và Compose v2, hoặc Docker Desktop với WSL2 integration cho Ubuntu. Giải nén trong hệ thống tệp Linux. Từ thư mục chứa file này, chạy:

```bash
bash tools/staging/demo-w6.sh
```

Lần đầu Compose tải và build các image. Bài F04 chờ 180 giây sau bản tin cuối. Script tạo một project Docker riêng tên `pccom-w6-demo`, kiểm tra cả bốn mã qua MQTT tới Backend và chạy benchmark HTTP batch 50 với đủ bốn model artifact. Dùng `--quick` để chạy F01–F03 và benchmark khi cần kiểm tra nhanh.

- Web demo ở `http://127.0.0.1:18080/alarms`. Phần **Cảnh báo AI trực tiếp** dùng tài khoản `staging-operator`. Mật khẩu demo nằm ở `.staging-w6-demo/secrets/operator_password` sau khi chạy script.
- Kết quả MQTT và Backend nằm ở `reports/w6-demo/alert-smoke.txt`. Báo cáo latency, accuracy và tín hiệu model nằm ở `reports/w6-demo/w6_api_evaluation.json` và `reports/w6-demo/w6_api_evaluation.md`.
- Khi xem xong, dừng các container demo bằng lệnh dưới đây để giữ kết quả và dữ liệu lần chạy.

```bash
STAGING_DIR=./.staging-w6-demo docker compose -p pccom-w6-demo \
  -f docker-compose.staging.yml -f docker-compose.w6-demo.yml down
```

## Kiểm thử mã nguồn

```bash
cd ai-inference
python -m pip install -r requirements-test.txt
python -m pytest -q
cd ..
npm ci
npm run build
```

Bộ test Backend/ingestion dùng PostgreSQL thử nghiệm của repo. Chạy `python -m pip install -r requirements-native-test.txt` và `python -m pytest tests/w5 -q` trong môi trường Python riêng của Backend.

## Triển khai Staging của nhóm

1. Chốt với PO/QA rằng bộ mã AT 06 trong [tài liệu repo](docs/ai/FAULT_TAXONOMY.md) là bộ dùng để nghiệm thu. Xem [hợp đồng W6](docs/w6-ml/README.md) để đối chiếu tên topic, dạng payload và từng tín hiệu với IoT/DE.
2. Với Staging đã có runtime `.staging`, chạy `python tools/staging/bootstrap.py --upgrade-w6` trong môi trường công cụ Staging của nhóm. Lệnh cấp thêm cert, ACL và mật khẩu DB cho adapter từ runtime hiện tại. DevOps dựng lại broker để nạp ACL mới rồi chạy `bash tools/staging/deploy.sh`. Với Staging mới, dùng `python tools/staging/bootstrap.py --host TEN_MAY_STAGING --registry REGISTRY_DA_DUYET.json` trước khi deploy.
3. Kiểm tra trạng thái `ai-inference`, `ai-telemetry-adapter`, `api` và `web`. Dùng một bản tin MQTT thật có ký để xác nhận adapter đã nhận, rồi đối chiếu `source_message_id` trong log `AI_ALERT_TX`, `AI_ALERT_STORED` và phản hồi `GET /api/v1/console/ai-alerts`. Mở màn Alarms để đối chiếu mã và thiết bị.
4. QA cung cấp CSV độc lập có `NORMAL` và F01–F04. Chạy evaluator từ một máy truy cập được inference API nội bộ. Nếu DevOps bật loopback benchmark trong `.w6-benchmark.override.yml`, dùng lệnh sau tại máy Staging. Thay đường dẫn CSV và mã commit bằng giá trị của lần chạy.

```bash
python ai-inference/scripts/evaluate_api.py \
  --csv DU_LIEU_QA.csv --taxonomy at06-v1 --dataset-kind independent \
  --url http://127.0.0.1:18000/api/v1/ai/predict-anomaly \
  --reuse-connection --health-url http://127.0.0.1:18000/health \
  --environment staging --revision COMMIT_SHA --batch-size 50 --warmup-batches 0 \
  --out-dir reports/w6-staging --check-targets
```

Cột nhãn là `fault_code`, với `anomaly_label` tùy chọn dùng để đối chiếu. Cấu trúc các cột đầu vào có trong [CSV demo](docs/w6-ml/examples/at06_demo.csv). CSV QA cần dùng ngữ cảnh thực của lệnh dimming, thời gian quá nhiệt và khoảng mất liên lạc. Để đo đủ chi phí inference của hai model, cung cấp đủ 9 feature được phê duyệt. Báo cáo ghi số mẫu thực sự chạy model, max, P95, các batch vượt ngưỡng và accuracy.

Nộp link PR hoặc commit Staging, bằng chứng bốn mã từ Backend/Web, log sức khỏe và báo cáo độc lập. Tiêu chí W6 dùng `max < 150 ms` cho batch 50 và accuracy `> 90%`. Đo từ request đầu tiên sau khi `/health` báo `ok`. Theo dõi thêm precision và recall theo AT 06.
