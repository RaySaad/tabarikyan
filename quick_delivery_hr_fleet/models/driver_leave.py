# -*- coding: utf-8 -*-
"""الإجازة من تطبيق المندوب - من رصيده في تطبيق الإجازات.

**الرصيد** يُستحقّ شهرياً حسب نظام العمل: 21 يوماً في السنة (1.75 كلَّ
شهر)، و30 يوماً بعد خمس سنوات خدمة (2.5 كلَّ شهر).

**ويبدأ الاستحقاقُ من يوم إنشاء التخصيص لا من تاريخ التعيين:** إجازاتُ
ما قبل أودو لم تُسجَّل، فحسابُها من التعيين يُظهر لمندوبٍ عمرُه ستُّ
سنواتٍ رصيداً فوق 130 يوماً. والرصيدُ الافتتاحيّ الحقيقيّ تُدخله الموارد
البشرية بتخصيصٍ عاديّ، فيُجمع مع المستحقّ.

**والترحيلُ كاملٌ بلا سقف:** خطّةُ أودو بلا ترحيلٍ تُصفّر غيرَ المستعمل في
أول كلّ سنة - وهذا يُضيّع على المندوب حقّه.

**ويوافق عليها مدير المشروع:** نوعُ الإجازة يُعتمد من "معتمِد الموظف"،
وإن لم يكن له معتمِدٌ عُيِّن مديرُ مشروعه.
"""
import logging
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import SUPERUSER_ID, api, fields, models, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

LEAVE_TYPE = 'quick_delivery_hr_fleet.leave_type_driver_annual'
PLAN_21 = 'quick_delivery_hr_fleet.accrual_plan_driver_21'
PLAN_30 = 'quick_delivery_hr_fleet.accrual_plan_driver_30'
SENIORITY_YEARS = 5
# إجازةٌ أطول من شهرين تُرتَّب مع الموارد البشرية مباشرةً.
MAX_LEAVE_DAYS = 60

LEAVE_STATE_MAP = {
    'confirm': 'new',
    'validate1': 'in_progress',
    'validate': 'done',
    'refuse': 'rejected',
    'cancel': 'cancelled',
}


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def _qd_service_start(self):
        """بدايةُ الخدمة: عقدُه الأول إن وُجد، وإلا يومُ إنشاء ملفّه."""
        self.ensure_one()
        version = False
        for name in ('current_version_id', 'version_id'):
            if name in self._fields and self[name]:
                version = self[name]
                break
        if 'version_ids' in self._fields and self.version_ids:
            dated = self.version_ids.filtered('date_start')
            if dated:
                return min(dated.mapped('date_start'))
        if version and 'date_start' in version._fields and version.date_start:
            return version.date_start
        return (self.create_date or fields.Datetime.now()).date()

    def _qd_is_senior(self, on_date=None):
        self.ensure_one()
        on_date = on_date or fields.Date.context_today(self)
        return self._qd_service_start() + relativedelta(
            years=SENIORITY_YEARS) <= on_date

    def _qd_leave_allocation(self):
        """تخصيصُ الاستحقاق الشهريّ الساري، ويُنشأ إن غاب.

        يُستدعى حين يفتح المندوب نموذجَ الإجازة: فلا ينتظر رصيدُه أن
        تتذكّره الموارد البشرية.
        """
        self.ensure_one()
        env = self.env(user=SUPERUSER_ID)
        leave_type = env.ref(LEAVE_TYPE)
        Allocation = env['hr.leave.allocation']
        current = Allocation.search([
            ('employee_id', '=', self.id),
            ('holiday_status_id', '=', leave_type.id),
            ('allocation_type', '=', 'accrual'),
            ('state', '=', 'validate'),
        ], limit=1)
        if current:
            return current
        plan = env.ref(PLAN_30 if self._qd_is_senior() else PLAN_21)
        allocation = Allocation.create({
            'name': _('إجازة سنوية (استحقاق شهري)'),
            'holiday_status_id': leave_type.id,
            'employee_id': self.id,
            'allocation_type': 'accrual',
            'accrual_plan_id': plan.id,
            'date_from': fields.Date.context_today(self),
            'number_of_days': 0,
        })
        if allocation.state != 'validate':
            allocation.action_approve()
        _logger.info('تخصيص إجازة سنوية بالاستحقاق الشهري للموظف %s (%s)',
                     self.name, plan.name)
        return allocation

    def _qd_leave_balance(self):
        self.ensure_one()
        leave_type = self.env.ref(LEAVE_TYPE).with_user(SUPERUSER_ID)
        data = leave_type.get_allocation_data(self)
        for item in data.get(self, []):
            if item[3] == leave_type.id:
                return round(item[1].get('virtual_remaining_leaves', 0.0), 2)
        return 0.0

    @api.model
    def _cron_qd_leave_seniority(self):
        """من بلغ خمس سنوات ينتقل إلى 2.5 يوم شهرياً.

        لا يُغلق التخصيصُ القديم بتاريخ نهاية: رصيدُ تخصيصٍ منتهٍ لا يُصرف
        على إجازةٍ بعده، فيضيع ما جمعه. بل يُجمَّد على ما بلغه (عاديٌّ لا
        استحقاق فيه)، ويبدأ تخصيصٌ جديدٌ بالخطّة الأعلى - والرصيدُ مجموعُهما.
        """
        env = self.env(user=SUPERUSER_ID)
        plan_21 = env.ref(PLAN_21)
        plan_30 = env.ref(PLAN_30)
        today = fields.Date.context_today(self)
        allocations = env['hr.leave.allocation'].search([
            ('accrual_plan_id', '=', plan_21.id),
            ('state', '=', 'validate'),
            ('allocation_type', '=', 'accrual'),
        ])
        moved = 0
        for allocation in allocations:
            employee = allocation.employee_id
            if not employee or not employee._qd_is_senior(today):
                continue
            earned = allocation.number_of_days
            if earned <= 0:
                # لا رصيدَ فيه يُحفظ: تُبدَّل خطّتُه مباشرةً.
                allocation.write({'accrual_plan_id': plan_30.id})
            else:
                # الأيامُ تُكتب مع النوع في كتابةٍ واحدة: تحويلُ النوع وحده
                # يُعيد أودو به حسابَ الأيام فيُصفّرها - فيخسر المندوب
                # رصيدَه يومَ يبلغ خمس سنوات.
                allocation.write({'allocation_type': 'regular',
                                  'number_of_days': earned})
                employee.with_env(env)._qd_leave_allocation()
            moved += 1
        if moved:
            _logger.info('انتقل %d موظفاً إلى استحقاق 30 يوماً سنوياً.', moved)
        return moved


