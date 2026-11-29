# -*- coding: utf-8 -*-
"""المتعاون يعود بكفالة.

ثلاث مصائد تحرسها هذه الاختبارات، وكلّها صامتة لولاها:

١. سجل الموظف موجود مسبقاً بنفس رقم الهوية، ففحص التكرار كان يوقف
   الطلب المحوَّل عند **أول خطوة**.
٢. علَم "متعاون" على ملف الموظف يمنعه من مسير الرواتب - ولو نُسي،
   تمّ نقل الكفالة ووُقّع العقد، ثم اكتشف المحاسب في آخر الشهر أن
   الراتب لا يُحتسب.
٣. نوع الطلب حقل مخزَّن: إعادة كتابة الطلب الأول كانت تُغيّر عدد
   المتعاونين في تقارير الأشهر الماضية بأثر رجعي.
"""
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from odoo.addons.recruitment_workflow.models.internal_context import INTERNAL


@tagged('post_install', '-at_install')
class TestFreelancerConversion(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Request = cls.env['recruitment.request']
        cls.Stage = cls.env['recruitment.stage']
        cls.env.user.group_ids |= cls.env.ref(
            'recruitment_workflow.group_recruitment_workflow_operations')

    def _freelancer(self, identification='1098765432'):
        """طلب متعاون مكتمل - بسجل موظف وحالة "مكتمل"."""
        request = self.Request.create({
            'employee_name': 'متعاون عائد',
            'identification_id': identification,
            'mobile': '0551112233',
            'email': 'freelancer@example.invalid',
            'is_freelancer': True,
        })
        employee = self.env['hr.employee'].create({
            'name': 'متعاون عائد',
            'identification_id': identification,
            'is_freelancer': True,
        })
        request.write({'employee_id': employee.id, 'state': 'done'})
        return request, employee

    # ------------------------------------------------------- الإنشاء
    def test_the_conversion_creates_a_sponsored_request(self):
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        new = self.Request.search([('origin_request_id', '=', source.id)])
        self.assertEqual(len(new), 1)
        self.assertFalse(new.is_freelancer)
        self.assertEqual(new.request_type, 'regular')
        self.assertEqual(new.state, 'in_progress')
        self.assertEqual(new.stage_id.code, 'new')

    def test_the_personal_data_carries_over(self):
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        new = self.Request.search([('origin_request_id', '=', source.id)])
        self.assertEqual(new.employee_name, source.employee_name)
        self.assertEqual(new.identification_id, source.identification_id)
        self.assertEqual(new.mobile, source.mobile)
        self.assertEqual(new.email, source.email)

    def test_the_same_employee_record_is_reused(self):
        """لا موظف ثانٍ: يُرقَّى الموجود في مكانه."""
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        new = self.Request.search([('origin_request_id', '=', source.id)])
        self.assertEqual(new.employee_id, employee)
        self.assertEqual(self.env['hr.employee'].with_context(
            active_test=False).search_count(
                [('identification_id', '=', source.identification_id)]), 1)

    def test_the_execution_facts_are_not_copied(self):
        """الرسوم والسيارة والعقد وقائعُ الطلب الأول - نسخُها يجعل
        الطلب الجديد يبدو منفَّذاً قبل أن يبدأ."""
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        new = self.Request.search([('origin_request_id', '=', source.id)])
        self.assertFalse(new.fee_move_id)
        self.assertFalse(new.vehicle_id)
        self.assertFalse(new.car_requested)
        self.assertFalse(new.gov_fee_settled)

    # ------------------------------------------------- الطلب الأصلي
    def test_the_freelancer_request_is_left_untouched(self):
        """لولا هذا لتغيّر عدد المتعاونين في تقارير الأشهر الماضية."""
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        source.invalidate_recordset()
        self.assertTrue(source.is_freelancer)
        self.assertEqual(source.request_type, 'freelancer')
        self.assertEqual(source.state, 'done')

    def test_both_requests_point_at_each_other(self):
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        source.invalidate_recordset()
        self.assertEqual(source.converted_count, 1)
        self.assertEqual(source.converted_request_ids.origin_request_id,
                         source)

    # ------------------------------------------------------- الحرّاس
    def test_a_regular_request_cannot_be_converted(self):
        request = self.Request.create({
            'employee_name': 'موظف عادي', 'identification_id': '1055500011',
            'mobile': '0551110000', 'email': 'r@example.invalid',
        })
        with self.assertRaises(UserError):
            request.action_convert_freelancer_to_sponsored()

    def test_a_freelancer_without_an_employee_is_refused(self):
        request = self.Request.create({
            'employee_name': 'متعاون بلا سجل',
            'identification_id': '1055500022',
            'mobile': '0551110001', 'email': 'f2@example.invalid',
            'is_freelancer': True,
        })
        with self.assertRaises(UserError):
            request.action_convert_freelancer_to_sponsored()

    def test_converting_twice_is_refused_while_the_first_is_open(self):
        """طلبان مفتوحان لنفس الرجل يعنيان نقل كفالة مرتين."""
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        with self.assertRaises(UserError):
            source.action_convert_freelancer_to_sponsored()

    # ------------------------------------------- فحص التكرار
    def test_the_converted_request_can_actually_move(self):
        """المصيدة الأولى: موظفه موجود بنفس الهوية، ففحص التكرار كان
        يوقف الطلب عند أول خطوة برسالة "يوجد موظف مسجّل بالفعل"."""
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        new = self.Request.search([('origin_request_id', '=', source.id)])
        new._check_duplicate_employee()   # لا يرفع

    def test_a_real_duplicate_is_still_refused(self):
        """الاستثناء لموظف الطلب وحده - لا فتحٌ عامّ للتكرار."""
        source, employee = self._freelancer(identification='1077700011')
        other = self.Request.create({
            'employee_name': 'شخص آخر',
            'identification_id': '1077700011',
            'mobile': '0551110002', 'email': 'd@example.invalid',
        })
        with self.assertRaises(UserError):
            other._check_duplicate_employee()

    # ------------------------------------- طلبٌ مفتوحٌ واحد لكل شخص
    def test_two_open_requests_for_one_person_are_refused(self):
        """ما يجب منعه فعلاً: توظيفان متوازيان لنفس الرجل."""
        first = self.Request.create({
            'employee_name': 'أول', 'identification_id': '1066600011',
            'mobile': '0551110010', 'email': 'o1@example.invalid',
        })
        self.assertEqual(first.state, 'in_progress')
        with self.assertRaises(ValidationError):
            self.Request.create({
                'employee_name': 'ثانٍ', 'identification_id': '1066600011',
                'mobile': '0551110011', 'email': 'o2@example.invalid',
            })

    def test_a_closed_request_does_not_block_a_new_one(self):
        """موظفٌ انتهت خدمته ثم عاد: كان مستحيلاً بنيوياً، بلا سبب."""
        first = self.Request.create({
            'employee_name': 'عائد', 'identification_id': '1066600022',
            'mobile': '0551110012', 'email': 'c1@example.invalid',
        })
        first.state = 'done'
        again = self.Request.create({
            'employee_name': 'عائد', 'identification_id': '1066600022',
            'mobile': '0551110012', 'email': 'c2@example.invalid',
        })
        self.assertTrue(again.id)

    def test_the_database_itself_refuses_a_second_open_request(self):
        """الفهرس هو الحارس الحقيقي: قيد Python وحده لا يصمد أمام
        سباق أو نداء RPC مباشر."""
        self.env.cr.execute("""
            SELECT indexdef FROM pg_indexes
            WHERE indexname = %s
        """, (self.Request._OPEN_IDENTIFICATION_INDEX,))
        row = self.env.cr.fetchone()
        self.assertTrue(row, 'الفهرس الجزئي غير موجود في قاعدة البيانات')
        self.assertIn('UNIQUE', row[0].upper())
        self.assertIn('in_progress', row[0])

    # ------------------------------------------- رفع صفة المتعاون
    def test_the_freelancer_flag_survives_until_the_transfer(self):
        """قبل اكتمال النقل هو متعاونٌ حقيقةً - ورفع العلَم مبكراً
        يُدخله مسير الرواتب قبل أن تكون كفالته انتقلت."""
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        self.assertTrue(employee.is_freelancer)

    def test_the_flag_is_cleared_when_sponsorship_completes(self):
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        new = self.Request.search([('origin_request_id', '=', source.id)])
        stage = self.Stage.search([('code', '=', 'sponsorship_done')], limit=1)
        self.assertTrue(stage, 'مرحلة "تم نقل الكفالة" غير معرَّفة')
        new.with_context(skip_stage_validation=INTERNAL).write(
            {'stage_id': stage.id})
        new._apply_stage_side_effects()
        employee.invalidate_recordset()
        self.assertFalse(employee.is_freelancer,
                         'بقي العلَم: لن يدخل مسير الرواتب ولن يعرف أحدٌ لماذا')

    def test_he_can_enter_payroll_after_the_transfer(self):
        """الاختبار الحقيقي للمصيدة الثانية."""
        source, employee = self._freelancer()
        source.action_convert_freelancer_to_sponsored()
        new = self.Request.search([('origin_request_id', '=', source.id)])
        with self.assertRaises(UserError):
            employee._check_payroll_eligible()
        stage = self.Stage.search([('code', '=', 'sponsorship_done')], limit=1)
        new.with_context(skip_stage_validation=INTERNAL).write(
            {'stage_id': stage.id})
        new._apply_stage_side_effects()
        employee.invalidate_recordset()
        employee._check_payroll_eligible()   # لا يرفع

    def test_an_ordinary_freelancer_keeps_his_flag(self):
        """متعاونٌ لم يُحوَّل لا يُمسّ علَمه."""
        source, employee = self._freelancer()
        stage = self.Stage.search([('code', '=', 'sponsorship_done')], limit=1)
        source.with_context(skip_stage_validation=INTERNAL).write(
            {'stage_id': stage.id})
        source._apply_stage_side_effects()
        employee.invalidate_recordset()
        self.assertTrue(employee.is_freelancer)

    # ------------------------------------------- الزرّ من ملف الموظف
    def test_the_button_on_the_employee_file_works(self):
        source, employee = self._freelancer()
        employee.action_convert_freelancer_to_sponsored()
        self.assertEqual(self.Request.search_count(
            [('origin_request_id', '=', source.id)]), 1)

    def test_the_employee_button_refuses_a_non_freelancer(self):
        employee = self.env['hr.employee'].create({'name': 'موظف رسمي'})
        with self.assertRaises(UserError):
            employee.action_convert_freelancer_to_sponsored()

    def test_a_freelancer_with_no_request_gets_a_readable_refusal(self):
        employee = self.env['hr.employee'].create(
            {'name': 'متعاون يدوي', 'is_freelancer': True})
        with self.assertRaises(UserError):
            employee.action_convert_freelancer_to_sponsored()
