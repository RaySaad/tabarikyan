# -*- coding: utf-8 -*-
"""العنوان الوطني: ما يصل به المندوب إلى الباب.

الإحداثيتان تكفيان الخوارزمية ولا تكفيان الرجل. وأكثرُ ما يُهدر من
وقت التوصيل في الرياض وجدة ليس الطريق إلى الحي بل الدوران فيه، فكان
المندوب يصل إلى نقطةٍ في شارعٍ له عشرون مدخلاً ويبقى يتصل.

وهذه الاختبارات تحرس ثلاثة أشياء:

١. **اللِّين على الباب**: رمزٌ مُشوَّه لا يُسقط شحنةً لها عميلٌ
   ينتظر. يُطرح ويُسجَّل، وتمضي الشحنة ببقية عنوانها.
٢. **الصرامة في الداخل**: ما يُكتب بيدٍ في غرفة العمليات يُرفض
   وقتَه - عينٌ ترى وتُصحّح الآن خيرٌ من مندوبٍ يُرسَل غداً إلى
   مبنى غيره.
٣. **الوصول إلى الجوال**: الحقل الذي لا يصل تطبيق المندوب حقلٌ لم
   يُضف. فالحمولة تُفحص كما يراها التطبيق لا كما تُخزَّن.
"""
import json

from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, tagged

from odoo.addons.quick_delivery.models.address import (
    normalise_short_address)
from .test_quick_delivery import QuickDeliveryCommon

API_URL = '/api/v1/qcommerce/orders'


@tagged('post_install', '-at_install')
class TestShortAddressNormalisation(QuickDeliveryCommon):

    def test_a_clean_code_passes_through(self):
        self.assertEqual(normalise_short_address('RRRD2929'), 'RRRD2929')

    def test_lower_case_is_raised(self):
        self.assertEqual(normalise_short_address('rrrd2929'), 'RRRD2929')

    def test_spaces_and_dashes_are_stripped(self):
        """أنظمة التجّار تكتبه "RRRD 2929" و"RRRD-2929" كما تشاء."""
        self.assertEqual(normalise_short_address(' RRRD 2929 '), 'RRRD2929')
        self.assertEqual(normalise_short_address('RRRD-2929'), 'RRRD2929')

    def test_a_malformed_code_becomes_empty(self):
        for bad in ('RRRD292', 'RRRD29290', '2929RRRD', 'RRR2929',
                    'طويق2929', '', None, 12345678):
            self.assertEqual(normalise_short_address(bad), '',
                             'قُبل رمز مُشوَّه: %r' % bad)


@tagged('post_install', '-at_install')
class TestOrderAddress(QuickDeliveryCommon):

    def test_a_hand_written_malformed_code_is_refused(self):
        """الصرامة في الداخل: من يكتب بيده يُصحَّح وقتَه."""
        with self.assertRaises(ValidationError):
            self._order(customer_short_address='RRRD29')

    def test_a_hand_written_valid_code_is_accepted(self):
        order = self._order(customer_short_address='RRRD2929')
        self.assertEqual(order.customer_short_address, 'RRRD2929')

    def test_an_empty_code_is_not_refused(self):
        """حقلٌ اختياري: أكثر الشحنات تأتي بلا رمز."""
        order = self._order()
        self.assertFalse(order.customer_short_address)

    def test_the_full_address_line_is_built_in_official_order(self):
        """المبنى، الشارع، الحي، المدينة، البريدي-الإضافي (الرمز)."""
        order = self._order(
            customer_building_no='2929', customer_street='طريق الملك فهد',
            customer_district='حي العليا', customer_city='الرياض',
            customer_postal_code='12211', customer_extra_no='6633',
            customer_short_address='RRRD2929')
        self.assertEqual(
            order.customer_full_address,
            '2929 طريق الملك فهد، حي العليا، الرياض، 12211-6633 (RRRD2929)')

    def test_a_partial_address_skips_the_missing_parts(self):
        """لا فواصل فارغة: العنوان الناقص يُقرأ ولا يُربك."""
        order = self._order(customer_district='حي النخيل',
                            customer_city='الرياض')
        self.assertEqual(order.customer_full_address, 'حي النخيل، الرياض')

    def test_the_code_alone_is_the_whole_line(self):
        order = self._order(customer_short_address='RRRD2929')
        self.assertEqual(order.customer_full_address, 'RRRD2929')

    def test_the_line_follows_a_later_correction(self):
        """مخزَّنٌ محسوب لا مكتوب: تصحيحُ الحي يُصحّح السطر."""
        order = self._order(customer_district='حي خطأ')
        order.customer_district = 'حي الصحيح'
        self.assertIn('حي الصحيح', order.customer_full_address)


