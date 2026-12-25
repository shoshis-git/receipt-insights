from datetime import date

import pytest

from receipts.extractors.base import Extraction, Extractor
from receipts.models import Receipt


def test_extraction_survives_saving_and_loading():
    receipt = Receipt(
        id="r1", store="מכולת", date=date(2026, 12, 1), items=[], total_agorot=None
    )
    extraction = Extraction(receipt=receipt, seconds=1.5, cost_usd=0.002)

    assert Extraction.model_validate_json(extraction.model_dump_json()) == extraction


def test_extractor_must_implement_extract():
    class Incomplete(Extractor):
        pass

    with pytest.raises(TypeError):
        Incomplete()
