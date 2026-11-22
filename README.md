# Bộ lọc và làm sạch dữ liệu CSV

Mã nguồn dành riêng cho tiền xử lý, làm sạch dữ liệu và duyệt kết quả. Không bao gồm công cụ cào dữ liệu hoặc phân loại Motivation / Purpose / Preparation.

---

## 📁 Cấu trúc thư mục

```text
AI_HAN/
├── README.md                           # Hướng dẫn tổng quan dự án
├── .gitignore                          # Cấu hình loại trừ file nhạy cảm, cache, kết quả
└── cleaning_pipeline/
    ├── Mo-giao-dien.cmd                # Phím tắt mở nhanh giao diện duyệt trên Windows
    ├── clean.py                        # Core xử lý dữ liệu và chạy dòng lệnh (CLI)
    ├── gui.py                          # Giao diện đồ họa (Tkinter) duyệt và xem dữ liệu
    ├── review_compat.py                # Cầu nối tương thích phiên bản duyệt và mã chạy
    ├── text_rules.py                   # Bộ quy tắc làm sạch ký tự, regex, PII và tách từ
    ├── teencode.py                     # Bộ chuẩn hóa viết tắt và từ lóng theo ngữ cảnh
    ├── config.json                     # Cấu hình chính: whitelist tên, trường học, stopwords
    ├── replacements.json               # Từ điển thay thế viết tắt bổ sung của nhóm
    ├── teencode_policy.json            # Chính sách duyệt/tự thay/bỏ qua từ điển teencode
    ├── requirements.txt                # Danh sách thư viện phụ thuộc (underthesea)
    ├── sample_input.csv                # Dữ liệu CSV mẫu tổng hợp (18 dòng)
    ├── test_*.py                       # Bộ kiểm thử đơn vị và kiểm thử giao diện
    └── data/
        ├── NOTICE.md                   # Nguồn gốc, bản quyền và điều khoản từ điển ViLexNorm
        ├── teencode_source.json        # Chỉ mục nguồn teencode
        └── vi-nsw-dict.json            # Từ điển teencode gốc (3.506 mục)
```

---

## ⚙️ Cài đặt môi trường

Yêu cầu **Python 3.10+** có hỗ trợ **Tkinter** (khuyến nghị và đã kiểm thử tốt nhất trên **Python 3.13.6**).

Mở Terminal / PowerShell tại thư mục gốc của dự án rồi chạy:

### Trên Windows (PowerShell):
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\cleaning_pipeline\requirements.txt
```

> *(Nếu dùng Linux / macOS: thay bằng `python3 -m venv .venv && source .venv/bin/activate && pip install -r cleaning_pipeline/requirements.txt`)*

---

## 🚀 Cách sử dụng

### Cách 1: Sử dụng giao diện đồ họa (GUI - Khuyên dùng)
Bấm đúp chuột vào tệp `cleaning_pipeline\Mo-giao-dien.cmd` để khởi động giao diện.
- Chọn **Dùng CSV mẫu → Chạy làm sạch** để chạy thử ngay với 18 dòng mẫu.
- Hoặc bấm **Chọn tệp CSV** để nạp dữ liệu cào thật (định dạng 13 cột chuẩn).

### Cách 2: Sử dụng dòng lệnh (CLI)
Thích hợp khi chạy trên server, tự động hóa script hoặc không cần giao diện đồ họa:

```powershell
# Chạy làm sạch cơ bản (tạo kết quả mới tại thư mục ket_qua/chay_mau):
.\.venv\Scripts\python.exe -X utf8 -B .\cleaning_pipeline\clean.py --input .\cleaning_pipeline\sample_input.csv --output .\cleaning_pipeline\ket_qua\chay_mau --local-review

