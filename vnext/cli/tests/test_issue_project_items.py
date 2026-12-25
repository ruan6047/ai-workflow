"""#595 WP3：只查這一張 Issue 的 Project item，不再抓整個看板。

替身在 runner 層模擬伺服器行為（分頁、封存預設值、只回查詢要到的欄位），不是固定回應：
查詢少寫一個參數，回來的資料就會不同。零網路、零遠端寫入。
"""
import json
import re
import subprocess

import pytest

from wfx.gh.client import (GhClient, GhError, NotFound, NotLoggedIn, PermissionDenied,
                           TransportError)
from wfx.gh.facts import locate_item
from wfx.verbs.main import main

from .conftest import TASK_ID
from .fakes import BODY, FIELD_NAMES, field_node

ITEM_TS = '2026-09-21T11:05:20Z'
ISSUE_TS = '2026-09-21T10:49:13Z'
BOARD, OTHER = 'PVT_1', 'PVT_2'


def board_item(item_id, project=BOARD, *, stage='執行', archived=False, number=370, slug='o/r'):
    return {'id': item_id, 'project': project, 'archived': archived, 'number': number, 'slug': slug,
            'values': {'Status': {'name': '進行中'}, '階段': {'name': stage}}}


class Board:
    """GraphQL／REST 的行為替身；`requests` 記下每次讀取的 (query 或 endpoint, 變數)，`mutations` 記寫入。"""

    def __init__(self, *items, issue=True, repository=True, stuck_cursor='advance', failures=None):
        self.items = list(items)
        self.issue = issue
        self.repository = repository
        self.stuck_cursor = stuck_cursor
        self.failures = failures or {}     # item 查詢第幾頁（從 0 起）→ 加在該頁回應上的失敗
        self.item_pages = 0
        self.requests = []
        self.mutations = []

    def __call__(self, args, **kwargs):
        args = tuple(args)
        if args[0] == 'git':
            return subprocess.run(args, **kwargs)
        if '--input' in args:
            self.mutations.append(json.loads(kwargs['input'])['variables']['input'])
            payload = {'data': {'addComment': {'commentEdge': {'node': {'url': 'u'}}}}}
            return subprocess.CompletedProcess(args, 0, json.dumps(payload), '')
        given = dict(args[i + 1].split('=', 1) for i, a in enumerate(args) if a in ('-f', '-F'))
        query = given.pop('query', None)
        self.requests.append((query or args[2], given))
        payload = self._rest(args[2]) if query is None else {'data': self._graphql(query, given)}
        rc, stderr = 0, ''
        if query and 'projectItems(' in query:
            rc, payload, stderr = self._fail(self.failures.get(self.item_pages), payload)
            self.item_pages += 1
        return subprocess.CompletedProcess(args, rc, json.dumps(payload), stderr)

    @staticmethod
    def _fail(failure, payload):
        """`gh` 對部分成功的實際形狀：rc 1、stdout 仍有 data 與 errors、stderr 是 `gh: <message>`。"""
        if failure is None:
            return 0, payload, ''
        payload = {**payload, **failure.get('payload', {})}
        stderr = failure.get('stderr')
        if stderr is None:
            stderr = 'gh: ' + '; '.join(e['message'] for e in payload.get('errors', []))
        return failure.get('rc', 1), payload, stderr

    @staticmethod
    def _rest(endpoint):
        return {'check_runs': []} if 'check-runs' in endpoint else []

    def _graphql(self, query, given):
        if 'repositoryOwner' in query:
            return {'repositoryOwner': {'projectV2': {'id': BOARD, 'title': 'b', 'url': 'u',
                                                      'viewerCanUpdate': True}}}
        if 'fields(first' in query:
            return {'node': {'fields': self._page([field_node(name) for name in FIELD_NAMES], given)}}
        if 'comments(first' in query:
            return {'node': {'comments': self._page([{'url': 'c', 'body': 'x'}], given)}}
        if not self.repository:
            return {'repository': None}
        if 'viewerPermission' in query:
            return {'repository': {'id': 'R_1', 'nameWithOwner': 'o/r', 'defaultBranchRef': None,
                                   'viewerPermission': 'ADMIN'}}
        if not self.issue:
            return {'repository': {'issue': None}}
        if 'projectItems(' in query:
            return {'repository': {'issue': {'projectItems': self._page(self._items(query), given)}}}
        issue = {'id': 'I_1', 'number': 370, 'url': 'u', 'state': 'OPEN', 'body': BODY, 'updatedAt': ISSUE_TS}
        if 'comments{totalCount}' in query:
            issue['comments'] = {'totalCount': 26}
        return {'repository': {'issue': issue}}

    def _items(self, query):
        """平台預設 includeArchived=true；只回查詢要到的東西。"""
        setting = re.search(r'includeArchived:(true|false)', query)
        archived_too = setting is None or setting[1] == 'true'
        aliases = re.findall(r'(f\d+):fieldValueByName\(name:("[^"]+")\)', query)
        out = []
        for item in self.items:
            if item is None:
                out.append(None)
                continue
            if item['archived'] and not archived_too:
                continue
            node = {'id': item['id'], 'updatedAt': ITEM_TS,
                    'content': {'number': item['number'], 'repository': {'nameWithOwner': item['slug']}}}
            if 'project{id}' in query:
                node['project'] = {'id': item['project']}
            node.update({alias: item['values'].get(json.loads(name)) for alias, name in aliases})
            out.append(node)
        return out

    def _page(self, nodes, given):
        size, start = int(given['size']), int(given.get('cursor', 0))
        more = start + size < len(nodes)
        cursor = {'advance': str(start + size), 'null': None, 'repeat': '0'}[self.stuck_cursor]
        return {'nodes': nodes[start:start + size],
                'pageInfo': {'hasNextPage': more, 'endCursor': cursor if more else None}}

    def queries(self):
        return [query for query, _ in self.requests]


