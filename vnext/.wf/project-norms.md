# ai-workflow 專案規範宣告

本 repo 的既有方向本體為 `docs/research/VNEXT-REQUIREMENTS-2026-09-21.md` §1「產品目標」，連同文件前言已生效增補及本次適用的責任邊界閱讀（§2「共通原則」、§5「角色與責任」、§7「偏移、根因與停止條件」、§10「規則與專案注入」、§11「CLI 與平台邊界」、§14「重建與採用」），本期成果里程碑見同檔 §17「本期成果里程碑」；實際生效規則依 `vnext/cli/src/wfx/rules/`。這是方向短定位，不是下節專案規範宣告；四個品質目標的列項順序不代表需求方已裁定跨卡優先序。

需求方確認來源：2026-10-23 本次對話已核定的藍圖目標對齊方案；本定位不另定專案優先順位或任務進度。短定位及權威定義見 `vnext/cli/src/wfx/rules/core/boundaries.md` §3。§17 的需求方確認來源：#582 裁定 https://github.com/ruan6047/ai-workflow/issues/582#issuecomment-7470693304 。

專案 PM 依 `PM-project.md` §1 查重時，在新案派工與開卡 body 的「需求」來源處標「大項：<§17 表列母項名>；本期必需：是（第 n 項）／否／未列（由需求方在該卡需求決定）」；這是標註，不新增確認點，要不要先做由需求方在該卡需求決定。

「裁定即 PR」（`vnext/cli/src/wfx/rules/core/boundaries.md` §3）在本 repo 的實際清單：`docs/research/VNEXT-REQUIREMENTS-2026-09-21.md` §1「產品目標」與 §17「本期成果里程碑」、本檔上方的需求方確認來源句、使用者層 `~/.wf/model-usage.md` 與 `~/.wf/tool-usage.md`；經此修改時不另加前言增補，合併紀錄即來源。同檔前言與其他章節隨修改規則的卡更新。本 repo 沒有架構本體；`vnext/cli/src/wfx/docs/ARCHITECTURE.md` 是隨套件出貨的模組指南，屬可安裝內容，不在清單內。本清單的 PR 保持單一 commit，需求方用平台預設 squash 合併時 trailer 才是連續單一區塊（vnext/.wf/repo-guards.md §2）。

## 專案規範

- vnext/.wf/repo-guards.md：為本 repo 修改提交、持續整合 [Continuous Integration, CI] 或平台守門時對照其保護目的與既有檢查邊界；不新增必填尾註，不把提前預跑當既有 CI。
- vnext/.wf/model-policy.md：本 repo 派工與維護模型資料時，對照資料分層、unknown、已登記裁定及工具原樣呈現邊界。
- vnext/cli/README.md：修改 CLI、模組載入或 `vnext/cli/src/wfx/` 程式時，對照「CLI 邊界」與「選用文件模組」的責任界線。
