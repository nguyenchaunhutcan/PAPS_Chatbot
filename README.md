# PAPS Chatbot

**Trợ lý tra cứu thủ tục hành chính bằng tiếng Việt.**

Hỏi bằng ngôn ngữ tự nhiên về thành phần hồ sơ, trình tự thực hiện, thời hạn hoặc lệ phí. PAPS tra cứu tài liệu thủ tục, đưa các đoạn liên quan vào Gemini và trả lời kèm căn cứ tham khảo.

[![CI](https://github.com/nguyenchaunhutcan/PAPS_Chatbot/actions/workflows/ci.yml/badge.svg)](https://github.com/nguyenchaunhutcan/PAPS_Chatbot/actions/workflows/ci.yml)
![Python 3.11–3.13](https://img.shields.io/badge/Python-3.11%E2%80%933.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)

[Cài đặt](#cài-đặt) · [Sử dụng](#sử-dụng) · [Kiến trúc](#kiến-trúc) · [Kiểm thử](#kiểm-thử)

## Tính năng

- **Tìm kiếm theo ngữ nghĩa và từ khóa.** FAISS và BM25 tìm các đoạn ứng viên, RRF hợp nhất thứ hạng và Cross-Encoder xếp hạng lại.
- **Giữ ngữ cảnh tài liệu.** Bộ đọc DOCX nhận diện tiêu đề và bảng. Pipeline tìm trên đoạn con và lấy đoạn cha để giữ đủ ngữ cảnh khi sinh câu trả lời.
- **Hai cách sử dụng.** CLI hỗ trợ xem chi tiết truy xuất. Web hỗ trợ trả lời theo luồng, tải tài liệu tham khảo và lưu lịch sử theo tài khoản.

## Cài đặt

Cần Git, Python 3.11–3.13, một MongoDB đang chạy và khóa Gemini API. GitHub Actions kiểm thử với Python 3.11.

```bash
git clone https://github.com/nguyenchaunhutcan/PAPS_Chatbot.git
cd PAPS_Chatbot
python -m venv .venv
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
```

**macOS và Linux**

```bash
.venv/bin/python -m pip install -e .
cp .env.example .env
```

Điền cấu hình trong `.env`. Bạn có thể lấy khóa từ [Google AI Studio](https://aistudio.google.com/apikey).

| Biến | Mục đích | Cấu hình mẫu |
| --- | --- | --- |
| `GOOGLE_API_KEY` | Gọi Gemini API | Điền khóa của bạn |
| `GEMINI_MODEL` | Mô hình sinh câu trả lời | `gemini-3.5-flash-lite` |
| `MONGO_URI` | Kết nối MongoDB | `mongodb://localhost:27017` |
| `DB_NAME` | Cơ sở dữ liệu của dự án | `paps_chatbot` |
| `JWT_SECRET` | Ký token đăng nhập web | Tạo khóa riêng theo lệnh bên dưới |

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

## Sử dụng

Chạy lệnh từ thư mục gốc. Dùng `.\.venv\Scripts\python.exe` trên Windows hoặc `.venv/bin/python` trên macOS và Linux.

| Chế độ | Lệnh | Kết quả |
| --- | --- | --- |
| Web | `python main.py web` | Mở [127.0.0.1:8000](http://127.0.0.1:8000), tạo tài khoản rồi đăng nhập |
| CLI | `python main.py cli` | Hỏi đáp trực tiếp trong terminal |
| Trợ giúp | `python main.py --help` | Xem các lệnh và tham số |

Thử hỏi **“Thời hạn giải quyết thủ tục đăng ký khai tử là bao lâu?”** Trong CLI, nhập `debug on` để xem chi tiết truy xuất, `debug off` để tắt và `exit` để thoát.

Lần đầu chạy, ứng dụng tải mô hình nhúng và reranker từ Hugging Face, đọc tài liệu trong [Dataset](Dataset/) rồi xây chỉ mục. Các lần khởi động tiếp theo tái sử dụng chỉ mục cục bộ khi dữ liệu nguồn khớp với cache.

## Kiến trúc

```mermaid
flowchart LR
    Docs["Tài liệu DOCX"] --> Parse["Phân tích bố cục"]
    Parse --> Chunk["Chia đoạn cha – con"]
    Chunk --> Index["FAISS + BM25"]
    Chunk --> Store["Đoạn cha trong MongoDB"]
    Question["Câu hỏi tiếng Việt"] --> Route["Mở rộng truy vấn và định tuyến thủ tục"]
    Route --> Search["Truy xuất lai và gộp hạng RRF"]
    Index --> Search
    Search --> Context["Tập ứng viên và ngữ cảnh"]
    Store --> Context
    Context --> Rank["Xếp hạng lại bằng Cross-Encoder"]
    Rank --> Gemini["Gemini"]
    Gemini --> Answer["Câu trả lời và tài liệu tham khảo"]
```

| Thư mục | Vai trò |
| --- | --- |
| [`src/paps_chatbot/`](src/paps_chatbot/) | Tiền xử lý, truy xuất, dựng prompt, cấu hình và CLI |
| [`web/`](web/) | FastAPI, giao diện web và API hội thoại |
| [`Dataset/`](Dataset/) | Tài liệu DOCX dùng để tạo chỉ mục |
| [`tests/`](tests/) | Kiểm thử truy xuất và API |

Xem [hướng dẫn API web](web/README.md) để biết định dạng phản hồi theo luồng và các endpoint.

## Kiểm thử

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

Các bài kiểm thử chạy độc lập với dịch vụ Gemini và MongoDB. Dữ liệu đi kèm là bản chụp tài liệu dùng cho dự án. Khi cần thực hiện một thủ tục, hãy đối chiếu hồ sơ, lệ phí và thời hạn trên cổng dịch vụ công có thẩm quyền.
