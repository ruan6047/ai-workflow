"""C6 機械錨＋CLI 邊界：對**程式碼結構**的檢查，⛔ 不是散文判讀。

本檔是整合後的**單一** C6 錨（W1.6 的 test_wfx_scope.py 已併入此處）：
`wfx` 全樹⛔ 無實際網路客戶端與模型 provider SDK；`wfx/core/**` ⛔ 無 `wfx.gh`、⛔ 無 `subprocess`。
⛔ 不做禁用字串掃描、⛔ 不設行數門檻——那些撞 A3。這裡的行數門檻指程式碼與文件**規模**；
brief 預設輸出的上限（test_brief_bounded.py）是 CLI 輸出的行為契約，靠呈現方式達成、⛔ 不是 rc≠0 gate。
"""
import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

from wfx.core.context import ConfigError, load_config
from wfx.core.layers import CORE_CONCEPTS
from wfx.gh.client import (GhError, NotFound, NotLoggedIn, PermissionDenied, TransportError,
                           GhClient)
from wfx.gh.target import TargetError, parse_task, resolve_repository, slug_of
from wfx.verbs.main import main

from .fakes import RecordedRunner

SRC = Path(__file__).resolve().parents[1] / 'src/wfx'
# 會連網的匯入根。`urllib.parse` 是純網址編碼工具、⛔ 不是網路客戶端，因此逐名放行；
# `urllib.request`／`http`／`socket`／`requests`／`httpx` 仍全樹禁止。
NETWORK = {'urllib', 'socket', 'http', 'requests', 'httpx', 'aiohttp', 'ftplib'}
URL_TOOLS = {'urllib.parse'}
PROVIDERS = {'anthropic', 'openai', 'google', 'cohere', 'mistralai', 'ollama', 'litellm'}


