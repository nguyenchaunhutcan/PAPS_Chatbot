"""
Hybrid Retriever (Tìm kiếm Lai)
================================
Hệ thống này kết hợp sức mạnh của 2 phương pháp tìm kiếm:
1. Dense Retrieval (FAISS + Vector Embedding): 
   - Tìm theo "ý nghĩa" của câu.
   - Ưu điểm: Hiểu từ đồng nghĩa (Ví dụ hỏi "lệ phí" vẫn tìm ra "mức thu").
   - Nhược điểm: Kém ở việc tìm chính xác tên riêng, mã số.
2. Sparse Retrieval (BM25):
   - Tìm theo "từ khoá" chính xác.
   - Ưu điểm: Rất giỏi tìm đúng "Thông tư 04", "Quyết định 15".
   - Nhược điểm: Hỏi sai một chữ là không ra.

Sau khi 2 hệ thống tìm xong, kết quả sẽ được đem đi trộn lại (Fusion) 
bằng thuật toán RRF (Reciprocal Rank Fusion). Cuối cùng, dò ngược từ
đoạn văn nhỏ (Child) lên đoạn văn lớn (Parent) để giao cho LLM đọc.
"""

import pickle
import concurrent.futures

from langchain_community.retrievers import BM25Retriever
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from ..config import TABLE_BOOST, RRF_K, TOP_K_DENSE, TOP_K_RRF, TOP_K_SPARSE
from .rrf import reciprocal_rank_fusion


