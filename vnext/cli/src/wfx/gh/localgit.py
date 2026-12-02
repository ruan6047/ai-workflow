"""本機 git 的另外兩組唯讀事實：`merge-tree` 與 remote 身分。

`merge-tree` 的 rc 由呼叫端印，⛔ 不擋、⛔ 不重新定義其語意。repo 的 `.git/objects` 零寫入：
merge 產物只落在暫存目錄，結束即刪。
remote 事實只供 resolved repository 取源（gh/target.py），⛔ 不進 facts 輸出——
worktree 路徑因機器而異，印出來會讓「同一 SHA 的本機事實逐字相同」不成立。
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import tempfile

from wfx.core.paths import nearest_git_root


class LocalGitUnavailable(RuntimeError):
    """本機 repo 不可用、git 未能執行或 merge-tree 自身失敗；呼叫端印，⛔ 不當成無衝突。"""


@dataclass(frozen=True)
class RemoteFact:
    name: str
    fetch_url: str
    is_upstream_of_current: bool


def merge_tree(base, head, *, root='.', runner=None):
    """回傳 rc：0＝可合併、1＝有衝突（git merge-tree 的既有語意）。

    repo 的 `.git/objects` 零寫入：`--write-tree` 照跑，但子行程的 `GIT_OBJECT_DIRECTORY` 指向暫存目錄、
    repo 的 objects 只當 alternates 讀；merge 產物只落在暫存目錄，結束即刪。
    ⛔ 不用 `--quiet`：它要 git ≥ 2.50，且上游明寫只是「avoid (not prevent)」寫入。
    """
    runner = subprocess.run if runner is None else runner
    objects = _run(runner, ['git', '-C', str(root), 'rev-parse', '--path-format=absolute',
                            '--git-path', 'objects'])
    if objects.returncode != 0:
        raise LocalGitUnavailable((objects.stderr or '').strip() or f'rc={objects.returncode}')
    try:
        with tempfile.TemporaryDirectory(prefix='wfx-merge-tree-') as scratch:
            env = dict(os.environ)
            alternates = [objects.stdout.strip()]
            if env.get('GIT_ALTERNATE_OBJECT_DIRECTORIES'):
                alternates.append(env['GIT_ALTERNATE_OBJECT_DIRECTORIES'])
            env['GIT_OBJECT_DIRECTORY'] = scratch
            env['GIT_ALTERNATE_OBJECT_DIRECTORIES'] = os.pathsep.join(alternates)
            result = _run(runner, ['git', '-C', str(root), 'merge-tree', '--write-tree',
                                   str(base), str(head)], env=env)
    except OSError as exc:   # 暫存目錄建不起來或刪不掉＝本機環境問題，⛔ 不當成無衝突
        raise LocalGitUnavailable(f'暫存 object 目錄：{exc}') from exc
    if result.returncode not in (0, 1):
        raise LocalGitUnavailable((result.stderr or '').strip() or f'rc={result.returncode}')
    return result.returncode


def _run(runner, args, **kwargs):
    try:
        return runner(args, capture_output=True, text=True, check=False, timeout=60, **kwargs)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as exc:
        raise LocalGitUnavailable(str(exc)) from exc


# 只認 Git 在 C locale 的工作樹探索缺席診斷（走到根目錄或檔案系統邊界）。
_NO_REPOSITORY = re.compile(
    r'fatal: not a git repository \(or any of the parent directories\): \.git'
    r'|fatal: not a git repository \(or any parent up to mount point [^\n]+\)\n'
    r'Stopping at filesystem boundary \(GIT_DISCOVERY_ACROSS_FILESYSTEM not set\)\.')


def remote_facts(root, *, runner=None):
    """成功查到的 remote；只有確定在 repository 外才回 None，其他失敗保留診斷。"""
    runner = subprocess.run if runner is None else runner
    env = {**os.environ, 'LC_ALL': 'C'}

    def out(*args):
        command = 'git ' + ' '.join(args)
        try:
            result = _run(runner, ('git', '-C', str(root), *args), env=env)
        except LocalGitUnavailable as exc:
            raise LocalGitUnavailable(f'{command}：{exc}') from exc
        if result.returncode == 0:
            return result.stdout.strip()
        diagnostic = (result.stderr or '').strip()
        failure = f'{command} rc={result.returncode}：{diagnostic}'
        if (args == ('rev-parse', '--git-dir') and result.returncode == 128
                and _NO_REPOSITORY.fullmatch(diagnostic)
                and not any(key in env for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR'))):
            try:
                if nearest_git_root(Path(root).resolve(strict=True)) is None:
                    return None
            except OSError as exc:
                raise LocalGitUnavailable(f'{failure}；.git 標記：{type(exc).__name__}') from exc
        if (args == ('symbolic-ref', '--quiet', 'HEAD') and result.returncode == 1
                and not diagnostic and not result.stdout.strip()):
            return None  # detached HEAD
        raise LocalGitUnavailable(failure)

    if out('rev-parse', '--git-dir') is None:
        return None
    ref = out('symbolic-ref', '--quiet', 'HEAD')
    upstream = out('for-each-ref', '--format=%(upstream:remotename)', ref) if ref else None
    return tuple(RemoteFact(name, out('remote', 'get-url', name), name == upstream)
                 for name in out('remote').splitlines())
