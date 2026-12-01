"""社区共管执行交接：现场回执、缺岗续办联与一次有效办结。

这一层补齐“队伍换班”时最容易丢的信息：

* 现场回执（``_field_receipts``）：谁在什么地点、交了哪些材料、跑完了哪些
  现场动作、签字是否齐全。回执先“提交”，网络恢复后再“送达/受理”。
* 缺岗续办联（``_departure_handovers``）：志愿者离岗时，把原共管事项的
  已收材料、未完动作和接手人固定下来，接手队据此续办。
* 办结台账（``_execution_completions``）：同一事项只允许一条办结记录，
  并记录获采用/留档的回执，保证并发或重送都只办结一次。

所有写操作都在 ``store.lock`` 内完成；查询也走同一把锁，避免读到半更新的
状态。模块本身仍只暴露通用资源接口，交接动作由独立路由进入这里。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.store import store

RECEIPT_TABLE = "_field_receipts"
DEPARTURE_TABLE = "_departure_handovers"
COMPLETION_TABLE = "_execution_completions"

# 保护站、管理局和值班负责人可以查看/受理整个事项的回执；
# 普通队员/志愿者只能看到自己留下的实地回执。
AUTHORIZED_ROLES = {"保护站", "管理局", "值班负责人", "负责人", "巡护队长", "管理员"}
DEFAULT_OPERATOR_ROLE = "值班负责人"

OPEN_TASK_STATUSES = {"已共识", "执行中"}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = [part.strip() for part in value.replace("，", ",").split(",")]
        return [part for part in parts if part]
    return [str(item).strip() for item in value if str(item).strip()]


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _task(module: str, task_id: int) -> dict[str, Any] | None:
    return store.find(module, task_id)


def _plan(task: dict[str, Any]) -> list[str]:
    return _dedupe(_string_list(task.get("现场动作")))


def _done(task: dict[str, Any]) -> list[str]:
    return _dedupe(_string_list(task.get("已完成动作")))


def _remaining(task: dict[str, Any]) -> list[str]:
    done = set(_done(task))
    return [action for action in _plan(task) if action not in done]


def _received_materials(task: dict[str, Any]) -> list[str]:
    return _dedupe(_string_list(task.get("已收材料")))


def _set_remaining(task: dict[str, Any]) -> list[str]:
    remaining = _remaining(task)
    task["未完动作"] = remaining
    return remaining


def _executor(task: dict[str, Any]) -> dict[str, Any] | None:
    executor_id = task.get("执行志愿者Id")
    if executor_id in (None, ""):
        return None
    try:
        return store.find("volunteer", int(executor_id))
    except (TypeError, ValueError):
        return None


def _task_name(task: dict[str, Any]) -> str:
    return str(task.get("共管事项") or task.get("社区名称") or f"共管事项{task.get('id')}")


def _receipts(module: str, task_id: int) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(RECEIPT_TABLE)
        if row.get("task_module") == module and int(row.get("task_id", 0)) == task_id
    ]


def _completion(module: str, task_id: int) -> dict[str, Any] | None:
    for row in store.rows(COMPLETION_TABLE):
        if row.get("task_module") == module and int(row.get("task_id", 0)) == task_id:
            return row
    return None


def _slips_for_task(module: str, task_id: int) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(DEPARTURE_TABLE)
        if row.get("task_module") == module and int(row.get("task_id", 0)) == task_id
    ]


def _active_slip(module: str, task_id: int) -> dict[str, Any] | None:
    slips = _slips_for_task(module, task_id)
    for status in ("续办中", "待续办"):
        for slip in slips:
            if slip.get("status") == status:
                return slip
    return slips[-1] if slips else None


def _viewer_is_authorized(viewer_role: str | None, viewer_id: int | None) -> bool:
    if viewer_role is None:
        # 未声明角色的内部调用/值班台按保护站口径处理；带了队员编号则按本人查看。
        return viewer_id is None
    return viewer_role in AUTHORIZED_ROLES


def _visible_receipts(
    module: str,
    task_id: int,
    viewer_id: int | None,
    viewer_role: str | None,
) -> tuple[list[dict[str, Any]], bool]:
    authorized = _viewer_is_authorized(viewer_role, viewer_id)
    rows = _receipts(module, task_id)
    if not authorized and viewer_id is not None:
        rows = [row for row in rows if row.get("reporter_id") == viewer_id]
    elif not authorized:
        rows = []
    rows = sorted(rows, key=lambda row: (str(row.get("submitted_at", "")), int(row.get("id", 0))))
    return rows, authorized


def _receipt_public(receipt: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": receipt.get("id"),
        "receipt_no": receipt.get("receipt_no"),
        "task_module": receipt.get("task_module"),
        "task_id": receipt.get("task_id"),
        "reporter_id": receipt.get("reporter_id"),
        "reporter_name": receipt.get("reporter_name"),
        "team": receipt.get("team"),
        "location": receipt.get("location"),
        "materials": list(receipt.get("materials") or []),
        "completed_actions": list(receipt.get("completed_actions") or []),
        "signed": bool(receipt.get("signed")),
        "complete": bool(receipt.get("complete")),
        "submitted_at": receipt.get("submitted_at"),
        "delivered": bool(receipt.get("delivered")),
        "accepted": bool(receipt.get("accepted")),
        "outcome": receipt.get("outcome") or "待受理",
        "completion_id": receipt.get("completion_id"),
        "note": receipt.get("note", ""),
    }


def _slip_public(slip: dict[str, Any] | None) -> dict[str, Any] | None:
    if slip is None:
        return None
    return {
        "id": slip.get("id"),
        "slip_no": slip.get("slip_no"),
        "volunteer_id": slip.get("volunteer_id"),
        "volunteer_name": slip.get("volunteer_name"),
        "task_module": slip.get("task_module"),
        "task_id": slip.get("task_id"),
        "task_name": slip.get("task_name"),
        "status": slip.get("status"),
        "received_materials": list(slip.get("received_materials") or []),
        "unfinished_actions": list(slip.get("unfinished_actions") or []),
        "receiver_id": slip.get("receiver_id"),
        "receiver_name": slip.get("receiver_name"),
        "receiver_team": slip.get("receiver_team"),
        "created_at": slip.get("created_at"),
        "claimed_at": slip.get("claimed_at"),
        "completed_at": slip.get("completed_at"),
        "completion_id": slip.get("completion_id"),
    }


def _completion_public(completion: dict[str, Any] | None) -> dict[str, Any] | None:
    if completion is None:
        return None
    return {
        "id": completion.get("id"),
        "completion_no": completion.get("completion_no"),
        "task_module": completion.get("task_module"),
        "task_id": completion.get("task_id"),
        "adopted_receipt_id": completion.get("adopted_receipt_id"),
        "adopted_receipt_no": completion.get("adopted_receipt_no"),
        "assignee_id": completion.get("assignee_id"),
        "assignee_name": completion.get("assignee_name"),
        "receiver_id": completion.get("receiver_id"),
        "receiver_name": completion.get("receiver_name"),
        "materials": list(completion.get("materials") or []),
        "completed_actions": list(completion.get("completed_actions") or []),
        "filed_receipts": list(completion.get("filed_receipts") or []),
        "created_at": completion.get("created_at"),
    }


def _task_public(module: str, task: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": task.get("id"),
        "status": task.get("status"),
        "pending": task.get("pending"),
        "社区名称": task.get("社区名称"),
        "共管区域": task.get("共管区域"),
        "共管事项": task.get("共管事项"),
        "执行志愿者Id": task.get("执行志愿者Id"),
        "执行班组": task.get("执行班组"),
        "现场动作": _plan(task),
        "已完成动作": _done(task),
        "未完动作": _remaining(task),
        "已收材料": _received_materials(task),
        "现场回执数": len(_receipts(module, int(task.get("id", 0)))),
        "接手人": task.get("接手人", ""),
        "经办人": task.get("经办人", ""),
        "办结回执": task.get("办结回执", ""),
        "办结时间": task.get("办结时间", ""),
        "办理结果": task.get("办理结果", ""),
    }


def _upcoming_receipt_no(module: str, task_id: int) -> str:
    return f"FR-{module.upper()}-{task_id:03d}-{len(_receipts(module, task_id)) + 1:02d}"


def _submitted_order(receipt: dict[str, Any]) -> tuple[str, int]:
    return (str(receipt.get("submitted_at") or ""), int(receipt.get("id", 0)))


def _find_duplicate(
    module: str,
    task_id: int,
    *,
    receipt_no: str | None,
    client_token: str | None,
    fingerprint: str,
) -> dict[str, Any] | None:
    for receipt in _receipts(module, task_id):
        if receipt_no and receipt.get("receipt_no") == receipt_no:
            return receipt
        if client_token and receipt.get("client_token") == client_token:
            return receipt
        if not receipt_no and not client_token and receipt.get("fingerprint") == fingerprint:
            return receipt
    return None


def _receipt_fingerprint(
    reporter_id: int | None,
    reporter_name: str,
    team: str,
    location: str,
    materials: list[str],
    completed_actions: list[str],
) -> str:
    return "|".join([
        str(reporter_id if reporter_id is not None else reporter_name),
        team,
        location,
        ",".join(sorted(materials)),
        ",".join(sorted(completed_actions)),
    ])


def submit_receipt(
    module: str,
    task_id: int,
    *,
    reporter_id: int | None = None,
    reporter_name: str = "",
    team: str = "",
    location: str = "",
    materials: Any = None,
    completed_actions: Any = None,
    signed: bool = False,
    complete: bool | None = None,
    receipt_no: str | None = None,
    client_token: str | None = None,
    submitted_at: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """登记一张现场回执；重送同一张回执不会新增记录。"""
    materials = _dedupe(_string_list(materials))
    completed_actions = _dedupe(_string_list(completed_actions))
    reporter_name = reporter_name.strip()
    team = team.strip()
    location = location.strip()
    receipt_no = (receipt_no or "").strip() or None
    client_token = (client_token or "").strip() or None

    if not reporter_name and reporter_id is not None:
        volunteer = store.find("volunteer", reporter_id)
        if volunteer is not None:
            reporter_name = str(volunteer.get("姓名") or "")
    if not reporter_name:
        return None, "回执缺少提交人，无法登记"
    if not location:
        return None, "回执缺少现场地点，无法登记"

    fingerprint = _receipt_fingerprint(
        reporter_id, reporter_name, team, location, materials, completed_actions
    )

    with store.lock:
        task = _task(module, task_id)
        if task is None:
            return None, f"共管事项 {task_id} 不存在或已归档"

        existing = _find_duplicate(
            module, task_id,
            receipt_no=receipt_no,
            client_token=client_token,
            fingerprint=fingerprint,
        )
        if existing is not None:
            return existing, (
                f"回执 {existing.get('receipt_no')} 已登记，本次重送未重复受理"
            )

        receipts = store.rows(RECEIPT_TABLE)
        now = submitted_at or _now()
        is_complete = bool(signed and materials and location and complete is not False)
        receipt = {
            "id": _next_id(receipts),
            "receipt_no": receipt_no or _upcoming_receipt_no(module, task_id),
            "task_module": module,
            "task_id": task_id,
            "reporter_id": reporter_id,
            "reporter_name": reporter_name,
            "team": team,
            "location": location,
            "materials": materials,
            "completed_actions": completed_actions,
            "signed": bool(signed),
            "complete": is_complete,
            "submitted_at": now,
            "received_at": None,
            "delivered": False,
            "accepted": False,
            "outcome": "待送达",
            "completion_id": None,
            "client_token": client_token,
            "fingerprint": fingerprint,
            "note": "",
        }
        receipts.append(receipt)
        task["现场回执数"] = len(_receipts(module, task_id))
        if not is_complete:
            reason = []
            if not signed:
                reason.append("签字不齐")
            if not materials:
                reason.append("未附材料")
            receipt["note"] = "、".join(reason) or "记录不完整"
            return receipt, f"回执 {receipt['receipt_no']} 已登记，但{receipt['note']}，暂不能作为办结依据"
        return receipt, f"回执 {receipt['receipt_no']} 已登记，等待联网送达受理"


def deliver_receipts(
    module: str,
    task_id: int,
    *,
    receipt_ids: list[int] | None = None,
    role: str | None = DEFAULT_OPERATOR_ROLE,
) -> tuple[list[dict[str, Any]] | None, str]:
    """网络恢复后把现场回执一起送达；只登记“已到达”，不判定采用。"""
    if role is not None and role not in AUTHORIZED_ROLES:
        return None, f"角色「{role}」无权受理现场回执"
    with store.lock:
        task = _task(module, task_id)
        if task is None:
            return None, f"共管事项 {task_id} 不存在或已归档"
        receipts = _receipts(module, task_id)
        if receipt_ids:
            wanted = set(receipt_ids)
            receipts = [row for row in receipts if int(row.get("id", 0)) in wanted]
        pending = [row for row in receipts if not row.get("delivered")]
        if not pending:
            return [], "没有待送达的现场回执"

        now = _now()
        for receipt in pending:
            receipt["delivered"] = True
            receipt["received_at"] = now
            receipt["outcome"] = "已送达待受理"
            if task.get("status") == "已完成":
                receipt["outcome"] = "办结后到达，留档"
        task["已收材料"] = _dedupe([
            *(task.get("已收材料") or []),
            *(material for receipt in pending for material in receipt.get("materials") or []),
        ])
        return pending, f"已送达 {len(pending)} 张现场回执，等待保护站受理"


def _pick_adopted(
    candidates: list[dict[str, Any]],
    remaining: list[str],
) -> dict[str, Any] | None:
    remaining_set = set(remaining)
    covering = [
        row for row in candidates
        if row.get("complete") and remaining_set.issubset(set(row.get("completed_actions") or []))
    ]
    if not covering:
        return None
    return min(covering, key=_submitted_order)


def accept_receipts(
    module: str,
    task_id: int,
    *,
    reviewer: str = "值班负责人",
    role: str | None = DEFAULT_OPERATOR_ROLE,
    receipt_ids: list[int] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """受理送达回执：采用一张能覆盖未完动作的完整回执，其余留档。"""
    if role is not None and role not in AUTHORIZED_ROLES:
        return None, f"角色「{role}」无权受理现场回执"
    with store.lock:
        task = _task(module, task_id)
        if task is None:
            return None, f"共管事项 {task_id} 不存在或已归档"

        completion = _completion(module, task_id)
        delivered = [row for row in _receipts(module, task_id) if row.get("delivered")]
        if receipt_ids:
            wanted = set(receipt_ids)
            delivered = [row for row in delivered if int(row.get("id", 0)) in wanted]
        if not delivered:
            return None, "没有已送达的现场回执可受理"

        if completion is not None:
            for receipt in delivered:
                if not receipt.get("accepted"):
                    receipt["accepted"] = True
                    receipt["outcome"] = "办结后到达，留档"
                    receipt["completion_id"] = completion.get("id")
            return _completion(module, task_id), "该事项已办结，新到回执仅作留档，不重复办结"

        adopted = next(
            (row for row in _receipts(module, task_id) if row.get("outcome") == "已采用"),
            None,
        )
        if adopted is None:
            adopted = _pick_adopted(
                [row for row in delivered if row.get("complete")],
                _remaining(task),
            )
        if adopted is None:
            return None, "已送达回执尚不能覆盖全部未完现场动作，请继续补交完整回执"

        now = _now()
        for receipt in delivered:
            receipt["accepted"] = True
            if receipt.get("id") == adopted.get("id"):
                receipt["outcome"] = "已采用"
                receipt["accepted_at"] = now
                receipt["reviewer"] = reviewer
            elif receipt.get("outcome") != "已采用":
                receipt["outcome"] = "已留档"
                receipt["accepted_at"] = now
                receipt["reviewer"] = reviewer

        task["已完成动作"] = _dedupe([
            *(task.get("已完成动作") or []),
            *(adopted.get("completed_actions") or []),
        ])
        task["已收材料"] = _dedupe([
            *(task.get("已收材料") or []),
            *(material for receipt in delivered for material in receipt.get("materials") or []),
        ])
        _set_remaining(task)
        return adopted, (
            f"已采用回执 {adopted.get('receipt_no')}（{adopted.get('reporter_name')}），"
            f"其余 {max(len(delivered) - 1, 0)} 张回执留档"
        )


def _blockers(module: str, task: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    if task.get("status") == "已完成":
        blockers.append("该事项已办结")
    remaining = _remaining(task)
    if remaining:
        blockers.append("尚有未完现场动作：" + "、".join(remaining))

    executor = _executor(task)
    if executor is not None and executor.get("status") == "已离岗":
        # 离岗会生成缺岗续办联：必须先由负责人领取并指定接手人，办结结果才有交付对象。
        # 种子数据里历史离岗、未生成续办联的事项，只要完整回执覆盖了全部动作即可办结。
        slip = _active_slip(module, int(task.get("id", 0)))
        if slip is not None and not slip.get("receiver_name"):
            blockers.append(
                f"经办志愿者 {executor.get('姓名')} 已离岗，"
                "请先用缺岗续办联领取续办并指定接手人"
            )
        elif slip is None and remaining:
            blockers.append("经办志愿者已离岗且仍有未完成动作，请先办理缺岗续办联交接")

    if remaining and not any(row.get("outcome") == "已采用" for row in _receipts(module, int(task.get("id", 0)))):
        blockers.append("尚未受理可覆盖未完动作的完整回执")
    return blockers


def complete_execution(module: str, task_id: int) -> tuple[dict[str, Any] | None, str]:
    """完成共管执行：核清材料与动作后只产生一次有效办结。"""
    with store.lock:
        task = _task(module, task_id)
        if task is None:
            return None, f"共管事项 {task_id} 不存在或已归档"

        completion = _completion(module, task_id)
        if completion is not None:
            return task, (
                f"事项已于 {completion.get('created_at')} 由 {completion.get('receiver_name') or completion.get('assignee_name')} "
                f"办结（办结单 {completion.get('completion_no')}），本次未重复办结"
            )
        if task.get("status") == "已完成":
            return None, "该事项已处于已完成状态，不再重复办结"

        # 已送达但尚未受理的回执，在办结时一并完成采用/留档判定，避免两步之间被并发插入。
        delivered = [row for row in _receipts(module, task_id) if row.get("delivered")]
        if delivered and not any(row.get("outcome") == "已采用" for row in delivered):
            adopted = _pick_adopted(
                [row for row in delivered if row.get("complete")],
                _remaining(task),
            )
            if adopted is not None:
                now = _now()
                for receipt in delivered:
                    receipt["accepted"] = True
                    receipt["reviewer"] = "办结核验"
                    receipt["accepted_at"] = now
                    if receipt.get("id") == adopted.get("id"):
                        receipt["outcome"] = "已采用"
                    elif receipt.get("outcome") != "已采用":
                        receipt["outcome"] = "已留档"
                task["已完成动作"] = _dedupe([
                    *(task.get("已完成动作") or []),
                    *(adopted.get("completed_actions") or []),
                ])
                task["已收材料"] = _dedupe([
                    *(task.get("已收材料") or []),
                    *(material for receipt in delivered for material in receipt.get("materials") or []),
                ])
                _set_remaining(task)

        blockers = _blockers(module, task)
        if blockers:
            return None, "无法完成执行：" + "；".join(blockers)

        adopted = next(
            (row for row in _receipts(module, task_id) if row.get("outcome") == "已采用"),
            None,
        )
        if _plan(task) and adopted is None:
            return None, "无法完成执行：尚未受理可覆盖未完动作的完整回执"

        slip = _active_slip(module, task_id)
        receiver_name = str((slip or {}).get("receiver_name") or "")
        receiver_id = (slip or {}).get("receiver_id")
        if not receiver_name and adopted is not None:
            # 没有续办联时，结果交给真正到场提交回执的班组；只提交人签字署名、
            # 原经办人已离岗的，不把结果回授给离岗者。
            adopted_reporter_id = adopted.get("reporter_id")
            if adopted_reporter_id is not None and adopted_reporter_id != task.get("执行志愿者Id"):
                receiver_name = str(adopted.get("reporter_name") or "")
                receiver_id = adopted_reporter_id
            else:
                receiver_name = str(adopted.get("team") or "保护站值班组")
                receiver_id = None
        if not receiver_name:
            receiver_name = "保护站值班组"

        completions = store.rows(COMPLETION_TABLE)
        now = _now()
        completion = {
            "id": _next_id(completions),
            "completion_no": f"JS-{module.upper()}-{task_id:03d}",
            "task_module": module,
            "task_id": task_id,
            "adopted_receipt_id": (adopted or {}).get("id"),
            "adopted_receipt_no": (adopted or {}).get("receipt_no"),
            "assignee_id": (adopted or {}).get("reporter_id"),
            "assignee_name": (adopted or {}).get("reporter_name"),
            "receiver_id": receiver_id,
            "receiver_name": receiver_name,
            "materials": _received_materials(task),
            "completed_actions": _done(task),
            "filed_receipts": [
                {"id": row.get("id"), "receipt_no": row.get("receipt_no"),
                 "reporter_name": row.get("reporter_name")}
                for row in _receipts(module, task_id)
                if adopted is not None and row.get("id") != adopted.get("id")
                and row.get("delivered")
            ],
            "created_at": now,
        }
        completions.append(completion)

        for receipt in _receipts(module, task_id):
            if receipt.get("id") == (adopted or {}).get("id"):
                receipt["completion_id"] = completion["id"]
            elif receipt.get("delivered"):
                receipt["outcome"] = receipt.get("outcome") or "已留档"
                receipt["completion_id"] = completion["id"]

        task["status"] = "已完成"
        task["pending"] = False
        task["abnormal"] = False
        task["接手人"] = receiver_name
        task["经办人"] = (adopted or {}).get("reporter_name", "")
        task["办结回执"] = (adopted or {}).get("receipt_no", "")
        task["办结时间"] = now
        task["办理结果"] = "一次有效办结"
        task["已收材料"] = _received_materials(task)
        _set_remaining(task)

        if slip is not None and slip.get("status") != "已办结":
            slip["status"] = "已办结"
            slip["completed_at"] = now
            slip["completion_id"] = completion["id"]

        target = receiver_name or (adopted or {}).get("reporter_name") or "接手队"
        return task, (
            f"共管事项已办结（办结单 {completion['completion_no']}），"
            f"结果交给接手人 {target}；获采用回执 {completion['adopted_receipt_no'] or '无'}，"
            f"留档回执 {len(completion['filed_receipts'])} 张"
        )


def task_snapshot(
    module: str,
    task_id: int,
    *,
    viewer_id: int | None = None,
    viewer_role: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """按任务号核清现场：离岗/断线重试也能读到原事项、已收材料和未完动作。"""
    with store.lock:
        task = _task(module, task_id)
        if task is None:
            return None, f"共管事项 {task_id} 不存在或已归档"
        receipts, authorized = _visible_receipts(module, task_id, viewer_id, viewer_role)
        completion = _completion(module, task_id)
        slip = _active_slip(module, task_id)
        executor = _executor(task)
        blockers = _blockers(module, task)
        return {
            "task": _task_public(module, task),
            "executor": (
                {
                    "id": executor.get("id"),
                    "name": executor.get("姓名"),
                    "status": executor.get("status"),
                }
                if executor is not None else None
            ),
            "unfinished_actions": _remaining(task),
            "received_materials": _received_materials(task),
            "receipts": [_receipt_public(row) for row in receipts],
            "receipts_restricted": not authorized,
            "departure_handover": _slip_public(slip),
            "completion": _completion_public(completion),
            "can_complete": not blockers,
            "blockers": blockers,
        }, f"事项「{_task_name(task)}」现场材料与未完动作已核清"


def list_departures(
    *,
    status: str | None = None,
    volunteer_id: int | None = None,
) -> tuple[list[dict[str, Any]], str]:
    with store.lock:
        rows = list(store.rows(DEPARTURE_TABLE))
        if status:
            rows = [row for row in rows if row.get("status") == status]
        if volunteer_id is not None:
            rows = [row for row in rows if row.get("volunteer_id") == volunteer_id]
        rows.sort(key=lambda row: int(row.get("id", 0)))
        return [_slip_public(row) for row in rows], f"共 {len(rows)} 张缺岗续办联"


def claim_departure(
    slip_id: int,
    *,
    receiver_id: int | None = None,
    receiver_name: str = "",
    receiver_team: str = "",
    role: str | None = DEFAULT_OPERATOR_ROLE,
) -> tuple[dict[str, Any] | None, str]:
    """负责人领取缺岗续办联，确定接手人后即可续办社区任务。"""
    if role is not None and role not in AUTHORIZED_ROLES:
        return None, f"角色「{role}」无权领取缺岗续办联"
    receiver_name = receiver_name.strip()
    if not receiver_name:
        return None, "领取缺岗续办联必须填写接手人"
    with store.lock:
        slip = store.find(DEPARTURE_TABLE, slip_id)
        if slip is None:
            return None, f"缺岗续办联 {slip_id} 不存在"
        if slip.get("status") == "已办结":
            return None, f"缺岗续办联 {slip.get('slip_no')} 对应事项已办结，无需续办"
        if slip.get("receiver_name"):
            return None, (
                f"缺岗续办联 {slip.get('slip_no')} 已由 {slip.get('receiver_name')} 领取，"
                "不能重复指派接手人"
            )

        task = _task(str(slip.get("task_module")), int(slip.get("task_id", 0)))
        if task is None:
            return None, "续办联对应的共管事项已不存在"
        if task.get("status") == "已完成":
            return None, "续办联对应的共管事项已办结"

        slip["receiver_id"] = receiver_id
        slip["receiver_name"] = receiver_name
        slip["receiver_team"] = receiver_team.strip()
        slip["status"] = "续办中"
        slip["claimed_at"] = _now()
        slip["received_materials"] = _dedupe([
            *(slip.get("received_materials") or []),
            *_received_materials(task),
        ])
        slip["unfinished_actions"] = _remaining(task)

        task["接手人"] = receiver_name
        task["续办状态"] = "续办中"
        return _slip_public(slip), (
            f"缺岗续办联 {slip.get('slip_no')} 已由 {receiver_name} 领取，"
            f"待续做：{'、'.join(slip['unfinished_actions']) or '无'}"
        )


def process_departure(module: str, volunteer_id: int) -> tuple[dict[str, Any] | None, str]:
    """办理离岗：为仍在执行的共管事项生成缺岗续办联。"""
    with store.lock:
        volunteer = store.find(module, volunteer_id)
        if volunteer is None:
            return None, f"志愿者 {volunteer_id} 不存在或已归档"

        volunteer["status"] = "已离岗"
        volunteer["pending"] = False
        volunteer["志愿状态"] = "已离岗"

        created: list[str] = []
        for task in store.rows("community"):
            if task.get("执行志愿者Id") != volunteer_id:
                continue
            if task.get("status") not in OPEN_TASK_STATUSES:
                continue
            task_id = int(task.get("id", 0))
            if any(
                slip.get("status") in {"待续办", "续办中"}
                for slip in _slips_for_task("community", task_id)
            ):
                continue

            received_materials = _dedupe([
                *_received_materials(task),
                *(
                    material
                    for receipt in _receipts("community", task_id)
                    if receipt.get("reporter_id") == volunteer_id and receipt.get("delivered")
                    for material in receipt.get("materials") or []
                ),
            ])
            slips = store.rows(DEPARTURE_TABLE)
            slip = {
                "id": _next_id(slips),
                "slip_no": f"QGRB-{volunteer_id:03d}-{task_id:03d}",
                "volunteer_id": volunteer_id,
                "volunteer_name": volunteer.get("姓名", ""),
                "task_module": "community",
                "task_id": task_id,
                "task_name": _task_name(task),
                "status": "待续办",
                "received_materials": received_materials,
                "unfinished_actions": _remaining(task),
                "receiver_id": None,
                "receiver_name": "",
                "receiver_team": "",
                "created_at": _now(),
                "claimed_at": None,
                "completed_at": None,
                "completion_id": None,
            }
            slips.append(slip)
            task["已收材料"] = received_materials
            task["未完动作"] = _remaining(task)
            task["续办状态"] = "待领取"
            created.append(slip["slip_no"])

        if created:
            volunteer["续办联"] = "、".join(created)
            return volunteer, (
                f"志愿者已办理离岗，生成 {len(created)} 张缺岗续办联：{'、'.join(created)}"
            )
        return volunteer, "志愿者已办理离岗，没有待续办的共管执行事项"


def task_receipts(
    module: str,
    task_id: int,
    *,
    viewer_id: int | None = None,
    viewer_role: str | None = None,
) -> tuple[list[dict[str, Any]] | None, str]:
    with store.lock:
        task = _task(module, task_id)
        if task is None:
            return None, f"共管事项 {task_id} 不存在或已归档"
        rows, authorized = _visible_receipts(module, task_id, viewer_id, viewer_role)
        if not authorized:
            return [_receipt_public(row) for row in rows], (
                f"仅显示本人留下的 {len(rows)} 张实地回执"
            )
        return [_receipt_public(row) for row in rows], f"共 {len(rows)} 张实地回执"


def list_my_receipts(
    *,
    reporter_id: int,
    viewer_id: int | None = None,
    viewer_role: str | None = None,
) -> tuple[list[dict[str, Any]] | None, str]:
    """队员重试/断线后按本人编号找回自己提交过的回执和原共管事项。"""
    authorized = _viewer_is_authorized(viewer_role, viewer_id)
    if not authorized and viewer_id is not None and viewer_id != reporter_id:
        return None, "越权查询：只能查看自己留下的实地回执"
    with store.lock:
        rows = [
            row for row in store.rows(RECEIPT_TABLE)
            if row.get("reporter_id") == reporter_id
        ]
        rows.sort(key=lambda row: (str(row.get("submitted_at", "")), int(row.get("id", 0))))
        return [_receipt_public(row) for row in rows], f"共 {len(rows)} 张本人实地回执"
