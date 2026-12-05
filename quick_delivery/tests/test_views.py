# -*- coding: utf-8 -*-
"""اتساقُ الصلاحيات في الشاشات.

حقلٌ محصورٌ بمجموعة - `webhook_url` للمدير مثلاً - إذا قرأه عنصرٌ
**غيرُ محصور** في شرط `invisible` أو `readonly`، انكسرت الشاشة لمن
لا يملك المجموعة: العنصرُ يُعرض له، وشرطُه يقرأ حقلاً لا يصله.

وأودو يُحذّر منه عند التحميل ولا يمنعه - **والتحذيرُ يمرّ في سجل
بناءٍ فيه مئة سطر**. وقع هذا فعلاً في شاشة الوسيط، ولم يُكتشف إلا
لأن صاحب النظام قرأ السجل.

فالحارس هنا يُسقط الاختبار بدل أن يُحذّر: الشاشةُ التي تنكسر لنصف
المستخدمين لا تُشحن.
"""
from lxml import etree

from odoo.tests import TransactionCase, tagged

MODIFIERS = ('invisible', 'readonly', 'required', 'column_invisible')


@tagged('post_install', '-at_install')
class TestViewGroupConsistency(TransactionCase):

    def test_no_open_element_reads_a_restricted_field(self):
        views = self.env['ir.ui.view'].search([
            ('model', '!=', False),
        ]).filtered(
            lambda view: (view.get_external_id().get(view.id) or '')
            .startswith('quick_delivery.'))
        self.assertTrue(views, 'لم تُقرأ شاشاتُ الوحدة')

        problems = []
        for view in views:
            model = self.env.get(view.model)
            if model is None:
                continue
            # الحقولُ المحصورة في هذا النموذج وحدها تُفحص.
            walled = {name: field.groups
                      for name, field in model._fields.items()
                      if getattr(field, 'groups', None)}
            if not walled:
                continue
            try:
                arch = etree.fromstring(view.arch_db or '<form/>')
            except etree.XMLSyntaxError:
                continue
            for node in arch.iter():
                if node.get('groups'):
                    continue
                own = node.get('name') if node.tag == 'field' else None
                for attr in MODIFIERS:
                    cond = node.get(attr)
                    if not cond:
                        continue
                    for name in walled:
                        # حقلٌ يقرأ نفسه: أودو يحصره بمجموعته
                        # تلقائياً، فلا التباس.
                        if name == own:
                            continue
                        if _mentions(cond, name):
                            problems.append(
                                '%s: <%s %s="%s"> يقرأ %s (محصور بـ%s)'
                                % (view.name, node.tag, attr, cond[:40],
                                   name, walled[name]))
        self.assertFalse(problems, 'عناصرُ مفتوحة تقرأ حقولاً محصورة:\n'
                         + '\n'.join(problems[:5]))


def _mentions(condition, name):
    """اسمُ الحقل كلمةً قائمة، لا جزءاً من اسمٍ أطول."""
    import re
    return bool(re.search(r'(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])'
                          % re.escape(name), condition))
