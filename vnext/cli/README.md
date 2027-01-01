# wfx — vNext CLI

動詞只有三個：`brief`／`facts`／`write`，W1.6／W1.7／W1.8 已全部交付。

CLI 只載入與呈現資訊、只交客觀事實，**內容判斷由人或負責該內容的 AI 完成**（`wfx/rules/core/boundaries.md` §4；逐項清單見下方「CLI 邊界」）。

## 三個名稱

| 名稱 | 值 | 唯一居所 |
|---|---|---|
| distribution | `ai-workflow-vnext` | `vnext/cli/pyproject.toml` 的 `[project] name` |
| import package | `wfx` | `vnext/cli/src/wfx/` |
| console script | `wfx` | `[project.scripts]` |

版本值的唯一居所是 `pyproject.toml` 的 `version`，執行期走
`importlib.metadata.version("ai-workflow-vnext")`；未安裝時就是 `unknown`，
⛔ 無 `__version__`、⛔ 無 VERSION 檔、⛔ 不進 `.wf/config.json`。

**規則樹住在套件內**（`wfx/rules/`，28 份 markdown 隨 wheel 出貨）。安裝後⛔ 不需 checkout、
⛔ 不需 `PYTHONPATH`，也⛔ 不把規則複製進採用者的專案。

## 跑它

```
python3.14 -m venv "$HOME/.venvs/wfx"                        # 獨立 venv，路徑可自選
"$HOME/.venvs/wfx/bin/python" -m pip install ai_workflow_vnext-<版本>-py3-none-any.whl
"$HOME/.venvs/wfx/bin/wfx" [--project-root <p>] <verb> [動詞參數…]   # 絕對路徑，不依賴 PATH

"$HOME/.venvs/wfx/bin/wfx" --project-root vnext brief --task 'ruan6047/ai-workflow#370' --role 執行者 --stage 執行 --full
"$HOME/.venvs/wfx/bin/wfx" --project-root vnext facts --task 370 --sha <sha>
"$HOME/.venvs/wfx/bin/wfx" --project-root <任一既存目錄> facts --adopt          # 唯讀採用清單，⛔ 不需任務／.wf/／Project
"$HOME/.venvs/wfx/bin/wfx" --project-root vnext write --task 370 --field 狀態=進行中 --expect-updated-at 2026-09-21T11:05:20Z
```

已 activate 該 venv 或 PATH 已設定時可簡寫為 `wfx`。PATH 排查與
可複製進採用專案 `AGENTS.md`／`CLAUDE.md` 的 AI 任務入口見 `wfx/docs/ADOPTION.md` §1 與 §4。

未安裝時等價的入口是 `PYTHONPATH=vnext/cli/src python -m wfx …`（差別只在
`facts` 第 ⑦ 節的版本會是 `unknown`）。

`--project-root` 是**全域**旗標，只認動詞之前，由入口的前綴迴圈消耗。

自己 build 一顆 wheel（與 repo 根目錄 `README.md` 同一作法；⛔ 不需要 `build` 模組）：

```
"$HOME/.venvs/wfx/bin/python" -m pip wheel --no-deps --wheel-dir <repo 外的目錄> vnext/cli
```

建置產物（`build/`、`*.egg-info/`）已進 `.gitignore`；⛔ 不要把 wheel 或 venv 放進 repository。

**rc 慣例**：`0`＝成功、`2`＝用法錯（未知動詞、旗標形狀不對）、`1`＝typed 錯（缺層、設定形狀、
GitHub 讀取未完成、本機 git 不可用）。兩類刻意可區分。

### `brief` 的公開契約

