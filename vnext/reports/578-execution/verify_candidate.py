"""#578 候選實測；不讀使用者層、不連網，非產品測試模組。"""
import argparse
import email
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile

parser = argparse.ArgumentParser()
parser.add_argument('--wheel', type=Path, required=True)
parser.add_argument('--venv', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[3]
package = root / 'vnext/cli/src/wfx'
files = sorted([*package.rglob('*.py'), *package.rglob('*.md')])
with zipfile.ZipFile(args.wheel) as wheel:
    for path in files:
        assert wheel.read('wfx/' + str(path.relative_to(package))) == path.read_bytes(), path
    metadata = email.message_from_bytes(wheel.read('ai_workflow_vnext-0.2.62.dist-info/METADATA'))
    assert metadata['Name'] == 'ai-workflow-vnext'
    assert metadata['Version'] == '0.2.62'
    assert metadata['Requires-Python'] == '>=3.14'
    assert all('extra == "dev"' in value for value in metadata.get_all('Requires-Dist', []))
    assert 'wfx = wfx.verbs.main:main' in wheel.read('ai_workflow_vnext-0.2.62.dist-info/entry_points.txt').decode()
print('wheel SHA256:', hashlib.sha256(args.wheel.read_bytes()).hexdigest())
print('wheel package bytes:', len(files), 'files match source')
child = r'''
import contextlib, io, json, sys, tempfile
from importlib import metadata
from pathlib import Path
from wfx.core import layers, rules
from wfx.gh.task import TaskData
from wfx.verbs.main import main
source = Path(sys.argv[1]); installed = rules.default_rules_root().parent
assert not installed.is_relative_to(source)
assert metadata.version('ai-workflow-vnext') == '0.2.62'
for path in [*source.rglob('*.py'), *source.rglob('*.md')]:
    assert (installed / path.relative_to(source)).read_bytes() == path.read_bytes(), path
for rel, headings in layers._RULE_HEADINGS.items():
    assert tuple(rules.headings(rules.read_doc(installed / 'rules', rel))) == headings, rel
class Source:
    def fetch(self, context):
        body = '\n'.join('## '+x+'\n\n合成檢查\n' for x in ('需求','限制與非目標','驗收','風險與假設','裁定紀錄'))
        fields = dict(zip(layers.CORE_CONCEPTS, ('進行中','執行','','一般','','','')))
        return TaskData('synthetic/research#578', body, fields, ())
    def fetch_linked(self, body, spec):
        return None
with tempfile.TemporaryDirectory(prefix='wfx-578-smoke-') as directory:
    project = Path(directory); policy = project / '.wf'; policy.mkdir()
    (policy/'config.json').write_text(json.dumps({'remote':None,'project':{'owner':'o','number':9}}))
    (policy/'policy.md').write_text('# 合成專案政策\n只供離線檢查\n')
    for full in (False, True):
        output = io.StringIO()
        argv = ['--project-root',str(project),'brief','--task','synthetic/research#578','--role','研究者','--stage','執行','--omit-user-layer']
        with contextlib.redirect_stdout(output):
            rc = main(argv + (['--full'] if full else []), task_source=Source())
        text = output.getvalue(); assert rc == 0
        assert '此配對不新增其他角色職權' not in text
        assert ('stages/執行.md#立即契約]' if full else 'stages/執行.md#章節]') in text
        assert '未精簡' not in text
        if not full:
            assert sum(bool(x.strip()) for x in text.splitlines()) <= 120
        print('installed brief:', 'full' if full else 'bounded', 'rc=0')
print('installed package bytes and fixed headings match; version=0.2.62')
print('installed source:', installed)
'''
p = subprocess.run([str(args.venv/'bin/python'), '-I', '-c', child, str(package)], cwd='/private/tmp', text=True, capture_output=True)
print(p.stdout, end=''); print(p.stderr, end='')
assert p.returncode == 0, p.returncode
p = subprocess.run([str(args.venv/'bin/wfx'),'brief','--help'], cwd='/private/tmp', text=True, capture_output=True)
assert p.returncode == 0 and 'wfx' in p.stdout
print('console entry wfx brief --help: rc=0; network=none; user layer omitted')