# Áp dụng file quyết định duyệt (can_duyet.csv) qua dòng lệnh:
.\.venv\Scripts\python.exe -X utf8 -B .\cleaning_pipeline\clean.py --input .\cleaning_pipeline\sample_input.csv --output .\cleaning_pipeline\ket_qua\lan_2 --decisions .\cleaning_pipeline\ket_qua\chay_mau\can_duyet.csv
```

---

## 📝 Quy trình duyệt dữ liệu (Review)

- **Mở file cần duyệt**: Bấm **Mở file cần duyệt** và chọn `can_duyet.csv` ngay khi mở ứng dụng, không cần chạy lọc lại từ đầu. *(Lưu ý: Luôn giữ file `can_duyet.csv` nằm cùng cấp với thư mục `chi_tiet/` của lượt chạy đó)*.
- **Tiếp tục phiên trước**: Tự động mở lại đúng bộ kết quả mới nhất đã lưu/mở gần nhất trên máy.
- **Thao tác duyệt nhiều dòng**: Nhập tên hoặc mã người duyệt, chọn dòng bằng `Ctrl` / `Shift` (hoặc **Chọn tất cả**), sau đó bấm **Giữ dòng đã chọn / Loại dòng đã chọn / Để sau**.
- **Liên kết file gốc**: Khi lưu quyết định, nếu chưa tìm được file CSV gốc, chương trình sẽ yêu cầu chọn file gốc đi kèm. File gốc hoàn toàn không bị chỉnh sửa.
- **Tính toàn vẹn**: Mỗi lần duyệt tạo ra một bộ thư mục kết quả mới độc lập, đồng bộ toàn bộ file xuất. Tên người duyệt được lưu tại cột `reviewer` trong `chi_tiet/lich_su_duyet.csv`.

---

## 📊 Cấu trúc kết quả đầu ra

Mỗi lượt chạy xuất ra một thư mục riêng biệt gồm 4 tệp CSV chính và các thư mục chi tiết:

- **`clean_light.csv`**: Dữ liệu **PASS** bản nhẹ (đã ẩn danh, chuẩn hóa, giữ nguyên stopword để phục vụ đọc và gán nhãn).
- **`clean_heavy.csv`**: Cùng các dòng PASS, đã tách từ và loại bỏ stopword (dành cho TF-IDF, LDA, Word Cloud).
- **`can_duyet.csv`**: Danh sách dòng **REVIEW** kèm lý do cần kiểm tra và các cột điền quyết định.
- **`thong_ke.csv`**: Thống kê số lượng xử lý qua từng bước, tỷ lệ và cảnh báo nếu số dòng PASS chưa đạt mốc 500.
- **`chi_tiet/`**: Chứa toàn bộ bản ghi mở rộng (`da_dat.csv`, `da_loai.csv`, `review_details.csv`, `mau_kiem_tra_qa.csv`, `lich_su_duyet.csv`, `teencode_log.csv`, `summary.json`).
- **`NOI_BO/`**: *(Chỉ sinh ra khi bật cờ `--local-review` hoặc xuất nội bộ)* Chứa `REVIEW_CO_URL.csv` để đối chiếu URL gốc; không chia sẻ ra bên ngoài.

> Tên cột CSV chuẩn hóa hoàn toàn bằng tiếng Anh; giao diện hiển thị và lý do xử lý bằng tiếng Việt. Chi tiết 13 cột đầu vào xem tại [Hướng dẫn đầy đủ](cleaning_pipeline/README.md).

---

## 🛠️ Tùy biến cấu hình và từ điển

Nếu cần điều chỉnh quy tắc làm sạch theo yêu cầu riêng của nhóm:
- **`cleaning_pipeline/config.json`**: Thêm thực thể trường học/học bổng vào `academic_names`, tên cần bảo vệ vào `protected_names`, hoặc điều chỉnh danh sách `stopwords` và `phrases`.
- **`cleaning_pipeline/replacements.json`**: Bổ sung các cặp từ viết tắt đặc thù của nhóm.
- **`cleaning_pipeline/teencode_policy.json`**: Điều chỉnh danh sách từ tự động thay thế (`auto_replace_keys`), từ cần giữ lại (`keep_keys`) hoặc từ mơ hồ cần đưa vào xem xét (`review_keys`).

---

## 🧪 Kiểm thử (Unit Tests)

Chạy toàn bộ 61 bài kiểm thử tự động để bảo đảm tính toàn vẹn:

```powershell
.\.venv\Scripts\python.exe -X utf8 -B -m unittest discover -s cleaning_pipeline
```

---

## 📌 Quản lý mã nguồn và Git

- Giữ nguyên cấu trúc mã nguồn và thư mục từ điển `cleaning_pipeline/data/`.
- File `.gitignore` đã được cấu hình sẵn để tự động loại bỏ dữ liệu cào thật, kết quả chạy trong `ket_qua/`, môi trường ảo `.venv/`, cache Python và API key.
- Tuyệt đối **không đưa dữ liệu người dùng thật, kết quả chạy thực tế, hoặc API key cá nhân lên GitHub**.
