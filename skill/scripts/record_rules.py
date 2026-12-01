#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按明确业务规则处理发布、流水、同级来源、探针和线路记录。"""

import json
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


def latest_executed_change(rows: Iterable[Dict]) -> Optional[Dict]:
    """选择最大已执行版本，同一版本存在不同结果时提示冲突。"""
    candidates = [
        {"change_id": row["id"], "revision": row["revision"], "status": row["status"]}
        for row in rows
        if row["applied"] is True
    ]
    if not candidates:
        return None

    latest = max(candidates, key=lambda row: row["revision"])
    for candidate in candidates:
        if candidate["revision"] == latest["revision"] and candidate != latest:
            raise ValueError("最新已执行版本存在冲突")
    return latest


def summarize_signed_events(rows: Iterable[Dict], opening: int) -> Dict:
    """按事件号取最高已签版本，汇总有效行的有符号整数金额。"""
    revisions = {}
    values = {}
    for row in rows:
        if row["signed"] is not True:
            continue
        event = row["event_no"]
        revision = row["revision"]
        if event not in revisions or revision > revisions[event]:
            revisions[event] = revision
            values[event] = set()
        if revision == revisions[event]:
            values[event].add((row["state"], row["amount"]))

    active = {}
    for event in sorted(values):
        version_values = values[event]
        if len(version_values) != 1:
            raise ValueError(f"事件 {event} 的最高已签版本存在冲突")
        (state, amount), = version_values
        if state == "有效":
            active[event] = amount
        elif state != "撤销":
            raise ValueError(f"事件 {event} 的状态待确认")

    net = sum(active.values())
    return {"event_ids": list(active), "net": net, "ending": opening + net}


def _latest_signed_rows(rows: Iterable[Dict], group: str, included: Sequence[str]) -> Dict[str, List[Dict]]:
    """保留指定分组内最高已签版本的所有记录。"""
    selected = {}
    included_names = set(included)
    for row in rows:
        if row["signed"] is not True or row[group] not in included_names:
            continue
        name = row[group]
        current = selected.get(name)
        if current is None or row["revision"] > current[0]["revision"]:
            selected[name] = [row]
        elif row["revision"] == current[0]["revision"]:
            current.append(row)
    return selected


def reconcile_equal_sources(
    rows: Iterable[Dict], sources: Sequence[str], fields: Sequence[str]
) -> Tuple[Dict, List[str]]:
    """逐字段合并同级来源的最新已签证据，缺失值不参与比较。"""
    latest = _latest_signed_rows(rows, "source", sources)
    values = {}
    conflicts = []
    for field in fields:
        opinions = {}
        for source_rows in latest.values():
            for row in source_rows:
                value = row.get(field)
                if value is not None:
                    canonical = json.dumps(value, sort_keys=True, allow_nan=False)
                    opinions[canonical] = value
        values[field] = next(iter(opinions.values())) if len(opinions) == 1 else None
        if len(opinions) > 1:
            conflicts.append(field)
    return values, conflicts


def summarize_signed_probes(rows: Iterable[Dict], stores: Sequence[str]) -> Dict:
    """按名单顺序汇总门店最新已签探针，缺失或冲突结果归入未知。"""
    latest = _latest_signed_rows(rows, "store", stores)
    result = {"recovered": [], "down": [], "unknown": []}
    for store in stores:
        states = {row.get("state") for row in latest.get(store, [])}
        if states == {"通过"}:
            result["recovered"].append(store)
        elif states == {"失败"}:
            result["down"].append(store)
        else:
            result["unknown"].append(store)
    result["all_recovered"] = bool(stores) and len(result["recovered"]) == len(stores)
    return result


def select_minimum_cost_route(rows: Iterable[Dict], weight: int) -> Optional[Dict]:
    """从满足限重的线路中选最低费用，同价取线路 ID 字典序最小项。"""
    eligible = (row for row in rows if weight <= row["capacity"])
    selected = min(eligible, key=lambda row: (row["cost"], row["id"]), default=None)
    if selected is None:
        return None
    return {"route": selected["id"], "cost": selected["cost"], "weight": weight}
