# -*- coding: utf-8 -*-
'''评测中心接口测试：列表摘要、详情分页、只看未命中、路径穿越防护'''
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dependencies import require_admin
from app.models.users import User
from app.routers import eval_report


def _make_report(tag: str, hit_doc: float, questions: int) -> dict:
    return {
        "meta": {"tag": tag, "preset": "hybrid", "mode": "full",
                 "finished_at": "2026-10-23T18:59:35", "num_questions": questions},
        "retrieval": {"num_questions": questions, "hit_rate_doc": hit_doc,
                      "hit_rate_passage": 0.9, "recall_content": 0.95},
        "retrieval_by_type": {"fact": {"num_questions": 10, "hit_rate_doc": 1.0}},
        "generation": {"faithfulness": {"mean": 1.0}, "answer_relevancy": {"mean": 0.9}},
        "details": [
            {"qid": "q1", "question": "问题一", "doc_hit": True, "retrieved": []},
            {"qid": "q2", "question": "问题二", "doc_hit": False, "retrieved": []},
            {"qid": "q3", "question": "问题三", "doc_hit": False, "retrieved": []},
        ],
    }


@pytest.fixture
def report_dir(tmp_path, monkeypatch):
    day = tmp_path / "2026-10-23"
    for name, tag, hit in [("a", "P2-hybrid", 1.0), ("b", "P2-dense-only", 0.975)]:
        d = day / f"20261023_{name}_report"
        d.mkdir(parents=True)
        (d / f"{d.name}.json").write_text(
            json.dumps(_make_report(tag, hit, 80), ensure_ascii=False), encoding="utf-8"
        )
    # 损坏文件应被跳过而不是让列表 500
    (day / "broken.json").write_text("{not json", encoding="utf-8")

    monkeypatch.setenv("EVAL_REPORT_DIR", str(tmp_path))
    return tmp_path


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(eval_report.router)

    async def _admin():
        return User(id=1, username="admin", role="admin")

    app.dependency_overrides[require_admin] = _admin
    return TestClient(app)


def test_list_skips_broken_and_returns_metrics(report_dir):
    body = _client().get("/api/eval/reports").json()
    data = body["data"]

    assert body["code"] == 0
    assert len(data["list"]) == 2, "损坏的 json 应被跳过"
    tags = {row["tag"] for row in data["list"]}
    assert tags == {"P2-hybrid", "P2-dense-only"}
    assert data["list"][0]["hitRateDoc"] in (1.0, 0.975)
    assert data["list"][0]["num_questions"] == 80


def test_detail_pagination(report_dir):
    reports = _client().get("/api/eval/reports").json()["data"]["list"]
    report_id = reports[0]["id"]

    body = _client().get(f"/api/eval/report/{report_id}", params={"limit": 2}).json()
    data = body["data"]
    assert data["detailsTotal"] == 3
    assert len(data["details"]) == 2

    page2 = _client().get(f"/api/eval/report/{report_id}", params={"limit": 2, "offset": 2}).json()["data"]
    assert len(page2["details"]) == 1


def test_missed_only_filter(report_dir):
    report_id = _client().get("/api/eval/reports").json()["data"]["list"][0]["id"]
    data = _client().get(f"/api/eval/report/{report_id}", params={"missed_only": True}).json()["data"]

    assert data["detailsTotal"] == 2
    assert all(not item["doc_hit"] for item in data["details"])


def test_path_traversal_rejected(report_dir):
    """越界路径必须被拒：编码形式命中校验，未编码形式被路由归一化成 404，两者都安全"""
    encoded = _client().get("/api/eval/report/..%2F..%2Fetc%2Fpasswd")
    assert encoded.status_code == 200
    assert encoded.json()["code"] == 4003

    plain = _client().get("/api/eval/report/../../../../etc/passwd")
    assert plain.status_code in (200, 404)
    if plain.status_code == 200:
        assert plain.json()["code"] != 0


def test_missing_report(report_dir):
    body = _client().get("/api/eval/report/not-exist/whatever").json()
    assert body["code"] == 4045
