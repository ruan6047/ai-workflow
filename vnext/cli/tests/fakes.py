"""注入式替身：固定快照與序列快照。⛔ 不連網、⛔ 不 mutation 任何遠端資源。"""
from __future__ import annotations

import subprocess

from wfx.core.context import Provenance
from wfx.gh.client import NotFound
from wfx.gh.task import TaskData

BODY = '\n'.join(f'## {name}\n\n內容 {name}\n' for name in
                 ('需求', '限制與非目標', '驗收', '風險與假設', '裁定紀錄'))

FIELD_NAMES = ('Title', 'Status', '階段', 'owner', '風險', '緊急性', '期限', 'Resource')

# 該 Project 每個欄位的**遠端**型別與選項清單（＝遠端事實，⛔ 不是值域的第二個居所）。
OPTIONS = {'Status': ('待辦', '進行中', '待確認', '阻塞', '完成', '停止'),
           '狀態': ('待辦', '進行中', '待確認', '阻塞', '完成', '停止'),
           '階段': ('需求', '規劃', '執行', '審核', '結案'),
           '風險': ('一般', '重要', '高風險'),
           '緊急性': ('一般', '限時', '緊急')}


def field_node(name):
    if name in OPTIONS:
        return {'id': f'F_{name}', 'name': name, 'dataType': 'SINGLE_SELECT',
                'options': [{'id': f'O_{name}_{v}', 'name': v} for v in OPTIONS[name]]}
    return {'id': f'F_{name}', 'name': name, 'options': [],
            'dataType': 'DATE' if name == '期限' else 'TEXT'}

COMMENTS = ({'url': 'https://example.invalid/c1',
             'body': '## 規劃階段完成\n工作包：W1.1–W1.9。\n判斷留給讀者，CLI ⛔ 不解析。\n'},
            {'url': 'https://example.invalid/c2', 'body': '隨手一則，⛔ 不屬四類中的任何一類。\n'})

BASE_REF = 'codex/vnext-rebuild'


def snapshot(*, item_updated='2026-09-21T11:05:20Z', issue_updated='2026-09-21T10:49:13Z',
             status='進行中', body=BODY, field_names=FIELD_NAMES, item=True,
             viewer_permission='ADMIN', viewer_can_update=True, check_conclusion='success',
             comments=COMMENTS, pull_requests=({'number': 376, 'state': 'OPEN', 'baseRefName': BASE_REF},)):
    """一次遠端讀取的完整快照；各參數＝該次讀取到的遠端實況。"""
    values = {'Status': {'name': status}, '狀態': {'name': status}, '階段': {'name': '執行'},
              'owner': {'text': 'ruan6047'}, '風險': {'name': '重要'}, '緊急性': {'name': '一般'},
              '期限': {'date': '2026-09-30'}, 'Resource': None, 'Title': {'text': 'card'},
              '級別': {'name': 'T1'}}
    return {
        'repository': {'node_id': 'R_1', 'full_name': 'o/r', 'default_branch': 'main',
                       'viewer_permission': viewer_permission},
        'issue': {'id': 'I_1', 'number': 370, 'url': 'https://example.invalid/370',
                  'state': 'OPEN', 'body': body, 'updatedAt': issue_updated,
                  'comments': {'totalCount': len(comments)}},
        'comments': list(comments),
        'pull_requests': list(pull_requests),
        'project': {'id': 'PVT_1', 'title': 'board', 'url': 'u', 'viewerCanUpdate': viewer_can_update},
        'field_names': [field_node(name) for name in field_names],
        'items': ([{'id': 'PVTI_1', 'updatedAt': item_updated, 'project': {'id': 'PVT_1'},
                    'content': {'number': 370, 'repository': {'nameWithOwner': 'o/r'}},
                    'fieldValues': {name: values.get(name) for name in field_names}}] if item else []),
        'ci': {'check_runs': [{'name': 'vnext-tests', 'status': 'completed',
                               'conclusion': check_conclusion}], 'statuses': []},
    }