@tagged('post_install', '-at_install')
class TestAddressIntake(QuickDeliveryCommon):
    """اللِّين على الباب - وهو موضع القرار الذي يُخشى فيه الخطأ."""

    def _vals(self, data):
        return self.Order._qd_address_vals(data)

    def test_snake_case_keys_are_read(self):
        vals = self._vals({'short_address': 'RRRD2929',
                           'building_no': '2929', 'postal_code': '12211',
                           'extra_no': '6633', 'district': 'العليا',
                           'street': 'الملك فهد'})
        self.assertEqual(vals['customer_short_address'], 'RRRD2929')
        self.assertEqual(vals['customer_building_no'], '2929')
        self.assertEqual(vals['customer_postal_code'], '12211')
        self.assertEqual(vals['customer_extra_no'], '6633')
        self.assertEqual(vals['customer_district'], 'العليا')
        self.assertEqual(vals['customer_street'], 'الملك فهد')

    def test_camel_case_keys_are_read(self):
        """الوسطاء يكتبونها camelCase في وثائقهم - ورفضُ شحنةٍ على
        حرفٍ كبير ليس حراسة."""
        vals = self._vals({'shortAddress': 'rrrd2929',
                           'buildingNumber': '2929',
                           'postalCode': '12211',
                           'additionalNumber': '6633',
                           'districtName': 'العليا'})
        self.assertEqual(vals['customer_short_address'], 'RRRD2929')
        self.assertEqual(vals['customer_building_no'], '2929')
        self.assertEqual(vals['customer_extra_no'], '6633')

    def test_the_othaim_key_spelling_is_read(self):
        """العثيم تكتبها buildingNo - لا buildingNumber."""
        vals = self._vals({'buildingNo': '2929', 'district': 'الملقا',
                           'street': 'الثمامة'})
        self.assertEqual(vals['customer_building_no'], '2929')

    def test_a_malformed_code_is_dropped_not_raised(self):
        """الحكم المقصود: شحنةٌ لها عميلٌ ينتظر أغلى من حقل راحة."""
        vals = self._vals({'short_address': 'ليس رمزاً',
                           'district': 'العليا'})
        self.assertNotIn('customer_short_address', vals)
        self.assertEqual(vals['customer_district'], 'العليا')

    def test_a_dropped_code_does_not_stop_the_order(self):
        order = self._order(**self._vals({'short_address': 'XX',
                                          'district': 'العليا'}))
        self.assertTrue(order.id)
        self.assertFalse(order.customer_short_address)
        self.assertEqual(order.customer_district, 'العليا')

    def test_junk_input_is_tolerated(self):
        for junk in (None, '', [], 'نص', 7):
            self.assertEqual(self._vals(junk), {})

    def test_an_over_long_value_is_cut_not_refused(self):
        vals = self._vals({'district': 'ح' * 400})
        self.assertEqual(len(vals['customer_district']), 64)

    def test_the_othaim_mapper_carries_the_address(self):
        """الربط القائم: العثيم تُرسل الحي والشارع والمبنى فعلاً."""
        instruction = self.env['quick.delivery.inbox']._qd_map_othaim(
            self.client, {
                'eventType': 'ORDER.CREATED',
                'payload': {
                    'orderNumber': 'OTH-ADDR-1',
                    'branch': {'code': 'B1', 'nameAr': 'فرع',
                               'geo': {'latitude': 24.71, 'longitude': 46.67}},
                    'customer': {
                        'fullName': 'عميل', 'mobileNumber': '0550000000',
                        'address': {
                            'geo': {'latitude': 24.72, 'longitude': 46.68},
                            'district': 'الملقا', 'street': 'الثمامة',
                            'buildingNo': '2929',
                            'shortAddress': 'RRRD2929'},
                    },
                    'payment': {'paymentType': 'CASH_ON_DELIVERY',
                                'amountDue': {'value': 50.0}},
                    'fulfillment': {'promisedMinutes': 60},
                },
            })
        vals = instruction['vals']
        self.assertEqual(vals['customer_short_address'], 'RRRD2929')
        self.assertEqual(vals['customer_district'], 'الملقا')
        self.assertEqual(vals['customer_building_no'], '2929')

    def test_the_native_intake_mapper_carries_the_address(self):
        vals = self.env['quick.delivery.inbox']._qd_native_vals(
            self.client, {
                'order_id': 'IN-ADDR-1',
                'store': {'store_name': 'فرع', 'lat': 24.71, 'lng': 46.67},
                'customer': {'name': 'عميل', 'phone': '0550000000',
                             'lat': 24.72, 'lng': 46.68,
                             'short_address': 'RRRD2929',
                             'district': 'العليا'},
            })
        self.assertEqual(vals['customer_short_address'], 'RRRD2929')
        self.assertEqual(vals['customer_district'], 'العليا')

    def test_a_nested_address_block_is_read_too(self):
        """الشريك يضعها تحت customer.address أو بجانبها - كلتاهما."""
        vals = self.env['quick.delivery.inbox']._qd_native_vals(
            self.client, {
                'order_id': 'IN-ADDR-2',
                'store': {'store_name': 'فرع', 'lat': 24.71, 'lng': 46.67},
                'customer': {'name': 'عميل', 'phone': '0550000000',
                             'lat': 24.72, 'lng': 46.68,
                             'address': {'shortAddress': 'RRRD2929'}},
            })
        self.assertEqual(vals['customer_short_address'], 'RRRD2929')


