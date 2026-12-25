"""W1.6 驗收：brief 的四層注入、必要清單與模型資料載入。

驗收編號對應歷史規劃稿 VNEXT-PLAN-2026-09-21.md（已刪除，以 `git show 37c52cb:docs/research/VNEXT-PLAN-2026-09-21.md` 對照）的 E 表 W1.6 (1)–(10)。
第 4 層走與 `facts` 同一條唯讀 `wfx.gh`；本檔全部以注入式快照驗，零網路、零 mutation。
"""

import json
import re

import pytest

from wfx.core.errors import LayerMissing, MalformedInput, ValueNotInDomain
from wfx.core.layers import CORE_CONCEPTS, KINDS, UNKNOWN_MODEL_DATA
from wfx.gh.client import NotFound
from wfx.gh.task import UNKNOWN_CONCEPT, TaskData

from .conftest import TASK_ID
from .fakes import BODY, COMMENTS, FIELD_NAMES, FakeClient, FixedTaskSource, snapshot

MARKER = re.compile(r"^\[來源: (?P<kind>[a-z]+):(?P<path>[^#]+)#(?P<section>.+)\]$")
ROLES = ("需求方", "PM", "研究者", "規劃者", "執行者", "審核者")
STAGES = ("需求", "規劃", "執行", "審核", "結案")

# brief 自己的結構行；載入的規則與 Issue body 也用 `## `，因此只認這份清單裡的標題。
TOP_LEVEL = (
    "派工首屏", "核心概念現值", "必要清單", "Issue body 章節定位", "留言定位索引",
    "模型資料狀態", "專案政策來源", "適用 core 規則定位",
    "完整原文附錄", "適用規則", "使用者層", "專案層", "任務層",
    "相連任務定位", "相連任務原文", "規則取讀來源",
)


def section(out, title):
    lines = out.splitlines()
    start = next(i for i, l in enumerate(lines) if l in (f"## {title}", f"### {title}")) + 1
    end = len(lines)
    for index in range(start, len(lines)):
        head = lines[index].split(" ", 1)
        if head[0] in ("##", "###") and len(head) == 2 and head[1] in TOP_LEVEL:
            end = index
            break
    return "\n".join(lines[start:end])


def markers(out):
    return [MARKER.match(line) for line in out.splitlines() if line.startswith("[來源: ")]


# (1) 全部輸入不變時逐字穩定（同一份遠端讀取快照）
def test_same_inputs_produce_byte_identical_output(run_cli):
    client = FakeClient(snapshot())
    first = run_cli(client=client)
    second = run_cli(client=client)
    assert first == second
    assert first[0] == 0


# (2) 六個角色各產生不同必要清單
def test_each_role_gets_its_own_required_checklist(run_cli):
    lists = {}
    for role in ROLES:
        rc, out, _ = run_cli(role=role)
        assert rc == 0
        checklist = section(out, "必要清單")
        assert f"framework:roles/{role}.md#章節" in checklist
        lists[role] = checklist
    assert len(set(lists.values())) == len(ROLES)


def test_each_stage_loads_its_own_stage_document(run_cli):
    for stage in STAGES:
        rc, out, _ = run_cli(stage=stage)
        assert rc == 0
        if stage in ("執行", "結案"):
            assert f"framework:stages/{stage}.md#章節" in section(out, "必要清單")
        else:
            assert f"framework:stages/{stage}.md#" not in section(out, "適用規則")


# (3) 每段帶來源標記，且 kind 恰在四層內
def test_every_segment_is_marked_with_one_of_the_four_kinds(run_cli):
    rc, out, _ = run_cli()
    assert rc == 0
    found = markers(out)
    assert found and all(m is not None for m in found)
    assert {m.group("kind") for m in found} == set(KINDS)


