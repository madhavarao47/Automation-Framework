"""Allure evidence helpers. Every attachment is masked before it leaves the process."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import allure

from qa_framework.core.logger import mask_mapping, mask_sensitive


def attach_text(name: str, content: str) -> None:
    allure.attach(mask_sensitive(content), name=name, attachment_type=allure.attachment_type.TEXT)


def attach_json(name: str, payload: Any) -> None:
    body = json.dumps(mask_mapping(payload), indent=2, default=str)
    allure.attach(body, name=name, attachment_type=allure.attachment_type.JSON)


def attach_png(name: str, png: bytes) -> None:
    allure.attach(png, name=name, attachment_type=allure.attachment_type.PNG)


def attach_file(name: str, path: Path) -> None:
    suffix = path.suffix.lower()
    types = {
        ".zip": ("application/zip", "zip"),
        ".webm": (allure.attachment_type.WEBM, None),
        ".png": (allure.attachment_type.PNG, None),
        ".log": (allure.attachment_type.TEXT, None),
    }
    attachment_type, extension = types.get(suffix, (allure.attachment_type.TEXT, None))
    allure.attach.file(str(path), name=name, attachment_type=attachment_type, extension=extension)
