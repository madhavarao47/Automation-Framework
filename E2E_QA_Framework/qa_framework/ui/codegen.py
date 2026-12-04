"""Generate executable Python/pytest code from a structured recording.

Supported output: language ``python`` + framework ``pytest`` (Skill.md 4.1: only combinations
the generator supports are offered).
"""

from __future__ import annotations

import json
import keyword
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from qa_framework.ui.executor import UNHEALED
from qa_framework.ui.recording import ASSERTIONS, Action, Candidate, Recording, Target, to_python

SUPPORTED_OUTPUTS = {("python", "pytest")}
_ROLE_SUFFIX = {
    "button": "button", "link": "link", "textbox": "input", "searchbox": "input",
    "combobox": "select", "listbox": "select", "checkbox": "checkbox", "radio": "radio",
    "heading": "heading", "img": "image", "spinbutton": "input",
}  # fmt: skip
_TAG_SUFFIX = {"input": "input", "textarea": "input", "select": "select", "a": "link"}


@dataclass
class CodeOptions:
    comments: bool = True
    pretty: bool = True
    healing: bool = False  # emit healed(page, TARGET) instead of a single fixed locator


def _target_literal(target: Target) -> str:
    candidates = [{k: v for k, v in asdict(c).items() if v is not None} for c in target.candidates]
    return repr({"name": target.name, "candidates": candidates, "fingerprint": target.fingerprint})


def _const_name(target: Target, used: set[str]) -> str:
    source = target.primary.value if target.primary.strategy == "testid" else target.name
    base = identifier(source, "element").rstrip("_").upper()
    name, n = base, 2
    while name in used:
        name, n = f"{base}_{n}", n + 1
    used.add(name)
    return name


@dataclass
class GeneratedFile:
    path: str  # project-relative POSIX path
    content: str


@dataclass
class PomResult:
    test: GeneratedFile
    pages: list[GeneratedFile] = field(default_factory=list)
    data: GeneratedFile | None = None

    @property
    def files(self) -> list[GeneratedFile]:
        return [*self.pages, self.test, *([self.data] if self.data else [])]


def ensure_supported(language: str, framework: str) -> None:
    if (language, framework) not in SUPPORTED_OUTPUTS:
        raise ValueError(
            f"Code generation for {language} + {framework} is not available yet. "
            "Supported: Python + Pytest."
        )