# (4) --rules-root 指向另一個 checkout 時輸出隨之改變
def test_rules_root_selects_which_checkout_is_loaded(run_cli, tmp_path, rules_root):
    import shutil

    other = tmp_path / "other-checkout" / "rules"
    shutil.copytree(rules_root, other)
    doc = other / "roles" / "執行者.md"
    doc.write_text(doc.read_text(encoding="utf-8") + "\n## 7 · 另一個 checkout 才有的節\n內文\n",
                   encoding="utf-8")

    client = FakeClient(snapshot())
    _, baseline, _ = run_cli(client=client)
    _, changed, _ = run_cli("--rules-root", str(other), client=client)
    assert changed != baseline
    assert "7 · 另一個 checkout 才有的節" in changed


# (5) 缺任一必要層＝typed 失敗（rc=1），⛔ 不靜默略過
def test_missing_project_layer_is_a_typed_failure(run_cli, project_root):
    (project_root / ".wf" / "model-policy.md").unlink()
    rc, out, err = run_cli()
    assert (rc, out) == (1, "")
    assert "缺少必要層 project" in err


def test_missing_framework_document_is_a_typed_failure(run_cli, rules_root):
    (rules_root / "roles" / "執行者.md").unlink()
    rc, _, err = run_cli()
    assert rc == 1
    assert "缺少必要層 framework" in err and "roles/執行者.md" in err


def test_empty_issue_body_is_a_missing_task_layer(run_cli):
    rc, out, err = run_cli(snapshots=[snapshot(body="   ")])
    assert (rc, out) == (1, "")
    assert "缺少必要層 task" in err


def test_unreadable_task_layer_fails_loud_and_is_not_an_empty_brief(run_cli):
    class Missing(FakeClient):
        def issue(self, number):
            raise NotFound("issue #370 不存在於 o/r")

    rc, out, err = run_cli(client=Missing())
    assert (rc, out) == (1, "")
    assert "NotFound" in err


def test_missing_layers_raise_typed_errors(tmp_path):
    from wfx.core import layers

    with pytest.raises(LayerMissing) as missing:
        layers.project_layer(tmp_path / "nowhere")
    assert missing.value.kind == "project"

    with pytest.raises(LayerMissing) as missing:
        layers.task_layer(TaskData(TASK_ID, "  ", {c: "" for c in CORE_CONCEPTS}, ()))
    assert missing.value.kind == "task"


def test_task_layer_shape_errors_are_typed(tmp_path):
    from wfx.core import layers

    with pytest.raises(MalformedInput, match="缺核心概念"):
        layers.task_layer(TaskData(TASK_ID, "body", {"狀態": "待辦"}, ()))
    with pytest.raises(MalformedInput, match="必須是 object"):
        layers.task_layer(TaskData(TASK_ID, "body", [], ()))


# (6) 模型使用說明原樣呈現
def test_user_model_files_are_reproduced_verbatim(run_cli, user_root):
    usage = "# 模型使用說明\n家族 A 適合長脈絡。\n來源：需求方；最後確認時間：2026-09-21\n"
    user_root.mkdir(parents=True)
    (user_root / "model-usage.md").write_text(usage, encoding="utf-8")

    rc, out, _ = run_cli()
    assert rc == 0
    block = section(out, "使用者層")
    assert usage.strip("\n") in block
    assert "[來源: user:~/.wf/model-usage.md#全文]" in block
    assert UNKNOWN_MODEL_DATA not in block


# (7) 模型使用說明不存在時 unknown 且照常完成
def test_absent_user_model_files_are_unknown_and_do_not_block(run_cli, user_root):
    assert not user_root.exists()
    rc, out, err = run_cli()
    assert (rc, err) == (0, "")
    assert section(out, "使用者層").count(UNKNOWN_MODEL_DATA) == 1


