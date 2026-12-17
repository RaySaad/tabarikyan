# -*- coding: utf-8 -*-
"""الشرائح صارت بأرقام الطلبات نفسها، وخطة كيمارت تُنشأ جاهزة.

- خطةٌ كانت شرائحها «فوق التارقت فقط» (تعدّ من 1 بعد التارقت) تُنقل
  شرائحها إلى أرقامها الفعلية: «من 1» مع تارقت 650 تصير «من 651».
- خطة «هيكل رواتب المناديب - كيمارت» كما أرسلها التشغيل، لـKeeta في كل
  المدن من أول الشهر الجاري. إن وُجدت خطةٌ فعّالة للنطاق والتاريخ نفسيهما
  تُنشأ مؤرشفةً فلا تتعارض، ويُفعّلها المسؤول إن أرادها.
"""
from odoo import SUPERUSER_ID, api, fields


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'kpi_no_recompute': True})
    cr.execute("""
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 'courier_kpi_pay_plan'
           AND column_name = 'tier_basis'""")
    if cr.fetchone():
        cr.execute("""
            UPDATE courier_kpi_pay_tier t
               SET from_order = t.from_order + p.orders_target
              FROM courier_kpi_pay_plan p
             WHERE t.plan_id = p.id AND p.tier_basis = 'above'""")
    _keemart_plan(env)
    env['courier.kpi.period'].search(
        [('state', '=', 'open')]).action_compute()


def _keemart_plan(env):
    if env.ref('courier_kpi.pay_plan_keemart', raise_if_not_found=False):
        return
    keeta = env.ref('courier_kpi.platform_keeta', raise_if_not_found=False)
    if not keeta:
        return
    company = keeta.company_id or env.ref('base.main_company')
    start = fields.Date.context_today(env['courier.kpi.pay.plan']).replace(
        day=1)
    Plan = env['courier.kpi.pay.plan'].with_company(company)
    clash = Plan.search([('company_id', '=', company.id),
                         ('platform_id', '=', keeta.id),
                         ('date_from', '=', start)]).filtered(
        lambda p: not (p.city or '').strip())
    plan = Plan.create({
        'name': 'Keemart - هيكل رواتب المناديب',
        'company_id': company.id,
        'platform_id': keeta.id,
        'date_from': start,
        'active': not clash,
        'orders_target': 650,
        'fixed_amount': 2300,
        'fixed_rule': 'target',
        'tier_mode': 'progressive',
        'tier_ids': [(0, 0, {'when': 'reached', 'from_order': n,
                             'amount': a})
                     for n, a in ((651, 4.0), (701, 4.5), (801, 5.0))],
        'missed_tier_mode': 'flat',
        'missed_tier_ids': [(0, 0, {'when': 'missed', 'from_order': n,
                                    'amount': a})
                            for n, a in ((1, 1.0), (501, 2.0), (551, 2.5),
                                         (601, 3.0))],
        'quality_metric': 'ontime_rate',
        'quality_min': 90.0,
        'quality_amount': 1.5,
        'unit_ids': [(0, 0, {'measure': 'late_count', 'amount': -100.0}),
                     (0, 0, {'measure': 'absent_days', 'amount': -300.0})],
        'note': 'مع التارقت (650 طلباً = 25 يومياً × 26 يوماً): 2,300 '
                '(أساسي 500 + بدل ساعات وحافز 1,800)، ثم كل طلبٍ بسعر '
                'شريحته: 651-700 بـ4، 701-800 بـ4.5، 801 فأكثر بـ5.\n'
                'دون التارقت (نموذج 2): كل الطلبات بسعر الشريحة التي بلغها: '
                'حتى 500 بـ1، 501-550 بـ2، 551-600 بـ2.5، 601-649 بـ3.\n'
                'التسليم في الوقت دون 90%: 1.50 لكل توصيلة ناجحة، وتبقى '
                'الخصومات.\n'
                'خصم 100 لكل تأخير، و300 لكل يوم غيابٍ بلا إذن (يُعفي '
                'المشرف المأذون من الأداء اليومي).',
    })
    env['ir.model.data'].create({
        'module': 'courier_kpi', 'name': 'pay_plan_keemart',
        'model': plan._name, 'res_id': plan.id, 'noupdate': True,
    })
