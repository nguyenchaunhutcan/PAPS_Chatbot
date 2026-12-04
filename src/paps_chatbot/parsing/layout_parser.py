"""
Layout-Aware Parsing (Nhận diện bố cục tài liệu)
================================================
Mục đích của file này là xử lý tài liệu thô vừa tải lên, nhận diện được cấu trúc
của nó (đâu là tiêu đề, đâu là đoạn văn, đâu là bảng) và TÁCH RIÊNG PHẦN BẢNG
biểu ra khỏi luồng văn bản chính.

Có 2 luồng xử lý:
  1. "Element-mode" (Ưu tiên) — Mỗi phần tử đã được thư viện `unstructured` gán sẵn nhãn 
     (metadata["category"] = Title, Table, NarrativeText...). Riêng "Table" sẽ có thêm
     mã HTML để giữ nguyên cấu trúc dòng cột.
  2. "Flat-mode" (Dự phòng) — Dùng cho các tài liệu mất định dạng, phải dùng Regex
     để đoán mò dòng nào là tiêu đề, dòng nào là bảng (độ chính xác thấp hơn).
"""

import re
from pathlib import Path

from bs4 import BeautifulSoup
from langchain_core.documents import Document

def _convert_html_table_to_enriched_text(html: str) -> tuple[str, bool]:
    """
    [Hàm Nội Bộ] Chuyển đổi mã HTML của bảng thành văn bản để đưa cho AI đọc.
    
    Sinh ra 2 định dạng cùng lúc:
    1. Pipe table (Bảng dạng Markdown như | Cột 1 | Cột 2 |) để AI hiểu cấu trúc tổng thể.
    2. Dạng Key-Value (Hàng 1: - Cột 1 = Giá trị 1) để AI trích xuất dữ liệu cực kỳ chính xác.

    Lưu ý: Nếu bảng quá phức tạp (bị trộn ô - có thuộc tính colspan/rowspan), 
    việc tạo Key-Value rất dễ bị lệch cột dẫn đến AI bị "ảo giác" (đọc sai dữ liệu). 
    Do đó, với bảng phức tạp, hàm chỉ trả về Pipe Table và báo hiệu is_complex=True.
    """
    if not html:
        return "", False

    # Phân tích mã HTML
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if not table:
        return "", False

    # Kiểm tra xem bảng có bị trộn ô không (colspan hoặc rowspan)
    is_complex = bool(table.find(attrs={"colspan": True}) or table.find(attrs={"rowspan": True}))

    all_rows = table.find_all("tr") # Lấy tất cả các hàng
    if not all_rows:
        return table.get_text("\n", strip=True), is_complex

    # 1. Trích xuất Tên cột (Header) từ hàng đầu tiên
    headers = []
    header_cells = all_rows[0].find_all(["th", "td"])
    headers = [cell.get_text(separator=" ", strip=True).replace("\n", " ").replace("\r", "") for cell in header_cells]

    # 2. Trích xuất Dữ liệu từ các hàng còn lại
    rows_data = []
    for row_element in all_rows[1:]:
        cells = [cell.get_text(separator=" ", strip=True).replace("\n", " ").replace("\r", "") for cell in row_element.find_all(["td", "th"])]
        if any(cells):
            rows_data.append(cells)

    if not headers or not rows_data:
        return table.get_text("\n", strip=True), is_complex

    # Tạo bảng Markdown (Pipe Table)
    pipe_table_parts = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows_data:
        # Bơm thêm ô trống nếu hàng này ít cột hơn hàng Header
        padded_row = row + [""] * (len(headers) - len(row))
        pipe_table_parts.append("| " + " | ".join(padded_row[:len(headers)]) + " |")

    pipe_table_str = "\n".join(pipe_table_parts)

    # Nếu bảng phức tạp, dừng ở đây để tránh tạo Key-Value bị lệch cột
    if is_complex:
        return pipe_table_str, True

    # Tạo định dạng Key-Value (cho bảng đơn giản) để AI đọc dễ nhất
    row_content_parts = ["\n[Nội dung từng hàng:]"]
    for i, row in enumerate(rows_data, 1):
        if not any(row):
            continue
        row_content_parts.append(f"Hàng {i}:")
        for j, cell in enumerate(row):
            header = headers[j] if j < len(headers) else f"Cột {j+1}"
            if header and cell:
                row_content_parts.append(f"- {header.strip()} = {cell.strip()}")

    # Trả về chuỗi gồm cả 2 định dạng
    return pipe_table_str + "\n".join(row_content_parts), False


