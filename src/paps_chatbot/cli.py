"""
CLI — giao diện dòng lệnh cho PAPS Chatbot.

Đây chỉ là MỘT lớp giao diện mỏng gọi vào `PAPSPipeline`. Khi phát triển
web sau này, chỉ cần viết thêm một lớp giao diện khác (FastAPI route)
cũng gọi vào cùng `PAPSPipeline` này — không cần đụng tới logic RAG bên trong.
"""

# Import lớp PAPSPipeline - bộ não chính xử lý RAG của chatbot
from .pipeline import PAPSPipeline

def run() -> None:
    """Hàm khởi chạy giao diện dòng lệnh."""
    # Khởi tạo và xây dựng pipeline (bước này sẽ load model, tạo/load VectorDB)
    pipeline = PAPSPipeline().build()

    # In ra màn hình chào mừng và hướng dẫn sử dụng
    print("\n" + "═" * 60)
    print(" PAPS Advanced RAG Chatbot — Sẵn sàng!")
    print("═" * 60)
    print(" Kỹ thuật: Layout-Aware Parsing | Parent-Child Chunking")
    print("           Hybrid Search (FAISS+BM25) | RRF | Cross-Encoder Re-ranking")
    print("           Query Expansion")
    print(" Gõ 'exit' để thoát | 'debug on/off' để bật/tắt debug")
    print("═" * 60)

    # Biến trạng thái để bật/tắt chế độ debug (hiển thị chi tiết các bước tìm kiếm bên dưới)
    debug_mode = False

    # Vòng lặp vô hạn để nhận câu hỏi liên tục từ người dùng
    while True:
        user_input = input("\nCâu hỏi: ").strip()
        
        # Nếu người dùng bấm Enter mà không nhập gì thì bỏ qua
        if not user_input:
            continue
            
        # Lệnh thoát chương trình
        if user_input.lower() == "exit":
            print("Tạm biệt!")
            break
            
        # Lệnh bật chế độ Debug
        if user_input.lower() == "debug on":
            debug_mode = True
            print("[Debug mode: BẬT]")
            continue
            
        # Lệnh tắt chế độ Debug
        if user_input.lower() == "debug off":
            debug_mode = False
            print("[Debug mode: TẮT]")
            continue

        # Xử lý câu hỏi dựa trên chế độ debug
        if debug_mode:
            # Nếu bật debug, gọi hàm ask_with_debug để lấy cả câu trả lời lẫn dữ liệu trung gian
            result = pipeline.ask_with_debug(user_input)

            # In ra câu hỏi sau khi được làm rõ (Query Rewriting)
            print(f"\n[DEBUG] Câu hỏi mở rộng: {result['expanded_query']}")

            # In ra danh sách các Parent Chunks lấy được sau khi chạy Hybrid Search & RRF
            candidates = result["candidates_after_rrf"]
            print(f"[DEBUG] Sau RRF: {len(candidates)} parent chunks")
            for i, d in enumerate(candidates, 1):
                src = d.metadata.get("source_file", "?")
                preview = d.page_content.replace("\n", " ")[:120]
                print(f"  {i:2d}. [{src}] {preview}...")

            # In ra danh sách các Parent Chunks sau khi đã được Cross-Encoder chấm điểm lại (Re-ranking)
            reranked = result["chunks_after_rerank"]
            print(f"\n[DEBUG] Sau Re-ranking: top {len(reranked)} chunks")
            for i, d in enumerate(reranked, 1):
                src = d.metadata.get("source_file", "?")
                score = d.metadata.get("rerank_score", 0)
                preview = d.page_content.replace("\n", " ")[:100]
                print(f"  {i}. [score={score:.3f}] [{src}] {preview}...")
            print("-" * 60)

            # In ra câu trả lời cuối cùng từ LLM
            print(f"\n[Trả lời]:\n{result['answer']}")
        else:
            # Chế độ bình thường: Chỉ cần gọi hàm ask() lấy câu trả lời và in ra
            answer = pipeline.ask(user_input)
            print(f"\n[Trả lời]:\n{answer}")


# Nếu chạy trực tiếp file này thì gọi hàm run()
if __name__ == "__main__":
    run()
