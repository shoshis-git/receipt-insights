import io
import json
import ssl
import time
from pathlib import Path

import httpx2
import truststore
from dotenv import dotenv_values
from google import genai
from google.genai import errors, types
from PIL import Image, ImageOps

from receipts.extractors.base import Extraction, ExtractionError, Extractor
from receipts.extractors.costs import CostLedger, load_price
from receipts.models import Receipt

DEFAULT_MODEL = "gemini-3.5-flash-lite"
REDACTED_DIR = Path("data/redacted")
MAX_SIDE = 3072
JPEG_QUALITY = 85
MAX_OUTPUT_TOKENS = 16_384  # bounds the cost of a runaway answer
TIMEOUT_MS = 120_000
ATTEMPTS = 2
RETRY_DELAY_SECONDS = 2

PROMPT = """\
Transcribe this Israeli receipt. The text is mostly in Hebrew.

- Copy only what is printed. Never guess, calculate or correct a value, even if
  the amounts do not add up. Use null for any value you cannot read with certainty.
- Black rectangles hide personal details. Ignore them.
- Amounts are integers in agorot: 14.20 shekels is 1420. Refunds are negative.
- date: dates on the receipt are day first. Return YYYY-MM-DD.
- items: one entry per purchased product or service, in the printed order. Return an
  empty list if the receipt does not list what was purchased.
- name: as printed, in Hebrew. If it is unreadable, use "לא קריא" and set qty to null.
- qty: the number of units, or the weight for a product sold by weight. Use 1 if the
  line prints no quantity.
- item total_agorot: the price of the whole line, before discounts.
- discount_agorot: the sum of all discounts as a positive number, 0 if there are none.
- total_agorot: the final amount to pay.
- category: the best match for the item, "אחר" if none fits.
  Use "שירותים" for subscriptions and services that are not a product.
"""


class MissingKeyError(Exception):
    """GEMINI_API_KEY is not set in the .env file."""


class _AttemptError(Exception):
    """This attempt failed, but another one may succeed."""


def create_client() -> genai.Client:
    key = dotenv_values(".env", encoding="utf-8-sig").get("GEMINI_API_KEY")
    if not key:
        raise MissingKeyError("חסר GEMINI_API_KEY בקובץ .env. אפשר להעתיק את .env.example.")
    # Trust the certificates installed in Windows, where a filtering proxy adds its own.
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return genai.Client(
        api_key=key,
        http_options=types.HttpOptions(
            timeout=TIMEOUT_MS,
            client_args={"verify": context},
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


class VlmExtractor(Extractor):
    def __init__(self, client: genai.Client, model: str = DEFAULT_MODEL):
        self._client = client
        self._model = model
        self._price = load_price(model)
        self._ledger = CostLedger()

    def extract(self, image: Path) -> Extraction:
        if not image.resolve().is_relative_to(REDACTED_DIR.resolve()):
            raise ValueError(f"Only files in {REDACTED_DIR} may be sent: {image}")
        start = time.perf_counter()
        try:
            jpeg = _encode(image)
        except (OSError, Image.DecompressionBombError) as error:
            raise ExtractionError("לא ניתן לפתוח את התמונה") from error

        cost_usd = 0.0
        for attempt in range(ATTEMPTS):
            if attempt > 0:
                time.sleep(RETRY_DELAY_SECONDS)
            self._ledger.require_budget()
            try:
                response = self._send(jpeg)
                cost_usd += self._record_cost(response, image.stem)
                receipt = _parse(response.text, image.stem)
            except _AttemptError as error:
                failure = error
                continue
            seconds = time.perf_counter() - start
            return Extraction(receipt=receipt, seconds=seconds, cost_usd=cost_usd)
        raise ExtractionError(f"{failure}, גם בניסיון חוזר") from failure

    def _send(self, jpeg: bytes) -> types.GenerateContentResponse:
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_json_schema=_response_schema(),
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        image_part = types.Part.from_bytes(data=jpeg, mime_type="image/jpeg")
        try:
            return self._client.models.generate_content(
                model=self._model, contents=[image_part, PROMPT], config=config
            )
        except errors.APIError as error:
            message = f"השירות החזיר שגיאה {error.code} ({error.status})"
            if error.code in (408, 429) or error.code >= 500:
                raise _AttemptError(message) from error
            raise ExtractionError(message) from error
        except httpx2.TransportError as error:
            raise _AttemptError(f"תקלת רשת ({type(error).__name__})") from error
        except ValueError as error:  # the service answered with something unexpected
            raise _AttemptError("תשובה לא תקינה מהשירות") from error

    def _record_cost(
        self, response: types.GenerateContentResponse, receipt_id: str
    ) -> float:
        usage = response.usage_metadata
        if usage is None or usage.prompt_token_count is None:
            raise _AttemptError("השירות לא דיווח על מספר הטוקנים, ולכן העלות לא ידועה")
        input_tokens = usage.prompt_token_count
        output_tokens = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        cost_usd = self._price.cost_usd(input_tokens, output_tokens)
        self._ledger.add(receipt_id, self._model, input_tokens, output_tokens, cost_usd)
        return cost_usd


def _encode(image: Path) -> bytes:
    with Image.open(image) as source:
        return encode_for_service(ImageOps.exif_transpose(source))


def encode_for_service(img: Image.Image) -> bytes:
    """Return the exact JPEG that is sent: it fits MAX_SIDE and has no metadata."""
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    buffer = io.BytesIO()
    clean.save(buffer, "JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()


def _response_schema() -> dict:
    """The Receipt schema without id, which the model must not choose."""
    schema = Receipt.model_json_schema()
    del schema["properties"]["id"]
    del schema["properties"]["discount_agorot"]["default"]
    schema["required"] = list(schema["properties"])
    return schema


def _parse(text: str | None, receipt_id: str) -> Receipt:
    try:
        return Receipt.model_validate({**json.loads(text or ""), "id": receipt_id})
    except (ValueError, TypeError) as error:  # not JSON, not an object, or not a receipt
        raise _AttemptError("תשובת המודל אינה קבלה תקינה") from error
