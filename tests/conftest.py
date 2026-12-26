import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytesseract
from google.genai import types
from PIL import Image

from receipts.extractors import costs, vlm

ANSWER = {
    "store": "מכולת",
    "date": "2026-12-01",
    "items": [{"name": "חלב", "qty": 2, "total_agorot": 1420, "category": "מזון"}],
    "discount_agorot": 0,
    "total_agorot": 1420,
}


class FakeClient:
    """Stands in for genai.Client. An exception given as a reply is raised."""

    def __init__(self):
        self.reply = json.dumps(ANSWER)
        self.replies = []  # used first, one per call
        self.usage = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=1000, candidates_token_count=200, thoughts_token_count=100
        )
        self.requests = []
        self.models = SimpleNamespace(generate_content=self._generate_content)

    @property
    def calls(self):
        return len(self.requests)

    def _generate_content(self, *, model, contents, config):
        self.requests.append(SimpleNamespace(model=model, contents=contents, config=config))
        reply = self.replies.pop(0) if self.replies else self.reply
        if isinstance(reply, Exception):
            raise reply
        parts = [] if reply is None else [types.Part(text=reply)]
        return types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(parts=parts))],
            usage_metadata=self.usage,
        )


@pytest.fixture
def fake_client():
    return FakeClient()


@pytest.fixture
def fake_tesseract(monkeypatch):
    """Stands in for the installed program. An exception given as a value is raised."""
    fake = SimpleNamespace(
        languages=["eng", "heb", "osd"],
        text=f"מכולת\n{date.today():%d/%m/%Y}\nחלב 14.20\nסה\"כ 14.20",
        langs=[],
    )

    def give(value):
        if isinstance(value, Exception):
            raise value
        return value

    def image_to_string(image, lang, **options):
        fake.langs.append(lang)
        return give(fake.text)

    monkeypatch.setattr(pytesseract, "get_languages", lambda **_: give(fake.languages))
    monkeypatch.setattr(pytesseract, "image_to_string", image_to_string)
    # Restored after the test, because the extractor sets it.
    monkeypatch.setattr(pytesseract.pytesseract, "tesseract_cmd", "tesseract")
    return fake


def write_split(**groups):
    path = Path("data/split.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(groups), encoding="utf-8")


@pytest.fixture
def project(tmp_path, monkeypatch):
    """An empty project folder, so that no test touches the real data/ or .env."""
    prices = tmp_path / "prices.json"
    model = {"input_usd_per_million": 1.0, "output_usd_per_million": 10.0}
    prices.write_text(json.dumps({"models": {"m": model}}), encoding="utf-8")
    monkeypatch.setattr(costs, "PRICES_PATH", prices)
    monkeypatch.setattr(vlm, "RETRY_DELAY_SECONDS", 0, raising=False)
    monkeypatch.chdir(tmp_path)
    write_split(dev=["r1", "r2", "r3", "r10"], test=["t1", "t2"], synthetic=["r2"])
    return tmp_path


@pytest.fixture
def add_image(project):
    def add(name, size=(60, 90), folder="redacted"):
        path = Path("data") / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size, "white").save(path)
        return path

    return add


@pytest.fixture
def redacted_png(add_image):
    return add_image("r1.png")
