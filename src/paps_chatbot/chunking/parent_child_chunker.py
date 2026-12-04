"""
Parent-Child Chunking (Cắt nhỏ văn bản theo kiểu Cha-Con)
==========================================================
Kỹ thuật này giải quyết một mâu thuẫn lớn trong tìm kiếm AI:
- Nếu cắt đoạn văn NGẮN (Child chunk): Tìm kiếm Vector (Embedding) sẽ cực kỳ chính xác vì ít bị nhiễu.
- Nếu cắt đoạn văn DÀI (Parent chunk): LLM sẽ có đủ ngữ cảnh để đọc hiểu và trả lời hay hơn.

Giải pháp: 
Tạo 2 tầng chunk cùng lúc. 
- Tìm kiếm thì dùng Child chunk (ngắn).
- Tìm trúng Child nào, ta dò ngược lên Parent chunk (dài) bao bọc nó và gửi Parent chunk đó cho LLM.

Với BẢNG BIỂU (Table):
- Parent = Toàn bộ bảng (LLM cần xem toàn bảng để so sánh).
- Child = Từng hàng dữ liệu riêng lẻ (Ngắn, dễ tìm trúng đích).
"""

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..config import (
    CHILD_CHUNK_OVERLAP,
    CHILD_CHUNK_SIZE,
    MARKDOWN_SEPARATORS,
    PARENT_CHUNK_OVERLAP,
    PARENT_CHUNK_SIZE,
)


def _parse_pipe_table_rows(table_text: str) -> tuple[str, list[str]]:
    """
    [Hàm Nội Bộ] Trích xuất dòng Tiêu đề cột (Header) và các dòng Dữ liệu (Data) 
    từ một bảng dạng Markdown (Pipe-table). Dùng cho chế độ Fallback của Bảng.

    Trả về:
        header_line : dòng tên cột (ví dụ: "| Số ký hiệu | Trích yếu | Ngày |")
        data_rows   : danh sách các dòng dữ liệu
    """
    lines = table_text.split("\n")
    header_line = ""
    data_rows: list[str] = []
    found_header = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        # Bỏ qua dòng phân cách "--- | --- | ---"
        if all(cell.strip().startswith("---") for cell in stripped.split("|") if cell.strip()):
            continue
        # Bỏ qua dòng [Nội dung từng hàng:] (do phần Key-Value tạo ra)
        if stripped.startswith("[Nội dung") or stripped.startswith("Hàng "):
            continue
        
        # Dòng đầu tiên chứa dấu "|" sẽ là Header
        if not found_header and "|" in stripped:
            header_line = stripped
            found_header = True
        # Các dòng chứa dấu "|" tiếp theo là Dữ liệu
        elif found_header and "|" in stripped:
            data_rows.append(stripped)

    return header_line, data_rows


