#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为只读 Agent 工具收集记录及其明确要求核对的关联记录。"""

from collections import deque
from typing import Callable, Dict


def lookup_related(record_id: str, read_one: Callable[[str], Dict], limit: int = 8) -> Dict:
    """广度优先读取必查关联，返回成功记录、读取错误和未展开的 ID。"""
    if limit < 1:
        raise ValueError("limit must be positive")
    queue = deque([record_id])
    scheduled = {record_id}
    records = {}
    errors = {}
    while queue and len(records) + len(errors) < limit:
        current = queue.popleft()
        response = read_one(current)
        if not response["ok"] and response.get("retryable") is True:
            response = read_one(current)
        if not response["ok"]:
            errors[current] = response
            continue
        record = response["result"]
        records[current] = record
        for linked_id in record.get("related", []):
            if linked_id not in scheduled:
                queue.append(linked_id)
                scheduled.add(linked_id)
    return {"records": records, "errors": errors, "pending": list(queue)}


def can_finalize(evidence: Dict, allow_terminal_errors: bool = False) -> bool:
    """判断证据是否可直接作答，可按工作流约定接受不可重试的缺证。"""
    if evidence["pending"]:
        return False
    errors = evidence["errors"].values()
    return not evidence["errors"] or (
        allow_terminal_errors and all(error.get("retryable") is False for error in errors)
    )
