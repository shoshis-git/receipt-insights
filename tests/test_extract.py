import json
from datetime import date
from pathlib import Path

import pytest

from conftest import ANSWER
from receipts import extract
from receipts.extractors.base import Extraction
from receipts.extractors.costs import BUDGET_USD, CostLedger

RESULTS = Path("data/results/vlm")


@pytest.fixture
def run(project, fake_client, monkeypatch):
    monkeypatch.setattr(extract, "create_client", lambda: fake_client)
    fake_client.reply = answer()
    return lambda *args: extract.main([*args, "--model", "m"])


def answer(**changes):
    # Dated today, because the command checks the date against the real clock.
    return json.dumps({**ANSWER, "date": date.today().isoformat(), **changes})


def saved(id):
    text = (RESULTS / f"{id}.json").read_text(encoding="utf-8")
    return Extraction.model_validate_json(text)


def test_saves_result_and_prints_valid_check(run, add_image, capsys):
    add_image("r1.jpg")
    assert run("r1") == 0
    assert saved("r1").receipt.total_agorot == 1420
    assert "r1: תקינה" in capsys.readouterr().out


def test_prints_check_problems(run, fake_client, add_image, capsys):
    add_image("r1.jpg")
    fake_client.reply = answer(total_agorot=9999)
    assert run("r1") == 0
    assert "r1: לבדיקה (total_mismatch)" in capsys.readouterr().out


def test_only_the_requested_receipt_is_sent(run, fake_client, add_image):
    add_image("r1.jpg")
    add_image("r2.jpg")
    run("r2")
    assert fake_client.calls == 1
    assert [p.name for p in RESULTS.iterdir()] == ["r2.json"]


def test_all_reads_only_the_redacted_folder(run, fake_client, add_image):
    for name in ["r1.jpg", "r2.jpeg", "r10.png"]:
        add_image(name)
    add_image("r3.jpg", folder="raw")
    Path("data/redacted/notes.txt").write_text("x", encoding="utf-8")
    assert run("--all") == 0
    assert {p.stem for p in RESULTS.iterdir()} == {"r1", "r2", "r10"}
    assert fake_client.calls == 3


def test_failed_receipt_does_not_stop_the_others(run, fake_client, add_image, capsys):
    for name in ["r1.jpg", "r2.jpg", "r3.jpg"]:
        add_image(name)
    fake_client.replies = [answer(), "bad", "bad", answer(store="ירקן")]
    assert run("--all") == 1
    assert {p.stem for p in RESULTS.iterdir()} == {"r1", "r3"}
    out = capsys.readouterr().out
    assert "r2: נכשלה" in out
    assert "r3: תקינה" in out


def test_receipt_missing_from_the_redacted_folder_fails(run, fake_client, add_image, capsys):
    add_image("r1.jpg", folder="raw")
    add_image("r2.jpg")
    assert run("r1", "r2") == 1
    assert "r1: נכשלה" in capsys.readouterr().out
    assert fake_client.calls == 1
    assert saved("r2")


def test_two_images_with_the_same_id_are_not_sent(run, fake_client, add_image):
    add_image("r1.jpg")
    add_image("r1.png")
    assert run("--all") == 1
    assert fake_client.calls == 0


def test_duplicates_are_found_among_saved_results(run, add_image, capsys):
    add_image("r1.jpg")
    add_image("r2.jpg")
    run("r1")
    capsys.readouterr()
    run("r2")
    assert "r2: לבדיקה (duplicate)" in capsys.readouterr().out


def test_budget_stops_the_run_and_keeps_finished_results(run, fake_client, add_image, capsys):
    add_image("r1.jpg")
    add_image("r2.jpg")
    CostLedger().add("r0", "m", 1, 1, BUDGET_USD - 0.001)
    assert run("--all") == 1
    assert fake_client.calls == 1
    assert saved("r1")
    out = capsys.readouterr().out
    assert "r1: תקינה" in out
    assert "תקרה" in out


def test_missing_key_is_a_clear_message(project, add_image, capsys):
    add_image("r1.jpg")
    assert extract.main(["r1"]) == 1
    assert "GEMINI_API_KEY" in capsys.readouterr().out


@pytest.mark.parametrize("args", [[], ["r1", "--all"]])
def test_ids_and_all_are_alternatives(project, args):
    with pytest.raises(SystemExit):
        extract.main(args)


def test_model_without_a_price_is_a_clear_message(project, fake_client, add_image, monkeypatch, capsys):
    monkeypatch.setattr(extract, "create_client", lambda: fake_client)
    add_image("r1.jpg")
    assert extract.main(["r1", "--model", "unpriced"]) == 1
    assert "unpriced" in capsys.readouterr().out
    assert fake_client.calls == 0


def test_tesseract_method_saves_separately_without_calling_the_service(
    run, fake_client, fake_tesseract, add_image, capsys
):
    add_image("r1.jpg")
    run("r1")
    capsys.readouterr()
    assert extract.main(["r1", "--method", "tesseract"]) == 0
    path = Path("data/results/tesseract/r1.json")
    result = Extraction.model_validate_json(path.read_text(encoding="utf-8"))
    assert (result.receipt.total_agorot, result.cost_usd) == (1420, 0)
    assert saved("r1").receipt.items[0].category == "מזון"
    assert fake_client.calls == 1
    out = capsys.readouterr().out
    assert "r1: תקינה" in out
    assert "עלות מצטברת" not in out


def test_tesseract_method_reads_only_redacted_images(project, fake_tesseract, add_image, capsys):
    add_image("r1.jpg", folder="raw")
    assert extract.main(["r1", "--method", "tesseract"]) == 1
    assert "r1: נכשלה" in capsys.readouterr().out
    assert fake_tesseract.langs == []


def test_missing_tesseract_is_a_clear_message(project, fake_tesseract, add_image, capsys):
    add_image("r1.jpg")
    fake_tesseract.languages = ["eng"]
    assert extract.main(["r1", "--method", "tesseract"]) == 1
    assert "heb" in capsys.readouterr().out


def test_model_is_only_for_the_vlm_method(project, fake_tesseract):
    with pytest.raises(SystemExit):
        extract.main(["r1", "--method", "tesseract", "--model", "m"])


def test_all_skips_the_test_receipts(run, fake_client, add_image):
    add_image("r1.jpg")
    add_image("t1.jpg")
    assert run("--all") == 0
    assert [p.name for p in RESULTS.iterdir()] == ["r1.json"]


def test_all_with_split_test_reads_only_the_test_receipts(run, fake_client, add_image):
    add_image("r1.jpg")
    add_image("t1.jpg")
    assert run("--all", "--split", "test") == 0
    assert [p.name for p in RESULTS.iterdir()] == ["t1.json"]


def test_test_receipt_by_name_needs_the_split_option(run, fake_client, add_image, capsys):
    add_image("r1.jpg")
    add_image("t1.jpg")
    assert run("r1", "t1") == 1
    assert "--split test" in capsys.readouterr().out
    assert fake_client.calls == 0
    assert run("t1", "--split", "test") == 0
    assert fake_client.calls == 1


@pytest.mark.parametrize("args", [["r99"], ["--all"]])
def test_receipt_missing_from_the_split_stops_before_any_call(
    run, fake_client, add_image, capsys, args
):
    add_image("r1.jpg")
    add_image("r99.jpg")
    assert run(*args) == 1
    out = capsys.readouterr().out
    assert "r99" in out and "split.json" in out
    assert fake_client.calls == 0
