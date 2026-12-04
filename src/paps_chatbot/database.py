"""
Quản lý kết nối Cơ sở dữ liệu (MongoDB).
=========================================
File này chịu trách nhiệm thiết lập và duy trì kết nối với MongoDB.
Áp dụng mẫu thiết kế Singleton (chỉ tạo 1 kết nối duy nhất trong suốt vòng đời ứng dụng)
để tiết kiệm tài nguyên.
"""

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from .config import MONGO_URI, DB_NAME

class MongoDB:
    """
    Lớp MongoDB sử dụng pattern Singleton.
    Dù có khởi tạo lớp này bao nhiêu lần, nó cũng chỉ trả về duy nhất một object (và 1 kết nối).
    """
    _instance = None

    def __new__(cls):
        # Nếu chưa có instance nào được tạo, thì mới tạo mới
        if cls._instance is None:
            instance = super().__new__(cls)
            instance._init()
            cls._instance = instance
        return cls._instance

    def _init(self):
        try:
            # Khởi tạo kết nối đến MongoDB URI (ví dụ: mongodb://localhost:27017)
            # Timeout sau 5 giây nếu không kết nối được
            self.client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
            
            # Gửi lệnh 'ping' để kiểm tra kết nối thực tế
            self.client.admin.command('ping') 
            print("[*] Đã kết nối thành công đến MongoDB.")
            
            # Chọn database cần dùng
            self.db: Database = self.client[DB_NAME]
            
            # ── ĐỊNH NGHĨA CÁC COLLECTION (Tương đương với Table trong SQL) ──
            # Chứa thông tin tài khoản người dùng đăng nhập web
            self.users: Collection = self.db["users"]
            # Chứa lịch sử các phiên chat (session) của người dùng
            self.chat_sessions: Collection = self.db["chat_sessions"]
            # Chứa nội dung từng tin nhắn trong một phiên chat
            self.chat_messages: Collection = self.db["chat_messages"]
            # Chứa nội dung của Parent Chunks (các đoạn văn bản dài dùng để cấp cho LLM đọc)
            self.parent_documents: Collection = self.db["parent_documents"]

            # ── TẠO INDEX ĐỂ TRUY VẤN NHANH ──
            # Username phải là duy nhất (không cho 2 người đăng ký trùng tên)
            self.users.create_index("username", unique=True)
            # Tối ưu hóa việc tìm các session chat của một user cụ thể
            self.chat_sessions.create_index("user_id")
            # Tối ưu hóa việc tìm tin nhắn theo session
            self.chat_messages.create_index("session_id")
            
            # Lưu ý: Index cho trường `_id` của parent_documents đã được tự động tạo bởi MongoDB
            
        except Exception as e:
            print(f"[!] Lỗi kết nối MongoDB: {e}")
            raise # Báo lỗi và dừng chương trình nếu không kết nối được DB

def get_db():
    """
    Hàm tiện ích để lấy đối tượng kết nối MongoDB.
    """
    return MongoDB()
