import io
import json
import ssl
from datetime import date

import httpx2
import pytest
import truststore
from google import genai
from google.genai import errors
from PIL import Image

from conftest import ANSWER
from receipts.extractors import vlm
from receipts.extractors.base import ExtractionError
from receipts.extractors.costs import BUDGET_USD, BudgetExceededError, CostLedger
from receipts.extractors.vlm import MissingKeyError, VlmExtractor, create_client

pytestmark = pytest.mark.usefixtures("project")


def sent_image(client):
    blob = client.requests[0].contents[0].inline_data
    return Image.open(io.BytesIO(blob.data))


def test_refuses_unredacted_file(fake_client, tmp_path):
    with pytest.raises(ValueError):
        VlmExtractor(fake_client, "m").extract(tmp_path / "raw" / "r1.png")
    assert fake_client.calls == 0


def test_refuses_path_that_leaves_the_redacted_folder(fake_client, add_image):
    add_image("r1.png")
    raw = add_image("r1.png", folder="raw")
    sneaky = raw.parent.parent / "redacted" / ".." / "raw" / "r1.png"
    with pytest.raises(ValueError):
        VlmExtractor(fake_client, "m").extract(sneaky)
    assert fake_client.calls == 0


def test_reads_receipt(fake_client, redacted_png):
    r = VlmExtractor(fake_client, "m").extract(redacted_png).receipt
    assert (r.store, r.date, r.total_agorot) == ("מכולת", date(2026, 12, 1), 1420)
    assert [(i.name, i.qty, i.total_agorot) for i in r.items] == [("חלב", 2, 1420)]


def test_id_comes_from_file_name(fake_client, redacted_png):
    fake_client.reply = json.dumps({**ANSWER, "id": "invented"})
    assert VlmExtractor(fake_client, "m").extract(redacted_png).receipt.id == "r1"


def test_unread_values_and_missing_items_are_kept_empty(fake_client, redacted_png):
    fake_client.reply = json.dumps(
        {**ANSWER, "store": None, "date": None, "items": [], "total_agorot": None}
    )
    r = VlmExtractor(fake_client, "m").extract(redacted_png).receipt
    assert (r.store, r.date, r.items, r.total_agorot) == (None, None, [], None)


def test_requested_schema_is_the_receipt_without_id(fake_client, redacted_png):
    VlmExtractor(fake_client, "m").extract(redacted_png)
    config = fake_client.requests[0].config
    schema = config.response_json_schema
    assert config.response_mime_type == "application/json"
    assert set(schema["properties"]) == set(ANSWER)
    assert set(schema["required"]) == set(ANSWER)
    assert {"type": "null"} in schema["properties"]["total_agorot"]["anyOf"]


def test_requested_schema_lists_every_category(fake_client, redacted_png):
    VlmExtractor(fake_client, "m").extract(redacted_png)
    schema = fake_client.requests[0].config.response_json_schema
    assert schema["$defs"]["Item"]["properties"]["category"]["enum"] == [
        "מזון", "ניקיון", "בית", "ביגוד", "תחבורה", "שירותים", "אחר"
    ]


def test_prompt_explains_the_services_category(fake_client, redacted_png):
    VlmExtractor(fake_client, "m").extract(redacted_png)
    prompt = " ".join(fake_client.requests[0].contents[1].split())
    assert "best match for the item" in prompt
    assert 'Use "שירותים" for subscriptions and services that are not a product.' in prompt


def test_prompt_asks_for_services_as_items(fake_client, redacted_png):
    VlmExtractor(fake_client, "m").extract(redacted_png)
    prompt = " ".join(fake_client.requests[0].contents[1].split())
    assert (
        "- items: one entry per purchased product or service, in the printed order. "
        "Return an empty list if the receipt does not list what was purchased."
    ) in prompt


def test_uses_the_given_model(fake_client, redacted_png):
    VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.requests[0].model == "m"


@pytest.mark.parametrize(
    "size, expected",
    [((2000, 6144), (1000, 3072)), ((6144, 2000), (3072, 1000)), ((600, 900), (600, 900))],
)
def test_sends_copy_of_at_most_3072_pixels(fake_client, add_image, size, expected):
    path = add_image("r1.png", size)
    before = path.read_bytes()
    VlmExtractor(fake_client, "m").extract(path)
    assert sent_image(fake_client).size == expected
    assert path.read_bytes() == before


def test_sent_copy_has_jpeg_quality_85(fake_client, redacted_png):
    expected = io.BytesIO()
    Image.new("RGB", (60, 90)).save(expected, "JPEG", quality=85)
    VlmExtractor(fake_client, "m").extract(redacted_png)
    assert sent_image(fake_client).quantization == Image.open(expected).quantization


