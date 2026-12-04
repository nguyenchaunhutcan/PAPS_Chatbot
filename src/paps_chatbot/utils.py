"""
Hàm tiện ích (Utility).
========================
File này chứa hàm `format_documents` dùng để biến danh sách các tài liệu tìm được
thành một chuỗi văn bản hoàn chỉnh để đưa cho LLM đọc.

Việc định dạng tốt (có đánh dấu rõ đâu là Bảng, đâu là Văn bản, đâu là điểm liên quan)
giúp LLM không bị rối loạn, đọc hiểu cấu trúc tốt hơn và lấy thông tin chính xác hơn.
"""

from langchain_core.documents import Document

def format_documents(documents: list[Document]) -> str:
    """
    Chuyển đổi danh sách các Document thành một đoạn chuỗi lớn.
    Mỗi Document được bao bọc bởi tiêu đề rõ ràng.
    """
    parts = []
    # Duyệt qua từng tài liệu, đánh số thứ tự từ 1
    for i, doc in enumerate(documents, 1):
        # Lấy các thông tin bổ sung (metadata) của tài liệu
        source = doc.metadata.get("source_file", "unknown")         # Tên file nguồn (ví dụ: QuyTrinh_01.docx)
        hierarchy = doc.metadata.get("heading_hierarchy", [])       # Cấu trúc tiêu đề (ví dụ: Chương 1 > Phần 2)
        page_num = doc.metadata.get("page_number")                  # Trang chứa tài liệu này
        score = doc.metadata.get("rerank_score", None)              # Điểm số liên quan (do Reranker chấm)
        is_table = doc.metadata.get("has_table", False)             # Đánh dấu xem đoạn này có chứa Bảng không
        procedure_name = doc.metadata.get("procedure_name", "")     # Tên thủ tục hành chính
        is_complex_table = doc.metadata.get("table_is_complex", False) # Đánh dấu bảng phức tạp (ô gộp)

        # ── TẠO TIÊU ĐỀ CHO TÀI LIỆU (HEADER) ──
        # Đóng mác rõ ràng để LLM biết đây là BẢNG hay Văn bản thường
        doc_type = "BẢNG" if is_table else "Văn bản"
        header_parts = [f"Tài liệu {i} [{doc_type}]", f"Nguồn: {source}"]
        
        # Thêm các thông tin phụ vào Header nếu có
        if page_num:
            header_parts.append(f"Trang: {page_num}")
        if procedure_name:
            header_parts.append(f"Thủ tục: {procedure_name}")
        if hierarchy:
            # Nối danh sách các tiêu đề bằng dấu ">" (Ví dụ: Thủ tục A > Thành phần hồ sơ)
            header_parts.append(f"Phần: {' > '.join(hierarchy)}")
        if score is not None:
            header_parts.append(f"Điểm liên quan: {score:.3f}")

        # Nối tất cả các phần tử Header lại bằng dấu "|"
        header = " | ".join(header_parts)

        # ── TẠO GỢI Ý ĐỌC (HINT) CHO LLM NẾU LÀ BẢNG ──
        # Bảng biểu thường khó đọc đối với LLM. Ta có một mẹo:
        # Nếu đó là một bảng đơn giản, ta nhắc LLM hãy xem phần "Nội dung từng hàng" 
        # (phần này đã được LayoutAwareParser tạo ra ở dưới cùng mỗi chuỗi chunk)
        # để tra cứu dòng/cột dễ hơn.
        if is_table and not is_complex_table:
            reading_hint = (
                "   [Gợi ý đọc: Dùng phần 'Nội dung từng hàng' bên dưới để tra cứu "
                "chính xác giá trị theo cột. Pipe-table ở trên để nắm cấu trúc tổng thể.]\n"
            )
        else:
            reading_hint = ""

        # ── GHÉP NỐI VÀO CHUỖI CUỐI CÙNG ──
        parts.append(
            f"--- [{header}] ---\n"        # Dòng mở đầu tài liệu
            f"{reading_hint}"              # Lời gợi ý (nếu có)
            f"{doc.page_content}\n"        # Nội dung chính của tài liệu (Text hoặc Table dạng Markdown)
            f"--- [Kết thúc Tài liệu {i}] ---" # Dòng kết thúc
        )
        
    # Gộp tất cả các tài liệu lại, cách nhau bởi 2 lần xuống dòng
    return "\n\n".join(parts)
