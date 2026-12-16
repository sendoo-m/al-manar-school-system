#!/usr/bin/env python3
"""PreToolUse: يمنع Claude من تعديل الملفات الحساسة (الأسرار، قاعدة البيانات، النسخ الاحتياطية)."""
import json
import sys

PROTECTED_SUFFIXES = ('.env', '.sqlite3', '.sqlite3-journal')
PROTECTED_PARTS = ('treasury_backups/', 'secrets.json')

data = json.load(sys.stdin)
path = (data.get('tool_input') or {}).get('file_path', '') or ''
norm = path.replace('\\', '/')
name = norm.rsplit('/', 1)[-1]

if name.endswith(PROTECTED_SUFFIXES) and name != '.env.example' or any(p in norm for p in PROTECTED_PARTS):
    print(f'ممنوع تعديل الملف الحساس: {path} — عدّله يدوياً إذا كان ذلك مقصوداً.', file=sys.stderr)
    sys.exit(2)
sys.exit(0)
