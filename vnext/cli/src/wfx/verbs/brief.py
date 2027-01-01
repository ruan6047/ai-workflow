"""`brief --task <id> --role <r> --stage <s> [--rules-root <p>] [--full] [--omit-user-layer]`：四層來源、立即契約與模型資料。

預設輸出＝有界首屏＋一行指標（#434）：`## 派工首屏` 只由機械資料組成，資料驅動的索引清單超出
上限時依位置只列一部分並印省略數，每列（與任務識別）escape 成恰一個實體行，總量受硬性上限約束（數字與性質的定義居所＝`rules/core/flow.md`「交付資料量」，
由 `tests/test_brief_bounded.py` 釘住）；⛔ 無附錄。`--full`＝首屏索引不設上限，後接 `## 完整原文附錄`＝
選入的立即契約與其餘層原文逐字、順序固定、同一來源只出現一次，邊界可機械定位（`render.split_output`）。附錄的任務層只附
Issue body 引用到的留言與最新 `COMMENT_LIMIT` 則的全文（`layers.carried_comments`：url 字面與位置，⛔ 不分類），
其餘留言只在索引、整則不附（區塊說明印出未附則數）。兩種輸出都⛔ 無摘要、⛔ 不截斷任何一則原文、
⛔ 不以 rc≠0 擋行數。兩種輸出讀同一組來源，typed 失敗也相同。

⛔ 不判內容品質、⛔ 不選模型、⛔ 不呼叫 AI、⛔ 不查額度、⛔ 不判備註是否過期、
⛔ 不解析散文語意、⛔ 不判退回是否合法、⛔ 不認識「工作包」。
第 4 層走與 `facts` 同一條唯讀 `wfx.gh`；`task_source` 是**內部**注入點（測試用固定快照），
⛔ 不是公開旗標。全域 `--project-root` 由入口的前綴迴圈消耗。

`--omit-user-layer`（#440，預設關）：省略使用者層——`~/.wf/` 三個明列檔⛔ 不讀、附錄⛔ 無 `### 使用者層` 區塊、
首屏「模型資料狀態」換成一行固定說明，`--full` 的 `### 模組文件定位` 改印文件識別與取得方式；其餘區塊、順序、
來源標記與內容逐字不變。不帶時程式路徑與輸出不變。
旗標只描述輸出內容，何時加由呼叫端決定（`rules/roles/PM.md` §3），CLI ⛔ 不判目的地。

`### 模組文件定位`（#509，只在 `--full`）：本階段已注入的模組短文有 `wfx/docs/*.md` 字面引用才出現，
`brief` 只定位、⛔ 不注入文件內容。不帶 `--omit-user-layer` 印實際路徑，這是輸出唯一會帶絕對路徑的區塊
（`layers.module_doc_index`）；帶了⛔ 不解析路徑。

相連任務（`core/github.md` §1 選用章節）：帶入角色與帶入章節都從規則樹抽出，程式碼⛔ 不內建角色值。
角色不在帶入角色內時**在讀相連卡之前**就分流——零相連讀取、零相連區塊，輸出與未登記相同。
"""
from __future__ import annotations

import argparse
from pathlib import Path

from wfx.core import layers, rules, values
from wfx.core.errors import MalformedInput
from wfx.core.context import Context, RulesSource, load_config
from wfx.core.render import Block, render
from wfx.core.rules import default_rules_root
from wfx.gh.task import GhTaskSource

USAGE = ('wfx [--project-root <p>] brief --task <id> --role <r> --stage <s> [--rules-root <p>] [--full]'
         ' [--omit-user-layer]')