| 旗標 | 預設 | 說明 |
|---|---|---|
| `--task` | 必填 | 不透明任務識別，核心⛔ 不理解其格式（`370`／`#370`／`owner/name#370`） |
| `--role` | 必填 | 角色六值之一 |
| `--stage` | 必填 | 階段五值之一 |
| `--rules-root` | 套件內的 `wfx/rules` | 第 1 層來源，指向含 `core/` 的 `rules/` 目錄本身（⛔ 不是 checkout 根目錄） |
| `--full` | 關 | 完整輸出：首屏索引不設上限＋完整原文附錄（見下節）。預設只印有界首屏與一行指標 |
| `--omit-user-layer` | 關 | 省略使用者層：`~/.wf/` ⛔ 不讀、附錄⛔ 無 `### 使用者層`，首屏「模型資料狀態」換成一行固定說明，`--full` 的 `### 模組文件定位` 改印文件識別與取得方式、⛔ 不印本機路徑；與 `--full` 可合用。何時加住 `rules/roles/PM.md` §3，CLI ⛔ 不判目的地（#440） |

角色與階段的合法值域只住 `rules/core/values.md`；呈現用的固定角色／階段立即節對照住 layers，不新增值或拒絕既有合法配對。
`研究者 × 執行` 固定載入研究者角色與執行階段的立即契約；需求／規劃的研究者仍沿用輔助查證入口，不因此載入程式模組。未知配對只提示不擴權，CLI 不判成果用途、是否免審或流程轉移。
⛔ 無 `--task-snapshot`：第 4 層走與 `facts` 同一條唯讀 `wfx.gh`。測試用的固定快照由
`brief.build(..., task_source=…)` 這個**內部**注入點提供，⛔ 不是公開旗標。

## `brief` 的輸出：預設＝有界首屏，`--full`＝首屏 ＋ 完整原文附錄

**預設輸出**（#434）＝派工首屏＋最後一行指標，**⛔ 無附錄**。上限是**硬性**的非空行數
（數字與性質的唯一定義居所＝`rules/core/flow.md`「交付資料量」；測試常數 `LIMIT` 照抄該數字），由 `tests/test_brief_bounded.py` 在極端輸入
（200 則留言、30 筆相連登記、30 份 `.wf/*.md`、20 個五章節以外標題、3 個啟用模組）× 6 角色 × 5 階段下釘住。
上限靠**呈現方式**達成、⛔ 不是 rc≠0 的行數 gate：首屏裡資料驅動的四份索引清單超出時依**位置**只列一部分，
並印一行省略數——

| 清單 | 預設保留 |
|---|---|
| 留言定位索引 | 最新 15 則（序號維持原編號），前面印「較早的 M 項未列」 |
| Issue body 章節定位的「五章節以外／同名重複」列 | 最先 5 列（五章節本身一律印） |
| 專案政策來源（`.wf/*.md`） | 檔名序最先 8 份 |
| 相連任務定位 | 登記序最先 8 筆 |

規則樹決定的清單（必要清單、core 節錨、啟用模組）長度由框架版本決定，不在此列；規則樹變大使測試轉紅是
設計壓力，由該次框架變更處理。上限算的是列，所以預設輸出的首屏每列（與任務識別）都是恰一個實體行：
單筆值——欄位值、`.wf/` 檔名、url、模組名、任務識別——內含換行或其他斷行字元時，該列以 escape 寫法
（`\n`、`\u2028`…）印成一行，由 `tests/test_brief_bounded_line_breaks.py` 釘住；原樣值在 `--full`。
未超出上限、單筆值也不含斷行字元時，預設輸出＝`--full` 的首屏（只換第一段結構說明、少 `### 模組文件定位`）＋指標行，
⛔ 不丟任何索引。被省略的只有索引的列：⛔ 無摘要、⛔ 不截斷原文；原文與完整索引一律在 `--full`。

**`--full`**逐字提供本次立即契約與其餘資料層，不再恢復全部框架詳則。
首屏與附錄使用同一次固定角色／階段選取；必要清單、core、模組索引只列選入的短節。
立即契約明示哪些操作前須讀哪份詳則，讀者直接取得同源原節，不需另開對話或 PM 放行。
未預載不代表豁免，讀不到只停相關操作。內容角色仍使用 `--full`；PM 保持有界首屏、按需窄讀。
套件來源用同一環境的 `importlib.resources.files("wfx") / "rules/<路徑>"`；覆寫來源由同次提供者提供原 rules 樹。
未發布候選依派工 head SHA／自足包相對路徑取得，不用 distribution metadata 猜 tag 網址。
未知檔／版型、缺節、重複節或與同套件不同的覆寫原檔，保守全留該來源並標示「未精簡」，不混入套件正文。
純文字選取不是權限或沙箱。其餘使用者／專案／任務／相連來源策略不變，整份 full 仍可能因任務資料變長。
兩種輸出讀同一組來源、typed 失敗相同，CLI 都⛔ 不寫檔（導向檔案是呼叫端的 shell 做的）。

