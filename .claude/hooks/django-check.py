#!/usr/bin/env python3
"""PostToolUse: يشغّل `manage.py check` بعد أي تعديل على ملف Python أو قالب HTML."""
import json
import os
import subprocess
import sys

data = json.load(sys.stdin)
path = (data.get('tool_input') or {}).get('file_path', '') or ''
if not path.endswith(('.py', '.html')):
    sys.exit(0)

root = os.environ.get('CLAUDE_PROJECT_DIR', os.getcwd())
try:
    result = subprocess.run(
        [sys.executable, 'manage.py', 'check'],
        cwd=root, capture_output=True, text=True, timeout=90,
    )
except Exception:
    sys.exit(0)  # لا نعطّل العمل إذا كانت البيئة غير جاهزة

if 'No module named' in result.stderr:
    sys.exit(0)  # Django غير مثبت في هذه البيئة
if result.returncode != 0:
    print('فشل `python manage.py check` بعد التعديل:\n' + result.stderr[-3000:], file=sys.stderr)
    sys.exit(2)
sys.exit(0)
