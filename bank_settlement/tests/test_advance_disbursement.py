# -*- coding: utf-8 -*-
from datetime import date

from odoo import fields
from odoo.addons.recruitment_workflow.models.internal_context import (
    INTERNAL)
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestAdvanceDisbursement(TransactionCase):
    """صرف السلفة على دفعات.

    الحالة كما وصفها المستخدم: سلفة 1500 يُحوَّل منها 500 الآن والباقي
    بضغطة ثانية - وقد يكون التحويلان في اليوم نفسه (جزء مع الراتب وجزء
    منفصلاً)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # superuser ليس عضواً في مجموعات السداد البنكي.
        cls.env = cls.env(user=cls.env.ref('base.user_admin'))
        cls.company = cls.env.company
        cls.employee = cls.env['hr.employee'].create({'name': 'موظف الصرف الجزئي'})
        cls.reason = cls.env.ref('bank_settlement.advance_reason_salary_advance')
        cls.dues_account = cls.env['account.account'].create({
            'name': 'ذمم موظفين (اختبار صرف)', 'code': 'DSB211201',
            'account_type': 'liability_payable', 'reconcile': True,
            'company_ids': [(6, 0, [cls.company.id])],
        })
        # إعداد الشركة يشير إلى حساب التجهيز: الافتراضي '211201' لا
        # وجود له في قاعدة الاختبار، وبدون هذا يُختبر الغياب لا الآلية.
        cls.company.settlement_dues_account_code = 'DSB211201'
        cls.journal = cls.env['account.journal'].search(
            [('type', '=', 'bank'), ('company_id', '=', cls.company.id)], limit=1)
        if not cls.journal:
            cls.journal = cls.env['account.journal'].create({
                'name': 'بنك الصرف', 'code': 'DSBB', 'type': 'bank',
                'company_id': cls.company.id,
            })

    # ------------------------------------------------------------------
    def _approved_advance(self, amount=1500.0):
        advance = self.env['bank.settlement.advance'].create({
            'employee_id': self.employee.id,
            'advance_reason_id': self.reason.id,
            'amount': amount,
            'payment_method': 'stc_pay', 'stc_number': '0501234567',
        })
        advance.action_submit_review()
        advance.action_pm_approve()
        advance.action_confirm()
        advance.write({
            'journal_id': self.journal.id,
            'linked_account_id': self.dues_account.id,
        })
        return advance

    def _wizard(self, advance, mode, amount=None):
        wizard = self.env['bank.settlement.advance.disbursement.wizard'].with_context(
            default_advance_id=advance.id,
        ).create({'advance_id': advance.id, 'mode': mode,
                  'amount': amount if amount is not None else advance.undisbursed_amount})
        wizard.action_confirm()
        return wizard

    # ------------------------------------------------------------------
    def test_full_disbursement_behaves_exactly_as_before(self):
        """الضابط الموجب: الحالة الشائعة لم تتغيّر - قيد واحد وحالة
        "تم الصرف"، وmove_id مضبوط كما كان."""
        advance = self._approved_advance()
        advance.action_done()
        self.assertEqual(advance.state, 'paid')
        self.assertTrue(advance.move_id, 'لم يُنشأ القيد المحاسبي')
        self.assertEqual(advance.disbursed_amount, 1500.0)
        self.assertEqual(advance.undisbursed_amount, 0.0)
        self.assertFalse(advance.is_partially_disbursed)
        debit = advance.move_id.line_ids.filtered(lambda l: l.debit)
        self.assertEqual(debit.debit, 1500.0, 'القيد لا يحمل كامل المبلغ')

    def test_partial_then_rest(self):
        """1500: تُصرف 500 ثم الباقي - الحالة التي طلبها."""
        advance = self._approved_advance()
        self._wizard(advance, 'partial', 500.0)

        self.assertEqual(advance.disbursed_amount, 500.0)
        self.assertEqual(advance.undisbursed_amount, 1000.0)
        self.assertTrue(advance.is_partially_disbursed)
        self.assertEqual(
            advance.state, 'approved',
            'أُقفلت السلفة رغم أن جزءاً منها لم يُصرف - لن يظهر زر الصرف')
        self.assertEqual(
            advance.move_id.line_ids.filtered(lambda l: l.debit).debit, 500.0,
            'القيد الأول يحمل كامل المبلغ لا ما حُوِّل فعلاً')

        # الضغطة الثانية: الباقي
        self._wizard(advance, 'full')
        self.assertEqual(advance.disbursed_amount, 1500.0)
        self.assertEqual(advance.undisbursed_amount, 0.0)
        self.assertEqual(advance.state, 'paid', 'لم تُقفل السلفة بعد اكتمال الصرف')
        self.assertFalse(advance.is_partially_disbursed)

        lines = advance.disbursement_ids.filtered(lambda d: d.state == 'posted')
        self.assertEqual(len(lines), 2, 'لم تُسجَّل الدفعتان منفصلتين')
        self.assertEqual(sorted(lines.mapped('amount')), [500.0, 1000.0])
        self.assertEqual(
            len(set(lines.mapped('move_id').ids)), 2,
            'الدفعتان تشتركان في قيد واحد - لا تُطابَق كل حوالة على حدة')
        total = sum(
            sum(move.line_ids.filtered(lambda l: l.debit).mapped('debit'))
            for move in lines.mapped('move_id'))
        self.assertEqual(total, 1500.0, 'مجموع القيود لا يساوي مبلغ السلفة')

    def test_view_move_opens_every_entry_after_several_payments(self):
        """سلفة 2000 صُرفت 500 ثم 1500: زر "القيد المحاسبي" كان يفتح
        قيد الـ500 وحده، فتبدو السلفة مصروفة بـ500 لا بـ2000."""
        advance = self._approved_advance(amount=2000.0)
        self._wizard(advance, 'partial', 500.0)
        self._wizard(advance, 'full')
        self.assertEqual(advance.state, 'paid')
        self.assertEqual(advance.disbursement_count, 2)

        action = advance.action_view_move()
        self.assertEqual(
            action.get('res_model'), 'account.move',
            'الزر لا يفتح القيود')
        self.assertNotIn(
            'res_id', action,
            'الزر ما زال يفتح قيداً واحداً من قيدين')
        opened = self.env['account.move'].search(action['domain'])
        self.assertEqual(len(opened), 2, 'لم تُفتح قيود الدفعتين معاً')
        self.assertEqual(
            sum(opened.mapped(lambda m: sum(
                m.line_ids.filtered(lambda l: l.debit).mapped('debit')))),
            2000.0, 'مجموع القيود المفتوحة لا يساوي مبلغ السلفة')

    def test_view_move_still_opens_the_single_entry(self):
        """الضابط المقابل: الصرف بدفعة واحدة يفتح قيده مباشرةً كما كان."""
        advance = self._approved_advance()
        advance.action_done()
        action = advance.action_view_move()
        self.assertEqual(action.get('res_id'), advance.move_id.id)

    def test_two_partials_on_the_same_day(self):
        """جزء كراتب وجزء كسلفة في اليوم نفسه - حالة صرّح بها المستخدم."""
        advance = self._approved_advance()
        today = advance.transfer_date or self.env.cr.now().date()
        self._wizard(advance, 'partial', 500.0)
        # بالمفتاح المحصَّن لا بـTrue: صار الحارسُ يرفض السياقَ
        # المُمرَّر من عميل، وهذا الاختبارُ كان يستعمل الاختصارَ نفسَه
        # الذي أُغلق.
        advance.disbursement_ids.with_context(
            bank_settlement_disbursement_internal=INTERNAL,
        ).write({'date': today})
        self._wizard(advance, 'partial', 1000.0)
        self.assertEqual(advance.state, 'paid')
        self.assertEqual(len(advance.disbursement_ids), 2)

    def test_three_partials_sum_to_the_total(self):
        advance = self._approved_advance(amount=900.0)
        self._wizard(advance, 'partial', 300.0)
        self._wizard(advance, 'partial', 300.0)
        self.assertEqual(advance.state, 'approved')
        self._wizard(advance, 'partial', 300.0)
        self.assertEqual(advance.state, 'paid')
        self.assertEqual(advance.disbursed_amount, 900.0)

    # ------------------------------------------------------------------
    def test_cannot_disburse_more_than_approved(self):
        """الضابط المقابل: الصرف الجزئي لا يفتح باباً لصرف ما لم يُعتمد."""
        advance = self._approved_advance()
        self._wizard(advance, 'partial', 500.0)
        with self.assertRaises(UserError):
            self._wizard(advance, 'partial', 1100.0)

    def test_exact_remaining_is_allowed(self):
        advance = self._approved_advance()
        self._wizard(advance, 'partial', 500.0)
        self._wizard(advance, 'partial', 1000.0)
        self.assertEqual(advance.undisbursed_amount, 0.0)

    def test_zero_or_negative_is_refused(self):
        advance = self._approved_advance()
        with self.assertRaises(UserError):
            advance.action_disburse(0.0)
        with self.assertRaises(UserError):
            advance.action_disburse(-100.0)

    def test_cannot_disburse_before_approval(self):
        advance = self.env['bank.settlement.advance'].create({
            'employee_id': self.employee.id,
            'advance_reason_id': self.reason.id,
            'amount': 500.0,
        })
        with self.assertRaises(UserError):
            advance.action_disburse(100.0)

    def test_posted_disbursement_cannot_be_edited_or_deleted(self):
        advance = self._approved_advance()
        self._wizard(advance, 'partial', 500.0)
        line = advance.disbursement_ids[0]
        with self.assertRaises(UserError):
            line.amount = 600.0
        with self.assertRaises(UserError):
            line.unlink()

    def test_wizard_full_mode_ignores_a_typed_amount(self):
        """"كامل المتاح" يصرف المتاح مهما كُتب في خانة المبلغ."""
        advance = self._approved_advance()
        self._wizard(advance, 'full', 10.0)
        self.assertEqual(advance.disbursed_amount, 1500.0)
        self.assertEqual(advance.state, 'paid')

    # ------------------------------------------------------------------
    def test_reverse_unwinds_every_disbursement(self):
        """عكس سلفة صُرفت على دفعتين يجب أن يعكس القيدين معاً."""
        advance = self._approved_advance()
        self._wizard(advance, 'partial', 500.0)
        self._wizard(advance, 'partial', 1000.0)
        moves = advance.disbursement_ids.mapped('move_id')
        self.assertEqual(len(moves), 2)

        advance.action_reverse_and_correct(reason='تصحيح')
        for move in moves:
            reverse = self.env['account.move'].search(
                [('reversed_entry_id', '=', move.id)])
            self.assertTrue(
                reverse, 'بقي قيد صرف بلا عكس - مال مصروف لسلفة أُلغي تنفيذها')
        self.assertFalse(
            advance.disbursement_ids.filtered(lambda d: d.state == 'posted'),
            'بقيت دفعات صرف قائمة بعد إلغاء التنفيذ')
        self.assertEqual(advance.disbursed_amount, 0.0)

    def test_return_for_correction_now_handles_several_disbursements(self):
        """كان يُمنع بنصٍّ واضح: "صُرفت على دفعات - استخدم إلغاء
        التنفيذ". والمنعُ لم يكن مبدأً بل قصوراً - المِكسِن يعرف قيداً
        واحداً، وقيودُ الدفعات الإضافية لم يكن أحدٌ يُرجعها. فصار
        يُرجع الأول ويُلغي الباقي، فلا تبقى دفعةٌ مرحَّلةٌ خلفه."""
        advance = self._approved_advance()
        self._wizard(advance, 'partial', 500.0)
        self._wizard(advance, 'partial', 1000.0)

        advance._unpost_settlement_move()

        self.assertFalse(
            advance.disbursement_ids.filtered(lambda d: d.state == 'posted'),
            'بقيت دفعةٌ مرحَّلة بعد الإرجاع')
        self.assertEqual(advance.move_id.state, 'draft')

    def test_prepaid_advance_cannot_be_split(self):
        """جدول الدفعة المقدمة يُبنى من كامل المبلغ وقت الصرف."""
        advance = self.env['bank.settlement.advance'].create({
            'employee_id': self.employee.id,
            'advance_reason_id': self.reason.id,
            'amount': 1500.0,
            'payment_method': 'stc_pay', 'stc_number': '0501234567',
            'is_prepaid': True, 'prepaid_days': 30,
        })
        advance.action_submit_review()
        advance.action_pm_approve()
        advance.action_confirm()
        advance.write({
            'journal_id': self.journal.id,
            'linked_account_id': self.dues_account.id,
        })
        self.assertTrue(advance.is_prepaid, 'افتراض الاختبار سقط')
        with self.assertRaises(UserError):
            advance.action_disburse(500.0)


    # ==================================================================
    # تاريخ التحويل - كان يُكتب على سطر الدفعة ولا يُكتب على السلفة
    # ==================================================================
    def test_the_transfer_date_lands_on_the_advance_not_only_the_line(self):
        """العمودُ الفارغ في قائمة السلف.

        انتقل الحقلُ من البطاقة إلى المعالج، فكُتب على سطر الدفعة
        وحدَه - وبقي على السلفة فارغاً أبداً: لا شاشةَ تملؤه ولا كود.
        """
        advance = self._approved_advance(1000.0)
        moved_on = date(2026, 11, 28)

        self.env['bank.settlement.advance.disbursement.wizard'].create({
            'advance_id': advance.id, 'mode': 'full',
            'amount': 1000.0, 'date': moved_on,
            'journal_id': self.journal.id,
            'linked_account_id': self.dues_account.id,
            'advance_reason_id': advance.advance_reason_id.id,
        }).action_confirm()

        self.assertEqual(advance.transfer_date, moved_on)

    def test_the_first_entry_is_dated_by_the_transfer_not_by_today(self):
        """وهذا أثقلُ من العمود.

        `_get_settlement_move_vals` تقرأ `transfer_date` لتاريخ القيد.
        وكان فارغاً دائماً، فالدفعةُ الأولى - وهي الوحيدةُ في معظم
        السلف - تُرحَّل بتاريخ اليوم: حوالةٌ تمّت في نوفمبر يقع قيدُها
        في ديسمبر، والتاريخُ الذي أدخله المحاسبُ في المعالج يُهمَل.
        """
        advance = self._approved_advance(1000.0)
        moved_on = date(2026, 11, 28)

        self.env['bank.settlement.advance.disbursement.wizard'].create({
            'advance_id': advance.id, 'mode': 'full',
            'amount': 1000.0, 'date': moved_on,
            'journal_id': self.journal.id,
            'linked_account_id': self.dues_account.id,
            'advance_reason_id': advance.advance_reason_id.id,
        }).action_confirm()

        self.assertEqual(advance.move_id.date, moved_on)
        self.assertEqual(advance.disbursement_ids.date, moved_on,
                         'سطرُ الدفعة والقيد يجب أن يتفقا')

    def test_each_instalment_entry_carries_its_own_date(self):
        """والدفعةُ الثانيةُ كانت صحيحةً أصلاً - نُثبّتها لئلا تنكسر
        مع إصلاح الأولى."""
        advance = self._approved_advance(1000.0)
        first, second = date(2026, 11, 10), date(2026, 12, 5)

        for amount, when in ((400.0, first), (600.0, second)):
            self.env['bank.settlement.advance.disbursement.wizard'].create({
                'advance_id': advance.id, 'mode': 'partial',
                'amount': amount, 'date': when,
                'journal_id': self.journal.id,
                'linked_account_id': self.dues_account.id,
                'advance_reason_id': advance.advance_reason_id.id,
            }).action_confirm()

        payments = advance.disbursement_ids.sorted('id')
        self.assertEqual(payments[0].move_id.date, first)
        self.assertEqual(payments[1].move_id.date, second)
        # والبطاقةُ تحمل تاريخَ آخر دفعة - كما تحمل دفترَها.
        self.assertEqual(advance.transfer_date, second)

    def test_a_prepaid_advance_stamps_its_transfer_date(self):
        """المسارُ الجماعيُّ للدفعة المقدَّمة لا يأخذ تاريخاً من أحد،
        فكان الحقلُ يبقى فارغاً ويبدأ جدولُ الاستهلاك من اليوم ضمناً."""
        advance = self.env['bank.settlement.advance'].create({
            'employee_id': self.employee.id,
            'advance_reason_id': self.reason.id,
            'amount': 1200.0,
            'payment_method': 'stc_pay', 'stc_number': '0501234567',
            'is_prepaid': True, 'prepaid_days': 30,
        })
        advance.action_submit_review()
        advance.action_pm_approve()
        advance.action_confirm()
        advance.write({'journal_id': self.journal.id,
                       'linked_account_id': self.dues_account.id})
        advance.action_done()

        self.assertEqual(advance.state, 'paid')
        self.assertEqual(advance.transfer_date,
                         fields.Date.context_today(advance))


@tagged('post_install', '-at_install')
class TestDisbursementJournalAndReason(TestAdvanceDisbursement):
    """دفتر كل دفعة وسببها - يحدّدهما المحاسب في نافذة الصرف.

    كان الدفتر على بطاقة السلفة وحدها، فكل دفعاتها تخرج من دفترٍ
    واحد: التاريخ ورقم السداد يختلفان بين الدفعات والدفتر لا. ودفعةٌ
    من بنكٍ وأخرى من غيره كانت تحتاج تعديل البطاقة بين الدفعتين -
    فيُعاد كتابة ما مضى.
    """

    def _second_journal(self):
        journal = self.env['account.journal'].search(
            [('type', '=', 'bank'), ('company_id', '=', self.env.company.id)],
            limit=2)
        if len(journal) > 1:
            return journal[1]
        return self.env['account.journal'].create({
            'name': 'بنك ثانٍ (اختبار)', 'type': 'bank',
            'code': 'BNK2T', 'company_id': self.env.company.id,
        })

    def _pay_wizard(self, advance, **extra):
        values = {'advance_id': advance.id, 'mode': 'partial'}
        values.update(extra)
        return self.env['bank.settlement.advance.disbursement.wizard'].create(
            values)

    def test_the_wizard_defaults_to_the_advance_values(self):
        advance = self._approved_advance()
        wizard = self.env[
            'bank.settlement.advance.disbursement.wizard'
        ].with_context(default_advance_id=advance.id).create({
            'advance_id': advance.id})
        self.assertEqual(wizard.journal_id, advance.journal_id)
        self.assertEqual(wizard.advance_reason_id, advance.advance_reason_id)

    def test_each_payment_keeps_its_own_journal(self):
        advance = self._approved_advance()
        other = self._second_journal()
        first = self._pay_wizard(advance, amount=100.0,
                             journal_id=advance.journal_id.id,
                             linked_account_id=self.dues_account.id,
                             advance_reason_id=advance.advance_reason_id.id)
        first.action_confirm()
        second = self._pay_wizard(advance, amount=100.0, journal_id=other.id,
                              linked_account_id=self.dues_account.id,
                              advance_reason_id=advance.advance_reason_id.id)
        second.action_confirm()

        payments = advance.disbursement_ids.sorted('id')
        self.assertEqual(len(payments), 2)
        self.assertNotEqual(payments[0].journal_id, payments[1].journal_id,
                            'الدفعتان خرجتا من نفس الدفتر رغم اختلاف الاختيار')
        self.assertEqual(payments[1].journal_id, other)

    def test_the_move_follows_the_chosen_journal(self):
        advance = self._approved_advance()
        other = self._second_journal()
        wizard = self._pay_wizard(advance, amount=100.0, journal_id=other.id,
                              linked_account_id=self.dues_account.id,
                              advance_reason_id=advance.advance_reason_id.id)
        wizard.action_confirm()
        payment = advance.disbursement_ids[:1]
        self.assertTrue(payment.move_id, 'الدفعة بلا قيد')
        self.assertEqual(payment.move_id.journal_id, other,
                         'القيد سُجّل في دفترٍ غير الذي اختاره المحاسب')

    def test_the_bank_account_follows_the_journal(self):
        advance = self._approved_advance()
        wizard = self._pay_wizard(advance, amount=100.0,
                              journal_id=advance.journal_id.id,
                              linked_account_id=self.dues_account.id,
                              advance_reason_id=advance.advance_reason_id.id)
        self.assertEqual(wizard.bank_account_id,
                         advance.journal_id.bank_account_id)

    def test_the_accountant_can_set_the_reason_at_payment_time(self):
        """كان مقفولاً بعد الاعتماد، والمحاسب هو من يعرف طبيعة المبلغ."""
        advance = self._approved_advance()
        other_reason = self.env['bank.settlement.advance.reason'].create(
            {'name': 'على حساب راتب الشهر (اختبار)'})
        wizard = self._pay_wizard(advance, amount=100.0,
                              journal_id=advance.journal_id.id,
                              linked_account_id=self.dues_account.id,
                              advance_reason_id=other_reason.id)
        wizard.action_confirm()
        self.assertEqual(advance.advance_reason_id, other_reason)

    def test_the_reason_change_is_recorded_in_the_chatter(self):
        advance = self._approved_advance()
        other_reason = self.env['bank.settlement.advance.reason'].create(
            {'name': 'سبب آخر (اختبار)'})
        before = len(advance.message_ids)
        wizard = self._pay_wizard(advance, amount=100.0,
                              journal_id=advance.journal_id.id,
                              linked_account_id=self.dues_account.id,
                              advance_reason_id=other_reason.id)
        wizard.action_confirm()
        bodies = ' '.join(advance.message_ids.mapped('body'))
        self.assertGreater(len(advance.message_ids), before)
        self.assertIn('سبب السلفة', bodies)

    def test_the_reason_stays_locked_outside_the_payment_window(self):
        """مفتوحٌ في المسودة وعند الصرف - لا في كل حال."""
        advance = self._approved_advance()
        wizard = self._pay_wizard(advance, amount=advance.total_amount,
                              journal_id=advance.journal_id.id,
                              linked_account_id=self.dues_account.id,
                              advance_reason_id=advance.advance_reason_id.id)
        wizard.action_confirm()
        self.assertEqual(advance.state, 'paid')
        other_reason = self.env['bank.settlement.advance.reason'].create(
            {'name': 'بعد الصرف (اختبار)'})
        with self.assertRaises(UserError):
            advance.advance_reason_id = other_reason

    def test_the_account_defaults_to_employee_dues(self):
        """حساب السلفة ذمم الموظفين - لا يُكتب يدوياً في كل مرة."""
        advance = self._approved_advance()
        advance._write_state({'linked_account_id': False})
        wizard = self.env[
            'bank.settlement.advance.disbursement.wizard'
        ].with_context(default_advance_id=advance.id).create(
            {'advance_id': advance.id})
        self.assertTrue(wizard.linked_account_id,
                        'الحقل انتقل إلى النافذة وبقي فارغاً - الصرف متعذّر')
        self.assertEqual(wizard.linked_account_id, self.dues_account)

    def test_a_missing_dues_account_leaves_it_to_the_accountant(self):
        """لا حساب مضبوط في الشركة: يبقى الحقل فارغاً ليملأه المحاسب،
        ولا يُفترض حسابٌ عشوائي."""
        self.company.settlement_dues_account_code = 'NO-SUCH-CODE'
        advance = self._approved_advance()
        advance._write_state({'linked_account_id': False})
        self.assertFalse(advance._qd_default_dues_account())
        self.company.settlement_dues_account_code = 'DSB211201'

    def test_each_payment_keeps_its_own_account(self):
        advance = self._approved_advance()
        other = self.env['account.account'].create({
            'name': 'حساب آخر (اختبار)', 'code': 'TST9001',
            'account_type': 'liability_current',
        })
        self._pay_wizard(advance, amount=100.0,
                         journal_id=advance.journal_id.id,
                         linked_account_id=self.dues_account.id,
                         advance_reason_id=advance.advance_reason_id.id
                         ).action_confirm()
        self._pay_wizard(advance, amount=100.0,
                         journal_id=advance.journal_id.id,
                         linked_account_id=other.id,
                         advance_reason_id=advance.advance_reason_id.id
                         ).action_confirm()
        payments = advance.disbursement_ids.sorted('id')
        self.assertEqual(payments[0].linked_account_id, self.dues_account)
        self.assertEqual(payments[1].linked_account_id, other)


@tagged('post_install', '-at_install')
class TestCorrectionPath(TestAdvanceDisbursement):
    """مسار التصحيح بعد الصرف - زرٌّ واحد، وقيدٌ واحد.

    كان على المحاسب أن يختار بين "إرجاع للتصحيح" و"إلغاء التنفيذ
    وتصحيح"، والفرقُ بينهما تقنيٌّ لا يعرفه: هل الفترةُ مقفلة؟ وهل
    الدفترُ مُؤمَّن؟ فاختار الثاني، فتراكمت القيودُ العكسية - سبعةُ
    قيودٍ على سلفةٍ واحدةٍ في الواقع.
    """

    def _second_journal(self):
        return self.env['account.journal'].create({
            'name': 'بنك ثانٍ (اختبار)', 'code': 'TCB2', 'type': 'bank',
            'company_id': self.company.id})

    def _disburse(self, advance, amount, when, journal=None, mode='partial'):
        self.env['bank.settlement.advance.disbursement.wizard'].create({
            'advance_id': advance.id, 'mode': mode, 'amount': amount,
            'date': when, 'journal_id': (journal or self.journal).id,
            'linked_account_id': self.dues_account.id,
            'advance_reason_id': advance.advance_reason_id.id,
        }).action_confirm()

    # ------------------------------------------------------------------
    def test_correcting_a_two_instalment_advance_is_no_longer_refused(self):
        """الرسالةُ التي أوقفت المستخدم: "صُرفت على 2 دفعات - استخدم
        إلغاء التنفيذ". والرفضُ لم يكن مبدأً بل قصوراً."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 500.0, date(2026, 11, 25))
        self._disburse(advance, 500.0, date(2026, 11, 25),
                       journal=self._second_journal())
        self.assertEqual(advance.state, 'paid')

        advance.action_return_for_correction(
            target_state='approved', reason='تصحيح التاريخ')

        self.assertEqual(advance.state, 'approved')

    def test_the_corrected_entry_carries_the_new_date(self):
        """جوهرُ الشكوى: "تاريخ المحاسبة يبقى كالقديم"."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 1000.0, date(2026, 11, 25), mode='full')
        advance.action_return_for_correction(
            target_state='approved', reason='تصحيح')
        self._disburse(advance, 1000.0, date(2026, 12, 16), mode='full')

        self.assertEqual(advance.move_id.state, 'posted')
        self.assertEqual(advance.move_id.date, date(2026, 12, 16))

    def test_the_correction_reuses_the_draft_and_leaves_no_orphan(self):
        """كان الصرفُ يرى الرابطَ موجوداً فيصنع قيداً ثانياً، وتبقى
        المسودةُ معلَّقةً والسلفةُ مربوطةً بها - فيفتح زرُّ القيد
        الورقةَ الملغاة بتاريخها القديم."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 1000.0, date(2026, 11, 25), mode='full')
        first_move = advance.move_id
        advance.action_return_for_correction(
            target_state='approved', reason='تصحيح')
        self._disburse(advance, 1000.0, date(2026, 12, 16), mode='full')

        self.assertEqual(advance.move_id, first_move,
                         'صُنع قيدٌ ثانٍ بدل استعمال المسودة')
        drafts = self.env['account.move'].search([
            ('is_bank_settlement_move', '=', True),
            ('ref', '=', advance.name), ('state', '=', 'draft')])
        self.assertFalse(drafts, 'بقيت مسودةٌ معلَّقة')

    def test_the_extra_entry_is_cancelled_not_deleted(self):
        """حذفُ قيد سدادٍ ممنوعٌ منعاً مطلقاً (حادثةٌ حقيقية: قيدُ سلفةٍ
        اختفى وسجلُّه يقول "تم الصرف") - فيُلغى ويبقى مرئياً."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 500.0, date(2026, 11, 25))
        self._disburse(advance, 500.0, date(2026, 11, 25),
                       journal=self._second_journal())
        extra = (advance.disbursement_ids
                 .filtered(lambda d: d.move_id != advance.move_id).move_id)

        advance.action_return_for_correction(
            target_state='approved', reason='تصحيح')

        self.assertTrue(extra.exists(), 'حُذف القيد بدل أن يُلغى')
        self.assertEqual(extra.state, 'cancel')

    def test_the_books_balance_after_a_full_correction_cycle(self):
        """القياسُ الذي يهمّ: ألفٌ صُرفت، فأُعيدت، فصُرفت - الدفاترُ
        تقول ألفاً لا ثلاثة آلاف."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 500.0, date(2026, 11, 25))
        self._disburse(advance, 500.0, date(2026, 11, 25),
                       journal=self._second_journal())
        advance.action_return_for_correction(
            target_state='approved', reason='تصحيح')
        self._disburse(advance, 1000.0, date(2026, 12, 16), mode='full')

        moves = self.env['account.move'].search([
            ('is_bank_settlement_move', '=', True), ('ref', '=', advance.name)])
        posted = moves.filtered(lambda m: m.state == 'posted')
        self.assertAlmostEqual(
            sum(posted.mapped(lambda m: sum(m.line_ids.mapped('debit')))),
            1000.0, places=2)

    # ------------------------------------------------------------------
    def test_correcting_the_bank_data_does_not_need_a_new_approval(self):
        """سياسةٌ قرّرها صاحبُ العمل: تصحيحُ التاريخ أو البنك لا يمسّ ما
        اعتمده المدير العام - اعتمد مبلغاً لموظف، وكلاهما كما هو.

        وكان الإرجاعُ ينزل دائماً إلى ما قبل اعتماده، بينما "إلغاء
        التنفيذ" يُبقيها عند "تمت الموافقة" - فكان النظامُ يُكلّف
        الطريقَ النظيف اعتماداً جديداً ويُعفي الأفوضى."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 1000.0, date(2026, 11, 25), mode='full')

        self.assertEqual(advance._get_returnable_stages()[0][0], 'approved',
                         '"تمت الموافقة" ليست الوجهة الافتراضية')

        advance.action_return_for_correction(reason='تصحيح التاريخ')
        self.assertEqual(advance.state, 'approved')

    def test_changing_the_amount_still_goes_back_to_the_manager(self):
        """وما مسَّ قرارَ المدير يعود إليه: المبلغُ مقفولٌ في "تمت
        الموافقة"، فمن أراد تغييره نزل إلى "وافق مسؤول المشروع" -
        والقفلُ نفسُه يفرض ذلك بلا شرطٍ جديد."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 1000.0, date(2026, 11, 25), mode='full')
        advance.action_return_for_correction(
            target_state='approved', reason='تصحيح')

        with self.assertRaises(UserError):
            advance.write({'amount': 1200.0})

        advance.action_return_for_correction(
            target_state='pm_approved', reason='تغيير المبلغ')
        advance.write({'amount': 1200.0})
        self.assertAlmostEqual(advance.amount, 1200.0, places=2)

    # ------------------------------------------------------------------
    # المعالج يسأل عن الخطأ لا عن المرحلة
    # ------------------------------------------------------------------
    def _return_wizard(self, advance, scope, reason='تصحيح'):
        return self.env['bank.settlement.return.wizard'].create({
            'res_model': advance._name, 'res_id': advance.id,
            'correction_scope': scope, 'reason': reason,
        })

    def test_correcting_bank_data_keeps_the_managers_approval(self):
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 1000.0, date(2026, 11, 25), mode='full')

        self._return_wizard(advance, 'bank').action_confirm_return()

        self.assertEqual(advance.state, 'approved')

    def test_correcting_the_amount_goes_back_to_the_project_manager(self):
        """قرارُ صاحب العمل: المبلغُ مسؤوليةُ مسؤول المشروع. وموافقتُه
        بُنيت على المبلغ القديم، فإبقاؤها سارية بعد تغييره يعني اعتماداً
        لرقمٍ لم يره صاحبُه."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 1000.0, date(2026, 11, 25), mode='full')

        self._return_wizard(advance, 'amount').action_confirm_return()

        self.assertEqual(advance.state, 'waiting_approval')
        advance.write({'amount': 1200.0})
        self.assertAlmostEqual(advance.amount, 1200.0, places=2)

    def test_only_two_scopes_are_offered(self):
        """كان ثالثٌ لا يفتح بياناً زائداً - نافذةُ التصحيح تفتح المبلغ
        وحدَه أياً كانت الوجهة - وفي الشاشات ذات الاعتماد الواحد كان
        يؤدّي إلى المرحلة نفسِها حرفياً."""
        self.assertEqual(
            [code for code, _label
             in self.env['bank.settlement.mixin'].CORRECTION_SCOPES],
            ['bank', 'amount'])

    def test_returning_bank_data_from_approved_says_no_need(self):
        """بياناتُ التحويل مفتوحةٌ في "تمت الموافقة" أصلاً - فقولُ ذلك
        أنفعُ من رفضٍ غامض."""
        advance = self._approved_advance(1000.0)
        with self.assertRaises(UserError):
            self._return_wizard(advance, 'bank').action_confirm_return()

    def test_the_chatter_records_what_was_corrected(self):
        """المحادثةُ تُسجّل **ما الذي صُحِّح** لا "أُرجع لمرحلة كذا" -
        فيُقرأ السجلُّ بعد شهر ويُفهم."""
        advance = self._approved_advance(1000.0)
        self._disburse(advance, 1000.0, date(2026, 11, 25), mode='full')

        self._return_wizard(
            advance, 'bank', reason='التاريخ كان خطأً').action_confirm_return()

        bodies = ' '.join(advance.message_ids.mapped('body'))
        self.assertIn('بيانات التحويل', bodies)
        self.assertIn('التاريخ كان خطأً', bodies)


@tagged('post_install', '-at_install')
class TestPerInstalmentCorrection(TestAdvanceDisbursement):
    """تصحيحُ دفعةٍ بعينها دون أخواتها.

    كان تصحيحُ تاريخِ دفعةٍ واحدة يُلزم إرجاعَ السلفة كلِّها وإعادةَ
    إدخال دفعاتها - والخطأُ في دفعةٍ لا في السلفة. فصار الزرُّ عند
    الشيء الخطأ.
    """

    def setUp(self):
        super().setUp()
        self.journal2 = self.env['account.journal'].create({
            'name': 'بنك ثانٍ (دفعات)', 'code': 'TPIB2', 'type': 'bank',
            'company_id': self.company.id})

    def _two_instalments(self, total=1000.0):
        advance = self._approved_advance(total)
        W = self.env['bank.settlement.advance.disbursement.wizard']
        for amount, journal in ((total / 2, self.journal),
                                (total / 2, self.journal2)):
            W.create({
                'advance_id': advance.id, 'mode': 'partial',
                'amount': amount, 'date': date(2026, 11, 25),
                'journal_id': journal.id,
                'linked_account_id': self.dues_account.id,
                'advance_reason_id': advance.advance_reason_id.id,
            }).action_confirm()
        return advance

    def _correct(self, disbursement, **changes):
        advance = disbursement.advance_id
        vals = {
            'advance_id': advance.id,
            'disbursement_id': disbursement.id,
            'mode': 'partial',
            'amount': disbursement.amount,
            'date': disbursement.date,
            'journal_id': disbursement.journal_id.id,
            'linked_account_id': disbursement.linked_account_id.id,
            'advance_reason_id': advance.advance_reason_id.id,
        }
        vals.update(changes)
        return self.env[
            'bank.settlement.advance.disbursement.wizard'
        ].create(vals).action_confirm()

    # ------------------------------------------------------------------
    def test_correcting_one_instalment_leaves_its_sister_untouched(self):
        advance = self._two_instalments()
        first, second = advance.disbursement_ids.sorted('id')
        second_date, second_move = second.date, second.move_id

        self._correct(first, date=date(2026, 12, 1))

        self.assertEqual(first.date, date(2026, 12, 1))
        self.assertEqual(second.date, second_date, 'مُسّت الدفعة الأخرى')
        self.assertEqual(second.move_id, second_move)
        self.assertEqual(second.move_id.state, 'posted')

    def test_the_corrected_instalment_keeps_its_own_entry(self):
        """قيدٌ واحد: يعود مسودةً ويُكتب بالقيم الجديدة ويُرحَّل - بلا
        عكسٍ وبلا قيدٍ ثانٍ."""
        advance = self._two_instalments()
        first = advance.disbursement_ids.sorted('id')[0]
        original = first.move_id

        self._correct(first, date=date(2026, 12, 1))

        self.assertEqual(first.move_id, original, 'صُنع قيدٌ ثانٍ')
        self.assertEqual(original.state, 'posted')
        self.assertEqual(original.date, date(2026, 12, 1))
        moves = self.env['account.move'].search([
            ('is_bank_settlement_move', '=', True), ('ref', '=', advance.name)])
        self.assertEqual(len(moves), 2, 'عددُ القيود تغيّر')

    def test_lowering_an_instalment_reopens_the_advance(self):
        """المبالغُ تتحدّث نفسها، لكن **الحالة لا** - تُكتب يدوياً عند
        الصرف. فبلا إعادة قراءتها تبقى السلفةُ تقول "تم الصرف" وقد
        نقصت مئةُ ريال."""
        advance = self._two_instalments()
        first = advance.disbursement_ids.sorted('id')[0]
        self.assertEqual(advance.state, 'paid')

        self._correct(first, amount=400.0)

        self.assertEqual(advance.state, 'approved')
        self.assertAlmostEqual(advance.disbursed_amount, 900.0, places=2)
        self.assertAlmostEqual(advance.undisbursed_amount, 100.0, places=2)

    def test_raising_it_back_closes_the_advance_again(self):
        advance = self._two_instalments()
        first = advance.disbursement_ids.sorted('id')[0]
        self._correct(first, amount=400.0)
        self.assertEqual(advance.state, 'approved')

        self._correct(first, amount=500.0)

        self.assertEqual(advance.state, 'paid')

    def test_a_correction_cannot_exceed_the_approved_amount(self):
        """تصحيحُ دفعةٍ ليس باباً خلفياً لصرف ما لم يعتمده المدير."""
        advance = self._two_instalments()
        first = advance.disbursement_ids.sorted('id')[0]

        with self.assertRaises(UserError):
            self._correct(first, amount=900.0)

    def test_a_cancelled_instalment_cannot_be_corrected(self):
        advance = self._two_instalments()
        first = advance.disbursement_ids.sorted('id')[0]
        first._reverse('إلغاء')

        with self.assertRaises(UserError):
            first.action_open_correction_wizard()

    def test_the_card_follows_the_latest_instalment_not_the_corrected_one(self):
        """وإلا بدا على البطاقة دفترُ دفعةٍ قديمةٍ بعد تصحيحها - خلافَ
        ما استقرّ عليه التصميم."""
        advance = self._two_instalments()
        first, second = advance.disbursement_ids.sorted('id')

        self._correct(first, date=date(2026, 11, 1))

        self.assertEqual(advance.transfer_date, second.date)
        self.assertEqual(advance.journal_id, second.journal_id)

    def test_the_books_still_balance_after_a_correction(self):
        advance = self._two_instalments()
        first = advance.disbursement_ids.sorted('id')[0]

        self._correct(first, amount=400.0, date=date(2026, 12, 1))

        posted = self.env['account.move'].search([
            ('is_bank_settlement_move', '=', True), ('ref', '=', advance.name),
            ('state', '=', 'posted')])
        self.assertAlmostEqual(
            sum(posted.mapped(lambda m: sum(m.line_ids.mapped('debit')))),
            900.0, places=2)

    def test_the_instalments_are_on_the_card_not_behind_a_stat_button(self):
        """زرُّ تصحيح الدفعة يعيش على سطرها. وكان السطرُ لا يُرى إلا
        بزرٍّ إحصائيٍّ يختفي إن كانت الدفعةُ واحدة - فلا سبيل لتصحيحها
        إطلاقاً. واللافتةُ كانت تدلّ على "القيد المحاسبي" أي على قيود
        اليومية لا على الدفعات، فيذهب الباحثُ إلى حيث لا زرّ."""
        form = self.env['bank.settlement.advance'].get_views(
            [(self.env.ref(
                'bank_settlement.view_bank_settlement_advance_form').id,
              'form')])['views']['form']['arch']
        self.assertIn('disbursement_ids', form)
        self.assertIn('دفعات الصرف', form)

    def test_the_correction_button_reaches_the_instalment_views(self):
        for xmlid, view_type in (
            ('bank_settlement.view_bank_settlement_advance_disbursement_list',
             'list'),
            ('bank_settlement.view_bank_settlement_advance_disbursement_form',
             'form'),
        ):
            arch = self.env['bank.settlement.advance.disbursement'].get_views(
                [(self.env.ref(xmlid).id, view_type)]
            )['views'][view_type]['arch']
            self.assertIn('action_open_correction_wizard', arch, xmlid)


@tagged('post_install', '-at_install')
class TestManualPostingIsBlocked(TestAdvanceDisbursement):
    """الترحيلُ اليدويُّ لقيد سدادٍ من شاشة المحاسبة.

    ثغرةٌ من عائلة الثغرات التي حُرست منها unlink و button_draft و
    button_cancel - **والترحيل بقي مفتوحاً**. وبعد "إرجاع للتصحيح"
    يصير القيد مسودة، فمن يفتحه ويضغط "منشور" يُرحّله خارج المسار:
    السجلُّ يقول "لم يُصرف" والمالُ خرج، ولا سطرَ دفعةٍ يُنشأ - ثم
    يضغط "تم الصرف" فيُصنع قيدٌ ثانٍ ويُصرف المبلغ مرتين.
    """

    def _disbursed_then_returned(self):
        advance = self._approved_advance(100.0)
        self.env['bank.settlement.advance.disbursement.wizard'].create({
            'advance_id': advance.id, 'mode': 'full', 'amount': 100.0,
            'date': date(2026, 11, 25), 'journal_id': self.journal.id,
            'linked_account_id': self.dues_account.id,
            'advance_reason_id': advance.advance_reason_id.id,
        }).action_confirm()
        advance.action_return_for_correction(
            target_state='approved', reason='تصحيح')
        return advance

    def test_posting_a_settlement_entry_by_hand_is_refused(self):
        advance = self._disbursed_then_returned()
        self.assertEqual(advance.move_id.state, 'draft')

        with self.assertRaises(UserError):
            advance.move_id.action_post()

        self.assertEqual(advance.move_id.state, 'draft')
        self.assertEqual(advance.state, 'approved')

    def test_the_disburse_button_still_posts_the_same_entry(self):
        """الحارسُ يمنع اليد لا المسار: الصرفُ يُرحّل القيدَ نفسَه
        بالتاريخ الجديد - قيدٌ واحد لا ثانٍ."""
        advance = self._disbursed_then_returned()
        original = advance.move_id

        self.env['bank.settlement.advance.disbursement.wizard'].create({
            'advance_id': advance.id, 'mode': 'full', 'amount': 100.0,
            'date': date(2026, 12, 16), 'journal_id': self.journal.id,
            'linked_account_id': self.dues_account.id,
            'advance_reason_id': advance.advance_reason_id.id,
        }).action_confirm()

        self.assertEqual(advance.state, 'paid')
        self.assertEqual(advance.move_id, original)
        self.assertEqual(advance.move_id.state, 'posted')
        self.assertEqual(advance.move_id.date, date(2026, 12, 16))
        self.assertEqual(len(self.env['account.move'].search(
            [('ref', '=', advance.name)])), 1)

    def test_an_ordinary_entry_is_not_affected(self):
        """الحارسُ محصورٌ بقيود السداد: قيدٌ محاسبيٌّ عاديٌّ يُرحَّل
        كما كان."""
        move = self.env['account.move'].create({
            'move_type': 'entry', 'journal_id': self.journal.id,
            'date': date(2026, 12, 1),
            'line_ids': [
                (0, 0, {'account_id': self.dues_account.id, 'debit': 10.0,
                        'credit': 0.0, 'name': 'اختبار'}),
                (0, 0, {'account_id': self.dues_account.id, 'debit': 0.0,
                        'credit': 10.0, 'name': 'اختبار'}),
            ],
        })
        move.action_post()
        self.assertEqual(move.state, 'posted')


@tagged('post_install', '-at_install')
class TestForgedContextIsRefused(TestAdvanceDisbursement):
    """مفتاحُ "النداء الداخلي" لا يُزوَّر من عميل.

    السياقُ في أودو يصل من العميل مع كل نداء RPC. ومجموعةُ المراجِع
    تملك الكتابة على سطور الدفعات - فكان يكفيها أن تُمرّر المفتاح
    لتُغيّر **مبلغ دفعةٍ مرحَّلة** بلا أن يتحرّك قيدُها المحاسبي ولا
    أن يُفحص سقفُ ما اعتمده المدير: الدفاترُ تقول شيئاً والسجلُّ يقول
    غيره.

    وهي بعينها الثغرةُ التي يوثّق `internal_context.py` أنها ثبتت
    عملياً على مفاتيحَ أخرى فعولجت - وبقي هذا المفتاح نصّاً عادياً.
    """

    def _reviewer(self):
        return self.env['res.users'].create({
            'name': 'مراجع السداد', 'login': 'bs_reviewer_forge',
            'company_id': self.company.id,
            'company_ids': [(6, 0, self.company.ids)],
            'group_ids': [(6, 0, [
                self.env.ref('base.group_user').id,
                self.env.ref(
                    'bank_settlement.group_bank_settlement_reviewer').id,
            ])],
        })

    def _posted_instalment(self):
        advance = self._approved_advance(1000.0)
        self.env['bank.settlement.advance.disbursement.wizard'].create({
            'advance_id': advance.id, 'mode': 'full', 'amount': 1000.0,
            'date': date(2026, 11, 25), 'journal_id': self.journal.id,
            'linked_account_id': self.dues_account.id,
            'advance_reason_id': advance.advance_reason_id.id,
        }).action_confirm()
        return advance.disbursement_ids.filtered(lambda d: d.state == 'posted')

    def test_a_forged_context_key_no_longer_opens_the_guard(self):
        instalment = self._posted_instalment()
        reviewer = self._reviewer()

        with self.assertRaises(UserError):
            instalment.with_user(reviewer).with_context(
                bank_settlement_disbursement_internal=True,
            ).write({'amount': 99999.0})

        self.assertAlmostEqual(instalment.amount, 1000.0, places=2)

    def test_the_guard_still_refuses_without_any_context(self):
        instalment = self._posted_instalment()
        with self.assertRaises(UserError):
            instalment.write({'amount': 50.0})

    def test_the_internal_path_still_works(self):
        """الحارسُ يمنع التزوير لا العمل: مسارُ التصحيح يكتب كما كان."""
        instalment = self._posted_instalment()
        advance = instalment.advance_id

        self.env['bank.settlement.advance.disbursement.wizard'].create({
            'advance_id': advance.id, 'disbursement_id': instalment.id,
            'mode': 'partial', 'amount': 800.0, 'date': date(2026, 12, 1),
            'journal_id': self.journal.id,
            'linked_account_id': self.dues_account.id,
            'advance_reason_id': advance.advance_reason_id.id,
        }).action_confirm()

        self.assertAlmostEqual(instalment.amount, 800.0, places=2)
        self.assertEqual(instalment.move_id.state, 'posted')
        self.assertAlmostEqual(
            sum(instalment.move_id.line_ids.mapped('debit')), 800.0, places=2)


@tagged('post_install', '-at_install')
class TestSponsorshipIndicator(TestAdvanceDisbursement):
    """حالةُ المندوب تُرى لحظةَ اختياره.

    "نوع الموظف" تصنيفٌ يدويّ لا يُملأ تلقائياً إلا للمتعاون - فمن
    كان على كفالةٍ يبقى حقلُه فارغاً، ولا يدري المحاسبُ أفارغٌ لأنه
    على كفالة أم لأن أحداً نسي أن يملأه.
    """

    def _advance_for(self, employee):
        return self.env['bank.settlement.advance'].create({
            'employee_id': employee.id,
            'advance_reason_id': self.reason.id,
            'amount': 100.0,
            'payment_method': 'stc_pay', 'stc_number': '0501234567',
        })

    def test_a_freelancer_shows_as_freelancer(self):
        self.employee.is_freelancer = True
        advance = self._advance_for(self.employee)
        self.assertEqual(advance.employee_sponsorship, 'freelancer')

    def test_anyone_else_shows_as_sponsored(self):
        self.employee.is_freelancer = False
        advance = self._advance_for(self.employee)
        self.assertEqual(advance.employee_sponsorship, 'sponsored')

    def test_it_is_empty_without_an_employee(self):
        advance = self.env['bank.settlement.advance'].create({
            'advance_reason_id': self.reason.id, 'amount': 100.0,
            'payment_method': 'stc_pay', 'stc_number': '0501234567',
        })
        self.assertFalse(advance.employee_sponsorship)

    def test_it_follows_the_employee_and_never_goes_stale(self):
        """محسوبٌ غيرُ مخزَّن عمداً: متعاونٌ عاد بكفالةٍ تتبعه قراءتُه
        من تلقائها، ولو خُزِّنت لجمّدت حقيقةً انتهت."""
        self.employee.is_freelancer = True
        advance = self._advance_for(self.employee)
        self.assertEqual(advance.employee_sponsorship, 'freelancer')

        self.employee.is_freelancer = False
        advance.invalidate_recordset(['employee_sponsorship'])

        self.assertEqual(advance.employee_sponsorship, 'sponsored')

    def test_a_settlement_user_without_hr_rights_can_read_it(self):
        """`is_freelancer` من recruitment_workflow وليس في
        hr.employee.public - فبلا compute_sudo كان مستخدمُ السداد
        البنكي يتلقّى AccessError بمجرد فتح السجل. وهي ثغرةٌ وقعت
        فعلاً هنا من قبل في `_onchange_employee_id`."""
        self.employee.is_freelancer = True
        advance = self._advance_for(self.employee)
        user = self.env['res.users'].create({
            'name': 'موظف سداد', 'login': 'bs_plain_user_sponsor',
            'company_id': self.company.id,
            'company_ids': [(6, 0, self.company.ids)],
            'group_ids': [(6, 0, [
                self.env.ref('base.group_user').id,
                self.env.ref(
                    'bank_settlement.group_bank_settlement_reviewer').id,
            ])],
        })
        self.assertEqual(
            advance.with_user(user).employee_sponsorship, 'freelancer')

    def test_the_badge_reaches_every_settlement_form(self):
        for xmlid in (
            'bank_settlement.view_bank_settlement_advance_form',
            'bank_settlement.view_bank_settlement_government_fee_form',
            'bank_settlement.view_bank_settlement_medical_insurance_form',
            'bank_settlement.view_bank_settlement_vehicle_transfer_form',
            'bank_settlement.view_bank_settlement_representative_form',
        ):
            view = self.env.ref(xmlid, raise_if_not_found=False)
            if not view:
                continue
            arch = self.env[view.model].get_views(
                [(view.id, 'form')])['views']['form']['arch']
            self.assertIn('employee_sponsorship', arch, xmlid)