def parse_args(argv):
    parser = argparse.ArgumentParser(prog='wfx brief', usage=USAGE, add_help=True)
    parser.add_argument('--task', required=True, help='不透明任務識別（核心⛔ 不理解其格式）')
    parser.add_argument('--role', required=True, help='角色六值之一，見 rules/core/values.md')
    parser.add_argument('--stage', required=True, help='階段五值之一，見 rules/core/values.md')
    parser.add_argument('--rules-root', type=Path, default=None,
                        help='第 1 層：規則來源，指向含 core/ 的 rules/ 目錄本身（⛔ 不是 checkout 根目錄）')
    parser.add_argument('--full', action='store_true',
                        help='完整輸出：首屏索引不設上限＋完整原文附錄（預設只印有界首屏與一行指標）')
    parser.add_argument('--omit-user-layer', action='store_true',
                        help='省略使用者層：不讀也不附 ~/.wf/ 的原文（預設附上）；`--full` 的模組文件定位不附本機路徑')
    return parser.parse_args(argv)


FIRST_SCREEN_NOTE = (
    '首屏提供定位；下方附錄逐字附本次立即契約，其餘詳則按明示觸發從同來源取讀。'
)
BOUNDED_NOTE = (
    '首屏提供定位；立即契約原文在 `--full` 附錄，條件詳則按需取讀同來源。'
)
FULL_POINTER = '完整原文附錄未印出（本輸出只有有界首屏）：立即契約及其餘三層原文與完整索引，在同一指令加 `--full` 取得。'
APPENDIX_NOTE = '立即契約與其餘三層原文逐字保留、順序固定，同一來源只出現一次；留言只附 Issue body 引用者與最新幾則的全文。'
# `--omit-user-layer` 時的結構說明：⛔ 不得與實際內容（只有三層）矛盾
OMITTED_FULL_POINTER = ('完整原文附錄未印出（本輸出只有有界首屏）：立即契約、專案與任務原文及完整索引，'
                        '在同一指令加 `--full` 取得。')
OMITTED_APPENDIX_NOTE = ('立即契約、專案與任務原文逐字保留、順序固定，同一來源只出現一次；'
                         '使用者層以 `--omit-user-layer` 省略；留言只附 Issue body 引用者與最新幾則的全文。')
# 附錄任務層未附全文的留言：一行結構說明（⛔ 不是來源內容），告訴接手者怎麼拿到
OMITTED_COMMENTS_NOTE = ('較早的 {n} 則留言未附全文（首屏索引仍逐則列出）；需要其全文時，由 PM 在派工點名該則，'
                         '或在 Issue body 引用該則留言的 url 即自動附上。')

# `--full` 首屏的 `### 模組文件定位`。⛔ 不注入文件內容；`MODULE_DOC_NOTE` 以外是帶 `--omit-user-layer` 時的說明，⛔ 不含本機路徑。
MODULE_DOC_TITLE = '模組文件定位'
MODULE_DOC_NOTE = '模組短文引用的套件文件不在採用專案內，實際位置如下；brief 只定位、⛔ 不注入內容。讀不到時回報 PM。'
MODULE_DOC_PACKAGE_NOTE = ('這些檔隨 {distribution} 套件（版本 {version}）出貨，不在採用專案內；本輸出不附本機路徑。'
                           '取得方式：環境裝有該套件時，用同一環境的 Python 以 importlib.resources 讀 files("wfx") '
                           '下的 docs/<檔名>；候選依派工 head SHA／自足包取得同源文件。讀不到時回報 PM。')
MODULE_DOC_OVERRIDE_NOTE = ('本次規則來源是 `--rules-root` 覆寫，這些檔在該 rules/ 目錄同層的 docs/<檔名>，不在採用專案內；'
                            '本輸出不附本機路徑，也不給版本網址。讀不到時回報 PM。')

# 預設輸出的首屏索引上限（依位置保留，超出印省略數；`--full` 一律不設上限）。只限資料驅動的清單：
# 留言、Issue body 五章節以外的標題、`.wf/*.md`、相連任務登記。規則樹決定的清單（必要清單、core 節錨、
# 啟用模組）由框架版本決定長度、不在此列。總量上限（flow.md「交付資料量」）由測試在極端輸入下釘住；規則樹變大使其轉紅
# 是設計壓力，由該次框架變更處理，⛔ 不在此預放寬。
# `COMMENT_LIMIT` 同時是附錄任務層附全文的「最新 K 則」（`layers.carried_comments`；數字的居所就是這裡，
# `vnext/cli/README.md` 照抄，`rules/core/boundaries.md` §1 只說「最新幾則」）：首屏索引與附錄全文用同一個 K，兩邊才對得上。
COMMENT_LIMIT = 15        # 最新的 K 則
EXTRA_SECTION_LIMIT = 5   # 最先的 K 個
POLICY_LIMIT = 8          # 檔名序最先的 K 份
LINKED_LIMIT = 8          # 登記序最先的 K 筆


