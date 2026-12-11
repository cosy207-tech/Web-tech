# Chatbot AI và kiểm thử TechShop

## Chạy trên Windows
1. Giải nén toàn bộ ZIP.
2. Cài Python 3.11 trở lên và chọn Add Python to PATH (hoặc cài Python Launcher `py`).
3. Nhấp đúp `CHAY_TECHSHOP.bat`. Lần đầu cần Internet để cài thư viện.
4. Truy cập http://127.0.0.1:8000. Tài khoản demo xem trong README.md.

## Chatbot
Chatbot nằm ở góc phải dưới trang. Không cần API key vẫn chạy được chế độ tư vấn theo dữ liệu sản phẩm SQLite. Để bật Gemini:
1. Tạo Gemini API key trong Google AI Studio.
2. Mở `.env`, điền `GEMINI_API_KEY=...`.
3. Khởi động lại server. API key chỉ được đọc ở backend, không gửi xuống trình duyệt.

Nếu Gemini không phản hồi, chatbot tự chuyển sang chế độ tra cứu catalog nội bộ. Không đưa API key lên Git hoặc chia sẻ ZIP chứa key.

## Kiểm thử tự động
Cài bộ công cụ dev:
```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```
Bộ test hiện có là kiểm thử API/nghiệp vụ backend. Chưa coi là chứng nhận bảo mật toàn diện; kiểm thử giao diện trình duyệt và quét bảo mật OWASP ZAP cần được chạy riêng trên môi trường thử nghiệm.