# #524：舊版的 model-availability.md 不再是使用者層模型檔；殘留時與其他未明列檔一樣⛔ 不讀、⛔ 不附
def test_leftover_availability_file_is_not_read(run_cli, user_root):
    user_root.mkdir(parents=True)
    (user_root / "model-availability.md").write_text("# 可用性備註\n殘留檔哨兵524\n", encoding="utf-8")
    rc, out, err = run_cli()
    assert (rc, err) == (0, "")
    block = section(out, "使用者層")
    assert "[來源: user:~/.wf/model-usage.md#缺]" in block
    assert block.count(UNKNOWN_MODEL_DATA) == 1
    assert "殘留檔哨兵524" not in out
    assert "user:~/.wf/model-availability.md" not in out
    assert "- ~/.wf/model-availability.md：" not in out


# #524：殘留檔不是 UTF-8 也照常完成——證明是「不讀」，⛔ 不是「讀了不印」
@pytest.mark.parametrize("full", [True, False])
def test_leftover_non_utf8_availability_file_does_not_fail(run_cli, user_root, full):
    user_root.mkdir(parents=True)
    (user_root / "model-availability.md").write_bytes(b"\xff# x\n" + "內容\n".encode("utf-8"))
    rc, out, err = run_cli(full=full)
    assert (rc, err) == (0, "")
    assert "model-availability.md" not in out


class _TaskSourceMustNotBeRead:
    """被呼叫就失敗：證明本機層的讀檔錯誤在讀卡之前就報出、不需連網。"""

    def fetch(self, context):
        raise AssertionError("本機層讀檔失敗時⛔ 不該讀卡")

    def fetch_linked(self, body, spec):
        raise AssertionError("本機層讀檔失敗時⛔ 不該讀相連卡")


# 使用者層模型使用說明與專案層任一 *.md 不是 UTF-8：整體 typed 失敗，stderr 一行指出哪個檔，⛔ 不出 traceback
@pytest.mark.parametrize("layer, name", [
    ("user", "model-usage.md"),
    ("project", "model-policy.md"),
    ("project", "zz-bad.md"),
])
def test_non_utf8_local_layer_file_fails_with_one_line_naming_the_file(
        run_cli, user_root, project_root, tmp_path, layer, name):
    directory = user_root if layer == "user" else project_root / ".wf"
    display = f"~/.wf/{name}" if layer == "user" else f".wf/{name}"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_bytes(b"\xff# x\n" + "內容\n".encode("utf-8"))

    rc, out, err = run_cli(task_source=_TaskSourceMustNotBeRead())
    assert (rc, out) == (1, "")
    assert err.endswith("\n") and err.count("\n") == 1
    assert "Traceback" not in err
    assert err.startswith(f"MalformedInput: {display} ")
    assert "UTF-8" in err and "編碼讀取失敗" in err
    assert str(tmp_path) not in err


# 專案層檔名含會斷行的字元：訊息仍是一行，該字元以 escape 寫法出現；其餘字元（含中文）原樣
@pytest.mark.parametrize("name, shown", [
    ("zz-\npolicy.md", "zz-\\npolicy.md"),
    ("zz-\rpolicy.md", "zz-\\rpolicy.md"),
    ("zz-\x1bpolicy.md", "zz-\\x1bpolicy.md"),
    ("zz-\u2028政策.md", "zz-\\u2028政策.md"),
])
def test_non_utf8_project_file_with_line_breaking_name_stays_one_line(
        run_cli, project_root, tmp_path, name, shown):
    (project_root / ".wf" / name).write_bytes(b"\xff# x\n")

    rc, out, err = run_cli(task_source=_TaskSourceMustNotBeRead())
    assert (rc, out) == (1, "")
    assert err.endswith("\n") and len(err.splitlines()) == 1
    assert err.startswith(f"MalformedInput: .wf/{shown} 不是 UTF-8，編碼讀取失敗：")
    assert "Traceback" not in err and str(tmp_path) not in err


