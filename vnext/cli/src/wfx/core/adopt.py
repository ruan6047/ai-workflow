"""採用清單：純本機**分類**與**穩定渲染**。

⛔ 不探測外部工具、⛔ 不起子行程、⛔ 不連網、⛔ 不寫入任何檔案——外部事實一律由
`wfx/gh/adopt.py` 先取好再傳進來，本模組只把它們分成五類並渲染成固定七節。

五類（唯一居所在此）：**已完成**＝目標存在且形狀合法｜**缺少**＝目標不存在｜**格式錯誤**＝存在
但形狀不合法｜**環境阻塞**＝外部工具給出客觀錯誤（附工具名、rc 與 stderr 首行）｜**無法確認**＝
本清單內的上游項未滿足。文件類一律只判「存在且非空」，⛔ 不判內容品質。

輸出⛔ 無時間戳、⛔ 無絕對路徑、⛔ 無隨機序：同一狀態重跑逐字相同。
rc ⛔ 不承載「就緒與否」——可機械消費的替代品是第 7 節的計數行。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import re
import shlex
import sys

from wfx.core import values
from wfx.core.context import (CONFIG_MALFORMED, CONFIG_MISSING, CONFIG_OK, CONFIG_REL,
                              ConfigResult)
from wfx.core.errors import WfxError
from wfx.core.rules import CORE_DIR, MODULES_DIR, ROLES_DIR, STAGES_DIR

DONE, MISSING, MALFORMED, BLOCKED, UNVERIFIED = '已完成', '缺少', '格式錯誤', '環境阻塞', '無法確認'
STATES = (DONE, MISSING, MALFORMED, BLOCKED, UNVERIFIED)

# 七節固定順序；第 6 節只印、第 7 節只算。⛔ 不加第八節、⛔ 不依狀態改順序。
SECTION_TITLES = ('執行環境', '框架套件', f'`{CONFIG_REL.split("/")[0]}/` 骨架', 'repository 身分',
                  'Project schema', '下一步', '摘要')

# 專案層至少要一份 `.wf/*.md`（brief 收全部 *.md）；`model-policy.md` 只是一份都沒有時的建議起點，⛔ 不是必備檔名。
POLICY_REL = '.wf/model-policy.md'
PROJECT_DOCS = '.wf/*.md'
HEADER = '# adopt 採用清單（唯讀：CLI ⛔ 不建立、⛔ 不修改、⛔ 不刪除任何檔案或 Project schema）'
LEGEND = '# 五類：' + '｜'.join(STATES)
NEXT_NOTE = ('CLI 只印，⛔ 不代為套用——下列骨架與指令一律由人或執行 AI 自行執行。'
             '已完成的項目⛔ 不列在這裡。')
NEXT_NONE = '（全部已完成，⛔ 無下一步）'
NO_COMMAND = '（⛔ 無可直接套用的指令：先解決上游那一項，或由人在平台上處理）'
WORKTREE_BLOCKED = ('先排除 git 對既有 `.git` 的錯誤（例如修好 gitfile 或移除它）；'
                    '本清單⛔ 不推論工作樹缺少、⛔ 不建議 git init。')
SUMMARY_NOTE = ('註：rc ⛔ 不表達就緒與否（清單產得出來就是 rc 0）；'
                '要機械判斷就緒與否請讀上面的計數。')
# 摘要固定印檢查範圍：入口與專案規範的「已完成」只是形狀（專案規範含未宣告），語意重核的承接者住 ADOPTION §5。
# 不得含半形「: 」——計數行以它解析。
ENTRY_SCOPE_NOTE = ('註：入口的「已完成」只代表命令片段符合；專案規範的「已完成」代表宣告格式符合，'
                    '或專案未宣告（選用）；CLI 都不核對語意。'
                    '框架升級後的語意重核與承接者見 `wfx/docs/ADOPTION.md` §5。')


class AdoptUnavailable(WfxError):
    """連清單都產不出來（`--project-root` 不存在、規則樹取不到）；rc=1，⛔ 不印半份清單。"""


@dataclass(frozen=True)
class Blocked:
    """外部工具給出的客觀錯誤。三欄都是事實，⛔ 不解讀成「沒有」或「不允許」。"""
    tool: str
    rc: int | None
    stderr: str

    def line(self) -> str:
        return (f'{self.tool}｜rc={"unknown" if self.rc is None else self.rc}'
                f'｜{self.stderr or "(stderr 空)"}')


@dataclass(frozen=True)
class Probe:
    """一次外部探測的結果。`ok` 帶逐字事實；否則 `blocked`（工具錯）或 `reason`（事實缺席）。"""
    ok: bool
    fact: str = ''
    blocked: Blocked | None = None
    reason: str = ''


@dataclass(frozen=True)
class Field:
    """Project 上一個欄位的逐字投影：欄名、型別字面、選項字面。"""
    name: str
    data_type: str
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class Expectation:
    """一個核心概念該長什麼樣；由 `wfx/gh/adopt.py` 依 `core/github.md` §2 機械產生。

    `builtin_names` 非空＝該概念落在**內建**欄位，且這些是平台允許的欄名寫法：
    恰一個才合法，兩個都在＝該概念有第二個居所（格式錯誤）。
    """
    concept: str
    builtin_names: tuple[str, ...]
    data_type: str


@dataclass(frozen=True)
class Facts:
    """`wfx/gh/adopt.py` 交給核心的全部外部事實。核心⛔ 不再探測任何東西。"""
    git: Probe
    gh: Probe
    login: Probe
    worktree: Probe
    repository: Probe
    project: Probe
    fields: tuple[Field, ...] = ()
    expectations: tuple[Expectation, ...] = ()
    worktree_root: Path | None = None
    worktree_root_probe: Probe | None = None


@dataclass(frozen=True)
class Item:
    """清單上的一項：名稱、五類之一、逐字細節，以及非已完成時可直接套用的下一步。"""
    name: str
    state: str
    detail: str = ''
    remedy: tuple[str, ...] = ()


@dataclass(frozen=True)
class Section:
    title: str
    items: tuple[Item, ...] = ()
    lines: tuple[str, ...] = ()


def _upstream(name: str) -> str:
    return f'上游未滿足：{name}'


def _tool_item(name: str, probe: Probe, remedy: tuple[str, ...] = (), *,
               blocked_remedy: tuple[str, ...] | None = None) -> Item:
    """`remedy` 給「事實缺席」那一支；`blocked_remedy` 給「外部工具客觀錯誤」那一支。

    兩支的下一步⛔ 不能共用：對一個**已經存在但壞掉**的目標建議「建立它」必然失敗。
    未指定時沿用 `remedy`（工具本身跑不起來的項目只會走 blocked 那一支）。
    """
    if probe.ok:
        return Item(name, DONE, probe.fact)
    if probe.blocked is not None:
        return Item(name, BLOCKED, probe.blocked.line(),
                    remedy if blocked_remedy is None else blocked_remedy)
    return Item(name, MISSING, probe.reason, remedy)


def _environment(facts: Facts) -> Section:
    running = '.'.join(str(part) for part in sys.version_info[:3])
    items = [
        Item('python 直譯器', DONE, f'python {running}｜本清單正由它產生'),
        _tool_item('git 可執行', facts.git, ('安裝 git 後重跑本清單。',)),
        _tool_item('gh 可執行', facts.gh, ('安裝 GitHub CLI（gh）後重跑本清單。',)),
    ]
    if not facts.gh.ok:
        items.append(Item('gh 已登入', UNVERIFIED, _upstream('gh 可執行')))
    else:
        items.append(_tool_item('gh 已登入', facts.login,
                                ('gh auth login   # CLI ⛔ 不代為登入、⛔ 不保存憑證',)))
    return Section(SECTION_TITLES[0], tuple(items))


def _framework(rules_root: Path, rules_source: str, version: str) -> Section:
    # 份數照實數：三個目錄＋`modules/` 遞迴＋根層，合計＝規則樹 *.md 總數；缺目錄照實 0 份，⛔ 不判缺漏。
    tallies = [(name, len(list((rules_root / name).glob('*.md'))))
               for name in (CORE_DIR, STAGES_DIR, ROLES_DIR)]
    tallies.append((MODULES_DIR, len(list((rules_root / MODULES_DIR).rglob('*.md')))))
    tallies.append(('根層', len(list(rules_root.glob('*.md')))))
    counts = '、'.join(f'{name} {count} 份' for name, count in tallies)
    installed = version != 'unknown'
    return Section(SECTION_TITLES[1], (
        Item('ai-workflow-vnext 已安裝', DONE if installed else MISSING,
             f'版本 {version}' if installed else
             'importlib.metadata 取不到版本｜以原始碼樹直跑就是這個結果',
             () if installed else
             ('pip install ai_workflow_vnext-<版本>-py3-none-any.whl',)),
        Item('規則樹隨套件可讀', DONE, f'來源 {rules_source}｜{counts}'),
    ))


def _present(path: Path) -> bool:
    """路徑上有東西（壞掉的 symlink 也算）——**存在與否**這一件事，⛔ 不判它是什麼型別。"""
    return path.exists() or path.is_symlink()


def _displace(rel: str) -> str:
    # 路徑來自實際檔名（可能含空白或 shell 特殊字元），插進指令前一律 shlex.quote。
    return f'mv {shlex.quote(rel)} {shlex.quote(rel + ".bak")}   # 或自行移除；CLI ⛔ 不代刪、⛔ 不代改名'


def _document_item(path: Path, rel: str, skeleton: tuple[str, ...]) -> Item:
    """文件類只判「存在且非空」，但**不存在**與**型別／編碼錯**要分開報。

    三種失敗各有自己的下一步：不存在＝照骨架建；路徑上不是一般檔案、或讀不出 UTF-8 文字＝
    先讓開再建（直接 `cat >` 會被目錄擋掉，覆蓋既有內容也不是 CLI 該做的事）。
    讀取只包住這一個檔案，⛔ 不吞掉清單上其他項目的診斷。例外訊息裡的絕對路徑換成相對寫法。
    """
    if not _present(path):
        return Item(rel, MISSING, f'{rel} 不存在', skeleton)
    if not path.is_file():
        return Item(rel, MALFORMED, f'{rel} 存在但不是一般檔案', (_displace(rel),) + skeleton)
    try:
        text = path.read_text(encoding='utf-8')
    except (UnicodeDecodeError, OSError) as exc:
        return Item(rel, MALFORMED, f'{rel} 讀不出 UTF-8 文字：{str(exc).replace(str(path), rel)}',
                    (_displace(rel),) + skeleton)
    if not text.strip():
        return Item(rel, MALFORMED, '檔案存在但為空（文件類只判存在且非空）', skeleton)
    return Item(rel, DONE, '存在且非空')


def _inspection_text(path: Path, rel: str, repo_root: Path) -> tuple[str | None, Item | None]:
    """讀明列本機目標；先驗越界，不展開文件內的外部來源。"""
    try:
        if not path.resolve().is_relative_to(repo_root.resolve()):
            return None, Item(rel, MALFORMED, '路徑或符號連結越出 repository')
        if not path.exists():
            return None, Item(rel, MISSING, '目標不存在')
        if not path.is_file():
            return None, Item(rel, MALFORMED, '目標不是一般檔案')
        text = path.read_text(encoding='utf-8')
    except UnicodeDecodeError:
        return None, Item(rel, MALFORMED, '目標不是 UTF-8 文字')
    except OSError as exc:
        return None, Item(rel, BLOCKED, f'讀取失敗：{type(exc).__name__}')
    except RuntimeError:
        return None, Item(rel, MALFORMED, '符號連結無法解析')
    if not text.strip():
        return None, Item(rel, MALFORMED, '目標存在但為空')
    return text, None


def _repo_relative(value: str) -> bool:
    return bool(value) and not (Path(value).is_absolute() or PureWindowsPath(value).drive
                               or '\\' in value or '..' in Path(value).parts
                               or re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', value))


def _norm_items(project_root: Path, repo_root: Path) -> list[Item]:
    items = []
    for path in sorted((project_root / '.wf').glob('*.md'), key=lambda p: p.name):
        rel = path.relative_to(repo_root).as_posix()
        text, error = _inspection_text(path, rel, repo_root)
        if error is not None:
            items.append(Item(f'專案規範來源 {rel}', error.state, error.detail))
            continue
        inside = False
        declarations = 0
        for number, line in enumerate(text.splitlines(), 1):
            if re.match(r'^#{1,2}\s', line):
                if inside and declarations == 0:
                    items.append(Item(f'專案規範 {rel}:L{number - 1}', MALFORMED, '宣告節為空'))
                inside = line == '## 專案規範'
                declarations = 0
                continue
            if not inside or not line.strip():
                continue
            declarations += 1
            name = f'專案規範 {rel}:L{number}'
            match = re.fullmatch(r'- ([^：]+)：(.+)', line)
            if not match or not all(part.strip() for part in match.groups()):
                items.append(Item(name, MALFORMED, '須為 - <repo 相對路徑>：<非空工作>'))
                continue
            target, work = match.groups()
            if not _repo_relative(target) or target != target.strip():
                items.append(Item(name, MALFORMED, '目標須為 repo 內的相對路徑'))
                continue
            _, error = _inspection_text(repo_root / target, target, repo_root)
            items.append(Item(name + f' → {target}', error.state if error else DONE,
                              f'工作＝{work}｜' + (error.detail if error else '目標可讀且非空；語意由內容角色核對')))
        if inside and declarations == 0:
            items.append(Item(f'專案規範 {rel}:L{len(text.splitlines())}', MALFORMED, '宣告節為空'))
    return items or [Item('專案規範宣告', DONE, '未宣告（選用）；不表示整體採用失敗')]


# `ADOPTION.md` 安裝段落用的變數寫法：形狀可辨，但新的 shell 沒設變數時會展開成 `/bin/wfx`。
VENV_ENTRY = '$WFX_VENV/bin/wfx'


def _entry_command(line: str, repo_root: Path, project_root: Path) -> tuple[str, str]:
    try:
        tokens = shlex.split(line)
    except ValueError:
        return MALFORMED, '命令引號形狀錯誤'
    if not tokens or not tokens[0].endswith('/wfx'):
        return UNVERIFIED, '未辨識範本的 wfx 路徑形式；由內容角色核對'
    if tokens[0] != VENV_ENTRY and not tokens[0].startswith(('/', '$HOME/', '~/')):
        return MALFORMED, '未明列 wfx 的絕對位置'
    required = ('--project-root', '--task', '--role', '--stage')
    if not any(token == 'brief' and index > 0
               and tokens[index - 1] not in (*required, '--rules-root')
               for index, token in enumerate(tokens)):
        return MALFORMED, '命令缺少 brief 動詞（參數值不算動詞）'
    args = {}
    for flag in required:
        if flag not in tokens or tokens.index(flag) + 1 == len(tokens):
            return MALFORMED, f'命令缺少 {flag} 或其值'
        args[flag] = tokens[tokens.index(flag) + 1]
        if args[flag].startswith('--'):
            return MALFORMED, f'命令缺少 {flag} 的值'
    root = args['--project-root']
    if root == '$(git rev-parse --show-toplevel)':
        target = repo_root
    elif not _repo_relative(root):
        return UNVERIFIED, 'project-root 非支援的靜態相對位置；由內容角色核對'
    else:
        target = repo_root / root
    if target.resolve() != project_root.resolve():
        return MALFORMED, 'project-root 與本次採用位置不同'
    if args['--role'] != 'PM' and '--full' not in tokens:
        return MALFORMED, '內容角色命令缺少 --full'
    if tokens[0] == VENV_ENTRY:
        return UNVERIFIED, '命令片段符合，但 $WFX_VENV 變數須由執行環境先設定，本清單無法確認'
    return DONE, '明確命令片段符合；PM 有界接手、完整派工與換對話語意須人工核對'


def _entry_item(path: Path, repo_root: Path, project_root: Path) -> Item:
    rel = path.relative_to(repo_root).as_posix()
    text, error = _inspection_text(path, rel, repo_root)
    if error:
        return Item(f'入口 {rel}', error.state, error.detail)
    included = ''
    first = text.splitlines()[0].strip()
    if first.startswith('@'):
        target = first[1:]
        if not _repo_relative(target):
            return Item(f'入口 {rel}', MALFORMED, '引入目標越界或非 repo 相對路徑')
        text, error = _inspection_text(repo_root / target, target, repo_root)
        if error:
            return Item(f'入口 {rel}', error.state, f'引入 {target}：{error.detail}')
        if text.splitlines()[0].strip().startswith('@'):
            return Item(f'入口 {rel}', UNVERIFIED, '引入目標仍為引入文件；不遞迴展開')
        included = f'引入 {target}｜'
    rows = []
    for number, raw in enumerate(text.splitlines(), 1):
        raw = raw.lstrip('> ').strip()
        if raw.startswith('#'):
            continue
        snippets = re.findall(r'`([^`]+)`', raw) if '`' in raw else [raw]
        for line in snippets:
            if 'wfx' in line and re.search(r'\bbrief\b', line):
                state, detail = _entry_command(line, repo_root, project_root)
                rows.append((state, f'L{number}：{detail}'))
    if not rows:
        return Item(f'入口 {rel}', UNVERIFIED, included + '無可辨機械命令；由內容角色核對')
    state = MALFORMED if any(s == MALFORMED for s, _ in rows) else (
        UNVERIFIED if any(s == UNVERIFIED for s, _ in rows) else DONE)
    return Item(f'入口 {rel}', state, included + '；'.join(detail for _, detail in rows))


def _entry_items(repo_root: Path, project_root: Path) -> list[Item]:
    return [_entry_item(repo_root / name, repo_root, project_root)
            for name in ('AGENTS.md', 'CLAUDE.md')]


def _adoption_documents(project_root: Path, facts: Facts) -> list[Item]:
    if facts.worktree_root is None:
        probe = facts.worktree_root_probe
        state = BLOCKED if probe and probe.blocked else UNVERIFIED
        detail = probe.blocked.line() if probe and probe.blocked else 'repository 根目錄未確認；不猜測 project-root 就是 repo 根'
        return [Item('專案規範與入口檢查', state, detail)]
    # 兩邊都換成實體路徑：任一邊經 symlink 進來時，相對路徑才算得出來。
    root, project_root = facts.worktree_root.resolve(), project_root.resolve()
    norms = (_norm_items(project_root, root) if (project_root / '.wf').is_dir() else
             [Item('專案規範宣告', UNVERIFIED, '上游 .wf/ 目錄未滿足')])
    return norms + _entry_items(root, project_root)


def _skeleton(project_root: Path, result: ConfigResult, project_ref: str | None,
              facts: Facts) -> Section:
    wf = project_root / CONFIG_REL.split('/')[0]
    config_skeleton = (
        f"mkdir -p {wf.name} && cat > {CONFIG_REL} <<'JSON'",
        '{',
        '  "remote": null,',
        '  "project": {"owner": "<owner>", "number": <Project 編號>}',
        '}',
        'JSON',
    )
    # `.wf` 有三種型別事實：目錄／路徑上有東西但不是目錄／不存在。中間那種**⛔ 不是「缺少」**
    # ——報成缺少會讓下一步給出必然失敗的 `mkdir -p`，使用者照著做也收斂不了。
    wf_is_dir = wf.is_dir()
    wf_displaced = _present(wf) and not wf_is_dir
    if wf_is_dir:
        items = [Item(f'{wf.name}/ 目錄', DONE, f'{wf.name}/ 存在')]
    elif wf_displaced:
        items = [Item(f'{wf.name}/ 目錄', MALFORMED, f'{wf.name} 存在但不是目錄',
                      (_displace(wf.name), f'mkdir -p {wf.name}'))]
    else:
        items = [Item(f'{wf.name}/ 目錄', MISSING, f'{wf.name}/ 不存在', (f'mkdir -p {wf.name}',))]

    # `.wf` 被占著時，底下兩個路徑連「存不存在」都問不出來（作業系統一律回不存在）：
    # 那是上游未滿足，⛔ 不是「缺少」。
    if wf_displaced:
        items.append(Item(CONFIG_REL, UNVERIFIED, _upstream(f'{wf.name}/ 目錄')))
    elif result.state == CONFIG_OK:
        items.append(Item(CONFIG_REL, DONE, '形狀合法｜只認 rules／remote／project／modules 四鍵'))
    elif result.state == CONFIG_MISSING:
        items.append(Item(CONFIG_REL, MISSING, result.reason, config_skeleton))
    else:
        items.append(Item(CONFIG_REL, MALFORMED, result.reason, config_skeleton))

    if result.state != CONFIG_OK:
        items.append(Item(f'{CONFIG_REL} 的 project', UNVERIFIED, _upstream(CONFIG_REL)))
    elif project_ref is None:
        items.append(Item(f'{CONFIG_REL} 的 project', MISSING,
                          'project 為 null：⛔ 不猜要用哪個 Project', config_skeleton))
    else:
        items.append(Item(f'{CONFIG_REL} 的 project', DONE, project_ref))

    # 專案層文件：判準與 brief 相同（`.wf/` 下的 *.md 至少一份），⛔ 不要求特定檔名。
    # 有的話逐檔判，因為 brief 會逐檔讀 UTF-8，壞掉一份 brief 就失敗。
    if wf_displaced:
        items.append(Item(PROJECT_DOCS, UNVERIFIED, _upstream(f'{wf.name}/ 目錄')))
    else:
        docs = sorted(wf.glob('*.md'), key=lambda path: path.name) if wf_is_dir else []
        if not docs:
            items.append(Item(PROJECT_DOCS, MISSING,
                              f'{wf.name}/ 下沒有任何 *.md（專案層至少要一份）',
                              _doc_skeleton(POLICY_REL)))
        for path in docs:
            rel = f'{wf.name}/{path.name}'
            items.append(_document_item(path, rel, _doc_skeleton(rel)))
    items.extend(_adoption_documents(project_root, facts))
    return Section(SECTION_TITLES[2], tuple(items))


def _doc_skeleton(rel: str) -> tuple[str, ...]:
    """專案層文件的骨架；一份都沒有時以 `model-policy.md` 為建議起點，壞掉的那份就寫回它自己。"""
    return (
        f"cat > {shlex.quote(rel)} <<'MD'",   # 檔名可能含空白：⛔ 不得未引用就插進指令
        '# 專案層政策',
        '',
        '具體模型名稱、額度與帳號狀態⛔ 不住這裡（core/boundaries.md §2／§3）。',
        'MD',
    )


def _repository(facts: Facts) -> Section:
    if not facts.git.ok:
        return Section(SECTION_TITLES[3], (
            Item('git 工作樹', UNVERIFIED, _upstream('git 可執行')),
            Item('github.com repository 身分', UNVERIFIED, _upstream('git 可執行')),
        ))
    items = [_tool_item('git 工作樹', facts.worktree, ('git init',),
                        blocked_remedy=(WORKTREE_BLOCKED,))]
    if not facts.worktree.ok:
        items.append(Item('github.com repository 身分', UNVERIFIED, _upstream('git 工作樹')))
    elif facts.repository.ok:
        items.append(Item('github.com repository 身分', DONE, facts.repository.fact))
    elif facts.repository.blocked is not None:
        items.append(Item('github.com repository 身分', BLOCKED, facts.repository.blocked.line()))
    else:
        items.append(Item('github.com repository 身分', MISSING, facts.repository.reason,
                          ('git remote add origin git@github.com:<owner>/<name>.git',
                           f'# 或在 {CONFIG_REL} 的 "remote" 指名要用哪一個既有 remote')))
    return Section(SECTION_TITLES[3], tuple(items))


def _options(rules_root: Path, expectation: Expectation) -> tuple[str, ...]:
    """該概念的 SingleSelect 值域；⛔ 無值域的概念回空 tuple。值只住 `core/values.md`。"""
    row = values.DOMAINS.get(expectation.concept)
    return () if row is None else values.domain(rules_root, row)


def _expected_field(expectation: Expectation) -> str:
    """欄名的預期寫法：內建欄位取平台自己的那個寫法，其餘就是概念名。"""
    return expectation.builtin_names[-1] if expectation.builtin_names else expectation.concept


def _expected_spec(expectation: Expectation, options: tuple[str, ...]) -> str:
    """框架已知的**預期規格**：欄型、SingleSelect 值域、唯一居所。

    這一串**⛔ 不依賴任何 Project 讀取結果**——「實際 schema 無法確認」與「預期規格未知」是
    兩件事，前者常常成立，後者從來不成立（三項都讀得出來）。上游未滿足時照樣印，
    採用者才能只靠清單完成首次設定。
    """
    parts = [f'型別 {expectation.data_type}']
    if options:
        parts.append(f'選項逐字＝{"／".join(options)}')
    if expectation.builtin_names:
        parts.append(f'唯一居所＝內建欄位（{"／".join(expectation.builtin_names)} 恰一個；'
                     '兩個都在＝該概念有第二個居所）')
    else:
        parts.append(f'欄名「{expectation.concept}」')
    return '、'.join(parts)


def _field_remedy(expectation: Expectation, name: str, options: tuple[str, ...],
                  project_ref: str | None) -> tuple[str, ...]:
    where = f'Project {project_ref}' if project_ref else 'Project'
    spec = f'欄位「{name}」型別 {expectation.data_type}'
    if options:
        spec += f'、選項逐字＝{"／".join(options)}'
    lines = [f'在 {where} 上讓 {spec}。']
    if expectation.builtin_names:
        lines.append(f'「{expectation.concept}」的唯一居所＝內建欄位'
                     f'（{"／".join(expectation.builtin_names)} 恰一個）；⛔ 不另建同義欄。')
    lines.append('CLI ⛔ 不代建、⛔ 不改 Project schema——由人在平台操作，或用 '
                 '`gh project field-create`（旗標形狀見 `gh project field-create --help`）。')
    return tuple(lines)


def _project_remedy(owner: str) -> tuple[str, ...]:
    """「Project 可讀：缺少」的下一步：先查實際編號，再由人改 config 或建 Project。CLI 全程⛔ 不代做。"""
    return (
        f'gh project list --owner {owner}   # 唯讀：列出目前 gh 身分讀得到的 Project 與編號',
        f'把 {CONFIG_REL} 的 "project" 改成實際的 {{"owner": "<owner>", "number": <Project 編號>}}'
        '；CLI ⛔ 不代改',
        '該 owner 下還沒有 Project：由人在平台上建立後重跑本清單；CLI ⛔ 不代建',
    )


def _schema(rules_root: Path, facts: Facts, project_ref: str | None,
            config_ready: bool, owner: str | None) -> Section:
    if not config_ready:
        reason = _upstream(f'{CONFIG_REL} 的 project')
    elif not facts.gh.ok:
        reason = _upstream('gh 可執行')
    elif not facts.login.ok:
        reason = _upstream('gh 已登入')
    else:
        reason = ''
    # Project 讀不到就整節停在這裡：頭一項照實分類（上游未滿足＝無法確認，GitHub 回報查無＝缺少，
    # gh 給出其他客觀錯誤＝環境阻塞），其餘核心概念一律「無法確認」——⛔ 不把「讀不到」冒充成「缺少欄位」。
    # 但**分類是無法確認、預期規格照印**：欄型、值域與唯一居所都來自規則樹，與 Project 讀不讀
    # 得到無關，少印它們等於把兩件事混成一件，採用者就無法只靠清單做完首次設定。
    if reason or not facts.project.ok:
        head = (Item('Project 可讀', UNVERIFIED, reason) if reason
                else _tool_item('Project 可讀', facts.project, _project_remedy(owner),
                                blocked_remedy=()))
        pending = []
        for expectation in facts.expectations:
            options = _options(rules_root, expectation)
            pending.append(Item(
                f'核心概念「{expectation.concept}」', UNVERIFIED,
                f'{_upstream("Project 可讀")}｜預期規格：{_expected_spec(expectation, options)}',
                _field_remedy(expectation, _expected_field(expectation), options, project_ref)))
        return Section(SECTION_TITLES[4], (head,) + tuple(pending))

    by_name = {field.name: field for field in facts.fields}
    items = [Item('Project 可讀', DONE, f'{facts.project.fact}｜欄位 {len(facts.fields)} 個')]
    for expectation in facts.expectations:
        options = _options(rules_root, expectation)
        name = expectation.concept
        if expectation.builtin_names:
            present = tuple(n for n in expectation.builtin_names if n in by_name)
            unique = f'「{expectation.concept}」欄唯一居所'
            if len(present) > 1:
                # 最後一個別名＝平台自己的內建欄名；其餘都是另建出來的第二個居所。
                builtin = expectation.builtin_names[-1]
                extra = '、'.join(name for name in present if name != builtin)
                items.append(Item(unique, MALFORMED,
                                  f'同時存在 {"、".join(present)}：該概念有第二個居所',
                                  (f'刪掉另建的「{extra}」欄，只留內建的「{builtin}」；'
                                   'CLI ⛔ 不代刪。',)))
                items.append(Item(f'核心概念「{expectation.concept}」', UNVERIFIED,
                                  _upstream(unique)))
                continue
            if not present:
                items.append(Item(unique, MISSING,
                                  f'⛔ 無 {"、".join(expectation.builtin_names)} 任一欄'))
                items.append(Item(f'核心概念「{expectation.concept}」', MISSING,
                                  f'⛔ 無欄位（收 {"、".join(expectation.builtin_names)}）'
                                  f'｜預期規格：{_expected_spec(expectation, options)}',
                                  _field_remedy(expectation, _expected_field(expectation),
                                                options, project_ref)))
                continue
            items.append(Item(unique, DONE, f'落在「{present[0]}」欄'))
            name = present[0]
        field = by_name.get(name)
        label = f'核心概念「{expectation.concept}」'
        if field is None:
            items.append(Item(label, MISSING, f'Project ⛔ 無「{name}」欄位',
                              _field_remedy(expectation, name, options, project_ref)))
        elif field.data_type != expectation.data_type:
            items.append(Item(label, MALFORMED,
                              f'{name} 的型別＝{field.data_type}，'
                              f'core/github.md §2 要求 {expectation.data_type}',
                              _field_remedy(expectation, name, options, project_ref)))
        elif options and tuple(field.options) != tuple(options):
            items.append(Item(label, MALFORMED,
                              f'{name} 的選項＝{"／".join(field.options) or "(空)"}，'
                              f'core/values.md 的值域＝{"／".join(options)}',
                              _field_remedy(expectation, name, options, project_ref)))
        else:
            items.append(Item(label, DONE, f'{name}｜{field.data_type}'
                              + (f'｜{"／".join(field.options)}' if field.options else '')))
    return Section(SECTION_TITLES[4], tuple(items))


def _next_steps(sections) -> Section:
    pending = [(section, item) for section in sections for item in section.items
               if item.state != DONE]
    if not pending:
        return Section(SECTION_TITLES[5], (), (NEXT_NOTE, '', NEXT_NONE))
    lines = [NEXT_NOTE, '']
    for section, item in pending:
        lines.append(f'- {section.title} / {item.name}：{item.state}')
        for line in (item.remedy or (NO_COMMAND,)):
            lines.append(f'    {line}'.rstrip())   # ⛔ 不留行尾空白：逐字 diff 會被它絆到
    return Section(SECTION_TITLES[5], (), tuple(lines))


def _summary(sections) -> Section:
    items = [item for section in sections for item in section.items]
    lines = [f'{state}: {sum(1 for item in items if item.state == state)}' for state in STATES]
    lines.append(f'總計: {len(items)}')
    lines.append(SUMMARY_NOTE)
    lines.append(ENTRY_SCOPE_NOTE)
    return Section(SECTION_TITLES[6], (), tuple(lines))


def build(project_root: Path, rules_root: Path, *, rules_source: str, version: str,
          config: ConfigResult, facts: Facts) -> tuple[Section, ...]:
    """七節固定順序；⛔ 不因狀態增刪節、⛔ 不重排。"""
    project = (config.config or {}).get('project') if config.state == CONFIG_OK else None
    project_ref = None if project is None else f'{project["owner"]}/projects/{project["number"]}'
    diagnosed = (
        _environment(facts),
        _framework(rules_root, rules_source, version),
        _skeleton(project_root, config, project_ref, facts),
        _repository(facts),
        _schema(rules_root, facts, project_ref, project_ref is not None,
                None if project is None else project['owner']),
    )
    return diagnosed + (_next_steps(diagnosed), _summary(diagnosed))


def render(sections) -> str:
    lines = [HEADER, LEGEND]
    for number, section in enumerate(sections, start=1):
        lines += ['', f'## {number} · {section.title}']
        for item in section.items:
            lines.append(f'- {item.name}：{item.state}'
                         + (f'（{item.detail}）' if item.detail else ''))
        lines += list(section.lines)
    return '\n'.join(lines)
