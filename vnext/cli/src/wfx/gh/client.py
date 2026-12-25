"""GitHub 讀取層。只有唯讀能力：⛔ 無任何 mutation 方法（寫入契約由 W1.8 `write` 另立）。

四類錯誤分類沿用既有資產：**未知錯誤⛔ 不得推論資源不存在**（機械錨＝tests/test_wfx_boundaries.py::
test_client_error_classification_never_infers_absence）。
runner 採 subprocess.run 的參數與回傳介面，測試以注入式固定／序列快照替身驗遠端變更行為。
"""
import json
import re
import subprocess
from urllib.parse import quote


class GhError(RuntimeError):
    """API 未完成；未知錯誤⛔ 不得推論資源不存在。"""


class NotFound(GhError):
    """API 明確回報不存在。"""


class PermissionDenied(GhError):
    """API 回報權限不足或憑證遭拒。"""


class TransportError(GhError):
    """傳輸失敗、限流或服務端暫時失敗。"""


class NotLoggedIn(GhError):
    """gh 尚未登入。"""


def _error(rc, payload, stderr):
    exc = _classified(rc, payload, stderr)
    if exc is not None:
        raise exc


def _classified(rc, payload, stderr):
    errors = payload.get('errors', []) if isinstance(payload, dict) else []
    if not rc and not errors:
        return None
    detail = stderr + '\n' + json.dumps(payload, ensure_ascii=False)
    lower = detail.lower()
    types = {e.get('type') for e in errors if isinstance(e, dict)}
    match = re.search(r'HTTP\s+(\d{3})', stderr)
    status = int(match[1]) if match else None
    if status is None and isinstance(payload, dict):
        candidate = str(payload.get('status', ''))
        status = int(candidate) if candidate.isdigit() else None
    if rc == 4 or (status is None and 'gh auth login' in lower):
        cls = NotLoggedIn
    elif (status == 429 or (status is not None and status >= 500)
          or 'RATE_LIMITED' in types or 'rate limit' in lower or 'secondary rate' in lower):
        cls = TransportError
    elif status in (401, 403) or types & {'FORBIDDEN', 'UNAUTHORIZED'}:
        cls = PermissionDenied
    elif status == 404 or types == {'NOT_FOUND'}:
        cls = NotFound
    elif status is None and not errors and any(s in lower for s in (
        'dial tcp', 'timeout', 'timed out', 'connection', 'network', 'tls', 'eof', 'no such host',
    )):
        cls = TransportError
    else:
        cls = GhError
    return cls(detail.strip())


ITEM_NODES = ['repository', 'issue', 'projectItems', 'nodes']


def _item_connection(rc, payload, stderr):
    """item 查詢的一頁：回 (connection, {節點序號: 該節點的例外})，只有它容忍部分成功。

    這個查詢會帶回同一張 Issue 在**其他** Project 的節點；那些節點讀不到，不該讓已讀到的目標跟著作廢，
    所以只有 path 指到單一節點的錯誤才記在該節點上，由 `facts.locate_item` 決定要不要停。
    其餘（限流、未登入、HTTP 錯誤、附不到這一頁任何節點、connection 不完整）照原類別直接停。
    訊息只帶頂層的 message／status 與各錯誤的 type／path／message：data 有其他 Project 的欄位值，
    不進訊息也不參與分類。
    """
    shown = {key: payload[key] for key in ('message', 'status') if key in payload}
    shown['errors'] = [{key: error.get(key) for key in ('type', 'path', 'message')}
                       if isinstance(error, dict) else {'path': None}
                       for error in payload.get('errors') or []]
    whole = _classified(rc, shown, stderr)
    issue = ((payload.get('data') or {}).get('repository') or {}).get('issue') or {}
    connection = issue.get('projectItems') or {}
    if whole is None:
        return connection, {}
    failed, count = {}, len(connection.get('nodes') or ())
    for error in shown['errors']:
        path = error['path']
        if not (isinstance(path, list) and path[:4] == ITEM_NODES and len(path) > 4
                and type(path[4]) is int and 0 <= path[4] < count):
            raise whole
        failed.setdefault(path[4], []).append(error)
    if (not failed or rc not in (0, 1) or 'status' in shown or re.search(r'HTTP\s+\d{3}', stderr)
            or isinstance(whole, (TransportError, NotLoggedIn)) or not connection.get('pageInfo')):
        raise whole
    return connection, {index: _classified(1, {'errors': own}, '') for index, own in failed.items()}