# (8) 第 4 層含已貼出的留言，原樣納入且⛔ 不解析、⛔ 不分類
def test_task_layer_carries_issue_body_fields_and_comments_verbatim(run_cli):
    rc, out, _ = run_cli()
    assert rc == 0
    block = section(out, "任務層")
    assert f"[來源: task:{TASK_ID}#issue-body]" in block
    assert "## 裁定紀錄" in block
    for line in ("狀態: 進行中", "階段: 執行", "owner: ruan6047", "期限: 2026-09-30", "Resource: "):
        assert line in block


def test_every_comment_is_carried_verbatim_and_never_classified(run_cli):
    """最新 15 則內的留言原樣納入；⛔ 不篩「哪些算階段完成留言」——四類是內容分類，CLI 判不得。"""
    rc, out, _ = run_cli()
    assert rc == 0
    block = section(out, "任務層")
    for index, comment in enumerate(COMMENTS, start=1):
        assert f"[來源: task:{TASK_ID}#comment-{index}]" in block
        assert f"url: {comment['url']}" in block
        assert comment["body"].strip("\n") in block
    assert block.index(COMMENTS[0]["body"].strip("\n")) < block.index(COMMENTS[1]["body"].strip("\n"))


# (8b) 附錄只附 Issue body 引用到的留言與最新 15 則的全文；其餘只在首屏索引，整則不附、⛔ 不截斷
def test_appendix_carries_body_referenced_and_recent_comments_only(run_cli):
    from wfx.verbs.brief import COMMENT_LIMIT, OMITTED_COMMENTS_NOTE

    many = tuple({"url": f"https://example.invalid/c{i}", "body": f"## 第 {i} 則\n內文 {i}\n"}
                 for i in range(1, 31))
    body = BODY.replace("內容 裁定紀錄",
                        "- 規劃階段完成卡：https://example.invalid/c2\n- 需求方裁定：https://example.invalid/c7")
    rc, out, _ = run_cli(snapshots=[snapshot(body=body, comments=many)])
    assert rc == 0
    block = section(out, "任務層") + "\n"
    carried = {2, 7} | set(range(31 - COMMENT_LIMIT, 31))
    for i in range(1, 31):
        assert (f"[來源: task:{TASK_ID}#comment-{i}]" in block) == (i in carried), i
        assert (f"內文 {i}\n" in block) == (i in carried), i
    assert OMITTED_COMMENTS_NOTE.format(n=30 - len(carried)) in block
    # 首屏索引仍逐則列出（`--full` 不設上限）；判準只有 url 字面與位置，⛔ 不看標題字樣
    assert section(out, "留言定位索引").count("｜https://example.invalid/c") == 30
    assert "## 第 1 則" not in block
    # 都附得下時沒有未附說明
    _, out, _ = run_cli()
    assert "則留言未附全文" not in out


def test_omitted_comments_note_survives_omit_user_layer(run_cli):
    from wfx.core.render import split_output
    from wfx.verbs.brief import OMITTED_APPENDIX_NOTE, OMITTED_COMMENTS_NOTE

    many = tuple({"url": f"https://example.invalid/c{i}", "body": f"## 第 {i} 則\n內文 {i}\n"}
                 for i in range(1, 31))
    rc, out, err = run_cli("--omit-user-layer", snapshots=[snapshot(comments=many)])
    assert (rc, err) == (0, "")
    first, appendix = split_output(out)
    assert "### 使用者層" not in appendix and OMITTED_APPENDIX_NOTE in appendix
    assert OMITTED_COMMENTS_NOTE.format(n=15) in appendix
    assert first.count("｜https://example.invalid/c") == 30
    padded = appendix + "\n"
    assert all(f"內文 {i}\n" in padded for i in range(16, 31))
    assert not any(f"內文 {i}\n" in padded for i in range(1, 16))


