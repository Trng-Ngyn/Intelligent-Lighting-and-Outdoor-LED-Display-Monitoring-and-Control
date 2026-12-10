# W5-ML · AI inference F01–F04

## Chạy bằng Docker

Giải nén gói và mở terminal tại thư mục có `Dockerfile` với Docker Desktop
hoặc Docker Engine và Compose v2.

```sh
docker compose up --build -d --wait
docker compose ps
docker image inspect w5-ml-inference:w5 --format '{{.Size}}'
```

Kích thước image theo tiêu chí W5 phải dưới 500.000.000 byte. Nếu cổng 8000
đang dùng, đặt `W5_ML_PORT` trước khi khởi động Compose và dùng cổng đó trong
trình duyệt hoặc tham số `--url` của công cụ kiểm tra.

Dockerfile dùng hai giai đoạn. Giai đoạn đầu cài thư viện cho Python 3.13.
Image chạy dùng Python Distroless và chứa thư viện inference, mã nguồn API
và các model. CI bật kho image containerd và kiểm ngưỡng bằng lệnh
`docker image inspect` như trên.

Mở Swagger tại [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Có
thể dán JSON dưới đây vào `POST /api/v1/ai/predict-anomaly` trong Swagger.

```json
{
  "batch": [
    {"device_id": "LED-001", "W": 48, "V": 220, "A": 0.42, "Temp": 85, "Lux": 950},
    {"device_id": "LED-002", "W": 65, "V": 220, "A": 0.57, "Temp": 58, "Lux": 950,
     "power_baseline_w": 48, "current_baseline_a": 0.42},
    {"device_id": "LED-003", "W": 48, "V": 220, "A": 0.42, "Temp": 58, "Lux": 650,
     "baseline_lux": 1000},
    {"device_id": "LED-004", "W": 48, "V": 220, "A": 0.42, "Temp": 58, "Lux": 950,
     "display_sync_ok": false}
  ]
}
```

Kết quả dự kiến theo thứ tự là `F01`, `F02`, `F03` và `F04`. Xem trạng thái
hai mô hình tại [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health).
Service tải và chạy thử cả hai mô hình trước khi nhận request.

## Dữ liệu và mã lỗi

API nhận `batch` gồm 1–500 mẫu và trả cùng số kết quả theo thứ tự đầu vào.
`device_id` được trả lại như đã gửi và có giá trị `null` nếu không được cung cấp.
Các trường cũ `power_w`, `voltage_v`, `current_a`, `driver_temp_c`,
`led_temp_c`, `ambient_temp_c`, `lumen_pct`, `display_sync_ok` và
`sync_error_count` vẫn được nhận. `temp_c` và `illuminance_lx` là tên thay thế
cho `Temp` và `Lux`.

| Mã | Điều kiện nhận diện trong W5 |
| --- | --- |
| F01 | `Temp`, `driver_temp_c` hoặc `led_temp_c` vượt 80 °C |
| F02 | Điện áp ngoài 198–242 V, dòng vượt 125% `current_baseline_a` hoặc công suất lệch hơn 20% so với `power_baseline_w` đã gửi |
| F03 | `lumen_pct` dưới 80%, lấy trực tiếp hoặc tính bằng `100 × Lux / baseline_lux` |
| F04 | `display_sync_ok` là `false` hoặc `sync_error_count` dương |

Khi thiếu mốc dòng hoặc công suất, API bỏ qua điều kiện tương ứng của F02 và
vẫn kiểm tra điện áp. F03 cần độ sáng phần trăm hoặc mốc lux. F04 cần thông tin
đồng bộ từ thiết bị. Cả hai mô hình vẫn chấm điểm các mẫu gọn và dùng bộ điền
giá trị thiếu đã huấn luyện ở W3 cho các đặc trưng còn thiếu.

Thứ tự ưu tiên mã lỗi là F01 đến F04. Khi một mô hình phát hiện bất thường
ngoài bốn điều kiện trên, API trả `ANOMALY`. Mẫu bình thường có
`is_anomaly: false` và `fault_code: null`. `anomaly_score` là sai số tái tạo
của Autoencoder và `reasons` cho biết các điều kiện và mô hình đã bật cờ.

## Chạy và kiểm tra trên Windows với Python 3.12

Tạo môi trường Python trong thư mục gốc và chạy bộ kiểm thử.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-w5-inference.txt httpx==0.28.1
.\.venv\Scripts\python.exe -m unittest discover -s tests/w5_inference -v
```

Nếu đã chạy Docker, mở terminal thứ hai và chạy lệnh kiểm tra HTTP bên dưới.
Nếu cần mở API bằng Python, chạy
`.\.venv\Scripts\python.exe -m uvicorn app.main:app` trong terminal riêng.

```powershell
.\.venv\Scripts\python.exe tools/verify_w5_inference.py
```

Công cụ gửi 5 request làm nóng, sau đó gọi API bằng các mẻ 50 mẫu trên bộ
16.800 dòng có nhãn của W3. Công cụ in p50, p95, thời gian lớn nhất, precision
và recall cho từng mã F01/F02. Điều kiện đạt là mọi mẻ 50 mẫu dưới 150 ms và
cả precision lẫn recall của mỗi mã đều trên 90%. Nhãn W3 được tạo bằng quy tắc
mô phỏng và dữ liệu W3 đã dùng ở giai đoạn baseline. Phép đo kiểm tra tính
nhất quán của API trên dữ liệu mô phỏng. Số đo độ trễ phụ thuộc máy chạy.

### Kết quả kiểm tra của bản sửa

| Hạng mục | Kết quả |
| --- | --- |
| Bộ kiểm thử API và độ trễ riêng của W5 | 7 bài đạt |
| Image Linux/amd64 | 324.754.944 byte giải nén + 115.515.393 byte nén = 440.270.337 byte |
| 336 request HTTP chạy từ image mới, 50 mẫu mỗi request | p95 10,77 ms · lớn nhất 22,23 ms |
| F01 trên dữ liệu mô phỏng W3 | 74/74 đúng · precision 100% · recall 100% |
| F02 trên dữ liệu mô phỏng W3 | 2.048/2.048 đúng · precision 100% · recall 100% |

Đối chiếu graph ONNX với checkpoint Keras trên 16.800 vector đã tiền xử lý cho
cùng quyết định Autoencoder ở ngưỡng W3. Sai khác tuyệt đối lớn nhất giữa hai
đầu ra tái tạo là 0,00000286.

Docker Desktop trên Windows báo 585.030.176 byte cho image của bản đầu.
Dockerfile bản này đã đổi lớp nền và bỏ các bộ test thư viện khỏi image chạy.
Dùng `docker image inspect` sau khi build để kiểm lại số byte trên máy của bạn.

## Tích hợp Cloud Staging

File `docker-compose.staging.w5-ml.yml` thêm service `w5-ml-inference` vào mạng
`data` của `docker-compose.staging.yml` trên nhánh `main`. Service trong mạng
gọi `http://w5-ml-inference:8000/api/v1/ai/predict-anomaly`. Port 8000 chỉ
hiện diện trong mạng Compose. Adapter hiện tại trên `main` dùng taxonomy
`at06-v1` có định nghĩa riêng. Địa chỉ của adapter này là `ai-inference`.
Cấu hình ghép đã được kiểm bằng Compose với bản Staging của `main` tại
commit `494c53b`.

Ví dụ cho máy Staging đã có checkout `main` tại `/srv/pccom/main` và checkout
W5 tại `/srv/pccom/w5`.

```sh
export W5_ML_CONTEXT=/srv/pccom/w5
docker compose -f /srv/pccom/main/docker-compose.staging.yml \
  -f "$W5_ML_CONTEXT/docker-compose.staging.w5-ml.yml" config -q
docker compose -f /srv/pccom/main/docker-compose.staging.yml \
  -f "$W5_ML_CONTEXT/docker-compose.staging.w5-ml.yml" up -d --build --no-deps w5-ml-inference
```

## Model và cách tạo lại bản xuất

Isolation Forest dùng Scikit-Learn 1.9.1, cùng phiên bản tạo artifact W3.
Tool PyTorch chuyển nguyên trọng số từ `autoencoder.keras` sang graph ONNX
cho inference CPU, giữ kiến trúc 9–16–6–16–9 và ngưỡng Autoencoder đã lưu.
Docker dùng ONNX Runtime CPU. Bước build lấy sẵn file `autoencoder.onnx` trong gói.

Khi cần xuất lại từ checkpoint W3 trên Windows, dùng môi trường Python dành
cho công cụ chuyển đổi và chạy các lệnh sau.

```powershell
python -m pip install -r requirements-autoencoder.txt
python -m pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.7.1"
python tools/export_w5_autoencoder.py
```

## Đưa bản sửa lên nhánh W5-ML sau khi test

Chép nội dung bên trong thư mục giải nén vào thư mục gốc của checkout
nhánh W5-ML. Gói đầy đủ lấy từ commit W5 `200d7cd` và gồm cả các file ẩn
`.github`, `.gitignore` và `.env.example`. Gỡ các file bytecode Python vốn
được commit nhầm rồi xem danh sách thay đổi trước khi commit.

```sh
git rm -r --cached --ignore-unmatch app/__pycache__
git add -A
git status --short
```
