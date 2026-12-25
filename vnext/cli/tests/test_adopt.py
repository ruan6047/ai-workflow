"""P2 採用清單：五類分類、rc 契約、schema 比對、逐字穩定與零寫入。

隔離原則沿用 conftest：`git`／`gh` 一律走注入式 runner 替身、Project schema 走注入式 client，
**⛔ 不連網、⛔ 不執行真正的 `gh`**、⛔ 不 mutation 任何遠端資源。
被測的是分類與渲染，⛔ 不驗規則內容、⛔ 不做散文判讀。
"""
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from wfx.core import adopt
from wfx.gh import adopt as gh_adopt
from wfx.verbs.main import main

from .fakes import FIELD_NAMES, RecordedRunner, field_node

GIT_VERSION = 'git version 2.50.1 (Apple Git-155)'
GH_VERSION = 'gh version 2.92.0 (2026-04-28)'


class SchemaClient:
    """Project schema 的注入式替身：只回欄位節點，⛔ 無任何寫入方法。"""

    def __init__(self, names=FIELD_NAMES, overrides=()):
        self.nodes = [field_node(name) for name in names]
        for node in self.nodes:
            for name, key, value in overrides:
                if node['name'] == name:
                    node[key] = value

    def project(self, owner, number):
        return {'id': 'PVT_1', 'title': 'board', 'url': 'u', 'viewerCanUpdate': True}

    def project_field_names(self, project_id):
        return self.nodes


def runner(*, git=(0, GIT_VERSION + '\n', ''), gh=(0, GH_VERSION + '\n', ''),
           auth=(0, '', ''), worktree=(0, '.git\n', ''), default=None):
    """外部指令替身。順序有意義：`git --version` 必須排在 `git -C …` 之前。"""
    return RecordedRunner([
        (('git', '--version'), git),
        (('gh', '--version'), gh),
        (('gh', 'auth', 'status'), auth),
        (('git', '-C'), worktree),
    ], default=default)


def listing(project_root, rules_root, capsys, **kwargs):
    rc = main(['--project-root', str(project_root), 'facts', '--adopt',
               '--rules-root', str(rules_root)], env={}, **kwargs)
    return rc, capsys.readouterr().out


def states(text):
    """(項目名 → 類別)；只認第 1–5 節的清單項，⛔ 不把第 6 節的下一步算成第二份項目。"""
    out = {}
    for line in text.split(f'## 6 · {adopt.SECTION_TITLES[5]}', 1)[0].splitlines():
        if line.startswith('- ') and '：' in line:
            name, _, rest = line[2:].partition('：')
            out[name] = rest.partition('（')[0]
    return out


def tree(root):
    return sorted((str(p.relative_to(root)),
                   hashlib.sha256(p.read_bytes()).hexdigest())
                  for p in root.rglob('*') if p.is_file())


# ── rc 契約與互斥 ───────────────────────────────────────────────────────

def test_adopt_produces_the_listing_with_rc_zero_in_an_empty_directory(tmp_path, rules_root,
                                                                       capsys):
    """空的既存目錄：⛔ 不需 task／git 工作樹／`.wf/`／Project，清單照樣完整、rc=0。"""
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(worktree=(128, '', 'fatal: not a git repository')))
    result = states(out)
    assert rc == 0
    for number, title in enumerate(adopt.SECTION_TITLES, start=1):
        assert f'## {number} · {title}' in out
    # 專案側每一項都還沒成立；`已完成` 只會出現在執行環境與框架套件那兩節
    # （那兩節反映的是**跑清單的這台機器**，⛔ 不是採用專案的狀態）。
    for name in ('.wf/ 目錄', '.wf/config.json', '.wf/*.md', 'git 工作樹'):
        assert result[name] == adopt.MISSING, name
    for name in ('.wf/config.json 的 project', 'github.com repository 身分', 'Project 可讀'):
        assert result[name] == adopt.UNVERIFIED, name


def test_rc_one_when_even_the_listing_cannot_be_produced(tmp_path, rules_root, capsys):
    """`--project-root` 不是既存目錄＝連清單都產不出來；rc=1，⛔ 不印半份清單。"""
    rc = main(['--project-root', str(tmp_path / 'absent'), 'facts', '--adopt',
               '--rules-root', str(rules_root)], env={}, runner=runner())
    captured = capsys.readouterr()
    assert rc == 1
    assert 'AdoptUnavailable' in captured.err
    assert captured.out == ''


def test_adopt_is_mutually_exclusive_with_task_and_sha(tmp_path, rules_root):
    for extra in (['--task', '370'], ['--sha', 'deadbeef']):
        with pytest.raises(SystemExit) as exit_info:
            main(['--project-root', str(tmp_path), 'facts', '--adopt', *extra], env={})
        assert exit_info.value.code == 2


def test_neither_task_nor_adopt_is_a_usage_error(tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        main(['--project-root', str(tmp_path), 'facts'], env={})
    assert exit_info.value.code == 2


def test_the_verb_set_is_still_exactly_three():
    """`--adopt` 是 `facts` 的另一種輸出，⛔ 不是第四個動詞。"""
    from wfx.verbs.main import DISPATCH
    assert set(DISPATCH) == {'brief', 'facts', 'write'}


def test_framework_rule_counts_cover_the_whole_rule_tree(tmp_path, rules_root, capsys):
    """#566 F16：第 2 節的份數涵蓋 modules（遞迴）與根層，合計＝規則樹 *.md 遞迴總數。"""
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(worktree=(128, '', 'fatal: not a git repository')))
    assert rc == 0
    [line] = [l for l in out.splitlines() if '規則樹隨套件可讀' in l]
    tallies = dict((name, int(count)) for name, count in re.findall(r'([^｜、 ]+) (\d+) 份', line))
    assert list(tallies) == ['core', 'stages', 'roles', 'modules', '根層']
    assert tallies['modules'] == len(list((rules_root / 'modules').rglob('*.md'))) > 0
    assert sum(tallies.values()) == len(list(rules_root.rglob('*.md')))


