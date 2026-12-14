# -*- coding: utf-8 -*-
"""تأجير المركبة لعميلٍ من خارج المجموعة - بالعقد نفسه لا بنموذجٍ ثانٍ.

وأكثرُ ما يُختبَر هنا ليس كوداً كُتب، بل كوداً **لم يُكتب**: الحُرّاسُ
القائمةُ لتأجير الفروع (منعُ التقاطع، منعُ الأرشفة، حسابُ "راكدة"،
عزلُ تحميل الفروع) يجب أن تسري على عقد العميل بلا سطرٍ واحدٍ جديد -
وهذا هو كلُّ مكسبِ وضعِه في الجدول نفسه. فإن انكسر واحدٌ منها عاد
التعقيدُ الذي تجنّبناه.
"""
from datetime import date

from psycopg2 import IntegrityError

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestCustomerRental(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # الأسطولُ هو الشركةُ الأساسيةُ لا شركةٌ تُنشأ: الفوترةُ تحتاج
        # دليلَ حساباتٍ ودفترَ مبيعاتٍ وحساباتِ مدينين، وشركةٌ تُنشأ في
        # اختبارٍ لا شيءَ من ذلك لها - فكان سطرُ الفاتورة يسقط بلا
        # حساب. وهذه بيئةُ الاختبار لا الكود: على الإنتاج تأتي كلُّها
        # مع تثبيت المحاسبة.
        cls.fleet_company = cls.env.company
        cls.fleet_company.write({'is_fleet_owner': True,
                                 'fleet_rental_start_date': date(2026, 1, 1)})
        cls.branch = cls.env['res.company'].create({'name': 'فرع التشغيل'})
        cls.env.user.company_ids |= (cls.fleet_company | cls.branch)
        cls.env.user.group_ids |= cls.env.ref(
            'recruitment_workflow.group_recruitment_workflow_fleet_manager')

        brand = cls.env['fleet.vehicle.model.brand'].create({'name': 'ماركة'})
        model = cls.env['fleet.vehicle.model'].create({
            'name': 'موديل', 'brand_id': brand.id})
        cls.vehicle = cls.env['fleet.vehicle'].create({
            'model_id': model.id, 'company_id': cls.fleet_company.id,
            'rental_monthly_rate': 3000.0, 'license_plate': 'CUS-1'})
        cls.customer = cls.env['res.partner'].create({
            'name': 'مستأجر من الخارج', 'phone': '0551112233'})
        cls.employee = cls.env['hr.employee'].create({
            'name': 'مندوب', 'company_id': cls.branch.id})

    def _rent(self, date_start=date(2026, 3, 1), **extra):
        vals = {
            'vehicle_id': self.vehicle.id,
            'partner_id': self.customer.id,
            'date_start': date_start,
            'monthly_rate': 3000.0,
        }
        vals.update(extra)
        return self.env['fleet.rental.contract'].create(vals)

    # ==================================================================
    # المستأجر
    # ==================================================================
    def test_a_contract_carries_one_tenant_not_two(self):
        with self.assertRaises(IntegrityError):
            with self.cr.savepoint(), mute_logger('odoo.sql_db'):
                self._rent(company_id=self.branch.id)

    def test_a_contract_with_no_tenant_is_refused(self):
        """والصفرُ أخطرُ من الاثنين: مركبةٌ تخرج ولا يُحمَّل أحدٌ أجرتها.

        **وقيدُ بايثون كان يمرّ عليها**: @api.constrains لا يُطلق إلا
        على الحقول الواردة في vals، وهذه حمولةٌ لا تذكر المستأجرَين
        أصلاً. فصار الحارسُ قيدَ قاعدةِ بيانات - لا يُفلت منه إنشاءٌ
        ولا sudo ولا استيراد.
        """
        with self.assertRaises(IntegrityError):
            with self.cr.savepoint(), mute_logger('odoo.sql_db'):
                self.env['fleet.rental.contract'].create({
                    'vehicle_id': self.vehicle.id,
                    'date_start': date(2026, 3, 1),
                    'monthly_rate': 3000.0,
                })

    def test_the_fleet_company_is_not_its_own_customer(self):
        """فاتورةٌ إلى شركةٍ تحمل الرقمَ الضريبيَّ نفسه مخالفة - وهو
        كلُّ سببِ كون تحميل الفروع قيداً داخلياً."""
        with self.assertRaises(ValidationError):
            self._rent(partner_id=self.fleet_company.partner_id.id)

    # ==================================================================
    # بوّابةُ الإتاحة - الفجوةُ الوحيدةُ التي احتاجت كوداً
    # ==================================================================
    def test_renting_to_a_customer_takes_the_car_off_the_available_list(self):
        self.assertEqual(self.vehicle.recruitment_state, 'available')

        self._rent()

        self.assertEqual(self.vehicle.recruitment_state, 'rented_out',
                         'بقيت متاحةً وهي في يد مستأجر')

    def test_returning_it_puts_the_car_back_on_the_list(self):
        """«إذا رجعها ممكن تُؤجَّر لمندوب» - وهذا ما يجب أن يحدث وحده."""
        contract = self._rent()

        contract.action_end(date_end=date(2026, 4, 1))

        self.assertEqual(self.vehicle.recruitment_state, 'available')

    def test_cancelling_also_puts_it_back(self):
        contract = self._rent()
        contract.action_cancel()
        self.assertEqual(self.vehicle.recruitment_state, 'available')

    def test_a_car_back_from_an_accident_is_not_made_available(self):
        """سيارةٌ رجعت بحادثٍ فضُبطت "تحت الإصلاح" ثم أُنهي عقدُها لا
        تُعاد "متاحة" - وإلا أُسندت لمندوبٍ وهي في الورشة."""
        contract = self._rent()
        self.vehicle.recruitment_state = 'under_repair'

        contract.action_end(date_end=date(2026, 4, 1))

        self.assertEqual(self.vehicle.recruitment_state, 'under_repair')

    def test_a_branch_contract_does_not_touch_the_state(self):
        """حالةُ عقد الفرع تُديرها طلباتُ التوظيف نفسها - ولو كتبناها
        هنا أيضاً لتنازع الموضعان."""
        self.env['fleet.rental.contract'].create({
            'vehicle_id': self.vehicle.id,
            'company_id': self.branch.id,
            'date_start': date(2026, 3, 1),
            'monthly_rate': 3000.0,
        })
        self.assertEqual(self.vehicle.recruitment_state, 'available')

    def test_a_rented_car_is_never_pulled_from_its_customer(self):
        """«السيارة انتقلت فعلاً» صحيحةٌ بين فرعين، باطلةٌ مع مستأجرٍ
        دفع شهراً مقدَّماً."""
        self._rent()

        with self.assertRaises(UserError):
            self.env['fleet.rental.contract']._issue_for_assignment(
                self.vehicle, self.branch, employee=self.employee,
                date_start=date(2026, 3, 15))

    # ==================================================================
    # الحُرّاسُ القائمةُ تسري بلا سطرٍ جديد
    # ==================================================================
    def test_the_overlap_guard_already_covers_customer_contracts(self):
        self._rent()
        with self.assertRaises(ValidationError):
            self._rent(date_start=date(2026, 3, 10))

    def test_a_car_out_with_a_customer_cannot_be_archived(self):
        self._rent()
        with self.assertRaises(UserError):
            self.vehicle.write({'active': False})

    def test_a_car_out_with_a_customer_is_not_reported_idle(self):
        """شاشةُ الركود كانت ستكذب على مدير الأسطول في أكثر أيام
        المركبة كسباً."""
        self._rent()
        self.assertFalse(self.vehicle.is_rental_idle)

    def test_the_vehicle_card_names_the_customer(self):
        """وبلا هذا تقول البطاقة "الفرع المستأجر: (فارغ)" فيظنُّها
        مديرُ الأسطول حرّة."""
        self._rent()
        self.assertEqual(self.vehicle.rental_partner_id, self.customer)
        self.assertFalse(self.vehicle.rental_branch_id)

    def test_a_customer_contract_never_enters_the_branch_charge(self):
        """عزلُ المالَين: الفرعُ قيدٌ داخلي، والعميلُ فاتورة. ولو تسرّب
        عقدُ عميلٍ إلى التحميل لحُمِّل فرعٌ أجرةَ سيارةٍ لم يرَها."""
        self._rent(date_start=date(2026, 2, 1))
        charge = self.env['fleet.branch.rental.charge'].create({
            'company_id': self.branch.id, 'period_date': date(2026, 3, 1)})

        charge.action_generate_lines()

        self.assertFalse(charge.line_ids)
        self.assertEqual(charge.amount_rent, 0.0)

    # ==================================================================
    # العدّاد
    # ==================================================================
    def test_the_odometer_does_not_run_backwards(self):
        contract = self._rent(odometer_out=50000)
        with self.assertRaises(ValidationError):
            contract.odometer_in = 49000

    def test_the_distance_is_the_difference(self):
        contract = self._rent(odometer_out=50000)
        contract.odometer_in = 53200
        self.assertEqual(contract.distance_km, 3200)

    def test_the_distance_is_zero_until_the_car_is_back(self):
        """وليس سالباً ولا خمسين ألفاً: قراءةٌ واحدةٌ لا تُنتج مسافة."""
        contract = self._rent(odometer_out=50000)
        self.assertEqual(contract.distance_km, 0)

    # ==================================================================
    # الحساب - دالةٌ نقيّة
    # ==================================================================
    def test_a_whole_month_costs_exactly_the_monthly_rate(self):
        """لا 31/30 منها في مارس ولا 28/30 في فبراير: من وقّع على
        ثلاثة آلافٍ شهرياً يدفع ثلاثة آلاف."""
        Contract = self.env['fleet.rental.contract']
        for start, stop in ((date(2026, 3, 1), date(2026, 4, 1)),
                            (date(2026, 2, 1), date(2026, 3, 1))):
            amount, months, days = Contract._rental_amount(3000.0, start, stop)
            self.assertAlmostEqual(amount, 3000.0, places=2)
            self.assertEqual((months, days), (1, 0))

    def test_a_month_and_a_half_adds_the_remainder_by_days(self):
        Contract = self.env['fleet.rental.contract']
        amount, months, days = Contract._rental_amount(
            3000.0, date(2026, 3, 1), date(2026, 4, 16))
        self.assertEqual((months, days), (1, 15))
        self.assertAlmostEqual(amount, 3000.0 + 3000.0 / 30 * 15, places=2)

    def test_an_empty_period_costs_nothing(self):
        Contract = self.env['fleet.rental.contract']
        amount, months, days = Contract._rental_amount(
            3000.0, date(2026, 3, 1), date(2026, 3, 1))
        self.assertEqual((amount, months, days), (0.0, 0, 0))

    # ==================================================================
    # الفاتورة
    # ==================================================================
    def _configure_product(self):
        product = self.env['product.product'].create({
            'name': 'أجرة تأجير مركبة', 'type': 'service'})
        self.fleet_company.fleet_rental_product_id = product
        return product

    def test_a_branch_contract_is_never_invoiced(self):
        contract = self.env['fleet.rental.contract'].create({
            'vehicle_id': self.vehicle.id, 'company_id': self.branch.id,
            'date_start': date(2026, 3, 1), 'monthly_rate': 3000.0})
        with self.assertRaises(UserError):
            contract.action_create_invoice()

    def test_invoicing_without_a_configured_product_says_so(self):
        """ولا يُخمَّن حسابُ إيرادٍ ولا تُنسى ضريبةٌ في فاتورةٍ تذهب
        إلى زاتكا."""
        self.fleet_company.fleet_rental_product_id = False
        contract = self._rent()
        with self.assertRaises(UserError):
            contract.action_create_invoice()

    def test_the_invoice_covers_the_contract_period(self):
        self._configure_product()
        contract = self._rent(date_start=date(2026, 3, 1))
        contract.action_end(date_end=date(2026, 4, 1))

        contract.action_create_invoice()

        self.assertEqual(len(contract.move_ids), 1)
        move = contract.move_ids
        self.assertEqual(move.move_type, 'out_invoice')
        self.assertEqual(move.partner_id, self.customer)
        self.assertAlmostEqual(move.invoice_line_ids.price_unit, 3000.0,
                               places=2)
        self.assertEqual(contract.invoiced_until, date(2026, 3, 31),
                         'يومُ الإرجاع لا يُحتسب')

    def test_the_same_period_is_never_invoiced_twice(self):
        """أخطرُ عيبٍ محتملٍ هنا مالٌ مكرَّر: ضغطتان على الزرّ لا
        تُصدران فاتورتين لنفس الشهر."""
        self._configure_product()
        contract = self._rent(date_start=date(2026, 3, 1))
        contract.action_end(date_end=date(2026, 4, 1))
        contract.action_create_invoice()

        with self.assertRaises(UserError):
            contract.action_create_invoice()

        self.assertEqual(len(contract.move_ids), 1)

    def test_the_next_invoice_starts_where_the_last_one_stopped(self):
        self._configure_product()
        contract = self._rent(date_start=date(2026, 3, 1))
        contract.sudo().invoiced_until = date(2026, 3, 31)
        contract.action_end(date_end=date(2026, 5, 1))

        contract.action_create_invoice()

        self.assertAlmostEqual(contract.move_ids.invoice_line_ids.price_unit,
                               3000.0, places=2)
        self.assertEqual(contract.invoiced_until, date(2026, 4, 30))

    def test_the_invoice_is_linked_back_to_its_contract(self):
        self._configure_product()
        contract = self._rent(date_start=date(2026, 3, 1))
        contract.action_end(date_end=date(2026, 4, 1))
        contract.action_create_invoice()
        self.assertEqual(contract.move_ids.fleet_rental_contract_id, contract)
