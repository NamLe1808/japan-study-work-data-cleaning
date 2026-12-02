# Japan Study & Work Data Cleaning

Dự án gồm bộ làm sạch CSV và bộ phân loại bình luận tiếng Việt về du học và làm việc tại Nhật.

## Bước 1. Lọc và duyệt dữ liệu CSV

Cài Python có Tkinter (đã kiểm thử Python 3.13.6). Mở PowerShell tại thư mục gốc của dự án và chạy các lệnh sau.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\cleaning_pipeline\requirements.txt
```

Bấm đúp [Mo-giao-dien.cmd](cleaning_pipeline/Mo-giao-dien.cmd). Chọn **Dùng CSV mẫu** hoặc **Chọn tệp CSV**, rồi bấm **Chạy làm sạch**. Tệp CSV cào gốc cần có 13 cột bắt buộc. Ngày nên dùng YYYY-MM-DD.

Bấm **Mở file cần duyệt** để chọn can_duyet.csv, hoặc **Tiếp tục phiên trước**. Phiếu phải nằm cùng thư mục chi_tiet của đúng lượt chạy. Tên người duyệt được giữ nguyên. Mỗi lượt duyệt xuất bộ kết quả mới đồng bộ.

Bản cập nhật tối ưu nhận diện tên trong bài dài, giữ nguyên mô hình và toàn bộ ngữ cảnh. Giao diện hiển thị bước xử lý, số dòng và thời gian chạy. Cửa sổ mở trước cập nhật vẫn dùng code cũ; mở cửa sổ mới và dùng kết quả tạo bởi bản hiện tại để duyệt.

Xem [hướng dẫn lọc và duyệt đầy đủ](cleaning_pipeline/README.md) về dữ liệu đầu vào, các bước xử lý, đầu ra và giới hạn.

Sau khi duyệt, dùng clean_light.csv của lượt đó để phân loại các dòng PASS ở bước 2.

## Bước 2. Phân loại Motivation / Purpose / Preparation

Trên Windows x64 có Python 64-bit và Tkinter, sau khi clone hoặc pull:

1. Bấm đúp [Cai-AI.cmd](text_classification/Cai-AI.cmd) để tải AI một lần (khoảng 2,5 GB mô hình và gói chạy).
2. Mở [Mo-phan-loai.cmd](text_classification/Mo-phan-loai.cmd), bật **Dùng AI cục bộ cho câu khó**, rồi thử dữ liệu minh họa hoặc chọn bản nhẹ chứa các dòng PASS.

Có thể mở ngay giao diện để dùng bộ phân loại nhanh. [Hướng dẫn phân loại và duyệt nhãn](text_classification/README.md)

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -X utf8 -B -m unittest discover -s cleaning_pipeline
```

Đưa các tệp đã giải nén lên GitHub, giữ nguyên thư mục data chứa từ điển và thông báo nguồn. Không đưa dữ liệu thật, kết quả, NOI_BO, .venv hoặc khóa API lên repository.
