# Giao diện web và API

PAPS phục vụ giao diện HTML, CSS và JavaScript qua FastAPI. Backend gọi pipeline RAG và lưu tài khoản, phiên chat cùng tin nhắn trong MongoDB.

## Chạy cục bộ

Hoàn tất [cài đặt ở thư mục gốc](../README.md#cài-đặt) rồi chạy `python main.py web` bằng Python trong môi trường ảo.

| Địa chỉ | Nội dung |
| --- | --- |
| [127.0.0.1:8000](http://127.0.0.1:8000) | Giao diện chat |
| [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) | Swagger UI |
| [127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json) | OpenAPI JSON |

## Endpoint chính

| Phương thức và đường dẫn | Chức năng |
| --- | --- |
| `POST /api/register` | Tạo tài khoản từ JSON gồm `username` và `password` |
| `POST /api/login` | Đăng nhập với cùng cấu trúc JSON và nhận `access_token` |
| `GET /api/users/me` | Lấy người dùng hiện tại |
| `GET /api/sessions` và `POST /api/sessions` | Liệt kê hoặc tạo phiên chat |
| `PATCH /api/sessions/{session_id}` và `DELETE /api/sessions/{session_id}` | Đổi tên hoặc xóa phiên |
| `GET /api/sessions/{session_id}/messages` | Đọc lịch sử phiên |
| `POST /api/chat` | Hỏi đáp và nhận luồng NDJSON |
| `GET /api/open/{filename}` | Tải tệp DOCX được trích dẫn từ `Dataset/` |

Gửi header `Authorization: Bearer <access_token>` cho các endpoint người dùng, phiên chat và hỏi đáp.

## Phản hồi hội thoại

Gửi `question` cùng `history` nếu cần ngữ cảnh từ các lượt trước. Để tạo phiên mới, bỏ qua `session_id`. Để tiếp tục phiên, gửi ID thuộc tài khoản đã đăng nhập.

FastAPI trả về `application/x-ndjson`. Dòng đầu chứa `session_id`. Các dòng `chunk` mang nội dung trả lời, và dòng `metadata` mang danh sách tên tệp nguồn.

```ndjson
{"session_id":"id-cua-phien"}
{"type":"chunk","content":"Nội dung câu trả lời"}
{"type":"metadata","sources":["ChiTietTTHC_1.000656.docx"]}
```