```
# brief
task: … / role: … / stage: …
## 派工首屏          ← 首屏從輸出第一行開始
### 核心概念現值 / 必要清單 / Issue body 章節定位 / 留言定位索引
### 模型資料狀態 / 專案政策來源 / 適用 core 規則定位
### （有啟用模組時）啟用模組定位 / （`--full` 且模組短文有引用時）模組文件定位
### （帶入角色且本卡有登記時）相連任務定位
完整原文附錄未印出…加 `--full` 取得。   ← 預設輸出到此為止
## 完整原文附錄      ← 只在 `--full`：邊界＝這一行，常數、恰出現一次
### 適用規則 / 使用者層 / 專案層 / 任務層
### （讀到相連卡原文時）相連任務原文
```

**`--full` 的邊界可機械定位**：`## 完整原文附錄` 這一行。取首屏就是

```
wfx … brief … --full | awk '/^## 完整原文附錄$/{exit} {print}'
```

程式內用 `wfx.core.render.split_output(text) -> (首屏, 附錄)`，切開後兩段相加逐字等於原輸出；
預設輸出⛔ 無邊界，傳入會拋 `ValueError`。

**首屏只有機械資料**：欄位值、相對路徑、節錨、行號、留言 url 與每則留言的首個 `## ` 標題（逐字）；唯一的絕對路徑在 `### 模組文件定位`（見「選用文件模組」）。
⛔ 無摘要、⛔ 不截斷原文、⛔ 無 LLM、⛔ 無內容判讀、⛔ 無留言分類。Issue body 的章節只判
「標題在且其下非空」（見「第 4 層的三條邊界」）；五個章節標題本身
從 `rules/core/github.md` §1 機械抽出，程式碼⛔ 不內建標題字面。

**`--full` 的附錄逐字保留選入的立即契約與其餘資料層原文**：Issue body、留言（只附 Issue body 引用到的與最新 15 則，其餘只在首屏索引、整則不附）、模型使用說明、跨專案工具經驗、專案政策、框架規則，
順序固定、同一來源只出現一次。唯一例外是帶 `--omit-user-layer`：使用者層未讀也未附，附錄只有其餘三層
（區塊、順序、來源標記與內容逐字不變），附錄開頭與預設輸出指標的結構說明改說「立即契約、專案與任務原文」，附錄開頭另註明「使用者層以 `--omit-user-layer` 省略」。首屏的索引段⛔ 不重複出現在附錄。唯一刻意的重複是七個核心概念
（首屏一份值、附錄任務層一份值），因為它既是派工要看的現值、也是第 4 層的一段。

**必要清單住在首屏、⛔ 不在附錄再出現一次**：它是本次角色與階段選入的章節清單，不是原文；
實際選入的短契約逐字在附錄的 `### 適用規則` 裡，詳則依入口按需取得。

## CLI 邊界

規則層只留原則（`rules/core/boundaries.md` §4）；改 CLI 時守下面的清單。

CLI 只負責：

- 載入與呈現規則及必要清單；
- 保存與顯示合法的流程狀態；
- 檢查資料格式、必要章節存在且非空，以及 SHA、分支、CI 等客觀事實；
- 偵測過期寫入並拒絕覆寫。

CLI 不負責：

- 判斷需求、研究、根因、風險、內容品質或模型能力；
- 呼叫、選擇或調度 AI；
- 包含模型 provider、AI adapter、額度引擎或任意工作流規則引擎；
- 額度查詢、自動過期、存活時間 [Time To Live, TTL]、重置時間計算或模型選擇，也不判使用者層內容是否過期或缺欄。

