"""第 1 層：框架規則樹的載入與機械切段。

本層讀取權威原檔；角色／階段的固定立即節選取住 layers，⛔ 不解析散文判適用。
⛔ 不解析散文語意；切段只認 markdown 的 `## ` 行。
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import metadata, resources
import re
from pathlib import Path

from wfx.core.errors import LayerMissing, MalformedInput

CORE_DIR = "core"
STAGES_DIR = "stages"
ROLES_DIR = "roles"
# 選用文件模組：`modules/<名稱>/<階段>.md`，隨框架規則樹出貨（vnext/cli/README.md「選用文件模組」）。
MODULES_DIR = "modules"

# distribution 名稱＝`vnext/cli/pyproject.toml` 的 `[project] name`；版本值的唯一居所也在那裡。
DISTRIBUTION = "ai-workflow-vnext"
RULES_DIR = "rules"

# 第 1 層規則樹實際被讀的那一份，只有兩種來源。
PACKAGE, OVERRIDE = "package", "override"
UNKNOWN_VERSION = "unknown"


def default_rules_root() -> Path:
    """預設＝`wfx` 套件內的 package data（`wfx/rules`）。

    走 `importlib.resources` 而非相對本檔數層 parents：裝在 site-packages 時沒有
    `vnext/` 那幾層，原始碼樹直跑時兩者指到同一個目錄。`--rules-root` 覆寫在兩種情況下都生效。
    """
    return Path(resources.files("wfx").joinpath(RULES_DIR))


def package_version() -> str:
    """`ai-workflow-vnext` 的安裝版本；**⛔ 不建立第二個版本來源**。

    未安裝（例如以 PYTHONPATH 直跑原始碼樹）＝`unknown`，⛔ 不改由檔案或常數補一個值。
    """
    try:
        return metadata.version(DISTRIBUTION)
    except metadata.PackageNotFoundError:
        return UNKNOWN_VERSION


def rules_provenance(rules_root: Path | None) -> tuple[str, str]:
    """(來源, 版本)：給了 `--rules-root` 就是 `override`，否則讀套件內的規則樹。

    給了就驗形狀（`core/` 是目錄且其下有 `*.md`，與 `core_docs` 同一判準），⛔ 不判內容；
    不合法＝`LayerMissing`（rc 1），⛔ 不照樣報 `override`。`--rules-root` 指向 `rules/` 目錄本身，
    ⛔ 不是 checkout 根目錄。
    """
    if rules_root is not None and not _core_paths(rules_root):
        raise LayerMissing("framework", CORE_DIR,
                           "--rules-root 要指向含 core/ 的 rules/ 目錄本身，⛔ 不是 checkout 根目錄；"
                           f"找不到 {rules_root}/{CORE_DIR} 或其下沒有 *.md")
    return (OVERRIDE if rules_root is not None else PACKAGE), package_version()


def _core_paths(rules_root: Path) -> list[Path] | None:
    """規則樹形狀的唯一判準：`core/` 不是目錄＝None，否則回其下的 `*.md`（可能為空）。

    `core_docs`（brief 載入）與 `rules_provenance`（facts 驗 `--rules-root`）共用，⛔ 不另立第二套。
    """
    directory = rules_root / CORE_DIR
    if not directory.is_dir():
        return None
    return list(directory.glob("*.md"))


def read_doc(rules_root: Path, rel: str) -> str:
    path = rules_root / rel
    if not path.is_file():
        raise LayerMissing("framework", rel, f"找不到 {path}")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise LayerMissing("framework", rel, "檔案為空")
    return text


def core_docs(rules_root: Path) -> list[tuple[str, str]]:
    paths = _core_paths(rules_root)
    if paths is None:
        raise LayerMissing("framework", CORE_DIR, f"找不到 {rules_root / CORE_DIR}")
    rels = sorted(f"{CORE_DIR}/{p.name}" for p in paths)
    if not rels:
        raise LayerMissing("framework", CORE_DIR, "目錄下沒有規則文件")
    return [(rel, read_doc(rules_root, rel)) for rel in rels]


def stage_doc(rules_root: Path, stage: str) -> tuple[str, str]:
    rel = f"{STAGES_DIR}/{stage}.md"
    return rel, read_doc(rules_root, rel)


def role_doc(rules_root: Path, role: str) -> tuple[str, str]:
    rel = f"{ROLES_DIR}/{role}.md"
    return rel, read_doc(rules_root, rel)


def module_stage_docs(rules_root: Path, name: str, stages) -> dict[str, tuple[str, str]]:
    """一個已啟用模組的文件：{階段: (相對路徑, 原文)}。

    模組＝`modules/<名稱>/` 目錄；檔名（去 `.md`）就是生效的階段，⛔ 不讀 frontmatter、⛔ 不判內容。
    目錄不在或沒有文件＝`LayerMissing`；檔名不在階段值域＝規則樹寫錯＝`MalformedInput`，
    ⛔ 不得靜默變成「永遠不生效」的文件。
    """
    directory = rules_root / MODULES_DIR / name
    rel_dir = f"{MODULES_DIR}/{name}"
    if not directory.is_dir():
        raise LayerMissing("framework", rel_dir, f"已在 .wf/config.json 啟用，但規則樹找不到 {directory}")
    docs = {p.stem: f"{rel_dir}/{p.name}" for p in sorted(directory.glob("*.md"))}
    if not docs:
        raise LayerMissing("framework", rel_dir, "目錄下沒有模組文件")
    stray = sorted(stem for stem in docs if stem not in stages)
    if stray:
        raise MalformedInput(f"framework:{rel_dir} 的檔名不是階段值：{'、'.join(stray)}")
    return {stage: (rel, read_doc(rules_root, rel)) for stage, rel in docs.items()}


def split_sections(text: str) -> list[tuple[str, str]]:
    """切成 (節名, 內文)。第一個 `## ` 之前的內容（frontmatter＋H1）＝前言。"""
    anchor = "前言"
    buf: list[str] = []
    out: list[tuple[str, str]] = []
    for line in text.splitlines():
        if line.startswith("## "):
            out.append((anchor, "\n".join(buf).strip("\n")))
            anchor = line[3:].strip()
            buf = []
        else:
            buf.append(line)
    out.append((anchor, "\n".join(buf).strip("\n")))
    return [(a, b) for a, b in out if b]


def headings(text: str) -> list[str]:
    return [line[3:].strip() for line in text.splitlines() if line.startswith("## ")]


# `core/github.md` §1 的五章節清單＝規則樹的居所；⛔ 不在程式碼內建標題字面。
_ISSUE_SECTION_ROW = re.compile(r"^\d+\.\s+`##\s+(?P<title>[^`]+)`")


def issue_section_titles(rules_root: Path) -> tuple[str, ...]:
    """從 `core/github.md` 機械抽出 Issue body 的固定章節標題。

    ⛔ 不判內容、⛔ 不硬寫標題——抽不到就是規則樹的問題，往上丟 typed 失敗。
    """
    text = read_doc(rules_root, f"{CORE_DIR}/github.md")
    titles = tuple(
        m.group("title").strip()
        for m in (_ISSUE_SECTION_ROW.match(line.strip()) for line in text.splitlines())
        if m
    )
    if not titles:
        raise LayerMissing("framework", f"{CORE_DIR}/github.md", "抽不出 Issue body 的固定章節標題")
    return titles


def section_spans(text: str) -> list[tuple[str, int, int]]:
    """每個 `## ` 節的 (節名, 起始行號 1-based, 內文非空行數)。

    ⛔ 只認 `## ` 行、⛔ 不含第一個 `## ` 之前的前言（那段沒有節名可定位）。
    同名節重複出現時逐個回，去重交給呼叫端決定要第幾個。
    """
    out: list[tuple[str, int, int]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## "):
            out.append((line[3:].strip(), number, 0))
        elif line.strip() and out:
            anchor, start, filled = out[-1]
            out[-1] = (anchor, start, filled + 1)
    return out


# 固定章節的三態；`core/github.md` §1 的「標題在且其下非空」只有這三個結果。
PRESENT, EMPTY, MISSING = "非空", "空", "缺章節"


def required_sections(titles, text: str) -> list[tuple[str, str, int | None, int]]:
    """固定章節的機械事實：每個標題回 (標題, 三態, 起始行號｜None, 非空行數)。

    這是**必要章節的唯一解析來源**——`facts` 與 `brief` 都走這裡，兩邊才不會對同一份 body
    給出互相矛盾的事實。只認 `## `（`# ` ⛔ 不是契約寫的那個層級），同名重複時只看**第一個**
    （後面的由呼叫端另行照列）。⛔ 不解析散文語意、⛔ 不判內容好壞。
    """
    first: dict[str, tuple[int, int]] = {}
    for anchor, start, filled in section_spans(text or ""):
        first.setdefault(anchor, (start, filled))
    out: list[tuple[str, str, int | None, int]] = []
    for title in titles:
        span = first.get(title)
        if span is None:
            out.append((title, MISSING, None, 0))
        else:
            out.append((title, PRESENT if span[1] else EMPTY, span[0], span[1]))
    return out


# `core/github.md` §1 的選用章節「相連任務登記」：三行機械抽出，⛔ 不在程式碼內建標題、角色或章節字面。
_LINKED_TITLE = re.compile(r"^選用章節標題：`##\s+(?P<title>[^`]+)`\s*$")
_LINKED_ROLES = re.compile(r"^帶入角色：(?P<items>.+)$")
_LINKED_SECTIONS = re.compile(r"^帶入章節：(?P<items>.+)$")
_BACKTICKED = re.compile(r"`(?P<item>[^`]+)`")
_HEADING_ITEM = re.compile(r"^##\s+(?P<title>.+)$")


@dataclass(frozen=True)
class LinkedSpec:
    """相連任務登記的三項規則值，全部逐字抽自 `core/github.md` §1。"""
    title: str
    roles: tuple[str, ...]
    sections: tuple[str, ...]


def _one_line(text: str, pattern: re.Pattern, rel: str, label: str) -> re.Match:
    found = [m for m in (pattern.match(line.strip()) for line in text.splitlines()) if m]
    if not found:
        raise LayerMissing("framework", rel, f"抽不出「{label}」行")
    if len(found) > 1:
        raise MalformedInput(f"framework:{rel} 的「{label}」行出現 {len(found)} 次")
    return found[0]


def linked_task_spec(rules_root: Path) -> LinkedSpec:
    """從 `core/github.md` 機械抽出選用章節標題、帶入角色與帶入章節。

    抽不到＝規則樹的問題（`LayerMissing`）；行重複、項目不是反引號值、章節不是 `## ` 標題
    ＝形狀錯（`MalformedInput`）。角色是否在值域內由呼叫端以 values.md 驗（本模組⛔ 不 import values）。
    """
    rel = f"{CORE_DIR}/github.md"
    text = read_doc(rules_root, rel)
    title = _one_line(text, _LINKED_TITLE, rel, "選用章節標題").group("title").strip()
    roles = tuple(m.group("item").strip() for m in _BACKTICKED.finditer(
        _one_line(text, _LINKED_ROLES, rel, "帶入角色").group("items")))
    raw_sections = tuple(m.group("item").strip() for m in _BACKTICKED.finditer(
        _one_line(text, _LINKED_SECTIONS, rel, "帶入章節").group("items")))
    if not roles:
        raise MalformedInput(f"framework:{rel} 的「帶入角色」行沒有反引號值")
    if not raw_sections:
        raise MalformedInput(f"framework:{rel} 的「帶入章節」行沒有反引號值")
    sections = []
    for item in raw_sections:
        m = _HEADING_ITEM.match(item)
        if m is None:
            raise MalformedInput(f"framework:{rel} 的「帶入章節」項目不是 `## ` 標題：{item}")
        sections.append(m.group("title").strip())
    return LinkedSpec(title, roles, tuple(sections))


def section_text(text: str, title: str) -> str | None:
    """`## <title>` 第一次出現的那一節內文（原樣，去頭尾空行）；標題不在＝None。

    與 `required_sections` 同一規則：只認 `## `、同名重複只看第一個。⛔ 不解析內文。
    """
    buf: list[str] | None = None
    for line in (text or "").splitlines():
        if line.startswith("## "):
            if buf is not None:
                break
            if line[3:].strip() == title:
                buf = []
        elif buf is not None:
            buf.append(line)
    return None if buf is None else "\n".join(buf).strip("\n")


# `core/github.md` §2 的七個核心概念表：概念｜落地｜值。三欄逐字抽出，
# 「落地」的措辭（SingleSelect／text／date／內建 `Status`）要怎麼對到平台的欄位型別，
# 是平台細節、住 `wfx/gh/adopt.py`；本層只負責把表格切成三欄。
_CONCEPT_SECTION = "## 2 · 七個核心概念"
_CONCEPT_ROW = re.compile(r"^\|(?P<concept>[^|]+)\|(?P<landing>[^|]+)\|(?P<values>[^|]*)\|\s*$")


def core_concept_rows(rules_root: Path) -> tuple[tuple[str, str, str], ...]:
    """(概念, 落地, 值) 逐字，順序沿用文件。⛔ 不判內容、⛔ 不內建概念名。

    抽不到＝規則樹的問題，往上丟 typed 失敗（採用清單連「該有哪些欄位」都說不出來時
    ⛔ 不得靜默少報一項）。
    """
    rel = f"{CORE_DIR}/github.md"
    text = read_doc(rules_root, rel)
    if _CONCEPT_SECTION not in text:
        raise LayerMissing("framework", rel, f"找不到「{_CONCEPT_SECTION}」")
    block = text.split(_CONCEPT_SECTION, 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in block.splitlines():
        m = _CONCEPT_ROW.match(line.strip())
        if m is None:
            continue
        concept, landing, allowed = (m.group(k).strip() for k in ("concept", "landing", "values"))
        if concept in ("概念",) or not set(concept) - set("-: "):
            continue
        rows.append((concept, landing, allowed))
    if not rows:
        raise LayerMissing("framework", rel, "§2 的七個核心概念表抽不出任何一列")
    return tuple(rows)