# ── 五類都走得到 ───────────────────────────────────────────────────────

def test_all_five_classes_appear_in_one_listing(tmp_path, rules_root, capsys):
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/config.json').write_text('{"plugins": []}', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(auth=(1, '', 'You are not logged into any GitHub hosts.'),
                                    worktree=(128, '', 'fatal: not a git repository')))
    found = set(states(out).values())
    assert rc == 0
    assert found == set(adopt.STATES)


def test_blocked_items_carry_tool_rc_and_first_stderr_line(tmp_path, rules_root, capsys):
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(gh=(127, '', 'zsh: command not found: gh\n第二行⛔ 不進清單')))
    assert rc == 0
    assert '- gh 可執行：環境阻塞（gh｜rc=127｜zsh: command not found: gh）' in out
    assert '第二行⛔ 不進清單' not in out
    assert states(out)['gh 已登入'] == adopt.UNVERIFIED


def test_auth_status_stdout_never_reaches_the_listing(tmp_path, rules_root, capsys):
    """`gh auth status` 的 **stdout** 帶帳號名與 token scope，⛔ 不得進清單——登入與未登入都是。

    `probe_login` 是唯一會碰到這份 stdout 的地方，它刻意丟掉；沒有這條，把 blocked 的第三欄
    改成 `stdout or stderr`（看起來像「訊息更完整」）能讓其餘所有 adopt 測試照樣全綠。
    登入成功那一支同理：`ok` 的 fact 是固定字串，⛔ 不是 stdout。
    """
    secret = '✓ Logged in to github.com account <帳號> (keyring)\n- Token scopes: repo, project'
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(auth=(1, secret, 'You are not logged into any GitHub hosts.')))
    assert rc == 0
    assert ('- gh 已登入：環境阻塞（gh auth status｜rc=1｜'
            'You are not logged into any GitHub hosts.）') in out
    for leaked in ('Logged in to', '<帳號>', 'Token scopes', 'keyring'):
        assert leaked not in out, leaked

    rc, out = listing(tmp_path, rules_root, capsys, runner=runner(auth=(0, secret, '')))
    assert rc == 0
    assert '- gh 已登入：已完成（gh auth status rc=0）' in out
    for leaked in ('Logged in to', '<帳號>', 'Token scopes', 'keyring'):
        assert leaked not in out, leaked


def test_unexecutable_tool_reports_rc_unknown_not_a_made_up_code(tmp_path, rules_root, capsys):
    def explode(args, **kwargs):
        raise FileNotFoundError("[Errno 2] No such file or directory: 'git'")
    rc, out = listing(tmp_path, rules_root, capsys, runner=explode)
    assert rc == 0
    assert '- git 可執行：環境阻塞（git｜rc=unknown｜' in out
    assert states(out)['git 工作樹'] == adopt.UNVERIFIED


