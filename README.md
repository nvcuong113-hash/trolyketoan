# Trợ lý Kế toán SME

## Kiến trúc
- Streamlit: xử lý tệp kế toán trong bộ nhớ phiên, không lưu sao kê/hóa đơn/sổ kế toán vào database.
- Supabase: chỉ lưu user, profile, subscription, payment metadata và văn bản pháp luật công khai trong private Storage; không lưu sổ sách khách hàng.
- FastAPI: nhận webhook SePay độc lập.
- Static GEO site: thư mục web/, deploy Cloudflare Pages với output directory web.
- Legal RAG: nạp văn bản chính thức theo metadata hiệu lực; chỉ tài liệu được quản trị viên xác nhận mới được truy xuất.

## Giao diện và màu sắc
- Theme Streamlit được khóa mặc định ở chế độ sáng trong `.streamlit/config.toml`; màu chữ, màu nền và bảng màu cảnh báo/thành công/lỗi được khai báo tập trung.
- CSS trong `app.py` chỉ xử lý các thành phần cần tạo kiểu riêng. Các quy tắc ép màu chữ chung lên thông báo trạng thái đã được loại bỏ để tránh chữ tối trên nền cảnh báo tối.
- Nút chính, nút phụ, nút tải file, nút đang bị khóa, uploader, ô nhập, checkbox và menu bên trái có cặp màu riêng, ưu tiên độ tương phản.
- Giới hạn tải tệp của Streamlit đặt ở 100 MB/tệp để không quảng cáo mức 200 MB trong khi quy trình tiếp nhận chỉ nhận tối đa 100 MB/lượt.

## Chạy Streamlit local
1. Sao chép .env.example thành .env và điền cấu hình local; .env đã được .gitignore.
```bash
python -m venv .venv
pip install -r requirements.txt
pip install -r requirements-dev.txt
streamlit run app.py
```

## Chạy webhook backend
```bash
uvicorn billing_api:app --host 0.0.0.0 --port 8000
```

## Cấu hình Supabase
1. Tạo project Supabase.
2. Chạy toàn bộ supabase/schema.sql trong SQL Editor.
3. Lấy Project URL và Publishable Key; đặt SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY cho Streamlit.
4. Lấy Secret Key chỉ dùng phía server; đặt SUPABASE_SECRET_KEY cho webhook service và bộ nạp kho pháp lý trong Streamlit server.
5. Không bao giờ đưa Secret Key vào repo hoặc biến môi trường client-side.

## Cấu hình SePay / VietQR
- Khuyến nghị đặt SEPAY_WEBHOOK_HMAC_SECRET và chọn HMAC-SHA256 trên SePay; API Key (SEPAY_WEBHOOK_API_KEY) là phương án thay thế.
- URL webhook: /webhooks/sepay.
- Chọn sự kiện tiền vào, bật xác thực HMAC-SHA256 hoặc API Key tương ứng với biến môi trường server.
- Đặt PAYMENT_BANK, PAYMENT_ACCOUNT, PAYMENT_ACCOUNT_HOLDER; nếu tài khoản VietinBank thuộc nhóm yêu cầu prefix, bật PAYMENT_REQUIRE_SEVQR=true.
- SePay yêu cầu HTTP 200/201 và JSON {"success": true}; webhook được ghi vào hàng đợi bền vững trước khi phản hồi, xử lý nền và cron worker thử lại. DB chống trùng theo transaction ID.
- Dùng tính năng gửi thử webhook trước khi nhận tiền thật.

## Cấu hình AI RAG
- Đặt GEMINI_API_KEY và GEMINI_MODEL=gemini-3.5-flash-lite phía server Streamlit cho tư vấn RAG; chỉ trả lời theo trích đoạn pháp lý đã xác minh.
- Nạp file PDF có text / DOCX / TXT / MD của văn bản pháp luật chính thức.
- Điền số hiệu, ngày hiệu lực và URL nguồn; chỉ chọn "Còn hiệu lực" khi đã kiểm chứng.
- Tài khoản quản trị được allowlist bằng LEGAL_ADMIN_USER_IDS có thể xuất bản văn bản vào private Supabase Storage; mọi phiên người dùng chỉ tải các văn bản còn hiệu lực để truy xuất. Cần SUPABASE_SECRET_KEY phía server.