class HrLeave(models.Model):
    _inherit = 'hr.leave'

    def _action_validate(self, check_state=True):
        result = super()._action_validate(check_state=check_state)
        self._qd_excuse_kpi_absence()
        return result

    def _qd_excuse_kpi_absence(self):
        """الإجازةُ المعتمدة تُعفي غيابَ أيامها في مؤشرات المناديب.

        كان المشرفُ يُعفيه يدوياً قبل إقفال الشهر، فإن نسي ظهر للمندوب
        "غياب" في أيام إجازته المعتمدة. ومؤشراتُ المناديب وحدةٌ اختيارية:
        بلا تثبيتها لا يُفعل شيء.
        """
        if 'courier.kpi.daily' not in self.env:
            return
        Daily = self.env['courier.kpi.daily'].sudo()
        for leave in self.filtered(lambda rec: rec.state == 'validate'):
            if not leave.employee_id or not leave.request_date_from:
                continue
            rows = Daily.search([
                ('employee_id', '=', leave.employee_id.id),
                ('date', '>=', leave.request_date_from),
                ('date', '<=', leave.request_date_to or leave.request_date_from),
                ('absence_excused', '=', False),
            ])
            if rows:
                rows.write({'absence_excused': True})


class QuickDeliveryDriverRequest(models.Model):
    _inherit = 'quick.delivery.driver.request'

    @api.model
    def _qd_app_types(self, driver):
        types = super()._qd_app_types(driver)
        types.insert(0, {
            'code': 'leave',
            'options_url': '/api/v1/driver/leave/options',
            'submit_url': '/api/v1/driver/leave/request',
        })
        return types

    @api.model
    def _qd_app_items(self, driver):
        items = super()._qd_app_items(driver)
        employee = driver.employee_id
        if not employee:
            return items
        Leave = self.env['hr.leave'].with_user(SUPERUSER_ID)
        labels = dict(Leave._fields['state']._description_selection(self.env))
        for leave in Leave.search([('employee_id', '=', employee.id)],
                                  order='id desc', limit=20):
            state = LEAVE_STATE_MAP.get(leave.state, 'in_progress')
            days = leave.number_of_days or 0
            items.append({
                'id': 'leave-%s' % leave.id,
                'name': leave.holiday_status_id.display_name or '',
                'type': 'leave',
                'state': state,
                'summary': '%s – %s · %s' % (
                    leave.request_date_from, leave.request_date_to,
                    _('%(days)s يوم') % {'days': ('%g' % days)}),
                'description': leave.name or '',
                'submitted_at': fields.Datetime.to_string(leave.create_date)
                if leave.create_date else '',
                'responded_at': fields.Datetime.to_string(leave.write_date)
                if state in ('done', 'rejected', 'cancelled') else '',
                'response': labels.get(leave.state, '')
                if state in ('new', 'in_progress') else '',
                'has_file': False,
                'filename': '',
                'can_cancel': leave.state == 'confirm',
                'cancel_url': '/api/v1/driver/leave/%s/cancel' % leave.id,
            })
        return items