def test_broken_config_is_one_malformed_item_not_a_failed_listing(tmp_path, rules_root, capsys):
    """壞掉的 `config.json` 在清單上是一項「格式錯誤」，rc 仍 0；⛔ 不炸掉整份清單。"""
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/config.json').write_text('{ not json', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    assert rc == 0
    assert states(out)['.wf/config.json'] == adopt.MALFORMED
    assert states(out)['.wf/config.json 的 project'] == adopt.UNVERIFIED
    assert str(tmp_path) not in out            # 訊息裡的絕對路徑已換成相對寫法


def test_document_items_only_check_presence_and_non_emptiness(tmp_path, rules_root, capsys):
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/model-policy.md').write_text('   \n', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    assert states(out)['.wf/model-policy.md'] == adopt.MALFORMED
    (tmp_path / '.wf/model-policy.md').write_text('# 專案層政策\n', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    assert rc == 0
    assert states(out)['.wf/model-policy.md'] == adopt.DONE


# ── Project schema 比對 ────────────────────────────────────────────────

def configured(tmp_path, *, owner='o', number=9):
    (tmp_path / '.wf').mkdir(exist_ok=True)
    (tmp_path / '.wf/config.json').write_text(
        json.dumps({'project': {'owner': owner, 'number': number}}), encoding='utf-8')
    (tmp_path / '.wf/model-policy.md').write_text('# 專案層政策\n', encoding='utf-8')
    return tmp_path


def test_matching_schema_marks_every_core_concept_done(tmp_path, rules_root, capsys):
    rc, out = listing(configured(tmp_path), rules_root, capsys,
                      runner=runner(), client=SchemaClient())
    result = states(out)
    assert rc == 0
    assert result['Project 可讀'] == adopt.DONE
    assert result['「狀態」欄唯一居所'] == adopt.DONE
    for concept in ('狀態', '階段', 'owner', '風險', '緊急性', '期限', 'Resource'):
        assert result[f'核心概念「{concept}」'] == adopt.DONE, concept


def test_wrong_data_type_is_malformed_against_github_md_section_two(tmp_path, rules_root, capsys):
    client = SchemaClient(overrides=(('期限', 'dataType', 'TEXT'),))
    rc, out = listing(configured(tmp_path), rules_root, capsys, runner=runner(), client=client)
    assert rc == 0
    assert states(out)['核心概念「期限」'] == adopt.MALFORMED
    assert '期限 的型別＝TEXT' in out and 'core/github.md §2 要求 DATE' in out


def test_single_select_options_must_equal_values_md_verbatim(tmp_path, rules_root, capsys):
    client = SchemaClient(overrides=(('階段', 'options',
                                      [{'id': 'x', 'name': n} for n in ('需求', '規劃')]),))
    rc, out = listing(configured(tmp_path), rules_root, capsys, runner=runner(), client=client)
    assert rc == 0
    assert states(out)['核心概念「階段」'] == adopt.MALFORMED
    assert '需求／規劃／執行／審核／結案' in out


def test_missing_field_is_missing_and_the_remedy_never_creates_it(tmp_path, rules_root, capsys):
    client = SchemaClient(names=tuple(n for n in FIELD_NAMES if n != 'Resource'))
    rc, out = listing(configured(tmp_path), rules_root, capsys, runner=runner(), client=client)
    assert rc == 0
    assert states(out)['核心概念「Resource」'] == adopt.MISSING
    assert 'CLI ⛔ 不代建、⛔ 不改 Project schema' in out


def test_builtin_status_plus_custom_status_is_a_second_home(tmp_path, rules_root, capsys):
    """同時存在內建 `Status` 與自訂 `狀態` ⇒ 狀態有第二個居所＝格式錯誤。"""
    client = SchemaClient(names=FIELD_NAMES + ('狀態',))
    rc, out = listing(configured(tmp_path), rules_root, capsys, runner=runner(), client=client)
    result = states(out)
    assert rc == 0
    assert result['「狀態」欄唯一居所'] == adopt.MALFORMED
    assert result['核心概念「狀態」'] == adopt.UNVERIFIED
    assert '刪掉另建的「狀態」欄，只留內建的「Status」' in out


def test_schema_read_failure_is_blocked_with_the_gh_return_code(tmp_path, rules_root, capsys):
    rc, out = listing(configured(tmp_path), rules_root, capsys,
                      runner=runner(default=(1, '{}', 'gh: HTTP 500\n忽略第二行')))
    assert rc == 0
    assert '- Project 可讀：環境阻塞（gh｜rc=1｜gh: HTTP 500）' in out
    assert states(out)['核心概念「階段」'] == adopt.UNVERIFIED


def test_schema_is_not_probed_when_upstream_is_unmet(tmp_path, rules_root, capsys):
    """未登入時⛔ 不去讀 schema——那會把「無法確認」冒充成「環境阻塞」。"""
    calls = runner(auth=(1, '', 'not logged in'), default=(0, '{}', ''))
    rc, out = listing(configured(tmp_path), rules_root, capsys, runner=calls)
    assert rc == 0
    assert states(out)['Project 可讀'] == adopt.UNVERIFIED
    assert not any(call[:2] == ('gh', 'api') for call in calls.calls)


def test_expectations_come_from_the_rules_tree_not_from_code(rules_root):
    """七個概念與其欄位型別都是從 `core/github.md` §2 機械抽出的。"""
    found = gh_adopt.expectations(rules_root)
    assert [e.concept for e in found] == ['狀態', '階段', 'owner', '風險', '緊急性',
                                          '期限', 'Resource']
    assert [e.data_type for e in found] == ['SINGLE_SELECT', 'SINGLE_SELECT', 'TEXT',
                                            'SINGLE_SELECT', 'SINGLE_SELECT', 'DATE', 'TEXT']
    assert found[0].builtin_names == ('狀態', 'Status') and found[1].builtin_names == ()


# ── 穩定輸出與零寫入 ───────────────────────────────────────────────────

def test_same_state_twice_is_byte_identical_and_has_no_absolute_path(tmp_path, rules_root,
                                                                     capsys):
    root = configured(tmp_path)
    first = listing(root, rules_root, capsys, runner=runner(), client=SchemaClient())[1]
    second = listing(root, rules_root, capsys, runner=runner(), client=SchemaClient())[1]
    assert first == second
    for absolute in (str(root), str(rules_root)):
        assert absolute not in first
    assert re.search(r'\d{4}-\d{2}-\d{2}T\d{2}:', first) is None       # ⛔ 無時間戳


def test_the_listing_writes_nothing_at_all(tmp_path, rules_root, capsys):
    root = configured(tmp_path)
    before = tree(root)
    for _ in range(2):
        listing(root, rules_root, capsys, runner=runner(), client=SchemaClient())
    assert tree(root) == before


def test_summary_counts_every_item_exactly_once(tmp_path, rules_root, capsys):
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    summary = out.split(f'## 7 · {adopt.SECTION_TITLES[6]}', 1)[1]
    counted = {line.split(': ')[0]: int(line.split(': ')[1])
               for line in summary.splitlines() if ': ' in line}
    assert rc == 0
    assert sum(counted[state] for state in adopt.STATES) == counted['總計'] == len(states(out))


def test_summary_states_entry_and_norm_check_scope_without_breaking_counts(tmp_path, rules_root,
                                                                         capsys):
    """摘要固定印入口／專案規範的檢查範圍並指向 ADOPTION §5；不改計數行、不用半形「: 」。"""
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    summary = out.split(f'## 7 · {adopt.SECTION_TITLES[6]}', 1)[1].splitlines()
    assert rc == 0
    assert summary[-1] == adopt.ENTRY_SCOPE_NOTE and summary[-2] == adopt.SUMMARY_NOTE
    assert ': ' not in adopt.ENTRY_SCOPE_NOTE
    assert 'CLI 都不核對語意' in adopt.ENTRY_SCOPE_NOTE and 'ADOPTION.md` §5' in adopt.ENTRY_SCOPE_NOTE
    assert [line.split(': ')[0] for line in summary if ': ' in line] == [*adopt.STATES, '總計']


def test_next_steps_only_lists_the_unfinished_and_says_the_cli_applies_nothing(tmp_path,
                                                                              rules_root, capsys):
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    steps = out.split(f'## 6 · {adopt.SECTION_TITLES[5]}', 1)[1].split('## 7 · ', 1)[0]
    assert 'CLI 只印，⛔ 不代為套用' in steps
    assert 'python 直譯器' not in steps          # 已完成的⛔ 不列
    assert '.wf/config.json' in steps
    assert not any(line != line.rstrip() for line in steps.splitlines())


# ── 既有三動詞的 fail-loud 相容 ────────────────────────────────────────

def test_broken_config_still_fails_loud_for_the_three_ordinary_verbs(tmp_path, rules_root,
                                                                     capsys):
    """`load_config()` 下放到動詞的 `run()` 之後，rc 與訊息逐字不變。"""
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/config.json').write_text('{ not json', encoding='utf-8')
    calls = (['facts', '--task', '1'],
             ['brief', '--task', '1', '--role', '執行者', '--stage', '執行'],
             ['write', '--task', '1', '--field', 'owner=x'])
    for argv in calls:
        assert main(['--project-root', str(tmp_path), *argv], env={}) == 1
        assert 'ConfigError' in capsys.readouterr().err


# ── 審核退回的四個阻擋（#382）：每條在 def8f1f 上都會紅 ──────────────────

def next_steps(text):
    return text.split(f'## 6 · {adopt.SECTION_TITLES[5]}', 1)[1].split('## 7 · ', 1)[0]


def remedies(text, item_name):
    """第 6 節裡某一項底下的下一步逐字行；沒被列出就回 None（已完成的⛔ 不列）。"""
    out = None
    for line in next_steps(text).splitlines():
        if line.startswith('- '):
            if out is not None:
                return out
            if line[2:].partition('：')[0].endswith(f'/ {item_name}'):
                out = []
        elif out is not None and line.startswith('    '):
            out.append(line[4:])
    return out


def test_expected_field_spec_is_printed_even_when_the_project_is_unreadable(tmp_path, rules_root,
                                                                            capsys):
    """上游未滿足時，**實際 schema 無法確認**⛔ 不等於**預期規格未知**。

    空專案（⛔ 無 `.wf/`、⛔ 無 Project）照樣要印出七個概念的預期欄型、SingleSelect 值域與
    `Status` 唯一居所——採用者只靠這份清單就要能完成首次設定。
    """
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(worktree=(128, '', 'fatal: not a git repository')))
    assert rc == 0
    assert states(out)['核心概念「狀態」'] == adopt.UNVERIFIED     # 分類仍是無法確認
    for concept, data_type in (('狀態', 'SINGLE_SELECT'), ('階段', 'SINGLE_SELECT'),
                               ('owner', 'TEXT'), ('風險', 'SINGLE_SELECT'),
                               ('緊急性', 'SINGLE_SELECT'), ('期限', 'DATE'),
                               ('Resource', 'TEXT')):
        row = next(line for line in out.splitlines()
                   if line.startswith(f'- 核心概念「{concept}」：'))
        assert f'型別 {data_type}' in row, concept
    # SingleSelect 值域逐字（值只住 values.md，這裡比對的是它被印出來）
    assert '選項逐字＝待辦／進行中／待確認／阻塞／完成／停止' in out
    assert '選項逐字＝需求／規劃／執行／審核／結案' in out
    # `Status` 唯一居所：第 5 節說明、第 6 節下一步都要有
    assert '唯一居所＝內建欄位（狀態／Status 恰一個；兩個都在＝該概念有第二個居所）' in out
    status_steps = remedies(out, '核心概念「狀態」')
    assert status_steps is not None
    assert any('欄位「Status」型別 SINGLE_SELECT' in line for line in status_steps)
    assert any('唯一居所＝內建欄位（狀態／Status 恰一個）' in line for line in status_steps)
    assert adopt.NO_COMMAND not in status_steps


def test_non_utf8_policy_is_one_malformed_item_not_a_crash(tmp_path, rules_root, capsys):
    """`.wf/model-policy.md` 含無效 UTF-8（最小重現＝單一 byte 0xff）：rc 仍 0、七節俱全。

    ⛔ 不得 traceback、⛔ 不得因為這一個檔案吞掉其餘診斷。
    """
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/model-policy.md').write_bytes(b'\xff')
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(worktree=(128, '', 'fatal: not a git repository')))
    assert rc == 0
    for number, title in enumerate(adopt.SECTION_TITLES, start=1):
        assert f'## {number} · {title}' in out
    assert states(out)['.wf/model-policy.md'] == adopt.MALFORMED
    assert '讀不出 UTF-8 文字' in out
    # 其餘診斷照樣產出（沒有被這一項的例外吃掉）
    result = states(out)
    assert result['.wf/ 目錄'] == adopt.DONE and result['git 工作樹'] == adopt.MISSING
    assert str(tmp_path) not in out
    steps = remedies(out, '.wf/model-policy.md')
    assert steps is not None and steps[0].startswith('mv .wf/model-policy.md')


def test_wf_occupied_by_a_regular_file_is_malformed_and_converges(tmp_path, rules_root, capsys):
    """`.wf` 存在但是一般檔案＝格式錯誤；⛔ 不得報「缺少」、⛔ 不得只建議必然失敗的 mkdir。"""
    (tmp_path / '.wf').write_text('not a directory', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(worktree=(128, '', 'fatal: not a git repository')))
    result = states(out)
    assert rc == 0
    assert result['.wf/ 目錄'] == adopt.MALFORMED
    assert '.wf 存在但不是目錄' in out
    steps = remedies(out, '.wf/ 目錄')
    assert steps == ['mv .wf .wf.bak   # 或自行移除；CLI ⛔ 不代刪、⛔ 不代改名', 'mkdir -p .wf']
    # 相鄰的 config／policy：`.wf` 被占著時它們的「不存在」是上游造成的，⛔ 不是「缺少」
    for name in ('.wf/config.json', '.wf/*.md'):
        assert result[name] == adopt.UNVERIFIED, name


def test_adjacent_paths_distinguish_absent_from_wrong_type(tmp_path, rules_root, capsys):
    """`.wf` 是目錄、但 config／policy 路徑上是**目錄**：兩者都要是格式錯誤而非缺少。"""
    (tmp_path / '.wf/config.json').mkdir(parents=True)
    (tmp_path / '.wf/model-policy.md').mkdir()
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(worktree=(128, '', 'fatal: not a git repository')))
    result = states(out)
    assert rc == 0
    assert result['.wf/config.json'] == adopt.MALFORMED
    assert result['.wf/model-policy.md'] == adopt.MALFORMED
    assert '.wf/model-policy.md 存在但不是一般檔案' in out
    assert str(tmp_path) not in out