## AI OCR chứng từ & mapping (FR-09)
- Cấu hình `GEMINI_API_KEY` và tùy chọn `GEMINI_MODEL` (mặc định `gemini-3.5-flash-lite`) trong Streamlit Secrets.
- Hỗ trợ PDF, PNG, JPG/JPEG tối đa 25 MB/tệp; tối đa 15 tệp/lượt. PDF được gửi dưới dạng Interactions input `document`; ảnh dùng input `image`.
- Nội dung được gửi inline bằng base64 tới Gemini Interactions API với `store=false`; ứng dụng không dùng Gemini Files API, không ghi file lên ổ đĩa và không lưu chứng từ kế toán vào Supabase. Người dùng phải chủ động tick xác nhận trước khi OCR.
- **Lưu ý dữ liệu:** Free Tier của Gemini API có thể sử dụng nội dung được gửi để cải thiện sản phẩm theo bảng giá/điều khoản Google. Không tải chứng từ chứa dữ liệu mật hoặc dữ liệu khách hàng thật lên Free Tier nếu chưa được tổ chức cho phép và rà soát điều khoản. `store=false` không thay thế các điều khoản xử lý dữ liệu của Google.
- Sau OCR, kiểm tra/sửa dữ liệu nhận diện trước khi mapping. Engine giữ nguyên hậu tố MST chi nhánh, chuẩn hóa số 0 đầu số hóa đơn, gộp dòng thuế suất và không tự ghép khi MST xung đột hoặc có nhiều ứng viên.
- Mapping hóa đơn–sao kê/UNC chỉ là đề xuất trong phiên. Kế toán xác nhận thủ công; không tự hạch toán hoặc cập nhật sổ kế toán.
- Đối chiếu bảng kê hỗ trợ biến thể header ngân hàng Việt Nam như `Phát sinh Nợ/Có`, `PS Nợ/Có`, `Ngày GD`, `Diễn giải`, `Mã GD`; dòng có cả Nợ và Có bị đưa về chiều `unknown` và không tự mapping.
- Cùng một `GEMINI_API_KEY` được dùng cho OCR FR-09 và tư vấn pháp lý FR-07; ứng dụng không còn phụ thuộc OpenAI API.

## Kiểm thử
```bash
python -m compileall -q app.py core.py accounting_extensions.py auth_service.py billing_api.py legal_rag.py legal_storage.py process_billing_queue.py document_ai.py gemini_client.py sample_data.py
pytest -q
```

## File mẫu dùng thử
Mỗi phân hệ có nút tải file mẫu trực tiếp trong giao diện. FR-02 có ZIP XML mẫu với chữ ký placeholder (không phải chữ ký số thật); FR-07 có file câu hỏi mẫu, không giả làm văn bản pháp luật. Bộ mẫu được sinh bằng `BytesIO` trong RAM, không ghi file lên server.

## Các nghiệp vụ đã có
- FR-01: đối soát tiền vào, ghép hóa đơn trả gộp cùng đối tác; gợi ý phân loại tiền ra.
- FR-02: đọc XML/ZIP; phân loại Đủ chứng từ, Thiếu hóa đơn (Nợ chứng từ), Hóa đơn treo dựa trên khoản chi, nhà cung cấp và số tiền.
- FR-03: staging; xuất báo cáo nội bộ; ánh xạ vào mẫu Excel do người dùng tải từ đúng phân hệ/phiên bản MISA AMIS. Kế toán kiểm tra rồi tự import vào AMIS; Trợ lý Kế toán không ghi sổ.
- FR-04: tuổi nợ và mẫu nhắc công nợ/nhắc hóa đơn/hoàn ứng.
- FR-05: 6 nhóm cảnh báo sơ bộ gồm âm quỹ, thiếu tài khoản, rà soát tiền mặt, lệch VAT, tài khoản bất thường/dòng trùng, cân đối phát sinh và kết chuyển.
- FR-06: báo cáo dòng tiền; P&L ước tính và Top 5 phải thu/phải trả khi có sổ chi tiết.
- FR-07: legal RAG cục bộ theo văn bản đã nạp, trích đoạn nguồn và phiếu checklist.
- FR-08: Supabase Auth, gói thuê bao, tạo payment order, QR, SePay webhook và kích hoạt subscription.

