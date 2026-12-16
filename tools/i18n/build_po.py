#!/usr/bin/env python
"""
يستخرج النصوص العربية الملفوفة بـ _() من ملفات تطبيق، ويحدّث ملف الترجمة الإنجليزية ويجمّعه.

    python tools/i18n/build_po.py students                 # يحدّث .po ويطبع النصوص غير المترجمة (JSON)
    python tools/i18n/build_po.py students --apply t.json  # يضيف ترجمات من JSON {arabic: english}
بعدها يُجمَّع .mo تلقائياً.
"""
import json
import re
import sys
from pathlib import Path

import libcst as cst
import polib

ARABIC = re.compile('[\u0600-\u06FF]')
CALLS = {'_', 'gettext', 'gettext_lazy', 'pgettext', 'ngettext'}


class Collector(cst.CSTVisitor):
    def __init__(self):
        self.found = []

    def visit_Call(self, node):
        name = cst.Module([]).code_for_node(node.func)
        if name in CALLS and node.args:
            v = node.args[0].value
            if isinstance(v, (cst.SimpleString, cst.ConcatenatedString)):
                s = v.evaluated_value
                if isinstance(s, str) and ARABIC.search(s):
                    self.found.append(s)


def collect(app):
    msgids = []
    for f in sorted(Path(app).rglob('*.py')):
        if 'migrations' in f.parts or 'tests' in f.parts:
            continue
        c = Collector()
        cst.parse_module(f.read_text(encoding='utf-8')).visit(c)
        for s in c.found:
            if s not in msgids:
                msgids.append(s)
    return msgids


def main():
    app = sys.argv[1]
    po_path = Path(app) / 'locale' / 'en' / 'LC_MESSAGES' / 'django.po'
    po_path.parent.mkdir(parents=True, exist_ok=True)
    po = polib.pofile(str(po_path)) if po_path.exists() else polib.POFile()
    po.metadata = {'Content-Type': 'text/plain; charset=UTF-8', 'Language': 'en', 'MIME-Version': '1.0',
                   'Content-Transfer-Encoding': '8bit'}

    if '--apply' in sys.argv:
        mapping = json.loads(Path(sys.argv[sys.argv.index('--apply') + 1]).read_text(encoding='utf-8'))
        for msgid, msgstr in mapping.items():
            entry = po.find(msgid)
            if entry:
                entry.msgstr = msgstr
            else:
                po.append(polib.POEntry(msgid=msgid, msgstr=msgstr))

    existing = {e.msgid for e in po}
    for s in collect(app):
        if s not in existing:
            po.append(polib.POEntry(msgid=s, msgstr=''))
    # placeholders must survive translation
    for e in po:
        if e.msgstr and sorted(re.findall(r'%\(?\w*\)?[sd]|\{\w*\}', e.msgid)) != sorted(re.findall(r'%\(?\w*\)?[sd]|\{\w*\}', e.msgstr)):
            print(f'⚠ placeholder mismatch: {e.msgid!r} -> {e.msgstr!r}', file=sys.stderr)
    po.save(str(po_path))
    po.save_as_mofile(str(po_path.with_suffix('.mo')))
    missing = [e.msgid for e in po if not e.msgstr]
    print(json.dumps(missing, ensure_ascii=False, indent=0) if '--missing' in sys.argv else
          f'{app}: {len(po)} strings, {len(missing)} untranslated → {po_path}')


if __name__ == '__main__':
    main()