核心保存不透明任務識別，不理解其格式，也不依賴平台專屬型別；平台細節住 adapter。框架以版本化套件提供，規則來源可用 `--rules-root` 指向含 `core/` 的 `rules/` 目錄本身。

## 四層注入與來源標記

每一段都帶 `[來源: kind:path#節]`，`kind` 恰四值；不做差異合成 [delta merge]，也沒有模組層：

| kind | 來源 | 缺了會怎樣 |
|---|---|---|
| `framework` | 規則樹（預設＝套件內 `wfx/rules`，`--rules-root` 可覆寫）中的公共立即契約、所選角色／階段契約與已啟用且適用本角色的模組入口；條件詳則留同源原檔按需讀（見下節） | typed 失敗（rc=1） |
| `user` | `~/.wf/model-usage.md` 與選用的 `~/.wf/tool-usage.md`（缺席合法），原樣呈現；帶 `--omit-user-layer` 時⛔ 不讀、⛔ 不附 | **缺檔是合法 unknown，rc=0**；檔案在但讀不出＝typed 失敗（rc=1） |
| `project` | `<project-root>/.wf/*.md` | typed 失敗（rc=1） |
| `task` | Issue body ＋七個核心概念＋**該卡全部留言的索引**，全文只附 Issue body 引用者與最新 15 則（唯讀 GitHub）；規劃者與執行者另含本卡登記之相連卡的指定章節與規劃留言（見下節） | Issue 取不到或 body 為空＝typed 失敗（rc=1）；相連卡讀不到＝首屏照實印、rc=0 |

專案文件可連結到實體專案目錄往上最近一個 `.git` 標記所在目錄內的共享文件。無標記時以實體專案目錄為界。
`.wf` 與每份政策的實體路徑都須在範圍內。政策必須是可讀的一般文件，路徑不合時 `brief` 回傳 rc=1。

`model-usage.md` 缺檔就印 `使用者層模型資料：unknown`。兩份使用者層檔案走同一條讀檔規則：符號連結越出 `~/.wf/`、
斷掉的連結、目錄或讀取權限不足都是 `MalformedInput`，訊息只帶 `~/.wf/<檔名>`，不冒充缺檔。這是**檔案層**檢查，
⛔ 不逐則判欄位缺漏、⛔ 不判時效；模型能否使用由 PM 每次派工前自行確認（`rules/roles/PM.md` §2）。
舊版的 `~/.wf/model-availability.md` 不再載入：仍留著時與其他未明列檔案一樣⛔ 不讀、⛔ 不附。

`user`／`project` 的檔案不是 UTF-8＝`MalformedInput`（rc=1）：stderr 一行指出該檔（`~/.wf/<檔名>`、`.wf/<檔名>`），stdout 不輸出；
⛔ 不改用其他編碼、⛔ 不替換壞字元。這兩層在讀卡之前讀，所以這類錯誤不需連網就會報出。

**必要清單**＝本次選入的角色／階段短節逐項列出，六個角色各不相同；呈現在首屏。

### 選用文件模組（#392）

契約本體住本節；模組不能改流程形狀的原則住 `rules/core/boundaries.md` §5，操作見 `wfx/docs/ADOPTION.md` §11。

- 模組的固定擴充點有四種：文件、輸入、命令、客觀檢查。本版只實作「文件」；其餘三種保留，待有直接使用證據時各自另立需求，不預建任意流程擴充能力。
- 模組內容只住規則樹 `modules/<名稱>/<階段>.md`，隨框架套件發版；專案層、使用者層與第三方不提供模組內容。
- 測試驅動開發等方法可作為選用模組，不成為所有專案的核心義務。
- 已知限制：新增或修改模組須隨框架套件發版；多個模組只依宣告順序並列，沒有衝突偵測或合併。輸入、命令、客觀檢查三類的形狀與多模組衝突都未驗證，不以第一個樣本宣稱全面相容。

程式面：

