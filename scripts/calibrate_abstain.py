#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""拒答阈值标定：用真实语料跑正/负样本，扫出「假拒答率」与「拒答率」的平衡点

为什么需要标定
--------------
阈值拍高了，正常问题会被拒掉（用户体感最差）；拍低了，无关问题照样硬答。
只有把两类样本各跑一遍，看两条曲线的交叉位置，才知道该取多少。

样本口径
--------
- positive：库内确实有答案的问题，**必须正常回答**（被拒 = 误拒）
- negative：库里故意没写的问题（如年终奖、期权、五险比例），**应该拒答**

输出
----
1. 每条问题的 top1 分数与分数来源；
2. 阈值扫描表（0.05~0.60）；
3. 推荐阈值：满足「误拒率 ≤ 5%」前提下拒答率最高，且用约登指数做交叉验证。

用法
----
    cd backend && uv run --frozen python ../scripts/calibrate_abstain.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SAMPLES = Path(__file__).resolve().parent / "abstain_samples.json"

#: 误拒率上限：正常问题被拒的比例，超过这个数就不值得启用
MAX_FALSE_REFUSAL = 0.05


def collect_scores(service, questions: list[str]) -> list[dict]:
    rows = []
    for question in questions:
        docs = service.retrieve(question)
        if not docs:
            rows.append({"question": question, "score": 0.0, "source": "none"})
            continue
        top = max(docs, key=lambda d: float(d.metadata.get("rerank_score", 0.0) or 0.0))
        rows.append({
            "question": question,
            "score": float(top.metadata.get("rerank_score", 0.0) or 0.0),
            "source": str(top.metadata.get("score_source") or "unknown"),
        })
    return rows


def sweep(pos: list[dict], neg: list[dict]) -> list[dict]:
    table = []
    threshold = 0.05
    while threshold <= 0.6001:
        false_refusal = sum(1 for r in pos if r["score"] < threshold) / max(1, len(pos))
        refuse_rate = sum(1 for r in neg if r["score"] < threshold) / max(1, len(neg))
        table.append({
            "threshold": round(threshold, 2),
            "false_refusal": round(false_refusal, 4),
            "refuse_rate": round(refuse_rate, 4),
            "youden": round(refuse_rate - false_refusal, 4),
        })
        threshold += 0.01
    return table


def recommend(table: list[dict]) -> dict:
    '''优先满足误拒率上限，其次看约登指数'''
    feasible = [row for row in table if row["false_refusal"] <= MAX_FALSE_REFUSAL]
    if feasible:
        best = max(feasible, key=lambda r: (r["refuse_rate"], -r["threshold"]))
        return {"mode": "误拒率≤5% 下拒答率最高", **best}
    # 没有阈值能同时满足：退化为约登指数最大点，并如实标注
    best = max(table, key=lambda r: r["youden"])
    return {"mode": "无法满足误拒率上限，取约登指数最大点", **best}


def main() -> int:
    data = json.loads(SAMPLES.read_text(encoding="utf-8"))
    pos_q, neg_q = data["positive"], data["negative"]

    from app.service.rag.registry import get_rag_service

    service = get_rag_service()
    print(f"样本：正 {len(pos_q)} 条 / 负 {len(neg_q)} 条\n")

    pos = collect_scores(service, pos_q)
    neg = collect_scores(service, neg_q)

    def show(title: str, rows: list[dict]) -> None:
        print(f"===== {title} =====")
        for row in sorted(rows, key=lambda r: r["score"], reverse=True):
            print(f"  {row['score']:.4f}  [{row['source']:<8}]  {row['question']}")
        print()

    show("正样本（应回答）", pos)
    show("负样本（应拒答）", neg)

    pos_scores = sorted(r["score"] for r in pos)
    neg_scores = sorted(r["score"] for r in neg)
    print(f"正样本分数：min={pos_scores[0]:.4f}  p5={pos_scores[len(pos_scores)//20]:.4f}  "
          f"median={pos_scores[len(pos_scores)//2]:.4f}  max={pos_scores[-1]:.4f}")
    print(f"负样本分数：min={neg_scores[0]:.4f}  median={neg_scores[len(neg_scores)//2]:.4f}  "
          f"max={neg_scores[-1]:.4f}\n")

    table = sweep(pos, neg)
    print("阈值   误拒率   拒答率   约登指数")
    for row in table:
        if row["threshold"] % 0.05 < 1e-9:      # 每 0.05 打一行，避免刷屏
            print(f"{row['threshold']:.2f}   {row['false_refusal']*100:5.1f}%   "
                  f"{row['refuse_rate']*100:5.1f}%   {row['youden']:+.3f}")

    best = recommend(table)
    print(f"\n推荐阈值：{best['threshold']:.2f}（{best['mode']}）")
    print(f"  误拒率 {best['false_refusal']*100:.1f}% · 拒答率 {best['refuse_rate']*100:.1f}%")
    print(f"\n把该值写入 backend/app/config/retrieval_config.yml 的 rerank.abstain_min_score")

    sources = {r["source"] for r in pos + neg}
    if sources - {"rerank"}:
        print(f"\n[警告] 出现非精排分数来源 {sources}：该尺度与阈值不可比，标定结果不可信")
    return 0


if __name__ == "__main__":
    sys.exit(main())
