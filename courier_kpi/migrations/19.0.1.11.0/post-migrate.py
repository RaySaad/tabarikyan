# -*- coding: utf-8 -*-
"""طلبات Keeta بالوردية، والغياب بعد نهاية الوردية.

- Keeta تُعدّ بالوردية: طلبات وردية 2 م - 2 ص كلُّها على يوم بدايتها.
- عدّاد الوردية لم يكن يُحفظ (كانت لوحة التوصيل تكتب فوقه)، فتأخذ أيامُ
  الحضور السابقة طلباتِ يومها مؤقتاً حتى يُعاد سحبها من الوكيل («سحب فترة
  سابقة»). يومٌ بلا حضور - بعد منتصف ليل ورديةٍ سابقة - يبقى صفراً، فلا
  تُعدّ طلباته مرتين.
- نافذة الوردية تُقرأ من نصّها، والوردية التي لم تنتهِ لا غياب فيها.
"""
import datetime as dt

from odoo import SUPERUSER_ID, api

from odoo.addons.courier_kpi.models.adapters import shift_window


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'kpi_no_recompute': True})
    Daily = env['courier.kpi.daily']

    cr.execute("""
        UPDATE courier_kpi_daily
           SET shift_orders = orders_delivered, has_shift_orders = TRUE
         WHERE NOT COALESCE(has_shift_orders, FALSE)
           AND (required_days > 0 OR present_days > 0
                OR COALESCE(shift, '') != '')
    """)

    now = dt.datetime.utcnow()
    cr.execute("SELECT id, date, shift FROM courier_kpi_daily "
               "WHERE COALESCE(shift, '') != ''")
    for row_id, day, text in cr.fetchall():
        start, end = shift_window(text, day)
        if start:
            cr.execute("""
                UPDATE courier_kpi_daily
                   SET shift_start = %s, shift_end = %s, shift_ended = %s
                 WHERE id = %s
            """, (start, end, end <= now, row_id))
    cr.execute("UPDATE courier_kpi_daily SET shift_ended = TRUE "
               "WHERE shift_ended IS NULL")
    env.invalidate_all()

    env['courier.kpi.platform'].with_context(active_test=False).search(
        [('adapter', '=', 'keeta')]).write({'orders_basis': 'shift'})

    rows = Daily.search([])
    for name in ('kpi_orders', 'active_days', 'absent_days'):
        env.add_to_compute(Daily._fields[name], rows)
    env.flush_all()

    env['courier.kpi.period'].with_context(kpi_no_recompute=False).search(
        [('state', '=', 'open')]).action_compute()
