from __future__ import annotations


def success_response(data: object) -> dict:
    return {"data": data, "error": None}


def problem_details(
    *,
    title: str,
    status: int,
    detail: str,
    instance: str,
    type_: str = "about:blank",
) -> dict:
    return {
        "type": type_,
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
    }
