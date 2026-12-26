from pathlib import Path

import pytest

from conftest import write_split
from receipts.split import SplitError, load_split

pytestmark = pytest.mark.usefixtures("project")


def test_reads_the_groups():
    split = load_split()
    assert split.group("dev") == ["r1", "r2", "r3", "r10"]
    assert split.group("test") == ["t1", "t2"]
    assert split.synthetic == ["r2"]


def test_missing_file_is_a_clear_message():
    Path("data/split.json").unlink()
    with pytest.raises(SplitError, match="split.json"):
        load_split()


def test_damaged_file_is_a_clear_message():
    Path("data/split.json").write_text("{", encoding="utf-8")
    with pytest.raises(SplitError, match="split.json"):
        load_split()


@pytest.mark.parametrize(
    "groups, problem",
    [
        ({"dev": ["r1", "t1"], "test": ["t1"], "synthetic": []}, "t1"),
        ({"dev": ["r1", "r1"], "test": [], "synthetic": []}, "r1"),
        ({"dev": ["r1"], "test": ["t1"], "synthetic": ["t1"]}, "t1"),
        ({"dev": ["r1"], "test": ["t1"], "synthetic": ["r7"]}, "r7"),
    ],
    ids=["in both groups", "listed twice", "synthetic in test", "synthetic in no group"],
)
def test_contradicting_groups_are_rejected(groups, problem):
    write_split(**groups)
    with pytest.raises(SplitError, match=problem):
        load_split()


def test_unlisted_receipt_is_a_clear_message():
    with pytest.raises(SplitError, match="r99"):
        load_split().require_listed(["r1", "t1", "r99"])
