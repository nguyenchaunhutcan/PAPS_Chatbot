import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Sửa lỗi UnicodeEncodeError trên Windows (cp1258 không hỗ trợ emoji/Unicode).
# Buộc stdout/stderr dùng UTF-8 để print() không bị crash.
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from fastapi import FastAPI, Request, status, HTTPException, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from fastapi.security import OAuth2PasswordBearer
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from typing import List, Dict, Optional
from passlib.context import CryptContext
from jose import jwt
from datetime import datetime, timedelta
import uuid
import json
import time

from paps_chatbot.config import JWT_SECRET, JWT_ALGORITHM, DATASET_PATH, DOCUMENT_GLOB
from paps_chatbot.database import get_db
from urllib.parse import quote

# --- Cấu hình ---
# Khai báo pipeline ở global scope, nhưng sẽ khởi tạo trong lifespan.
# Điều này ngăn việc import các thư viện nặng (torch, etc.) khi uvicorn
# chỉ đang quét file để reload.
pipeline = None

# Vấn đề 2: Sử dụng `lifespan` thay cho `on_event` đã cũ.
# Đây là cách làm hiện đại và được khuyến nghị trong các phiên bản FastAPI mới,
# giúp quản lý vòng đời của ứng dụng (khởi động/tắt) một cách rõ ràng.
@asynccontextmanager
async def lifespan(app: FastAPI):
    global pipeline
    if not JWT_SECRET:
        raise RuntimeError("Hãy thiết lập JWT_SECRET tuỳ chỉnh trong .env trước khi chạy web.")
    from paps_chatbot import PAPSPipeline
    pipeline = PAPSPipeline()
    # Code chạy khi server khởi động
    print("[*] Server dang khoi dong, bat dau build RAG pipeline...")
    # Chạy tác vụ build nặng trong thread riêng để không block startup
    await run_in_threadpool(pipeline.build)
    print("[OK] Pipeline da san sang. Server da khoi dong thanh cong!")
    yield
    # Code chạy khi server tắt (nếu cần)
    print("[*] Server dang tat.")

app = FastAPI(
    title="PAPS Chatbot API",
    description="Giao diện web cho chatbot RAG về thủ tục hành chính.",
    version="1.0.0",
    lifespan=lifespan,
)

# --- Cấu hình ---
# Cấu hình để phục vụ file tĩnh (CSS, JS) và template (HTML)
web_dir = Path(__file__).parent
app.mount("/static", StaticFiles(directory=web_dir / "static"), name="static")
jinja_templates = Jinja2Templates(directory=web_dir / "templates")

# Chống cache cho static files (dev mode) — đảm bảo trình duyệt luôn tải JS/CSS mới nhất
@app.middleware("http")
async def no_cache_static(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


# --- API Endpoints ---

class ChatRequest(BaseModel):
    question: str
    history: Optional[List[Dict[str, str]]] = []
    session_id: Optional[str] = None # Added for MongoDB

# --- Auth & Session Logic ---

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/login")

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(days=7)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)

async def get_current_user(token: str = Depends(oauth2_scheme)):
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        db = get_db()
        user = db.users.find_one({"username": username})
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        return user
    except Exception:
        raise HTTPException(status_code=401, detail="Could not validate credentials")

class UserRegister(BaseModel):
    username: str
    password: str

@app.post("/api/register")
async def register(user: UserRegister):
    db = get_db()
    if db.users.find_one({"username": user.username}):
        raise HTTPException(status_code=400, detail="Username already registered")
    
    hashed_password = pwd_context.hash(user.password)
    new_user = {
        "_id": str(uuid.uuid4()),
        "username": user.username,
        "hashed_password": hashed_password,
        "created_at": datetime.utcnow()
    }
    db.users.insert_one(new_user)
    return {"message": "User created successfully"}

