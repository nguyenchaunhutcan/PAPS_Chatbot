"""
PAPS Chatbot — Advanced RAG Pipeline
=====================================
Kỹ thuật được áp dụng:
  1. Layout-Aware Parsing       — Nhận diện cấu trúc tài liệu (tiêu đề, bảng, danh sách)
  2. Parent-Child Chunking      — Lưu chunk nhỏ (child) để tìm kiếm, trả về chunk lớn (parent) cho LLM
  3. Hybrid Search              — Kết hợp Dense (FAISS semantic) + Sparse (BM25 keyword)
  4. Reciprocal Rank Fusion     — Hợp nhất kết quả từ nhiều retriever theo thứ hạng
  5. Cross-Encoder Re-ranking   — Xếp lại kết quả bằng mô hình đánh giá cặp (query, doc)
  6. Query Expansion            — Tự động mở rộng câu hỏi với các từ đồng nghĩa tiếng Việt

`PAPSPipeline` là điểm vào duy nhất để build và sử dụng toàn bộ pipeline —
dùng được cả cho CLI hiện tại và cho web API sẽ phát triển sau.
"""

from .pipeline import PAPSPipeline

__all__ = ["PAPSPipeline"]
__version__ = "0.1.0"
