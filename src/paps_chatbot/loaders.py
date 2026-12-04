"""
Tải tài liệu nguồn từ thư mục Dataset/.
=======================================
File này chứa hàm `load_documents` dùng để đọc các file `.docx` trong thư mục Dataset.

QUAN TRỌNG NHẤT: loader được cấu hình sử dụng mode="elements" (chế độ phần tử).
Khi dùng chế độ này, thư viện Unstructured sẽ bóc tách văn bản thành từng phần tử nhỏ 
có cấu trúc (như Tiêu đề, Đoạn văn, Bảng, Danh sách...) thay vì gộp tất cả thành 1 khối văn bản (text) duy nhất.

Lý do thiết kế:
  - Mỗi phần tử sẽ mang theo `metadata["category"]` báo hiệu nó là loại gì (Ví dụ: "Table", "Title", "Text").
  - Riêng với phần tử loại "Table", nó còn có thêm `metadata["text_as_html"]` — giúp lưu trữ 
    cấu trúc bảng (dòng, cột) dưới dạng HTML. Điều này chính xác hơn rất nhiều so với việc để bảng
    trở thành một đoạn text liền mạch vô nghĩa.
  - Sau đó, ở bước tiếp theo, lớp `LayoutAwareParser` sẽ sử dụng các `category` này để biết đoạn nào 
    là Bảng và xử lý riêng, không để bảng bị cắt ngang làm nát dữ liệu.
"""

# Import các công cụ tải file từ thư viện LangChain
from langchain_community.document_loaders import DirectoryLoader, UnstructuredWordDocumentLoader
from langchain_core.documents import Document

# Import các cấu hình đã được khai báo ở config.py
from .config import DATASET_PATH, DOCUMENT_GLOB

def load_documents() -> list[Document]:
    """
    Hàm đọc toàn bộ các tài liệu (mặc định là .docx) từ thư mục Dataset/
    Trả về một danh sách các phần tử (elements) dưới dạng đối tượng Document.
    """
    print("1. Đọc tài liệu từ thư mục Dataset/")
    
    # Sử dụng DirectoryLoader để duyệt qua toàn bộ thư mục thay vì từng file lẻ tẻ
    loader = DirectoryLoader(
        path=str(DATASET_PATH),       # Đường dẫn đến thư mục Dataset/
        glob=DOCUMENT_GLOB,           # Mẫu file cần tìm (mặc định "**/*.docx")
        exclude=["**/~*"],            # Bỏ qua các file ẩn/tạm (như file đang mở của Word bắt đầu bằng dấu ~)
        loader_cls=UnstructuredWordDocumentLoader,
        loader_kwargs={
            "mode": "elements",       # CHẾ ĐỘ QUAN TRỌNG: Bóc tách thành từng phần tử riêng biệt (như giải thích ở trên)
            
            # Lưu ý về "strategy" (Chiến lược bóc tách):
            # - "fast": Chạy nhanh nhưng đôi khi nhận diện sai bảng hoặc bố cục phức tạp.
            # - "hi_res": Nhận diện bằng AI (detectron2/onnx) cực kỳ chính xác kể cả bảng phức tạp, 
            #   nhưng cần cài thêm thư viện nặng và chạy chậm hơn. 
            # Tạm thời dùng "fast" để hệ thống nhẹ nhàng.
            "strategy": "fast",       
        },
        show_progress=True,           # Hiển thị thanh tiến trình (progress bar)
        use_multithreading=True,      # Tải nhiều file cùng lúc để tăng tốc độ
    )
    
    # Thực hiện quá trình đọc và tải dữ liệu lên bộ nhớ
    documents = loader.load()
    
    # Kiểm tra nếu thư mục rỗng thì báo lỗi
    if not documents:
        raise RuntimeError(f"Không tìm thấy file .docx nào trong {DATASET_PATH}")
        
    print(f"   -> Đọc xong {len(documents)} phần tử (elements) từ tài liệu")
    return documents
