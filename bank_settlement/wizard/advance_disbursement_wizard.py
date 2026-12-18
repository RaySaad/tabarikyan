# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class BankSettlementAdvanceDisbursementWizard(models.TransientModel):
    """نافذة "تم الصرف" - كامل المتاح أو جزء منه.

    كان الزر يصرف كامل المبلغ فوراً بلا سؤال، فلا سبيل لتسجيل تحويل
    جزئي إلا بتغيير المبلغ المعتمد نفسه (وهو مقفول بعد الاعتماد لسبب
    وجيه) أو بإنشاء سلفة ثانية."""
    _name = 'bank.settlement.advance.disbursement.wizard'
    _description = 'معالج صرف السلفة'

    advance_id = fields.Many2one(
        'bank.settlement.advance', string='السلفة', required=True,
        ondelete='cascade',
    )
    # غيرُ فارغٍ = وضعُ التصحيح: تُعدَّل هذه الدفعة في مكانها بدل
    # إنشاء دفعةٍ جديدة.
    disbursement_id = fields.Many2one(
        'bank.settlement.advance.disbursement', string='الدفعة المصحَّحة',
        ondelete='cascade', readonly=True,
    )
    is_correction = fields.Boolean(compute='_compute_is_correction')
    currency_id = fields.Many2one(related='advance_id.currency_id')
    total_amount = fields.Monetary(
        related='advance_id.total_amount', string='المبلغ المعتمد')
    disbursed_amount = fields.Monetary(
        related='advance_id.disbursed_amount', string='المصروف سابقاً')
    undisbursed_amount = fields.Monetary(
        related='advance_id.undisbursed_amount', string='المتاح للصرف')

    mode = fields.Selection(
        selection=[
            ('full', 'كامل المتاح'),
            ('partial', 'صرف جزئي'),
        ],
        string='نوع الصرف', required=True, default='full',
    )
    amount = fields.Monetary(
        string='المبلغ المصروف الآن', compute='_compute_amount',
        store=True, readonly=False, required=True,
    )
    date = fields.Date(
        string='تاريخ التحويل', required=True,
        default=fields.Date.context_today,
    )
    bank_reference = fields.Char(string='رقم السداد البنكي')

    # الدفتر والحساب كانا على بطاقة السلفة وحدها، فكل دفعاتها تخرج من
    # دفترٍ واحد: التاريخ ورقم السداد يختلفان بين الدفعات والدفتر لا.
    # ودفعةٌ من بنكٍ وأخرى من غيره كانت تحتاج تعديل بطاقة السلفة بين
    # الدفعتين - فيُعاد كتابة ما مضى.
    journal_id = fields.Many2one(
        'account.journal', string='دفتر اليومية', required=True,
        domain="[('company_id', 'parent_of', company_id)]",
        help='دفتر هذه الدفعة تحديداً - قد يختلف عن دفتر الدفعة السابقة.')
    company_id = fields.Many2one(related='advance_id.company_id')
    # من الدفتر لا باختيارٍ ثانٍ: لكل دفتر بنكي حسابٌ واحد في أودو،
    # فإظهاره محسوباً يمنع أن يُختار حسابٌ لا يخصّ الدفتر.
    bank_account_id = fields.Many2one(
        'res.partner.bank', string='الحساب البنكي',
        related='journal_id.bank_account_id', readonly=True)
    # بلا نطاق: account.account في أودو 19 بلا company_id - الشركات
    # حقل متعدد (company_ids)، والحقل الأصلي على السلفة بلا نطاق كذلك.
    linked_account_id = fields.Many2one(
        'account.account', string='الحساب المرتبط', required=True,
        help='حساب ذمم الموظفين - يُملأ تلقائياً ويبقى قابلاً للتغيير.')
    advance_reason_id = fields.Many2one(
        'bank.settlement.advance.reason', string='سبب السلفة',
        required=True,
        help='يحدّده المحاسب وقت الصرف - وهو مقفول على بطاقة السلفة '
             'بعد الاعتماد.')

    @api.depends('disbursement_id')
    def _compute_is_correction(self):
        for wizard in self:
            wizard.is_correction = bool(wizard.disbursement_id)

    @api.depends('mode', 'advance_id')
    def _compute_amount(self):
        """"كامل المتاح" يملأ المبلغ ويقفله - فلا يُترك للمحاسب أن يكتب
        رقماً يخالف ما اختاره."""
        for wizard in self:
            if wizard.disbursement_id:
                # التصحيحُ يبدأ من مبلغ الدفعة لا من المتاح للصرف.
                continue
            if wizard.mode == 'full':
                wizard.amount = wizard.advance_id.undisbursed_amount
            elif not wizard.amount:
                wizard.amount = 0.0

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        advance = self.env['bank.settlement.advance'].browse(
            values.get('advance_id') or self.env.context.get('default_advance_id'))
        if advance:
            values.setdefault('amount', advance.undisbursed_amount)
            values.setdefault('date', advance.transfer_date or fields.Date.context_today(self))
            values.setdefault('bank_reference', advance.bank_reference)
            values.setdefault('journal_id', advance.journal_id.id)
            values.setdefault('advance_reason_id', advance.advance_reason_id.id)
            # الحقل انتقل إلى هنا، فلو بقي فارغاً على سلفة قديمة لم
            # يُملأ فيها لتعذّر الصرف ولا موضع لتصحيحه. وحساب السلفة
            # هو ذمم الموظفين دائماً (settlement_dues_account_code)،
            # فيُملأ منه عند غيابه.
            values.setdefault(
                'linked_account_id',
                advance.linked_account_id.id
                or advance._qd_default_dues_account().id)
        return values

    def action_confirm(self):
        self.ensure_one()
        if not self.advance_id:
            raise UserError(_('لا توجد سلفة محدَّدة.'))
        if self.disbursement_id:
            return self._confirm_correction()
        amount = (
            self.advance_id.undisbursed_amount if self.mode == 'full'
            else self.amount
        )
        self.advance_id.action_disburse(
            amount, date=self.date, reference=self.bank_reference,
            journal=self.journal_id, reason=self.advance_reason_id,
            account=self.linked_account_id)
        return {'type': 'ir.actions.act_window_close'}

    def _confirm_correction(self):
        """تصحيحُ دفعةٍ بعينها - لا صرفُ دفعةٍ جديدة."""
        self.ensure_one()
        self.advance_id._check_group(
            'bank_settlement.group_bank_settlement_manager')
        self.disbursement_id._qd_correct({
            'amount': self.amount,
            'date': self.date,
            'bank_reference': self.bank_reference,
            'journal_id': self.journal_id.id,
            'linked_account_id': self.linked_account_id.id,
        })
        return {'type': 'ir.actions.act_window_close'}
