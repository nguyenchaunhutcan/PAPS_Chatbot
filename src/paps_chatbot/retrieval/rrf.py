"""
Reciprocal Rank Fusion (RRF) - Thuật toán Hợp nhất Thứ hạng
============================================================
Khi chúng ta dùng 2 công cụ tìm kiếm khác nhau (FAISS và BM25),
chúng sẽ trả về 2 danh sách kết quả, với 2 loại "điểm số" khác nhau hoàn toàn.
- FAISS trả về điểm Vector (ví dụ: 0.85, 0.92)
- BM25 trả về điểm Từ khoá (ví dụ: 15.4, 22.1)
Rất khó để so sánh trực tiếp điểm 0.85 với 15.4 xem ai lớn hơn.

Thuật toán RRF giải quyết việc này bằng cách: KHÔNG NHÌN VÀO ĐIỂM SỐ, MÀ NHÌN VÀO THỨ HẠNG.
- Tài liệu A đứng Top 1 bên FAISS, nhưng không có mặt bên BM25.
- Tài liệu B đứng Top 2 bên FAISS, và Top 1 bên BM25.
-> RRF sẽ đánh giá Tài liệu B cao hơn Tài liệu A, vì nó được cả 2 bên "bỏ phiếu".

Công thức RRF: Điểm RRF = 1 / (Hằng_số_K + Thứ_hạng)
"""

from langchain_core.documents import Document

from ..config import RRF_K, TABLE_BOOST, TOP_K_RRF


def reciprocal_rank_fusion(
    ranked_lists: list[list[Document]],
    k: int = RRF_K,
    top_k: int = TOP_K_RRF,
    table_boost: float = TABLE_BOOST,
) -> list[Document]:
    """
    Hợp nhất nhiều danh sách xếp hạng thành một danh sách duy nhất.
    """
    # Dictionary lưu trữ tổng điểm RRF của từng tài liệu
    scores: dict[str, float] = {}
    # Dictionary lưu trữ thông tin chi tiết của tài liệu đó
    doc_map: dict[str, Document] = {}

    # Duyệt qua từng danh sách kết quả (1 của FAISS, 1 của BM25)
    for ranked in ranked_lists:
        # Duyệt qua từng tài liệu trong danh sách, đếm thứ hạng từ 1 trở đi
        for rank, doc in enumerate(ranked, start=1):
            # Lấy ID của tài liệu để làm chìa khoá (Nếu không có thì lấy 120 chữ đầu làm key)
            doc_id = doc.metadata.get("parent_id") or doc.page_content[:120]
            
            # Cộng điểm RRF theo công thức: 1 / (60 + Thứ hạng)
            # Ai có thứ hạng càng cao (số rank càng nhỏ), thì mẫu số càng nhỏ -> Điểm cộng càng lớn
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
            doc_map[doc_id] = doc

    # --- KỸ THUẬT: TABLE BOOSTING (TĂNG ĐIỂM BẢNG BIỂU) ---
    # Trong các văn bản hành chính, bảng biểu cực kỳ quan trọng (ví dụ: Bảng phí, Bảng thành phần hồ sơ).
    # Tuy nhiên, do cấu trúc bảng toàn dấu gạch đứng (|), các mô hình Vector (FAISS) 
    # thường chấm điểm Bảng rất thấp so với Văn bản thường.
    # Do đó, ta phải "thiên vị" Bảng biểu bằng cách nhân điểm của chúng lên (Ví dụ: x1.3 lần).
    if table_boost != 1.0:
        for doc_id, doc in doc_map.items():
            if doc.metadata.get("has_table"):
                scores[doc_id] *= table_boost

    # Sắp xếp lại danh sách tài liệu dựa trên điểm RRF đã tính (Từ cao xuống thấp)
    sorted_ids = sorted(scores, key=lambda x: scores[x], reverse=True)
    
    # Chỉ trả về Top_K kết quả tốt nhất (Ví dụ: Lấy 10 kết quả tốt nhất)
    return [doc_map[did] for did in sorted_ids[:top_k]]
