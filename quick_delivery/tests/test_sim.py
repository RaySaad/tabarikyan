# -*- coding: utf-8 -*-
"""شرائح الاتصالات: البضاعة مع المندوب لا في فرع.

ثلاث مصائد تحرسها هذه الاختبارات:

١. الطلب بلا فرع كان **لا يُنشأ أصلاً**: قيد الإحداثيات يرفض الصفر،
   فيُلفَّق موقعٌ لا معنى له، ثم يُقاس عليه "وصلت للفرع" فيُرفض من كل
   مكان ويقف المندوب عاجزاً.
٢. الإسناد بالمسافة وحدها يُعطي الطلب لأقرب مندوب **لا يحمل شريحة**،
   فيردّه بعد دقيقة ويدور الطلب على الجميع بلا جدوى.
٣. الإغلاق بلا رقم تسلسلي يُضيّع الجواب الوحيد على "أي شريحة بيد من"
   - وهو ما يُسأل عنه عند كل نزاع.
"""
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .test_quick_delivery import QuickDeliveryCommon


@tagged('post_install', '-at_install')
class TestSimDelivery(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Operator = cls.env['quick.delivery.sim.operator']
        cls.stc = Operator.create({'name': 'إس تي سي', 'code': 'STC'})
        cls.zain = Operator.create({'name': 'زين', 'code': 'ZAIN'})
        cls.Sim = cls.env['quick.delivery.sim']

    def _sim(self, serial, operator=None, driver=None):
        sim = self.Sim.create({
            'serial': serial, 'operator_id': (operator or self.stc).id})
        if driver:
            sim._qd_issue_to(driver)
        return sim

    def _sim_order(self, ref='SIM-1', operator=None, **extra):
        vals = {
            'client_id': self.client.id,
            'merchant_order_id': ref,
            'origin_type': 'driver_stock',
            'sim_operator_id': (operator or self.stc).id,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800,
        }
        vals.update(extra)
        return self.Order.create(vals)

    # ------------------------------------------------ لا فرع يُقصد
    def test_an_order_needs_no_store_coordinates(self):
        """المصيدة الأولى: قيد الإحداثيات كان يمنع إنشاءه رأساً."""
        self._sim(serial='8966 0000 0000 0001', driver=self.driver)
        order = self._sim_order('SIM-NOSTORE')
        self.assertTrue(order.id)
        self.assertEqual(order.store_name, 'عهدة المندوب')

    def test_a_merchant_order_still_needs_them(self):
        """الضابط: الاسترخاء للعهدة وحدها لا فتحٌ عام."""
        with self.assertRaises(ValidationError):
            self.Order.create({
                'client_id': self.client.id,
                'merchant_order_id': 'SIM-STILL',
                'store_name': 'فرع', 'customer_name': 'عميل',
                'customer_phone': '0550000000',
                'customer_lat': 24.72, 'customer_lng': 46.68,
            })

    def test_an_order_from_stock_needs_an_operator(self):
        """بلا مشغّل لا يُعرف أي مندوب يحمل ما يُسلَّم."""
        with self.assertRaises(ValidationError):
            self.Order.create({
                'client_id': self.client.id,
                'merchant_order_id': 'SIM-NOOP',
                'origin_type': 'driver_stock',
                'customer_name': 'عميل', 'customer_phone': '0550000000',
                'customer_lat': 24.72, 'customer_lng': 46.68,
            })

    def test_accepting_skips_the_pickup_leg(self):
        """البضاعة في حقيبته منذ الصباح - "وصلت للفرع" زرٌّ بلا معنى."""
        self._sim('89660000000002', driver=self.driver)
        order = self._sim_order('SIM-ACCEPT')
        self.assertEqual(order.state, 'driver_assigned')
        order._qd_accept(self.driver)
        self.assertEqual(order.state, 'picked_up')

    def test_the_store_geofence_is_not_applied(self):
        self._sim('89660000000003', driver=self.driver)
        order = self._sim_order('SIM-GEO')
        self.assertIsNone(order._qd_check_location(
            'picked_up', lat=25.9, lng=45.1, accuracy=10))

    def test_the_customer_geofence_still_applies(self):
        """الضابط: السياج لم يُطفأ، نُقل موضعه فقط."""
        self._sim('89660000000004', driver=self.driver)
        order = self._sim_order('SIM-GEO2')
        with self.assertRaises(UserError):
            order._qd_check_location('delivered', lat=25.9, lng=45.1,
                                     accuracy=10)

    # ------------------------------------------------ الإسناد بالمخزون
    def test_only_a_driver_holding_a_sim_is_assigned(self):
        """المصيدة الثانية."""
        order = self._sim_order('SIM-NOHOLD')
        self.assertFalse(order.driver_id)
        self.assertIn('SIM', order.dispatch_note or '')

    def test_the_operator_must_match(self):
        """معه زين والطلب إس تي سي - ليس مرشّحاً."""
        self._sim('89660000000005', operator=self.zain, driver=self.driver)
        order = self._sim_order('SIM-WRONGOP', operator=self.stc)
        self.assertFalse(order.driver_id)

    def test_a_holder_is_assigned(self):
        self._sim('89660000000006', driver=self.driver)
        order = self._sim_order('SIM-HOLD')
        self.assertEqual(order.driver_id, self.driver)

    def test_an_ordinary_order_ignores_stock(self):
        """الضابط: شرط المخزون لا يتسرّب إلى طلبات السوبرماركت."""
        order = self._order(merchant_order_id='SIM-PLAIN')
        self.assertEqual(order.driver_id, self.driver)

    # ------------------------------------------------------- التسليم
    def _ready(self, ref, serial='89660000000010'):
        sim = self._sim(serial, driver=self.driver)
        order = self._sim_order(ref)
        order._qd_accept(self.driver)
        return order, sim

    def test_delivery_without_a_serial_is_refused(self):
        """المصيدة الثالثة."""
        order, _sim = self._ready('SIM-NOSERIAL')
        with self.assertRaises(UserError):
            order.action_mark_delivered(otp_code=order.sudo().delivery_otp)
        self.assertEqual(order.state, 'picked_up', 'أُغلق رغم رفض الرقم')

    def test_a_serial_from_another_driver_is_refused(self):
        other = self.Driver.create({'name': 'مندوب آخر',
                                    'phone': '0557770001', 'work_sims': True})
        stranger = self._sim('89660000000011', driver=other)
        order, _sim = self._ready('SIM-OTHER')
        with self.assertRaises(UserError):
            order.action_mark_delivered(
                otp_code=order.sudo().delivery_otp,
                sim_serial=stranger.serial)

    def test_an_unknown_serial_is_refused(self):
        order, _sim = self._ready('SIM-UNKNOWN')
        with self.assertRaises(UserError):
            order.action_mark_delivered(
                otp_code=order.sudo().delivery_otp,
                sim_serial='00000000000000')

    def test_a_wrong_operator_serial_is_refused(self):
        zain_sim = self._sim('89660000000012', operator=self.zain,
                             driver=self.driver)
        order, _sim = self._ready('SIM-OPMIX', serial='89660000000013')
        with self.assertRaises(UserError):
            order.action_mark_delivered(
                otp_code=order.sudo().delivery_otp,
                sim_serial=zain_sim.serial)

    def test_a_good_delivery_closes_the_sim(self):
        order, sim = self._ready('SIM-OK', serial='89660000000014')
        order.action_mark_delivered(otp_code=order.sudo().delivery_otp,
                                    sim_serial='8966-0000 0000 14',
                                    recipient_id='1012345678')
        order.invalidate_recordset()
        sim.invalidate_recordset()
        self.assertEqual(order.state, 'delivered')
        self.assertEqual(sim.state, 'delivered')
        self.assertEqual(sim.order_id, order)
        self.assertEqual(order.sim_id, sim)
        self.assertEqual(order.recipient_id_number, '1012345678')
        self.assertTrue(sim.delivered_at)

    def test_the_serial_is_normalised(self):
        """الماسح يُضيف محارف، والمندوب يكتب فواصل - ولو تُركت
        للمقارنة لفشل الإغلاق ولم يفهم أحدٌ لماذا."""
        sim = self._sim('8966 0000-0000 0015')
        self.assertEqual(sim.serial, '8966000000000015')

    def test_a_short_serial_is_refused(self):
        with self.assertRaises(ValidationError):
            self._sim('123')

    def test_custody_drops_after_delivery(self):
        order, sim = self._ready('SIM-COUNT', serial='89660000000016')
        self.assertEqual(self.driver.sim_count, 1)
        order.action_mark_delivered(otp_code=order.sudo().delivery_otp,
                                    sim_serial=sim.serial)
        self.driver.invalidate_recordset()
        self.assertEqual(self.driver.sim_count, 0)

    # ------------------------------------------------------- العهدة
    def test_returning_puts_it_back(self):
        sim = self._sim('89660000000017', driver=self.driver)
        sim.action_return_to_stock()
        self.assertEqual(sim.state, 'returned')
        self.assertFalse(sim.driver_id)

    def test_a_delivered_sim_cannot_be_marked_lost(self):
        order, sim = self._ready('SIM-LOST', serial='89660000000018')
        order.action_mark_delivered(otp_code=order.sudo().delivery_otp,
                                    sim_serial=sim.serial)
        sim.invalidate_recordset()
        with self.assertRaises(UserError):
            sim.action_mark_lost()

    def test_a_lost_sim_stays_with_its_driver(self):
        """السؤال "عند من ضاعت" هو كل الفائدة."""
        sim = self._sim('89660000000019', driver=self.driver)
        sim.action_mark_lost()
        self.assertEqual(sim.state, 'lost')
        self.assertEqual(sim.driver_id, self.driver)

    # ------------------------------------------------------- الصرف
    def _issue(self, text, operator=None, driver=None):
        wizard = self.env['quick.delivery.sim.issue'].create({
            'driver_id': (driver or self.driver).id,
            'operator_id': (operator or self.stc).id,
            'serials': text,
        })
        wizard.action_issue()
        return wizard

    def test_the_wizard_registers_and_issues(self):
        self._issue('89660000000020\n89660000000021\n89660000000022')
        self.driver.invalidate_recordset()
        self.assertEqual(self.driver.sim_count, 3)

    def test_the_wizard_drops_duplicates_in_one_paste(self):
        """ملفٌ فيه سطر مكرر كان يُخرج خطأً خاماً من بوستجرس."""
        self._issue('89660000000023\n89660000000023\n\n89660000000024')
        self.driver.invalidate_recordset()
        self.assertEqual(self.driver.sim_count, 2)

    def test_the_wizard_moves_existing_sims(self):
        self._sim('89660000000025')
        self._issue('89660000000025')
        self.driver.invalidate_recordset()
        self.assertEqual(self.driver.sim_count, 1)

    def test_the_wizard_refuses_another_operators_serial(self):
        self._sim('89660000000026', operator=self.zain)
        with self.assertRaises(UserError):
            self._issue('89660000000026', operator=self.stc)

    def test_the_wizard_refuses_an_empty_paste(self):
        with self.assertRaises(UserError):
            self._issue('   \n  \n')

    def test_a_delivered_sim_is_not_re_issued(self):
        order, sim = self._ready('SIM-REISSUE', serial='89660000000027')
        order.action_mark_delivered(otp_code=order.sudo().delivery_otp,
                                    sim_serial=sim.serial)
        with self.assertRaises(UserError):
            self._issue(sim.serial)