def test_a_broken_dot_git_is_blocked_not_a_missing_worktree(tmp_path, rules_root, capsys):
    """`.git` 在、`git rev-parse` rc=128＝外部工具的客觀錯誤。

    ⛔ 不得推論成「工作樹缺少」、⛔ 不得建議 `git init`（`.git` 已經在那裡，必然失敗），
    且 stderr 首行帶的絕對路徑⛔ 不得洩漏進清單。
    """
    (tmp_path / '.git').write_text('invalid git file', encoding='utf-8')
    stderr = f'fatal: invalid gitfile format: {tmp_path}/.git'
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner(worktree=(128, '', stderr)))
    assert rc == 0
    assert states(out)['git 工作樹'] == adopt.BLOCKED
    assert ('- git 工作樹：環境阻塞（git rev-parse --git-dir｜rc=128｜'
            'fatal: invalid gitfile format: '
            f'{gh_adopt.PROJECT_ROOT_MASK}/.git）') in out
    assert str(tmp_path) not in out
    assert str(tmp_path.resolve()) not in out
    steps = remedies(out, 'git 工作樹')
    assert steps == [adopt.WORKTREE_BLOCKED]
    # `git init` ⛔ 不得以「可直接套用的指令」出現（阻塞說明裡那句否定不算）
    assert 'git init' not in [line.strip() for line in next_steps(out).splitlines()]
    assert states(out)['github.com repository 身分'] == adopt.UNVERIFIED


