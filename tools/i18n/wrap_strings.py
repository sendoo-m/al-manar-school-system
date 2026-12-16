#!/usr/bin/env python
"""
يلف النصوص العربية في models.py / admin.py بـ gettext_lazy حتى تُترجم لوحة الإدارة للإنجليزية
بينما تبقى الواجهة الرئيسية بالعربية (النص العربي هو msgid).

    python tools/i18n/wrap_strings.py students/models.py students/admin.py

models.py: verbose_name / verbose_name_plural / help_text / label / choices فقط.
admin.py:  كل النصوص العربية ما عدا المقارنات ومفاتيح القواميس والفهارس.
"""
import re
import sys

import libcst as cst
import libcst.matchers as m
from libcst.metadata import ParentNodeProvider

ARABIC = re.compile('[\u0600-\u06FF]')
MODEL_KWARGS = {'verbose_name', 'verbose_name_plural', 'help_text', 'label'}
FUNC = '_'


def is_arabic_literal(node):
    if isinstance(node, cst.SimpleString):
        return bool(ARABIC.search(node.value)) and not re.match(r'^[rRbBuU]*[bB]', node.prefix)
    if isinstance(node, cst.ConcatenatedString):
        return all(isinstance(p, (cst.SimpleString, cst.ConcatenatedString)) for p in (node.left, node.right)) \
            and bool(ARABIC.search(cst.Module([]).code_for_node(node)))
    return False


def wrap(node):
    return cst.Call(func=cst.Name(FUNC), args=[cst.Arg(node)])


class Wrapper(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (ParentNodeProvider,)

    def __init__(self, mode):
        super().__init__()
        self.mode = mode
        self.count = 0
        self.in_choices = 0
        self.skip_depth = 0

    # ---- السياقات التي لا نلف فيها ----
    def visit_Comparison(self, node):
        self.skip_depth += 1

    def leave_Comparison(self, original, updated):
        self.skip_depth -= 1
        return updated

    def visit_Subscript(self, node):
        self.skip_depth += 1

    def leave_Subscript(self, original, updated):
        self.skip_depth -= 1
        return updated

    def visit_FormattedString(self, node):
        self.skip_depth += 1

    def leave_FormattedString(self, original, updated):
        self.skip_depth -= 1
        return updated

    def visit_Call(self, node):
        # لا نلف داخل _() / gettext موجودة، ولا داخل logging أو print
        name = cst.Module([]).code_for_node(node.func)
        if name in ('_', 'gettext', 'gettext_lazy', 'ngettext', 'print') or name.startswith(('logger.', 'logging.')):
            self.skip_depth += 1

    def leave_Call(self, original, updated):
        name = cst.Module([]).code_for_node(original.func)
        if name in ('_', 'gettext', 'gettext_lazy', 'ngettext', 'print') or name.startswith(('logger.', 'logging.')):
            self.skip_depth -= 1
        return updated

    # ---- choices ----
    def _is_choices_assign(self, node):
        for t in node.targets:
            code = cst.Module([]).code_for_node(t.target)
            upper = code.upper()
            if 'CHOICES' in upper or upper.endswith(('_TYPES', 'TYPES', '_STATUSES', '_METHODS', '_LEVELS')):
                return True
        return False

    def visit_Assign(self, node):
        if self._is_choices_assign(node):
            self.in_choices += 1

    def leave_Assign(self, original, updated):
        if self._is_choices_assign(original):
            self.in_choices -= 1
        # class Meta: verbose_name = '...' / verbose_name_plural = '...'
        if (self.mode == 'models' and not self.skip_depth and len(original.targets) == 1
                and isinstance(original.targets[0].target, cst.Name)
                and original.targets[0].target.value in ('verbose_name', 'verbose_name_plural')
                and is_arabic_literal(original.value)):
            self.count += 1
            return updated.with_changes(value=wrap(original.value))
        return updated

    def visit_Arg(self, node):
        if node.keyword and node.keyword.value == 'choices':
            self.in_choices += 1

    def leave_Arg(self, original, updated):
        if original.keyword and original.keyword.value == 'choices':
            self.in_choices -= 1
        if self.skip_depth or not is_arabic_literal(original.value):
            return updated
        if self.mode == 'models':
            kw = original.keyword.value if original.keyword else None
            if kw in MODEL_KWARGS:
                self.count += 1
                return updated.with_changes(value=wrap(original.value))
            if kw is None:
                parent = self.get_metadata(ParentNodeProvider, original)
                fname = cst.Module([]).code_for_node(parent.func) if isinstance(parent, cst.Call) else ''
                if fname.endswith(('Field', 'ForeignKey', 'OneToOneField', 'ManyToManyField')) and parent.args[0] is original:
                    self.count += 1
                    return updated.with_changes(value=wrap(original.value))
        return updated

    def leave_Element(self, original, updated):
        # (value, 'label') داخل choices
        if self.mode == 'models' and self.in_choices and not self.skip_depth and is_arabic_literal(original.value):
            parent = self.get_metadata(ParentNodeProvider, original)
            if isinstance(parent, cst.Tuple) and len(parent.elements) == 2 and parent.elements[1] is original:
                self.count += 1
                return updated.with_changes(value=wrap(original.value))
        return updated

    def leave_Assign_value(self, node):
        return node

    # ---- admin.py: كل النصوص العربية ----
    def leave_SimpleString(self, original, updated):
        return updated

    def _admin_wrap(self, original, updated):
        if self.mode != 'admin' or self.skip_depth or not is_arabic_literal(original):
            return updated
        parent = self.get_metadata(ParentNodeProvider, original)
        if isinstance(parent, cst.ConcatenatedString):
            return updated  # يُلف على مستوى السلسلة كاملة
        if isinstance(parent, cst.DictElement) and parent.key is original:
            return updated
        if isinstance(parent, cst.Expr):  # docstrings
            return updated
        self.count += 1
        return wrap(updated)

    def leave_SimpleString(self, original, updated):  # noqa: F811
        return self._admin_wrap(original, updated)

    def leave_ConcatenatedString(self, original, updated):
        return self._admin_wrap(original, updated)


def ensure_import(code):
    if re.search(r'^from django\.utils\.translation import .*gettext_lazy as _\b', code, re.M):
        return code
    if re.search(r'^\s*(_\s*=|for _ in|def _\()', code, re.M):
        raise SystemExit('الاسم _ مستخدم في الملف — راجع يدوياً')
    line = 'from django.utils.translation import gettext_lazy as _\n'
    # بعد آخر import في رأس الملف
    lines = code.split('\n')
    idx = 0
    for i, l in enumerate(lines[:200]):
        if l.startswith(('import ', 'from ')) and not l.rstrip().endswith('('):
            idx = i + 1
        elif l.startswith(('import ', 'from ')):
            j = i
            while j < len(lines) and ')' not in lines[j]:
                j += 1
            idx = j + 1
    lines.insert(idx, line.rstrip('\n'))
    return '\n'.join(lines)


def main(paths):
    for path in paths:
        mode = 'models' if path.endswith('models.py') else 'admin'
        src = open(path, encoding='utf-8').read()
        wrapper = cst.MetadataWrapper(cst.parse_module(src))
        t = Wrapper(mode)
        out = wrapper.visit(t).code
        if t.count:
            out = ensure_import(out)
            compile(out, path, 'exec')
            open(path, 'w', encoding='utf-8').write(out)
        print(f'{path}: wrapped {t.count}')


if __name__ == '__main__':
    main(sys.argv[1:])
