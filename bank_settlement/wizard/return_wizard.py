# -*- coding: utf-8 -*-
from odoo import models, fields
from odoo.exceptions import UserError


class BankSettlementReturnWizard(models.TransientModel):
    """معالج "إرجاع للتصحيح" - يُرجع سجل السداد البنكي إلى مرحلة سابقة
    يختارها المستخدم صراحة (مع الحفاظ على أي موافقة أسبق من تلك المرحلة)
    - بنفس مبدأ اختيار المرحلة المستهدفة في recruitment.return.wizard.
    يفرض تسجيل السبب، بنفس مبدأ reject_wizard.py (res_model/res_id بدل
    Many2one مباشر، لأن الشاشات الخمس نماذج منفصلة)."""
    _name = 'bank.settlement.return.wizard'
    _description = 'معالج إرجاع سجل السداد البنكي للتصحيح'

    # نفس قائمة النماذج المغلقة المستخدمة في بقية معالجات السداد البنكي
    # - انظر الشرح في reject_wizard.py.
    _VALID_RES_MODELS = (
        'bank.settlement.advance',
        'bank.settlement.government.fee',
        'bank.settlement.vehicle.transfer',
        'bank.settlement.medical.insurance',
        'bank.settlement.representative',
    )

    res_model = fields.Char(string='النموذج', required=True)
    res_id = fields.Integer(string='رقم السجل', required=True)
    # لا يُسأل عن المرحلة بل عن الخطأ. والقائمةُ **ثابتةٌ لا تعتمد
    # على سجلٍّ ولا سياق** - وهذا ليس تفصيلاً: دالةُ selection تُستدعى
    # من fields_get() على سجلٍّ فارغ دوماً، وقد فشل إصلاحان سابقان
    # بالاعتماد على السياق فظهرت القائمةُ فارغةً أو من سجلٍّ آخر في
    # الإنتاج مرتين. والترجمةُ إلى مرحلةٍ تقع في الخادم على السجل
    # نفسه (_resolve_correction_target)، حيث يصحّ قراءةُ حالته.
    correction_scope = fields.Selection(
        selection=lambda self: self.env[
            'bank.settlement.mixin'].CORRECTION_SCOPES,
        string='ما الذي يحتاج تصحيحاً؟', required=True,
        help='النظام يُرجع السجل إلى المرحلة المناسبة لما تختاره: '
             'تصحيحُ بيانات التحويل لا يحتاج إعادة اعتماد، وتعديلُ '
             'المبلغ يعود للمدير العام.',
    )
    reason = fields.Text(string='سبب الإرجاع للتصحيح', required=True)

    def action_confirm_return(self):
        self.ensure_one()
        if not self.reason:
            raise UserError('يجب توضيح سبب الإرجاع للتصحيح.')
        if self.res_model not in self._VALID_RES_MODELS:
            raise UserError('نموذج غير صالح.')
        record = self.env[self.res_model].browse(self.res_id)
        target = record._resolve_correction_target(self.correction_scope)
        scope_label = dict(
            self.env['bank.settlement.mixin'].CORRECTION_SCOPES
        ).get(self.correction_scope, self.correction_scope)
        # `_for_correction` لا `_to_previous_stage`: الأولى تُجرّب إلغاء
        # الترحيل، فإن منعته أودو عكست القيد بدلاً منه وقالت لماذا -
        # فلا يُسأل المحاسب سؤالاً تقنياً ولا يبقى زرٌّ ثانٍ للعكس.
        record.action_return_for_correction(
            target_state=target,
            reason='%s — %s' % (scope_label, self.reason),
        )
        return {'type': 'ir.actions.act_window_close'}