- `.wf/config.json` 多認一個鍵 `modules`：`null`／缺鍵＝停用，否則是非空、不重複、不含路徑分隔的名稱清單；
  形狀錯（含 `[]`）＝`brief`、`write`、`facts --task` 都 `ConfigError`（rc=1）；`facts --adopt` 例外，列為「格式錯誤」、rc=0。
- `brief` 對每個已啟用模組讀 `modules/<名稱>/`：檔名（去 `.md`）＝生效階段，只注入等於 `--stage`
  的那一份，再按固定讀者對照選立即入口，依宣告順序接在 `### 適用規則` 的角色文件之後，kind 仍是 `framework`。
  名稱不在規則樹、目錄空＝`LayerMissing`；檔名不是階段值＝`MalformedInput`，一律 rc=1。已啟用模組不論當前階段都會驗，不靜默略過。
- 有啟用模組時首屏在 `### 適用 core 規則定位` 之後多一段 `### 啟用模組定位`（路徑＋節錨，或「本角色／階段無預載契約」）；
  停用時兩處都不出現；同版同規則樹下，停用與未啟用設定的輸出一致
  （核心規則跨版的文字差異不在比較範圍）。
- `--full` 且本階段已注入的模組短文有 `wfx/docs/<檔名>.md` 字面引用時，首屏在 `### 啟用模組定位` 之後多一段
  `### 模組文件定位`（#509）：不帶 `--omit-user-layer` 逐檔列實際路徑（規則目錄同層的 `docs/<檔名>`，套件來源與
  `--rules-root` 同一條；旁邊沒有就列「找不到」、rc=0、⛔ 不退回套件來源）；帶了只列文件識別與取得方式，⛔ 不解析本機路徑。
  文件內容⛔ 不注入，`brief` 只做 `is_file()`。預設輸出與沒有引用時（未啟用、只啟用 `tdd`、結案）都⛔ 無此段。

⛔ 無第五種 kind、⛔ 無新動詞或旗標、⛔ 不由採用者設定角色路由、⛔ 無模組衝突處理。套件出貨 `tdd`（#393，`執行`、`審核`）、`codegraph`（`規劃`、`執行`、`審核`）及 `architecture`（`需求`、`規劃`、`執行`、`審核`；指南 `wfx/docs/ARCHITECTURE.md`），皆屬選用文件指引。
`codegraph` 另附顯式呼叫的專用入口 `python -m wfx.codegraph` 與集中指南 `wfx/docs/CODEGRAPH.md`；模組載入器不啟動它，三個 wfx 動詞不變。

### 相連任務（#414）

契約本體住 `rules/core/github.md` §1「選用章節：相連任務登記」，碰到相連卡範圍的處置住 `rules/core/flow.md` §2。
程式面：

- **規則值全抽自規則樹**：選用章節標題、帶入角色、帶入章節各一行（`選用章節標題：`／`帶入角色：`／`帶入章節：`），
  程式碼⛔ 不內建。抽不到＝`LayerMissing`；行重複、帶入角色不在 `values.md` 角色值域、帶入章節不是 `## ` 標題
  ＝`MalformedInput`。不論當前角色都驗，一律 rc=1。
- **角色分流在讀相連卡之前**：角色不在帶入角色內＝零相連讀取、零相連區塊。帶入角色但本卡 body ⛔ 無
  `## 相連任務`＝同樣零讀取、零區塊。本卡 body 有該章節時，它在「Issue body 章節定位」照既有規則列為
  「五章節以外」的一節——那是本卡原文，⛔ 不是相連卡內容。
- **登記行**：`- <issue URL>`，可再接一個空白與 `<issue URL>#issuecomment-<id>`。相連卡以 GraphQL
  `issue(number)` 讀 body／state，規劃留言以 REST `issues/comments/<id>` 讀單則；兩者都走**另一個** client
  實例（內部注入點 `linked_clients`，⛔ 不是公開旗標）。⛔ 不讀相連卡的其他留言、Project 欄位或它的相連任務。
  不遞迴、不自動補對向，也不追留言內的連結；不判是否真的相連、規劃是否已核定或有沒有越界。
