# -*- coding: utf-8 -*-
"""نبضةُ الموقع: ما يُكتب منها وما لا يُستحقّ الكتابة.

كلُّ نبضةٍ كانت تكتب في قاعدة البيانات - سبعٌ ونصف في الدقيقة لكل
مندوب. وأكثرُ المندوبين **واقفون ينتظرون**: عند الفرع، وعند
الإشارة، وفي المقهى بين طلبين. فتُكتب الإحداثيةُ نفسها سبع مرات.

وعند مئتي مندوب تصير خمسين كتابةً في الثانية على جدولٍ من مئتي
صف - أربعةُ ملايين صفٍّ ميت في اليوم، وتنظيفٌ تلقائيّ لا يهدأ.

**وما يجعل التخفيف مأموناً** أن الموقع المخزَّن يُستهلك في موضعين
لا ثالث لهما: ترتيبُ أقرب مندوب عند الإسناد، وخريطةُ غرفة
العمليات. وكلاهما يحتمل دقيقةً من القِدَم.

و**حارسُ المسافة لا يقرؤه أصلاً**: يأخذ الإحداثيات من جسم الطلب
لحظةَ الضغط. فلا إثباتَ وصولٍ ولا تسليمٍ يتأثّر - ولولا ذلك لما
جاز التخفيف أبداً.
"""
import json

from odoo.tests import HttpCase, tagged

STATE_URL = '/api/v1/driver/state'


@tagged('post_install', '-at_install')
class TestPresenceWrites(HttpCase):

    PIN = '3312'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['quick.delivery.driver'].sudo().with_context(
            active_test=False).search([]).write({'driver_status': 'offline'})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب النبض', 'phone': '0559990011', 'pin': cls.PIN,
            'driver_status': 'online'})
        cls.env.cr.flush()

    def _token(self):
        response = self.url_open(
            '/api/v1/driver/login',
            data=json.dumps({'phone': '0559990011',
                             'pin': self.PIN}).encode('utf-8'),
            headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['token']

    def _ping(self, token, lat=None, lng=None):
        body = {}
        if lat is not None:
            body.update({'lat': lat, 'lng': lng})
        return self.url_open(
            STATE_URL, data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % token})

    def test_the_first_position_is_always_written(self):
        """نطاقُ المرشّحين يشترط current_lat != 0: فمن لا موقعَ له
        **لا يُسنَد إليه شيء أبداً**. فأولُ موقعٍ لا يُؤجَّل."""
        token = self._token()
        self.assertFalse(self.driver.current_lat)
        self._ping(token, 24.7136, 46.6753)
        self.driver.invalidate_recordset()
        self.assertAlmostEqual(self.driver.current_lat, 24.7136, places=4)

    # الدليلُ هو **الإحداثية** لا الطابع الزمني: `last_ping` بدقّة
    # الثانية، ونبضتان في ثانيةٍ واحدة تُعطيان الطابعَ نفسه سواءٌ
    # كُتبت أم لم تُكتب. فاختبارٌ يقارن الطابع يسقط حين يُكتب،
    # ويمرّ كاذباً حين لا يُكتب - أي يُخطئ في الاتجاهين.
    def test_a_standing_driver_is_not_written_again(self):
        """الواقفُ ينتظر: الإحداثيةُ نفسها لا تُكتب سبع مرات في
        الدقيقة."""
        token = self._token()
        self._ping(token, 24.7136, 46.6753)
        self.driver.invalidate_recordset()
        self.assertAlmostEqual(self.driver.current_lat, 24.7136, places=5)
        # حركةٌ تحت الحدّ: ارتجافُ الـGPS لا سفر.
        self._ping(token, 24.71450, 46.67530)
        self.driver.invalidate_recordset()
        self.assertAlmostEqual(self.driver.current_lat, 24.7136, places=5)

    def test_a_real_move_is_written(self):
        """والمتحرّك يُكتب: وإلا أُسنِد بموقعٍ تركه."""
        token = self._token()
        self._ping(token, 24.7136, 46.6753)
        # نحو ٨٠٠ متر شمالاً - فوق حدّ ١٥٠.
        self._ping(token, 24.7208, 46.6753)
        self.driver.invalidate_recordset()
        self.assertAlmostEqual(self.driver.current_lat, 24.7208, places=4)

    def test_a_stale_ping_is_refreshed_even_without_moving(self):
        """نبضةُ حياةٍ كل دقيقة: من وقف ساعةً كان يظهر في غرفة
        العمليات بوقتِ نبضةٍ عمرها ساعة - فيبدو منقطعاً وهو عامل."""
        from odoo import fields
        token = self._token()
        self._ping(token, 24.7136, 46.6753)
        old = fields.Datetime.subtract(fields.Datetime.now(), seconds=120)
        self.driver.sudo().last_ping = old
        self.env.cr.flush()
        self._ping(token, 24.7136, 46.6753)
        self.driver.invalidate_recordset()
        self.assertGreater(self.driver.last_ping, old)

    def test_going_offline_is_always_written(self):
        """تغييرُ الحالة سببُ النداء لا أثرُه: ولو سكن في مكانه."""
        token = self._token()
        self._ping(token, 24.7136, 46.6753)
        response = self.url_open(
            STATE_URL,
            data=json.dumps({'lat': 24.7136, 'lng': 46.6753,
                             'set_status': 'offline'}).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % token})
        self.assertEqual(response.status_code, 200, response.text)
        self.driver.invalidate_recordset()
        self.assertEqual(self.driver.driver_status, 'offline')
