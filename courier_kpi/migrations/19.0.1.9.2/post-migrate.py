# -*- coding: utf-8 -*-
"""خطة كيمارت وُجدت ولم ترتبط بالمستحقات: تُصلح أسبابها المحتملة كلها.

- الشركة: الخطة صارت لكل الشركات (الشركة اختيارية في الخطط).
- المنصة: إن كانت حسابات المناديب على منصةٍ أخرى بمحوّل Keeta (أُنشئت
  باسم «كيمارت» مثلاً) تُنقل الخطة إليها.
- الأرشفة: إن أُنشئت مؤرشفةً ولا خطةَ فعّالة تتعارض معها تُفعَّل.
ثم تُعاد الفترات المفتوحة.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'kpi_no_recompute': True,
                                             'active_test': False})
    plan = env.ref('courier_kpi.pay_plan_keemart', raise_if_not_found=False)
    if plan:
        vals = {'company_id': False}
        Account = env['courier.kpi.account']
        if not Account.search_count([('platform_id', '=',
                                      plan.platform_id.id)]):
            counts = Account._read_group(
                [('platform_id.adapter', '=', 'keeta')], ['platform_id'],
                ['__count'])
            if counts:
                vals['platform_id'] = max(counts, key=lambda r: r[1])[0].id
        plan.write(vals)
        if not plan.active:
            twins = plan.search([
                ('id', '!=', plan.id), ('active', '=', True),
                ('platform_id', '=', plan.platform_id.id),
                ('date_from', '=', plan.date_from),
            ]).filtered(lambda p: not (p.city or '').strip())
            if not twins:
                plan.active = True
    env['courier.kpi.period'].with_context(active_test=True).search(
        [('state', '=', 'open')]).action_compute()
