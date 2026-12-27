# -*- coding: utf-8 -*-
"""السلفةُ وكشفُ الحساب في «طلباتي».

**السلفة** تبقى سجلَّ السداد البنكي نفسه بمساره (مدير المشروع ← المدير
العام ← الصرف)، وهنا تُعرض في قائمة المندوب بجانب طلباته الأخرى فقط.

**كشف الحساب** يُصدَر آلياً عند الموافقة من **كشف الموظف الرسميّ** في
السداد البنكي (ذمم الموظف 211201 وما يتّصل بها) - لا كشفاً ثانياً يُبنى
هنا. فالرقمُ له موضعٌ واحد كما قُرّر، والمحاسبُ يضغط زرّاً واحداً بدل
أن يطبع الكشف ويرفعه بيده.
"""
import base64

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .driver_account import OPEN_ADVANCE_STATES

STATEMENT_REPORT = 'bank_settlement.action_report_hr_employee_statement'

# حالةُ السلفة في سجلّها ← حالتُها في قائمة المندوب.
ADVANCE_STATE_MAP = {
    'draft': 'new',
    'waiting_approval': 'new',
    'pm_approved': 'in_progress',
    'approved': 'in_progress',
    'paid': 'done',
    'rejected': 'rejected',
}


class QuickDeliveryDriverRequest(models.Model):
    _inherit = 'quick.delivery.driver.request'

    @api.model
    def _qd_app_types(self, driver):
        types = super()._qd_app_types(driver)
        # المساران موجودان من قبل وتناديهما التطبيقاتُ المثبَّتة - فلا
        # يُبدَّلان، ويُعلَن عنهما هنا فقط.
        types.insert(0, {
            'code': 'advance',
            'options_url': '/api/v1/driver/account',
            'submit_url': '/api/v1/driver/advance/request',
        })
        return types

    @api.model
    def _qd_app_items(self, driver):
        items = super()._qd_app_items(driver)
        if not driver.employee_id:
            return items
        Advance = self.env['bank.settlement.advance'].sudo()
        labels = dict(Advance._fields['state']._description_selection(self.env))
        # المرفوضةُ تُؤرشَف في السداد البنكي (active=False): بلا هذا لا يرى
        # المندوبُ رفضَ سلفته أبداً، فيظنّها ما زالت تنتظر.
        advances = Advance.with_context(active_test=False).search(
            [('employee_id', '=', driver.employee_id.id)],
            order='id desc', limit=20)
        for adv in advances:
            state = ADVANCE_STATE_MAP.get(adv.state, 'in_progress')
            response = ''
            if adv.state == 'rejected':
                response = adv.rejection_reason or ''
            elif adv.state in OPEN_ADVANCE_STATES:
                response = labels.get(adv.state, '')
            items.append({
                'id': 'adv-%s' % adv.id,
                'name': adv.name,
                'type': 'advance',
                'state': state,
                'summary': '%s %s · %s' % (
                    '{:,.0f}'.format(adv.amount), _('ر.س'),
                    adv.advance_reason_id.display_name or ''),
                'description': '',
                'submitted_at': fields.Datetime.to_string(adv.create_date)
                if adv.create_date else '',
                'responded_at': fields.Datetime.to_string(adv.write_date)
                if state in ('done', 'rejected') and adv.write_date else '',
                'response': response,
                'has_file': False,
                'filename': '',
                'can_cancel': False,
            })
        return items

    # ------------------------------------------------------------------
    # كشف الحساب: الموافقةُ هي الإصدار
    # ------------------------------------------------------------------
    def action_qd_issue_statement(self):
        """يُصدر كشفَ الموظف الرسميّ للفترة المطلوبة ويُرسله للمندوب.

        المعالجُ نفسُه الذي يطبع منه المحاسب - بنفس فحوصه وقالبه وشركة
        الموظف في الترويسة. و sudo لأن المحاسب قد لا يملك صلاحية
        المعالج، والموافقةُ على الطلب هي ما يُخوّله.
        """
        for rec in self:
            if rec.request_type != 'statement':
                raise UserError(_('هذا ليس طلب كشف حساب.'))
            if rec.state not in ('new', 'in_progress'):
                raise UserError(_('هذا الطلب مغلق بالفعل.'))
            employee = rec.driver_id.employee_id
            if not employee:
                raise UserError(_(
                    'لا ملف موظف مرتبط بهذا المندوب - اربطه أولاً، فالكشف '
                    'يُقرأ من حساب الموظف.'))
            wizard = self.env['bank.settlement.employee.statement.wizard'].sudo(
            ).create({
                'employee_id': employee.id,
                'date_mode': 'custom',
                'date_from': rec.period_from,
                'date_to': rec.period_to,
            })
            content, _kind = self.env['ir.actions.report'].sudo(
            )._render_qweb_pdf(STATEMENT_REPORT, wizard.ids)
            rec.write({
                'response_file': base64.b64encode(content),
                'response_filename': _('كشف حساب %(start)s إلى %(end)s.pdf') % {
                    'start': rec.period_from, 'end': rec.period_to},
                'response_note': rec.response_note or _(
                    'كشف حسابك الرسمي من %(start)s إلى %(end)s مرفق.') % {'start': rec.period_from,
                                    'end': rec.period_to},
            })
            rec.action_done()
        return True