NODES = ['repository', 'issue', 'projectItems', 'nodes']
SECRET = 'OTHER_BOARD_VALUE'      # 只存在於另一個 Project 的欄位值，任何輸出都不得出現


def other_item(item_id='PVTI_other'):
    item = board_item(item_id, OTHER)
    item['values']['owner'] = {'text': SECRET}
    return item


def failed(*path, type='FORBIDDEN', message='Resource not accessible', **extra):
    return {'type': type, 'path': [*path], 'message': message, **extra}


def partial(*errors, **extra):
    return {'payload': {'errors': list(errors)}, **extra}


def located(board, *, slug='o/r', page_size=100):
    items = GhClient(slug, runner=board, page_size=page_size).issue_project_items(370, FIELD_NAMES)
    return locate_item(items, BOARD, slug, 370)


@pytest.fixture
def cli(project_root, rules_root, user_root, capsys):
    def run(board, verb, *extra, task=TASK_ID):
        rc = main(['--project-root', str(project_root), verb, '--task', task,
                   '--rules-root', str(rules_root), *extra], runner=board, env={})
        captured = capsys.readouterr()
        return rc, captured.out, captured.err
    return run


BRIEF = ('--role', 'PM', '--stage', '執行')


# ── 分頁 ────────────────────────────────────────────────────────────

def test_the_target_on_the_second_page_is_found():
    board = Board(board_item('PVTI_other', OTHER), board_item('PVTI_1'))
    assert located(board, page_size=1)['id'] == 'PVTI_1'
    assert [given.get('cursor') for _, given in board.requests] == [None, '1']


@pytest.mark.parametrize('stuck', ('null', 'repeat'))
def test_a_cursor_that_does_not_advance_is_an_error(stuck):
    board = Board(*(board_item(f'PVTI_{i}', OTHER) for i in range(4)), stuck_cursor=stuck)
    with pytest.raises(GhError, match='分頁未前進'):
        located(board, page_size=1)