FIELD_VALUE_FRAGMENTS = (
    '... on ProjectV2ItemFieldTextValue{text}'
    '... on ProjectV2ItemFieldSingleSelectValue{name}'
    '... on ProjectV2ItemFieldDateValue{date}'
    '... on ProjectV2ItemFieldNumberValue{number}'
)


class GhClient:
    """唯讀 GitHub 介接；每次呼叫即時打 API，⛔ 不快取（wfx/rules/core/github.md §7）。"""

    def __init__(self, repo, *, runner=None, page_size=100):
        self.repo = '/'.join(quote(part, safe='') for part in repo.split('/'))
        self.runner = subprocess.run if runner is None else runner
        self.page_size = page_size

    def _request(self, endpoint, *, query=None, variables=None):
        rc, payload, stderr = self._send(endpoint, query=query, variables=variables)
        _error(rc, payload, stderr)
        return payload

    def _send(self, endpoint, *, query=None, variables=None):
        """回 (rc, payload, stderr)，不判斷 payload 內的錯誤；要不要停由呼叫端決定。"""
        args = ['gh', 'api', endpoint, '--method', 'POST' if query else 'GET']
        if query:
            args += ['-f', 'query=' + query]
            for key, value in (variables or {}).items():
                if value is not None:
                    args += ['-F' if isinstance(value, int) else '-f', f'{key}={value}']
        try:
            result = self.runner(args, capture_output=True, text=True, check=False, timeout=60)
        except (subprocess.TimeoutExpired, ConnectionError) as exc:
            raise TransportError(str(exc)) from exc
        except OSError as exc:
            raise GhError(str(exc)) from exc
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            _error(result.returncode, {}, result.stderr)
            raise GhError('gh 回傳非 JSON') from exc
        return result.returncode, payload, result.stderr

    def _rest(self, path):
        return self._request(f'repos/{self.repo}/{path}')

    def _pages(self, path, key=None):
        items, page = [], 1
        separator = '&' if '?' in path else '?'
        while True:
            data = self._rest(f'{path}{separator}per_page={self.page_size}&page={page}')
            batch = data[key] if key else data
            items.extend(batch)
            if len(batch) < self.page_size:
                return items
            page += 1

    def repository(self, slug):
        """stable ID（node_id）、full_name、default_branch（空 repo＝None）、viewer_permission。"""
        owner, _, name = slug.partition('/')
        query = ('query($owner:String!,$name:String!){repository(owner:$owner,name:$name){'
                 'id nameWithOwner defaultBranchRef{name} viewerPermission}}')
        repository = self._request('graphql', query=query,
                                   variables={'owner': owner, 'name': name})['data']['repository']
        if repository is None:
            raise GhError('GraphQL 未提供 repository；無法確定不存在')
        return {'node_id': repository['id'], 'full_name': repository['nameWithOwner'],
                'default_branch': (repository.get('defaultBranchRef') or {}).get('name'),
                'viewer_permission': repository.get('viewerPermission')}

    def issue(self, number):
        """Issue 的 body、state、留言則數與 `updatedAt`（＝貼留言的寫入基準；GraphQL 的 ISO-8601 逐字）。"""
        query = ('query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){'
                 'issue(number:$number){id number url state body updatedAt comments{totalCount}}}}')
        owner, _, name = self.repo.partition('/')
        return self._issue_of(self._request('graphql', query=query,
                                            variables={'owner': owner, 'name': name,
                                                       'number': number})['data'], number)

    def _issue_of(self, data, number):
        repository = data['repository']
        if repository is None:
            raise GhError('GraphQL 未提供 repository；無法確定不存在')
        issue = repository.get('issue')
        if issue is None:
            raise NotFound(f'issue #{number} 不存在於 {self.repo}')
        return issue

    def issue_comments(self, issue_id):
        """該 Issue 的**全部**留言，依遠端順序原樣回傳。

        ⛔ 不分類、⛔ 不篩「哪些算階段完成留言」——`github.md` §3 的四類是內容分類，CLI 判不得。
        """
        query = ('query($id:ID!,$size:Int!,$cursor:String){node(id:$id){... on Issue{'
                 'comments(first:$size,after:$cursor){nodes{url body}'
                 'pageInfo{hasNextPage endCursor}}}}}')
        return self._connection(query, {'id': issue_id, 'size': self.page_size}, 'comments')

    def issue_comment(self, comment_id):
        """單一則 issue 留言（REST）：原樣回傳，含 `body`、`html_url`、`issue_url`。

        只讀呼叫端指名的那一則；⛔ 不判它是不是「已核定規劃」——那是登記者（PM）的責任。
        """
        return self._rest(f'issues/comments/{int(comment_id)}')

    def associated_pull_requests(self, oid):
        """該 commit 的關聯 PR（`state`＋`baseRefName`）原樣回傳；篩 OPEN 由呼叫端做。

        以 SHA 查、⛔ 不以分支名查：detached checkout 與 `--sha` 都沒有分支名。
        查不到 commit＝NotFound，⛔ 不回空清單冒充「沒有 PR」。
        """
        query = ('query($owner:String!,$name:String!,$oid:GitObjectID!,$size:Int!,$cursor:String){'
                 'repository(owner:$owner,name:$name){object(oid:$oid){... on Commit{'
                 'associatedPullRequests(first:$size,after:$cursor)'
                 '{nodes{number state baseRefName}pageInfo{hasNextPage endCursor}}}}}}')
        owner, _, name = self.repo.partition('/')
        nodes, cursor, seen = [], None, set()
        while True:
            repository = self._request('graphql', query=query, variables={
                'owner': owner, 'name': name, 'oid': oid,
                'size': self.page_size, 'cursor': cursor})['data']['repository']
            if repository is None:
                raise GhError('GraphQL 未提供 repository；無法確定不存在')
            commit = repository.get('object')
            if commit is None:
                raise NotFound(f'{self.repo} 內⛔ 無 commit {oid}')
            connection = commit['associatedPullRequests']
            nodes.extend(connection['nodes'])
            info = connection['pageInfo']
            if not info['hasNextPage']:
                return nodes
            cursor = info['endCursor']
            if cursor is None or cursor in seen:
                raise GhError('GraphQL 分頁未前進；讀取未完成')
            seen.add(cursor)

    def ci_checks(self, sha):
        """checks 與舊式 status 原樣回傳；⛔ 不篩 required checks、⛔ 不判通過。"""
        ref = quote(sha, safe='')
        return {'check_runs': self._pages(f'commits/{ref}/check-runs', 'check_runs'),
                'statuses': self._pages(f'commits/{ref}/statuses')}

    def _connection(self, query, variables, field):
        def page(cursor):
            node = self._request('graphql', query=query,
                                 variables={**variables, 'cursor': cursor})['data']['node']
            if node is None:
                raise GhError('GraphQL 未提供資源；無法確定不存在')
            return node[field]
        return self._paged(page)

    @staticmethod
    def _paged(page):
        """`page(cursor)`＝該頁的 connection；cursor 沒前進＝GhError，⛔ 不當成讀完。"""
        nodes, cursor, seen = [], None, set()
        while True:
            connection = page(cursor)
            nodes.extend(connection['nodes'])
            info = connection['pageInfo']
            if not info['hasNextPage']:
                return nodes
            cursor = info['endCursor']
            if cursor is None or cursor in seen:
                raise GhError('GraphQL 分頁未前進；讀取未完成')
            seen.add(cursor)

    def project(self, owner, number):
        """Project 本體＋`viewerCanUpdate`。

        owner 不存在（`repositoryOwner=null`，gh rc 0、無 errors）＝NotFound；編號不存在由 GraphQL 回
        `NOT_FOUND`，`_error` 已判成 NotFound。owner 在、`projectV2` 卻為 null 又無 errors＝GhError
        （無法確定不存在，⛔ 不冒充）。
        """
        query = ('query($owner:String!,$number:Int!){repositoryOwner(login:$owner){'
                 '... on ProjectV2Owner{projectV2(number:$number){id title url viewerCanUpdate}}}}')
        data = self._request('graphql', query=query, variables={'owner': owner, 'number': number})
        repository_owner = data['data']['repositoryOwner']
        if repository_owner is None:
            raise NotFound(f'查無 owner {owner!r}：GraphQL repositoryOwner=null')
        project = repository_owner.get('projectV2')
        if project is None:
            raise GhError('GraphQL 未提供 Project；無法確定不存在')
        return project

    def project_field_names(self, project_id):
        """欄位名稱逐字（含內建），供呼叫端判定狀態欄實際落在 `Status` 還是 `狀態`。

        另帶 `id` 與 SingleSelect 的 `options`：那是**寫入時指名該欄與該選項**所需的識別，
        本方法仍是唯讀查詢（mutation 只住 wfx/gh/writes.py）。
        """
        query = ('query($id:ID!,$size:Int!,$cursor:String){node(id:$id){... on ProjectV2{'
                 'fields(first:$size,after:$cursor){nodes{... on ProjectV2FieldCommon{id name dataType}'
                 '... on ProjectV2SingleSelectField{options{id name}}}'
                 'pageInfo{hasNextPage endCursor}}}}}')
        return self._connection(query, {'id': project_id, 'size': self.page_size}, 'fields')

    def issue_project_items(self, number, field_names):
        """該 Issue 在各 Project 的 item（選哪一個由 `facts.locate_item` 依 Project id 決定）。

        每個 item 帶自己的 `updatedAt`（＝寫欄位的寫入基準）與逐名 fieldValue（缺值＝None）；
        平台回的空節點原樣保留成 None；讀不到的節點帶 `error`（typed 例外）與僅有的身分，都由選取端判斷。
        只查這一張 Issue，請求數不隨看板大小增加。
        `includeArchived:false` 必須明寫：平台預設會回封存 item，那會讓封存的卡變成可讀、可寫。
        """
        selections = '\n'.join(
            f'f{i}:fieldValueByName(name:{json.dumps(name, ensure_ascii=False)})'
            f'{{{FIELD_VALUE_FRAGMENTS}}}' for i, name in enumerate(field_names))
        query = ('query($owner:String!,$name:String!,$number:Int!,$size:Int!,$cursor:String){'
                 'repository(owner:$owner,name:$name){issue(number:$number){'
                 'projectItems(first:$size,after:$cursor,includeArchived:false){nodes{id updatedAt'
                 ' project{id} content{... on Issue{number repository{nameWithOwner}}}'
                 ' SELECTIONS}pageInfo{hasNextPage endCursor}}}}}').replace('SELECTIONS', selections)
        owner, _, name = self.repo.partition('/')

        def page(cursor):
            rc, payload, stderr = self._send('graphql', query=query, variables={
                'owner': owner, 'name': name, 'number': number,
                'size': self.page_size, 'cursor': cursor})
            connection, failed = _item_connection(rc, payload, stderr)
            if not connection:
                self._issue_of(payload['data'], number)     # repository／issue 為空各有自己的類別
                raise GhError('GraphQL 未提供 projectItems；無法確定沒有 item')
            nodes = []
            for index, node in enumerate(connection['nodes']):
                if index in failed:     # 欄位值不完整，只留身分；⛔ 不讓 null 冒充「未填」
                    node = {key: (node or {}).get(key) for key in ('id', 'project', 'content')}
                    node['error'] = failed[index]
                elif node is not None:
                    node['fieldValues'] = {field: node.pop(f'f{i}')
                                           for i, field in enumerate(field_names)}
                nodes.append(node)
            return {**connection, 'nodes': nodes}
        return self._paged(page)
