# -*- coding: utf-8 -*-
"""الصيغة الموحّدة: سطرٌ لكل حسابِ مندوبٍ في كل يوم.

كل منصةٍ تملأ ما عندها وتترك الباقي صفراً - Keeta تعطي الحضور والطلبات،
وغيرها قد يعطي الطلبات وحدها. والمؤشر الذي لا مقام له عند مندوبٍ
(ساعات مطلوبة صفر مثلاً) يُستبعد من درجته ولا يُحسب صفراً عليه.
"""
import pytz

from odoo import api, fields, models

from .adapters import RIYADH

# ما يُجمع من السطر اليومي إلى بطاقة الفترة واللوحة - مصدرٌ واحد للاثنين.
SUM_FIELDS = (
    'orders_delivered', 'orders_cancelled', 'required_days', 'present_days',
    'required_hours', 'worked_hours', 'effective_hours', 'leave_count',
    'leave_hours', 'late_count', 'late_minutes', 'early_leave_count',
    'early_leave_minutes', 'missed_punches', 'active_days',
    'orders_pushed', 'late_orders', 'major_delay_orders', 'premarked_orders',
    'negative_feedback_orders', 'positive_feedback_orders', 'complaint_orders',
    'orders_15min', 'orders_20min', 'orders_30min', 'valid_order_minutes',
    'delivery_minutes', 'pickup_minutes', 'transit_minutes',
    'absent_days', 'shift_orders', 'kpi_orders',
)


