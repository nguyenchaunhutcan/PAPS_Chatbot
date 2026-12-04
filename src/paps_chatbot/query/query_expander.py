"""
Query Expansion (Mở rộng câu hỏi)
=================================
Mục đích: Giúp chatbot hiểu được nhiều cách gọi khác nhau của người dùng.
Người dân thường dùng ngôn ngữ đời thường (ví dụ: "giấy tờ cần nộp"), 
nhưng văn bản luật lại dùng từ chuyên ngành ("thành phần hồ sơ").
Nếu chỉ tìm đúng y xì từ người dân gõ, BM25 (tìm kiếm từ khoá) sẽ trượt.

Cách giải quyết: 
Nếu người dùng gõ "giấy tờ cần nộp", ta tự động nối thêm chữ "thành phần hồ sơ" 
vào câu hỏi ngầm bên dưới trước khi đem đi tìm kiếm. 
(Ví dụ: "thủ tục này cần giấy tờ gì thành phần hồ sơ"). 
Điều này làm tăng đáng kể tỉ lệ tìm trúng (Recall) của BM25.
"""

class VietnameseQueryExpander:
    """
    Công cụ mở rộng câu hỏi dựa trên từ điển đồng nghĩa (Synonyms) 
    chuyên dùng cho lĩnh vực hành chính / pháp lý Việt Nam.
    """

    # Từ điển đồng nghĩa (Dictionary)
    # Cấu trúc: "Từ khoá chuẩn trong văn bản": ["Từ lóng 1", "Từ lóng 2", ...]
    SYNONYMS: dict[str, list[str]] = {
        "số ký hiệu": ["mã số", "ký hiệu văn bản", "số văn bản", "mã văn bản"],
        "cơ quan ban hành": ["đơn vị ban hành", "nơi ban hành", "tổ chức ban hành", "cơ quan"],
        "thành phần hồ sơ": ["giấy tờ cần nộp", "tài liệu cần nộp", "hồ sơ cần thiết", "tên giấy tờ", "giấy tờ", "tài liệu", "giấy tờ phải nộp",
                            "giấy tờ phải xuất trình", "mẫu đơn", "tờ khai", "số lượng"],
        "giấy tờ phải nộp": ["tài liệu nộp", "hồ sơ nộp", "giấy tờ cần thiết"],
        "giấy tờ phải xuất trình": ["tài liệu xuất trình", "hồ sơ xuất trình"],
        "mẫu đơn, tờ khai": ["mẫu đơn", "tờ khai", "biểu mẫu"],
        "số lượng": ["số bản", "số lượng bản"],
        "thời hạn giải quyết": ["thời gian xử lý", "thời gian giải quyết", "bao lâu giải quyết", "thời hạn", "thời gian"],
        "mức phí": ["số tiền", "bao nhiêu tiền", "chi phí nộp", "lệ phí", "phí", "bao nhiêu"],
        "phí, lệ phí": ["mức phí", "chi phí", "số tiền phải nộp", "bao nhiêu", "bao nhiêu tiền"],
        "căn cứ pháp lý": ["văn bản pháp luật", "cơ sở pháp lý", "luật áp dụng", "trích yếu", "văn bản liên quan"],
        "trích yếu": ["tóm tắt", "nội dung chính"],
        "hộ tịch": ["đăng ký hộ tịch", "khai sinh", "khai tử", "kết hôn", "hộ khẩu"],
        "UBND": ["Ủy ban nhân dân", "ủy ban nhân dân", "cấp xã", "cấp huyện", "cấp tỉnh"],
        "thủ tục hành chính": ["quy trình thực hiện", "cách thức thực hiện", "hướng dẫn thực hiện", "thủ tục"],
        "cách thức thực hiện": ["phương thức thực hiện", "thực hiện bằng cách nào", "hình thức thực hiện"],
        "hình thức nộp": ["cách nộp", "phương thức nộp", "nộp trực tiếp", "nộp trực tuyến", "dịch vụ bưu chính"],
        "ngày ban hành": ["ngày ký", "ngày hiệu lực", "ngày phát hành"],
        "bản chính": ["bản gốc", "văn bản gốc"],
        "bản sao": ["bản photo", "bản photocopy", "bản sao y"],
        "giám hộ": ["người giám hộ", "đăng ký giám hộ", "giám sát giám hộ"],
        "mô tả": ["diễn giải", "chi tiết", "thông tin chi tiết"],
        "yêu cầu, điều kiện thực hiện": ["điều kiện thực hiện", "yêu cầu cần có"],
        "từ khóa": ["keyword", "thuật ngữ"],
    }

    def expand(self, query: str) -> str:
        """
        Nhận vào câu hỏi gốc của người dùng.
        Trả về câu hỏi đã được nối thêm các từ đồng nghĩa (nếu có).
        """
        additions = []
        # Chuyển câu hỏi về chữ thường để dễ so sánh
        q_lower = query.lower()
        
        # Duyệt qua toàn bộ từ điển
        for key, synonyms in self.SYNONYMS.items():
            # TH1: Nếu người dùng nhập "Từ khoá chuẩn" (vd: thành phần hồ sơ),
            # ta sẽ ném hết đống "Từ lóng" (giấy tờ cần nộp...) vào câu hỏi.
            # Điều này giúp tăng cơ hội tìm trúng các văn bản cũ dùng từ khác.
            if key in q_lower:
                additions.extend(synonyms)
            else:
                # TH2: Nếu người dùng nhập "Từ lóng" (vd: giấy tờ cần nộp),
                # ta sẽ ném "Từ khoá chuẩn" (thành phần hồ sơ) vào câu hỏi.
                for syn in synonyms:
                    if syn in q_lower:
                        additions.append(key)
                        break # Tìm thấy 1 từ lóng khớp là đủ để suy ra Từ khoá chuẩn

        # Nếu có từ cần thêm vào
        if additions:
            # Loại bỏ các từ trùng lặp
            unique_additions = list(dict.fromkeys(additions))
            # Nối câu hỏi cũ và đống từ mới lại bằng khoảng trắng
            expanded = f"{query} {' '.join(unique_additions)}"
            return expanded
            
        # Trả về nguyên gốc nếu không khớp từ đồng nghĩa nào
        return query