def test_sent_copy_has_no_metadata(fake_client, redacted_png):
    path = redacted_png.with_name("r2.jpg")
    exif = Image.Exif()
    exif[271] = "phone"
    Image.new("RGB", (60, 90)).save(path, exif=exif, comment=b"private")
    VlmExtractor(fake_client, "m").extract(path)
    sent = sent_image(fake_client)
    assert not sent.getexif()
    assert "comment" not in sent.info


def test_cost_includes_thinking_and_is_recorded(fake_client, redacted_png):
    extraction = VlmExtractor(fake_client, "m").extract(redacted_png)
    assert extraction.cost_usd == pytest.approx(0.004)  # 1000 in, 200 + 100 out
    assert CostLedger().spent_usd() == pytest.approx(0.004)


def test_no_call_after_budget_is_used(fake_client, redacted_png):
    CostLedger().add("r0", "m", 1, 1, BUDGET_USD)
    with pytest.raises(BudgetExceededError):
        VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.calls == 0


def test_client_uses_key_from_env_file_and_verifies_certificates(project, monkeypatch):
    (project / ".env").write_text("GEMINI_API_KEY=from-file\n", encoding="utf-8")
    created = {}
    monkeypatch.setattr(genai, "Client", lambda **kwargs: created.update(kwargs))
    create_client()
    assert created["api_key"] == "from-file"
    context = created["http_options"].client_args["verify"]
    assert isinstance(context, truststore.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    assert created["http_options"].retry_options.attempts == 1


@pytest.mark.parametrize("content", [None, "GEMINI_API_KEY=\n"])
def test_missing_key_is_reported(project, content):
    if content is not None:
        (project / ".env").write_text(content, encoding="utf-8")
    with pytest.raises(MissingKeyError):
        create_client()


def test_default_model():
    assert vlm.DEFAULT_MODEL == "gemini-3.5-flash-lite"


NETWORK_ERROR = httpx2.ConnectError("no route")
SERVER_ERROR = errors.ServerError(503, {"error": {"status": "UNAVAILABLE"}})
RATE_LIMIT = errors.ClientError(429, {"error": {"status": "RESOURCE_EXHAUSTED"}})
BAD_KEY = errors.ClientError(400, {"error": {"status": "INVALID_ARGUMENT"}})


def test_invalid_json_raises_extraction_error(fake_client, redacted_png):
    fake_client.reply = "לא הצלחתי לקרוא"
    with pytest.raises(ExtractionError):
        VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.calls == 2


@pytest.mark.parametrize("reply", [None, "[]", "{}", '{"store": "מכולת"}'])
def test_answer_that_is_not_a_receipt_raises_extraction_error(
    fake_client, redacted_png, reply
):
    fake_client.reply = reply
    with pytest.raises(ExtractionError):
        VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.calls == 2


@pytest.mark.parametrize("failure", [NETWORK_ERROR, SERVER_ERROR, RATE_LIMIT, "not json"])
def test_second_attempt_can_succeed(fake_client, redacted_png, failure):
    fake_client.replies = [failure]
    r = VlmExtractor(fake_client, "m").extract(redacted_png).receipt
    assert r.total_agorot == 1420
    assert fake_client.calls == 2


@pytest.mark.parametrize("failure", [NETWORK_ERROR, SERVER_ERROR])
def test_service_failure_is_retried_once(fake_client, redacted_png, failure):
    fake_client.reply = failure
    with pytest.raises(ExtractionError):
        VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.calls == 2


def test_rejected_request_is_not_retried(fake_client, redacted_png):
    fake_client.reply = BAD_KEY
    with pytest.raises(ExtractionError, match="400"):
        VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.calls == 1


def test_cost_includes_the_failed_attempt(fake_client, redacted_png):
    fake_client.replies = ["not json"]
    extraction = VlmExtractor(fake_client, "m").extract(redacted_png)
    assert extraction.cost_usd == pytest.approx(0.008)
    assert CostLedger().spent_usd() == pytest.approx(0.008)


def test_budget_is_checked_before_the_retry(fake_client, redacted_png):
    CostLedger().add("r0", "m", 1, 1, BUDGET_USD - 0.001)
    fake_client.reply = "not json"
    with pytest.raises(BudgetExceededError):
        VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.calls == 1


def test_answer_without_token_counts_is_not_reported_as_free(fake_client, redacted_png):
    fake_client.usage = None
    with pytest.raises(ExtractionError):
        VlmExtractor(fake_client, "m").extract(redacted_png)


def test_unreadable_image_raises_extraction_error(fake_client, redacted_png):
    redacted_png.write_bytes(b"not an image")
    with pytest.raises(ExtractionError):
        VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.calls == 0
