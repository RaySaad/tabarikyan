# -*- coding: utf-8 -*-
"""ملءُ "تاريخ التحويل" في السلف التي صُرفت وهو فارغ.

لمّا صار الصرفُ على دفعات انتقل التاريخُ من بطاقة السلفة إلى معالج
الصرف، فكُتب على سطر الدفعة ولم يُكتب على السلفة. فكلُّ سلفةٍ صُرفت
منذ ذلك اليوم تاريخُها فارغ: العمودُ فارغٌ في القائمة، واللوحةُ
تُبوِّبها بتاريخ الإنشاء بدلاً عنه.

وإصلاحُ الكود لا يرجع بأثر. والتاريخُ الصحيحُ محفوظٌ كاملاً على سطور
الدفعات، فيُنسخ منها - **تاريخُ آخر دفعة**، وهو ما تعرضه البطاقةُ
للدفتر أيضاً.

**ولا تُمسّ القيودُ المحاسبية.** القيدُ المُرحَّلُ لا يُصحَّح بـSQL،
وما رُحِّل بتاريخٍ خطأ يُعالَج قراراً محاسبياً لا هجرةً صامتة -
ويُسمّيه تقريرُ 19.0.1.47.0 واحداً واحداً.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("""
        SELECT table_name FROM information_schema.tables
         WHERE table_name = 'bank_settlement_advance_disbursement'
    """)
    if not cr.fetchone():
        return

    cr.execute("""
        UPDATE bank_settlement_advance a
           SET transfer_date = d.last_date
          FROM (SELECT advance_id, MAX(date) AS last_date
                  FROM bank_settlement_advance_disbursement
                 WHERE state = 'posted'
              GROUP BY advance_id) d
         WHERE a.id = d.advance_id
           AND a.transfer_date IS NULL
    """)
    filled = cr.rowcount

    if filled:
        _logger.warning(
            'السداد البنكي: مُلئ "تاريخ التحويل" في %d سلفة من سطور '
            'دفعاتها.', filled)