- **首屏 `### 相連任務定位`**：每筆一行＝序號｜url｜state｜帶入章節的行號與非空行數｜規劃留言 url 與非空行數。
  失敗態照實印、rc=0：`無法解讀（逐字）：<原文行>`、`讀取失敗：<類別>: <原因首行>`、`重複登記（同第 N 筆）`、
  `已核定規劃：未登記`、`留言不屬於登記的相連卡：<回應的 issue_url>`（以回應的 `issue_url` 比對登記的卡）。
- **附錄 `### 相連任務原文`**：每張讀到的相連卡依登記順序，帶入章節逐字（標題在且其下非空者）＋規劃留言全文；
  來源標記 `[來源: task:<相連卡 issue url>#<章節｜已核定規劃>]`，kind 仍是 `task`。⛔ 無截斷、⛔ 無摘要。
  相連卡原文只在 `--full`；預設輸出的相連任務定位依登記序最先 8 筆（見上節）。

### 第 4 層的三條邊界

Issue body 只確認章節標題在且其下非空，選用登記章節只認行格式；不解析散文語意，不要求大型 JSON，也不用卡面 JSON 格式。

- **留言⛔ 不分類。** 附錄附哪幾則全文只看兩個機械事實：url 字面是否出現在 Issue body、是否在最新 15 則內
  （`layers.carried_comments`）；`rules/core/github.md` §3 的四類是**內容分類**，CLI 判不得，
  自己加「哪些算階段完成留言」的篩選＝CLI 做內容判讀。
- **只投影七個核心概念。** Project 的其餘內建欄位（`Title` 等）**原樣忽略**，⛔ 不是第八個核心概念、
  ⛔ 不因此拒收整份 brief。七概念的唯一居所是 `rules/core/github.md` §2。
- **`.wf/config.json` 未設 `project`、或該卡尚⛔ 無 Project item 時**，七概念照 `facts` 同一形狀印
  `unknown` 且 rc=0，⛔ 不 typed fail。

### `write` 的公開契約

```
write --task <id> [--field k=v …] [--comment-file <f>] [--expect-updated-at <ts>] [--dry-run] [--rules-root <p>]
```

| 旗標 | 說明 |
|---|---|
| `--field k=v` | 可重複；`k` 只收七個核心概念之一，`k=`（空值）＝**清空**該欄位 |
| `--comment-file` | 檔案內容逐字貼成一則留言；讀不出（缺檔、目錄、非 UTF-8）＝`MalformedInput`（rc=1），在任何 gh／git 呼叫之前停下 |
| `--expect-updated-at` | 寫入基準，逐字取自 `facts` §3 **同一個物件**那一行 |
| `--dry-run` | 遠端零 mutation；⛔ 不要求基準。有帶基準就做同樣的比對，印出 would-write 與比對結果；沒帶就只印 would-write，並標明「未做基準比對」 |

**正常路徑＝`facts` → `write --expect-updated-at <該基準>`，一次成功**；缺基準即拒寫是**負控與安全網**，
⛔ 不是預期會頻繁走到的路徑。值只檢查在不在 `core/values.md` 的值域內——`狀態=退回` 被拒的理由
逐字只有「值不在值域內」，⛔ 不判轉移或退回是否合法、不建轉移表，也不要求欄位改動與留言成對出現。

**基準對應被改的物件**：改欄位比 Project item 的 `updatedAt`、貼留言比 Issue 的。因此
**一次呼叫只改一個物件**：同時給 `--field` 與 `--comment-file` ＝用法錯（rc=2），
因為一個 `--expect-updated-at` 無法同時對到兩個物件。一次退回事件＝**≥1 次欄位寫入 ＋ 1 則留言**
＝兩次呼叫，各自帶自己物件的基準；CLI ⛔ 不耦合兩者、⛔ 不阻擋單獨呼叫、⛔ 不要求成對。