def test_carried_comments_is_url_and_position_only():
    from wfx.core.layers import carried_comments

    comments = tuple((f"https://example.invalid/c{i}", f"## 需求方裁定 {i}\n") for i in range(1, 6))
    fields = {c: "" for c in CORE_CONCEPTS}
    data = TaskData(TASK_ID, "引用 https://example.invalid/c1 一次", fields, comments)
    assert carried_comments(data, 2) == [1, 4, 5]
    assert carried_comments(data, None) == [1, 2, 3, 4, 5]
    assert carried_comments(data, 0) == [1]
    no_url = TaskData(TASK_ID, "body", fields, (("", "x"), ("", "y")))
    assert carried_comments(no_url, 1) == [2]


# (9) 待辦與進行中兩種輸入都能正常呈現
@pytest.mark.parametrize("status", ["待辦", "進行中"])
def test_both_status_inputs_render(run_cli, status):
    rc, out, _ = run_cli(snapshots=[snapshot(status=status)])
    assert rc == 0
    assert f"狀態: {status}" in section(out, "任務層")


# (10) 零網路呼叫至模型 provider：注入 TaskSource＋阻斷 socket 與 subprocess
def test_brief_succeeds_with_the_provider_path_blocked(run_cli, monkeypatch):
    import socket
    import subprocess

    def blocked(*args, **kwargs):
        raise AssertionError("brief ⛔ 不得連線或起子行程")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(subprocess, "run", blocked)
    rc, out, _ = run_cli(task_source=FixedTaskSource(TASK_ID, comments=[("", "一則留言")]))
    assert rc == 0
    assert out.startswith("# brief\n")
    assert "一則留言" in section(out, "任務層")


# Project 未設定／該卡尚⛔ 無 item：七概念印 unknown，rc=0（⛔ 不 typed fail）
def test_project_not_configured_renders_seven_unknown_concepts(run_cli, tmp_path):
    root = tmp_path / "no-project"
    (root / ".wf").mkdir(parents=True)
    (root / ".wf" / "model-policy.md").write_text("# 專案層政策\n", encoding="utf-8")
    (root / ".wf" / "config.json").write_text(json.dumps({"project": None}), encoding="utf-8")
    rc, out, _ = run_cli(project=root)
    assert rc == 0
    block = section(out, "任務層")
    assert block.count(UNKNOWN_CONCEPT) == len(CORE_CONCEPTS)


def test_card_without_a_project_item_renders_seven_unknown_concepts(run_cli):
    rc, out, _ = run_cli(snapshots=[snapshot(item=False)])
    assert rc == 0
    assert section(out, "任務層").count(UNKNOWN_CONCEPT) == len(CORE_CONCEPTS)


# 第八個平台欄位：原樣忽略、只呈現七概念、rc=0（⛔ 不當成新增核心概念而拒收整份 brief）
def test_extra_platform_field_is_ignored_and_never_rejected(run_cli):
    rc, out, err = run_cli(snapshots=[snapshot(field_names=FIELD_NAMES + ("級別",))])
    assert (rc, err) == (0, "")
    block = section(out, "任務層")
    assert "級別" not in block and "T1" not in block
    concepts = section(out, "任務層").split("#核心概念]\n", 1)[1]
    assert [line.split(":")[0] for line in concepts.splitlines() if line.strip()][:7] == list(CORE_CONCEPTS)


# 值域：角色與階段的唯一居所是 values.md，訊息只談值域
def test_role_outside_the_domain_is_rejected(run_cli):
    rc, _, err = run_cli(role="owner")
    assert rc == 1
    assert "不在值域內" in err


def test_domain_comes_from_values_md_not_from_code(rules_root):
    from wfx.core import values

    doc = rules_root / "core" / "values.md"
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(
            "| 角色（6） | 需求方／PM／研究者／規劃者／執行者／審核者 |",
            "| 角色（6） | 需求方／PM |",
        ),
        encoding="utf-8",
    )
    assert values.domain(rules_root, "角色") == ("需求方", "PM")
    with pytest.raises(ValueNotInDomain):
        values.check(rules_root, "角色", "執行者")


