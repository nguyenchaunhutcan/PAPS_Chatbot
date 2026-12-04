"""
Cross-Encoder Re-ranking (Chấm điểm và xếp hạng lại)
=====================================================
Sau khi Hybrid Retriever (FAISS + BM25) tìm ra được một danh sách tài liệu
(Ví dụ: 20 tài liệu), ta sẽ đưa 20 tài liệu này qua một màng lọc cuối cùng
gọi là Cross-Encoder.

Tại sao phải cần Cross-Encoder?
- Bi-encoder (FAISS) đọc Câu hỏi và Tài liệu một cách ĐỘC LẬP rồi so sánh.
- Cross-Encoder đọc CÙNG LÚC cả (Câu hỏi + Tài liệu), phân tích sự liên kết 
  giữa từng chữ trong câu hỏi với từng chữ trong tài liệu.
-> Kết quả: Cross-Encoder chấm điểm chính xác hơn GẤP NHIỀU LẦN FAISS,
   nhưng tốc độ rất chậm. Do đó ta chỉ dùng nó để chấm lại Top 20 kết quả 
   chứ không dùng để tìm kiếm trên toàn bộ dữ liệu.
"""

from langchain_core.documents import Document
from sentence_transformers import CrossEncoder

from ..config import RERANKER_MODEL, TOP_K_RERANK


class CrossEncoderReranker:
    """
    Công cụ chấm điểm và xếp hạng lại tài liệu.
    """

    def __init__(self, model_name: str = RERANKER_MODEL):
        print(f"   -> Tải Cross-Encoder Re-ranker: {model_name}")
        # Khởi tạo mô hình AI
        self.model = CrossEncoder(model_name)

    def rerank(
        self,
        query: str,
        documents: list[Document],
        top_n: int = TOP_K_RERANK,
    ) -> list[Document]:
        """
        Nhận vào 1 câu hỏi và danh sách các tài liệu (thường là 20-30 cái).
        Trả về danh sách tài liệu đã được sắp xếp lại từ điểm cao xuống thấp (chỉ lấy Top N).
        """
        if not documents:
            return []

        # Tạo các cặp (Câu hỏi, Tài liệu) để đưa vào mô hình
        pairs = [(query, doc.page_content) for doc in documents]
        
        # Mô hình chấm điểm đồng loạt (Rất nặng về tính toán)
        scores = self.model.predict(pairs)

        # Gắn điểm số vào từng tài liệu và sắp xếp giảm dần
        scored = sorted(zip(scores, documents), key=lambda x: x[0], reverse=True)
        
        # Cắt lấy danh sách tài liệu tốt nhất (Ví dụ lấy Top 5)
        top_docs = [doc for _, doc in scored[:top_n]]

        # Ghi lại điểm số vào metadata để dùng cho mục đích kiểm tra (Debug)
        for score, doc in scored[:top_n]:
            doc.metadata["rerank_score"] = float(score)

        return top_docs
