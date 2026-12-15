import io
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest
from main import app

@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(app)

@pytest.fixture
def sample_work_jpeg() -> io.BytesIO:
    img = Image.new("RGB", (300, 120), color=(249, 247, 242))
    ImageDraw.Draw(img).line([(20, 60), (200, 60)], fill=(30, 30, 47), width=3)
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)
    return buf

@pytest.fixture(autouse=True)
def isolate_history_storage(tmp_path, monkeypatch):
    from app.services import history_db

    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "isolated_history.db")
    monkeypatch.setattr(history_db, "SUBMISSIONS_DIR", tmp_path / "isolated_subs")
