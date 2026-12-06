# -*- coding: utf-8 -*-
"""الحمولة بالعدد: مستودعٌ لا نحمل عن شحناته شيئاً.

التاجر لا يُرسل إلينا طلباته. المندوب يذهب إلى مستودعه فيأخذ ما
وجده، ونحن لا نعرف عن الطرد شيئاً إلا **رمزَ ملصقه**. فلا عميلَ ولا
عنوانَ ولا تحصيلَ ولا إبلاغَ تاجر ولا مهلةَ تسليم - والسؤالُ الذي
تُجيبه هذه الحمولة واحد: **كم أخذ، وكم سلّم، وكم أرجع.**

وهذا الوضع **لا إثباتَ تسليم فيه**، وأقولها في أول الملف لا في
آخره: لا رمزَ تحقّق ولا صورةَ ولا اسمَ مستلم، لأننا لا نملك عميلاً
نسأله. فكلُّ مآلٍ هنا **إقرارُ المندوب نفسه**، مختوماً بوقته
وموقعه.

وقيمتُه ليست أنه إثبات - بل أنه يُقال عن كل طرفٍ في لحظته ومكانه،
لا عدداً يُسرده آخر اليوم من ذاكرته. فمن أخذ عشرين وأقرّ بسبعة عشر
يُسأل عن ثلاثةٍ **مُحدَّدة برموزها**، لا عن "ثلاثة". والضابطُ
الوحيد الباقي عددُ التاجر نفسه - ولذلك حقلُ "التاجر يقول".
"""
import json

from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

from ..models.custody import ScanError
from .test_quick_delivery import QuickDeliveryCommon

SCAN_URL = '/api/v1/driver/scan'
OPEN_URL = '/api/v1/driver/blind/open'
OUTCOME_URL = '/api/v1/driver/blind/outcome'
WAREHOUSES_URL = '/api/v1/driver/warehouses'