def linked_spec(rules_root):
    """`core/github.md` §1 的相連任務登記規則；帶入角色每值都須在 values.md 的角色值域內。

    不論當前角色都驗：規則樹寫錯在任何角色都 typed 失敗，⛔ 不靜默變成「永遠不帶」。
    """
    spec = rules.linked_task_spec(rules_root)
    allowed = values.domain(rules_root, '角色')
    stray = [role for role in spec.roles if role not in allowed]
    if stray:
        raise MalformedInput(f"framework:core/github.md 的「帶入角色」不在角色值域內：{'、'.join(stray)}")
    return spec


def module_doc_block(source, refs, omit_user_layer) -> Block:
    """首屏 `### 模組文件定位`；帶 `--omit-user-layer` 時規則目錄⛔ 不傳進 `layers`，路徑無從解析。"""
    if not omit_user_layer:
        return Block(MODULE_DOC_TITLE, [layers.module_doc_index(refs, source.root)], level=3,
                     note=MODULE_DOC_NOTE)
    note = MODULE_DOC_OVERRIDE_NOTE
    if not source.override:
        version = rules.package_version()
        note = MODULE_DOC_PACKAGE_NOTE.format(
            distribution=rules.DISTRIBUTION, version=version)
    return Block(MODULE_DOC_TITLE, [layers.module_doc_index(refs, None)], level=3, note=note)


def rules_source_segment(source, fallbacks):
    origin = ('本次 --rules-root；詳則向提供者取得同源 rules/<路徑>，或自足包內同一 head SHA 的 rules/<路徑>。'
              if source.override else
              '同一執行環境的套件：用 importlib.resources.files("wfx") / "rules/<路徑>" 取得原文。')
    body = (origin + '依立即契約的明示觸發，在操作前讀指定節；可直接讀，不需 PM 再批准。'
            '缺材料或來源不符，只停相關操作；未預載不代表豁免。'
            '未發布候選依派工的 head SHA／自足包定位，不以套件 metadata 猜版本網址。')
    if fallbacks:
        body += ' 未精簡（不同／未知來源版型，保留該來源全文）：' + '、'.join(fallbacks)
    return layers.Segment('framework', 'rules/', '按需取讀', layers.one_line(body))