# ── 一張 Issue 掛多個 Project：updatedAt 完全相同，寫入基準擋不住選錯 ─────────────

@pytest.mark.parametrize('reverse', (False, True))
def test_the_configured_project_is_chosen_whatever_the_order(cli, reverse):
    items = [board_item('PVTI_other', OTHER, stage='結案'), board_item('PVTI_1')]
    board = Board(*(reversed(items) if reverse else items))
    rc, out, err = cli(board, 'facts')
    assert (rc, err) == (0, '')
    assert f'project_item PVTI_1 updatedAt={ITEM_TS}' in out and '階段[階段]: 執行' in out
    rc, out, err = cli(board, 'brief', *BRIEF)
    assert (rc, err) == (0, '') and '\n階段: 執行\n' in out
    rc, out, err = cli(board, 'write', '--field', '階段=審核', '--expect-updated-at', ITEM_TS)
    assert (rc, err) == (0, '') and '階段[階段]: 執行 → 審核（已寫入）' in out
    assert [m['itemId'] for m in board.mutations] == ['PVTI_1']


def test_only_on_another_project_is_no_item_and_never_written(cli):
    board = Board(board_item('PVTI_other', OTHER))
    rc, _, err = cli(board, 'write', '--field', '階段=審核', '--expect-updated-at', ITEM_TS)
    assert rc == 1 and err.startswith('WriteTargetMissing') and board.mutations == []


# ── 封存：平台預設會回封存 item，查詢必須明寫不要 ───────────────────────────

def test_an_archived_item_is_no_item(cli):
    board = Board(board_item('PVTI_1', archived=True))
    rc, out, _ = cli(board, 'facts')
    assert rc == 0 and '階段: unknown' in out
    assert 'unknown: project_item：o/projects/9 內⛔ 無 o/r#370 的 item' in out
    rc, _, err = cli(board, 'write', '--field', '階段=審核', '--expect-updated-at', ITEM_TS)
    assert rc == 1 and err.startswith('WriteTargetMissing') and board.mutations == []


# ── 目標身分 ─────────────────────────────────────────────────────────

def test_the_request_names_the_repository_of_the_task():
    board = Board(board_item('PVTI_1', slug='x/y'))
    assert located(board, slug='x/y')['id'] == 'PVTI_1'
    [(_, given)] = board.requests
    assert (given['owner'], given['name'], given['number']) == ('x', 'y', '370')


@pytest.mark.parametrize('other', ({'number': 371}, {'slug': 'o/elsewhere'}))
def test_an_item_of_another_issue_or_repository_is_not_chosen(other):
    assert located(Board(board_item('PVTI_1', **other))) is None


# ── 取不到不等於不存在 ──────────────────────────────────────────────────

def test_null_repository_null_issue_and_null_nodes_have_their_own_class(cli):
    with pytest.raises(GhError, match='未提供 repository') as caught:
        located(Board(repository=False))
    assert not isinstance(caught.value, NotFound)
    with pytest.raises(NotFound, match='issue #370 不存在'):
        located(Board(issue=False))
    with pytest.raises(GhError, match='空節點'):
        located(Board(None, board_item('PVTI_other', OTHER)))
    assert located(Board(None, board_item('PVTI_1')))['id'] == 'PVTI_1'
    assert located(Board()) is None
    missing = Board(issue=False)
    rc, _, err = cli(missing, 'write', '--field', '階段=審核', '--expect-updated-at', ITEM_TS)
    assert rc == 1 and err.startswith('NotFound') and missing.mutations == []


# ── 請求 ────────────────────────────────────────────────────────────

