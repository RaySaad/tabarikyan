# -*- coding: utf-8 -*-
"""تقريرُ قيود الصرف التي تاريخُها يخالف تاريخ حوالتها.

كان التحذيرُ السابق يقول "قيدٌ واحد" ولا يقول أيُّه - فيبقى على من
يقرؤه أن يفتّش بـSQL عن سجلٍّ لا يعرف اسمه. وتحذيرٌ لا يُسمّي ما
يُحذّر منه يُقرأ مرةً ثم يُهمَل.

فصار يُسمّي كلَّ قيدٍ باسمه ومبلغه وتاريخيه، **ويفرز ما يحتاج قراراً
عمّا لا يحتاجه**: الفرقُ داخل الشهر الواحد لا يمسّ أي قائمةٍ مالية،
والفرقُ العابرُ لشهرٍ يُوقع مصروفَ شهرٍ في غيره - وهذا وحدَه ما
يُعرض على المحاسب.

ولا يكتب شيئاً: القيدُ المُرحَّلُ لا يُصحَّح بـSQL، ويُعكَس ويُعاد
من واجهة أودو بقرارٍ محاسبيّ.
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
        SELECT a.name, e.name, d.amount, d.date, m.date, m.name,
               (date_trunc('month', d.date) <> date_trunc('month', m.date))
          FROM bank_settlement_advance_disbursement d
          JOIN account_move m ON m.id = d.move_id
          JOIN bank_settlement_advance a ON a.id = d.advance_id
     LEFT JOIN hr_employee e ON e.id = a.employee_id
         WHERE d.state = 'posted'
           AND m.state = 'posted'
           AND m.date <> d.date
      ORDER BY (date_trunc('month', d.date) <> date_trunc('month', m.date))
               DESC, d.date
    """)
    rows = cr.fetchall()
    if not rows:
        return

    def _name(value):
        """اسمُ الموظف قد يكون jsonb مُترجَماً - يُقرأ أيَّ شكلٍ كان."""
        if isinstance(value, dict):
            return value.get('ar_001') or value.get('en_US') or next(
                iter(value.values()), '؟')
        return value or '؟'

    crossing = [r for r in rows if r[6]]
    same_month = [r for r in rows if not r[6]]

    def _line(row):
        return ('    %s (%s) - %s ر.س | الحوالة %s | القيد %s بتاريخ %s'
                % (row[0], _name(row[1]), row[2], row[3], row[5], row[4]))

    if crossing:
        _logger.warning(
            'السداد البنكي - **تحتاج قرارك**: %d قيدَ صرفٍ وقع في شهرٍ '
            'غير شهر حوالته، فمصروفُ شهرٍ مُسجَّلٌ في غيره. يُعكَس كلٌّ '
            'منها من واجهة أودو ويُعاد بتاريخ حوالته:\n%s',
            len(crossing), '\n'.join(_line(r) for r in crossing))

    if same_month:
        _logger.warning(
            'السداد البنكي - للعلم لا للإجراء: %d قيدَ صرفٍ تاريخُه يخالف '
            'تاريخ حوالته بأيامٍ **داخل الشهر نفسه**. لا أثر على أي قائمةٍ '
            'مالية، وعكسُها كلفةٌ بلا فائدة:\n%s',
            len(same_month), '\n'.join(_line(r) for r in same_month))