def imports(text):
    found = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            found.update(alias.name.split('.')[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            found.add((node.module or '').split('.')[0])
    return found


def modules(text):
    names = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names.add(node.module or '')
    return names


def network_modules(text):
    """實際會連網的匯入（逐名比對）；`urllib.parse` 這類純編碼工具⛔ 不算。"""
    return {name for name in modules(text)
            if name.split('.')[0] in NETWORK and name not in URL_TOOLS}


def subprocess_allowed(relative_path):
    return relative_path.parts[0] == 'gh' or relative_path.as_posix() == 'codegraph.py'


@pytest.mark.parametrize('path,allowed', [('codegraph.py', True), ('gh/client.py', True),
                                        ('core/codegraph.py', False), ('verbs/codegraph.py', False),
                                        ('codegraph/runner.py', False), ('other.py', False)])
def test_subprocess_exception_is_only_the_fixed_codegraph_companion(path, allowed):
    assert subprocess_allowed(Path(path)) is allowed


def test_import_scope_negative_control():
    """放行 `urllib.parse` 之後，這條錨仍抓得到真正的網路與 provider 匯入。"""
    assert network_modules('import socket\nimport requests') == {'socket', 'requests'}
    assert network_modules('from urllib.request import urlopen') == {'urllib.request'}
    assert network_modules('from urllib.parse import quote') == set()
    assert imports('import anthropic\nimport openai') & PROVIDERS == {'anthropic', 'openai'}
    assert modules('from wfx.gh.client import GhClient') == {'wfx.gh.client'}


def test_core_never_imports_gh_or_subprocess_and_tree_is_stdlib_only():
    paths = sorted(SRC.rglob('*.py'))
    assert paths, SRC
    total = 0
    for path in paths:
        source = path.read_text(encoding='utf-8')
        names, used = imports(source), modules(source)
        assert not (names - sys.stdlib_module_names - {'wfx'}), path
        assert not names & PROVIDERS, path
        assert not network_modules(source), path          # 全樹：⛔ 無實際網路客戶端
        if path.parts[path.parts.index('wfx') + 1] == 'core':
            assert not any(m.startswith('wfx.gh') for m in used), path
            assert 'subprocess' not in names, path
        if not subprocess_allowed(path.relative_to(SRC)):
            assert 'subprocess' not in names, path        # 只有 gh 與固定 CodeGraph helper
        total += sum(1 for line in source.splitlines() if line.strip())
    print('WFX_SRC_NONBLANK', total)   # C7 行數只作警示；⛔ 無 rc≠0 的門檻斷言


def test_core_keeps_the_task_identifier_opaque():
    """核心⛔ 不理解任務識別的格式——不得出現 repo#issue 的解析。"""
    for path in sorted((SRC / 'core').rglob('*.py')):
        text = path.read_text(encoding='utf-8')
        assert "split('#')" not in text and 'split("#")' not in text, path


def test_seven_core_concepts_match_the_rules_document():
    """七個核心概念的唯一居所是 core/github.md；程式碼只固定呈現順序。"""
    text = (SRC / 'rules' / 'core' / 'github.md').read_text(encoding='utf-8')
    block = text.split('## 2 · 七個核心概念', 1)[1].split('\n## ', 1)[0]
    rows = [m.group(1).strip()
            for m in re.finditer(r'^\|([^|]+)\|[^|]+\|[^|]*\|\s*$', block, re.M)]
    named = {r for r in rows if r and r not in {'概念', '落地'} and set(r) - set('-: ')}
    assert named == set(CORE_CONCEPTS)


def test_task_id_is_opaque_to_core_but_parsed_in_gh():
    assert (parse_task('370').slug, parse_task('370').number) == (None, 370)
    assert parse_task('#370').number == 370
    assert (parse_task('o/r#370').slug, parse_task('o/r#370').number) == ('o/r', 370)
    with pytest.raises(TargetError):
        parse_task('not-a-task')


def test_slug_only_matches_github_com():
    assert slug_of('git@github.com:o/r.git') == 'o/r'
    assert slug_of('https://github.com/o/r') == 'o/r'
    assert slug_of('https://gitlab.com/o/r') is None


def test_repository_candidates_must_be_unambiguous(tmp_path):
    root = tmp_path / 'r'
    root.mkdir()
    for args in (('init', '-q'), ('remote', 'add', 'a', 'git@github.com:o/one.git'),
                 ('remote', 'add', 'b', 'git@github.com:o/two.git')):
        subprocess.run(('git', '-C', str(root), *args), capture_output=True, check=True)
    with pytest.raises(TargetError, match='候選不唯一'):
        resolve_repository(root, env_repo=None)
    assert resolve_repository(root, configured='a').slug == 'o/one'
    with pytest.raises(TargetError, match='remote 不存在'):
        resolve_repository(root, configured='zz')


def test_no_remote_falls_back_to_gh_repo_then_fails_loud(tmp_path):
    assert resolve_repository(tmp_path, env_repo='o/r').slug == 'o/r'
    with pytest.raises(TargetError, match='未能取得 repository'):
        resolve_repository(tmp_path, env_repo=None)


def test_client_error_classification_never_infers_absence():
    def client(rc, stdout, stderr):
        return GhClient('o/r', runner=RecordedRunner([], default=(rc, stdout, stderr)))
    cases = ((1, '{}', 'HTTP 404'), (1, '{}', 'HTTP 403'), (1, '{}', 'HTTP 500'),
             (4, '{}', 'gh auth login'), (1, '{}', 'HTTP 422'))
    expected = (NotFound, PermissionDenied, TransportError, NotLoggedIn, GhError)
    for (rc, stdout, stderr), kind in zip(cases, expected):
        with pytest.raises(kind):
            client(rc, stdout, stderr).ci_checks('deadbeef')
    with pytest.raises(GhError):   # 未知錯誤⛔ 不得降級成 NotFound
        client(1, 'not json', 'weird failure').ci_checks('deadbeef')


def test_client_has_no_mutation_surface():
    banned = {'create', 'update', 'delete', 'add', 'close', 'post', 'edit', 'write', 'set'}
    for name in dir(GhClient):
        assert not any(name.startswith(prefix) for prefix in banned), name


def test_config_shape_only(tmp_path):
    assert load_config(tmp_path) == {'rules': None, 'remote': None, 'project': None,
                                      'modules': None}
    wf = tmp_path / '.wf'
    wf.mkdir()
    (wf / 'config.json').write_text('{"project": {"owner": "o", "number": 9}}')
    assert load_config(tmp_path)['project'] == {'owner': 'o', 'number': 9}
    (wf / 'config.json').write_text('{"plugins": []}')
    with pytest.raises(ConfigError, match='未知鍵'):
        load_config(tmp_path)
    (wf / 'config.json').write_text('{"remote": "https://github.com/o/r"}')
    with pytest.raises(ConfigError, match='remote'):
        load_config(tmp_path)


def test_rules_key_only_accepts_null_or_absence(tmp_path):
    """`rules` 鍵已無作用：null 與缺鍵照常通過，回傳形狀不變；非 null＝ConfigError，指向 --rules-root。"""
    wf = tmp_path / '.wf'
    wf.mkdir()
    for text in ('{"rules": null}', '{}'):
        (wf / 'config.json').write_text(text)
        assert load_config(tmp_path) == {'rules': None, 'remote': None, 'project': None,
                                          'modules': None}
    for text in ('{"rules": {"path": "x"}}', '{"rules": "x"}', '{"rules": {}}'):
        (wf / 'config.json').write_text(text)
        with pytest.raises(ConfigError, match='--rules-root'):
            load_config(tmp_path)


def test_dispatch_is_exactly_the_three_verbs(capsys):
    """W1.8 登記第三個動詞後動詞集合固定為三；⛔ 不長出第四個。"""
    from wfx.verbs.main import DISPATCH
    assert set(DISPATCH) == {'brief', 'facts', 'write'}
    assert main([]) == 2
    assert main(['move', '--task', '1']) == 2       # 未登記的動詞＝用法錯誤，⛔ 不是假成功
    assert main(['--project-root']) == 2            # 旗標缺值
    assert main(['facts', '--project-root', '.']) == 2   # 全域旗標⛔ 不得出現在動詞之後
    assert 'wfx [--project-root <p>] <brief｜facts｜write>' in capsys.readouterr().err


def test_mutation_surface_lives_only_in_gh_writes():
    """寫入能力只住 `wfx/gh/writes.py`，且只有 `verbs/write.py` 匯入它。

    這是對**程式碼結構**的檢查：唯讀的 `facts`／`brief` 路徑不可能夾帶 mutation。
    """
    importers = {path.relative_to(SRC).as_posix() for path in sorted(SRC.rglob('*.py'))
                 if any(m.startswith('wfx.gh.writes')
                        for m in modules(path.read_text(encoding='utf-8')))}
    assert importers == {'verbs/write.py'}
    mutating = {path.relative_to(SRC).as_posix() for path in sorted(SRC.rglob('*.py'))
                if 'mutation(' in path.read_text(encoding='utf-8')}
    assert mutating == {'gh/writes.py'}


def test_verb_error_paths_return_rc_one_not_a_traceback(tmp_path, capsys):
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/config.json').write_text('{ not json')
    assert main(['--project-root', str(tmp_path), 'facts', '--task', '1']) == 1
    assert 'ConfigError' in capsys.readouterr().err


# ── #595 B3：GH_REPO 的格式與 repository 身分比對 ─────────────────────────────

INVALID_GH_REPO = ('garbage', ' ', 'o/r\n', ' o/r', 'o/r/x', 'github.com/o/r', 'git@github.com:o/r',
                   'https://user:SECRET@github.com/o/r', 'user:SECRET@github.com:o/r')


def checkout(tmp_path, url='git@github.com:o/r.git'):
    root = tmp_path / 'checkout-repo'
    root.mkdir()
    for args in (('init', '-q'), ('remote', 'add', 'origin', url)):
        subprocess.run(('git', '-C', str(root), *args), capture_output=True, check=True)
    return root


def test_gh_repo_differing_only_in_letter_case_is_the_same_repository(tmp_path):
    target = resolve_repository(checkout(tmp_path), env_repo='O/R')
    assert target.slug == 'o/r' and target.provenance.kind == 'git'   # 仍用 remote 的寫法


def test_gh_repo_of_another_repository_still_fails_loud(tmp_path):
    root = checkout(tmp_path)
    for other in ('o/other', 'x/r'):
        with pytest.raises(TargetError, match='≠ resolved o/r'):
            resolve_repository(root, env_repo=other)
    assert resolve_repository(root, env_repo='').slug == 'o/r'        # 空字串＝未設


@pytest.mark.parametrize('value', INVALID_GH_REPO)
def test_malformed_gh_repo_stops_before_git_and_is_not_echoed(value):
    runner = RecordedRunner([])
    with pytest.raises(TargetError, match='GH_REPO 格式無效') as caught:
        resolve_repository('.', env_repo=value, runner=runner)
    assert runner.calls == [] and 'owner/name' in str(caught.value)
    echoed = value.strip() and value.strip() in str(caught.value).replace('owner/name', '')
    assert not echoed and 'SECRET' not in str(caught.value)


def test_an_explicit_task_slug_never_reads_gh_repo(tmp_path):
    from wfx.core.context import Context
    from wfx.gh.facts import resolve_slug
    context = Context(checkout(tmp_path), 'o/r#1', load_config(tmp_path))
    assert resolve_slug(context, parse_task('o/r#1'), env={'GH_REPO': 'garbage'})[0] == 'o/r'


# ── #595 B6：config.json 的編號與路徑界線 ─────────────────────────────────────

VALID_CONFIG = '{"project": {"owner": "o", "number": 9}}'


@pytest.mark.parametrize('number', ('0', '-1', 'true', '1.0', '"9"'))
def test_project_number_must_be_a_positive_integer(tmp_path, number):
    (tmp_path / '.wf').mkdir()
    (tmp_path / '.wf/config.json').write_text('{"project": {"owner": "o", "number": %s}}' % number)
    with pytest.raises(ConfigError, match='正整數'):
        load_config(tmp_path)


@pytest.mark.parametrize('shape', ('outside-file', 'outside-directory', 'outside-nested-repo',
                                   'broken', 'cycle'))
def test_config_outside_the_repository_or_broken_is_malformed(tmp_path, shape):
    from wfx.core.context import CONFIG_MALFORMED, load_config_result
    root, outside = tmp_path / 'project', tmp_path / 'outside'
    root.mkdir()
    outside.mkdir()
    (outside / 'config.json').write_text(VALID_CONFIG)
    config = root / '.wf/config.json'
    if shape == 'outside-directory':
        (root / '.wf').symlink_to(outside, target_is_directory=True)
    else:
        (root / '.wf').mkdir()
        if shape == 'outside-nested-repo':      # 巢狀儲存庫取最近的標記
            (tmp_path / '.git').mkdir()
            (root / '.git').mkdir()
        config.symlink_to({'broken': root / 'missing.json',
                           'cycle': config}.get(shape, outside / 'config.json'))
    with pytest.raises(ConfigError):
        load_config(root)
    result = load_config_result(root)
    assert result.state == CONFIG_MALFORMED and result.config is None
    assert result.reason.startswith('.wf/config.json') and str(tmp_path) not in result.reason


def test_config_links_inside_the_repository_are_still_read(tmp_path):
    """收緊的界線：缺檔仍是空設定；repo 內的 symlink、經 symlink 進入的專案目錄仍可讀。"""
    from wfx.core.context import CONFIG_MISSING, load_config_result
    repo = tmp_path / 'repo'
    project = repo / 'nested'
    (project / '.wf').mkdir(parents=True)
    (repo / '.git').mkdir()
    assert load_config(project)['project'] is None
    assert load_config_result(project).state == CONFIG_MISSING
    (repo / 'shared.json').write_text(VALID_CONFIG)
    (project / '.wf/config.json').symlink_to(repo / 'shared.json')
    (tmp_path / 'link').symlink_to(project, target_is_directory=True)
    for root in (project, tmp_path / 'link'):
        assert load_config(root)['project'] == {'owner': 'o', 'number': 9}