比對只在**第一個 mutation 之前**做一次。**基準只縮小視窗、⛔ 不構成鎖**——基準讀取與寫入之間
⛔ 不具原子性（`rules/core/github.md` §7）。⛔ 無 envelope／fingerprint／續作／鎖定服務／寫入帳本、
⛔ 無開卡／關卡／改 body 能力、⛔ 不重試、⛔ 不做部分失敗補償：一次呼叫寫多個欄位時
逐欄送出、逐欄印結果，中途失敗就停在該欄並以 rc≠0 結束（已寫入的欄位照實印在輸出裡）。

mutation surface 只住 `wfx/gh/writes.py`，且只有 `verbs/write.py` 匯入它；唯讀的 `GhClient`
⛔ 無任何寫入方法（機械錨＝`test_wfx_boundaries.py`）。

## `facts` 的第 ⑦ 節：規則來源與套件版本

```
wfx facts --task <id> [--sha <sha>] [--rules-root <p>]
```

既有六節形狀逐字不變，第 ⑦ 節**接在它們之後**、⛔ 不插隊：

```
## 7 · 規則來源與套件版本
rules source: package｜override
package version: <版本>｜unknown
```

`package`＝讀套件內的規則樹；給了 `--rules-root` 就是 `override`。
**⛔ 不印任何路徑**（那會讓逐字比對隨機器而破）。`facts --task` 只驗這個路徑的形狀（`<root>/core/`
是目錄且其下有 `*.md`，與 `brief` 同一判準）、⛔ 不載入規則內容；不合法（例如指向 checkout 根目錄）＝
rc 1 `LayerMissing`，在任何 gh／git 呼叫之前失敗，⛔ 不照樣報 `override`。這個旗標與 `brief`／`write`
同名同義：指向含 `core/` 的 `rules/` 目錄本身。
版本取不到（未安裝、以原始碼樹直跑）＝`unknown`，⛔ 不由別處補第二個版本來源。

## `facts --adopt`：唯讀採用清單

```
wfx [--project-root <p>] facts (--task <id> [--sha <sha>] | --adopt) [--rules-root <p>]
```

`--adopt` 與 `--task`／`--sha` **互斥**，兩者皆缺＝用法錯（rc 2）。動詞集合仍是三個——
採用清單是 `facts` 的**另一種輸出**，⛔ 不是第四個動詞。它⛔ 不需要任務、⛔ 不需要 git
工作樹、⛔ 不需要 `.wf/`、⛔ 不需要 Project：**空的既存目錄照樣輸出完整清單**。

固定七節、固定順序，逐行穩定、⛔ 無時間戳、⛔ 無絕對路徑——同一狀態重跑逐字 `diff` 相同：

```
## 1 · 執行環境 / 2 · 框架套件 / 3 · `.wf/` 骨架 / 4 · repository 身分
## 5 · Project schema / 6 · 下一步 / 7 · 摘要
```

逐項五類：**已完成**（存在且形狀合法）／**缺少**（不存在）／**格式錯誤**（存在但形狀不合法）／
**環境阻塞**（外部工具的客觀錯誤，逐字附**工具名、rc、stderr 首行**）／**無法確認**
（本清單內的上游項未滿足）。一般文件只判「存在且非空」；專案規範宣告另查格式、repo 相對路徑與目標可讀且非空，入口只查明確的機械片段（範圍見 `wfx/docs/ADOPTION.md` §3）。⛔ 不判內容品質。

**rc ⛔ 不表達就緒與否**：清單產得出來一律 rc 0，連清單都產不出來（`--project-root` 不是
既存目錄、規則樹取不到）才 rc 1。要機械判斷就緒與否請讀第 7 節的計數行。

**CLI 零寫入**：第 6 節只**印**可直接套用的骨架與指令，⛔ 不建立、⛔ 不修改、⛔ 不刪除採用者
的檔案、`~/.wf/` 或 Project schema，⛔ 不登入、⛔ 不保存憑證、⛔ 不安裝工具。

