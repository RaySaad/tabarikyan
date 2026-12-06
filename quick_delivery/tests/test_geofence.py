# -*- coding: utf-8 -*-
"""حارس المسافة: لا يُغلق المندوب خطوةً وهو بعيد.

"وصلت إلى الفرع" و"تم التسليم" كانا يُقبلان من أي مكان - نداء تغيير
الحالة لم يكن يحمل موقعاً أصلاً. فيُغلق الطلب من البيت ولا أثر لذلك
في النظام.

والمنع ليس مطلقاً عمداً: مندوبٌ تعطّل موقعه يقف عند الباب والعميل
أمامه. فيُمنع عند البُعد **المؤكَّد** وحده، ويُسمح بما سواه مع تسجيله.
"""
import json

from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.quick_delivery.models import delivery_order as do
from .test_quick_delivery import QuickDeliveryCommon
from .test_api_http import TestDriverApi


# فرع الاختبار على 24.71 / 46.67 والعميل على 24.72 / 46.68 - بينهما
# نحو 1.4 كم. ونقاطٌ محسوبة على مسافات معلومة منهما:
STORE = (24.7100, 46.6700)
NEAR_STORE = (24.7101, 46.6701)       # ~14 متر
FAR = (24.8000, 46.7500)              # ~12 كم


@tagged('post_install', '-at_install')
class TestGeofence(QuickDeliveryCommon):

    def _assigned(self, ref='GEO-1'):
        order = self._order(merchant_order_id=ref)
        self.assertEqual(order.state, 'driver_assigned')
        order._qd_accept(self.driver)
        return order

    # ------------------------------------------------------- المنع
    def test_arriving_from_far_away_is_refused(self):
        order = self._assigned('GEO-FAR')
        with self.assertRaises(UserError):
            order._qd_check_location('arrived_at_store',
                                     lat=FAR[0], lng=FAR[1], accuracy=10)

    def test_the_refusal_names_the_distance(self):
        """رسالة "غير مسموح" وحدها تجعله يعيد الضغط عشراً."""
        order = self._assigned('GEO-MSG')
        with self.assertRaises(UserError) as caught:
            order._qd_check_location('arrived_at_store',
                                     lat=FAR[0], lng=FAR[1], accuracy=10)
        message = str(caught.exception)
        self.assertIn('km', message)
        self.assertIn('the branch', message)
        self.assertIn('Delivery failed', message,
                      'لم يُعطَ مخرجاً حين يكون الموقع على الخريطة خاطئاً')

    def test_arriving_from_the_store_passes(self):
        order = self._assigned('GEO-NEAR')
        distance = order._qd_check_location(
            'arrived_at_store', lat=NEAR_STORE[0], lng=NEAR_STORE[1],
            accuracy=10)
        self.assertIsNotNone(distance)
        self.assertLess(distance, 60)

    def test_delivering_far_from_the_customer_is_refused(self):
        order = self._assigned('GEO-DEL')
        with self.assertRaises(UserError) as caught:
            order._qd_check_location('delivered', lat=FAR[0], lng=FAR[1],
                                     accuracy=10)
        self.assertIn("the customer's location", str(caught.exception))

    def test_delivering_at_the_customer_passes(self):
        order = self._assigned('GEO-DEL-OK')
        distance = order._qd_check_location(
            'delivered', lat=order.customer_lat, lng=order.customer_lng,
            accuracy=10)
        self.assertEqual(distance, 0)

    # ------------------------------------------- ما لا يُحتجّ به
    def test_no_position_is_allowed_but_marked(self):
        """المندوب الذي تعطّل موقعه يقف عند الباب - منعُه يجعله يتصل
        بغرفة العمليات في كل طلب."""
        order = self._assigned('GEO-NOPOS')
        self.assertIsNone(order._qd_check_location('arrived_at_store'))
        order.invalidate_recordset()
        self.assertFalse(order.location_trusted)

    def test_a_poor_fix_is_allowed_but_marked(self):
        """"±٥٠٠ متر" لا تُثبت قرباً ولا بُعداً."""
        order = self._assigned('GEO-POOR')
        self.assertIsNone(order._qd_check_location(
            'arrived_at_store', lat=FAR[0], lng=FAR[1], accuracy=900))
        order.invalidate_recordset()
        self.assertFalse(order.location_trusted)

    def test_a_stale_fix_is_allowed_but_marked(self):
        """قراءة عمرها ساعة قد تكون من آخر شارع مرّ به."""
        order = self._assigned('GEO-STALE')
        self.assertIsNone(order._qd_check_location(
            'arrived_at_store', lat=FAR[0], lng=FAR[1], accuracy=10,
            fix_age=3600))
        order.invalidate_recordset()
        self.assertFalse(order.location_trusted)

    def test_a_good_fix_keeps_the_order_trusted(self):
        order = self._assigned('GEO-TRUST')
        order._qd_check_location('arrived_at_store', lat=NEAR_STORE[0],
                                 lng=NEAR_STORE[1], accuracy=10)
        self.assertTrue(order.location_trusted)

    def test_accuracy_widens_the_allowance(self):
        """من يقف عند الباب وجهازه يقول "±١٨٠ متر" ليس بعيداً."""
        order = self._assigned('GEO-ACC')
        # نقطة على ~380 متر: خارج الـ300 وحدها، داخلها مع دقة 180.
        lat = order.store_lat + 0.0034
        order._qd_check_location('arrived_at_store', lat=lat,
                                 lng=order.store_lng, accuracy=180)
        with self.assertRaises(UserError):
            order._qd_check_location('arrived_at_store', lat=lat,
                                     lng=order.store_lng, accuracy=5)

    # ------------------------------------------- ما لا يُقيَّد
    def test_reporting_a_problem_is_never_blocked(self):
        """قد يكتشف أن العنوان خاطئ وهو على بُعد كيلومترين."""
        order = self._assigned('GEO-FAIL')
        self.assertIsNone(order._qd_check_location(
            'failed', lat=FAR[0], lng=FAR[1], accuracy=10))
        self.assertTrue(order.location_trusted,
                        'الإبلاغ عن مشكلة لا يُفقد الطلب ثقة موقعه')

    # ------------------------------------------- التسجيل
    def test_the_distance_is_recorded_even_when_allowed(self):
        """"سُلّم من بُعد ٣٫٢ كم" رقمٌ يُفرز، لا شكوى."""
        order = self._assigned('GEO-REC')
        distance = order._qd_check_location(
            'arrived_at_store', lat=NEAR_STORE[0], lng=NEAR_STORE[1],
            accuracy=10)
        order._qd_record_distance('arrived_at_store', distance)
        order.invalidate_recordset()
        self.assertEqual(order.store_arrival_distance, distance)

    def test_the_limits_are_configurable(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'quick_delivery.geofence_store_m', '50')
        self.assertEqual(self.Order._geofence_param('store_m', 300), 50)

    def test_a_broken_limit_falls_back(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'quick_delivery.geofence_store_m', 'قريب')
        self.assertEqual(
            self.Order._geofence_param('store_m',
                                       do.DEFAULT_GEOFENCE_STORE_M),
            do.DEFAULT_GEOFENCE_STORE_M)

    def test_an_order_can_never_lack_coordinates(self):
        """الفرع الدفاعي في _qd_distance_to لا يُختبر بتفريغ الإحداثيات:
        قيدٌ قائم يمنع ذلك أصلاً - وهو الحارس الحقيقي. فيُختبر القيد."""
        from odoo.exceptions import ValidationError
        order = self._assigned('GEO-NODEST')
        with self.assertRaises(ValidationError):
            order.sudo().write({'customer_lat': 0.0, 'customer_lng': 0.0})

    def test_a_missing_destination_yields_no_distance(self):
        """الفرع الدفاعي نفسه، بسجلٍّ غير محفوظ - لا بكسر قيد."""
        draft = self.Order.new({
            'client_id': self.client.id, 'merchant_order_id': 'GEO-NEW',
            'store_name': 'فرع', 'store_lat': 0.0, 'store_lng': 0.0,
        })
        self.assertIsNone(draft._qd_distance_to('store', 24.71, 46.67))