class FakeClient:
    """序列快照：第 n 次讀取週期讀到第 n 份快照（最後一份之後維持最後一份）。

    一個讀取週期由入口 getter（`repository`＝facts／`issue`＝brief／`project`＝write 的欄位路徑）起算；同一週期內的其他
    getter 都從**當次**綁定的那一份讀，證明沒有跨呼叫快取。
    """

    def __init__(self, *snapshots, pull_request_error=None):
        self.snapshots = list(snapshots) or [snapshot()]
        self.pull_request_error = pull_request_error
        self.reads = 0
        self._current = None
        self._seen = set()

    def _bind(self, entry):
        if self._current is None or entry in self._seen:
            index = min(self.reads, len(self.snapshots) - 1)
            self.reads += 1
            self._current = self.snapshots[index]
            self._seen = set()
        self._seen.add(entry)
        return self._current

    def repository(self, slug):
        return self._bind('repository')['repository']

    def issue(self, number):
        return self._bind('issue')['issue']

    def issue_comments(self, issue_id):
        return self._current['comments']

    def associated_pull_requests(self, oid):
        if self.pull_request_error is not None:
            raise self.pull_request_error
        return self._current['pull_requests']

    def project(self, owner, number):
        return self._bind('project')['project']

    def project_field_names(self, project_id):
        return self._current['field_names']

    def issue_project_items(self, number, field_names):
        return self._current['items']

    def ci_checks(self, sha):
        return self._current['ci']


def fixed_base(branch, *, unknown=None):
    """測試用 base 解析：⛔ 不打 API，直接回一個已解析的預期合併目標。"""
    provenance = None if branch is None else Provenance(
        'api', f'associatedPullRequests[OPEN].baseRefName={branch}')
    return lambda head_sha: (branch, provenance, unknown)


class FixedTaskSource:
    """第 4 層的內部注入點：一份固定快照，⛔ 不連任何遠端（W1.6 零 provider 呼叫的取證路徑）。"""

    def __init__(self, task, *, issue_body=BODY, fields=None, comments=(), linked=None):
        self.data = TaskData(task, issue_body,
                             {'狀態': '進行中', '階段': '執行', 'owner': 'ruan6047',
                              '風險': '重要', '緊急性': '一般', '期限': '', 'Resource': ''}
                             if fields is None else fields,
                             tuple(comments))
        self.linked = linked
        self.linked_reads = 0

    def fetch(self, context):
        return self.data

    def fetch_linked(self, body, spec):
        self.linked_reads += 1
        return self.linked


class FakeLinkedClients:
    """相連卡用的 client 工廠替身（slug → client）：固定回應＋記錄每一次讀取。

    `issues`：{(owner/name 小寫, number): issue dict 或要 raise 的例外}；
    `comments`：{comment id: REST 回應 dict 或要 raise 的例外}。查不到的 issue／留言＝NotFound。
    ⛔ 不連網、⛔ 不 mutation。零相連讀取的證明＝`calls` 與 `created` 都為空。
    """

    def __init__(self, issues=None, comments=None):
        self.issues = dict(issues or {})
        self.comments = dict(comments or {})
        self.created = []
        self.calls = []

    def __call__(self, slug):
        self.created.append(slug)
        return _LinkedClient(self, slug)


class _LinkedClient:
    def __init__(self, owner, slug):
        self.owner = owner
        self.slug = slug

    def issue(self, number):
        self.owner.calls.append(('issue', self.slug, number))
        found = self.owner.issues.get((self.slug.lower(), number))
        if found is None:
            raise NotFound(f'issue #{number} 不存在於 {self.slug}')
        if isinstance(found, Exception):
            raise found
        return found

    def issue_comment(self, comment_id):
        self.owner.calls.append(('issue_comment', self.slug, comment_id))
        found = self.owner.comments.get(comment_id)
        if found is None:
            raise NotFound(f'HTTP 404: comment {comment_id}')
        if isinstance(found, Exception):
            raise found
        return found


class RecordedRunner:
    """subprocess.run 介面的替身：依 args 前綴回固定 (rc, stdout, stderr)。"""

    def __init__(self, responses, *, default=None):
        self.responses = responses
        self.default = default
        self.calls = []

    def __call__(self, args, **kwargs):
        args = tuple(args)
        self.calls.append(args)
        for prefix, response in self.responses:
            if args[:len(prefix)] == tuple(prefix):
                rc, stdout, stderr = response
                return subprocess.CompletedProcess(args, rc, stdout, stderr)
        if self.default is None:
            raise AssertionError(f'未預期的呼叫：{args}')
        rc, stdout, stderr = self.default
        return subprocess.CompletedProcess(args, rc, stdout, stderr)


class FakeWriter:
    """mutation 替身：只記錄呼叫，⛔ 不連網。零 mutation 的證明＝`calls` 為空。"""

    def __init__(self, *, comment_url='https://example.invalid/370#issuecomment-1'):
        self.calls = []
        self.comment_url = comment_url

    def set_field(self, project_id, item_id, field, value):
        self.calls.append(('set_field', item_id, field['name'], value))

    def post_comment(self, issue_id, body):
        self.calls.append(('post_comment', issue_id, body))
        return self.comment_url