## Giới hạn / việc cần nghiệm thu với dữ liệu thật
- MISA AMIS là phần mềm kế toán chính thức và nơi ghi sổ của doanh nghiệp. File ánh xạ hiện có chỉ hoạt động khi người dùng cung cấp mẫu Excel lấy trực tiếp từ đúng phân hệ/phiên bản AMIS; không tuyên bố tương thích mọi phân hệ, không kết nối API, không tự import, không ghi sổ và không đồng bộ ngược. Workbook FR-10 là bộ hồ sơ kiểm soát/working paper, KHÔNG phải mẫu import native của MISA AMIS. Cần bộ mẫu AMIS thực tế để hoàn thiện mapping theo từng phân hệ.
- Chưa triển khai tích hợp VACOM vì phần mềm kế toán đang sử dụng là MISA AMIS.
- Chữ ký số XML chưa được xác thực mật mã; chưa kết nối tra cứu trạng thái hóa đơn trên cổng Thuế.
- Legal corpus chưa được đóng gói sẵn; cần người quản trị nạp văn bản, kiểm tra hiệu lực và xác nhận metadata. Tệp được lưu ở Supabase Storage private; chỉ URL nguồn chính thức được chấp nhận. Không bật kết luận nếu không có văn bản phù hợp.
- P&L là ước tính theo tài khoản và cần map theo hệ thống tài khoản / chế độ kế toán doanh nghiệp.
- 20 triệu không được hard-code làm ngưỡng thuế cố định; cần xác định điều kiện theo từng loại thuế, kỳ và văn bản áp dụng.
- SePay/Supabase chưa thể nhận tiền thật cho đến khi chủ tài khoản cung cấp và cấu hình credentials, tài khoản ngân hàng và webhook. HMAC theo raw body + timestamp; API Key là phương án dự phòng. Cấu hình IP allowlist và kiểm tra đối soát giao dịch định kỳ trước production.
- Dữ liệu tạm được xóa sau download theo mặc định và có nút xóa thủ công. Session TTL được kiểm tra khi Streamlit rerun; không đảm bảo xóa tức thì nếu browser treo/worker vẫn giữ phiên.
- FR-10: kiểm kê ZIP hồ sơ nhập khẩu theo thư mục mã LOG; phân loại sơ bộ PDF/Excel dựa trên tên file, kiểm tra cấu trúc PDF và lớp text cục bộ, không OCR/gửi dữ liệu ra ngoài; tiếp nhận bảng giá nhập Zhelu; gán mã LOG thủ công; phân bổ chi phí theo giá trị/số lượng/chia đều/tỷ trọng nhập; chỉ tính chi phí vào giá vốn khi kế toán tick xác nhận; xuất working paper phục vụ kiểm soát trước khi thao tác trên MISA AMIS.
- FR-10 xử lý trong RAM theo phiên, không lưu hồ sơ nhập khẩu/giá vốn vào Supabase. Cần đối chiếu chứng từ gốc và quy định kế toán về giá gốc hàng tồn kho trước khi duyệt khoản chi được vốn hóa.
- CI có benchmark hồi quy 5.000 dòng/3 giây trên GitHub runner; vẫn cần benchmark với mẫu thực tế từng ngân hàng trước khi cam kết SLA production.

