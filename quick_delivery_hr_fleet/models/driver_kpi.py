# -*- coding: utf-8 -*-
"""أداءُ المندوب من مؤشرات المناديب - في الصفحة الأولى من تطبيقه.

المصدرُ بياناتُ المنصّة نفسها (كيمارت، كيتا، جاهز، هنقرستيشن) كما
يجلبها تطبيق المؤشرات يومياً: الطلباتُ بالوردية، والحضور، والساعاتُ
الفعّالة. ولا يُحسب هنا من طلبات التوصيل - تلك خدمةٌ أخرى.

**ومؤشراتُ المناديب وحدةٌ اختيارية:** لا يعتمد عليها هذا الجسر، فيُسأل
عنها السجلُّ وقت التشغيل. بلا تثبيتها يعود الملخّص "غير متاح" ولا تظهر
البطاقة - ولا يُفرض تثبيتُها حيث لم يُقرَّر بعد.
"""
from odoo import fields, models


def _pct(part, whole):
    return round(100.0 * part / whole) if whole else None


class QuickDeliveryDriver(models.Model):
    _inherit = 'quick.delivery.driver'

    def _qd_kpi_summary(self):
        self.ensure_one()
        if 'courier.kpi.daily' not in self.env:
            return {'available': False}
        employee = self.employee_id
        if not employee:
            return {'available': False}
        env = self.env(su=True)
        Daily = env['courier.kpi.daily']
        today = fields.Date.context_today(self)
        month_start = today.replace(day=1)
        rows = Daily.search([('employee_id', '=', employee.id),
                             ('date', '>=', month_start),
                             ('date', '<=', today)], order='date desc')
        if not rows:
            return {'available': False}

        today_rows = rows.filtered(lambda rec: rec.date == today)
        latest = rows[:1]
        account = latest.account_id
        platform = latest.platform_id

        target = 0
        Plan = env.get('courier.kpi.pay.plan')
        if Plan is not None and platform:
            plan = Plan._for(employee.company_id or env.company, today,
                             platform.id, account.city if account else '')
            target = plan.daily_target if plan else 0

        worked = sum(rows.mapped('worked_hours'))
        effective = sum(rows.mapped('effective_hours'))
        required = sum(rows.mapped('required_days'))
        present = sum(rows.mapped('present_days'))
        orders_today = sum(today_rows.mapped('kpi_orders'))
        # يومُ اليوم لم يكتمل: أيامُ الهدف تُعدّ من الأيام المنتهية وحدها.
        closed = rows.filtered(lambda rec: rec.date < today
                               and (rec.present_days or rec.kpi_orders))
        hit_days = len(closed.filtered(
            lambda rec: target and rec.kpi_orders >= target))

        score = {}
        Card = env.get('courier.kpi.scorecard')
        if Card is not None:
            card = Card.search([('employee_id', '=', employee.id),
                                ('date_from', '<=', today),
                                ('date_to', '>=', today)], limit=1)
            if card and card.has_score:
                score = {
                    'value': round(card.score, 1),
                    'band': card.band_id.display_name or '',
                    'rank': card.rank or 0,
                    'of': Card.search_count([('period_id', '=', card.period_id.id),
                                             ('has_score', '=', True)]),
                }

        stamp = max(rows.mapped('write_date'))
        return {
            'available': True,
            'platform': platform.display_name or '',
            'updated_at': fields.Datetime.to_string(stamp) if stamp else '',
            'today': {
                'orders': orders_today,
                'target': target,
                'shift_running': bool(today_rows.filtered(
                    lambda rec: not rec.shift_ended)),
            },
            'month': {
                'orders': sum(rows.mapped('kpi_orders')),
                'target_days': hit_days,
                'closed_days': len(closed),
                'attendance_pct': _pct(present, required),
                'present_days': present,
                'required_days': required,
                'late': sum(rows.mapped('late_count')),
                'absent': sum(rows.mapped('absent_days')),
                # ساعاتٌ فعّالةٌ كما تحسبها المنصّة. منصّةٌ لا تُعطيها تعود
                # فارغةً لا صفراً: "غير متاح" أصدقُ من 0%.
                'activity_pct': _pct(effective, worked) if effective else None,
                'worked_hours': round(worked, 1),
            },
            'score': score,
        }