# 公開契約：brief 恰三個必填旗標＋--rules-root＋--full（#434，預設關）＋--omit-user-layer（#440，預設關），
# ⛔ 無 --task-snapshot
def test_public_flags_are_exactly_the_contract(run_cli):
    from wfx.verbs.brief import parse_args

    args = parse_args(["--task", TASK_ID, "--role", "執行者", "--stage", "執行"])
    assert vars(args) == {"task": TASK_ID, "role": "執行者", "stage": "執行", "rules_root": None,
                          "full": False, "omit_user_layer": False}
    assert parse_args(["--task", TASK_ID, "--role", "執行者", "--stage", "執行", "--full"]).full is True
    with pytest.raises(SystemExit) as exit_code:      # 用法錯＝rc=2，與 typed 錯（rc=1）可區分
        parse_args(["--task", TASK_ID, "--role", "執行者", "--stage", "執行",
                    "--task-snapshot", "x.json"])
    assert exit_code.value.code == 2

# #459：工具經驗與模型資料分開；不因工具存在抹掉缺模型的 unknown。
def test_optional_tool_document_is_loaded_once_with_model_unknown(run_cli, user_root):
    user_root.mkdir(parents=True)
    text = '# 工具經驗\n工具來源哨兵459\n'
    (user_root / 'tool-usage.md').write_text(text, encoding='utf-8')
    (user_root / 'not-loaded.md').write_text('第四檔禁止讀入459', encoding='utf-8')
    rc, out, err = run_cli()
    assert (rc, err) == (0, '')
    assert out.count('[來源: user:~/.wf/tool-usage.md#全文]') == 1
    assert out.count(text.strip('\n')) == 1
    assert '- ~/.wf/model-usage.md：使用者層模型資料：unknown' in out
    assert 'model-availability.md' not in out
    assert '- ~/.wf/tool-usage.md：在（2 非空行，全文在 `--full` 附錄）' in out
    assert '第四檔禁止讀入459' not in out


# #566 B11：有界輸出沒有附錄；兩個明列檔的狀態列在預設與 `--full` 用同一個說法。
@pytest.mark.parametrize('full', [False, True])
def test_user_status_lines_point_to_full_appendix_in_both_modes(run_cli, user_root, full):
    user_root.mkdir(parents=True)
    (user_root / 'model-usage.md').write_text('# 模型\n模型哨兵566\n', encoding='utf-8')
    (user_root / 'tool-usage.md').write_text('# 工具\n工具哨兵566\n', encoding='utf-8')
    rc, out, err = run_cli(full=full)
    assert (rc, err) == (0, '')
    assert '- ~/.wf/model-usage.md：在（2 非空行，全文在 `--full` 附錄）' in out
    assert '- ~/.wf/tool-usage.md：在（2 非空行，全文在 `--full` 附錄）' in out
    assert '全文見附錄' not in out


def test_optional_tool_absence_is_not_another_model_unknown(run_cli):
    rc, out, err = run_cli()
    assert (rc, err) == (0, '')
    assert '- ~/.wf/tool-usage.md：未提供（選用）' in out
    assert '[來源: user:~/.wf/tool-usage.md#缺]' not in out


@pytest.mark.parametrize('shape', ['directory', 'bad-utf8'])
def test_invalid_tool_file_reports_the_exact_source(run_cli, user_root, shape):
    user_root.mkdir(parents=True)
    p = user_root / 'tool-usage.md'
    if shape == 'directory':
        p.mkdir()
    else:
        p.write_bytes(b'\xff')
    rc, out, err = run_cli()
    assert rc == 1 and out == ''
    assert '~/.wf/tool-usage.md' in err
    assert 'Traceback' not in err


