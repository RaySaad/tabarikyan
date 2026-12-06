# -*- coding: utf-8 -*-
"""الأخذ بمسحة المندوب: مستودعٌ ليس لنا فيه أمين.

المستودعُ بابان لا باب:

- **مستودعُنا**: أمينٌ يمسح على اسم المندوب، فالمسحة إسناد. وهو ما
  كان موجوداً وحده.
- **مستودعُ التاجر**: لا أمينَ لنا هناك. المندوب يأخذ ما وجده، ولا
  أحدَ يعلم أيَّ طرفٍ خرج معه إلا من مسحه هو.

وقبل هذا الباب كان مندوبٌ يقف في مستودع تاجرٍ وفي يده عشرون طرفاً،
فيُجيبه الخادمُ عشرين مرة "هذه الشحنة ليست في عهدتك - أعدها إلى
الفرع". ليست ميزةً ناقصة: رسالةٌ **خاطئة** تجعله يتصل بغرفة العمليات
وهو واقف.

وأثقلُ ما تحرسه هذه الاختبارات أن **البابين يُخرجان أثراً واحداً**:
حمولةً فيها سطور. فلو كُتب الإسناد مباشرةً بلا حمولة، لكانت الطرودُ
التي أخذها بنفسه هي وحدها التي لا جردَ لها آخر اليوم - أي أنّ ما لا
يراه صاحبُ العمل بعينه يصير ما لا يراه النظامُ أيضاً.
"""
import json

from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

from ..models.custody import ScanError
from .test_quick_delivery import QuickDeliveryCommon

SCAN_URL = '/api/v1/driver/scan'


