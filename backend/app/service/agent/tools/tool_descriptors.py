# -*- coding: utf-8 -*-
'''MCP 风格工具清单：给现有 ReAct 工具补标准化的 tools/list 描述

说明：这里不引入 MCP SDK，也不改主链路的 JSON 决策协议。
每个工具的 name/description/inputSchema 与 prompts/react_complex.txt 中的
字段保持一致，可用于：
  1. /api/debug/tools 对外展示「模型能看到哪些函数、参数是什么」；
  2. trace 页把 steps[].action 标注为 function_call，并展示调用参数；
  3. 答辩时说明「后续接真 MCP Server 时只需替换 tools/call 实现」。
'''
TOOL_DESCRIPTORS = [
    {
        "name": "rag_search",
        "description": "从企业私有知识库检索相关片段，并返回基于片段的摘要",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索问题"},
                "top_k": {"type": "integer", "description": "返回片段数，1~10，默认 5", "default": 5},
            },
            "required": ["query"],
        },
    },
    {
        "name": "compare_calc",
        "description": "对已获得的证据做比较、差异、求和或条件判断（纯函数，不调模型）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "operation": {
                    "type": "string",
                    "enum": ["compare", "diff", "sum", "condition_check"],
                },
                "items": {
                    "type": "array",
                    "description": "必须来自前面工具 observation 的证据条目",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "text": {"type": "string"},
                            "value": {"type": "number"},
                            "source": {"type": "string"},
                        },
                    },
                },
                "criteria": {
                    "type": "object",
                    "description": "condition_check 条件：field / operator / value / unit",
                },
            },
            "required": ["operation", "items"],
        },
    },
    {
        "name": "kb_stats",
        "description": "查询知识库元统计（文档总数、大小、向量化状态、文件类型分布），为元问题提供数字证据",
        "inputSchema": {
            "type": "object",
            "properties": {
                "metric": {
                    "type": "string",
                    "enum": ["overview", "file_type_distribution"],
                    "description": "overview=总览；file_type_distribution=文件类型分布",
                    "default": "overview",
                },
            },
            "required": [],
        },
    },
]


def list_tool_descriptors() -> list[dict]:
    """返回副本，避免调用方修改模块级常量"""
    import copy
    return copy.deepcopy(TOOL_DESCRIPTORS)