def test_no_verb_reads_the_whole_board(cli, tmp_path):
    comment = tmp_path / 'c.md'
    comment.write_text('x', encoding='utf-8')
    for verb, extra in (('brief', BRIEF), ('facts', ()), ('write', ('--dry-run', '--field', '階段=審核')),
                        ('write', ('--dry-run', '--comment-file', str(comment)))):
        board = Board(board_item('PVTI_1'))
        rc, _, err = cli(board, verb, *extra)
        assert (rc, err) == (0, '')
        assert not any('items(first' in query for query in board.queries())
        if '--comment-file' not in extra:
            assert sum('projectItems(first' in query for query in board.queries()) == 1


def test_posting_a_comment_reads_once_and_still_prints_the_count(cli, tmp_path):
    comment = tmp_path / 'c.md'
    comment.write_text('內容', encoding='utf-8')
    board = Board(board_item('PVTI_1'))
    rc, out, _ = cli(board, 'write', '--comment-file', str(comment), '--expect-updated-at', ISSUE_TS)
    assert rc == 0 and len(board.requests) == 1
    assert '\nstate: OPEN\n留言數: 26\n' in out
    assert board.mutations == [{'subjectId': 'I_1', 'body': '內容'}]


# ── 部分成功：同一份回應既有 data 又有 errors（審核第 1 輪發現） ─────────────────

@pytest.mark.parametrize('reverse', (False, True))
@pytest.mark.parametrize('kind', ('FORBIDDEN', 'NOT_FOUND', 'SOMETHING_ELSE'))
def test_a_complete_target_survives_errors_on_other_nodes(cli, reverse, kind):
    items = [None, other_item(), board_item('PVTI_1')]
    items = items[::-1] if reverse else items
    errors = partial(failed(*NODES, items.index(None), 'project', type=kind),
                     failed(*NODES, 1, 'f3', type=kind))
    board = Board(*items, failures={0: errors, 1: errors, 2: errors})
    rc, out, err = cli(board, 'facts')
    assert (rc, err) == (0, '') and f'project_item PVTI_1 updatedAt={ITEM_TS}' in out
    assert '階段[階段]: 執行' in out and SECRET not in out
    rc, out, err = cli(board, 'brief', *BRIEF)
    assert (rc, err) == (0, '') and '\n階段: 執行\n' in out and SECRET not in out
    rc, out, err = cli(board, 'write', '--field', '階段=審核', '--expect-updated-at', ITEM_TS)
    assert (rc, err) == (0, '') and SECRET not in out
    assert [m['itemId'] for m in board.mutations] == ['PVTI_1']


@pytest.mark.parametrize('kind, expected', (('FORBIDDEN', 'PermissionDenied'), ('NOT_FOUND', 'GhError'),
                                            ('SOMETHING_ELSE', 'GhError')))
def test_an_unconfirmed_target_with_errors_is_never_no_item(cli, kind, expected):
    """讀不到的節點可能就是目標：不得說成沒有 item；別的節點 NOT_FOUND 也不代表目標不存在。"""
    errors = partial(failed(*NODES, 0, type=kind))
    for verb, extra in (('facts', ()), ('brief', BRIEF),
                        ('write', ('--field', '階段=審核', '--expect-updated-at', ITEM_TS))):
        board = Board(None, other_item(), failures={0: errors})
        rc, out, err = cli(board, verb, *extra)
        assert (rc, out, board.mutations) == (1, '', [])
        assert err.startswith(f'{expected}: o/r#370 ') and '無法確定沒有 item' in err
        assert SECRET not in err


@pytest.mark.parametrize('kind, expected', (('FORBIDDEN', PermissionDenied), ('NOT_FOUND', NotFound),
                                            ('SOMETHING_ELSE', GhError)))