@tagged('post_install', '-at_install')
class TestSelfClaim(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Load = cls.env['quick.delivery.load']
        cls.Store = cls.env['quick.delivery.store']
        cls.merchant = cls.env['res.partner'].create({
            'name': 'تاجر يُخزّن بنفسه', 'is_qcommerce_client': True,
            'api_key': 'CLMKEY-1-0123456789abcdefghij'})
        # مستودعُ التاجر: نأخذ منه ولا نُوزّع فيه.
        cls.theirs = cls.Store.create({
            'name': 'مستودع التاجر - الصناعية', 'code': 'THEIRS',
            'client_id': cls.merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_driver',
            'lat': 24.7100, 'lng': 46.6700})
        # مستودعُنا: نُوزّع فيه براحتنا.
        cls.ours = cls.Store.create({
            'name': 'مستودعنا - المصانع', 'code': 'OURS',
            'client_id': cls.merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_ops',
            'lat': 24.7100, 'lng': 46.6700})
        cls.wh_driver = cls.Driver.create({
            'name': 'مندوب المستودع', 'phone': '0556660011', 'pin': '6611',
            'driver_kind': 'warehouse', 'driver_status': 'online',
            'current_lat': 24.7100, 'current_lng': 46.6700})

    def _parcel(self, ref, store=None):
        return self.Order.create({
            'client_id': self.merchant.id,
            'merchant_order_id': ref,
            'store_code': (store or self.theirs).code,
            'customer_name': 'عميل %s' % ref,
            'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800})

    def _at_store(self):
        """قراءةُ موقعٍ جيّدة عند المستودع."""
        return {'lat': 24.7100, 'lng': 46.6700, 'accuracy': 12.0,
                'fix_age': 5.0}

    # --------------------------------------------- ما يجوز أخذه
    def test_a_free_parcel_at_their_warehouse_is_claimable(self):
        parcel = self._parcel('CLM-OK')
        self.assertTrue(parcel.is_warehouse)
        self.assertEqual(parcel.state, 'searching_driver')
        self.assertEqual(self.Order._qd_claimable(parcel.name), parcel)

    def test_a_parcel_at_our_own_warehouse_is_not_claimable(self):
        """مستودعٌ نُوزّع فيه: لو أُخذ منه بمسحة لانتقض التوزيع من
        حيث لا يُرى - يأخذ أوّلُ الواصلين ما يشاء."""
        parcel = self._parcel('CLM-OURS', store=self.ours)
        self.assertFalse(self.Order._qd_claimable(parcel.name))

    def test_an_instant_branch_parcel_is_not_claimable(self):
        """طرفُ الفرع يُسنَد لأقرب مندوب في ثوانٍ، فأخذُه بمسحة يسبق
        الخوارزمية ويُفرغ الطابور لأوّل واصل."""
        order = self._order(merchant_order_id='CLM-INSTANT')
        self.assertFalse(self.Order._qd_claimable(order.name))

    def test_a_parcel_already_with_another_driver_is_not_claimable(self):
        """ما هو في يد رجلٍ لا يُؤخذ من تحته بمسحة."""
        parcel = self._parcel('CLM-TAKEN')
        parcel.write({'driver_id': self.driver.id,
                      'state': 'driver_assigned'})
        self.assertFalse(self.Order._qd_claimable(parcel.name))

    def test_a_legacy_parcel_without_a_store_is_not_claimable(self):
        """المسار القديم - إحداثياتٌ مع كل حمولة بلا جدول فروع - لا
        يحمل جواباً عن "مَن يُحمِّل"، فلا يُخترع له جواب."""
        parcel = self.Order.create({
            'client_id': self.merchant.id, 'merchant_order_id': 'CLM-LEGACY',
            'store_name': 'مستودع بلا كود',
            'store_lat': 24.7100, 'store_lng': 46.6700,
            'is_warehouse': True,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800})
        self.assertFalse(parcel.store_id)
        self.assertFalse(self.Order._qd_claimable(parcel.name))

    def test_the_merchant_reference_is_claimable_too(self):
        """الملصق الذي على الكرتون يحمل رقم التاجر لا رقمنا."""
        parcel = self._parcel('CLM-REF-9')
        self.assertEqual(self.Order._qd_claimable('clm-ref-9'), parcel)

    def test_an_underscore_in_a_merchant_reference_is_not_a_wildcard(self):
        """'_' في ILIKE محرفُ بدل: 'INV_01' كان يُطابق 'INVX01' -
        فيُسنَد للمندوب طرفٌ لم يمسحه."""
        self._parcel('INVX01')
        self.assertFalse(self.Order._qd_claimable('INV_01'))

    def test_a_percent_sign_matches_nothing_rather_than_everything(self):
        self._parcel('CLM-PCT')
        self.assertFalse(self.Order._qd_claimable('%'))

    # --------------------------------------------- فعلُ الأخذ
    def test_claiming_assigns_picks_up_and_opens_a_load(self):
        """ثلاثةٌ في مسحةٍ واحدة - وهذا كلُّ الباب."""
        parcel = self._parcel('CLM-TAKE')
        line = parcel._qd_claim(self.wh_driver, code=parcel.name,
                                **self._at_store())
        self.assertEqual(parcel.driver_id, self.wh_driver)
        self.assertEqual(parcel.state, 'picked_up')
        self.assertTrue(parcel.custody_at)
        self.assertTrue(line.load_id)
        self.assertTrue(line.load_id.self_claimed)
        self.assertTrue(line.claimed_by_driver)

    def test_the_two_doors_produce_the_same_artifact(self):
        """الجردُ آخر اليوم واحدٌ للبابين: "خرج معه - سُلّم - رجع =
        غير محسوب" تعمل في الحالتين. ولو كُتب driver_id مباشرةً بلا
        حمولة، لكان ما أخذه بنفسه هو وحده ما لا جردَ له."""
        first = self._parcel('CLM-SAME-1')
        second = self._parcel('CLM-SAME-2')
        line = first._qd_claim(self.wh_driver, code=first.name,
                               **self._at_store())
        load = line.load_id
        second._qd_claim(self.wh_driver, code=second.name,
                         **self._at_store())
        load.invalidate_recordset()
        self.assertEqual(load.issued_count, 2)
        self.assertEqual(load.missing_count, 2)
        with self.assertRaises(UserError):
            load.action_close()

    def test_a_second_claim_joins_the_same_load(self):
        """حمولةٌ لكل مسحةٍ تجعل الجرد عشرين حمولةً من سطرٍ واحد."""
        first = self._parcel('CLM-JOIN-1')
        second = self._parcel('CLM-JOIN-2')
        one = first._qd_claim(self.wh_driver, code=first.name,
                              **self._at_store())
        two = second._qd_claim(self.wh_driver, code=second.name,
                               **self._at_store())
        self.assertEqual(one.load_id, two.load_id)

    def test_a_self_claimed_load_opens_already_out(self):
        """لا لحظةَ تسليمٍ في الخدمة الذاتية: كلُّ مسحةٍ هي تسليمُ
        طرفٍ بعينه. ولو طُلب "خرجت مع المندوب" لبقي زرٌّ يُنسى، فتبقى
        الحمولة في "تحميل" أبداً ولا تُقفَل ولا تُجرَد."""
        parcel = self._parcel('CLM-OUT')
        load = parcel._qd_claim(self.wh_driver, code=parcel.name,
                                **self._at_store()).load_id
        self.assertEqual(load.state, 'out')
        with self.assertRaises(UserError):
            load.action_confirm()

    def test_a_self_claimed_load_still_accepts_more_scans(self):
        """وهي "مع المندوب": فلو قُيّد المسح بـ"تحميل" لانقطع الأخذ
        عند الطرف الأول."""
        parcel = self._parcel('CLM-MORE')
        load = parcel._qd_claim(self.wh_driver, code=parcel.name,
                                **self._at_store()).load_id
        self.assertTrue(load._qd_accepts_scan_out())

    def test_an_ops_load_does_not_accept_scans_once_out(self):
        """الضابط المقابل: حمولةُ أمين المستودع تُغلق بالتأكيد."""
        load = self.Load.create({'driver_id': self.wh_driver.id})
        parcel = self._parcel('CLM-OPS', store=self.ours)
        load.action_scan_out(parcel.name)
        load.action_confirm()
        self.assertFalse(load._qd_accepts_scan_out())

    def test_the_load_is_reused_only_while_it_is_open(self):
        """حمولةٌ أُقفلت لا يُدسُّ فيها طرفٌ بعد الإقفال: تُفتح ثانيةٌ
        تُجرَد وحدها."""
        first = self._parcel('CLM-REOPEN-1')
        load = first._qd_claim(self.wh_driver, code=first.name,
                               **self._at_store()).load_id
        first.action_mark_delivered(otp_code=first.sudo().delivery_otp)
        load.invalidate_recordset()
        load.action_close()
        second = self._parcel('CLM-REOPEN-2')
        fresh = second._qd_claim(self.wh_driver, code=second.name,
                                 **self._at_store()).load_id
        self.assertNotEqual(fresh, load)

    def test_finding_the_load_never_creates_one(self):
        """حالةُ المندوب تُقرأ في كل استطلاع: لو أنشأت لفُتحت لكل
        مندوبٍ حمولةٌ فارغة كل صباح، ولصار الجردُ قائمةً من أصفار."""
        before = self.Load.search_count([])
        self.assertFalse(self.Load._qd_find_driver_load(self.wh_driver))
        self.assertEqual(self.Load.search_count([]), before)

    # --------------------------------------------- الحرّاس
    def test_an_instant_driver_cannot_claim(self):
        """لو أخذ عشرين طرفاً سقط من أسطول الإسناد صامتاً، ولا تعرف
        غرفةُ العمليات لمَ جفَّت الخريطة."""
        parcel = self._parcel('CLM-INSTDRV')
        with self.assertRaises(ScanError) as caught:
            parcel._qd_claim(self.driver, code=parcel.name,
                             **self._at_store())
        self.assertEqual(caught.exception.qd_code, 'not_warehouse_driver')

    def test_a_claim_from_far_away_is_refused(self):
        """بلا هذا الحارس يفتح المندوبُ جواله من بيته فيأخذ الأقربَ
        إليه وأعلى التحصيل، ويترك البعيدَ لمن يصل المستودع فعلاً."""
        parcel = self._parcel('CLM-FAR')
        with self.assertRaises(ScanError) as caught:
            parcel._qd_claim(self.wh_driver, code=parcel.name,
                             lat=24.9000, lng=46.9000, accuracy=10.0,
                             fix_age=3.0)
        self.assertEqual(caught.exception.qd_code, 'too_far')
        self.assertFalse(parcel.driver_id)

    def test_a_claim_without_a_usable_fix_is_allowed_but_marked(self):
        """جوفُ المستودع هو بعينه الموضع الذي يموت فيه GPS: سقفٌ
        معدنيّ وجدرانُ خرسانة. فمنعُ الأخذ بلا قراءةٍ جيّدة يُعطّل
        الحالةَ الأولى التي بُني لها الباب."""
        parcel = self._parcel('CLM-NOFIX')
        line = parcel._qd_claim(self.wh_driver, code=parcel.name)
        self.assertTrue(line.claim_unverified)
        self.assertEqual(parcel.state, 'picked_up')
        line.load_id.invalidate_recordset()
        self.assertEqual(line.load_id.unverified_count, 1)

    def test_a_stale_fix_does_not_block_either(self):
        """قراءةٌ قديمة لا يُحتجّ بها في الاتجاهين - لا تُثبت قرباً
        ولا بُعداً. وهي سياسةُ الوحدة نفسها في كل خطوة."""
        parcel = self._parcel('CLM-STALE')
        line = parcel._qd_claim(self.wh_driver, code=parcel.name,
                                lat=24.9000, lng=46.9000, accuracy=10.0,
                                fix_age=3600.0)
        self.assertTrue(line.claim_unverified)

    def test_a_verified_claim_records_the_distance(self):
        parcel = self._parcel('CLM-NEAR')
        line = parcel._qd_claim(self.wh_driver, code=parcel.name,
                                **self._at_store())
        self.assertFalse(line.claim_unverified)
        self.assertLess(line.claim_distance_m, 300)

    def test_the_store_ceiling_stops_a_driver_taking_the_whole_rack(self):
        """الخدمةُ الذاتية بلا سقفٍ تجعل أوّلَ الواصلين يأخذ الرفَّ
        كلّه، ويصل الثاني إلى مستودعٍ فارغ."""
        self.theirs.max_claim = 2
        for index in range(2):
            parcel = self._parcel('CLM-CAP-%s' % index)
            parcel._qd_claim(self.wh_driver, code=parcel.name,
                             **self._at_store())
        third = self._parcel('CLM-CAP-X')
        with self.assertRaises(ScanError) as caught:
            third._qd_claim(self.wh_driver, code=third.name,
                            **self._at_store())
        self.assertEqual(caught.exception.qd_code, 'claim_limit')
        self.assertFalse(third.driver_id)

    def test_zero_means_no_ceiling(self):
        self.assertEqual(self.theirs.max_claim, 0)
        for index in range(4):
            parcel = self._parcel('CLM-FREE-%s' % index)
            parcel._qd_claim(self.wh_driver, code=parcel.name,
                             **self._at_store())
        load = self.Load._qd_find_driver_load(self.wh_driver)
        self.assertEqual(load.issued_count, 4)

    def test_a_returned_parcel_frees_a_slot(self):
        """السقفُ على ما في يده لا على ما مسحه يوماً: أرجعَ طرفاً
        فصار له موضع."""
        self.theirs.max_claim = 1
        parcel = self._parcel('CLM-SLOT')
        line = parcel._qd_claim(self.wh_driver, code=parcel.name,
                                **self._at_store())
        line.sudo().returned_at = '2026-01-01 10:00:00'
        other = self._parcel('CLM-SLOT-2')
        other._qd_claim(self.wh_driver, code=other.name, **self._at_store())
        self.assertEqual(other.driver_id, self.wh_driver)

    # --------------------------------------------- إعداد المستودع
    def test_self_claim_is_refused_on_a_dispatch_branch(self):
        """إعدادٌ لا يفعل شيئاً أسوأ من غيابه: الموظّف يظنّ أنه فتح
        باباً وما فتح."""
        with self.assertRaises(ValidationError):
            self.Store.create({
                'name': 'فرع فوري', 'code': 'BADMODE',
                'client_id': self.merchant.id, 'fulfilment': 'dispatch',
                'load_mode': 'by_driver', 'lat': 24.71, 'lng': 46.67})

    def test_a_negative_ceiling_is_refused(self):
        with self.assertRaises(ValidationError):
            self.theirs.max_claim = -1

    def test_by_ops_is_the_default_so_nothing_changes_for_anyone(self):
        """التدرّج: مستودعٌ قائم لا يُفتح بابُه الذاتي من تلقائه."""
        store = self.Store.create({
            'name': 'مستودع جديد', 'code': 'NEWWH',
            'client_id': self.merchant.id, 'fulfilment': 'warehouse',
            'lat': 24.71, 'lng': 46.67})
        self.assertEqual(store.load_mode, 'by_ops')

    # --------------------------------------------- رقمٌ مكرَّر
    def test_a_duplicate_merchant_reference_is_reported_not_guessed(self):
        """رقمُ التاجر فريدٌ عند حسابه لا في الجدول: حسابان قد يُرسلان
        "1001" كلاهما. وlimit=1 كانت تختار أحدَهما بترتيب السجل -
        فيُحمَّل طرفُ تاجرٍ آخر على المندوب."""
        other = self.env['res.partner'].create({
            'name': 'تاجر ثانٍ', 'is_qcommerce_client': True,
            'api_key': 'DUPKEY-1-0123456789abcdefghij'})
        self._parcel('DUP-1001', store=self.ours)
        self.Order.create({
            'client_id': other.id, 'merchant_order_id': 'DUP-1001',
            'store_name': 'مستودع آخر',
            'store_lat': 24.7100, 'store_lng': 46.6700,
            'is_warehouse': True,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800})
        load = self.Load.create({'driver_id': self.wh_driver.id})
        with self.assertRaises(UserError) as caught:
            load.action_scan_out('DUP-1001')
        self.assertIn('more than one parcel', str(caught.exception))

    def test_the_claim_loads_the_parcel_it_resolved_not_a_namesake(self):
        """الأخذ لا يبحث ثانيةً بالرمز: الطرفُ الذي فُحص هو الطرفُ
        الذي يُحمَّل."""
        other = self.env['res.partner'].create({
            'name': 'تاجر ثالث', 'is_qcommerce_client': True,
            'api_key': 'DUP2KEY-1-0123456789abcdefghij'})
        mine = self._parcel('DUP-2002')
        self.Order.create({
            'client_id': other.id, 'merchant_order_id': 'DUP-2002',
            'store_name': 'مستودع آخر',
            'store_lat': 24.7100, 'store_lng': 46.6700,
            'is_warehouse': True,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800})
        line = mine._qd_claim(self.wh_driver, code='DUP-2002',
                              **self._at_store())
        self.assertEqual(line.order_id, mine)


@tagged('post_install', '-at_install')
class TestSelfClaimHttp(HttpCase):
    """ما يصل الخادم من جوال المندوب وهو واقفٌ في المستودع."""

    PIN = '8814'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['quick.delivery.driver'].sudo().with_context(
            active_test=False).search([]).write({'driver_status': 'offline'})
        cls.merchant = cls.env['res.partner'].create({
            'name': 'تاجر الأخذ', 'is_qcommerce_client': True,
            'api_key': 'HCLMKEY-1-0123456789abcdefghij'})
        cls.store = cls.env['quick.delivery.store'].create({
            'name': 'مستودع التاجر', 'code': 'HTHEIRS',
            'client_id': cls.merchant.id, 'fulfilment': 'warehouse',
            'load_mode': 'by_driver', 'lat': 24.7100, 'lng': 46.6700})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب الأخذ', 'phone': '0558880011', 'pin': cls.PIN,
            'driver_kind': 'warehouse', 'driver_status': 'online',
            'current_lat': 24.7100, 'current_lng': 46.6700})
        cls.env.cr.flush()

    def _token(self):
        response = self.url_open(
            '/api/v1/driver/login',
            data=json.dumps({'phone': '0558880011',
                             'pin': self.PIN}).encode('utf-8'),
            headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['token']

    def _parcel(self, ref):
        order = self.env['quick.delivery.order'].sudo().create({
            'client_id': self.merchant.id, 'merchant_order_id': ref,
            'store_code': 'HTHEIRS',
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800})
        self.env.cr.flush()
        return order

    def _scan(self, code, token, **extra):
        body = {'code': code}
        body.update(extra)
        return self.url_open(
            SCAN_URL, data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % token})

    def test_a_scan_at_their_warehouse_takes_the_parcel(self):
        token = self._token()
        parcel = self._parcel('HCLM-1')
        response = self._scan(parcel.name, token, lat=24.7100, lng=46.6700,
                              accuracy=10.0, fix_age=4.0)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body['kind'], 'claim')
        self.assertTrue(body['took'])
        self.assertTrue(body['load']['name'])
        self.assertTrue(body['load']['self_claimed'])
        parcel.invalidate_recordset()
        self.assertEqual(parcel.driver_id, self.driver)
        self.assertEqual(parcel.state, 'picked_up')
        self.assertEqual(parcel.custody_scan_code, parcel.name)

    def test_the_taken_parcel_comes_back_as_the_focused_order(self):
        """وإلا بقيت الشاشة فارغةً بعد مسحةٍ نجحت، فيمسح ثانيةً."""
        token = self._token()
        parcel = self._parcel('HCLM-FOCUS')
        body = self._scan(parcel.name, token, lat=24.7100, lng=46.6700,
                          accuracy=10.0, fix_age=4.0).json()
        self.assertTrue(body['has_order'])
        self.assertEqual(body['order']['tracking_number'], parcel.name)

    def test_a_far_scan_returns_its_own_code(self):
        """التطبيق يُفرّق بالرمز: "اقترب من المستودع" تهتزّ، و"رمز
        غير معروف" تُعيد التركيز بلا إفزاع."""
        token = self._token()
        parcel = self._parcel('HCLM-FAR')
        response = self._scan(parcel.name, token, lat=24.9000, lng=46.9000,
                              accuracy=10.0, fix_age=3.0)
        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(response.json()['code'], 'too_far')

    def test_the_load_is_in_every_state_response(self):
        """الرجل الذي لا يرى عدَّ ما أخذه يعدُّه بيده على الكرتون."""
        token = self._token()
        parcel = self._parcel('HCLM-STATE')
        self._scan(parcel.name, token, lat=24.7100, lng=46.6700,
                   accuracy=10.0, fix_age=4.0)
        response = self.url_open(
            '/api/v1/driver/state', data=json.dumps({}).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % token})
        self.assertEqual(response.status_code, 200, response.text)
        load = response.json()['load']
        self.assertEqual(load['issued'], 1)
        self.assertEqual(load['open'], 1)

    def test_an_unknown_code_is_still_unknown(self):
        """الضابط المقابل: البابُ الجديد لم يُحوّل كلَّ رفضٍ إلى
        "اقترب من المستودع"."""
        token = self._token()
        response = self._scan('ZZZ-NOTHING', token)
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()['code'], 'unknown_code')