def _lit(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _fit(comment: str, width: int = 92) -> str:
    """Comments are not wrapped by formatters; keep them inside the line limit."""
    return comment if len(comment) <= width else comment[: width - 1] + "…"


def identifier(text: str, fallback: str = "element") -> str:
    words = re.findall(r"[a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower())
    name = "_".join(words)[:40].strip("_") or fallback
    if name[0].isdigit():
        name = f"{fallback}_{name}"
    return f"{name}_" if keyword.iskeyword(name) else name


def describe(action: Action) -> str:
    target = f'"{action.target.name}"' if action.target else ""
    labels = {
        "goto": f"Open {action.url}",
        "wait_for_url": f"Wait for URL {action.url}",
        "click": f"Click {target}",
        "dblclick": f"Double-click {target}",
        "hover": f"Hover {target}",
        "fill": f"Fill {target}",
        "press": f"Press {action.value} in {target}",
        "check": f"Check {target}",
        "uncheck": f"Uncheck {target}",
        "select": f"Select {action.display_value()} in {target}",
        "assert_visible": f"Assert {target} is visible",
        "assert_hidden": f"Assert {target} is hidden",
        "assert_text": f"Assert {target} has text",
        "assert_value": f"Assert {target} has value",
        "assert_enabled": f"Assert {target} is enabled",
        "assert_count": f"Assert {target} count is {action.value}",
        "assert_snapshot": f"Assert accessibility snapshot of {target}",
        "assert_url": "Assert page URL",
        "assert_title": "Assert page title",
        "assert_visual": f"Visual check '{action.value}'",
    }
    return labels[action.type]


def _value_expr(action: Action) -> str:
    if action.secret:
        return f"os.environ[{_lit(action.secret)}]"
    return _lit(action.value if action.value is not None else "")


def _url_expectation(url: str) -> str:
    # Query values may be session-specific (and are masked when recorded), so match the path.
    parts = urlsplit(url)
    if parts.query or parts.fragment:
        base = url.split("?", 1)[0].split("#", 1)[0]
        return f"re.compile({_lit('^' + re.escape(base))})"
    return _lit(url)


def action_statement(action: Action, locator: str, value: str | None = None) -> str:
    """One Python statement for an action; ``locator`` is the locator expression."""
    value = value if value is not None else _value_expr(action)
    t = action.type
    simple = {
        "click": "click()", "dblclick": "dblclick()", "hover": "hover()",
        "check": "check()", "uncheck": "uncheck()",
    }  # fmt: skip
    if t in simple:
        return f"{locator}.{simple[t]}"
    if t == "fill":
        return f"{locator}.fill({value})"
    if t == "press":
        return f"{locator}.press({value})"
    if t == "select":
        return f"{locator}.select_option({value})"
    asserts = {
        "assert_visible": "to_be_visible()", "assert_hidden": "to_be_hidden()",
        "assert_enabled": "to_be_enabled()",
    }  # fmt: skip
    if t in asserts:
        return f"expect({locator}).{asserts[t]}"
    if t == "assert_text":
        return f"expect({locator}).to_have_text({value})"
    if t == "assert_value":
        return f"expect({locator}).to_have_value({value})"
    if t == "assert_count":
        return f"expect({locator}).to_have_count({int(action.value or 0)})"
    if t == "assert_snapshot":
        return f"expect({locator}).to_match_aria_snapshot({value})"
    raise ValueError(f"No element statement for '{t}'")


def page_statement(action: Action) -> str:
    url = action.url or str(action.value or "")
    if action.type == "goto":
        return f"page.goto({_lit(url)})"
    if action.type == "wait_for_url":
        return f"page.wait_for_url({_url_expectation(url)})"
    if action.type == "assert_url":
        return f"expect(page).to_have_url({_url_expectation(str(action.value or url))})"
    if action.type == "assert_title":
        return f"expect(page).to_have_title({_lit(action.value or '')})"
    if action.type == "assert_visual":
        opts = action.options
        args = [f"page, {_lit(action.value)}"]
        if opts.get("mask"):
            args.append(f"mask={_lit(opts['mask'])}")
        if opts.get("max_diff_percent", 0.1) != 0.1:
            args.append(f"max_diff_percent={opts['max_diff_percent']}")
        if opts.get("pixel_threshold", 0.1) != 0.1:
            args.append(f"pixel_threshold={opts['pixel_threshold']}")
        if not opts.get("full_page", True):
            args.append("full_page=False")
        return f"expect_visual({', '.join(args)})"
    raise ValueError(f"No page statement for '{action.type}'")


def _framework_imports(code_body: str) -> str:
    lines = []
    if "healed(" in code_body:
        lines.append("from qa_framework.ui.healing import healed")
    if "expect_visual(" in code_body:
        lines.append("from qa_framework.ui.visual import expect_visual")
    return "\n".join(lines)


def _imports(code_body: str) -> str:
    lines = []
    if "os.environ" in code_body:
        lines.append("import os")
    if "re.compile" in code_body:
        lines.append("import re")
    return "\n".join(lines)


def format_code(code: str) -> str:
    """Format with ruff when available; return the input unchanged otherwise."""
    return format_many({"generated.py": code})["generated.py"]


def format_many(sources: dict[str, str]) -> dict[str, str]:
    """Format several Python sources with a single ruff invocation (one process, not N)."""
    if not sources:
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        names = {key: f"f{i}.py" for i, key in enumerate(sources)}
        for key, filename in names.items():
            Path(tmp, filename).write_text(sources[key], encoding="utf-8")
        try:
            subprocess.run(  # noqa: S603
                [sys.executable, "-m", "ruff", "format", "--line-length", "100",
                 "--no-cache", tmp],
                capture_output=True, timeout=30, check=False,
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            return dict(sources)
        return {
            key: Path(tmp, filename).read_text(encoding="utf-8") for key, filename in names.items()
        }


def validate_python(code: str) -> str | None:
    """Return a syntax error message, or None if the code compiles."""
    try:
        compile(code, "<generated>", "exec")
    except SyntaxError as exc:
        return f"line {exc.lineno}: {exc.msg}"
    return None


# --------------------------------------------------------------------------- flat test
def generate_test(recording: Recording, options: CodeOptions | None = None) -> str:
    ensure_supported(recording.language, recording.framework)
    options = options or CodeOptions()
    body: list[str] = []
    constants: dict[tuple, tuple[str, Target]] = {}
    used_names: set[str] = set()

    def locator_for(action: Action) -> str:
        target = action.target
        assert target is not None
        if not options.healing or action.type in UNHEALED:
            return to_python(target.primary)
        p = target.primary
        key = (p.strategy, p.value, p.name, p.nth)
        if key not in constants:
            constants[key] = (_const_name(target, used_names), target)
        assertion = ", assertion=True" if action.type in ASSERTIONS else ""
        return f"healed(page, {constants[key][0]}{assertion})"

    for index, action in enumerate(recording.actions, 1):
        if action.target:
            statement = action_statement(action, locator_for(action))
        else:
            statement = page_statement(action)
        if options.comments:
            body.append(_fit(f"# Step {index}: {describe(action)}"))
        body.append(statement if action.enabled else f"# (disabled) {statement}")
        if (options.comments and not options.healing and action.target
                and len(action.target.candidates) > 1):  # fmt: skip
            alt = to_python(action.target.candidates[1])
            body.append(f"# alternative locator: {alt}")
    body_text = "\n".join(f"    {line}" for line in body) or "    pass"
    header = (
        f'"""Recorded test: {recording.name} ({len(recording.actions)} actions).\n\n'
        f"Generated from recordings/{recording.name}.json. Regenerate instead of editing.\n"
        '"""\n\n'
    )
    imports = _imports(body_text)
    playwright_names = "Page, expect" if "expect(" in body_text else "Page"
    framework = _framework_imports(body_text)
    healing_import = f"\n{framework}\n" if framework else ""
    const_block = "".join(
        f"{name} = {_target_literal(target)}\n" for name, target in constants.values()
    )
    if const_block:
        comment = "# Self-healing targets: candidates are tried in order, then fuzzy matching.\n"
        const_block = "\n" + comment + const_block
    code = (
        header
        + (imports + "\n\n" if imports else "")
        + f"from playwright.sync_api import {playwright_names}\n"
        + healing_import
        + const_block
        + "\n\n"
        + f"def test_{recording.name}(page: Page) -> None:\n{body_text}\n"
    )
    return format_code(code) if options.pretty else code


# --------------------------------------------------------------------------- POM
@dataclass
class _Element:
    attr: str
    target: Target

    @property
    def candidate(self) -> Candidate:
        return self.target.primary

    @property
    def const(self) -> str:
        return self.attr.upper()


@dataclass
class _PageModel:
    class_name: str
    module: str
    path: str
    elements: dict[tuple, _Element] = field(default_factory=dict)
    methods: dict[str, str] = field(default_factory=dict)  # name -> source


def _page_key(url: str | None) -> str:
    return urlsplit(url or "").path or "/"


def _page_names(recording: Recording) -> dict[str, tuple[str, str]]:
    """path -> (ClassName, module_name), unique per recording."""
    names: dict[str, tuple[str, str]] = {}
    used: set[str] = set()
    for action in recording.actions:
        path = _page_key(action.url)
        if path in names:
            continue
        stem = re.sub(r"\.(html?|php|aspx?)$", "", path.rstrip("/").rsplit("/", 1)[-1])
        has_password = any(
            a.secret and _page_key(a.url) == path for a in recording.actions if a.type == "fill"
        )
        base = "login" if has_password else identifier(stem, "home") if stem else "home"
        candidate, n = base, 2
        while candidate in used:
            candidate, n = f"{base}_{n}", n + 1
        used.add(candidate)
        class_name = "".join(part.capitalize() for part in candidate.split("_")) + "Page"
        names[path] = (class_name, f"{candidate}_page")
    return names


def _element_attr(action: Action, page: _PageModel) -> str:
    target = action.target
    assert target is not None
    p = target.primary
    key = (p.strategy, p.value, p.name, p.nth)
    if key in page.elements:
        return page.elements[key].attr
    role = target.fingerprint.get("role") or ""
    tag = target.fingerprint.get("tag") or ""
    suffix = _ROLE_SUFFIX.get(role) or _TAG_SUFFIX.get(tag) or "element"
    # Test ids are usually the most meaningful, stable names (e.g. "shopping-cart-badge").
    source = target.primary.value if target.primary.strategy == "testid" else target.name
    base = identifier(source).rstrip("_")
    if base[:1].isdigit() or not base:
        base = identifier(target.name).rstrip("_")
    if not base.endswith(suffix):
        base = f"{base}_{suffix}"
    attr, n = base, 2
    existing = {e.attr for e in page.elements.values()}
    while attr in existing or attr in ("page", "open", "logger"):
        attr, n = f"{base}_{n}", n + 1
    page.elements[key] = _Element(attr, target)
    return attr


def _method_for(action: Action, attr: str, page: _PageModel) -> tuple[str, bool]:
    """Return (method name, takes_value) and register the method on the page."""
    verb = {"dblclick": "double_click"}.get(action.type, action.type)
    element = (
        re.sub(r"_(button|link|input|element|select|checkbox|radio|heading)$", "", attr) or attr
    )
    name = f"{verb}_{element}"
    takes_value = action.type in ("fill", "press", "select")
    if name not in page.methods:
        param = ", value: str | list[str]" if action.type == "select" else ", value: str"
        signature = f"def {name}(self{param if takes_value else ''}) -> None:"
        statement = action_statement(action, f"self.{attr}", value="value")
        page.methods[name] = f"    {signature}\n        {statement}\n"
    return name, takes_value


def convert_to_pom(recording: Recording, options: CodeOptions | None = None) -> PomResult:
    ensure_supported(recording.language, recording.framework)
    options = options or CodeOptions()
    names = _page_names(recording)
    pages: dict[str, _PageModel] = {
        path: _PageModel(cls, module, path) for path, (cls, module) in names.items()
    }
    data: dict[str, object] = {"start_url": recording.start_url}
    used_pages: list[str] = []
    body: list[str] = []

    def data_key(base: str) -> str:
        key, n = base, 2
        while key in data:
            key, n = f"{base}_{n}", n + 1
        return key

    def assertion_locator(action: Action, model: _PageModel, var: str, attr: str) -> str:
        if not options.healing:
            return f"{var}.{attr}"
        if action.type in UNHEALED:
            return to_python(action.target.primary, receiver="page")
        # Assertions never use fuzzy matching, so a test cannot pass on the wrong element.
        return f"healed(page, {var}.{attr.upper()}, assertion=True)"

    for index, action in enumerate(recording.actions, 1):
        comment = f"# Step {index}: {describe(action)}" if options.comments else None
        if not action.enabled:
            if comment:
                body.append(_fit(f"{comment} (disabled in recording)"))
            continue
        if comment:
            body.append(_fit(comment))
        if action.target is None:
            if action.type == "goto" and action.url == recording.start_url:
                body.append('page.goto(DATA["start_url"])')
            else:
                body.append(page_statement(action))
            continue

        page_model = pages[_page_key(action.url)]
        var = page_model.module.removesuffix("_page") + "_page"
        if page_model.class_name not in used_pages:
            used_pages.append(page_model.class_name)
        attr = _element_attr(action, page_model)

        if action.type.startswith("assert_"):
            # Assertions stay in the test (Skill.md 9, tab 2); test data comes from the data file.
            value = None
            if (
                action.type in ("assert_text", "assert_value", "assert_snapshot")
                and not action.secret
            ):
                key = data_key(f"expected_{attr}")
                data[key] = action.value or ""
                value = f"DATA[{_lit(key)}]"
            body.append(action_statement(action, assertion_locator(action, page_model, var, attr),
                                         value=value))  # fmt: skip
            continue

        method, takes_value = _method_for(action, attr, page_model)
        if not takes_value:
            body.append(f"{var}.{method}()")
        elif action.secret:
            body.append(f"{var}.{method}(os.environ[{_lit(action.secret)}])")
        else:
            key = data_key(identifier(method.split("_", 1)[1]) if action.type == "fill" else attr)
            data[key] = action.value if action.value is not None else ""
            body.append(f"{var}.{method}(DATA[{_lit(key)}])")

    package = f"pages/generated/{recording.name}"
    page_files: list[GeneratedFile] = [
        GeneratedFile(
            f"{package}/__init__.py",
            f'"""Page objects generated from recording {recording.name}."""\n',
        )
    ]
    for model in pages.values():
        if model.class_name not in used_pages:
            continue
        methods = "\n".join(model.methods.values())
        if options.healing:
            consts = "".join(
                f"    {e.const}: ClassVar[dict] = {_target_literal(e.target)}\n"
                for e in model.elements.values()
            )
            props = "".join(
                f"\n    @property\n    def {e.attr}(self) -> Locator:\n"
                f"        return healed(self.page, self.{e.const})\n"
                for e in model.elements.values()
            )
            body_src = (
                f"    PATH = {_lit(model.path)}\n"
                + ("\n" + consts if consts else "")
                + props
                + ("\n" + methods if methods else "")
            )
            imports_src = (
                "from typing import ClassVar\n\n"
                "from playwright.sync_api import Locator\n\n"
                "from qa_framework.ui.base_page import BasePage\n"
                "from qa_framework.ui.healing import healed\n\n\n"
            )
        else:
            init_lines = [
                f"        self.{e.attr} = {to_python(e.candidate, receiver='page')}"
                for e in model.elements.values()
            ]
            body_src = (
                f"    PATH = {_lit(model.path)}\n\n"
                "    def __init__(self, page: Page) -> None:\n"
                "        super().__init__(page)\n"
                + ("\n".join(init_lines) + "\n" if init_lines else "")
                + ("\n" + methods if methods else "")
            )
            imports_src = (
                "from playwright.sync_api import Page\n\n"
                "from qa_framework.ui.base_page import BasePage\n\n\n"
            )
        source = (
            f'"""{model.class_name}: page object for {model.path}.\n\n'
            f'Generated from recording {recording.name}.\n"""\n\n'
            + imports_src
            + f"class {model.class_name}(BasePage):\n"
            + body_src
        )
        page_files.append(GeneratedFile(f"{package}/{model.module}.py", source))

    page_vars = []
    for model in pages.values():
        if model.class_name in used_pages:
            var = model.module.removesuffix("_page") + "_page"
            page_vars.append(f"    {var} = {model.class_name}(page)")
    imports_pages = "\n".join(
        sorted(
            f"from pages.generated.{recording.name}.{m.module} import {m.class_name}"
            for m in pages.values()
            if m.class_name in used_pages
        )
    )
    body_text = "\n".join(f"    {line}" for line in body)
    std_imports = _imports(body_text)
    playwright_names = "Page, expect" if "expect(" in body_text else "Page"
    test = (
        f'"""Page-object test generated from recording {recording.name}."""\n\n'
        + (std_imports + "\n\n" if std_imports else "")
        + f"from playwright.sync_api import {playwright_names}\n\n"
        + (imports_pages + "\n" if imports_pages else "")
        + (_framework_imports(body_text) + "\n" if _framework_imports(body_text) else "")
        + "from qa_framework.utilities.data_reader import read_json\n\n"
        + f'DATA = read_json("recorded/{recording.name}.json")\n\n\n'
        + f"def test_{recording.name}(page: Page) -> None:\n"
        + ("\n".join(page_vars) + "\n\n" if page_vars else "")
        + (body_text or "    pass")
        + "\n"
    )
    result = PomResult(
        test=GeneratedFile(f"tests/ui/recorded/test_{recording.name}.py", test),
        pages=page_files,
        data=GeneratedFile(
            f"test_data/recorded/{recording.name}.json", json.dumps(data, indent=2) + "\n"
        ),
    )
    if options.pretty:
        python_files = {f.path: f.content for f in result.files if f.path.endswith(".py")}
        formatted = format_many(python_files)
        for file in result.files:
            if file.path in formatted:
                file.content = formatted[file.path]
    return result
