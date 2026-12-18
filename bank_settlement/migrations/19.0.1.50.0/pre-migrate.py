# -*- coding: utf-8 -*-
"""تنظيفُ سجلّات معالج الإرجاع المتروكة قبل إضافة قيد "غير فارغ".

استُبدل حقلُ "الإرجاع إلى مرحلة" بسؤالٍ عن نطاق التصحيح، والحقلُ
الجديد إلزاميّ - فحاولت أودو إضافة قيد NOT NULL على العمود ووجدت
صفوفاً قديمةً فارغة، فامتنعت وحذّرت:

    column "correction_scope" ... contains null values
    Missing not-null constraint on ...correction_scope

والتحذيرُ غيرُ مؤذٍ: الإلزامُ مفروضٌ في بايثون على كل حال، والنموذج
عابر (TransientModel) فصفوفُه تُكنس تلقائياً. لكنه يتكرّر مع كل
ترقية حتى تُكنس، فيُشوّش على ما يستحقّ القراءة.

وصفوفُ المعالج العابر **لا قيمة لها بتعريفها**: نافذةُ حوارٍ فُتحت
ولم تُؤكَّد. وحذفُها هنا هو عينُ ما تفعله مكنسةُ أودو الدورية، لكن
قبل محاولة إضافة القيد لا بعدها.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("""
        SELECT table_name FROM information_schema.tables
         WHERE table_name = 'bank_settlement_return_wizard'
    """)
    if not cr.fetchone():
        return
    cr.execute("DELETE FROM bank_settlement_return_wizard")
    if cr.rowcount:
        _logger.info(
            'السداد البنكي: حُذف %d سجلّ معالجِ إرجاعٍ متروك قبل إضافة '
            'قيد "غير فارغ".', cr.rowcount)
