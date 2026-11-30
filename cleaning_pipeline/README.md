# Làm sạch dữ liệu CSV: phiên bản PASS / REVIEW / DROP

Bộ lọc giữ dữ liệu từ 01/01/2022, chủ yếu tiếng Việt và liên quan du học/làm việc ở Nhật. Không gán nhãn Motivation / Purpose / Preparation. Đầu vào giữ nguyên; kết quả tạo trong thư mục mới.

## Cài đặt và mở giao diện

Mở PowerShell tại thư mục gốc dự án (thư mục chứa `cleaning_pipeline`). Python đã kiểm thử: 3.13.6 trên Windows; bộ cài cần có Tkinter.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\cleaning_pipeline\requirements.txt
```

Bấm đúp `cleaning_pipeline\Mo-giao-dien.cmd`. Đóng rồi mở lại nếu giao diện cũ còn chạy. Chọn **Dùng CSV mẫu → Chạy làm sạch** để thử. Chọn **Chọn tệp CSV** để dùng dữ liệu thật. Mỗi lần chạy tạo thư mục mới trong `cleaning_pipeline/ket_qua` hoặc nơi bạn chọn.

## CSV đầu vào

CSV UTF-8 (có hoặc không BOM), dùng dấu phẩy; 13 cột đầu phải theo thứ tự:

```text
record_id,platform,content_type,source_id,parent_id,source_url,published_at,collected_at,original_text,collection_method,permission_basis,source_type,collector_id
```

Có thể thêm `search_keyword`. Cột bổ sung khác không được xuất. Ô có dấu phẩy/xuống dòng phải được trích dẫn đúng CSV. `record_id` là mã nhóm; `source_id` là mã nội dung gốc; `parent_id` là mã bài/video chứa bình luận. Không tự gán mã video thành mã bình luận. `platform` nhận facebook/tiktok/youtube/website. Ngày đọc theo múi giờ Việt Nam. Ngày thiếu/sai cần sửa trong bản sao CSV rồi chạy lại; không tự suy đoán ngày.

## Thứ tự xử lý được bảo vệ bằng kiểm thử

1. Kiểm tra dòng rỗng, chỉ emoji hoặc chỉ tương tác trên bản quan sát tạm, trước khi làm sạch. Dòng bị loại sớm chỉ xuất mã và lý do; không xuất lại nội dung thô. Câu có lời cảm ơn nhưng kèm câu hỏi có ích vẫn được xử lý tiếp.
2. Che URL, email, SĐT và thông tin nhận diện theo regex trước khi viết thường. Các dấu hiệu liên hệ được giải mã HTML/full-width và bỏ ký tự vô hình trên bản phục vụ nhận diện để bắt dạng viết né.
3. Khóa thuật ngữ, tên trường và địa danh trong whitelist trước cả regex tên người lẫn Underthesea NER. Khôi phục nguyên thực thể sau khi che tên. Bộ nhận diện dùng bản quan sát Unicode chuẩn với ánh xạ vị trí về văn bản ban đầu; không làm mất vị trí tên có dấu tách rời.
4. Chuẩn hóa NFC, bỏ HTML/emoji/ký tự nhiễu, giữ chữ của hashtag; chuẩn hóa viết tắt theo từ điển và ngữ cảnh, ghi nhật ký. Không đoán từ đa nghĩa chưa rõ.
5. Kiểm tra ngày, ngôn ngữ, phạm vi, spam và bản sao trên các biểu diễn phù hợp. Lý do loại được thống kê theo bước để không đếm trùng.
6. Tạo bản nhẹ. Tạo bản nặng bằng `underthesea.word_tokenize(..., format="text")`, ghép cụm từ điển rồi mới bỏ stopword theo token hoàn chỉnh.
7. Áp dụng quyết định duyệt, chọn mẫu QA từ PASS và xuất đồng bộ toàn bộ tệp.

`[TEN]`, `[SDT]`, `[EMAIL]`, `[LINK]` là các thẻ ẩn danh chính. Các loại định danh khác có thẻ riêng. Thẻ cũ `[NAME]`, `[PHONE]`, `[USER]` vẫn được nhận khi đọc dữ liệu. Bản `original_text` trong đầu ra là bản đã ẩn danh, không phải raw. URL nguồn chỉ được giữ trong `NOI_BO` khi bật xuất nội bộ.

Whitelist nằm ở `protected_names` và `academic_names` trong `config.json`, cùng các thuật ngữ bắt buộc MEXT/JASSO/COE/JLPT/N1–N5/EJU/Tokutei. Chỉ bổ sung thực thể đã xác định; tên chưa có trong danh sách vẫn có thể bị nhận sai. Cờ `PII_UNCERTAIN` dùng khi việc nhận diện không chắc, ví dụ tên Latin đơn do mô hình nhận diện thiếu ngữ cảnh hoặc không ánh xạ được vị trí. Cần đọc mẫu QA để tìm các lỗi chưa được phát hiện.

## Lý do cần duyệt và bị loại

Tên cột vẫn bằng tiếng Anh, nhưng lời giải thích bằng tiếng Việt để nhóm đọc được ngay. `review_reason` trong `can_duyet.csv` ghi đủ lý do chưa tự động đạt và việc cần kiểm tra; từ viết tắt mơ hồ được nêu cụ thể cùng các cách hiểu. `drop_reason` trong `chi_tiet/da_loai.csv` ghi nguyên nhân loại; nếu sai mốc ngày thì nêu ngày đăng và mốc cho phép, nếu trùng thì nêu bản tham chiếu. Một dòng có nhiều lý do sẽ được liệt kê đầy đủ.

`reasons`, `automatic_reasons` và `drop_reason_codes` trong bản chi tiết vẫn giữ mã để kiểm tra chương trình. Giao diện duyệt và CSV dùng cùng lời giải thích. Dòng người dùng chọn Loại ghi rõ đó là quyết định thủ công, kèm ghi chú đã ẩn danh nếu người duyệt có điền; chương trình không tự bịa lý do thay người duyệt. Chờ duyệt chưa có nghĩa là đã bị loại.

## Trạng thái và ghi chú

- **PASS:** đủ điều kiện, không còn cờ chặn. Che thông tin thành công chỉ ghi trong `processing_notes`, không tự đưa vào REVIEW.
- **REVIEW:** chưa rõ ngày/ngôn ngữ/phạm vi, viết tắt đa nghĩa, nghi nhận diện thông tin cá nhân, gần trùng hoặc lỗi nguồn/metadata cần kiểm tra. Giữ nội dung để duyệt, không tự xóa từ mơ hồ.
- **DROP:** trước mốc, ngôn ngữ khác/phạm vi khác xác định rõ, bản sao đủ căn cứ, spam rõ, rỗng/chỉ tương tác, lỗi dòng CSV không thể ánh xạ hoặc người duyệt chọn Loại. Có `drop_reason`.

Câu xen từ mượn/tên trường Nhật/Anh vẫn có thể PASS khi tiếng Việt là chính. Việc xác định ngôn ngữ và phạm vi dùng quy tắc, không bảo đảm nhận ra mọi ngôn ngữ hay mọi cách diễn đạt. Những trường hợp chưa chắc được REVIEW. Câu nhắc cả Nhật và nước khác không bị loại chỉ vì có tên nước khác.

Trùng hoàn toàn được xét cả câu ngắn, trên văn bản trước che tên để không gộp hai câu khác nhau chỉ vì cùng bị che thành `[TEN]`. Bản có lỗi metadata không được dùng làm bằng chứng rằng một bản sao đã đủ điều kiện. Gần trùng khác chữ vẫn cần duyệt; không tự bỏ khác biệt phủ định/số liệu. Bản chỉ khác dấu câu nhưng có cùng chuỗi từ có thể bị loại khi không có cờ khác.

## Bản nhẹ và bản nặng

`clean_light.csv`: đã ẩn danh, chuẩn hóa viết tắt, chữ thường, bỏ nhiễu/dấu câu; còn stopword để đọc nội dung. `clean_heavy.csv`: cùng tập mã dòng, đã tách từ/ghép cụm và bỏ stopword, dùng TF-IDF/LDA/Word Cloud. Dùng bản nhẹ khi gán nhãn; bản nặng không phải câu văn nguyên vẹn.

Bắt buộc giữ nhóm phủ định và các từ **không, chưa, đừng, được, muốn, cần, phải, vì, nên, đang, sẽ**. Cấu hình đưa chúng vào stopword sẽ báo lỗi. `vào` độc lập có thể bị bỏ; `đầu_vào` không bị cắt. Số tiền, số thập phân, đơn vị, N1–N5 và thuật ngữ được bảo vệ. Dấu phẩy số thập phân Việt Nam đổi sang dấu chấm; nhóm nghìn bằng dấu chấm được bỏ theo quy ước Việt Nam.

Từ điển teencode ngoại tuyến trong `data/` gồm 3.506 mục gốc, không đồng nghĩa mọi mục được tự thay. Xem `data/NOTICE.md` để giữ ghi công và điều khoản dữ liệu. `teencode_policy.json` chọn mục được tự sửa/giữ lại/chờ duyệt; `replacements.json` là bổ sung của nhóm. Các từ nhiều nghĩa như `víe` giữ nguyên nếu chưa đủ ngữ cảnh. Nhật ký ghi REPLACE/REVIEW/SUGGEST; SUGGEST không tự đổi văn bản.

## Cột CSV thống nhất tiếng Anh

Tên cột của mọi CSV dùng tiếng Anh; nội dung câu, ghi chú xử lý và giao diện vẫn giữ tiếng Việt. Không đổi cấu trúc 13 cột đầu vào.

- `clean_light.csv` có đúng 7 cột: `record_id`, `platform`, `content_type`, `published_at`, `original_text`, `cleaned_text`, `status`.
- `clean_heavy.csv` có đúng 7 cột tương ứng, thay `cleaned_text` bằng `analysis_text`.
- `can_duyet.csv` có 11 cột: 7 cột của bản nhẹ, thêm `review_reason`, `decision`, `reviewer`, `notes`.
- Các trường `processing_notes`, `drop_reason`, `is_qa_sample`, `row_ref`, `run_id` và chi tiết kỹ thuật nằm trong `chi_tiet/`. Bản chi tiết giữ 13 cột đầu cùng các cột xử lý; URL gốc vẫn chỉ có trong bản nội bộ.

`record_id` ở đầu ra là mã duy nhất do chương trình sinh, gắn với dòng và phiên bản lượt chạy để nối bảng và tránh duyệt nhầm. Mã này giống nhau giữa bản gọn, bản chi tiết và bản nội bộ; ổn định qua các lượt duyệt cùng đầu vào/cấu hình. `input_record_id` trong bản chi tiết giữ bí danh của mã đầu vào, còn `row_ref` dùng đối chiếu tệp/dòng gốc. Không tự sửa `record_id` trong phiếu.

## Viết tắt xưng hô và học tập

`e → em`, `c3 → cấp 3`, `gdtx → giáo dục thường xuyên` được chuẩn hóa tự động; `a → anh` khi có ngữ cảnh xưng hô như “a cho e hỏi”, “cảm ơn a”. “A/c cho em” được đổi thành “anh chị cho em”. `c → chị` chỉ khi ngữ cảnh đủ rõ như “c cho em hỏi”; nếu chưa rõ, giữ nguyên và chỉ gợi ý “cậu / chị / con”. Câu vẫn có thể REVIEW vì thiếu ngày, chưa rõ phạm vi hoặc nguyên nhân khác.

Bảo vệ các ký hiệu như vitamin A/E/C, nhóm máu A, đáp án C, Citroen C3, lớp C3. Từ điển thô giữ nguyên để kiểm tra nguồn; `excluded_suggestion_terms` trong chính sách loại cách giải nghĩa thô tục khỏi gợi ý và nhật ký, đồng thời ngăn tự chèn cách giải nghĩa đó vào bản sạch. Đây là lọc gợi ý do chương trình sinh, không phải tự xóa mọi từ thô tục vốn có trong dữ liệu gốc. Có thể bổ sung danh sách loại gợi ý khi nhóm gặp trường hợp mới.

## Chỉ bốn CSV chính

- `clean_light.csv`: các dòng PASS, bản nhẹ.
- `clean_heavy.csv`: cùng mã dòng và thứ tự với bản nhẹ.
- `can_duyet.csv`: chỉ REVIEW, có bản trước/sau đã ẩn danh và `review_reason`, `decision`, `reviewer`, `notes`. Thông tin định danh lượt chạy được đọc từ bản chi tiết khi áp dụng phiếu.
- `thong_ke.csv`: số lượng theo bước; dòng `tong_ket` có PASS/REVIEW/DROP, mục tiêu 500, `missing_entries`, cảnh báo thiếu đúng số lượng. Chỉ cộng `removed` của các dòng bước, dòng tổng không lặp lại số bị loại.

`chi_tiet/` chứa `da_dat.csv`, `review_details.csv`, `da_loai.csv`, `mau_kiem_tra_qa.csv`, `before_after.csv`, `lich_su_duyet.csv`, `errors.csv`, `teencode_log.csv`, `summary.json`. `NOI_BO/REVIEW_CO_URL.csv` chỉ để nhóm đối chiếu URL nguồn; không đưa tệp này lên GitHub.

QA mặc định chọn ngẫu nhiên tái lập 40 dòng từ PASS, cho cấu hình từ 30 đến 50. Nếu PASS ít hơn cỡ mẫu thì lấy toàn bộ PASS, tuyệt đối không bù bằng REVIEW/DROP. `is_qa_sample` độc lập với `status`; QA không xuất vào `can_duyet.csv`. Thay dữ liệu hoặc duyệt thêm có thể thay tập mẫu. Nếu PASS dưới 500, cảnh báo hiện trên giao diện và thống kê; không tự nâng REVIEW thành PASS.

## Tránh chọn nhầm file khi duyệt

Để duyệt ngay, bấm **Mở file cần duyệt…** và chọn `can_duyet.csv`. Nút này dùng được ngay khi mở chương trình. Giữ file cùng thư mục `chi_tiet/` của lượt chạy đó. Nếu chọn `can_duyet.csv` qua nút **Chọn tệp CSV**, chương trình cũng chuyển sang luồng duyệt.

Các lượt chạy mới qua giao diện nhớ đường dẫn CSV gốc trong `NOI_BO/input_sources.json`. Có thể mở và đọc danh sách cần duyệt ngay cả khi chưa liên kết file gốc. Khi bấm Giữ/Loại/Để sau, nếu chưa tìm được file gốc, chương trình yêu cầu chọn CSV cào gốc đi kèm; không cần bấm Chạy làm sạch. File gốc không bị sửa. Có thể dùng cách cũ: chọn CSV gốc → **Mở kết quả đã có…** → chọn thư mục kết quả. Kết quả ghép nhiều CSV gốc cần áp dụng bằng dòng lệnh với đầy đủ các tệp theo đúng thứ tự.

Ô **Tệp CSV đầu vào** dành cho dữ liệu cào gốc 13 cột khi chạy làm sạch, ví dụ `facebook_data_2022_2026.csv`. Không dùng `clean_light.csv` hoặc bản chi tiết làm dữ liệu cào gốc. Nếu đã điền quyết định bằng Excel, chọn phiếu ở nút **Áp dụng phiếu duyệt…** sau khi chọn CSV gốc.

## Duyệt nhiều dòng trên giao diện

1. Bấm **Mở file cần duyệt** → chọn `can_duyet.csv`, hoặc **Mở thư mục kết quả cũ**. Cả hai nút dùng được ngay khi mở chương trình, không cần chọn hay lọc CSV gốc trước. Sau khi chạy làm sạch cũng có thể bấm **Duyệt nhiều dòng**.
2. Nhập tên hoặc mã người duyệt, ví dụ Nam lê hoặc TV1. Chọn một dòng để đọc đầy đủ bản trước/sau; giữ Ctrl/Shift để chọn nhiều dòng, hoặc bấm **Chọn tất cả**.
3. Bấm **Giữ dòng đã chọn**, **Loại dòng đã chọn** hoặc **Để sau**. Không tự xác nhận giữ những câu chưa đọc. Giữ không tự sửa nghĩa của từ còn mơ hồ.
4. Chờ xử lý xong: danh sách, hai bản sạch, danh sách loại, QA và thống kê cập nhật cùng nhau. PASS cũ nằm trước, những dòng Giữ mới được nối vào sau. Quyết định các lượt trước được mang theo, không mất khi duyệt tiếp.

**Tiếp tục phiên trước** mở đúng thư mục kết quả mới nhất đã mở/lưu thành công trên giao diện, kể cả sau khi đóng chương trình. Đường dẫn đang mở được hiển thị để đối chiếu. Phiên được nhớ tại `ket_qua/NOI_BO/gui_session.json`, không đưa lên GitHub. Lần đầu sử dụng bản cập nhật chưa có phiên nhớ: chọn file cần duyệt trong bộ kết quả đã duyệt gần nhất một lần.

Mỗi lượt áp dụng tạo một thư mục kết quả mới hoàn chỉnh rồi giao diện chuyển sang thư mục đó. Không sửa từng CSV đang mở vì có thể khiến hai bản mất đồng bộ; bản trước được giữ để đối chiếu. Nếu ghi thất bại, giao diện giữ kết quả trước, không công bố nửa bộ tệp.

Không thể Giữ một dòng có lỗi ngày/metadata bắt buộc hoặc đã bị loại tự động. Sửa bản sao CSV và chạy lại khi cần sửa nguồn. Phiếu duyệt gắn với đúng đầu vào, thứ tự tệp, cấu hình, code và phiên bản Underthesea; không dùng phiếu cũ sau khi thay quy tắc.

Có thể điền KEEP/DROP/ESCALATE cùng mã người duyệt trong `can_duyet.csv` rồi bấm **Áp dụng phiếu duyệt…**. Giữ phiếu trong đúng thư mục kết quả, bên cạnh thư mục `chi_tiet/` chứa `review_details.csv` và `lich_su_duyet.csv`. Nếu di chuyển, sao chép cả thư mục kết quả. Chỉ sửa `decision`, `reviewer`, `notes`; chương trình kiểm tra các cột nội dung và mã dòng để tránh áp dụng nhầm. Mất bản chi tiết hoặc dùng phiếu của lượt khác sẽ báo lỗi, không xuất kết quả dở dang.

## Chạy bằng lệnh và kiểm thử

```powershell
.\.venv\Scripts\python.exe -X utf8 -B .\cleaning_pipeline\clean.py --input .\cleaning_pipeline\sample_input.csv --output .\cleaning_pipeline\ket_qua\chay_mau_moi --local-review
.\.venv\Scripts\python.exe -X utf8 -B -m unittest discover -s cleaning_pipeline
```

`--input` có thể nhận nhiều CSV để dò trùng xuyên nguồn. Chọn thư mục đầu ra chưa tồn tại. CSV mẫu tổng hợp có 18 dòng. Kiểm thử bao gồm thứ tự làm sạch, whitelist trước NER, Unicode tách dấu, giữ phủ định/thời gian, QA chỉ PASS, dữ liệu gốc không đổi, quyết định qua nhiều lượt, đồng bộ xuất và bố cục giao diện ở cửa sổ nhỏ.

Bản GitHub chỉ gồm bộ lọc CSV, không gồm bộ cào dữ liệu, API key, CSV thật hay môi trường `.venv`. Kết quả thực tế cần được đánh giá bằng mẫu đọc thủ công; tỷ lệ PASS không phải tỷ lệ làm sạch chính xác.

Tên/mã người duyệt được giữ đúng như nhập (chỉ bỏ khoảng trắng ở hai đầu), trong cột `reviewer` của `chi_tiet/lich_su_duyet.csv` và các bản chi tiết. Đây là thông tin thành viên xử lý dữ liệu, không phải tên người được cào trong nội dung. Các bản sạch vẫn ẩn danh nội dung như trước. Mã RV đã lưu từ bản cũ được giữ nguyên vì không có bảng đối chiếu tên gốc; không suy đoán người duyệt cho các quyết định cũ. Bản cập nhật có cầu nối kiểm tra đúng dữ liệu/cấu hình/quy tắc của phiên bản ngay trước để tiếp tục duyệt mà giữ mã dòng và lịch sử.

## Tốc độ xử lý bài dài và tiến độ

Bản cập nhật dùng `fast_ner.py` cho Underthesea 9.5.0: giữ nguyên mô hình, mẫu đặc trưng và toàn bộ ngữ cảnh, chỉ bỏ thao tác quét lại toàn bài trong mỗi phép tính đặc trưng. Không cắt bớt văn bản; không sửa thư viện đã cài. Phiên bản Underthesea khác dùng đường xử lý gốc. Kiểm thử đối chiếu đặc trưng của cả ba mô hình và kết quả nhận diện tên với thư viện gốc.

Giao diện hiển thị bước hiện tại, số dòng đã xử lý của bước đó và thời gian đã chạy. Số dòng này không phải phần trăm hoàn tất toàn bộ pipeline. Các bước kiểm tra trùng và xuất tệp có thông báo riêng.

Đo thực tế ngày 30/11/2026: file 594 dòng (đã chuẩn hóa ngày), bản cập nhật hoàn thành trong 73,51 giây trên máy kiểm thử. Đây không phải cam kết thời gian cho mọi máy/dữ liệu. Cửa sổ đã mở trước khi cập nhật vẫn chạy code cũ; cần mở cửa sổ mới để dùng bản tối ưu. Quy tắc kiểm tra phiên gắn với mã nguồn vẫn áp dụng: để duyệt với bản này, dùng kết quả tạo bởi bản này; các thư mục kết quả cũ được giữ nguyên.
