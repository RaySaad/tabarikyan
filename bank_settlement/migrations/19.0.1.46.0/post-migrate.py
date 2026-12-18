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
فيُحصى هنا ويُسجَّل ليُرى.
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

    # والقيودُ التي رُحِّلت بتاريخٍ غير تاريخ حوالتها: تُحصى ولا تُمسّ.
    cr.execute("""
        SELECT count(*)
          FROM bank_settlement_advance_disbursement d
          JOIN account_move m ON m.id = d.move_id
         WHERE d.state = 'posted'
           AND m.state = 'posted'
           AND m.date <> d.date
    """)
    mismatched = cr.fetchone()[0]

    if filled:
        _logger.warning(
            'السداد البنكي: مُلئ "تاريخ التحويل" في %d سلفة من سطور '
            'دفعاتها.', filled)
    if mismatched:
        _logger.warning(
            'السداد البنكي: %d قيدَ صرفٍ مُرحَّلٍ تاريخُه يخالف تاريخ '
            'حوالته - لم تُمسّ. راجعها مع المحاسب: ما بقي داخل شهره '
            'يُترك، وما عبر شهراً يُعكَس ويُعاد.', mismatched)