class CourierKpiDaily(models.Model):
    _name = 'courier.kpi.daily'
    _description = 'Courier Daily Performance'
    _order = 'date desc, id desc'

    account_id = fields.Many2one(
        'courier.kpi.account', string='Courier Account', required=True,
        ondelete='cascade', index=True)
    date = fields.Date(string='Date', required=True, index=True)
    platform_id = fields.Many2one(
        related='account_id.platform_id', store=True, index=True,
        string='Platform')
    # مخزَّنٌ مرتبط: حين يُربط الحساب بموظفٍ متأخراً تنتقل إليه أيامه
    # السابقة كلُّها تلقائياً - لا إعادة استيراد.
    employee_id = fields.Many2one(
        related='account_id.employee_id', store=True, index=True,
        string='Employee')
    company_id = fields.Many2one(
        related='account_id.company_id', store=True, index=True,
        string='Company')
    batch_id = fields.Many2one(
        'courier.kpi.batch', string='Import Batch', ondelete='set null')

    orders_delivered = fields.Integer(string='Delivered Orders')
    shift_orders = fields.Integer(
        string='Orders in Shift',
        help='Orders the platform counted in the attendance record of this '
             'shift, including those delivered after midnight in a night '
             'shift.')
    has_shift_orders = fields.Boolean(string='Has Orders in Shift')
    # الطلبات التي يُقاس بها المندوب: الإنتاجية والتارقت والمستحقات.
    # المنصة تقرّر: بالوردية (سجل الحضور) أو بيوم التقويم (لوحة التوصيل).
    kpi_orders = fields.Integer(
        string='Counted Orders', compute='_compute_kpi_orders', store=True,
        help='The orders the courier is measured and paid by: orders in '
             'shift or delivered orders of the calendar day, as set on the '
             'platform.')
    orders_cancelled = fields.Integer(string='Cancelled Orders')
    required_days = fields.Float(string='Scheduled Days')
    present_days = fields.Float(string='Attended Days')
    required_hours = fields.Float(string='Scheduled Hours')
    worked_hours = fields.Float(string='Attended Hours')
    effective_hours = fields.Float(string='Effective Hours')
    leave_count = fields.Integer(string='Leaves')
    leave_hours = fields.Float(string='Leave Hours')
    late_count = fields.Integer(string='Late Arrivals')
    late_minutes = fields.Float(string='Late Minutes')
    early_leave_count = fields.Integer(string='Early Leaves')
    early_leave_minutes = fields.Float(string='Early Leave Minutes')
    missed_punches = fields.Integer(string='Missed Check-ins/outs')
    # مؤشرات التوصيل (لوحة التوصيل في البوابة). تُحفظ أعداداً ومجاميع لا
    # نسباً ومتوسطات: نسبةُ يومين لا تُجمع، أما عدداهما فيُجمعان ثم يُقسمان.
    orders_pushed = fields.Integer(string='Pushed Orders')
    late_orders = fields.Integer(string='Late Orders')
    major_delay_orders = fields.Integer(string='Major Delay Orders')
    premarked_orders = fields.Integer(string='Pre-marked Delivered Orders')
    negative_feedback_orders = fields.Integer(string='Negative Feedback Orders')
    positive_feedback_orders = fields.Integer(string='Positive Feedback Orders')
    complaint_orders = fields.Integer(string='Complaint Orders')
    orders_15min = fields.Integer(string='Orders within 15 min')
    orders_20min = fields.Integer(string='Orders within 20 min')
    orders_30min = fields.Integer(string='Orders within 30 min')
    valid_order_minutes = fields.Float(string='Valid Order Minutes')
    delivery_minutes = fields.Float(string='Total Delivery Minutes')
    pickup_minutes = fields.Float(string='Total Pickup Minutes')
    transit_minutes = fields.Float(string='Total In-transit Minutes')
    # البصمة نفسها، لا مجاميعها وحدها: «متى دخل» سؤالُ المشرف كل صباح.
    check_in = fields.Datetime(string='Check-in')
    check_out = fields.Datetime(string='Check-out')
    shift = fields.Char(string='Shift')
    shift_start = fields.Datetime(string='Shift Start')
    shift_end = fields.Datetime(string='Shift End')
    # قبل نهاية الوردية لا غياب ولا بصمةٌ ناقصة. صفٌّ بلا نافذة ورديةٍ
    # (ملفٌّ مستورد) منتهٍ كما كان.
    shift_ended = fields.Boolean(
        string='Shift Ended', default=True,
        help='Absence and a missing check-out are counted only once the '
             'shift has ended.')
    attendance_status = fields.Char(string='Attendance Status')
    # يومُ نشاط: حضر أو سلّم طلبات. منصةٌ تعطي الطلبات بلا حضور (ملف لوحة
    # التوصيل مثلاً) تبقى إنتاجيتها مقيسة - بالطلبات لكل يوم نشاط.
    active_days = fields.Float(
        string='Active Days', compute='_compute_active_days', store=True)

    # غيابٌ بلا إذن: يومٌ مجدول لم يحضره ولا إجازة فيه. النظام لا يعرف إذن
    # المشرف، فيُعدّ آلياً ويُعفي المشرفُ ما كان بإذنه قبل إقفال الشهر.
    absence_excused = fields.Boolean(
        string='Absence Excused',
        help='The supervisor approved this absence: it is not counted as an '
             'unexcused absence.')
    absent_days = fields.Float(
        string='Unexcused Absence', compute='_compute_absent_days',
        store=True)

    @api.depends('required_days', 'present_days', 'leave_count',
                 'leave_hours', 'absence_excused', 'shift_ended')
    def _compute_absent_days(self):
        for rec in self:
            rec.absent_days = 1.0 if (
                rec.required_days > 0 and not rec.present_days
                and not rec.leave_count and not rec.leave_hours
                and not rec.absence_excused and rec.shift_ended) else 0.0

    @api.depends('orders_delivered', 'shift_orders', 'has_shift_orders',
                 'orders_pushed', 'platform_id.orders_basis')
    def _compute_kpi_orders(self):
        """بالوردية: عدّاد الوردية إن وصل. ويومٌ فيه لوحة توصيلٍ بلا وردية -
        بعد منتصف ليل ورديةٍ سابقة في يوم راحته - صفر: طلباته في عدّاد تلك
        الوردية، فلا تُعدّ مرتين. وبالتقويم: طلبات لوحة التوصيل أو الملف،
        وعدّاد الوردية إن لم يصل غيره."""
        for rec in self:
            if rec.platform_id.orders_basis == 'shift':
                if rec.has_shift_orders:
                    rec.kpi_orders = rec.shift_orders
                elif rec.orders_pushed:
                    rec.kpi_orders = 0
                else:
                    rec.kpi_orders = rec.orders_delivered
            elif rec.orders_delivered or rec.orders_pushed \
                    or not rec.has_shift_orders:
                rec.kpi_orders = rec.orders_delivered
            else:
                rec.kpi_orders = rec.shift_orders

    @api.model
    def _cron_close_shifts(self, now=None):
        """الورديات التي انتهت منذ آخر مزامنة: يُعدّ غيابُها وبصمتُها
        الناقصة الآن، لا عند مزامنةٍ قد لا تأتي (ملفٌّ استُورد ظهراً)."""
        now = now or fields.Datetime.now()
        today = pytz.utc.localize(now).astimezone(RIYADH).date()
        rows = self.sudo().search([
            ('shift_ended', '=', False), '|', ('shift_end', '<=', now),
            '&', ('shift_end', '=', False), ('date', '<', today)])
        if not rows:
            return False
        unclosed = rows.filtered(lambda r: r.check_in and not r.check_out)
        (rows - unclosed).write({'shift_ended': True})
        unclosed.write({'shift_ended': True, 'missed_punches': 1})
        self.env['courier.kpi.period'].sudo().search(
            [('state', '=', 'open')]).action_compute()
        return True

    def write(self, vals):
        result = super().write(vals)
        if 'absence_excused' in vals and self:
            # إعفاءُ غيابٍ يغيّر المستحقات: تُعاد الفترات المفتوحة الآن.
            self.env['courier.kpi.period'].sudo().search(
                [('state', '=', 'open')]).action_compute()
        return result

    def action_excuse_absence(self):
        self.filtered('absent_days').write({'absence_excused': True})
        return True

    def action_unexcuse_absence(self):
        self.filtered('absence_excused').write({'absence_excused': False})
        return True

    @api.depends('kpi_orders', 'present_days')
    def _compute_active_days(self):
        for rec in self:
            rec.active_days = 1.0 if (rec.kpi_orders > 0
                                      or rec.present_days > 0) else 0.0

    @api.model
    def _main_accounts(self, domain):
        """{id الموظف: حسابه الرئيسي في المدى} - الأكثر طلباتٍ ثم أيام نشاط.
        منه تُؤخذ منصة الموظف ومدينته لأهدافه، وعليه مبلغ شريحته."""
        best = {}
        for employee, account, orders, active in self._read_group(
                domain + [('employee_id', '!=', False)],
                ['employee_id', 'account_id'],
                ['kpi_orders:sum', 'active_days:sum']):
            key = (orders, active, -account.id)
            if employee.id not in best or key > best[employee.id][0]:
                best[employee.id] = (key, account)
        return {emp: account for emp, (_key, account) in best.items()}

    _account_date_uniq = models.Constraint(
        'unique(account_id, date)',
        'This courier account already has a row for this day.')
