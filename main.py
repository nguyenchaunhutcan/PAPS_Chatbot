import sys
import argparse
import warnings
from pathlib import Path

# --- THIẾT LẬP ĐƯỜNG DẪN TỚI MÃ NGUỒN ---
# Thêm thư mục `src` vào sys.path để Python có thể tìm thấy package `paps_chatbot`.
# Đây là bước cần thiết khi chạy script trực tiếp từ thư mục gốc, giúp Python hiểu lệnh `from paps_chatbot...`
_project_root = Path(__file__).resolve().parent
_src_path = _project_root / "src"
if str(_src_path) not in sys.path:
    sys.path.insert(0, str(_src_path))

# --- THIẾT LẬP TRƯỚC KHI CHẠY ---
# Bỏ qua các cảnh báo DeprecationWarning (cảnh báo thư viện sắp cũ) để console gọn gàng hơn
warnings.filterwarnings("ignore", category=DeprecationWarning)

# Đảm bảo terminal hiển thị đúng tiếng Việt (UTF-8)
# Dòng này giúp Terminal trên Windows không bị lỗi font khi in ra text có dấu
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# Tải các biến môi trường từ file .env (như cấu hình API key, config DB...)
from dotenv import load_dotenv  
load_dotenv()

# --- CÁC HÀM XỬ LÝ CHÍNH CHO TỪNG CHẾ ĐỘ CHẠY CỦA CHATBOT ---

def run_cli():
    """Chạy giao diện dòng lệnh (Command-Line Interface).
    Chế độ này cho phép người dùng chat trực tiếp với bot ngay trên Terminal.
    """
    print("🚀 Bắt đầu Chatbot ở chế độ Dòng lệnh (CLI)...")
    from paps_chatbot.cli import run
    run()

def run_web():
    """Chạy giao diện web.
    Khởi chạy server FastAPI để hiển thị giao diện chat trên trình duyệt.
    """
    # Chỉ import các thư viện web bên trong hàm này.
    # Mục đích: Nếu người dùng chỉ muốn chạy chế độ CLI, họ sẽ không bị báo lỗi thiếu thư viện web.
    try:
        import uvicorn
        import fastapi 
        import jinja2  
    except ImportError:
        print("\nLỗi: Một hoặc nhiều thư viện web (fastapi, uvicorn, jinja2) chưa được cài đặt.")
        print("Vui lòng chạy lệnh sau để cài đặt:")
        print('pip install fastapi "uvicorn[standard]" jinja2')
        sys.exit(1)

    print("🚀 Bắt đầu Chatbot ở chế độ Giao diện Web...")
    print("   Truy cập tại địa chỉ: http://127.0.0.1:8000")
    # Khởi chạy uvicorn server trỏ đến app FastAPI nằm trong file web/app.py
    uvicorn.run("web.app:app", host="127.0.0.1", port=8000, reload=True)

def run_clear_cache():
    """Xóa thư mục cache của ứng dụng (nơi lưu file FAISS) và dọn dẹp MongoDB.
    Hàm này được dùng khi bạn có dữ liệu mới và muốn bot index lại từ đầu.
    """
    import shutil
    from paps_chatbot.config import CACHE_DIR
    
    # 1. Xóa thư mục chứa FAISS index trên đĩa cứng
    if CACHE_DIR.exists():
        try:
            shutil.rmtree(CACHE_DIR)
            print(f"✅ Đã xóa toàn bộ thư mục cache trên đĩa tại: {CACHE_DIR}")
        except Exception as e:
            print(f"❌ Lỗi khi xóa cache trên đĩa: {e}")
    else:
        print(f"ℹ️ Thư mục cache không tồn tại tại: {CACHE_DIR}")
        
    # 2. Xóa dữ liệu Parent Chunks lưu trên MongoDB
    try:
        from paps_chatbot.database import get_db
        db = get_db()
        db.parent_documents.delete_many({}) # Lệnh xóa toàn bộ dữ liệu trong bảng parent_documents
        print("✅ Đã xóa collection parent_documents trong MongoDB.")
    except Exception as e:
        print(f"❌ Lỗi khi xóa cache MongoDB: {e}")

# --- XỬ LÝ THAM SỐ DÒNG LỆNH (COMMAND LINE ARGUMENTS) ---
if __name__ == "__main__":
    import sys
    # Đảm bảo luồng nhập (stdin) và xuất (stdout) đều là UTF-8
    if hasattr(sys.stdin, 'reconfigure'):
        sys.stdin.reconfigure(encoding='utf-8')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    # Sử dụng thư viện argparse để phân tích cú pháp khi gọi file main.py từ Terminal
    parser = argparse.ArgumentParser(
        description="PAPS Chatbot - Trợ lý ảo về thủ tục hành chính.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    # Thêm cấu hình tham số "mode" để chọn chế độ chạy (mặc định là web)
    parser.add_argument(
        "mode",
        choices=["cli", "web", "clear-cache"],
        nargs="?",
        default="web",
        help=(
            "Chế độ chạy chương trình:\n"
            "  web      - Chạy giao diện web (mặc định).\n"
            "  cli      - Chạy giao diện dòng lệnh.\n"
            "  clear-cache - Xóa toàn bộ cache đã lưu (index, chunks...)."
        ),
    )
    # Phân tích tham số người dùng nhập vào
    args = parser.parse_args()

    # Điều hướng luồng chạy tương ứng với mode được chọn
    if args.mode == "cli":
        run_cli()
    elif args.mode == "web":
        run_web()
    elif args.mode == "clear-cache":
        run_clear_cache()
