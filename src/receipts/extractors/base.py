from abc import ABC, abstractmethod
from pathlib import Path

from pydantic import BaseModel

from receipts.models import Receipt

RESULTS_DIR = Path("data/results")  # one folder per method


class ExtractionError(Exception):
    """A receipt could not be read. The message is safe to show to the user."""


class Extraction(BaseModel):
    receipt: Receipt
    seconds: float
    cost_usd: float


class Extractor(ABC):
    @abstractmethod
    def extract(self, image: Path) -> Extraction:
        """Read one receipt, or raise ExtractionError."""