@tagged('post_install', '-at_install')
class TestGeofenceHttp(TestDriverApi):
    """ما يصل الخادم من الجوال فعلاً - لا ما يقوله النموذج."""

    def _order_at_store(self, ref):
        order = self._make_order(ref, self.driver)
        order.sudo().write({'accepted_at': order.create_date})
        return order

    def test_a_far_away_arrival_is_rejected_over_http(self):
        token = self._token()
        order = self._order_at_store('HTTP-GEO-1')
        response = self._post(
            '/api/v1/driver/order/%d/status' % order.id,
            {'state': 'arrived_at_store', 'lat': 24.80, 'lng': 46.75,
             'accuracy': 10}, token)
        self.assertEqual(response.status_code, 400, response.text)
        self.assertIn('away from', response.json().get('error', ''))
        order.invalidate_recordset()
        self.assertEqual(order.state, 'driver_assigned',
                         'الحالة تغيّرت رغم رفض المسافة')

    def test_an_arrival_at_the_store_passes_over_http(self):
        token = self._token()
        order = self._order_at_store('HTTP-GEO-2')
        response = self._post(
            '/api/v1/driver/order/%d/status' % order.id,
            {'state': 'arrived_at_store', 'lat': 24.7101, 'lng': 46.6701,
             'accuracy': 8}, token)
        self.assertEqual(response.status_code, 200, response.text)
        order.invalidate_recordset()
        self.assertEqual(order.state, 'arrived_at_store')
        self.assertLess(order.store_arrival_distance, 60)

    def test_a_request_without_position_still_works(self):
        """التطبيق القديم على جوالٍ لم يُحدَّث بعد لا يتعطّل."""
        token = self._token()
        order = self._order_at_store('HTTP-GEO-3')
        response = self._post(
            '/api/v1/driver/order/%d/status' % order.id,
            {'state': 'arrived_at_store'}, token)
        self.assertEqual(response.status_code, 200, response.text)
        order.invalidate_recordset()
        self.assertFalse(order.location_trusted)

    def test_a_junk_position_does_not_crash(self):
        """عميل مزوَّر يُرسل نصاً مكان الرقم - لا 500."""
        token = self._token()
        order = self._order_at_store('HTTP-GEO-4')
        response = self._post(
            '/api/v1/driver/order/%d/status' % order.id,
            {'state': 'arrived_at_store', 'lat': 'هنا', 'lng': None,
             'accuracy': 'جيدة'}, token)
        self.assertEqual(response.status_code, 200, response.text)
