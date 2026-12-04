"""
PAPS Pipeline
===============
Lớp (Class) điều phối (orchestration) duy nhất, ghép toàn bộ các bước của RAG pipeline lại với nhau:

    1. load_documents (Đọc file) 
    → 2. LayoutAwareParser (Tách bảng/chữ) 
    → 3. ParentChildChunker (Băm nhỏ) 
    → 4. Embeddings (Mã hoá vector)
    → 5. HybridRetriever (Tìm kiếm Vector FAISS + Từ khoá BM25 + Gộp RRF) 
    → 6. CrossEncoderReranker (Chấm điểm lại)
    → 7. VietnameseQueryExpander (Làm rõ câu hỏi) 
    → 8. LLM + Prompt (Sinh câu trả lời) → Kết quả

Đây là điểm vào (entry point) DUY NHẤT để build và dùng chatbot. Giao diện dòng lệnh (`cli.py`) 
và web API sau này đều chỉ cần import và gọi class `PAPSPipeline` này — hoàn toàn không cần 
biết chi tiết thuật toán bên trong.

Cách dùng:
    pipeline = PAPSPipeline()
    pipeline.build()                 # Chạy 1 lần khi khởi động app để load dữ liệu
    answer = pipeline.ask("câu hỏi của bạn") # Gọi nhiều lần để hỏi
"""

import json
import hashlib
import torch
from pathlib import Path

# Import các công cụ cơ bản của LangChain để tạo chuỗi (chain)
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda, RunnablePassthrough
from langchain_core.documents import Document

# Import mô hình Gemini của Google
from langchain_google_genai import ChatGoogleGenerativeAI
# Import mô hình nhúng (Embedding) chạy cục bộ
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

# Import các thành phần nội bộ do chúng ta tự viết trong dự án
from .chunking import ParentChildChunker
from .config import (
    CACHE_DIR,
    DATASET_PATH,
    DOCUMENT_GLOB,
    EMBEDDING_MODEL,
    LLM_MODEL,
    LLM_TEMPERATURE,
    FAISS_INDEX_PATH,
    BM25_RETRIEVER_PATH,
    CACHE_METADATA_PATH,
    RERANKER_MODEL,
    TOP_K_RERANK,
    MAX_CHUNKS_PER_FILE,
)
from .loaders import load_documents
from .parsing import LayoutAwareParser
from .prompts import RAG_TEMPLATE, CONDENSE_QUESTION_PROMPT
from .query import VietnameseQueryExpander
from .retrieval import CrossEncoderReranker, HybridRetriever
from .utils import format_documents


