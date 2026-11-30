# Japan Study & Work Data Cleaning

Bộ làm sạch dữ liệu tiếng Việt về du học/làm việc tại Nhật. Gồm giao diện lọc CSV và duyệt nhiều dòng; không chứa chương trình cào, dữ liệu thật hoặc mô hình phân loại mục đích.

## Cài đặt Windows

Cài Python có Tkinter (đã kiểm thử Python 3.13.6). Giải nén, mở PowerShell tại thư mục này:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\cleaning_pipeline\requirements.txt
```

Bấm đúp `cleaning_pipeline/Mo-giao-dien.cmd`. Chọn CSV mẫu hoặc CSV cào gốc có đúng 13 cột. Ngày nên dùng YYYY-MM-DD.

Bấm **Mở file cần duyệt** để chọn can_duyet.csv, hoặc **Tiếp tục phiên trước**. Phiếu phải nằm cùng thư mục chi_tiet của đúng lượt chạy. Tên người duyệt được giữ nguyên. Mỗi lượt duyệt xuất bộ kết quả mới đồng bộ.

Bản cập nhật tối ưu nhận diện tên trong bài dài, giữ nguyên mô hình và toàn bộ ngữ cảnh. Giao diện hiển thị bước xử lý, số dòng và thời gian chạy. Cửa sổ mở trước cập nhật vẫn dùng code cũ; mở cửa sổ mới và dùng kết quả tạo bởi bản hiện tại để duyệt.

Xem [hướng dẫn đầy đủ](cleaning_pipeline/README.md) về dữ liệu đầu vào, các bước xử lý, đầu ra và giới hạn.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -X utf8 -B -m unittest discover -s cleaning_pipeline
```

Đưa các tệp đã giải nén lên GitHub, giữ nguyên thư mục data chứa từ điển và thông báo nguồn. Không đưa dữ liệu thật, kết quả, NOI_BO, .venv hoặc khóa API lên repository.
