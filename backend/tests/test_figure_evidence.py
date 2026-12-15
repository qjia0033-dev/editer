from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.schemas.drafts import DraftOut

from app import fact_check, main
from test_workflow import add_article, start, wf  # noqa: F401


def slices(text, locations):
    encoded = text.encode("utf-16le")
    return [encoded[a * 2:b * 2].decode("utf-16le") for a, b in locations]


def test_exact_repeated_locations_and_non_bmp_offsets():
    source = "🗞 第三季度\n1. 本季新增 12 家店，收入增幅 12%。\n2. 另有 12 家在筹备中。"
    title = "🏪 Q3 新增 12 家"
    body = "1. 收入增幅为 12 percent。另有 120 家。"
    report = fact_check.check_article(source, title, body, evidence=True)
    assert report["new"] == ["120"]
    evidence = report["evidence"]
    assert evidence["source_text"] == source
    groups = {g["label"]: g for g in evidence["groups"]}
    assert slices(source, groups["12"]["source"]) == ["12", "12"]
    assert slices(title, groups["12"]["headline"]) == ["12"]
    assert slices(source, groups["Q3"]["source"]) == ["第三季度"]
    assert slices(source, groups["12 percent"]["source"]) == ["12%"]
    assert slices(body, groups["12 percent"]["body"]) == ["12 percent"]
    assert groups["120"]["source"] == []
    assert set(groups) == {"12", "12 percent", "Q3", "120"}


def test_publication_date_and_store_count_are_distinct_in_both_directions():
    day = date(2026, 11, 15)
    body = "Nov 15 — Sales rose."
    report = fact_check.check_article("Opened 15 stores.", "", body, day, evidence=True)
    assert report["new"] == [] and report["dropped"] == ["15"]
    pub, stores = report["evidence"]["groups"]
    assert pub["published"] == "2026-11-15"
    assert slices(body, pub["body"]) == ["Nov 15"]
    assert stores["body"] == [] and stores["source"] == [[7, 9]]
    reverse = fact_check.check_article("Released Nov 15.", "", body + " Opened 15 stores.", day, evidence=True)
    assert reverse["new"] == ["15"]
    assert not reverse["dropped"]
    assert reverse["evidence"]["groups"][1]["source"] == []


def test_evidence_tracks_the_saved_revision_and_excludes_other_fields(wf):
    client = TestClient(main.app)
    run = start(add_article())
    path = f"/drafts/{run['draft_id']}"
    old = client.get(path).json()
    new = client.patch(path, json={"title": "新增 120 家", "content": "收入增长 12%", "expected_revision": 0})
    assert new.status_code == 200
    check = new.json()["current_check"]
    assert check["revision"] == 1 and old["current_check"]["revision"] == 0
    assert set(check["evidence"]) == {"source_text", "groups"}
    assert check["evidence"] == client.get(path).json()["current_check"]["evidence"]
    groups = {g["label"]: g for g in check["evidence"]["groups"]}
    assert groups["120"]["source"] == [] and groups["12%"]["source"] == []
    assert "120" not in {g["label"] for g in old["current_check"]["evidence"]["groups"]}
    assert "evidence" not in fact_check.check_article("12", "12", "12")


def test_api_rejects_unrelated_revision_and_offsets_outside_text():
    check = fact_check.check_article("新开 12 家", "🏪 12 家", "本周", evidence=True)
    draft = dict(id="d", title="🏪 12 家", content="本周", edit_count=4,
                 current_check={"available": True, "revision": 4, **check})
    DraftOut.model_validate(draft)
    with pytest.raises(ValidationError, match="版本不一致"):
        DraftOut.model_validate({**draft, "edit_count": 5})
    with pytest.raises(ValidationError, match="超出本版文本"):
        DraftOut.model_validate({**draft, "title": "新店"})