## Deploy
- Streamlit Community Cloud: chọn repository, branch, main file app.py, cấu hình secrets theo .env.example.
- Webhook API: deploy billing_api.py lên Render/Railway/VPS và cấu hình biến môi trường server-only.
- Static front door: Cloudflare Pages, output directory web. Trước khi public, cập nhật window.TROLY_APP_URL trong web/config.js sang URL Streamlit thực tế.

## FR-10 · Hồ sơ nhập khẩu và kiểm soát giá vốn
- Kiểm kê ZIP theo thư mục mã LOG; danh mục file hiển thị loại chứng từ gợi ý, định dạng, kích thước, số trang PDF và dấu hiệu có lớp text. Nhận diện dựa trên tên file, không phải kết luận nội dung pháp lý.
- Tệp ZIP chỉ được đọc trong bộ nhớ. Không tự giải nén ra ổ đĩa, không OCR, không gửi PDF/Excel sang Gemini, không lưu chứng từ vào Supabase.
- Bảng giá nhập Zhelu được chuẩn hóa thành danh sách mặt hàng, số lượng, giá trị mua, giá vốn dự kiến về kho, phí dịch vụ dự kiến, tỷ giá và đơn giá. Kế toán/XNK phải gán mã LOG cho từng mặt hàng.
- Kế toán nhập chi phí thực tế từng lô LOG. Hệ thống không tự gộp chéo lô; chi phí chỉ được đưa vào giá vốn khi có lựa chọn xác nhận riêng. VAT đầu vào không tự động được đưa vào giá vốn.
- Phân bổ theo giá trị, số lượng, chia đều hoặc tỷ trọng do kế toán nhập. Đây là công cụ tính toán hỗ trợ, không thay thế đánh giá bản chất chi phí, chính sách kế toán và hồ sơ chứng từ.
- Workbook xuất ra là bộ hồ sơ kiểm soát trước khi nhập MISA AMIS, KHÔNG phải template import AMIS. MISA AMIS tiếp tục là sổ kế toán chính thức; không có chức năng tự ghi sổ hoặc write-back.

## FR-11 · Tiếp nhận hàng loạt bằng kéo thả và OCR
- Một vùng kéo thả nhận nhiều PDF, ảnh, XML, XLSX, XLS, CSV và ZIP; có thể thả cả gói hồ sơ đã gom theo thư mục mã LOG.
- ZIP được mở trong RAM và nhóm lại theo mã LOG; không giải nén ra ổ đĩa. Bỏ qua đường dẫn nguy hiểm, giới hạn tối đa 150 tệp sau khi mở ZIP, 100 MB tổng dung lượng và 300 entry/ZIP.
- XML hóa đơn được đọc cục bộ; bảng tính được nhận diện sơ bộ thành sao kê, bảng kê hóa đơn, bảng dự kiến giá nhập hoặc bảng tính khác. Sao kê Excel được chuẩn hóa các cột Nợ/Có và đưa vào lưới giao dịch mà không cần map thủ công.
- PDF/ảnh chỉ được gửi OCR tới Gemini sau khi người dùng tick xác nhận. Mỗi lô OCR tối đa 15 tệp; mỗi tệp tối đa 25 MB; dùng model GEMINI_MODEL. Trường thiếu/không chắc được đưa vào lưới sửa trước khi kế toán tải kết quả.
- Trùng nội dung file được phát hiện bằng SHA-256 trong phiên và bỏ qua lần xử lý lặp; không lưu hash/file vào database.
- Kế toán chỉ cần rà soát dữ liệu OCR, sửa trường chưa đúng và xuất bộ Excel kết quả; không tự hạch toán hoặc ghi sổ vào MISA AMIS.
- OCR có gửi nội dung PDF/ảnh cho Google Gemini API; phải được tổ chức cho phép và rà soát điều khoản dữ liệu trước khi dùng chứng từ thật. XML/Excel/CSV được đọc cục bộ.