class QuickDeliveryDriver(models.Model):
    _inherit = 'quick.delivery.driver'

    def _qd_leave_options(self):
        self.ensure_one()
        employee = self.employee_id
        if not employee:
            return {'can_request': False,
                    'message': _('لا ملف موظف مرتبط بك - راجع الموارد '
                                 'البشرية.')}
        employee._qd_leave_allocation()
        return {
            'can_request': True,
            'balance': employee._qd_leave_balance(),
            'type_name': self.env.ref(LEAVE_TYPE).display_name,
            'senior': employee._qd_is_senior(),
        }

    def _qd_request_leave(self, date_from, date_to, note=''):
        """ينشئ طلب إجازةٍ باسمه في انتظار معتمِده - لا يعتمده هو."""
        self.ensure_one()
        employee = self.employee_id
        if not employee:
            raise UserError(_('لا ملف موظف مرتبط بك - راجع الموارد '
                              'البشرية.'))
        try:
            start = fields.Date.to_date(date_from)
            end = fields.Date.to_date(date_to) or start
        except (TypeError, ValueError):
            start = end = None
        if not start:
            raise UserError(_('اختر تاريخ الإجازة.'))
        today = fields.Date.context_today(self)
        if start < today:
            raise UserError(_('لا تبدأ الإجازة في يومٍ مضى.'))
        if end < start:
            raise UserError(_('نهاية الإجازة قبل بدايتها.'))
        if (end - start) > timedelta(days=MAX_LEAVE_DAYS - 1):
            raise UserError(_('الإجازة الأطول من %(days)s يوماً تُرتَّب مع '
                              'الموارد البشرية مباشرة.') % {'days': MAX_LEAVE_DAYS})

        env = self.env(user=SUPERUSER_ID)
        employee = employee.with_env(env)
        employee._qd_leave_allocation()
        self._qd_ensure_leave_approver(employee)
        try:
            leave = env['hr.leave'].create({
                'holiday_status_id': env.ref(LEAVE_TYPE).id,
                'employee_id': employee.id,
                'request_date_from': start,
                'request_date_to': end,
                'name': (note or '').strip()[:500] or _('من تطبيق المندوب'),
            })
        except ValidationError as error:
            # رسالةُ أودو نفسها: "لا رصيد كافٍ" أو "تتداخل مع إجازة" أوضح
            # للمندوب من رسالةٍ عامّة.
            raise UserError(error.args[0] if error.args else
                            _('تعذّر رفع طلب الإجازة.'))
        _logger.info('طلب إجازة %s من تطبيق المندوب %s (%s → %s)',
                     leave.id, self.name, start, end)
        return leave

    def _qd_ensure_leave_approver(self, employee):
        """مدير المشروع يعتمد - إن لم يكن للموظف معتمِدٌ مُعيَّن.

        مدير المشروع حقلٌ من وحدة السداد البنكي/التوظيف، فيُقرأ إن وُجد.
        ومعتمِدٌ عيّنته الموارد البشرية بيدها لا يُستبدل.
        """
        if employee.leave_manager_id:
            return
        project = employee['project_id'] if 'project_id' in employee._fields \
            else False
        manager = project.user_id if project and 'user_id' in project._fields \
            else False
        if manager:
            employee.write({'leave_manager_id': manager.id})

    def _qd_cancel_leave(self, leave_id):
        self.ensure_one()
        env = self.env(user=SUPERUSER_ID)
        leave = env['hr.leave'].browse(int(leave_id)).exists()
        if not leave or not self.employee_id \
                or leave.employee_id != self.employee_id:
            return False
        if leave.state != 'confirm':
            raise UserError(_('لا تُلغى إلا إجازةٌ لم يعتمدها أحدٌ بعد.'))
        leave._action_user_cancel(_('ألغاها المندوب من التطبيق.'))
        return True
