# -*- coding: utf-8 -*-
'''引用定位原文：预览提取器按片段定位区间，以及 /preview?highlight= 的返回结构'''
import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dependencies import get_current_user
from app.database.db import get_session
from app.models.documents import Document
from app.models.users import User
from app.routers import documents
from app.utils.preview_extractor import (
    MAX_CHARS,
    extract_preview_text,
    extract_preview_with_highlight,
)


@pytest.fixture()
def corpus(tmp_path):
    '''构造一份头部 1 万字无关内容 + 尾部含目标片段的文档，模拟「片段在文档后段」'''
    filler = "本文档用于测试定位能力。" * 900          # 约 1.1 万字
    target = "单笔金额超过一万元的采购，需由部门负责人与财务总监双签后报总经理审批。"
    path = tmp_path / "policy.md"
    path.write_text(f"# 采购制度\n\n{filler}\n\n## 三、审批权限\n{target}\n\n后续条款。", encoding="utf-8")
    return path, target


class TestLocate:
    def test_exact_match_in_head(self, tmp_path):
        path = tmp_path / "a.txt"
        path.write_text("## 一、考勤\n迟到超过 30 分钟按旷工半日处理。", encoding="utf-8")

        content, notice, spot = extract_preview_with_highlight(path, "迟到超过 30 分钟按旷工半日处理。")

        assert spot["matched"] and spot["mode"] == "exact"
        assert content[spot["start"]:spot["end"]] == "迟到超过 30 分钟按旷工半日处理。"
        assert notice == ""                      # 全文都在预览内，不需要提示

    def test_whitespace_insensitive(self, tmp_path):
        '''分块时换行被合并，片段与原文只差空白，仍要能定位'''
        path = tmp_path / "b.txt"
        path.write_text("住宿标准：\n上海\n800 元/晚\n成都 600 元/晚", encoding="utf-8")

        content, _, spot = extract_preview_with_highlight(path, "住宿标准： 上海 800 元/晚")

        assert spot["matched"] and spot["mode"] == "normalized"
        assert "住宿标准" in content[spot["start"]:spot["end"]]

    def test_prefix_when_snippet_truncated(self, tmp_path):
        '''引用片段被截到 200 字符（可能断在词中间），用前缀兜底'''
        path = tmp_path / "c.txt"
        body = "四、加班与调休。加班须事前申请，未经审批的加班不计入调休额度。" * 3
        path.write_text(body, encoding="utf-8")
        snippet = body[:60] + "（这里是被截断后的不存在的尾巴）"

        _, _, spot = extract_preview_with_highlight(path, snippet)

        assert spot["matched"] and spot["mode"] == "prefix"
        assert spot["end"] > spot["start"]

    def test_window_when_match_beyond_head(self, corpus):
        '''命中点在 1 万字之后：不能只返回开头，否则前端滚不到'''
        path, target = corpus
        content, notice, spot = extract_preview_with_highlight(path, target)

        assert spot["matched"]
        assert spot["windowOffset"] > 0                 # 返回的是窗口而非开头
        assert "已定位到命中片段" in notice
        assert content[spot["start"]:spot["end"]] == target

    def test_not_found_falls_back_to_head(self, tmp_path):
        path = tmp_path / "d.txt"
        path.write_text("无关内容。" * 100, encoding="utf-8")

        content, _, spot = extract_preview_with_highlight(path, "知识库里根本没有这句话")

        assert spot["matched"] is False and spot["start"] == -1
        assert content.startswith("无关内容")

    def test_unsupported_format(self, tmp_path):
        path = tmp_path / "e.doc"
        path.write_bytes(b"\xd0\xcf\x11\xe0")

        content, notice, spot = extract_preview_with_highlight(path, "任意片段")

        assert content == "" and "不支持在线预览" in notice
        assert spot["matched"] is False

    def test_plain_preview_unchanged(self, tmp_path):
        '''不开定位时行为与改造前一致：返回开头 + 截断提示'''
        path = tmp_path / "f.txt"
        path.write_text("字" * (MAX_CHARS + 50), encoding="utf-8")

        content, notice = extract_preview_text(path)

        assert len(content) == MAX_CHARS
        assert "仅展示前" in notice


class TestPreviewEndpoint:
    def _client(self, path: pathlib.Path) -> TestClient:
        app = FastAPI()
        app.include_router(documents.router)

        doc = Document(
            id=1, file_name=path.name, file_type=path.suffix.lstrip("."),
            file_size=path.stat().st_size, file_path=str(path),
            vectorize_status="success",
        )

        class _Session:
            async def get(self, model, pk):
                return doc

        async def _user():
            return User(id=1, username="tester", role="admin")

        async def _session():
            return _Session()

        app.dependency_overrides[get_current_user] = _user
        app.dependency_overrides[get_session] = _session
        return TestClient(app)

    def test_highlight_param_returns_offsets(self, tmp_path):
        path = tmp_path / "g.md"
        path.write_text("## 一、年假\n工作满一年享有 5 天年假。", encoding="utf-8")

        body = self._client(path).get(
            "/api/documents/1/preview", params={"highlight": "工作满一年享有 5 天年假。"}
        ).json()

        assert body["code"] == 0
        data = body["data"]
        assert data["highlight"]["matched"] is True
        assert data["content"][data["highlight"]["start"]:data["highlight"]["end"]] == "工作满一年享有 5 天年假。"

    def test_without_highlight_keeps_null(self, tmp_path):
        path = tmp_path / "h.md"
        path.write_text("正文", encoding="utf-8")

        data = self._client(path).get("/api/documents/1/preview").json()["data"]

        assert data["highlight"] is None


class TestContextHeader:
    '''检索片段带分块注入的合成前缀 [文档 > 章节]，原文里没有，必须剥离后再定位'''

    def test_strip_synthetic_header(self, tmp_path):
        path = tmp_path / "i.md"
        path.write_text("## 三、审批权限\n\n| 2000 元以下 | 部门负责人 |", encoding="utf-8")
        snippet = "[采购与付款流程规范 > 三、审批权限] ## 三、审批权限  | 2000 元以下 | 部门负责人 |"

        content, _, spot = extract_preview_with_highlight(path, snippet)

        assert spot["matched"], "带合成前缀的片段应能定位"
        assert "__table__" not in content[spot["start"]:spot["end"]]
        assert content[spot["start"]:spot["end"]].startswith("## 三、审批权限")

    def test_header_plus_truncated_snippet(self, tmp_path):
        '''合成前缀 + 200 字符截断（真实引用就是这种形态）'''
        path = tmp_path / "j.md"
        body = "## 三、审批权限\n\n| 单次金额 | 审批链 |\n| --- | --- |\n| 2000—20000 元 | 部门负责人 → 财务部 |"
        path.write_text(body, encoding="utf-8")
        snippet = "[采购与付款流程规范 > 三、审批权限] " + body[:60] + "…截断"

        _, _, spot = extract_preview_with_highlight(path, snippet)

        assert spot["matched"]