def build(context, role, stage, *, user_root, task_source, project_location=None,
          full=False, omit_user_layer=False) -> str:
    rules_root = context.rules.root
    values.check(rules_root, '角色', role)
    values.check(rules_root, '階段', stage)
    spec = linked_spec(rules_root)
    # 選用文件模組（vnext/cli/README.md）：未啟用（缺鍵／null）時這兩個值都是空的，⛔ 不注入模組內容。
    enabled = context.config.get('modules') or []
    modules = layers.module_docs(rules_root, enabled, values.domain(rules_root, '階段'), stage)

    project_segments = layers.project_layer(context.project_root, location=project_location)
    # 使用者層與專案層都排在讀卡之前：檔案讀不出（如不是 UTF-8）時不連網就報錯。只改讀取時點，輸出順序不動。
    # `--omit-user-layer`：三個明列檔⛔ 不讀（壞檔也不會讓這次 brief 失敗）
    if omit_user_layer:
        user_index, user_segments = layers.user_layer_omitted_index(), None
    else:
        user_index = layers.user_index(user_root)
        user_segments = layers.user_data(user_root)
    data = task_source.fetch(context)
    task_segments = layers.task_layer(data, recent=COMMENT_LIMIT)
    omitted = len(data.comments) - len(layers.carried_comments(data, COMMENT_LIMIT))
    # 只有帶入角色才讀登記；章節缺席＝None＝未登記，兩處都⛔ 不出現相連區塊
    linked = task_source.fetch_linked(data.issue_body, spec) if role in spec.roles else None

    # 上限只作用在首屏索引的列；None＝不設上限（`--full`）
    def limit(value):
        return None if full else value

    # 預設輸出：首屏每列與任務識別都 escape 成恰一個實體行，上限才由列數保證（單筆值或檔名內含換行時）；
    # `--full` 原樣、逐字不變
    one = not full
    selection = layers.select_framework(rules_root, role, stage, modules)
    modules = selection.modules
    first_screen = [
        Block('派工首屏', note=FIRST_SCREEN_NOTE if full else BOUNDED_NOTE),
        Block('核心概念現值', [layers.core_concept_values(data, single_line=one)], level=3),
        Block('必要清單', layers.selected_checklist(selection.segments), level=3, note=selection.stage_note),
        Block('Issue body 章節定位', [layers.issue_section_index(
            rules_root, data, limit=limit(EXTRA_SECTION_LIMIT), single_line=one)], level=3),
        Block('留言定位索引',
              [layers.comment_index(data, limit=limit(COMMENT_LIMIT), single_line=one)], level=3),
        Block('模型資料狀態', [user_index], level=3),
        Block('專案政策來源', [layers.project_policy_index(
            project_segments, limit=limit(POLICY_LIMIT), single_line=one)], level=3),
        Block('適用 core 規則定位', [layers.selected_core_index(selection.segments)], level=3),
    ]
    first_screen.append(Block('規則取讀來源', [rules_source_segment(context.rules, selection.fallbacks)], level=3))
    if enabled:
        first_screen.append(Block('啟用模組定位', [layers.module_index(modules, single_line=one)], level=3))
    # 只在 `--full`：預設輸出與 PM 讀的有界首屏不動；沒有引用（未啟用、只啟用 tdd、結案）就沒有這一區塊
    doc_refs = layers.module_doc_refs(modules) if full else []
    if doc_refs:
        first_screen.append(module_doc_block(context.rules, doc_refs, omit_user_layer))
    if linked is not None:
        first_screen.append(Block('相連任務定位', [layers.linked_index(
            context.task_id, linked, spec.sections, limit=limit(LINKED_LIMIT), single_line=one)], level=3))
    appendix = [
        Block('完整原文附錄', note=OMITTED_APPENDIX_NOTE if omit_user_layer else APPENDIX_NOTE),
        Block('適用規則', selection.segments, level=3),
    ]
    if not omit_user_layer:
        appendix.append(Block('使用者層', user_segments, level=3))
    appendix += [
        Block('專案層', project_segments, level=3),
        Block('任務層', task_segments, level=3,
              note=OMITTED_COMMENTS_NOTE.format(n=omitted) if omitted else ''),
    ]
    linked_segments = layers.linked_segments(linked or (), spec.sections)
    if linked_segments:
        appendix.append(Block('相連任務原文', linked_segments, level=3))
    # 預設輸出與 `--full` 讀同一組來源、走同一組 typed 失敗；差別只在呈現
    if not full:
        return render(layers.one_line(context.task_id), role, stage, first_screen, [],
                      tail=OMITTED_FULL_POINTER if omit_user_layer else FULL_POINTER)
    return render(context.task_id, role, stage, first_screen, appendix)


def run(argv, *, project_root, client=None, runner=None, env=None,
        task_source=None, user_root=None, linked_clients=None):
    args = parse_args(argv)
    # 在讀 .wf/config.json 之前確認政策目錄邊界。
    project_location = layers.project_directory(project_root)
    context = Context(project_root, args.task, load_config(project_root),
                      RulesSource(args.rules_root or default_rules_root(),
                                  override=args.rules_root is not None))
    source = (GhTaskSource(client=client, runner=runner, env=env, linked_clients=linked_clients)
              if task_source is None else task_source)
    print(build(context, args.role, args.stage,
                user_root=Path.home() / '.wf' if user_root is None else user_root,
                task_source=source, project_location=project_location, full=args.full,
                omit_user_layer=args.omit_user_layer), end='')
    return 0