def test_an_error_on_the_target_itself_keeps_its_class(cli, kind, expected):
    """目標的欄位讀不到時平台回 null 加 error；不得當成「已讀到且未填」。"""
    errors = partial(failed(*NODES, 1, 'f2', type=kind))
    with pytest.raises(expected) as caught:
        located(Board(other_item(), board_item('PVTI_1'), failures={0: errors}))
    assert type(caught.value) is expected and SECRET not in str(caught.value)
    board = Board(other_item(), board_item('PVTI_1'), failures={0: errors})
    rc, _, err = cli(board, 'write', '--field', '階段=審核', '--expect-updated-at', ITEM_TS)
    assert rc == 1 and board.mutations == [] and SECRET not in err


WHOLE = (
    ('rate-limited', partial(failed(type='RATE_LIMITED', message='x')), TransportError),
    ('rate-limited-on-a-node', partial(failed(*NODES, 0, type='RATE_LIMITED', message='x')), TransportError),
    ('secondary-rate', partial(failed(*NODES, 0), stderr='gh: secondary rate limit'), TransportError),
    ('http-502', partial(failed(*NODES, 0), stderr='gh: HTTP 502'), TransportError),
    ('http-403', partial(failed(*NODES, 0), stderr='gh: HTTP 403'), PermissionDenied),
    ('not-logged-in', partial(failed(*NODES, 0), rc=4), NotLoggedIn),
    ('issue-forbidden', partial(failed('repository', 'issue')), PermissionDenied),
    ('connection-forbidden', partial(failed('repository', 'issue', 'projectItems')), PermissionDenied),
    ('nodes-forbidden', partial(failed(*NODES)), PermissionDenied),
    ('no-path', partial({'type': 'FORBIDDEN', 'message': 'x'}), PermissionDenied),
    ('mixed', partial(failed(*NODES, 0), failed('repository')), PermissionDenied),
    ('index-out-of-range', partial(failed(*NODES, 9)), PermissionDenied),
    ('no-data', {'payload': {'data': None, 'errors': [failed(*NODES, 0)]}}, PermissionDenied),
    ('bad-credentials', {'payload': {'data': None, 'message': 'Bad credentials', 'status': '401'},
                         'stderr': 'gh: Bad credentials'}, PermissionDenied),
    ('secondary-rate-body', {'payload': {'data': None, 'status': '403', 'message': 'secondary rate limit'},
                             'stderr': 'gh: x'}, TransportError),
    ('rc-without-errors', {'stderr': 'gh: weird'}, GhError),
)


@pytest.mark.parametrize('page', (0, 1))
@pytest.mark.parametrize('failure, expected', [w[1:] for w in WHOLE], ids=[w[0] for w in WHOLE])
def test_failures_of_the_whole_request_still_stop_with_their_class(failure, expected, page):
    """目標已在回應裡也照樣停下；第 2 頁才出錯時，第 1 頁已有目標也一樣（還不能確認只有一筆）。"""
    board = Board(other_item(), board_item('PVTI_1'), other_item('PVTI_3'), failures={page: failure})
    with pytest.raises(GhError) as caught:
        located(board, page_size=2)
    assert type(caught.value) is expected and SECRET not in str(caught.value)


def raw(path):
    return {'type': 'FORBIDDEN', 'path': path, 'message': 'x'}


# 附不到「這一頁確實存在的節點」的錯誤；一律整頁停下（審核第 2 輪發現）
UNATTACHABLE = {
    'negative': raw([*NODES, -1]),
    'negative-in-field': raw([*NODES, -2, 'f2']),
    'index-at-length': raw([*NODES, 2]),
    'true': raw([*NODES, True]),
    'false': raw([*NODES, False]),
    'float': raw([*NODES, 0.0]),
    'digit-string': raw([*NODES, '0']),
    'null-index': raw([*NODES, None]),
    'list-index': raw([*NODES, [0]]),
    'no-index': raw(NODES),
    'other-field': raw(['repository', 'issue', 'projectItems', 'edges', 0]),
    'other-root': raw(['viewer', 'issue', 'projectItems', 'nodes', 0]),
    'shifted': raw(['data', *NODES, 0]),
    'empty-path': raw([]),
    'null-path': raw(None),
    'string-path': raw('repository.issue.projectItems.nodes.0'),
    'object-path': raw({'0': 'repository'}),
    'number-path': raw(7),
    'empty-error': {},
    'null-error': None,
    'string-error': 'x',
}