class ParentChildChunker:
    """
    Lớp xử lý việc cắt nhỏ văn bản.
    """

    def __init__(
        self,
        parent_chunk_size: int = PARENT_CHUNK_SIZE,
        parent_overlap: int = PARENT_CHUNK_OVERLAP,
        child_chunk_size: int = CHILD_CHUNK_SIZE,
        child_overlap: int = CHILD_CHUNK_OVERLAP,
    ):
        # Bộ cắt Parent (Cắt đoạn dài ~2000 ký tự)
        self.parent_splitter = RecursiveCharacterTextSplitter(
            chunk_size=parent_chunk_size,
            chunk_overlap=parent_overlap,
            add_start_index=True,
            strip_whitespace=True,
            separators=MARKDOWN_SEPARATORS, # Ưu tiên cắt theo đoạn văn, ngắt dòng
        )
        
        # Bộ cắt Child (Cắt đoạn ngắn ~400 ký tự)
        self.child_splitter = RecursiveCharacterTextSplitter(
            chunk_size=child_chunk_size,
            chunk_overlap=child_overlap,
            add_start_index=True,
            strip_whitespace=True,
            separators=MARKDOWN_SEPARATORS,
        )

    def create_chunks(
        self, documents: list[Document]
    ) -> tuple[dict[str, Document], list[Document]]:
        """
        Xử lý văn bản thường (Text).
        Trả về:
            parent_store : { "Mã ID của parent" -> Nội dung Parent Document } (Sẽ được lưu vào MongoDB)
            child_chunks : Danh sách các Child Document (Sẽ được lưu vào FAISS để tìm kiếm)
        """
        parent_store: dict[str, Document] = {}
        child_chunks: list[Document] = []

        # Bước 1: Cắt file gốc thành nhiều Parent chunks
        parents = self.parent_splitter.split_documents(documents)

        for p_idx, parent in enumerate(parents):
            # Tạo ID độc nhất cho Parent chunk này
            source = parent.metadata.get("source_file", "unknown")
            parent_id = f"{source}::parent::{p_idx}"
            parent.metadata["parent_id"] = parent_id
            
            # Lưu Parent chunk vào kho
            parent_store[parent_id] = parent

            # Bước 2: Cắt Parent chunk này thành nhiều Child chunks nhỏ hơn
            children = self.child_splitter.split_documents([parent])

            # --- KỸ THUẬT QUAN TRỌNG: LÀM GIÀU NGỮ CẢNH (Context Enrichment) ---
            # Nếu ta cắt một câu nhỏ ra khỏi văn bản, nó có thể mất nghĩa (Ví dụ: "Lệ phí là 500k").
            # Ta cần "dán" tên thủ tục và tên mục (Section) vào đầu mỗi chunk nhỏ.
            # Kết quả: "[Thủ tục A | Phần: Lệ phí] Lệ phí là 500k". 
            # Giờ thì đoạn văn ngắn đã tự mang đủ ngữ cảnh, AI tìm rất dễ.
            proc_name = parent.metadata.get("procedure_name", "")
            section_hierarchy = " > ".join(parent.metadata.get("heading_hierarchy", []))
            prefix_parts = [f"Thủ tục: {proc_name}" if proc_name else None, f"Phần: {section_hierarchy}" if section_hierarchy else None]
            prefix = f"[{' | '.join(p for p in prefix_parts if p)}]\n" if any(prefix_parts) else ""

            for c_idx, child in enumerate(children):
                child.page_content = prefix + child.page_content
                child.metadata["parent_id"] = parent_id  # Gắn ID của Cha vào Con để sau này dò ngược lại
                child.metadata["child_index"] = c_idx
                child_chunks.append(child)
            
            # Gắn Prefix (Tên thủ tục + Tên phần) vào cả Parent chunk để LLM đọc cũng hiểu bối cảnh
            parent.page_content = prefix + parent.page_content

        print(f"   -> Tạo {len(parents)} parent chunks | {len(child_chunks)} child chunks")
        return parent_store, child_chunks

    def add_table_chunks(
        self,
        table_docs: list[Document],
        parent_store: dict[str, Document],
    ) -> list[Document]:
        """
        Xử lý riêng cho BẢNG (Table) - KHÔNG ĐƯỢC DÙNG Text Splitter (vì sẽ làm nát cấu trúc bảng).
        
        Cách hoạt động:
          - Parent Chunk = Lưu toàn bộ Bảng nguyên vẹn vào kho (LLM cần xem toàn bảng).
          - Child Chunks = Tách từng hàng (Row) của bảng ra thành từng chunk nhỏ.
            → Việc tìm kiếm sẽ khớp chính xác vào từng hàng. Khi khớp hàng nào, 
              hệ thống sẽ nhấc toàn bộ cái Bảng đó đưa cho LLM.
        """
        table_child_chunks: list[Document] = []
        row_child_count = 0

        for i, table_doc in enumerate(table_docs):
            # Tạo ID cho Bảng (Parent)
            parent_id = table_doc.metadata.get("table_index") or f"table::{i}"
            table_doc.metadata["parent_id"] = parent_id
            table_doc.metadata["has_table"] = True
            
            # Lưu toàn bộ bảng vào Kho Parent
            parent_store[parent_id] = table_doc

            # Tạo Prefix ngữ cảnh (Tên thủ tục, Tên mục)
            proc_name = table_doc.metadata.get("procedure_name", "")
            section_hierarchy = " > ".join(table_doc.metadata.get("heading_hierarchy", []))
            prefix_parts = [f"Thủ tục: {proc_name}" if proc_name else None, f"Phần: {section_hierarchy}" if section_hierarchy else None]
            prefix = f"[{' | '.join(p for p in prefix_parts if p)}]\n" if any(prefix_parts) else ""

            # Child 0: Một chunk phụ chứa toàn bộ bảng (Dự phòng cho trường hợp bảng quá nhỏ)
            whole_child = Document(
                page_content=prefix + table_doc.page_content,
                metadata={
                    **table_doc.metadata,
                    "child_index": 0,
                    "child_type": "table_whole",
                },
            )
            table_child_chunks.append(whole_child)

            # --- TẠO CHILD CHUNK TỪ TỪNG HÀNG (ROW-BASED CHUNKING) ---
            raw_content = table_doc.page_content
            key_value_rows = []
            
            # TH1: Bảng đơn giản (Đã được chuyển sang dạng Key-Value bởi LayoutParser)
            if "[Nội dung từng hàng:]" in raw_content:
                try:
                    parts = raw_content.split("[Nội dung từng hàng:]")
                    if len(parts) > 1:
                        kv_text = parts[1].split("[/BẢNG]")[0].strip()
                        import re
                        # Tách theo chữ "Hàng X:"
                        row_blocks = re.split(r"Hàng \d+:", kv_text)
                        for block in row_blocks:
                            block = block.strip()
                            if block:
                                key_value_rows.append(block)
                except Exception:
                    pass

            # Nếu tách thành công, tạo Child Chunk cho mỗi hàng
            if key_value_rows and len(key_value_rows) > 1:
                for r_idx, row_kv in enumerate(key_value_rows, 1):
                    row_child = Document(
                        page_content=(
                            f"{prefix}"
                            f"Thông tin chi tiết (Hàng {r_idx}):\n"
                            f"{row_kv}" # Dữ liệu dạng: - Cột A = Giá trị B
                        ),
                        metadata={
                            **table_doc.metadata,
                            "child_index": r_idx,
                            "child_type": "table_row",
                            "row_index": r_idx,
                        },
                    )
                    table_child_chunks.append(row_child)
                    row_child_count += 1
            else:
                # TH2: Bảng phức tạp (Không có dạng Key-Value)
                # Dùng logic cũ phân tích chuỗi Pipe-table
                inner = raw_content
                if "[BẢNG" in raw_content and "[/BẢNG]" in raw_content:
                    try:
                        start_idx = raw_content.index("]", raw_content.index("[BẢNG")) + 1
                        end_idx = raw_content.index("[/BẢNG]")
                        inner = raw_content[start_idx:end_idx].strip()
                    except ValueError:
                        pass

                header_line, data_rows = _parse_pipe_table_rows(inner)

                if header_line and len(data_rows) > 1:
                    for r_idx, row in enumerate(data_rows, 1):
                        if not any(cell.strip() for cell in row.split("|")):
                            continue
                        row_child = Document(
                            page_content=(
                                f"{prefix}"
                                f"{header_line}\n"    # Tiêu đề cột
                                f"--- | --- | ---\n"
                                f"{row}"              # Nội dung đúng 1 hàng
                            ),
                            metadata={
                                **table_doc.metadata,
                                "child_index": r_idx,
                                "child_type": "table_row",
                                "row_index": r_idx,
                            },
                        )
                        table_child_chunks.append(row_child)
                        row_child_count += 1

        whole_count = len(table_docs)
        print(
            f"   -> Thêm {whole_count} bảng vào index "
            f"({whole_count} chunk toàn-bảng + {row_child_count} chunk từng-hàng)"
        )
        return table_child_chunks
