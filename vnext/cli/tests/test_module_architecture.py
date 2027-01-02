"""出貨的 `tdd`、`architecture` 一起啟用時，逐一核對每個角色與階段實際載入的模組短文。

載入機制由 test_modules.py 證明；本檔只核對真實出貨的規則樹與固定讀者對照，不驗模組散文內容。
"""
import re

import pytest

from wfx.core import rules
from wfx.core.render import split_output

from .conftest import REPO_RULES
from .test_modules import configure

MODULES = ['tdd', 'architecture']
ROLES = ('需求方', 'PM', '研究者', '規劃者', '執行者', '審核者')
STAGES = ('需求', '規劃', '執行', '審核', '結案')
LOADED = {
    ('需求方', '需求'): ['architecture'], ('PM', '需求'): ['architecture'],
    ('研究者', '需求'): ['architecture'], ('規劃者', '規劃'): ['architecture'],
    ('執行者', '執行'): MODULES, ('審核者', '審核'): MODULES,
}


def test_shipped_architecture_module_has_its_four_stage_documents(rules_root):
    assert {p.name for p in (rules_root / 'modules/architecture').iterdir()} == {
        '需求.md', '規劃.md', '執行.md', '審核.md'}


@pytest.mark.parametrize('stage', STAGES)
@pytest.mark.parametrize('role', ROLES)
def test_each_role_and_stage_loads_exactly_its_module_contracts(run_cli, project_root, role, stage):
    configure(project_root, modules=MODULES)
    assert run_cli(role=role, stage=stage, full=False)[0] == 0
    rc, out, err = run_cli(role=role, stage=stage)
    assert (rc, err) == (0, '')
    appendix = split_output(out)[1]
    paths = [f'modules/{name}/{stage}.md' for name in LOADED.get((role, stage), ())]
    assert re.findall(r'^\[來源: framework:(modules/.+)#立即契約\]$', appendix, re.M) == paths
    assert appendix.count('[來源: framework:modules/') == len(paths)
    for path in paths:
        contract = dict(rules.split_sections(rules.read_doc(REPO_RULES, path)))['立即契約']
        assert contract.strip() and contract in appendix
