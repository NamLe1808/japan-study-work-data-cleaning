# Phân loại văn bản du học Nhật Bản

Mỗi bình luận chỉ nhận một nhãn chính. Khi nội dung có cả động lực và mục tiêu, chọn Motivation hoặc Purpose theo ý chính. Nếu hai ý ngang nhau, giữ dòng ở Cần xem lại.

## Phân loại bằng AI cục bộ

- **Dùng AI cục bộ cho câu khó** bật sẵn khi đã có bộ chạy và mô hình. Phân loại nhanh chạy trước. Qwen3-4B đọc lại các dòng còn mơ hồ theo ngữ cảnh. Nếu muốn xem ngay kết quả nhanh, bỏ chọn ô này.
- Khi GPU NVIDIA có đủ bộ nhớ trống, bộ chạy tự điều chỉnh để đưa nhiều lớp của Qwen lên GPU hơn. Mô hình, câu hỏi và các ngưỡng gán nhãn vẫn dùng chung giữa các cấu hình.
- Qwen dùng cùng câu trả lời **có/không** để kiểm tra từng tiêu chí. Bốn điểm tương đối được tính từ các kết quả này. Câu thiếu căn cứ hoặc có hai mục gần điểm nhau được giữ để người đọc duyệt.
- Để chạy AI trên phiên đã mở, bấm **AI đọc lại câu khó**. Các quyết định đã xác nhận và bỏ dòng được giữ nguyên. Giao diện báo số dòng AI đã đọc. Nếu gặp lỗi, các đợt đã xử lý xong và các dự đoán còn lại được giữ.
- Danh sách dùng một thang điểm. **Motivation**, **Purpose**, **Preparation** và **Ngoài phạm vi** cộng đúng 100%. Chọn một dòng để xem vì sao mục dẫn đầu được ưu tiên, dấu hiệu trong câu và lý do cần duyệt nếu có.
- **Thời gian chạy** hiển thị tổng thời gian của lượt phân loại nhanh hoặc lượt có AI, gồm cả thời gian nạp mô hình. Khi bấm **AI đọc lại câu khó**, đồng hồ đo riêng lượt đọc lại đó.
- Bộ chạy dùng cổng tạm trên chính máy này và giữ mô hình trong bộ nhớ trong một lượt xử lý. Ở lượt mới có thời gian tải mô hình. Chỉ văn bản đã làm sạch được dùng làm đầu vào cho AI. Câu dài hơn giới hạn của lượt đọc AI giữ kết quả để người dùng quyết định.
- Trên Windows x64 có Python 64-bit và Tkinter, bấm **Cai-AI.cmd** một lần sau khi clone hoặc pull. Cần Internet cho lần tải đầu và khoảng 3 GB đĩa trống. Trình cài chọn gói Vulkan nếu máy có bộ nạp Vulkan, còn lại dùng CPU. Trình cài kiểm tra SHA-256, dùng lại các tệp đã có và có thể tiếp tục tải sau khi mất mạng. Các lần phân loại sau chạy cục bộ, không cần khóa API. Nguồn tải: [llama.cpp b12900](https://github.com/ggml-org/llama.cpp/releases/tag/b12900) và [Qwen3-4B Q4_K_M](https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/main/Qwen3-4B-Q4_K_M.gguf).

## Mở và sử dụng

Bấm đúp **Mo-phan-loai.cmd**. Hoặc mở PowerShell tại thư mục gốc và chạy `py -3 -B -m text_classification.gui`.

1. Bấm **Thử dữ liệu minh họa** để xem cách hoạt động với dữ liệu giả; hoặc bấm **Mở bản nhẹ & phân loại…** và chọn `clean_light.csv`.
2. Chọn một dòng để xem bốn điểm và đoạn văn làm căn cứ. Với dòng có cả hai ý, phần căn cứ ghi rõ ý nào tương ứng với từng nhãn.
3. Bấm đúp ô **Nhãn** hoặc nhấn **F2** để chọn một nhãn. Chọn **Cần xem lại** để duyệt sau hoặc **Bỏ dòng** để xác nhận ngoài phạm vi.
   - Lọc **Motivation**, **Purpose** hoặc **Preparation** để xem các dòng đang mang nhãn đó. Giữ **Ctrl** khi bấm từng dòng hoặc **Shift** để chọn một dải liên tiếp. Dùng **Chọn tất cả dòng đang hiện** (hoặc **Ctrl+A** trong bảng) để chọn toàn bộ kết quả của bộ lọc.
   - Bấm **Xác nhận nhãn tự động đã chọn** để duyệt các gợi ý tự động, giữ nhãn riêng của từng dòng. Muốn gán cùng một nhãn, kể cả cho các dòng **Cần xem lại**, chọn nhãn ở ô bên dưới rồi bấm **Áp dụng cho … dòng**. Sau khi duyệt, bấm **Lưu kết quả…**.
4. Bấm **Học từ nhãn đã duyệt** để mô hình học từ lựa chọn của bạn và cập nhật gợi ý cho các dòng chưa chốt. Công cụ dùng cả nhãn đã xác nhận lẫn quyết định bỏ dòng. Nên duyệt ví dụ của cả ba nhóm cùng một số dòng ngoài nhóm để mô hình có dữ liệu học cân bằng hơn.
5. Bấm **Lưu kết quả…** và chọn thư mục cha. Mỗi lần lưu tạo một thư mục mới. Để làm tiếp, mở `predictions.csv` bằng **Tiếp tục kết quả…**. Với tệp cũ, công cụ tính lại bốn điểm bằng bộ phân loại nhanh và giữ các nhãn đã duyệt. Có thể bấm **AI đọc lại câu khó** để chấm lại các dòng đang chờ duyệt.

Chỉ nhận bản nhẹ có đủ 7 cột theo thứ tự: `record_id,platform,content_type,published_at,original_text,cleaned_text,status`. Mọi dòng phải là PASS; mã dòng phải duy nhất. Chương trình báo lỗi khi chọn bản nặng, phiếu REVIEW hoặc dữ liệu chưa chốt. CSV UTF-8 có thể dùng dấu phẩy hoặc dấu chấm phẩy.

## Quy tắc nhãn

- **Motivation** gồm lý do được nói rõ và lợi ích được bàn gián tiếp như chênh lệch thu nhập, giá trị tri thức hoặc triển vọng nghề nghiệp. Người viết có thể đang thuật lại kỳ vọng của gia đình hoặc phê phán một động cơ.
- **Purpose:** kết quả muốn đạt được, như lấy bằng, làm việc tại Nhật sau tốt nghiệp, phát triển nghề nghiệp hoặc định cư.
- **Preparation:** hành động chuẩn bị đã làm, đang làm hoặc dự định làm, hay câu hỏi cụ thể về việc chuẩn bị: học tiếng Nhật, ôn JLPT, chuẩn bị hồ sơ, phỏng vấn, tìm thông tin, dự trù tài chính. Nhãn này mô tả chủ đề; không khẳng định người viết đã hoàn thành việc chuẩn bị.

Đọc theo ý chính câu hỏi. Hỏi **cách xin học bổng**, **điều kiện hồ sơ** hoặc **cần thi môn nào** thuộc Preparation, kể cả khi câu mở đầu bằng “em muốn học thạc sĩ”. Nếu học bổng là lý do người viết đã chọn Nhật, câu thuộc Motivation.

“Tôi thích văn hóa Nhật và muốn định cư ở đó” có cả Motivation và Purpose. “Nên học gì để có công việc ổn định?” có Purpose dù được viết dưới dạng câu hỏi.

Điểm phần trăm so sánh độ phù hợp giữa bốn lựa chọn và cộng đúng 100% sau làm tròn. Giao diện hiển thị mục dẫn đầu và căn cứ khi tìm được dấu hiệu trong câu. Lượt đọc AI có thể chọn một trích đoạn từ chính câu để người duyệt đối chiếu. Điểm hiển thị chưa được hiệu chuẩn thành xác suất đúng trên dữ liệu thật.

Khi cần kiểm tra Motivation, Qwen trích đoạn thể hiện lý do hoặc lợi ích được đem ra so sánh. Chương trình đối chiếu đoạn trích với bình luận và giảm điểm nếu thiếu căn cứ.

**Cần xem lại** là trạng thái khi điểm chưa đủ rõ, có điều kiện cần duyệt hoặc **Ngoài phạm vi** dẫn đầu. AI tự gán một trong ba nhóm nghiên cứu khi đạt ít nhất 78% và hơn lựa chọn kế tiếp ít nhất 22 điểm phần trăm. Chỉ người duyệt quyết định **Bỏ dòng**.

Khi mở kết quả cũ có nhãn ghép, dòng đó sẽ chờ duyệt để chọn một nhãn. Câu chỉ hỏi “mục đích gì?” cũng cần thêm ngữ cảnh.

## Kết quả

- `labeled_data.csv`: `record_id,label`, gồm các dòng đã có nhãn chính, bao gồm gợi ý tự động chưa được xác nhận. Không coi đây là bộ nhãn chuẩn để đánh giá mô hình. Muốn dùng nhãn cho báo cáo chính thức, kiểm tra và xác nhận chúng trước.
- `predictions.csv`: toàn bộ dòng, gợi ý, nhãn hiện tại, nguồn nhãn, trạng thái, lý do, căn cứ và bốn cột điểm `motivation_pct`, `purpose_pct`, `preparation_pct`, `outside_scope_pct`. Dùng tệp này để tiếp tục phiên sau.
- `verified_labels.csv`: chỉ các nhãn đã được người dùng xác nhận. Có thể chỉ có hàng tiêu đề nếu chưa xác nhận dòng nào.
- `can_xem_lai.csv`: các dòng chưa có nhãn, cần quyết định tiếp. Dòng tự động có nhãn nhưng chưa xác nhận vẫn được giữ riêng theo trạng thái trong `predictions.csv` và bộ lọc giao diện.
- `summary.json`: số dòng, số nhãn/trạng thái, đường dẫn và dấu kiểm SHA-256 của đầu vào. Không có số liệu precision/recall/F1 vì chưa có bộ nhãn chuẩn.

Giữ cả thư mục kết quả khi tiếp tục hoặc chia sẻ trong nhóm. Không đưa dữ liệu thật và kết quả lên GitHub. Chỉ `sample_input.csv` chứa câu minh họa giả được phép chia sẻ cùng mã nguồn.

## Chạy không mở giao diện

Tại thư mục gốc, chạy:

```powershell
py -3 -B -m text_classification.classifier --input 'duong_dan\clean_light.csv' --output 'thu_muc_ket_qua'
```

Nếu cần ghép sang bản nặng để TF-IDF/LDA/Word Cloud, thêm `--heavy 'duong_dan\clean_heavy.csv'`. Hai bản phải có cùng tập mã và metadata/nội dung gốc tương ứng. Công cụ nối theo `record_id`, không theo vị trí, và từ chối cặp không khớp. Khi đó có thêm `analysis_labeled.csv`, gồm nhãn hiện tại và nguồn/trạng thái để tránh nhầm gợi ý với nhãn đã xác minh. Không suy ngược bản nhẹ từ `analysis_text`.

Để phân loại một bản nhẹ mới bằng nhãn đã duyệt từ phiên trước, thêm `--learn-from 'duong_dan\predictions.csv'`. Có thể dùng tùy chọn này nhiều lần để học từ nhiều phiên.

Thêm `--ai` để đọc lại câu khó bằng Qwen. Lệnh sau so sánh chế độ nhanh và chế độ kết hợp trên cùng 20 câu minh họa:

```powershell
py -3 -B -m text_classification.tests.benchmark_context
```

## Kiểm thử

```powershell
py -3 -B -m unittest discover -s text_classification/tests -v
```

Kiểm thử sử dụng câu giả và thư mục tạm; không thay đổi bộ lọc hoặc dữ liệu thật.