@tagged('post_install', '-at_install')
class TestAddressReachesTheDriverApp(HttpCase):
    """الحقل الذي لا يصل الجوال حقلٌ لم يُضف."""

    KEY = 'ADDRKEY-1-0123456789abcdefghij'
    PIN = '4812'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.client = cls.env['res.partner'].create({
            'name': 'تاجر العنوان', 'is_qcommerce_client': True,
            'api_key': cls.KEY})
        cls.env['quick.delivery.driver'].sudo().with_context(
            active_test=False).search([]).write({'driver_status': 'offline'})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب العنوان', 'phone': '0557770001',
            'pin': cls.PIN, 'driver_status': 'online',
            'current_lat': 24.7136, 'current_lng': 46.6753})
        cls.env.cr.flush()

    def _token(self):
        response = self.url_open(
            '/api/v1/driver/login',
            data=json.dumps({'phone': '0557770001',
                             'pin': self.PIN}).encode('utf-8'),
            headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['token']

    def test_the_api_stores_the_address_and_the_app_receives_it(self):
        created = self.url_open(
            API_URL,
            data=json.dumps({
                'order_id': 'ADDR-1',
                'store': {'store_name': 'فرع', 'lat': 24.7100,
                          'lng': 46.6700},
                'customer': {'name': 'عميل', 'phone': '0551234567',
                             'lat': 24.7200, 'lng': 46.6800,
                             'short_address': 'rrrd 2929',
                             'district': 'العليا',
                             'building_no': '2929',
                             'postal_code': '12211'},
            }).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'X-API-Key': self.KEY})
        self.assertEqual(created.status_code, 201, created.text)

        order = self.env['quick.delivery.order'].search(
            [('merchant_order_id', '=', 'ADDR-1')])
        self.assertEqual(order.customer_short_address, 'RRRD2929')
        order.sudo().write({'driver_id': self.driver.id,
                            'state': 'driver_assigned'})
        self.env.cr.flush()

        state = self.url_open(
            '/api/v1/driver/state', data=json.dumps({}).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer ' + self._token()})
        self.assertEqual(state.status_code, 200, state.text)
        payload = state.json()
        self.assertTrue(payload['has_order'])
        self.assertEqual(payload['order']['short_address'], 'RRRD2929')
        self.assertEqual(payload['order']['district'], 'العليا')
        self.assertIn('RRRD2929', payload['order']['full_address'])

    def test_a_parcel_row_carries_coordinates_for_route_sorting(self):
        """التطبيق يرتّب الحمولة بالأقرب - وبلا إحداثية يرتّبها بالسجل."""
        self.driver.driver_kind = 'warehouse'
        order = self.env['quick.delivery.order'].sudo().create({
            'client_id': self.client.id, 'merchant_order_id': 'ADDR-P1',
            'store_name': 'مستودع', 'store_lat': 24.60, 'store_lng': 46.77,
            'customer_name': 'عميل', 'customer_phone': '0551234567',
            'customer_lat': 24.7200, 'customer_lng': 46.6800,
            'customer_district': 'العليا',
            'driver_id': self.driver.id, 'state': 'driver_assigned'})
        self.assertTrue(order.id)
        self.env.cr.flush()

        state = self.url_open(
            '/api/v1/driver/state', data=json.dumps({}).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer ' + self._token()})
        self.assertEqual(state.status_code, 200, state.text)
        parcels = state.json()['parcels']
        self.assertTrue(parcels)
        row = [item for item in parcels
               if item['tracking_number'] == order.name][0]
        self.assertEqual(row['lat'], 24.7200)
        self.assertEqual(row['lng'], 46.6800)
        self.assertEqual(row['district'], 'العليا')
