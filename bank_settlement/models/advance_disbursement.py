# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from odoo.addons.recruitment_workflow.models.internal_context import (
    INTERNAL, is_internal)


class BankSettlementAdvanceDisbursement(models.Model):
    """دفعة صرف واحدة من سلفة معتمدة - صرف كامل أو جزئي.

    كان الصرف حدثاً واحداً لا يتجزأ: ضغطة "تم الصرف" تُنشئ قيداً واحداً
    بكامل المبلغ وتُقفل السلفة. والواقع أن المبلغ المعتمد قد يُحوَّل على
    دفعات - جزء اليوم وجزء لاحقاً، أو جزء مع الراتب وجزء منفصلاً في
    اليوم نفسه - فلم تكن هناك أي وسيلة لتسجيل ذلك إلا بتزوير المبلغ أو
    إنشاء سلفة ثانية.

    لكل دفعة قيدها الخاص بمبلغها وتاريخها ورقم سدادها، فتُطابَق كل
    حوالة بنكية على حدة. والسلفة تبقى في "تمت الموافقة" حتى يكتمل
    صرفها، فيبقى زر الصرف متاحاً للدفعة التالية."""
    _name = 'bank.settlement.advance.disbursement'
    _description = 'دفعة صرف سلفة'
    _order = 'date, id'
    _inherit = ['mail.thread']

    advance_id = fields.Many2one(
        'bank.settlement.advance', string='السلفة',
        required=True, ondelete='cascade', index=True,
    )
    name = fields.Char(string='المرجع', compute='_compute_name')
    employee_id = fields.Many2one(
        related='advance_id.employee_id', string='الموظف', store=True,
    )
    company_id = fields.Many2one(
        related='advance_id.company_id', string='الشركة', store=True,
    )
    currency_id = fields.Many2one(related='advance_id.currency_id', string='العملة')

    date = fields.Date(
        string='تاريخ التحويل', required=True, tracking=True,
        default=fields.Date.context_today,
    )
    amount = fields.Monetary(string='المبلغ المصروف', required=True, tracking=True)
    bank_reference = fields.Char(string='رقم السداد البنكي', tracking=True)
    # دفتر هذه الدفعة وحسابه البنكي - محفوظان هنا لا على السلفة: دفعةٌ
    # من بنكٍ وأخرى من غيره تبقى كلٌّ بسجلّها، ولا يُعاد كتابة ما مضى.
    journal_id = fields.Many2one(
        'account.journal', string='دفتر اليومية', readonly=True)
    bank_account_id = fields.Many2one(
        'res.partner.bank', string='الحساب البنكي',
        related='journal_id.bank_account_id', store=True, readonly=True)
    linked_account_id = fields.Many2one(
        'account.account', string='الحساب المرتبط', readonly=True)

    move_id = fields.Many2one(
        'account.move', string='القيد المحاسبي', readonly=True, copy=False,
    )
    state = fields.Selection(
        selection=[
            ('posted', 'مصروفة'),
            ('cancel', 'ملغاة'),
        ],
        string='الحالة', default='posted', required=True, tracking=True, copy=False,
    )

    @api.depends('advance_id.name', 'date')
    def _compute_name(self):
        for rec in self:
            rec.name = rec.advance_id.name or ''

    @api.constrains('amount')
    def _check_amount_positive(self):
        for rec in self:
            if rec.amount <= 0:
                raise ValidationError(_('مبلغ الصرف يجب أن يكون أكبر من صفر.'))

    @api.constrains('amount', 'state', 'advance_id')
    def _check_not_over_disbursed(self):
        """لا يتجاوز مجموع المصروف المبلغ المعتمد.

        قيد صارم: تجاوزه يعني صرف مال لم يعتمده المدير العام، ويُحمِّل
        ذمة الموظف أكثر مما وافق عليه."""
        for rec in self:
            if rec.state != 'posted':
                continue
            advance = rec.advance_id
            currency = advance.currency_id or advance.company_id.currency_id
            if currency.compare_amounts(
                    advance.disbursed_amount, advance.total_amount) > 0:
                raise ValidationError(_(
                    'مجموع المصروف (%(done)s) يتجاوز المبلغ المعتمد '
                    '(%(total)s). المتاح للصرف قبل هذه الدفعة كان %(left)s.'
                ) % {
                    'done': advance.disbursed_amount,
                    'total': advance.total_amount,
                    'left': advance.total_amount - advance.disbursed_amount + rec.amount,
                })

    def write(self, vals):
        # `is_internal` لا `context.get`: السياقُ يصل من العميل مع كل
        # نداء RPC، ومجموعةُ المراجِع تملك الكتابة على هذا النموذج -
        # فكان يكفيها أن تُمرّر المفتاح لتُغيّر **مبلغ دفعةٍ مرحَّلة**
        # بلا أن يتحرّك قيدُها ولا أن يُفحص سقفُ المعتمد. وهي بعينها
        # الثغرةُ التي يوثّق `internal_context.py` أنها ثبتت عملياً
        # على مفاتيحَ أخرى فعولجت، وبقي هذا المفتاح نصّاً عادياً.
        protected = {'amount', 'date', 'advance_id'}
        if protected & set(vals) and not is_internal(
                self.env, 'bank_settlement_disbursement_internal'):
            for rec in self:
                if rec.state == 'posted':
                    raise UserError(_(
                        'لا يمكن تعديل دفعة صرف لها قيد مرحَّل - استخدم '
                        '"إلغاء التنفيذ وتصحيح" على السلفة.'))
        return super().write(vals)

    def unlink(self):
        for rec in self:
            if rec.state == 'posted':
                raise UserError(_(
                    'لا يمكن حذف دفعة صرف مرحَّلة - أثرها المحاسبي قائم.'))
        return super().unlink()

    def action_open_correction_wizard(self):
        """يفتح معالجَ الصرف في وضع تصحيحِ **هذه الدفعة** وحدها.

        كان تصحيحُ تاريخِ دفعةٍ واحدة يُلزم إرجاعَ السلفة كلِّها
        وإعادةَ إدخال دفعاتها - والخطأُ في دفعةٍ لا في السلفة. فالزرُّ
        يكون عند الشيء الخطأ.
        """
        self.ensure_one()
        self.advance_id._check_group(
            'bank_settlement.group_bank_settlement_manager')
        if self.state != 'posted':
            raise UserError(_('هذه الدفعة ملغاة - لا شيء يُصحَّح فيها.'))
        return {
            'name': _('تصحيح دفعة الصرف'),
            'type': 'ir.actions.act_window',
            'res_model': 'bank.settlement.advance.disbursement.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_advance_id': self.advance_id.id,
                'default_disbursement_id': self.id,
                'default_mode': 'partial',
                'default_amount': self.amount,
                'default_date': self.date,
                'default_bank_reference': self.bank_reference,
                'default_journal_id': self.journal_id.id,
                'default_linked_account_id': self.linked_account_id.id,
                'default_advance_reason_id':
                    self.advance_id.advance_reason_id.id,
            },
        }

    def _qd_correct(self, vals, reason=''):
        """يُصحّح هذه الدفعة في مكانها: قيدُها يعود مسودةً، يُعاد بناؤه
        بالقيم الجديدة، ثم يُرحَّل. **قيدٌ واحد، بلا عكسٍ وبلا ثانٍ.**

        وإن منعت أودو إلغاءَ الترحيل (فترةٌ مقفلة، دفترٌ مُؤمَّن) عُكست
        هذه الدفعةُ وحدَها وأُنشئت بديلتُها الصحيحة - دفعةٌ واحدةٌ
        متأثرة لا السلفةُ كلُّها، ويُكتب السببُ في المحادثة.
        """
        self.ensure_one()
        advance = self.advance_id
        if self.state != 'posted':
            raise UserError(_('هذه الدفعة ملغاة - لا شيء يُصحَّح فيها.'))
        new_amount = vals.get('amount', self.amount)
        currency = advance.currency_id or advance.company_id.currency_id
        # المجموعُ بعد التصحيح لا يتجاوز ما اعتمده المدير: تصحيحُ دفعةٍ
        # ليس باباً خلفياً لصرف ما لم يُعتمد.
        others = sum(
            d.amount for d in advance.disbursement_ids
            if d.state == 'posted' and d.id != self.id)
        if currency.compare_amounts(
                others + new_amount, advance.total_amount) > 0:
            raise UserError(_(
                'المجموع بعد التصحيح (%(new)s) يتجاوز المبلغ المعتمد '
                '(%(total)s). صُرف من دفعاتٍ أخرى %(others)s.'
            ) % {'new': others + new_amount, 'total': advance.total_amount,
                 'others': others})
        if currency.compare_amounts(new_amount, 0) <= 0:
            raise UserError(_('مبلغ الصرف يجب أن يكون أكبر من صفر.'))

        try:
            with self.env.cr.savepoint():
                self._qd_rewrite_move(vals)
        except UserError as error:
            blocked = str(error)
            # الاحتياط: تُعكس هذه الدفعة وتُنشأ بديلتُها.
            self._reverse(reason or _('تصحيح الدفعة'))
            advance._disburse(
                new_amount,
                date=vals.get('date', self.date),
                reference=vals.get('bank_reference', self.bank_reference),
                journal=self.env['account.journal'].browse(
                    vals.get('journal_id')) or self.journal_id,
                account=self.env['account.account'].browse(
                    vals.get('linked_account_id')) or self.linked_account_id)
            advance.message_post(body=_(
                'تعذّر تصحيح قيد الدفعة في مكانه، فعُكست الدفعةُ وأُنشئت '
                'بديلتُها. سببُ المنع: %(why)s'
            ) % {'why': blocked})
            advance._qd_sync_state_after_disbursement()
            return False

        self.with_context(
            bank_settlement_disbursement_internal=INTERNAL).write(vals)
        advance.message_post(body=_(
            'صُحّحت دفعةُ صرفٍ: المبلغ %(amount)s، التاريخ %(date)s، '
            'الدفتر %(journal)s.%(why)s'
        ) % {'amount': self.amount, 'date': self.date,
             'journal': self.journal_id.display_name,
             'why': _('<br/>السبب: %s') % reason if reason else ''})
        advance._qd_sync_state_after_disbursement()
        return True

    def _qd_rewrite_move(self, vals):
        """يُعيد قيدَ هذه الدفعة مسودةً ويكتبه بالقيم الجديدة ويُرحّله.

        ويمرّ ببيانات الدفعة على السلفة قبل البناء: `_get_settlement_
        move_vals` تقرأ الدفترَ والحسابَ والتاريخ **من السجل نفسه**،
        فلا سبيل لبناء قيدٍ بدفترٍ غير دفترها إلا بذلك. ثم تُعاد
        بياناتُ السلفة إلى آخر دفعةٍ قائمة، فتبقى البطاقةُ صادقة.
        """
        self.ensure_one()
        advance = self.advance_id
        move = self.move_id.sudo()
        internal = {'bank_settlement_internal_move_write': INTERNAL}
        if move and move.state == 'posted':
            move.with_context(**internal).button_draft()

        journal = self.env['account.journal'].browse(
            vals.get('journal_id')) or self.journal_id
        account = self.env['account.account'].browse(
            vals.get('linked_account_id')) or self.linked_account_id
        # تجاوزُ قفلِ بيانات البنك: القفل يمنع المحاسبَ من تعديلها
        # بيده بعد الصرف - وهو صحيح. وهذه عمليةٌ نظامية تُمرّر بيانات
        # الدفعة إلى بانِي القيد ثم تُعيد ما كان، لا تعديلٌ يدويّ.
        advance.with_context(
            bank_settlement_skip_approval_lock=INTERNAL,
        )._write_state({
            'journal_id': journal.id,
            'linked_account_id': account.id,
            'transfer_date': vals.get('date', self.date),
            'bank_reference': vals.get('bank_reference', self.bank_reference),
        })
        scoped = advance.with_context(
            bank_settlement_disbursement_amount=vals.get('amount',
                                                         self.amount))
        if move:
            advance.move_id = move
            scoped._refresh_and_post_settlement_move()
        self._restore_advance_bank_fields()

    def _restore_advance_bank_fields(self):
        """بطاقةُ السلفة تعرض آخر دفعةٍ قائمة - لا الدفعةَ التي صُحّحت.

        وإلا بدا على البطاقة دفترُ دفعةٍ قديمةٍ بعد تصحيحها، وهو خلافُ
        ما استقرّ عليه التصميم ("البطاقة تعرض دفتر آخر دفعة").
        """
        advance = self.advance_id
        last = advance.disbursement_ids.filtered(
            lambda d: d.state == 'posted').sorted('date')[-1:]
        if last:
            advance.with_context(
                bank_settlement_skip_approval_lock=INTERNAL,
            )._write_state({
                'journal_id': last.journal_id.id,
                'linked_account_id': last.linked_account_id.id,
                'transfer_date': last.date,
                'bank_reference': last.bank_reference,
            })

    def _reverse(self, reason):
        """يعكس قيد الدفعة ويُلغيها - يُستدعى من "إلغاء التنفيذ وتصحيح"
        على السلفة، فلا تبقى دفعات صرف قائمة لسلفة أُلغي تنفيذها."""
        for rec in self:
            move = rec.move_id.sudo()
            if move and move.state == 'posted':
                reverse = move._reverse_moves([{
                    'date': fields.Date.context_today(rec),
                    'ref': _('عكس %(name)s - %(reason)s') % {
                        'name': move.name, 'reason': reason},
                }], cancel=True)
                reverse.is_bank_settlement_move = True
            elif move:
                move.with_context(
                    bank_settlement_internal_move_write=INTERNAL).button_cancel()
            rec.with_context(
                bank_settlement_disbursement_internal=INTERNAL,
            ).write({'state': 'cancel'})