def test_unreadable_tool_document_is_not_silently_missing(run_cli, user_root, monkeypatch):
    from pathlib import Path
    user_root.mkdir(parents=True)
    tool = user_root / 'tool-usage.md'
    tool.write_text('有內容', encoding='utf-8')
    read = Path.read_text
    def denied(path, *args, **kwargs):
        if path == tool:
            raise PermissionError('simulated permission denied')
        return read(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', denied)
    rc, out, err = run_cli()
    assert rc == 1 and out == ''
    assert '~/.wf/tool-usage.md' in err
    assert 'Traceback' not in err


@pytest.mark.parametrize("marker", ("directory", "file", None))
def test_brief_reads_shared_policy_within_nearest_boundary(run_cli, project_root, marker):
    if marker:
        boundary = project_root.parent
        git_marker = boundary / ".git"
        if marker == "directory":
            git_marker.mkdir()
        else:
            git_marker.write_text("gitdir: fixture\n", encoding="utf-8")
    else:
        boundary = project_root
    shared = boundary / "shared-policy"
    shared.write_text("合成共享政策", encoding="utf-8")
    (project_root / ".wf" / "shared.md").symlink_to(shared)
    rc, out, err = run_cli("--omit-user-layer", task_source=FixedTaskSource(TASK_ID))
    assert (rc, err) == (0, "")
    assert "[來源: project:.wf/shared.md#全文]\n合成共享政策" in out


@pytest.mark.parametrize("kind", ("outside", "broken", "cycle", "directory", "fifo", "permission"))
def test_brief_rejects_unreadable_policy_before_rendering(
        run_cli, project_root, tmp_path, monkeypatch, kind):
    import os
    from pathlib import Path

    (project_root / ".git").mkdir()
    (tmp_path / ".git").mkdir()  # 巢狀儲存庫取最近的標記
    candidate = project_root / ".wf" / "驗證\n政策.md"
    if kind == "outside":
        outside = tmp_path / "external-policy"
        outside.write_text("SYNTHETIC_POLICY_MARKER", encoding="utf-8")
        candidate.symlink_to(outside)
    elif kind == "broken":
        candidate.symlink_to(project_root / "missing")
    elif kind == "cycle":
        candidate.symlink_to(candidate)
    elif kind == "directory":
        candidate.mkdir()
    elif kind == "fifo":
        os.mkfifo(candidate)
    else:
        candidate.touch()
        read = Path.read_text

        def read_text(path, *args, **kwargs):
            if path == candidate:
                raise PermissionError("SYNTHETIC_POLICY_MARKER")
            return read(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", read_text)
    rc, out, err = run_cli("--omit-user-layer")
    assert (rc, out) == (1, "")
    assert err.startswith(r"MalformedInput: .wf/驗證\n政策.md ") and len(err.splitlines()) == 1
    assert all(word not in err for word in ("Traceback", str(tmp_path), "SYNTHETIC_POLICY_MARKER"))


def test_brief_rejects_external_policy_directory_before_reading_config(run_cli, tmp_path):
    project = tmp_path / "isolated"
    project.mkdir()
    directory = tmp_path / "elsewhere"
    directory.mkdir()
    # 外部設定若被載入，會先得到 ConfigError。
    (directory / "config.json").write_text("SYNTHETIC_CONFIG_MARKER", encoding="utf-8")
    (project / ".wf").symlink_to(directory, target_is_directory=True)
    rc, out, err = run_cli("--omit-user-layer", project=project)
    assert (rc, out) == (1, "")
    assert err.startswith("MalformedInput: .wf 越出")
    assert all(word not in err for word in ("Traceback", str(tmp_path), "SYNTHETIC_CONFIG_MARKER"))


# #595 B1：model-usage.md 與 tool-usage.md 走同一條讀檔規則；data（附錄）與 index（首屏）各自都要擋。
def _model_readers():
    from wfx.core import layers
    return (layers.user_model_data, layers.user_model_index)


@pytest.mark.parametrize("reader", (0, 1), ids=("data", "index"))
@pytest.mark.parametrize("shape", ("outside", "broken", "directory", "permission", "bad-utf8"))
def test_invalid_model_file_is_typed_and_never_reported_as_unknown(
        user_root, tmp_path, monkeypatch, reader, shape):
    from pathlib import Path
    user_root.mkdir(parents=True)
    model = user_root / "model-usage.md"
    if shape == "outside":
        outside = tmp_path / "outside.md"
        outside.write_text("SYNTHETIC_MODEL_MARKER", encoding="utf-8")
        model.symlink_to(outside)
    elif shape == "broken":
        model.symlink_to(user_root / "missing.md")
    elif shape == "directory":
        model.mkdir()
    elif shape == "bad-utf8":
        model.write_bytes(b"\xff")
    else:
        model.write_text("有內容", encoding="utf-8")
        read = Path.read_text

        def denied(path, *args, **kwargs):
            if path == model:
                raise PermissionError(13, "SYNTHETIC_MODEL_MARKER", str(path))
            return read(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", denied)
    with pytest.raises(MalformedInput) as caught:
        _model_readers()[reader](user_root)
    message = str(caught.value)
    assert message.startswith("~/.wf/model-usage.md ") and len(message.splitlines()) == 1
    assert str(tmp_path) not in message and "SYNTHETIC_MODEL_MARKER" not in message


@pytest.mark.parametrize("full", (True, False))
def test_invalid_model_file_stops_brief_before_reading_the_card(run_cli, user_root, tmp_path, full):
    user_root.mkdir(parents=True)
    (user_root / "model-usage.md").mkdir()
    client = FakeClient()
    rc, out, err = run_cli(client=client, full=full)
    assert (rc, out, client.reads) == (1, "", 0)
    assert err.startswith("MalformedInput: ~/.wf/model-usage.md ") and str(tmp_path) not in err


@pytest.mark.parametrize("shape", ("inner-link", "root-link"))
def test_links_inside_the_user_layer_are_still_read(run_cli, user_root, tmp_path, shape):
    """收緊的界線：使用者層內部互連、`~/.wf` 本身是 symlink 都照常可讀。"""
    if shape == "inner-link":
        user_root.mkdir(parents=True)
        (user_root / "real.md").write_text("模型哨兵595", encoding="utf-8")
        (user_root / "model-usage.md").symlink_to(user_root / "real.md")
    else:
        real = tmp_path / "dotfiles"
        real.mkdir()
        (real / "model-usage.md").write_text("模型哨兵595", encoding="utf-8")
        user_root.symlink_to(real, target_is_directory=True)
    rc, out, err = run_cli()
    assert (rc, err) == (0, "")
    assert "[來源: user:~/.wf/model-usage.md#全文]\n模型哨兵595" in out
    assert "- ~/.wf/model-usage.md：在（1 非空行，全文在 `--full` 附錄）" in out


def test_omit_user_layer_never_touches_an_invalid_model_file(run_cli, user_root):
    user_root.mkdir(parents=True)
    (user_root / "model-usage.md").mkdir()
    rc, _, err = run_cli("--omit-user-layer")
    assert (rc, err) == (0, "")


# #595 B5：Project 缺狀態欄只讓該概念變 unknown；兩個狀態欄並存仍整份擋下。
NO_STATUS = ("Title", "階段", "owner", "風險", "緊急性", "期限", "Resource")


def test_absent_status_field_is_unknown_in_brief(run_cli):
    rc, out, err = run_cli(snapshots=(snapshot(field_names=NO_STATUS),))
    assert (rc, err) == (0, "")
    assert "狀態: unknown（Project ⛔ 無此欄，或該卡⛔ 無 item）\n階段: 執行\nowner: ruan6047\n" in out


def test_two_status_fields_still_stop_brief(run_cli):
    rc, out, err = run_cli(snapshots=(snapshot(field_names=NO_STATUS + ("Status", "狀態")),))
    assert (rc, out) == (1, "") and err.startswith("TargetError: 狀態欄不唯一")