class LayoutAwareParser:
    """
    Công cụ phân tích cấu trúc tài liệu.
    Kết quả trả về: (flowing_docs, table_docs)
      - flowing_docs: Chứa văn bản thường (sẽ bị cắt nhỏ ở bước Chunking).
      - table_docs: Chứa BẢNG (được bảo toàn nguyên vẹn, không bị cắt nhỏ).
    """

    # Danh sách các Mục (Section) quen thuộc trong một tờ khai thủ tục hành chính
    KNOWN_SECTION_HEADERS = [
        "Mã thủ tục", "Số quyết định", "Tên thủ tục", "Cấp thực hiện",
        "Loại thủ tục", "Lĩnh vực", "Trình tự thực hiện", "Cách thức thực hiện",
        "Thành phần hồ sơ", "Đối tượng thực hiện", "Cơ quan thực hiện",
        "Cơ quan có thẩm quyền", "Địa chỉ tiếp nhận Hồ sơ", "Cơ quan được ủy quyền",
        "Cơ quan phối hợp", "Kết quả thực hiện", "Căn cứ pháp lý",
        "Yêu cầu, điều kiện thực hiện", "Từ khóa", "Mô tả"
    ]
    NORMALIZED_SECTIONS = {s.lower(): s for s in KNOWN_SECTION_HEADERS}

    # Các cụm từ thường dùng làm dấu hiệu nhận diện metadata
    METADATA_LIKE_FIELDS = [
        "mã thủ tục", "số quyết định", "tên thủ tục",
        "cấp thực hiện", "loại thủ tục", "lĩnh vực", "bao gồm",
        "trình tự thực hiện", "cách thức thực hiện", "thành phần hồ sơ",
        "đối tượng thực hiện", "cơ quan thực hiện", "cơ quan có thẩm quyền",
        "địa chỉ tiếp nhận hồ sơ", "cơ quan được ủy quyền", "cơ quan phối hợp",
        "kết quả thực hiện", "căn cứ pháp lý", "yêu cầu, điều kiện thực hiện",
        "từ khóa", "mô tả",
    ]

    # Regex nhận diện các loại Tiêu đề (dùng cho Fallback mode)
    HEADING_PATTERNS = [
        re.compile(r"^(Điều\s+\d+[\.:])(.*)"),
        re.compile(r"^(Chương\s+[IVXLC\d]+[\.:])(.*)"),
        re.compile(r"^(Mục\s+\d+[\.:])(.*)"),
        re.compile(r"^(\d+\.\d*\.?\s+)([A-ZĐÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚĂẮẶĐÊẾỆỔỐỖỘỜỞỢỤỨỮ].*)"),
        re.compile(r"^([A-ZĐÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚĂẮẶĐÊẾỆỔỐỖỘỜỞỢỤỨỮ][A-ZĐÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚĂẮẶĐÊẾỆỔỐỖỘỜỞỢỤỨỮ\s]{4,})$"),
    ]

    # Regex nhận diện các loại Danh sách (Bullet/Numbered list)
    LIST_PATTERNS = [
        re.compile(r"^\s*[-•–]\s+"),
        re.compile(r"^\s*\d+[.)]\s+"),
        re.compile(r"^\s*[a-z][.)]\s+"),
    ]

    # Regex nhận diện Bảng (dùng cho Fallback mode)
    TABLE_PATTERN = re.compile(r"(\|.*\|)|(\t.*\t.*\t)|(\s{3,}\S.*\s{3,}\S)")

    def parse(self, documents: list[Document]) -> tuple[list[Document], list[Document]]:
        """Hàm chính để bắt đầu phân tích."""
        # Ưu tiên dùng Element-mode nếu thư viện unstructured đã gắn nhãn category
        if documents and "category" in documents[0].metadata:
            return self._parse_elements(documents)
        print("   [WARN] Tài liệu không có metadata 'category' -- dùng flat-mode fallback "
              "(Không tách được bảng riêng, độ chính xác tìm kiếm trên bảng sẽ giảm).")
        return self._parse_flat(documents)

    def _parse_elements(self, documents: list[Document]) -> tuple[list[Document], list[Document]]:
        """Xử lý tài liệu khi các phần tử đã được gắn nhãn (Element-mode)."""
        # Phân loại tài liệu theo từng file gốc (Nhiều file được đọc cùng lúc)
        by_source: dict[str, list[Document]] = {}
        for doc in documents:
            src = doc.metadata.get("source", "unknown")
            by_source.setdefault(src, []).append(doc)

        flowing_docs: list[Document] = [] # Danh sách văn bản
        table_docs: list[Document] = []   # Danh sách bảng

        for src, elements in by_source.items():
            source_file = Path(src).name
            heading_stack: list[str] = [] # Cấu trúc tiêu đề (đang ở Chương mấy > Mục mấy)
            flowing_parts: list[str] = [] # Bộ đệm chứa các đoạn văn bản liền nhau
            table_count = 0
            has_list = False
            
            # --- TÌM "TÊN THỦ TỤC" ---
            # Mục đích: Biết được file này đang nói về thủ tục gì, rất quan trọng 
            # để Bộ định tuyến (Procedure Router) hoạt động đúng.
            procedure_name = ""
            for i, el in enumerate(elements[:20]): # Quét 20 phần tử đầu tiên
                text = el.page_content.strip()
                match = re.search(r'tên thủ tục\s*:', text, re.IGNORECASE)
                if match:
                    # Tên nằm trên cùng 1 dòng
                    name_part = text[match.end():].strip()
                    if name_part:
                        procedure_name = name_part
                        break
                    # Tên bị rớt xuống dòng dưới
                    elif i + 1 < len(elements):
                        next_el_text = elements[i + 1].page_content.strip()
                        if next_el_text and not next_el_text.lower().startswith("mã thủ tục"):
                            procedure_name = next_el_text
                            break

            # Duyệt qua từng phần tử trong file
            for el in elements:
                category = el.metadata.get("category", "")
                text = el.page_content.strip()
                if not text:
                    continue

                # Bỏ qua Header/Footer của Word để tránh bị xen ngang khi một bảng bị vắt qua 2 trang
                if category in ("Header", "Footer", "PageNumber"):
                    continue

                # --- NHẬN DIỆN MỤC (SECTION) CỦA THỦ TỤC ---
                normalized_lower = text.lower().strip()
                matched_section_key = None
                matched_section_name = None
                
                for section_key, section_name in self.NORMALIZED_SECTIONS.items():
                    if normalized_lower.startswith(section_key):
                        if len(normalized_lower) == len(section_key) or normalized_lower[len(section_key)] in (':', ' ', '\n'):
                            matched_section_key = section_key
                            matched_section_name = section_name
                            break

                if matched_section_name:
                    # Nếu gặp mục mới (ví dụ: "Thành phần hồ sơ"), thì lưu mục cũ lại
                    if flowing_parts:
                        first_page_num = elements[0].metadata.get("page_number") if elements else None
                        flowing_docs.append(Document(
                            page_content="\n".join(flowing_parts).strip(),
                            metadata={
                                "source": src,
                                "source_file": source_file,
                                "section_title": heading_stack[-1] if heading_stack else "",
                                "procedure_name": procedure_name,
                                "heading_hierarchy": heading_stack.copy(),
                                "page_number": first_page_num,
                                "has_table": False, 
                            },
                        ))
                        flowing_parts = []
                        
                    # Cập nhật Mục hiện tại
                    new_heading = matched_section_name
                    heading_stack = [new_heading]
                    flowing_parts.append(f"[{new_heading.upper()}]")
                    
                    # Lấy phần chữ (nếu có) nằm cùng dòng với Tiêu đề Mục
                    pattern = re.compile(re.escape(matched_section_key) + r"\s*:?\s*", re.IGNORECASE)
                    remaining_text = pattern.sub("", text, count=1).strip()
                    if remaining_text:
                        flowing_parts.append(remaining_text)
                    continue

                # Nhận diện Tiêu đề thông thường
                if category == "Title":
                    new_title = text.strip()
                    heading_stack = [new_title]
                    flowing_parts.append(f"[TIÊU ĐỀ] {new_title}")
                    continue

                # --- XỬ LÝ BẢNG (TABLE) ---
                elif category == "Table":
                    html = el.metadata.get("text_as_html", "")
                    table_text, is_complex = _convert_html_table_to_enriched_text(html)

                    if not table_text.strip():
                        table_text = text

                    table_count += 1

                    # Kỹ thuật Contextual Anchoring (Neo Ngữ Cảnh) cho Bảng
                    # Trích xuất 300 ký tự ngay trước bảng để làm ngữ cảnh.
                    # Ví dụ: Câu "Danh sách giấy tờ cần nộp được liệt kê ở bảng sau:"
                    # Khi AI đọc câu này đính kèm với bảng, nó sẽ hiểu ngay ý nghĩa của bảng.
                    pre_context_text = "\n".join(flowing_parts).strip()
                    pre_context_snippet = pre_context_text[-300:]

                    context_prefix_parts = []
                    if procedure_name:
                        context_prefix_parts.append(f"Thuộc thủ tục: {procedure_name}")
                    if heading_stack:
                        context_prefix_parts.append(f"Phần: {' > '.join(heading_stack)}")
                    if pre_context_snippet:
                        context_prefix_parts.append(f"Trích đoạn văn bản liền trước:\n...\n{pre_context_snippet}")

                    context_prefix = "\n\n".join(context_prefix_parts) + "\n\n" if context_prefix_parts else ""

                    # Lưu bảng vào danh sách BẢNG
                    table_docs.append(Document(
                        page_content=f"{context_prefix}[BẢNG]\n{table_text}\n[/BẢNG]",
                        metadata={
                            "source_file": source_file,
                            "section_title": heading_stack[-1] if heading_stack else "",
                            "procedure_name": procedure_name,
                            "heading_hierarchy": heading_stack.copy(),
                            "has_table": True,
                            "page_number": el.metadata.get("page_number"),
                            "table_index": f"{source_file}::table::{table_count}",
                            "table_is_complex": is_complex,
                        },
                    ))
                    # Đánh dấu trong văn bản thường là ở vị trí này có một cái bảng
                    flowing_parts.append(
                        f"[Xem Bảng tại phần: {heading_stack[-1] if heading_stack else source_file}]"
                    )

                elif category == "ListItem":
                    has_list = True
                    flowing_parts.append(f"- {text}")

                else:  # Đoạn văn thông thường
                    flowing_parts.append(text)

            # Lưu lại những phần còn sót lại sau khi duyệt xong file
            if flowing_parts:
                first_page_num = elements[0].metadata.get("page_number") if elements else None
                flowing_docs.append(Document(
                    page_content="\n".join(flowing_parts).strip(),
                    metadata={
                        "source": src,
                        "source_file": source_file,
                        "section_title": heading_stack[-1] if heading_stack else "",
                        "procedure_name": procedure_name,
                        "heading_hierarchy": heading_stack.copy(),
                        "page_number": first_page_num,
                        "has_table": table_count > 0,
                        "has_list": has_list,
                    },
                ))

        print(f"   -> Tách riêng được {len(table_docs)} bảng (giữ nguyên cấu trúc dòng/cột, "
              f"sẽ không bị máy cắt làm nát)")
        return flowing_docs, table_docs

    def _parse_flat(self, documents: list[Document]) -> tuple[list[Document], list[Document]]:
        """
        [Hàm Nội Bộ] Chế độ Fallback: Cố gắng dùng Regex để tự đoán đâu là bảng, đâu là tiêu đề.
        Độ chính xác không cao. Thường không dùng đến trong dự án này vì ta đã dùng
        mode='elements' của unstructured.
        """
        enriched: list[Document] = []
        for doc in documents:
            lines = doc.page_content.split("\n")
            current_heading = ""
            content_blocks: list[tuple[str, str]] = []

            i = 0
            while i < len(lines):
                line = lines[i]

                # Đoán Tiêu đề
                heading_match = self._match_heading(line)
                if heading_match:
                    current_heading = line.strip()
                    content_blocks.append(("heading", line))
                    i += 1
                    continue

                # Đoán Bảng
                if self.TABLE_PATTERN.search(line):
                    table_lines = [line]
                    while i + 1 < len(lines) and (
                        self.TABLE_PATTERN.search(lines[i + 1]) or lines[i + 1].strip() == ""
                    ):
                        i += 1
                        table_lines.append(lines[i])
                    content_blocks.append(("table", "\n".join(table_lines)))
                    i += 1
                    continue

                # Đoán Danh sách
                if any(p.match(line) for p in self.LIST_PATTERNS):
                    list_lines = [line]
                    while i + 1 < len(lines) and (
                        any(p.match(lines[i + 1]) for p in self.LIST_PATTERNS)
                        or (lines[i + 1].startswith("  ") and lines[i + 1].strip())
                    ):
                        i += 1
                        list_lines.append(lines[i])
                    content_blocks.append(("list", "\n".join(list_lines)))
                    i += 1
                    continue

                content_blocks.append(("paragraph", line))
                i += 1

            annotated_parts = []
            for ctype, text in content_blocks:
                if not text.strip():
                    continue
                if ctype == "heading":
                    annotated_parts.append(f"[TIÊU ĐỀ] {text.strip()}")
                elif ctype == "table":
                    annotated_parts.append(f"[BẢNG]\n{text.strip()}\n[/BẢNG]")
                elif ctype == "list":
                    annotated_parts.append(f"[DANH SÁCH]\n{text.strip()}\n[/DANH SÁCH]")
                else:
                    annotated_parts.append(text)

            new_content = "\n".join(annotated_parts)

            enriched.append(Document(
                page_content=new_content,
                metadata={
                    **doc.metadata,
                    "section_title": current_heading,
                    "source_file": Path(doc.metadata.get("source", "unknown")).name,
                    "has_table": any(ct == "table" for ct, _ in content_blocks),
                    "has_list": any(ct == "list" for ct, _ in content_blocks),
                },
            ))
        # Không tách bảng ra riêng được vì rủi ro tách nhầm cao
        return enriched, []

    def _match_heading(self, line: str) -> bool:
        """Kiểm tra xem 1 dòng có khớp với Regex tiêu đề không."""
        stripped = line.strip()
        return any(p.match(stripped) for p in self.HEADING_PATTERNS)