class HybridRetriever:
    """
    Bộ máy tìm kiếm kết hợp (FAISS + BM25) có khả năng:
    - Tìm song song để tăng tốc.
    - Hợp nhất kết quả bằng RRF.
    - Tra cứu ngược văn bản lớn (Parent Lookup) từ MongoDB.
    - Lưu / Tải xuống đĩa cứng (Cache).
    """

    def __init__(
        self,
        child_chunks: list[Document] | None = None,
        embeddings: Embeddings | None = None,
    ):
        # Biến chứa 2 cỗ máy tìm kiếm
        self.vectorstore: FAISS | None = None
        self.bm25_retriever: BM25Retriever | None = None

        # Nếu có truyền dữ liệu vào thì tiến hành xây dựng (Build) từ đầu
        if child_chunks and embeddings:
            print("   -> Xây dựng index FAISS từ đầu...")
            self.vectorstore = FAISS.from_documents(child_chunks, embeddings)
            
            print("   -> Xây dựng index BM25 từ đầu...")
            self.bm25_retriever = BM25Retriever.from_documents(child_chunks)
            # Thiết lập số lượng kết quả lấy ra từ BM25
            self.bm25_retriever.k = TOP_K_SPARSE

    def retrieve(self, query: str) -> list[Document]:
        """
        Thực hiện tìm kiếm với 1 câu hỏi (query).
        Trả về danh sách các Parent Document (Đoạn văn lớn).
        """
        if not self.vectorstore or not self.bm25_retriever:
            raise RuntimeError("Retriever chưa được khởi tạo đầy đủ.")
            
        # Kết nối tới MongoDB để lấy lại văn bản gốc
        from paps_chatbot.database import get_db
        db = get_db()

        # Bước 1 & 2: Chạy TÌM KIẾM SONG SONG (Multi-threading)
        # Sử dụng 2 luồng để vừa chạy mô hình Vector (FAISS), vừa chạy Từ khoá (BM25)
        # Việc này giúp giảm một nửa thời gian chờ đợi.
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            future_dense = executor.submit(self.vectorstore.similarity_search, query, k=TOP_K_DENSE)
            future_sparse = executor.submit(self.bm25_retriever.invoke, query)
            
            # Lấy kết quả từ 2 luồng (Đây là các Child Chunks - Đoạn văn nhỏ)
            dense_child_chunks = future_dense.result()
            sparse_child_chunks = future_sparse.result()

        # Gắn thêm điểm thưởng (Boost) cho các Bảng biểu.
        # Lý do: Trong văn bản hành chính, bảng biểu chứa cực nhiều thông tin quan trọng
        # (như thành phần hồ sơ, phí), nên nếu BM25/FAISS tìm trúng bảng, ta ưu tiên nó hơn.
        for doc in dense_child_chunks:
            if doc.metadata.get("has_table"):
                doc.metadata["boost"] = TABLE_BOOST
        for doc in sparse_child_chunks:
            if doc.metadata.get("has_table"):
                doc.metadata["boost"] = TABLE_BOOST

        # Bước 3: RRF (Hợp nhất thứ hạng)
        # Thuật toán này sẽ xem xét: Tài liệu nào vừa xuất hiện top đầu ở FAISS,
        # vừa xuất hiện top đầu ở BM25 thì sẽ được đẩy lên vị trí số 1.
        fused_results = reciprocal_rank_fusion(
            [dense_child_chunks, sparse_child_chunks], k=RRF_K, top_k=TOP_K_RRF
        )

        # Bước 4: Parent Lookup (Truy xuất ngược)
        # FAISS/BM25 chỉ tìm thấy các đoạn Child ngắn. Bây giờ ta phải lấy "parent_id"
        # của chúng, để lôi cái đoạn văn Parent to bự tương ứng từ cơ sở dữ liệu lên.
        parent_ids = set()
        for doc in fused_results:
            if doc.metadata.get("parent_id"):
                parent_ids.add(doc.metadata["parent_id"])

        # Đảm bảo giữ đúng thứ tự xếp hạng ngon lành mà thuật toán RRF vừa tạo ra
        ordered_parent_ids = [
            p_id for p_id in [d.metadata.get("parent_id") for d in fused_results]
            if p_id in parent_ids
        ]
        # Xoá các ID trùng lặp (nhiều Child có thể chung 1 Parent)
        unique_ordered_parent_ids = list(dict.fromkeys(ordered_parent_ids))

        # Vào MongoDB lấy tài liệu Parent ra
        parent_docs = []
        for pid in unique_ordered_parent_ids:
            doc_data = db.parent_documents.find_one({"_id": pid})
            if doc_data:
                # Đóng gói lại thành object Document của LangChain
                parent_docs.append(Document(
                    page_content=doc_data.get("page_content", ""),
                    metadata=doc_data.get("metadata", {})
                ))

        return parent_docs

    def save_local(self, faiss_path: str, bm25_path: str):
        """Lưu toàn bộ cơ sở dữ liệu tìm kiếm xuống ổ cứng."""
        if not self.vectorstore or not self.bm25_retriever:
            raise ValueError("Retriever chưa được build, không thể lưu.")
        self.vectorstore.save_local(faiss_path)
        
        # BM25 không có hàm lưu sẵn, ta dùng pickle để nén thành file nhị phân
        with open(bm25_path, "wb") as f:
            pickle.dump(self.bm25_retriever, f)
        print(f"   -> Đã lưu FAISS index vào '{faiss_path}'")
        print(f"   -> Đã lưu BM25 retriever vào '{bm25_path}'")

    @classmethod
    def load_local(
        cls,
        faiss_path: str,
        bm25_path: str,
        embeddings: Embeddings,
    ):
        """Tải cơ sở dữ liệu tìm kiếm từ ổ cứng lên (Khởi động cực nhanh)."""
        retriever = cls()
        print(f"   -> Tải FAISS index từ '{faiss_path}'...")
        # Lệnh load FAISS cần báo cờ an toàn `allow_dangerous_deserialization=True`
        retriever.vectorstore = FAISS.load_local(
            faiss_path, embeddings, allow_dangerous_deserialization=True
        )
        print(f"   -> Tải BM25 retriever từ '{bm25_path}'...")
        with open(bm25_path, "rb") as f:
            retriever.bm25_retriever = pickle.load(f)
        retriever.bm25_retriever.k = TOP_K_SPARSE
        return retriever