class PAPSPipeline:
    """
    Bọc toàn bộ quy trình RAG vào một class duy nhất.
    """

    def __init__(self):
        # Khởi tạo các biến để lưu trữ các module sau khi được build
        self.hybrid_retriever: HybridRetriever | None = None
        self.reranker: CrossEncoderReranker | None = None
        self.procedure_retriever: FAISS.as_retriever | None = None
        self.query_expander = VietnameseQueryExpander()
        self.rag_chain = None
        self._is_built = False # Cờ đánh dấu pipeline đã sẵn sàng hay chưa

    def _get_dataset_state(self) -> str:
        """
        [Hàm Nội Bộ] Tính toán một mã băm (hash) đại diện cho trạng thái hiện tại của thư mục Dataset/.
        Mục đích: Nếu hash này không đổi so với lần chạy trước, ta có thể dùng lại cache 
        (file FAISS đã lưu) thay vì phải đọc file và embed lại từ đầu (tiết kiệm rất nhiều thời gian).
        """
        file_metadata = []
        # Duyệt qua toàn bộ file .docx trong thư mục Dataset
        for f_path in sorted(DATASET_PATH.rglob(DOCUMENT_GLOB)):
            if f_path.is_file() and not f_path.name.startswith("~$"):
                stat = f_path.stat()
                # Lưu lại tên file, thời gian sửa đổi cuối cùng, và dung lượng
                file_metadata.append(
                    (str(f_path.relative_to(DATASET_PATH)), stat.st_mtime_ns, stat.st_size)
                )
        
        # Tạo chuỗi JSON ổn định và băm nó bằng thuật toán SHA256
        metadata_str = json.dumps(file_metadata, sort_keys=True)
        hasher = hashlib.sha256()
        hasher.update(metadata_str.encode('utf-8'))
        return hasher.hexdigest()

    def _is_cache_valid(self) -> tuple[bool, str]:
        """
        [Hàm Nội Bộ] Kiểm tra xem bộ nhớ đệm (cache) hiện tại có hợp lệ không.
        Trả về: (Có hợp lệ không, Mã băm hiện tại của thư mục)
        """
        current_hash = self._get_dataset_state()
        
        # Nếu thiếu 1 trong 3 file cache quan trọng thì coi như không hợp lệ
        if not all([
            FAISS_INDEX_PATH.exists(),
            BM25_RETRIEVER_PATH.exists(),
            CACHE_METADATA_PATH.exists()
        ]):
            return False, current_hash

        # Kiểm tra xem mã băm trong file cache có khớp với thư mục thực tế không
        try:
            with open(CACHE_METADATA_PATH, "r") as f:
                cached_metadata = json.load(f)
            cached_hash = cached_metadata.get("dataset_hash")
        except (json.JSONDecodeError, FileNotFoundError):
            return False, current_hash

        if current_hash == cached_hash:
            return True, current_hash
        else:
            print("[CACHE] Dữ liệu trong thư mục Dataset/ đã thay đổi. Bắt buộc xây dựng lại index...")
            return False, current_hash

    # ── HÀM CHÍNH KHỞI TẠO HỆ THỐNG ──────────────────────────────────────
    def build(self) -> "PAPSPipeline":
        """
        Tải toàn bộ dữ liệu, mô hình và dựng cấu trúc tìm kiếm (Vector Database).
        Hàm này mất nhiều thời gian nhất nhưng chỉ cần gọi ĐÚNG 1 LẦN khi khởi động ứng dụng.
        """
        # Nếu đã build rồi thì không build lại nữa
        if self._is_built:
            return self

        # 1. Kiểm tra Cache
        is_cache_valid, dataset_hash = self._is_cache_valid()

        # Xác định phần cứng (GPU hay CPU) để chạy mô hình AI nội bộ
        device = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"Sử dụng thiết bị: {device.upper()}")
        if device == "cpu":
            print("[CẢNH BÁO] Không tìm thấy GPU. Quá trình embedding sẽ chạy trên CPU và có thể rất chậm với bộ dữ liệu lớn.")

        # 2. Khởi tạo mô hình mã hoá văn bản thành Vector (Embedding)
        print("[*] Tải mô hình Embedding (Vietnamese SBERT)...")
        embeddings = HuggingFaceEmbeddings(
            model_name=EMBEDDING_MODEL,
            model_kwargs={"device": device},
            encode_kwargs={"normalize_embeddings": True},
        )

        if is_cache_valid:
            # === KỊCH BẢN A: DÙNG LẠI CACHE (Khởi động cực nhanh) ===
            print("[CACHE] Cache hợp lệ. Đang tải index từ đĩa cứng...")
            # Nạp lại FAISS (Vector) và BM25 (Từ khoá)
            self.hybrid_retriever = HybridRetriever.load_local(
                faiss_path=str(FAISS_INDEX_PATH),
                bm25_path=BM25_RETRIEVER_PATH,
                embeddings=embeddings
            )
            print("   -> Tải xong index từ cache.")
            
            # Khôi phục riêng bộ định tuyến thủ tục (Procedure Router) từ MongoDB
            print("[*] Khôi phục Procedure Retriever từ MongoDB...")
            from paps_chatbot.database import get_db
            db = get_db()
            
            # Tìm danh sách các Tên Thủ Tục duy nhất đã lưu
            unique_procedures = {}
            for doc_data in db.parent_documents.find({}, {"metadata": 1}):
                metadata = doc_data.get("metadata", {})
                proc_name = metadata.get("procedure_name")
                source_file = metadata.get("source_file")
                if proc_name and source_file and proc_name not in unique_procedures:
                    unique_procedures[proc_name] = source_file
            
            # Tạo 1 bộ tìm kiếm nhỏ (mini retriever) chỉ chứa duy nhất các "Tên thủ tục"
            procedure_docs = [
                Document(page_content=name, metadata={"source_file": sf})
                for name, sf in unique_procedures.items()
            ]
            if procedure_docs:
                from langchain_community.retrievers import BM25Retriever
                from langchain_community.vectorstores import FAISS
                
                self.procedure_bm25 = BM25Retriever.from_documents(procedure_docs)
                self.procedure_bm25.k = 5
                self.procedure_faiss = FAISS.from_documents(procedure_docs, embeddings)
                print(f"   -> Đã khôi phục bộ định tuyến Hybrid (BM25+FAISS) cho {len(procedure_docs)} thủ tục.")

        else:
            # === KỊCH BẢN B: XÂY DỰNG TỪ ĐẦU (Vì có dữ liệu mới) ===
            print("[BUILD] Cache không hợp lệ hoặc không tồn tại. Bắt đầu xây dựng pipeline từ đầu...")
            
            # Bước 1: Nạp toàn bộ file .docx
            raw_docs = load_documents()
            
            # Bước 2: Nhận diện cấu trúc Layout (Bóc tách Text và Table riêng)
            print("[*] Layout-Aware Parsing (nhận diện cấu trúc, tách riêng bảng biểu)...")
            flowing_docs, table_docs = LayoutAwareParser().parse(raw_docs)
            
            # Bước 3: Cắt nhỏ tài liệu (Chia thành Parent lớn và Child nhỏ)
            print("[*] Parent-Child Chunking...")
            chunker = ParentChildChunker()
            parent_store, child_chunks = chunker.create_chunks(flowing_docs)
            if table_docs:
                table_child_chunks = chunker.add_table_chunks(table_docs, parent_store)
                child_chunks.extend(table_child_chunks)

            # Bước 4: Xây dựng bộ định tuyến (Router) để hướng câu hỏi vào đúng File Thủ Tục
            print("[*] Xây dựng Procedure Retriever để định tuyến tài liệu...")
            all_docs_for_procedures = flowing_docs + table_docs
            unique_procedures = {}  
            for doc in all_docs_for_procedures:
                proc_name = doc.metadata.get("procedure_name")
                source_file = doc.metadata.get("source_file")
                if proc_name and source_file and proc_name not in unique_procedures:
                    unique_procedures[proc_name] = source_file
            
            procedure_docs = [
                Document(page_content=name, metadata={"source_file": sf})
                for name, sf in unique_procedures.items()
            ]

            if procedure_docs:
                from langchain_community.retrievers import BM25Retriever
                from langchain_community.vectorstores import FAISS
                
                self.procedure_bm25 = BM25Retriever.from_documents(procedure_docs)
                self.procedure_bm25.k = 5
                self.procedure_faiss = FAISS.from_documents(procedure_docs, embeddings)
                print(f"   -> Đã xây dựng bộ định tuyến Hybrid (BM25+FAISS) cho {len(procedure_docs)} thủ tục.")
            else:
                print("[CẢNH BÁO] Không tìm thấy 'procedure_name' nào để định tuyến.")

            # Bước 5: Lưu các đoạn Parent dài vào MongoDB
            print("[*] Đang lưu Parent Documents vào MongoDB...")
            from paps_chatbot.database import get_db
            db = get_db()
            db.parent_documents.delete_many({}) # Xóa sạch dữ liệu cũ
            
            docs_to_insert = []
            for pid, doc in parent_store.items():
                docs_to_insert.append({
                    "_id": pid,
                    "page_content": doc.page_content,
                    "metadata": doc.metadata
                })
            if docs_to_insert:
                db.parent_documents.insert_many(docs_to_insert) # Lưu hàng loạt
                print(f"   -> Đã lưu {len(docs_to_insert)} Parent Documents vào MongoDB.")

            # Bước 6: Xây dựng cơ sở dữ liệu tìm kiếm Hybrid cho Child chunks
            print("[*] Xây dựng Hybrid Retriever (FAISS + BM25)...")
            self.hybrid_retriever = HybridRetriever(child_chunks, embeddings)
            
            # Lưu lại xuống đĩa để lần sau khởi động không phải làm lại các bước trên
            print("   -> Đang lưu FAISS và BM25 index xuống đĩa...")
            cache_dir = Path(CACHE_DIR)
            cache_dir.mkdir(parents=True, exist_ok=True)
            self.hybrid_retriever.save_local(str(FAISS_INDEX_PATH), BM25_RETRIEVER_PATH)
            with open(CACHE_METADATA_PATH, "w") as f:
                json.dump({"dataset_hash": dataset_hash}, f)
            print("   -> Lưu xong cache.")

        # 3. Tải mô hình Reranker để chấm điểm lại kết quả
        print("[*] Tải Cross-Encoder Re-ranker...")
        self.reranker = CrossEncoderReranker(RERANKER_MODEL)

        # 4. Khởi tạo LLM (Google Gemini)
        print("[*] Khởi tạo LLM (Gemini)...")
        llm = ChatGoogleGenerativeAI(model=LLM_MODEL, temperature=LLM_TEMPERATURE)
        
        # Mẫu prompt (lời nhắc) dùng để giao tiếp với AI
        prompt = ChatPromptTemplate.from_template(RAG_TEMPLATE)
        self.condense_prompt = ChatPromptTemplate.from_template(CONDENSE_QUESTION_PROMPT)

        # 5. Lắp ráp dây chuyền (Chain) chính của chatbot (Sử dụng công nghệ LCEL của LangChain)
        self.rag_chain = (
            {
                # Đầu vào 'context': Tự động gọi hàm _full_retrieval_pipeline để đi tìm tài liệu
                "context": RunnableLambda(self._full_retrieval_pipeline),
                # Đầu vào 'question': Truyền thẳng câu hỏi của người dùng vào
                "question": RunnablePassthrough(),
            }
            | prompt            # Điền tài liệu và câu hỏi vào mẫu Prompt
            | llm               # Gửi Prompt cho Gemini suy nghĩ
            | StrOutputParser() # Ép kết quả trả về thành dạng chuỗi (String) dễ đọc
        )

        self.llm = llm
        self.prompt = prompt
        self._is_built = True
        return self

    # ── LOGIC TÌM KIẾM TÀI LIỆU (Cốt lõi của hệ thống RAG) ───────────────
    def _full_retrieval_pipeline(self, query: str) -> str:
        """
        Pipeline nội bộ để đi tìm đoạn văn bản liên quan.
        Luồng: So khớp thủ tục → Mở rộng câu hỏi → Hybrid Search (tìm kiếm toàn cục) → 
               Lọc theo thủ tục → Rerank (chấm điểm) → Trả về danh sách văn bản.
        """
        target_source_files = set()
        target_source_files_boost = {}
        
        # Giai đoạn 1: Khớp chính xác tên thủ tục (Ví dụ user hỏi đúng "Thủ tục Cấp giấy chứng nhận A")
        try:
            for doc_id, doc in self.procedure_faiss.docstore._dict.items():
                name = doc.page_content.replace("Tên thủ tục:", "").strip()
                sf = doc.metadata["source_file"]
                if name.lower() in query.lower():
                    target_source_files.add(sf)
                    target_source_files_boost[sf] = 10.0 # Cộng điểm cực lớn cho file này
                    print(f"[EXACT MATCH] Khớp tên thủ tục: {name} ({sf})")
        except Exception:
            pass

        # Giai đoạn 1.5: Dùng AI tìm Tên thủ tục (nếu User gọi tên bị sai một chút, thiếu chữ)
        if hasattr(self, 'procedure_bm25') and hasattr(self, 'procedure_faiss'):
            # Gọi cả BM25 và FAISS để tìm tên thủ tục gần giống nhất
            bm25_docs = self.procedure_bm25.invoke(query)
            faiss_docs = self.procedure_faiss.similarity_search(query, k=5)
            
            retrieved_proc_docs = []
            seen_sf = set()
            for doc in bm25_docs + faiss_docs:
                sf = doc.metadata.get("source_file")
                if sf and sf not in seen_sf:
                    seen_sf.add(sf)
                    retrieved_proc_docs.append(doc)
            
            retrieved_proc_docs = retrieved_proc_docs[:8] # Lấy tối đa 8 file có khả năng nhất
            
            if retrieved_proc_docs:
                target_source_files.update({doc.metadata["source_file"] for doc in retrieved_proc_docs})
                # Gán điểm thưởng giảm dần theo thứ hạng
                for i, doc in enumerate(retrieved_proc_docs):
                    sf = doc.metadata["source_file"]
                    if sf not in target_source_files_boost:
                        target_source_files_boost[sf] = max(5.0 - i * 0.5, 0.0) 

        # Giai đoạn 2: Tìm kiếm trên toàn bộ dữ liệu (bằng câu hỏi đã được làm rõ)
        expanded_query = self.query_expander.expand(query)
        # Hybrid Search (FAISS + BM25 + RRF)
        candidate_docs = self.hybrid_retriever.retrieve(expanded_query)

        # Giai đoạn 3: Ép buộc hệ thống lấy thêm tài liệu từ các file thủ tục đã định tuyến ở Giai đoạn 1
        if target_source_files:
            forced_docs = []
            from paps_chatbot.database import get_db
            db = get_db()
            # Lấy sạch mọi chunk thuộc về file đó từ DB
            for doc_data in db.parent_documents.find({"metadata.source_file": {"$in": list(target_source_files)}}):
                from langchain_core.documents import Document
                forced_docs.append(Document(
                    page_content=doc_data.get("page_content", ""),
                    metadata=doc_data.get("metadata", {})
                ))
            
            seen_contents = set()
            combined_candidates = []
            for doc in forced_docs + candidate_docs:
                if doc.page_content not in seen_contents:
                    seen_contents.add(doc.page_content)
                    combined_candidates.append(doc)
            
            # Ưu tiên đặt các chunk thuộc file thủ tục lên đầu
            filtered_candidates = [
                doc for doc in combined_candidates if doc.metadata.get("source_file") in target_source_files
            ]
            
            if filtered_candidates:
                other_candidates = [doc for doc in combined_candidates if doc.metadata.get("source_file") not in target_source_files]
                candidate_docs = filtered_candidates + other_candidates # Trộn lại

        # Giai đoạn 4: Chấm điểm lại (Re-rank) mức độ liên quan cực kỳ chính xác bằng AI (Cross-Encoder)
        reranked_docs = self.reranker.rerank(query, candidate_docs, top_n=len(candidate_docs))
        
        # Áp dụng điểm cộng (boost) cho các chunk thuộc đúng file đã định tuyến
        if target_source_files_boost:
            for doc in reranked_docs:
                sf = doc.metadata.get("source_file")
                if sf in target_source_files_boost:
                    doc.metadata["rerank_score"] = doc.metadata.get("rerank_score", 0.0) + target_source_files_boost[sf]
            
            # Sắp xếp lại theo điểm đã cộng
            reranked_docs.sort(key=lambda x: x.metadata.get("rerank_score", 0.0), reverse=True)

        # Giai đoạn 5: Giới hạn số lượng tài liệu để không làm LLM bị quá tải bộ nhớ
        final_selected_docs = []
        file_counts = {}
        for doc in reranked_docs:
            if len(final_selected_docs) >= TOP_K_RERANK:
                break
            sf = doc.metadata.get("source_file")
            if sf:
                # Đảm bảo sự đa dạng (Diversity): Không lấy quá nhiều đoạn từ cùng 1 file
                if file_counts.get(sf, 0) < MAX_CHUNKS_PER_FILE:
                    final_selected_docs.append(doc)
                    file_counts[sf] = file_counts.get(sf, 0) + 1
            else:
                final_selected_docs.append(doc)

        # Định dạng danh sách tài liệu thành 1 chuỗi văn bản lớn để truyền vào Prompt
        return format_documents(final_selected_docs)

    # ── GIAO DIỆN SỬ DỤNG CHO BÊN NGOÀI (PUBLIC API) ─────────────────────────
    def ask(self, query: str) -> str:
        """Trả lời 1 câu hỏi một cách đơn giản nhất. Dùng cho CLI."""
        self._ensure_built()
        return self.rag_chain.invoke(query)

    def ask_with_debug(self, query: str) -> dict:
        """
        Giống hàm `ask`, nhưng không chỉ trả về câu trả lời mà còn bộc lộ toàn bộ 
        "suy nghĩ" bên trong (danh sách tài liệu tìm được, câu hỏi mở rộng, điểm số).
        Rất hữu ích khi bật chế độ Debug ở CLI.
        """
        self._ensure_built()
        # [Mã code bên dưới tái hiện lại quy trình tương tự _full_retrieval_pipeline 
        #  để trả về dữ liệu thô thay vì gọi thẳng vào chain]
        
        # 1. Khớp chính xác
        target_source_files = set()
        target_source_files_boost = {}
        try:
            for doc_id, doc in self.procedure_faiss.docstore._dict.items():
                name = doc.page_content.replace("Tên thủ tục:", "").strip()
                sf = doc.metadata["source_file"]
                if name.lower() in query.lower():
                    target_source_files.add(sf)
                    target_source_files_boost[sf] = 10.0
        except Exception:
            pass

        # 2. Định tuyến (Router)
        retrieved_proc_docs = []
        if self.procedure_bm25 and self.procedure_faiss:
            bm25_docs = self.procedure_bm25.invoke(query)
            faiss_docs = self.procedure_faiss.similarity_search(query, k=5)
            seen_sf = set()
            for doc in bm25_docs + faiss_docs:
                sf = doc.metadata.get("source_file")
                if sf and sf not in seen_sf:
                    seen_sf.add(sf)
                    retrieved_proc_docs.append(doc)
            retrieved_proc_docs = retrieved_proc_docs[:8]
            
            if retrieved_proc_docs:
                target_source_files.update({doc.metadata["source_file"] for doc in retrieved_proc_docs})
                for i, doc in enumerate(retrieved_proc_docs):
                    sf = doc.metadata["source_file"]
                    if sf not in target_source_files_boost:
                        target_source_files_boost[sf] = max(5.0 - i * 0.5, 0.0)

        # 3. Mở rộng câu hỏi & Tìm kiếm
        expanded_q = self.query_expander.expand(query)
        candidates = self.hybrid_retriever.retrieve(expanded_q)

        # 4. Lọc
        final_candidates = candidates
        if target_source_files:
            forced_docs = []
            from paps_chatbot.database import get_db
            db = get_db()
            for doc_data in db.parent_documents.find({"metadata.source_file": {"$in": list(target_source_files)}}):
                from langchain_core.documents import Document
                forced_docs.append(Document(
                    page_content=doc_data.get("page_content", ""),
                    metadata=doc_data.get("metadata", {})
                ))
            
            seen_contents = set()
            combined_candidates = []
            for doc in forced_docs + candidates:
                if doc.page_content not in seen_contents:
                    seen_contents.add(doc.page_content)
                    combined_candidates.append(doc)
                    
            filtered_candidates = [
                doc for doc in combined_candidates if doc.metadata.get("source_file") in target_source_files
            ]
            if filtered_candidates:
                other_candidates = [doc for doc in combined_candidates if doc.metadata.get("source_file") not in target_source_files]
                final_candidates = filtered_candidates + other_candidates

        # 5. Chấm điểm lại
        reranked = self.reranker.rerank(query, final_candidates, top_n=len(final_candidates))
        if target_source_files_boost:
            for doc in reranked:
                sf = doc.metadata.get("source_file")
                if sf in target_source_files_boost:
                    doc.metadata["rerank_score"] = doc.metadata.get("rerank_score", 0.0) + target_source_files_boost[sf]
            reranked.sort(key=lambda x: x.metadata.get("rerank_score", 0.0), reverse=True)
            
        final_selected_docs = []
        file_counts = {}
        for doc in reranked:
            if len(final_selected_docs) >= TOP_K_RERANK:
                break
            sf = doc.metadata.get("source_file")
            if sf:
                if file_counts.get(sf, 0) < MAX_CHUNKS_PER_FILE:
                    final_selected_docs.append(doc)
                    file_counts[sf] = file_counts.get(sf, 0) + 1
            else:
                final_selected_docs.append(doc)

        context_str = format_documents(final_selected_docs)
        
        # 6. Gọi LLM sinh câu trả lời (Ghi nhận cả thời gian phản hồi)
        import time
        first_token_timestamp = None
        answer = ""
        
        # Sử dụng stream để tính thời gian từ lúc gửi yêu cầu đến lúc nhận về chữ đầu tiên (Time to first token)
        for chunk in self.llm.stream(self.prompt.format(
            context=context_str, 
            chat_history="Không có", 
            question=query
        )):
            if first_token_timestamp is None and chunk.content:
                first_token_timestamp = time.time()
            answer += chunk.content
            
        if first_token_timestamp is None:
            first_token_timestamp = time.time()
            
        # Trả về một Object JSON chứa tất cả mọi thứ
        return {
            "answer": answer,
            "raw_query": query,
            "expanded_query": expanded_q,
            "target_source_files": list(target_source_files) if target_source_files else [],
            "target_source_files_boost": target_source_files_boost,
            "retrieved_candidates": final_candidates,
            "reranked": final_selected_docs,
            "first_token_timestamp": first_token_timestamp
        }

    def stream_ask(self, query: str, history: list = None):
        """
        Hàm được thiết kế riêng cho Giao diện Web (API Streaming).
        Cho phép LLM gõ ra từng chữ một (như ChatGPT) thay vì đợi cả câu trả lời hoàn thành mới gửi về.
        
        Định dạng trả về: NDJSON (Newline Delimited JSON). Mỗi dòng là 1 cục dữ liệu.
        Dòng 1: Metadata (Cho biết bot đã dựa vào những file tài liệu nào để trả lời).
        Các dòng tiếp theo: Từng mảnh (chunk) của câu trả lời.
        """
        import json
        self._ensure_built()

        # 1. Ghép nối lịch sử chat (nếu có) để bot nhớ bối cảnh
        chat_history_str = ""
        if history and len(history) > 0:
            for msg in history:
                role = "User" if msg.get("sender") == "user" else "Bot"
                chat_history_str += f"{role}: {msg.get('text', '')}\n"

        # 2. Ngưng tụ câu hỏi (Condense Question): Nếu có lịch sử chat, bot sẽ tự viết lại câu hỏi 
        #    thành một câu hoàn chỉnh độc lập không cần dựa vào lịch sử. 
        #    Ví dụ User hỏi: "Thế còn lệ phí?", Bot viết lại: "Lệ phí của thủ tục XYZ là bao nhiêu?"
        standalone_query = query
        if chat_history_str:
            formatted_condense_prompt = self.condense_prompt.format(
                chat_history=chat_history_str,
                question=query
            )
            condensed_result = self.llm.invoke(formatted_condense_prompt)
            if condensed_result and condensed_result.content:
                standalone_query = condensed_result.content.strip()

        print(f"[*] Original Query: {query}")
        print(f"[*] Standalone Query: {standalone_query}")
        search_query = standalone_query

        # [Phần tìm kiếm y hệt như bên trên]
        target_source_files = set()
        target_source_files_boost = {}
        try:
            for doc_id, doc in self.procedure_faiss.docstore._dict.items():
                name = doc.page_content.replace("Tên thủ tục:", "").strip()
                sf = doc.metadata["source_file"]
                if name.lower() in search_query.lower():
                    target_source_files.add(sf)
                    target_source_files_boost[sf] = 10.0
        except Exception:
            pass

        retrieved_proc_docs = []
        if hasattr(self, 'procedure_bm25') and hasattr(self, 'procedure_faiss'):
            bm25_docs = self.procedure_bm25.invoke(search_query)
            faiss_docs = self.procedure_faiss.similarity_search(search_query, k=5)
            seen_sf = set()
            for doc in bm25_docs + faiss_docs:
                sf = doc.metadata.get("source_file")
                if sf and sf not in seen_sf:
                    seen_sf.add(sf)
                    retrieved_proc_docs.append(doc)
            retrieved_proc_docs = retrieved_proc_docs[:8]
            if retrieved_proc_docs:
                target_source_files.update({doc.metadata["source_file"] for doc in retrieved_proc_docs})
                for i, doc in enumerate(retrieved_proc_docs):
                    sf = doc.metadata["source_file"]
                    if sf not in target_source_files_boost:
                        target_source_files_boost[sf] = max(5.0 - i * 0.5, 0.0)

        expanded_q = self.query_expander.expand(search_query)
        candidates = self.hybrid_retriever.retrieve(expanded_q)
        final_candidates = candidates
        
        if target_source_files:
            forced_docs = []
            from paps_chatbot.database import get_db
            db = get_db()
            for doc_data in db.parent_documents.find({"metadata.source_file": {"$in": list(target_source_files)}}):
                from langchain_core.documents import Document
                forced_docs.append(Document(page_content=doc_data.get("page_content", ""), metadata=doc_data.get("metadata", {})))
            seen_contents = set()
            combined_candidates = []
            for doc in forced_docs + candidates:
                if doc.page_content not in seen_contents:
                    seen_contents.add(doc.page_content)
                    combined_candidates.append(doc)
            filtered_candidates = [doc for doc in combined_candidates if doc.metadata.get("source_file") in target_source_files]
            if filtered_candidates:
                other_candidates = [doc for doc in combined_candidates if doc.metadata.get("source_file") not in target_source_files]
                final_candidates = filtered_candidates + other_candidates

        reranked = self.reranker.rerank(search_query, final_candidates, top_n=len(final_candidates))
        if target_source_files_boost:
            for doc in reranked:
                sf = doc.metadata.get("source_file")
                if sf in target_source_files_boost:
                    doc.metadata["rerank_score"] = doc.metadata.get("rerank_score", 0.0) + target_source_files_boost[sf]
            reranked.sort(key=lambda x: x.metadata.get("rerank_score", 0.0), reverse=True)
            
        final_selected_docs = []
        file_counts = {}
        for doc in reranked:
            if len(final_selected_docs) >= TOP_K_RERANK:
                break
            sf = doc.metadata.get("source_file")
            if sf:
                if file_counts.get(sf, 0) < MAX_CHUNKS_PER_FILE:
                    final_selected_docs.append(doc)
                    file_counts[sf] = file_counts.get(sf, 0) + 1
            else:
                final_selected_docs.append(doc)

        context_str = format_documents(final_selected_docs)
        
        # --- BẮT ĐẦU TRẢ DỮ LIỆU (YIELD) VỀ CHO TRÌNH DUYỆT ---
        
        # Dòng 1: Lấy danh sách tên file đã dùng để trả lời (Nguồn trích dẫn)
        sources = []
        seen = set()
        for doc in final_selected_docs:
            sf = doc.metadata.get("source_file")
            if sf and sf not in seen:
                seen.add(sf)
                sources.append(sf)
                
        metadata_chunk = json.dumps({"type": "metadata", "sources": sources}, ensure_ascii=False)
        yield metadata_chunk + "\n"

        # Dòng 2 trở đi: LLM bắt đầu sinh câu trả lời, có chữ nào là nhả về (yield) chữ đó ngay
        formatted_prompt = self.prompt.format(
            context=context_str,
            chat_history=chat_history_str if chat_history_str else "Không có",
            question=query
        )
        for chunk in self.llm.stream(formatted_prompt):
            if chunk.content:
                text_chunk = json.dumps({"type": "chunk", "content": chunk.content}, ensure_ascii=False)
                yield text_chunk + "\n"

    def _ensure_built(self) -> None:
        """Hàm kiểm tra an toàn: Đảm bảo người dùng đã gọi .build() trước khi gọi .ask()"""
        if not self._is_built:
            raise RuntimeError(
                "Pipeline chưa được build. Hãy gọi `pipeline.build()` trước khi `ask()`."
            )