schema 判準的唯一來源是規則樹：欄位型別讀 `rules/core/github.md` §2、SingleSelect 的選項逐字
比對 `rules/core/values.md`；同時存在內建 `Status` 與自訂 `狀態` ＝狀態有第二個居所＝格式錯誤
（與 `gh/facts.py` 的 `STATUS_FIELD_ALIASES` 同一判準）。

程式切分：`wfx/core/adopt.py` 只做**分類與渲染**（⛔ 無 subprocess、⛔ 無 `wfx.gh`），
`wfx/gh/adopt.py` 才做 `git`／`gh` 探測與 Project schema 讀取。完整採用流程（安裝、版本確認、
人工套用、升級、不變驗證、回退、移除、重現條件）住 **`wfx/docs/ADOPTION.md`**，隨 wheel 出貨；
它**⛔ 不是規則**，`brief` ⛔ 不載入它。

`.wf/config.json` 的載入住在**各動詞的 `run()`**、⛔ 不在分派前——壞掉的設定必須能被
`facts --adopt` 分類成一項「格式錯誤」。三個動詞的 fail-loud 都是 `ConfigError`（rc=1）。
`config.json` 可以是儲存庫內的符號連結；實體路徑越出儲存庫（無 `.git` 標記時越出專案目錄）或連結斷掉＝設定錯誤，
只有真的缺檔才是空設定。`project.number` 須為正整數。

## `facts` 的 base 解析

第 ④ 節的 base＝**本次受查 head SHA** 的預期合併目標，以 SHA 查、⛔ 不以分支名查
（detached checkout 與 `--sha` 都沒有分支名，用分支名會讓審核者與執行者算出不同的 base）：

1. 該 SHA 的開啟中 PR `baseRefName` 唯一 ⇒ 用它。
2. 對到多個開啟中 PR 且 base 不同 ⇒ `unknown`，⛔ 不猜。
3. 查詢失敗 ⇒ `unknown`，⛔ 不得當成「沒有 PR」而靜默改用預設分支。
4. **確認**⛔ 無關聯的開啟中 PR ⇒ 才用 repository 預設分支，並在來源標記寫明本行來自預設分支。

⛔ 未新增 `--base` 旗標（公開契約仍是 `facts --task <id> [--sha <sha>]`）。

## 可重現性

**全部輸入不變時輸出逐字相同**：⛔ 無時間戳、⛔ 無絕對路徑、⛔ 無隨機序。
絕對路徑的唯一例外（#509 需求方裁定 `issuecomment-6684201051`）：不帶 `--omit-user-layer` 的 `brief --full`，模組短文有引用時的 `### 模組文件定位` 這一區塊印本機路徑，隨安裝位置變動；同機同輸入仍逐字相同。
「全部輸入」含同一次遠端讀取；**遠端資料變動導致輸出不同是正確行為**，
⛔ 不得為了讓測試穩定而快取或凍結即時遠端資料。

## 測試

```
python -m pytest vnext/cli/tests -q     # Python 3.14
```

`test_packaging.py` 是 W2.1 的錨：規則樹隨套件走、版本只有一個居所、`facts` 第 ⑦ 節的
兩種來源。**wheel 內容與乾淨 venv 的行為**⛔ 不進 pytest（那需要 build 與安裝），由執行階段的
實機驗證負責。

`test_wfx_boundaries.py` 是**單一** C6 結構錨：`wfx` 全樹⛔ 無實際網路客戶端與模型 provider SDK
（純 `urllib.parse` 是網址編碼工具，逐名放行；`urllib.request`／`http`／`socket`／`requests`／
`httpx` 仍全樹禁止），`wfx/core/**` ⛔ 無 `wfx.gh` 與 `subprocess`，`subprocess` 只住 `wfx/gh/` 與固定的 `wfx/codegraph.py`。
⛔ 不做禁用字串掃描、⛔ 不設行數門檻。這裡的「行數門檻」指程式碼與文件**規模**（A3）；
`test_brief_bounded.py` 釘的 brief 預設輸出上限是 CLI 輸出的行為契約，靠呈現方式達成，⛔ 不是 rc≠0 gate，兩者不衝突。