@app.post("/api/login")
async def login(user: UserRegister):
    db = get_db()
    db_user = db.users.find_one({"username": user.username})
    if not db_user or not pwd_context.verify(user.password, db_user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    
    access_token = create_access_token(data={"sub": user.username, "id": db_user["_id"]})
    return {"access_token": access_token, "token_type": "bearer"}

@app.get("/api/users/me")
async def read_users_me(current_user: dict = Depends(get_current_user)):
    return {"username": current_user["username"]}

class SessionCreate(BaseModel):
    title: str

@app.post("/api/sessions")
async def create_session(data: SessionCreate, current_user: dict = Depends(get_current_user)):
    db = get_db()
    session = {
        "_id": str(uuid.uuid4()),
        "user_id": current_user["_id"],
        "title": data.title,
        "created_at": datetime.utcnow()
    }
    db.chat_sessions.insert_one(session)
    return session

@app.get("/api/sessions")
async def get_sessions(current_user: dict = Depends(get_current_user)):
    db = get_db()
    sessions = list(db.chat_sessions.find({"user_id": current_user["_id"]}).sort("created_at", -1))
    for s in sessions:
        s["_id"] = str(s["_id"])
    return sessions

@app.get("/api/sessions/{session_id}/messages")
async def get_messages(session_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    session = db.chat_sessions.find_one({"_id": session_id, "user_id": current_user["_id"]})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
        
    messages = list(db.chat_messages.find(
        {"session_id": session_id, "user_id": current_user["_id"]}
    ).sort("created_at", 1))
    for m in messages:
        m["_id"] = str(m["_id"])
    return messages

@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    session = db.chat_sessions.find_one({"_id": session_id, "user_id": current_user["_id"]})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
        
    db.chat_sessions.delete_one({"_id": session_id})
    db.chat_messages.delete_many({"session_id": session_id, "user_id": current_user["_id"]})
    return {"message": "Session deleted"}

class SessionUpdate(BaseModel):
    title: str

@app.patch("/api/sessions/{session_id}")
async def update_session(session_id: str, data: SessionUpdate, current_user: dict = Depends(get_current_user)):
    db = get_db()
    session = db.chat_sessions.find_one({"_id": session_id, "user_id": current_user["_id"]})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    db.chat_sessions.update_one(
        {"_id": session_id},
        {"$set": {"title": data.title}}
    )
    return {"message": "Session updated"}

@app.get("/")
async def get_chat_page(request: Request):
    return jinja_templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"cache_bust": int(time.time())}
    )

@app.post("/api/chat")
async def chat_endpoint(req: ChatRequest, token: str = Depends(oauth2_scheme)):
    try:
        # Lấy current_user thủ công vì đây là endpoint phức tạp trả về stream
        current_user = await get_current_user(token)
        db = get_db()
        session_id = req.session_id
        
        # Nếu không có session_id, tự động tạo một session mới với tiêu đề là câu hỏi đầu tiên
        if not session_id:
            session_id = str(uuid.uuid4())
            title = req.question[:30] + "..." if len(req.question) > 30 else req.question
            db.chat_sessions.insert_one({
                "_id": session_id,
                "user_id": current_user["_id"],
                "title": title,
                "created_at": datetime.utcnow()
            })
        else:
            # Tự động cập nhật title nếu session vẫn dùng tên mặc định
            existing = db.chat_sessions.find_one({"_id": session_id, "user_id": current_user["_id"]})
            if existing is None:
                raise HTTPException(status_code=404, detail="Session not found")
            if existing.get("title") == "Cuộc trò chuyện mới":
                title = req.question[:30] + "..." if len(req.question) > 30 else req.question
                db.chat_sessions.update_one(
                    {"_id": session_id, "user_id": current_user["_id"]},
                    {"$set": {"title": title}}
                )
            
        # Lưu câu hỏi của người dùng vào DB
        human_msg_id = str(uuid.uuid4())
        db.chat_messages.insert_one({
            "_id": human_msg_id,
            "session_id": session_id,
            "user_id": current_user["_id"],
            "role": "human",
            "content": req.question,
            "created_at": datetime.utcnow()
        })

        async def generate():
            full_response = ""
            sources_text = ""
            # Yield session_id trước để frontend biết
            yield json.dumps({"session_id": session_id}) + "\n"
            
            for chunk in pipeline.stream_ask(req.question, history=req.history):
                # chunk là chuỗi JSON từ stream_ask
                try:
                    data = json.loads(chunk)
                    if data.get("type") == "metadata" and data.get("sources"):
                        sources_list = data.get("sources")
                        sources_text = "\n\n📌 Căn cứ tham khảo:\n" + "\n".join(
                            f"- [{source}](/api/open/{quote(source, safe='')})"
                            for source in sources_list
                        )
                    elif data.get("type") == "chunk":
                        full_response += data.get("content", "")
                except json.JSONDecodeError:
                    pass
                yield chunk
            
            # Sau khi stream xong, lưu câu trả lời của AI vào DB
            final_content = full_response + sources_text
            db.chat_messages.insert_one({
                "_id": str(uuid.uuid4()),
                "session_id": session_id,
                "user_id": current_user["_id"],
                "role": "ai",
                "content": final_content,
                "created_at": datetime.utcnow()
            })

        return StreamingResponse(
            generate(),
            media_type="application/x-ndjson"
        )
    except HTTPException:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error": "Đã có lỗi xảy ra trong quá trình xử lý, vui lòng thử lại."},
        )

@app.get("/api/open/{filename}")
async def open_file(filename: str):
    """Tải tài liệu DOCX đã được lập chỉ mục."""
    dataset_root = DATASET_PATH.resolve()
    for source in dataset_root.glob(DOCUMENT_GLOB):
        if source.name != filename or source.name.startswith("~"):
            continue
        resolved = source.resolve()
        if resolved.is_relative_to(dataset_root) and resolved.is_file():
            return FileResponse(resolved, filename=filename)
    raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu nguồn")
