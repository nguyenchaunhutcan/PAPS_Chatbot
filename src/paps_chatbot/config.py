"""
Cấu hình tập trung cho PAPS Chatbot.
=====================================
Tất cả các hằng số (constants) điều khiển hệ thống RAG đều được đặt ở đây.
Mục đích:
  - Dễ dàng thay đổi cấu hình (như đổi model, chỉnh thông số thuật toán) mà không cần can thiệp vào logic code.
  - Tái sử dụng đồng nhất giữa môi trường dòng lệnh (CLI) và môi trường web (API).
"""

import os
import tempfile
from pathlib import Path
from dotenv import load_dotenv

# ── 1. ĐƯỜNG DẪN DỰ ÁN VÀ THƯ MỤC LƯU TRỮ ──────────────────────────────────
# Tìm thư mục gốc của toàn bộ dự án
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")
# Thư mục chứa các file .docx mẫu
DATASET_PATH = BASE_DIR / "Dataset"

# Thư mục tạm thời của hệ điều hành để lưu bộ nhớ đệm (cache)
CACHE_DIR = Path(tempfile.gettempdir()) / "paps_chatbot_cache"
# Đường dẫn lưu file chỉ mục FAISS (Vector Database cục bộ)
FAISS_INDEX_PATH = CACHE_DIR / "faiss_index"
# Đường dẫn lưu object BM25 (Lexical Search)
BM25_RETRIEVER_PATH = CACHE_DIR / "bm25_retriever.pkl"
# File ghi chú metadata để kiểm tra cache (ngày cập nhật, số lượng file...)
CACHE_METADATA_PATH = CACHE_DIR / "cache_metadata.json"

# ── 2. CẤU HÌNH CẮT NHỎ VĂN BẢN (CHUNKING) ──────────────────────────────
# Khái niệm Parent-Child Chunking:
# - Child chunk: Đoạn văn bản ngắn, mang ý nghĩa cụ thể để làm tăng độ chính xác khi tìm kiếm (Retrieval).
# - Parent chunk: Đoạn văn bản dài bao bọc Child chunk đó. Khi Child chunk được tìm thấy, hệ thống sẽ 
#   gửi toàn bộ Parent chunk cho LLM để đảm bảo ngữ cảnh đầy đủ, không bị cụt ý.

# Cấu hình Parent Chunk (Dùng để đưa cho LLM đọc hiểu)
PARENT_CHUNK_SIZE = 2000    # Độ dài tối đa của Parent Chunk (ký tự)
PARENT_CHUNK_OVERLAP = 200  # Độ dài đoạn gối đầu giữa các Parent Chunk liền kề để tránh mất ngữ cảnh

# Cấu hình Child Chunk (Dùng để tính vector và tìm kiếm)
CHILD_CHUNK_SIZE = 400      # Độ dài tối đa của Child Chunk
CHILD_CHUNK_OVERLAP = 80    # Độ dài đoạn gối đầu giữa các Child Chunk

# ── 3. CẤU HÌNH TÌM KIẾM VÀ GỘP KẾT QUẢ (RETRIEVAL & RRF) ──────────────────
TOP_K_DENSE = 20          # Số lượng chunk tốt nhất FAISS (tìm kiếm vector) trả về ban đầu
TOP_K_SPARSE = 20         # Số lượng chunk tốt nhất BM25 (tìm kiếm từ khoá) trả về ban đầu
TOP_K_RRF = 10            # Số lượng chunk lấy ra sau khi thuật toán RRF gộp FAISS + BM25 lại
TOP_K_RERANK = 3          # Số lượng chunk xuất sắc nhất sẽ được đưa cho LLM sau khi Cross-Encoder chấm điểm lại

MAX_CHUNKS_PER_FILE = 5   # Số lượng chunk tối đa được lấy từ một file tài liệu (để tránh một file thống trị toàn bộ kết quả)

RRF_K = 60                # Hằng số K dùng trong công thức Reciprocal Rank Fusion (thông số tiêu chuẩn được khuyến nghị)
TABLE_BOOST = 1.3         # Điểm thưởng cho các chunk là BẢNG (nhân thêm 1.3 điểm) để bù đắp việc vector thường xử lý bảng kém hơn văn bản thường

# ── 4. CẤU HÌNH MÔ HÌNH AI (MODELS) ────────────────────────────────────────
# Mô hình nhúng (Embedding) tiếng Việt chạy cục bộ (miễn phí, không cần GPU mạnh)
EMBEDDING_MODEL = "keepitreal/vietnamese-sbert"

# Mô hình Cross-Encoder để chấm điểm lại (Reranking) - Hỗ trợ đa ngôn ngữ bao gồm tiếng Việt
RERANKER_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

# Mô hình Sinh ngữ (LLM) dùng để tổng hợp câu trả lời
LLM_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
LLM_TEMPERATURE = 0.0           # Temperature = 0.0 để bot trả lời một cách nhất quán, ít bị "ảo giác" (hallucination)

# ── 5. CẤU HÌNH NẠP DỮ LIỆU (DOCUMENT LOADER) ──────────────────────────────
# Biểu thức tìm kiếm (Glob pattern) để quy định loại file nào được nạp vào
DOCUMENT_GLOB = "**/*.docx"

# Danh sách các ký tự ngắt dòng ưu tiên dùng để cắt chunk (RecursiveCharacterTextSplitter)
MARKDOWN_SEPARATORS = [
    "\n#{1,6} ",     # Tách theo tiêu đề Markdown (VD: # Heading 1)
    "```\n",         # Tách theo khối code
    "\n\\*\\*\\*+\n", # Tách theo đường phân cách ngang
    "\n---+\n",      # Tách theo đường phân cách ngang
    "\n\n",          # Tách theo đoạn văn (paragraph)
    "\n",            # Tách theo từng dòng
    " ",             # Tách theo từ
    "",              # Tách theo từng ký tự (phương án cuối cùng)
]

# ── 6. CẤU HÌNH CƠ SỞ DỮ LIỆU VÀ XÁC THỰC (DATABASE & AUTH) ────────────────
# MongoDB để lưu trữ metadata và nội dung Parent Chunks
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("DB_NAME", "paps_chatbot")

# Chìa khoá bí mật dùng để mã hoá JSON Web Token (JWT) trong quá trình đăng nhập trên Web
JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM = "HS256"