def test_an_absent_dot_git_is_still_a_missing_worktree(tmp_path, rules_root, capsys):
    """負控：`.git` ⛔ 不在時仍是「缺少」，下一步仍是 `git init`——修正⛔ 不把兩者都推成阻塞。"""
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(worktree=(128, '', 'fatal: not a git repository')))
    assert rc == 0
    assert states(out)['git 工作樹'] == adopt.MISSING
    assert remedies(out, 'git 工作樹') == ['git init']


# ── #447：rules 鍵、專案層 *.md、modules 形狀、Project 查無 ─────────────────

def test_config_skeleton_no_longer_prints_the_rules_key(tmp_path, rules_root, capsys):
    """`rules` 鍵已無作用：骨架⛔ 不再印它；填了非 null 的值＝格式錯誤，訊息指向 --rules-root。"""
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    steps = remedies(out, '.wf/config.json')
    assert rc == 0 and steps is not None
    assert '  "remote": null,' in steps
    assert not any('"rules"' in line for line in steps)
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/config.json').write_text('{"rules": {"path": "x"}}', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    assert rc == 0
    assert states(out)['.wf/config.json'] == adopt.MALFORMED
    assert '--rules-root' in out


def test_any_project_markdown_satisfies_the_project_layer(tmp_path, rules_root, capsys):
    """和 brief 同一判準：`.wf/` 下有任一份 *.md 就⛔ 不再要求 model-policy.md 這個檔名。"""
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/other.md').write_text('# 專案層\n', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys,
                      runner=runner(worktree=(128, '', 'fatal: not a git repository')))
    section = out.split('## 3 · ', 1)[1].split('## 4 · ', 1)[0]
    result = states(out)
    assert rc == 0
    assert result['.wf/other.md'] == adopt.DONE
    assert '.wf/*.md' not in result
    assert 'model-policy' not in out
    assert [line for line in section.splitlines() if line.startswith('- .wf/')
            and adopt.MISSING in line] == ['- .wf/config.json：缺少（.wf/config.json 不存在）']


