# -*- coding: utf-8 -*-
'''评测报告只读接口：把 docs/rag_eval_reports 下的 JSON 报告暴露给前端「评测中心」

设计取舍
--------
- **只读**：评测由 CLI（service/eval/runner.py）离线跑，接口只负责陈列结果，
  不在线触发评测——一次评测要跑几百次检索与判分，不是 HTTP 请求该干的事。
- **列表轻量**：报告里的 details 单份可达数 MB（260 题 × 5 段原文），列表只回指标。
- **详情按需**：默认返回前 100 题，支持只看未命中、分页，避免一次性把整份塞给浏览器。
- **路径校验**：report_id 来自 URL，必须确认解析后仍落在报告根目录内，防目录穿越。
'''
import json
import os
from pathlib import Path

from fastapi import APIRouter, Depends, Query

from app.core.response import err, ok
from app.dependencies import require_admin
from app.models.users import User
from app.utils.logger_handler import logger
from app.utils.path_tool import get_root_path

router = APIRouter(prefix="/api/eval", tags=["eval"])


def _report_root() -> Path:
    '''报告根目录：默认项目内 docs/rag_eval_reports，可用 EVAL_REPORT_DIR 覆盖（容器部署）'''
    env = (os.environ.get("EVAL_REPORT_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    project_root = Path(get_root_path()).parent.parent      # backend/app → 项目根
    return (project_root / "docs" / "rag_eval_reports").resolve()


def _report_id(path: Path, root: Path) -> str:
    return path.relative_to(root).with_suffix("").as_posix()


def _iter_reports(root: Path):
    for path in sorted(root.rglob("*.json")):
        if "compare" in path.name:                          # 对比报告是 md，跳过残留 json
            continue
        yield path


def _summary(path: Path, root: Path) -> dict | None:
    '''读取一份报告的轻量摘要；文件损坏时跳过而不是让整个列表失败'''
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"[评测]报告解析失败，已跳过 {path.name}：{e}")
        return None

    meta = data.get("meta") or {}
    retrieval = data.get("retrieval") or {}
    generation = data.get("generation") or {}

    # 只陈列标准检索评测报告；A/B 分组实验（{meta, groups} 结构）暂无统一指标，先跳过
    if not retrieval or retrieval.get("hit_rate_doc") is None:
        logger.info(f"[评测]跳过非标准报告 {path.name}（缺少 retrieval 指标）")
        return None
    return {
        "id": _report_id(path, root),
        "tag": meta.get("tag") or path.stem,
        "preset": meta.get("preset") or "",
        "mode": meta.get("mode") or "",
        "finished_at": meta.get("finished_at") or "",
        "num_questions": meta.get("num_questions") or retrieval.get("num_questions") or 0,
        "hitRateDoc": retrieval.get("hit_rate_doc"),
        "hitRatePassage": retrieval.get("hit_rate_passage"),
        "recallContent": retrieval.get("recall_content"),
        "mrrDoc": retrieval.get("mrr_doc"),
        "faithfulness": (generation.get("faithfulness") or {}).get("mean"),
        "relevancy": (generation.get("answer_relevancy") or {}).get("mean"),
        "datasetMd5": meta.get("dataset_md5") or "",
    }


@router.get("/reports")
async def list_reports(current_user: User = Depends(require_admin)):
    '''评测报告列表（按完成时间倒序）'''
    root = _report_root()
    if not root.exists():
        return ok({"list": [], "root": str(root), "message": "报告目录不存在，请先运行评测脚本"})

    rows = [row for row in (_summary(p, root) for p in _iter_reports(root)) if row]
    rows.sort(key=lambda r: r.get("finished_at") or "", reverse=True)
    return ok({"list": rows, "root": str(root)})


@router.get("/report/{report_id:path}")
async def get_report(
    report_id: str,
    missed_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_admin),
):
    '''单份报告详情：指标 + 题型拆分 + 单题明细（可只看未命中、分页）'''
    root = _report_root()
    target = (root / f"{report_id}.json").resolve()

    # 防目录穿越：解析后的路径必须仍在报告根目录下
    try:
        target.relative_to(root)
    except ValueError:
        return err(4003, "非法的报告路径")
    if not target.exists():
        return err(4045, "报告不存在")

    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception as e:
        logger.error(f"[评测]报告读取失败 {report_id}：{e}")
        return err(5000, f"报告解析失败：{e}")

    details = data.get("details") or []
    if missed_only:
        details = [d for d in details if not d.get("doc_hit")]
    total = len(details)
    page = details[offset: offset + limit]

    return ok({
        "id": report_id,
        "meta": data.get("meta") or {},
        "retrieval": data.get("retrieval") or {},
        "retrieval_by_type": data.get("retrieval_by_type") or {},
        "retrieval_by_source_file": data.get("retrieval_by_source_file") or {},
        "generation": data.get("generation") or {},
        "details": page,
        "detailsTotal": total,
        "limit": limit,
        "offset": offset,
    })
