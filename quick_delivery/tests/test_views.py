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


@tagged('post_install', '-at_install')
class TestEditableSublistDefaults(TransactionCase):
    """قائمةٌ تُحرَّر في مكانها وحقلُها مشروط: الشرطُ يُملأ تلقائياً.

    حقلُ One2many قد يحمل نطاقاً - `qd_brokered_client_ids` مثلاً
    يشترط "عميل توصيل". والنطاقُ يُصفّي **العرض** ولا يملأ شيئاً، فسطرٌ
    يُنشأ من القائمة بلا ذلك الحقل يُحفظ ثم **يختفي** من أمام من أضافه:
    فيظنّ الحفظ لم ينجح فيُعيده، ثم يُردّ كلُّ طلبٍ لذلك التاجر
    بـunknown_merchant - لأن البحثَ عنه يشترط العلَم نفسه.

    ولا يُحذّر أودو من هذا بحرف. فالحارسُ يطلب `default_<الحقل>` في
    سياق العقدة لكل ورقةٍ في النطاق تُساوي قيمةً ثابتة.
    """

    def test_an_editable_sublist_fills_what_its_domain_requires(self):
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
            try:
                arch = etree.fromstring(view.arch_db or '<form/>')
            except etree.XMLSyntaxError:
                continue
            for node in arch.iter('field'):
                field = model._fields.get(node.get('name') or '')
                if not field or field.type != 'one2many':
                    continue
                # النطاقُ نصّاً يُحسب لحظةَ العرض ولا يُقرأ هنا.
                domain = getattr(field, 'domain', None)
                if not isinstance(domain, (list, tuple)):
                    continue
                sub = node.find('list')
                if sub is None or not sub.get('editable'):
                    continue
                context = node.get('context') or ''
                for leaf in domain:
                    if (not isinstance(leaf, (list, tuple))
                            or len(leaf) != 3 or leaf[1] != '='):
                        continue
                    if not _defaults(context, leaf[0]):
                        problems.append(
                            '%s: %s يُحرَّر في مكانه ونطاقُه يشترط '
                            '%s = %r - ولا default_%s في سياقه'
                            % (view.name, node.get('name'), leaf[0],
                               leaf[2], leaf[0]))
        self.assertFalse(
            problems,
            'قوائمُ تُنشئ سطراً يسقط من نطاقها:\n' + '\n'.join(problems))


def _defaults(context, name):
    """هل يُملأ هذا الحقل تلقائياً في سياق العقدة؟

    السياقُ قد يحمل تعبيراً لا يُقرأ حرفياً، فيُكتفى حينها بوجود
    الاسم: الغرضُ أن يُنبَّه من نسي، لا أن يُحاكَم من كتب تعبيراً.
    """
    return _mentions(context, 'default_%s' % name)


def _mentions(condition, name):
    """اسمُ الحقل كلمةً قائمة، لا جزءاً من اسمٍ أطول."""
    import re
    return bool(re.search(r'(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])'
                          % re.escape(name), condition))