def test_each_project_markdown_is_checked_like_brief_reads_it(tmp_path, rules_root, capsys):
    """逐檔判：brief 會逐檔讀 UTF-8，壞掉的那一份要單獨報，下一步寫回它自己。"""
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/a.md').write_text('# 專案層\n', encoding='utf-8')
    (tmp_path / '.wf/b.md').write_text('  \n', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    result = states(out)
    assert rc == 0
    assert (result['.wf/a.md'], result['.wf/b.md']) == (adopt.DONE, adopt.MALFORMED)
    assert remedies(out, '.wf/b.md')[0] == "cat > .wf/b.md <<'MD'"


def test_no_project_markdown_at_all_is_missing_with_the_policy_skeleton(tmp_path, rules_root,
                                                                        capsys):
    (tmp_path / '.wf').mkdir()
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    assert rc == 0
    assert states(out)['.wf/*.md'] == adopt.MISSING
    assert '.wf/ 下沒有任何 *.md（專案層至少要一份）' in out
    assert remedies(out, '.wf/*.md')[0] == "cat > .wf/model-policy.md <<'MD'"


def test_remedies_for_a_project_markdown_with_spaces_write_back_to_that_file(tmp_path, rules_root,
                                                                           capsys):
    """檔名含空白時，第 6 節的下一步要原樣交給真的 shell 跑，且寫回的是**那一份**檔案。

    空檔＝`cat >` 骨架；讀不出 UTF-8＝先 `mv` 讓開再 `cat >`。未引用時 shell 會把檔名拆成兩段，
    導向 `.wf/team` 之類的錯檔案，原檔則沒修好。跑完重列，兩份都要變成已完成。
    """
    wf = tmp_path / '.wf'
    wf.mkdir()
    (wf / 'team policy.md').write_text('', encoding='utf-8')
    (wf / 'bad notes.md').write_bytes(b'\xff')
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    assert rc == 0
    empty_steps = remedies(out, '.wf/team policy.md')
    broken_steps = remedies(out, '.wf/bad notes.md')
    assert empty_steps[0] == "cat > '.wf/team policy.md' <<'MD'"
    assert broken_steps[0].startswith("mv '.wf/bad notes.md' '.wf/bad notes.md.bak'")
    for steps in (empty_steps, broken_steps):
        subprocess.run(['sh', '-c', '\n'.join(steps) + '\n'], cwd=tmp_path, check=True)
    assert sorted(path.name for path in wf.iterdir()) == [
        'bad notes.md', 'bad notes.md.bak', 'team policy.md']
    assert (wf / 'bad notes.md.bak').read_bytes() == b'\xff'
    for name in ('team policy.md', 'bad notes.md'):
        assert (wf / name).read_text(encoding='utf-8').startswith('# 專案層政策\n')
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    result = states(out)
    assert rc == 0
    assert (result['.wf/team policy.md'], result['.wf/bad notes.md']) == (adopt.DONE, adopt.DONE)


def test_malformed_modules_stays_one_malformed_item_with_rc_zero(tmp_path, rules_root, capsys):
    """Q6：`modules` 形狀錯在採用清單上是一項「格式錯誤」、rc 0（三動詞照舊 ConfigError rc 1）。"""
    configured(tmp_path)
    (tmp_path / '.wf/config.json').write_text('{"modules": []}', encoding='utf-8')
    rc, out = listing(tmp_path, rules_root, capsys, runner=runner())
    assert rc == 0
    assert states(out)['.wf/config.json'] == adopt.MALFORMED
    assert 'modules 須為 null 或非空' in out


# gh 2.92.0 的實測回應（唯讀 `gh api graphql`）：編號不存在＝NOT_FOUND、gh rc 1；owner 不存在＝rc 0、
# `repositoryOwner=null`、無 errors。
NUMBER_NOT_FOUND = (1, json.dumps({
    'data': {'repositoryOwner': {'projectV2': None}},
    'errors': [{'type': 'NOT_FOUND', 'path': ['repositoryOwner', 'projectV2'],
                'message': 'Could not resolve to a ProjectV2 with the number 999999.'}]}),
    'gh: Could not resolve to a ProjectV2 with the number 999999.\n')
OWNER_NOT_FOUND = (0, json.dumps({'data': {'repositoryOwner': None}}), '')


@pytest.mark.parametrize('owner, number, response, detail', (
    ('o', 999999, NUMBER_NOT_FOUND,
     '查無 o/projects/999999｜GitHub 回報不存在，或目前 gh 身分無權讀取｜gh rc=1｜'
     'gh: Could not resolve to a ProjectV2 with the number 999999.'),
    ('zz-no-such-owner', 1, OWNER_NOT_FOUND,
     "查無 zz-no-such-owner/projects/1｜GitHub 回報不存在，或目前 gh 身分無權讀取｜gh rc=0｜"
     "查無 owner 'zz-no-such-owner'：GraphQL repositoryOwner=null"),
))
def test_a_project_github_cannot_find_is_missing_not_an_upstream_block(
        tmp_path, rules_root, capsys, owner, number, response, detail):
    """真 `GhClient`＋錄製回應：兩條分支都是「缺少」，第 6 節給可照做的步驟，⛔ 不叫人先解決上游。"""
    rc, out = listing(configured(tmp_path, owner=owner, number=number), rules_root, capsys,
                      runner=runner(default=response))
    assert rc == 0
    assert f'- Project 可讀：缺少（{detail}）' in out
    steps = remedies(out, 'Project 可讀')
    assert steps[0] == (f'gh project list --owner {owner}   '
                        '# 唯讀：列出目前 gh 身分讀得到的 Project 與編號')
    assert len(steps) == 3 and adopt.NO_COMMAND not in steps
    assert '先解決上游' not in '\n'.join(steps)
    assert states(out)['核心概念「階段」'] == adopt.UNVERIFIED


def test_project_classification_from_the_client():
    """owner 不存在＝NotFound；owner 在、projectV2 為 null 又無 errors＝仍是 GhError（⛔ 不冒充不存在）。"""
    from wfx.gh.client import GhClient, GhError, NotFound

    def client(response):
        return GhClient('', runner=RecordedRunner([], default=response))
    with pytest.raises(NotFound, match="查無 owner 'zz'"):
        client(OWNER_NOT_FOUND).project('zz', 1)
    with pytest.raises(NotFound):
        client(NUMBER_NOT_FOUND).project('o', 999999)
    with pytest.raises(GhError) as unknown:
        client((0, json.dumps({'data': {'repositoryOwner': {'projectV2': None}}}), '')).project('o', 1)
    assert type(unknown.value) is GhError
    assert '無法確定不存在' in str(unknown.value)

# #459：在既有骨架節追加機械診斷，規範路徑一律以 repository 根解析。
def test_norm_declaration_uses_repo_root_with_nested_project(tmp_path):
    root = tmp_path / 'repo'
    project = root / 'vnext'
    (project / '.wf').mkdir(parents=True)
    (root / 'docs').mkdir()
    (root / 'docs/policy.md').write_text('# 規範\n內容', encoding='utf-8')
    (project / '.wf/norms.md').write_text('## 專案規範\n- docs/policy.md：修改文件\n', encoding='utf-8')
    items = adopt._norm_items(project, root)
    assert len(items) == 1 and items[0].state == adopt.DONE
    assert 'docs/policy.md' in items[0].name
    assert 'L2' in items[0].name
    assert str(tmp_path) not in str(items)


@pytest.mark.parametrize('row', ['bad row', '- docs/a.md：', '- ：工作', '- /etc/hosts：工作',
                                 '- ../elsewhere.md：工作', '- C:\\private.md：工作'])
def test_invalid_norm_declarations_are_not_ignored(tmp_path, row):
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/norm.md').write_text('## 專案規範\n' + row + '\n', encoding='utf-8')
    items = adopt._norm_items(tmp_path, tmp_path)
    assert len(items) == 1 and items[0].state == adopt.MALFORMED


@pytest.mark.parametrize('shape,state', [('missing', adopt.MISSING), ('empty', adopt.MALFORMED),
                                       ('directory', adopt.MALFORMED), ('bad-utf8', adopt.MALFORMED),
                                       ('external-link', adopt.MALFORMED), ('inside-link', adopt.DONE),
                                       ('dangling-link', adopt.MISSING)])
def test_norm_target_failure_classes(tmp_path, shape, state):
    root = tmp_path / 'repo'
    (root / '.wf').mkdir(parents=True)
    target = root / 'target.md'
    (root / '.wf/norm.md').write_text('## 專案規範\n- target.md：工程\n', encoding='utf-8')
    if shape == 'empty': target.write_text(' \n')
    elif shape == 'directory': target.mkdir()
    elif shape == 'bad-utf8': target.write_bytes(b'\xff')
    elif shape == 'external-link':
        outside = tmp_path / 'outside.md'; outside.write_text('private'); target.symlink_to(outside)
    elif shape == 'inside-link':
        inside = root / 'inside.md'; inside.write_text('valid'); target.symlink_to(inside)
    elif shape == 'dangling-link': target.symlink_to(root / 'missing.md')
    items = adopt._norm_items(root, root)
    assert len(items) == 1 and items[0].state == state
    assert str(tmp_path) not in str(items)


def test_unreadable_norm_target_is_environment_blocked(tmp_path, monkeypatch):
    (tmp_path / '.wf').mkdir()
    target = tmp_path / 'target.md'
    target.write_text('readable')
    (tmp_path / '.wf/norm.md').write_text('## 專案規範\n- target.md：工作\n')
    read = Path.read_text
    def denied(path, *args, **kwargs):
        if path == target: raise PermissionError('denied')
        return read(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', denied)
    assert adopt._norm_items(tmp_path, tmp_path)[0].state == adopt.BLOCKED


def test_absent_norm_declaration_is_explicit_optional(tmp_path):
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/policy.md').write_text('# 補充\n不是宣告\n')
    items = adopt._norm_items(tmp_path, tmp_path)
    assert len(items) == 1 and items[0].state == adopt.DONE
    assert '未宣告' in items[0].detail


def test_norm_multiple_files_and_sections_preserve_source_positions(tmp_path):
    (tmp_path / '.wf').mkdir()
    (tmp_path / 'a.md').write_text('A')
    (tmp_path / 'b.md').write_text('B')
    (tmp_path / '.wf/a.md').write_text('## 專案規範\n- a.md：甲\n## 其他\n不是宣告\n## 專案規範\n- b.md：乙\n')
    (tmp_path / '.wf/b.md').write_text('## 專案規範\n- b.md：丙\n')
    items = adopt._norm_items(tmp_path, tmp_path)
    assert len(items) == 3 and all(i.state == adopt.DONE for i in items)
    assert ['L2' in items[0].name, 'L6' in items[1].name, 'L2' in items[2].name] == [True]*3


ENTRY = '"$HOME/.venvs/wfx/bin/wfx" --project-root . brief --task <issue> --role <受派角色> --stage <當前階段>'
@pytest.mark.parametrize('text,state', [(ENTRY + ' --full', adopt.DONE),
                                      (ENTRY, adopt.MALFORMED),
                                      (ENTRY + '\n# --full', adopt.MALFORMED),
                                      (ENTRY.replace(' brief', '').replace('<issue>', 'brief')+' --full', adopt.MALFORMED),
                                      (ENTRY.replace('--project-root .', '--project-root other')+' --full', adopt.MALFORMED),
                                      ('wfx可以自行決定怎麼brief', adopt.UNVERIFIED)])
def test_entry_checks_command_not_unrelated_full_string(tmp_path, text, state):
    (tmp_path / 'AGENTS.md').write_text(text)
    items = adopt._entry_items(tmp_path, tmp_path)
    assert items[0].state == state


def test_entry_literal_include_and_pm_only_command(tmp_path):
    (tmp_path / 'CLAUDE.md').write_text('@AGENTS.md\n')
    (tmp_path / 'AGENTS.md').write_text(ENTRY.replace('<受派角色>', 'PM'))
    items = adopt._entry_items(tmp_path, tmp_path)
    assert all(i.state == adopt.DONE for i in items)
    assert '引入' in items[-1].detail


@pytest.mark.parametrize('target,state', [('missing.md', adopt.MISSING),
                                         ('../outside.md', adopt.MALFORMED),
                                         ('CLAUDE.md', adopt.UNVERIFIED)])
def test_entry_include_does_not_expand_missing_escaping_or_nested_targets(tmp_path, target, state):
    (tmp_path / 'AGENTS.md').write_text('@' + target + '\n')
    (tmp_path / 'CLAUDE.md').write_text('@AGENTS.md\n')
    assert adopt._entry_items(tmp_path, tmp_path)[0].state == state


def test_adapter_reads_root_as_a_fact_without_executing_entry(tmp_path):
    calls=[]
    def capture(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, str(tmp_path) + '\n', '')
    probe, root = gh_adopt.probe_worktree_root(tmp_path/'vnext', runner=capture)
    assert probe.ok and root == tmp_path
    assert calls == [('git', '-C', str(tmp_path/'vnext'), 'rev-parse', '--show-toplevel')]

@pytest.mark.parametrize('root_failed', [False, True])
def test_nested_adoption_listing_wires_root_classification_and_stays_read_only(
        tmp_path, rules_root, capsys, root_failed):
    repo = tmp_path / 'repo'
    project = repo / 'vnext'
    project.mkdir(parents=True)
    configured(project)
    (project / '.wf/norm.md').write_text('## 專案規範\n- vnext/.wf/model-policy.md：工程\n')
    (repo / 'AGENTS.md').write_text(ENTRY.replace('--project-root .', '--project-root vnext')+' --full')
    (repo / 'CLAUDE.md').write_text('@AGENTS.md\n')
    before = tree(repo)
    fallback = runner()
    def capture(args, **kwargs):
        if tuple(args)[-2:] == ('rev-parse', '--show-toplevel'):
            return subprocess.CompletedProcess(args, 128 if root_failed else 0,
                                               '' if root_failed else str(repo)+'\n',
                                               'root unavailable' if root_failed else '')
        return fallback(args, **kwargs)
    rc, output = listing(project, rules_root, capsys, runner=capture, client=SchemaClient())
    again_rc, again = listing(project, rules_root, capsys, runner=capture, client=SchemaClient())
    assert rc == again_rc == 0 and output == again
    assert tree(repo) == before and str(tmp_path) not in output
    if root_failed:
        assert states(output)['專案規範與入口檢查'] == adopt.BLOCKED
        assert 'git rev-parse --show-toplevel｜rc=128｜root unavailable' in output
    else:
        assert states(output)['入口 AGENTS.md'] == adopt.DONE
        assert states(output)['入口 CLAUDE.md'] == adopt.DONE
        assert states(output)['專案規範 vnext/.wf/norm.md:L2 → vnext/.wf/model-policy.md'] == adopt.DONE


def test_summary_scope_note_covers_undeclared_norms_that_count_as_done(tmp_path, rules_root,
                                                                     capsys):
    """未宣告專案規範也算「已完成」；摘要行要講明這種情況，⛔ 不讓讀者讀成「有宣告且通過」。"""
    configured(tmp_path)
    fallback = runner()
    def capture(args, **kwargs):
        if tuple(args)[-2:] == ('rev-parse', '--show-toplevel'):
            return subprocess.CompletedProcess(args, 0, str(tmp_path) + '\n', '')
        return fallback(args, **kwargs)
    rc, out = listing(tmp_path, rules_root, capsys, runner=capture, client=SchemaClient())
    assert rc == 0 and states(out)['專案規範宣告'] == adopt.DONE
    assert '專案規範宣告：已完成（未宣告（選用）' in out
    summary = out.split(f'## 7 · {adopt.SECTION_TITLES[6]}', 1)[1].splitlines()
    assert summary[-1] == adopt.ENTRY_SCOPE_NOTE
    assert '未宣告（選用）' in adopt.ENTRY_SCOPE_NOTE and ': ' not in adopt.ENTRY_SCOPE_NOTE


# ── #595 B4：入口的 $WFX_VENV 與 symlink 路徑 ─────────────────────────────────

@pytest.mark.parametrize('command, state', [
    ('"$WFX_VENV/bin/wfx"', adopt.UNVERIFIED), ('$WFX_VENV/bin/wfx', adopt.UNVERIFIED),
    ('"$FOO/bin/wfx"', adopt.MALFORMED), ('"$WFX_VENV_OLD/bin/wfx"', adopt.MALFORMED),
    ('"$WFX_VENV/wfx"', adopt.MALFORMED), ('bin/wfx', adopt.MALFORMED)])
def test_entry_with_the_venv_variable_is_unverified_not_malformed(tmp_path, command, state):
    (tmp_path / 'AGENTS.md').write_text(
        ENTRY.replace('"$HOME/.venvs/wfx/bin/wfx"', command) + ' --full')
    item = adopt._entry_items(tmp_path, tmp_path)[0]
    assert item.state == state
    assert ('變數須由執行環境先設定' in item.detail) is (state == adopt.UNVERIFIED)


def test_entry_with_the_venv_variable_is_still_checked_for_shape(tmp_path):
    (tmp_path / 'AGENTS.md').write_text(ENTRY.replace('$HOME/.venvs/wfx', '$WFX_VENV'))
    item = adopt._entry_items(tmp_path, tmp_path)[0]
    assert item.state == adopt.MALFORMED and '--full' in item.detail


@pytest.mark.parametrize('linked', ('project', 'repository'))
def test_adoption_documents_accept_one_side_through_a_symlink(tmp_path, linked):
    repo = tmp_path / 'repo'
    (repo / 'vnext/.wf').mkdir(parents=True)
    (repo / 'vnext/.wf/norm.md').write_text('## 專案規範\n- AGENTS.md：工程\n', encoding='utf-8')
    (repo / 'AGENTS.md').write_text(ENTRY.replace('--project-root .', '--project-root vnext') + ' --full')
    (repo / 'CLAUDE.md').write_text('@AGENTS.md\n')
    link = tmp_path / 'link'
    link.symlink_to(repo, target_is_directory=True)
    project = (link if linked == 'project' else repo) / 'vnext'
    root = link if linked == 'repository' else repo
    probe = adopt.Probe(True)
    items = adopt._adoption_documents(project, adopt.Facts(*[probe] * 6, worktree_root=root,
                                                           worktree_root_probe=probe))
    assert [(i.name, i.state) for i in items] == [
        ('專案規範 vnext/.wf/norm.md:L2 → AGENTS.md', adopt.DONE),
        ('入口 AGENTS.md', adopt.DONE), ('入口 CLAUDE.md', adopt.DONE)]


def test_malformed_gh_repo_is_shown_as_the_repository_reason(tmp_path, rules_root, capsys):
    main(['--project-root', str(tmp_path), 'facts', '--adopt', '--rules-root', str(rules_root)],
         env={'GH_REPO': 'garbage'}, runner=runner())
    out = capsys.readouterr().out
    assert 'GH_REPO 格式無效' in out and 'garbage' not in out
