from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient

from web import app as web_app


def test_web_serves_chat_interface():
    response = TestClient(web_app.app).get("/")

    assert response.status_code == 200
    assert "<title>PAPS Chatbot</title>" in response.text


def test_source_download_from_nested_dataset(tmp_path, monkeypatch):
    source_dir = tmp_path / "procedures"
    source_dir.mkdir()
    content = b"test document"
    (source_dir / "thu tuc.docx").write_bytes(content)
    (source_dir / "internal.txt").write_text("internal")
    monkeypatch.setattr(web_app, "DATASET_PATH", tmp_path)
    client = TestClient(web_app.app)

    response = client.get("/api/open/thu%20tuc.docx")

    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-disposition"].startswith("attachment;")
    assert client.get("/api/open/internal.txt").status_code == 404
    assert client.get("/api/open/missing.docx").status_code == 404


def test_chat_checks_session_owner_before_writing_messages(monkeypatch):
    sessions = Mock()
    sessions.find_one.return_value = None
    messages = Mock()
    db = SimpleNamespace(chat_sessions=sessions, chat_messages=messages)
    current_user = Mock(return_value={"_id": "signed-in-user"})

    async def read_user(token):
        return current_user(token)

    monkeypatch.setattr(web_app, "get_current_user", read_user)
    monkeypatch.setattr(web_app, "get_db", lambda: db)
    response = TestClient(web_app.app).post(
        "/api/chat",
        json={"question": "Hồ sơ gồm những gì?", "session_id": "other-session"},
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 404
    sessions.find_one.assert_called_once_with(
        {"_id": "other-session", "user_id": "signed-in-user"}
    )
    messages.insert_one.assert_not_called()