@tagged('post_install', '-at_install')
class TestBlindLoad(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Load = cls.env['quick.delivery.load']
        cls.Line = cls.env['quick.delivery.load.line']
        cls.Store = cls.env['quick.delivery.store']
        cls.merchant = cls.env['res.partner'].create({
            'name': 'تاجر لا يُرسل بياناً', 'is_qcommerce_client': True,
            'api_key': 'BLNKEY-1-0123456789abcdefghij'})
        cls.blind_store = cls.Store.create({
            'name': 'مستودع التاجر - الخرج', 'code': 'BLIND1',
            'client_id': cls.merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_driver_blind',
            'lat': 24.7100, 'lng': 46.6700})
        cls.other_blind = cls.Store.create({
            'name': 'مستودع التاجر - سلطانة', 'code': 'BLIND2',
            'client_id': cls.merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_driver_blind',
            'lat': 24.7150, 'lng': 46.6750})
        cls.linked_store = cls.Store.create({
            'name': 'مستودع شحناته مُسجَّلة', 'code': 'LINKED1',
            'client_id': cls.merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_driver',
            'lat': 24.7100, 'lng': 46.6700})
        cls.wh_driver = cls.Driver.create({
            'name': 'مندوب العدّ', 'phone': '0556660021', 'pin': '6621',
            'driver_kind': 'warehouse', 'driver_status': 'online',
            'current_lat': 24.7100, 'current_lng': 46.6700})
        cls.other_driver = cls.Driver.create({
            'name': 'مندوب عدٍّ ثانٍ', 'phone': '0556660022', 'pin': '6622',
            'driver_kind': 'warehouse', 'driver_status': 'online',
            'current_lat': 24.7100, 'current_lng': 46.6700})

    def _here(self):
        return {'lat': 24.7100, 'lng': 46.6700, 'accuracy': 12.0,
                'fix_age': 5.0}

    def _open(self, driver=None, store=None):
        return self.Load._qd_open_blind_load(
            driver or self.wh_driver, store or self.blind_store,
            **self._here())

    def _take(self, load, code):
        return load.action_take_blind(code, **self._here())

    # ------------------------------------------------- فتح الحمولة
    def test_opening_a_blind_load_records_the_warehouse_and_merchant(self):
        """بالمستودع نعرف أيَّ تاجرٍ يُحاسَب، وبإحداثياته يُمنع
        المسحُ من بعيد."""
        load = self._open()
        self.assertTrue(load.blind)
        self.assertTrue(load.self_claimed)
        self.assertEqual(load.store_id, self.blind_store)
        self.assertEqual(load.client_id, self.merchant)
        self.assertEqual(load.state, 'out')

    def test_a_blind_load_needs_no_confirmation(self):
        """لا لحظةَ تسليمٍ عند كاونتر: كلُّ مسحةٍ هي أخذُ طرفٍ
        بعينه."""
        load = self._open()
        with self.assertRaises(UserError):
            load.action_confirm()

    def test_reopening_the_same_warehouse_returns_the_same_load(self):
        first = self._open()
        second = self._open()
        self.assertEqual(first, second)

    def test_a_second_warehouse_is_refused_while_one_is_open(self):
        """لو فُتحت له اثنتان لصار كلُّ مسحةٍ سؤالاً "في أيّهما؟" وهو
        واقفٌ بكرتونٍ في يده. والجردُ يبقى لكل مستودعٍ وحده لأنه ما
        يُحاسَب به التاجر."""
        self._open()
        with self.assertRaises(ScanError) as caught:
            self._open(store=self.other_blind)
        self.assertEqual(caught.exception.qd_code, 'load_open')

    def test_a_linked_warehouse_is_not_opened_blind(self):
        """مستودعٌ شحناته مُسجَّلة يُؤخذ منه بالإسناد لا بالعدّ -
        وإلا فقدنا العميل والعنوان اللذين نملكهما."""
        with self.assertRaises(ScanError) as caught:
            self._open(store=self.linked_store)
        self.assertEqual(caught.exception.qd_code, 'not_blind_store')

    def test_an_instant_driver_cannot_open_one(self):
        with self.assertRaises(ScanError) as caught:
            self._open(driver=self.driver)
        self.assertEqual(caught.exception.qd_code, 'not_warehouse_driver')

    def test_opening_from_far_away_is_refused(self):
        """بلا هذا الحارس يفتح المندوب حمولةً من بيته ويمسح رموزاً
        لم يرَ كراتينها."""
        with self.assertRaises(ScanError) as caught:
            self.Load._qd_open_blind_load(
                self.wh_driver, self.blind_store, lat=24.9000, lng=46.9000,
                accuracy=10.0, fix_age=3.0)
        self.assertEqual(caught.exception.qd_code, 'too_far')

    def test_opening_without_a_usable_fix_is_allowed(self):
        """جوفُ المستودع هو بعينه الموضع الذي يموت فيه GPS."""
        load = self.Load._qd_open_blind_load(
            self.wh_driver, self.blind_store)
        self.assertTrue(load.id)

    def test_finding_a_blind_load_never_creates_one(self):
        before = self.Load.search_count([])
        self.assertFalse(self.Load._qd_find_blind_load(self.wh_driver))
        self.assertEqual(self.Load.search_count([]), before)

    def test_a_blind_load_is_not_mistaken_for_a_linked_one(self):
        """كلتاهما يفتحها المندوب، ولو خُلطتا لأُضيف طرفٌ مُسجَّل إلى
        حمولةِ عدٍّ أو العكس."""
        self._open()
        self.assertFalse(self.Load._qd_find_driver_load(self.wh_driver))

    # ------------------------------------------------- الأخذ
    def test_taking_a_parcel_records_only_its_code(self):
        load = self._open()
        line = self._take(load, 'CRT-0001')
        self.assertEqual(line.parcel_code, 'CRT-0001')
        self.assertFalse(line.order_id)
        self.assertEqual(line.outcome, 'open')
        self.assertTrue(line.blind)
        self.assertEqual(line.client_id, self.merchant)
        load.invalidate_recordset()
        self.assertEqual(load.issued_count, 1)
        self.assertEqual(load.missing_count, 1)

    def test_the_code_is_stored_uppercase(self):
        load = self._open()
        line = self._take(load, '  crt-0002 ')
        self.assertEqual(line.parcel_code, 'CRT-0002')

    def test_an_empty_code_is_refused(self):
        load = self._open()
        with self.assertRaises(ScanError) as caught:
            self._take(load, '   ')
        self.assertEqual(caught.exception.qd_code, 'empty_code')

    def test_the_same_code_is_not_taken_twice(self):
        """المسحُ السريع يُكرّر بالخطأ، ولولا الرفض لانتفخ "خرج معه"
        وظهر فرقٌ ليس فرقاً."""
        load = self._open()
        self._take(load, 'CRT-DUP')
        with self.assertRaises(ScanError) as caught:
            self._take(load, 'crt-dup')
        self.assertEqual(caught.exception.qd_code, 'already_scanned')

    def test_a_carton_is_not_with_two_men_at_once(self):
        load = self._open()
        self._take(load, 'CRT-SHARED')
        other = self._open(driver=self.other_driver)
        with self.assertRaises(ScanError) as caught:
            self._take(other, 'CRT-SHARED')
        self.assertEqual(caught.exception.qd_code, 'with_another_driver')

    def test_the_same_code_at_a_different_warehouse_is_fine(self):
        """رموزُ تاجرَين قد تتصادم ولا شأن لأحدهما بالآخر - فالنطاق
        على المستودع لا على الجدول كلّه."""
        load = self._open()
        self._take(load, 'CRT-SAME')
        other_merchant = self.env['res.partner'].create({
            'name': 'تاجر آخر', 'is_qcommerce_client': True,
            'api_key': 'BLN2KEY-1-0123456789abcdefghij'})
        far_store = self.Store.create({
            'name': 'مستودع تاجر آخر', 'code': 'BLIND3',
            'client_id': other_merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_driver_blind', 'lat': 24.7100, 'lng': 46.6700})
        other = self.Load._qd_open_blind_load(
            self.other_driver, far_store, **self._here())
        line = other.action_take_blind('CRT-SAME', **self._here())
        self.assertEqual(line.parcel_code, 'CRT-SAME')

    def test_a_released_code_can_be_taken_again(self):
        """طرفٌ أُرجع للمستودع يُعاد أخذه غداً - ولو بقي محجوزاً
        لتعطّل الكرتون نفسه إلى الأبد."""
        load = self._open()
        line = self._take(load, 'CRT-BACK')
        line.action_qd_set_outcome('returned')
        other = self._open(driver=self.other_driver)
        again = other.action_take_blind('CRT-BACK', **self._here())
        self.assertEqual(again.parcel_code, 'CRT-BACK')

    def test_taking_from_far_away_is_refused(self):
        load = self._open()
        with self.assertRaises(ScanError) as caught:
            load.action_take_blind('CRT-FAR', lat=24.9000, lng=46.9000,
                                   accuracy=10.0, fix_age=3.0)
        self.assertEqual(caught.exception.qd_code, 'too_far')

    def test_taking_without_a_fix_is_marked_not_refused(self):
        load = self._open()
        line = load.action_take_blind('CRT-NOFIX')
        self.assertTrue(line.claim_unverified)
        load.invalidate_recordset()
        self.assertEqual(load.unverified_count, 1)

    def test_nothing_is_taken_into_a_closed_load(self):
        load = self._open()
        line = self._take(load, 'CRT-CLOSE')
        line.action_qd_set_outcome('delivered')
        load.invalidate_recordset()
        load.action_close()
        with self.assertRaises(ScanError) as caught:
            self._take(load, 'CRT-AFTER')
        self.assertEqual(caught.exception.qd_code, 'load_closed')

    def test_a_blind_line_without_a_code_is_refused(self):
        """وهو الطريق الذي يُنفخ به العدد: "أخذت عشرين" بلا عشرين
        رمزاً. وكلُّ طردٍ ملصقٌ عليه باركود، فلا حاجةَ إليه."""
        load = self._open()
        with self.assertRaises(ValidationError):
            self.Line.create({'load_id': load.id})

    # ------------------------------------------------- الإقرار
    def test_the_driver_declares_delivered(self):
        load = self._open()
        line = self._take(load, 'CRT-DLV')
        line.action_qd_set_outcome('delivered', lat=24.73, lng=46.69)
        self.assertEqual(line.outcome, 'delivered')
        self.assertEqual(line.result, 'delivered')
        self.assertTrue(line.outcome_at)
        self.assertEqual(line.outcome_lng, 46.69)
        load.invalidate_recordset()
        self.assertEqual(load.delivered_count, 1)
        self.assertEqual(load.missing_count, 0)

    def test_the_driver_declares_returned(self):
        load = self._open()
        line = self._take(load, 'CRT-RET')
        line.action_qd_set_outcome('returned')
        self.assertEqual(line.result, 'returned')
        load.invalidate_recordset()
        self.assertEqual(load.returned_count, 1)
        self.assertEqual(load.missing_count, 0)

    def test_a_changed_declaration_is_allowed_and_marked(self):
        """الضغطُ الخاطئ يحدث ويدُه مشغولة بالكرتون. ومنعُه يجعله
        يتصل بغرفة العمليات فيُغيَّر بلا أثرٍ أصلاً."""
        load = self._open()
        line = self._take(load, 'CRT-FLIP')
        line.action_qd_set_outcome('delivered')
        self.assertFalse(line.outcome_changed)
        line.action_qd_set_outcome('returned')
        self.assertEqual(line.outcome, 'returned')
        self.assertTrue(line.outcome_changed)

    def test_an_unknown_declaration_is_refused(self):
        load = self._open()
        line = self._take(load, 'CRT-BAD')
        with self.assertRaises(ScanError) as caught:
            line.action_qd_set_outcome('lost')
        self.assertEqual(caught.exception.qd_code, 'bad_outcome')

    def test_a_linked_line_is_not_declared_from_the_load(self):
        """شحنةٌ مُسجَّلة تُغلق من شاشة الطلب بإثباتها - لا بزرٍّ
        في الحمولة يتخطّى الرمزَ والصورة."""
        linked = self.Order.create({
            'client_id': self.merchant.id, 'merchant_order_id': 'LNK-1',
            'store_code': 'LINKED1',
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800})
        line = linked._qd_claim(self.wh_driver, code=linked.name,
                                **self._here())
        with self.assertRaises(ScanError) as caught:
            line.action_qd_set_outcome('delivered')
        self.assertEqual(caught.exception.qd_code, 'not_blind_line')

    # ------------------------------------------------- جرد الراجع بالمسح
    def test_a_return_is_scanned_not_tapped(self):
        """وزرٌّ على سطرٍ في قائمةٍ من عشرين رمزاً متشابه
        يُضغط على السطر الخطأ، ويُمكن ضغطُه والكرتون في
        صندوق السيارة. أمّا المسح فيلزمه الكرتون."""
        load = self._open()
        self._take(load, 'CRT-SCANBACK')
        line = load.action_return_blind('CRT-SCANBACK', **self._here())
        self.assertEqual(line.outcome, 'returned')
        self.assertEqual(line.result, 'returned')
        self.assertTrue(line.outcome_at)
        load.invalidate_recordset()
        self.assertEqual(load.returned_count, 1)
        self.assertEqual(load.missing_count, 0)

    def test_the_returned_code_is_matched_case_insensitively(self):
        load = self._open()
        self._take(load, 'CRT-CASE')
        line = load.action_return_blind('  crt-case ', **self._here())
        self.assertEqual(line.outcome, 'returned')

    def test_a_code_not_in_the_load_is_refused(self):
        """الفرق بين "ليس في حمولتك" و"أُقرّ عنه" هو الفرق
        بين كرتونٍ أخذه رجلٌ آخر وكرتونٍ مسحه هو قبل قليل."""
        load = self._open()
        self._take(load, 'CRT-MINE2')
        with self.assertRaises(ScanError) as caught:
            load.action_return_blind('CRT-STRANGER', **self._here())
        self.assertEqual(caught.exception.qd_code, 'not_in_load')

    def test_returning_twice_is_refused(self):
        load = self._open()
        self._take(load, 'CRT-TWICE')
        load.action_return_blind('CRT-TWICE', **self._here())
        with self.assertRaises(ScanError) as caught:
            load.action_return_blind('CRT-TWICE', **self._here())
        self.assertEqual(caught.exception.qd_code, 'already_returned')

    def test_a_return_from_far_away_is_refused(self):
        """"رجع" تعني **رجع فعلاً** لا "أنوي إرجاعه".
        ومن سجّله من الطريق فالطرف ما زال معه - وهو الصادق."""
        load = self._open()
        self._take(load, 'CRT-FARBACK')
        with self.assertRaises(ScanError) as caught:
            load.action_return_blind('CRT-FARBACK', lat=24.9000, lng=46.9000,
                                     accuracy=10.0, fix_age=3.0)
        self.assertEqual(caught.exception.qd_code, 'too_far')
        self.assertEqual(load.line_ids[0].outcome, 'open')

    def test_a_return_without_a_usable_fix_is_allowed(self):
        """جوفُ المستودع هو بعينه الموضع الذي يموت فيه GPS -
        والجرد يجري في داخله."""
        load = self._open()
        self._take(load, 'CRT-NOFIXBACK')
        line = load.action_return_blind('CRT-NOFIXBACK')
        self.assertEqual(line.outcome, 'returned')

    def test_a_delivered_parcel_scanned_back_is_accepted_and_marked(self):
        """قد يكون التسليم مُسجّلاً سهواً والكرتون في يده
        الآن. ورفضُه يترك حمولةً لا تتوازن ولا يملك إصلاحها."""
        load = self._open()
        line = self._take(load, 'CRT-OOPS')
        line.action_qd_set_outcome('delivered')
        load.action_return_blind('CRT-OOPS', **self._here())
        self.assertEqual(line.outcome, 'returned')
        self.assertTrue(line.outcome_changed)

    def test_nothing_is_returned_into_a_closed_load(self):
        load = self._open()
        line = self._take(load, 'CRT-SHUT')
        line.action_qd_set_outcome('delivered')
        load.invalidate_recordset()
        load.action_close()
        with self.assertRaises(ScanError) as caught:
            load.action_return_blind('CRT-SHUT', **self._here())
        self.assertEqual(caught.exception.qd_code, 'load_closed')

    # ------------------------------------------------- الجرد
    def test_a_blind_load_that_does_not_balance_cannot_close(self):
        """وهذا هو الغرض كلّه: من أخذ ثلاثة وأقرّ باثنين يُسأل عن
        الثالث برمزه، وهو واقفٌ آخر اليوم - لا بعد أسبوعٍ حين يتصل
        التاجر."""
        load = self._open()
        for code in ('CRT-A', 'CRT-B', 'CRT-C'):
            self._take(load, code)
        load.line_ids[0].action_qd_set_outcome('delivered')
        load.action_return_blind('CRT-B', **self._here())
        load.invalidate_recordset()
        self.assertEqual(load.missing_count, 1)
        with self.assertRaises(UserError) as caught:
            load.action_close()
        self.assertIn('unaccounted for', str(caught.exception))

    def test_a_balanced_blind_load_closes(self):
        load = self._open()
        line = self._take(load, 'CRT-OK')
        line.action_qd_set_outcome('delivered')
        load.invalidate_recordset()
        load.action_close()
        self.assertEqual(load.state, 'done')
        self.assertTrue(load.closed_at)

    # ------------------------------------------------- قول التاجر
    def test_the_merchant_count_shows_the_gap(self):
        """الضابطُ الوحيد الباقي: بلا هذا الحقل تكون كلُّ الأرقام من
        فمٍ واحد - إقرارُ المندوب - والمراقبةُ حينها شكلٌ لا مضمون."""
        load = self._open()
        self._take(load, 'CRT-G1')
        self._take(load, 'CRT-G2')
        load.merchant_declared_count = 3
        load.invalidate_recordset()
        self.assertEqual(load.declared_gap, 1)

    def test_an_unasked_merchant_count_is_not_a_gap(self):
        """صفرٌ يعني "لم يُسأل" لا "قال صفراً": ولو حُسب الفرق لظهرت
        كلُّ حمولةٍ لم يُسأل عنها كأنّ فيها نقصاً."""
        load = self._open()
        self._take(load, 'CRT-NOASK')
        load.invalidate_recordset()
        self.assertEqual(load.merchant_declared_count, 0)
        self.assertEqual(load.declared_gap, 0)

    def test_a_matching_merchant_count_leaves_no_gap(self):
        load = self._open()
        self._take(load, 'CRT-M1')
        load.merchant_declared_count = 1
        load.invalidate_recordset()
        self.assertEqual(load.declared_gap, 0)

    # ------------------------------------------------- إعداد المستودع
    def test_blind_mode_is_refused_on_a_dispatch_branch(self):
        with self.assertRaises(ValidationError):
            self.Store.create({
                'name': 'فرع فوري', 'code': 'BADBLIND',
                'client_id': self.merchant.id, 'fulfilment': 'dispatch',
                'load_mode': 'by_driver_blind', 'lat': 24.71, 'lng': 46.67})


@tagged('post_install', '-at_install')
class TestBlindLoadHttp(HttpCase):
    """ما يصل الخادم من جوال المندوب في مستودعٍ لا نعرف شحناته."""

    PIN = '9925'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['quick.delivery.driver'].sudo().with_context(
            active_test=False).search([]).write({'driver_status': 'offline'})
        cls.merchant = cls.env['res.partner'].create({
            'name': 'تاجر العدّ', 'is_qcommerce_client': True,
            'api_key': 'HBLNKEY-1-0123456789abcdefghij'})
        cls.store = cls.env['quick.delivery.store'].create({
            'name': 'مستودع العدّ', 'code': 'HBLIND',
            'client_id': cls.merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_driver_blind', 'lat': 24.7100, 'lng': 46.6700})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب عدٍّ', 'phone': '0558880021', 'pin': cls.PIN,
            'driver_kind': 'warehouse', 'driver_status': 'online',
            'current_lat': 24.7100, 'current_lng': 46.6700})
        cls.env.cr.flush()

    def _token(self):
        response = self.url_open(
            '/api/v1/driver/login',
            data=json.dumps({'phone': '0558880021',
                             'pin': self.PIN}).encode('utf-8'),
            headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['token']

    def _post(self, url, token, **body):
        return self.url_open(
            url, data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % token})

    def _opened(self, token):
        response = self._post(OPEN_URL, token, store_id=self.store.id,
                              lat=24.7100, lng=46.6700, accuracy=10.0,
                              fix_age=4.0)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_the_warehouse_list_comes_back_nearest_first(self):
        """"مستودع العثيم" قد يكون اسمَ ثلاثةٍ في ثلاث مدن، واختيارُ
        الخطأ يُعلّق حمولةً على تاجرٍ لم يُسلّم شيئاً."""
        token = self._token()
        far = self.env['quick.delivery.store'].sudo().create({
            'name': 'مستودع بعيد', 'code': 'HBLIND-FAR',
            'client_id': self.merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_driver_blind', 'lat': 21.5000, 'lng': 39.2000})
        self.env.cr.flush()
        body = self._post(WAREHOUSES_URL, token, lat=24.7100,
                          lng=46.6700).json()
        rows = body['warehouses']
        ids = [row['id'] for row in rows]
        self.assertIn(self.store.id, ids)
        self.assertLess(ids.index(self.store.id), ids.index(far.id))
        self.assertIsNotNone(rows[0]['distance_m'])

    def test_opening_then_scanning_takes_the_parcel(self):
        token = self._token()
        self._opened(token)
        response = self._post(SCAN_URL, token, code='HCRT-1', lat=24.7100,
                              lng=46.6700, accuracy=10.0, fix_age=4.0)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body['kind'], 'blind')
        self.assertEqual(body['code'], 'HCRT-1')
        self.assertEqual(body['blind_load']['issued'], 1)
        self.assertEqual(len(body['blind_lines']), 1)

    def test_a_return_is_scanned_with_an_explicit_mode(self):
        """الوضع صريحٌ من التطبيق عمداً - ولو استُنتج من "أهذا
        الرمز في الحمولة؟" لصارت المسحةُ المكرّرة أثناء
        التحميل إرجاعاً صامتاً: يُقرّ بإرجاع كرتونٍ في يده
        ولا يعلم."""
        token = self._token()
        self._opened(token)
        self._post(SCAN_URL, token, code='HCRT-BACK', lat=24.7100,
                   lng=46.6700, accuracy=10.0, fix_age=4.0)
        response = self._post(SCAN_URL, token, code='HCRT-BACK',
                              mode='return', lat=24.7100, lng=46.6700,
                              accuracy=10.0, fix_age=4.0)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body['kind'], 'blind_return')
        self.assertEqual(body['blind_load']['returned'], 1)
        self.assertEqual(body['blind_load']['open'], 0)
        self.assertEqual(body['blind_lines'], [])

    def test_a_duplicate_scan_while_loading_is_not_a_silent_return(self):
        """وهذا سببُ الوضع الصريح كلّه: اليد ترتجف والمسح
        سريع، فيُقرأ الملصق مرتين."""
        token = self._token()
        self._opened(token)
        self._post(SCAN_URL, token, code='HCRT-DUP', lat=24.7100,
                   lng=46.6700, accuracy=10.0, fix_age=4.0)
        response = self._post(SCAN_URL, token, code='HCRT-DUP', lat=24.7100,
                              lng=46.6700, accuracy=10.0, fix_age=4.0)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()['code'], 'already_scanned')

    def test_a_tapped_return_is_refused_with_its_reason(self):
        """بابٌ ثانٍ بلا حارس المسافة يُفرّغ الحارسَ الأول من
        معناه."""
        token = self._token()
        self._opened(token)
        body = self._post(SCAN_URL, token, code='HCRT-TAP', lat=24.7100,
                          lng=46.6700, accuracy=10.0, fix_age=4.0).json()
        line_id = body['blind_lines'][0]['id']
        response = self._post(OUTCOME_URL, token, line_id=line_id,
                              outcome='returned')
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()['code'], 'return_needs_scan')

    def test_delivery_is_still_a_tap(self):
        """فعلٌ عند بابٍ واحد والكرتون يخرج من يده الآن -
        والعميل واقفٌ ينتظر."""
        token = self._token()
        self._opened(token)
        body = self._post(SCAN_URL, token, code='HCRT-DOOR', lat=24.7100,
                          lng=46.6700, accuracy=10.0, fix_age=4.0).json()
        line_id = body['blind_lines'][0]['id']
        response = self._post(OUTCOME_URL, token, line_id=line_id,
                              outcome='delivered')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['blind_load']['delivered'], 1)

    def test_a_return_scan_of_a_stranger_code_is_refused(self):
        token = self._token()
        self._opened(token)
        response = self._post(SCAN_URL, token, code='HCRT-NOTMINE',
                              mode='return', lat=24.7100, lng=46.6700,
                              accuracy=10.0, fix_age=4.0)
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()['code'], 'not_in_load')

    def test_an_unknown_code_is_taken_not_refused_in_blind_mode(self):
        """لا "رمز غير معروف" في مستودعٍ لا نحمل عن شحناته شيئاً:
        الرموزُ هناك لم نرَها قبل أن تُمسح."""
        token = self._token()
        self._opened(token)
        response = self._post(SCAN_URL, token, code='NEVER-SEEN-BEFORE',
                              lat=24.7100, lng=46.6700, accuracy=10.0,
                              fix_age=4.0)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['kind'], 'blind')

    def test_a_held_shipment_still_answers_first(self):
        """ما في عهدته أسبقُ من حمولة العدّ: فلو مسح طرفاً مُسجَّلاً
        بيده لأُجيب عنه، لا أُضيف رمزُه إلى العدّ فيُحسب مرتين."""
        token = self._token()
        self._opened(token)
        order = self.env['quick.delivery.order'].sudo().create({
            'client_id': self.merchant.id, 'merchant_order_id': 'HELD-1',
            'store_name': 'فرع', 'store_lat': 24.7100, 'store_lng': 46.6700,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800})
        order.write({'driver_id': self.driver.id,
                     'state': 'driver_assigned'})
        self.env.cr.flush()
        body = self._post(SCAN_URL, token, code=order.name).json()
        self.assertEqual(body['kind'], 'order')

    def test_the_driver_declares_from_his_phone(self):
        token = self._token()
        self._opened(token)
        body = self._post(SCAN_URL, token, code='HCRT-DLV', lat=24.7100,
                          lng=46.6700, accuracy=10.0, fix_age=4.0).json()
        line_id = body['blind_lines'][0]['id']
        response = self._post(OUTCOME_URL, token, line_id=line_id,
                              outcome='delivered', lat=24.73, lng=46.69)
        self.assertEqual(response.status_code, 200, response.text)
        done = response.json()
        self.assertEqual(done['blind_load']['delivered'], 1)
        self.assertEqual(done['blind_lines'], [])
        self.assertEqual(len(done['blind_done']), 1)

    def test_another_drivers_line_is_refused(self):
        token = self._token()
        self._opened(token)
        body = self._post(SCAN_URL, token, code='HCRT-MINE', lat=24.7100,
                          lng=46.6700, accuracy=10.0, fix_age=4.0).json()
        line_id = body['blind_lines'][0]['id']
        intruder = self.env['quick.delivery.driver'].sudo().create({
            'name': 'مندوب دخيل', 'phone': '0558880099', 'pin': '9099',
            'driver_kind': 'warehouse', 'driver_status': 'online'})
        self.env.cr.flush()
        other = self.url_open(
            '/api/v1/driver/login',
            data=json.dumps({'phone': '0558880099',
                             'pin': '9099'}).encode('utf-8'),
            headers={'Content-Type': 'application/json'}).json()['token']
        response = self._post(OUTCOME_URL, other, line_id=line_id,
                              outcome='delivered')
        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(response.json()['code'], 'not_your_line')
        self.assertTrue(intruder.id)

    def test_opening_without_a_store_is_refused(self):
        token = self._token()
        response = self._post(OPEN_URL, token)
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()['code'], 'store_required')

    def test_opening_an_unknown_store_is_refused(self):
        token = self._token()
        response = self._post(OPEN_URL, token, store_id=99999999)
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()['code'], 'unknown_store')