@pytest.mark.parametrize('page', (0, 1))
@pytest.mark.parametrize('beside', (False, True), ids=('alone', 'beside-a-node-error'))
@pytest.mark.parametrize('error', UNATTACHABLE.values(), ids=UNATTACHABLE)
def test_an_error_that_fits_no_node_stops_the_whole_page(error, beside, page):
    errors = [failed(*NODES, 0), error] if beside else [error]
    failure = partial(*errors, stderr='gh: x')
    board = Board(other_item(), board_item('PVTI_1'), other_item('PVTI_3'), failures={page: failure})
    expected = PermissionDenied if beside or (error and error != 'x') else GhError
    with pytest.raises(GhError) as caught:
        located(board, page_size=2)
    assert type(caught.value) is expected and SECRET not in str(caught.value)


def test_write_never_mutates_when_an_error_fits_no_node(cli):
    board = Board(board_item('PVTI_1'), failures={0: partial(failed(*NODES, -1, 'f2'))})
    rc, out, err = cli(board, 'write', '--field', '階段=審核', '--expect-updated-at', ITEM_TS)
    assert (rc, out, board.mutations) == (1, '', []) and err.startswith('PermissionDenied: ')


@pytest.mark.parametrize('kinds', (('NOT_FOUND', 'FORBIDDEN'), ('FORBIDDEN', 'NOT_FOUND')))
def test_every_error_on_one_node_is_kept(kinds):
    """同一節點多筆錯誤全數保留，不因順序只看其中一筆；落在別的節點時仍不影響目標。"""
    def errors(index):
        return partial(*[failed(*NODES, index, f'f{i}', type=kind, message=f'm{i}')
                         for i, kind in enumerate(kinds)])
    items = (other_item(), board_item('PVTI_1'))
    with pytest.raises(PermissionDenied) as caught:
        located(Board(*items, failures={0: errors(1)}))
    assert 'm0' in str(caught.value) and 'm1' in str(caught.value)
    assert located(Board(*items, failures={0: errors(0)}))['id'] == 'PVTI_1'


def test_a_node_error_on_one_page_does_not_hide_the_target_on_another():
    first = partial(failed(*NODES, 0))
    assert located(Board(None, board_item('PVTI_1'), failures={0: first}), page_size=1)['id'] == 'PVTI_1'
    assert located(Board(board_item('PVTI_1'), None, failures={1: first}), page_size=1)['id'] == 'PVTI_1'


def test_diagnostics_only_carry_type_path_and_message():
    """錯誤物件的其他鍵與 data 都不進訊息；別的 Project 的文字也不得左右錯誤分類。"""
    noisy = other_item()
    noisy['values']['owner'] = {'text': SECRET + ' rate limit gh auth login'}
    errors = partial(failed(*NODES, 0, extensions={'value': SECRET}))
    with pytest.raises(PermissionDenied) as caught:
        located(Board(None, noisy, failures={0: errors}))
    assert SECRET not in str(caught.value) and 'Resource not accessible' in str(caught.value)


def test_other_queries_still_fail_on_any_error():
    """只有 item 查詢容忍其他節點的錯誤；其他查詢一有 errors 就停，訊息形狀不變。"""
    def partial_issue(args, **kwargs):
        payload = {'data': {'repository': {'issue': {'id': 'I_1', 'body': 'BODY_TEXT'}}},
                   'errors': [failed('repository', 'issue', 'comments')]}
        return subprocess.CompletedProcess(args, 1, json.dumps(payload), 'gh: x')
    with pytest.raises(PermissionDenied, match='BODY_TEXT'):
        GhClient('o/r', runner=partial_issue).issue(370)
