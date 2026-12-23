# -*- coding: utf-8 -*-
"""رابح: جاهز وكيتا وهنقرستيشن من نظامٍ واحد، بخادمٍ مزيّف بالأشكال التي
يردّ بها رابح فعلاً (2026-12-23) - لا شبكة في الاختبار."""
import datetime as dt
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.courier_kpi.models import rabeh as rabeh_module
from odoo.addons.courier_kpi.models.adapters import RIYADH
from odoo.addons.courier_kpi.models.rabeh import api_urls, keeta_daily

from .common import KpiCase


class Reply:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


class FakeRabeh:
    """يردّ كما يردّ رابح، وينهي الرمز الأول بعد أول طلب (401)."""

    def __init__(self, day, keeta_access=True):
        self.day = day.isoformat()
        self.logins = 0
        self.expired = set()
        self.registered = set()
        self.keeta_access = keeta_access

    def post(self, url, json=None, timeout=None):
        assert url.endswith('/api/login'), url
        if json.get('password') != 'secret':
            return Reply(401, {'message': 'bad'})
        self.logins += 1
        token = 'T%d' % self.logins
        return Reply(200, {'access_token': token})

    def get(self, url, params=None, headers=None, timeout=None):
        token = headers['Authorization'].split()[-1]
        if url.endswith('/api/company_access'):
            return Reply(200, {'access_map': {'keeta': self.keeta_access,
                                              'jahez': True}})
        if url.endswith('/api/register_login'):
            assert url.startswith('https://api-tabarikyan.nozomtech.com'), url
            self.registered.add(token)
            return Reply(200, {'msg': 'ok'})
        # خادم كيتا لا يقبل رمزاً لم يُسجَّل عنده.
        if url.startswith('https://api-tabarikyan.nozomtech.com/') \
                and token not in self.registered:
            return Reply(401, {'message': 'not registered'})
        if token == 'T1' and self.expired:
            return Reply(401, {'message': 'expired'})
        self.expired.add(token)
        if params.get('page_number', 1) > 1:
            return Reply(200, {'data': {'records': [], 'pagination': {}}})
        if url.endswith('/api/report/Driver Data'):
            return Reply(200, {'data': {'records': [{
                'Id': 467220, 'DriverName': 'مروان محمد', 'PhoneNumber':
                '573663290', 'residencyNumber': '2612345606',
                'active': 'نشط'}], 'pagination': {'totalPages': 1}}})
        if url.endswith('/api/report/target'):
            assert params['date_from'] == self.day
            return Reply(200, {'data': {'records': [{
                'Id': 467220, 'DriverName': 'مروان محمد', 'NoOrder': 37,
                'NoWorkingDays': 1}], 'pagination': {'totalPages': 1}}})
        if url.endswith('/api/couriers_data'):
            return Reply(200, {'data': [{'couriers_data': {
                'courier_id': 1785574411480947, 'full_name': 'Ali Saleh',
                'iqama_number': '2799999911', 'mobile': '566000111',
                'city_name': 'الرياض', 'job_status_name': 'فى الخدمة'}}],
                'pagination': {'total_pages': 1}})
        if url.endswith('/api/orders_data'):
            orders = [
                {'courierID': 1785574411480947, 'courierName': 'Ali Saleh',
                 'status': 'وصل', 'deliveryTime': 18.0, 'overtime': 0},
                {'courierID': 1785574411480947, 'courierName': 'Ali Saleh',
                 'status': 'وصل', 'deliveryTime': 40.0, 'overtime': 3},
                {'courierID': 1785574411480947, 'courierName': 'Ali Saleh',
                 'status': 'ملغى', 'deliveryTime': 0, 'overtime': 0},
            ]
            return Reply(200, {'data': orders,
                               'pagination': {'total_pages': 1}})
        if url.endswith('/api/drivers_details'):
            return Reply(200, {'results': [{
                'employee_id': 4866547, 'name': 'سعيد الهنقر',
                'phone_number': '+966563677079', 'city': None}],
                'pagination': {'total_pages': 1}})
        if url.endswith('/api/drivers_performance'):
            return Reply(200, {'data': [{
                'rider_id': 4866547, 'rider_name': 'سعيد الهنقر',
                'completed_deliveries': 14, 'cancelled_deliveries': 1,
                'planned_working_hours': 12.25,
                'actual_working_hours': '11.50'}],
                'pagination': {'total_pages': 1}})
        raise AssertionError('unexpected %s' % url)


@tagged('post_install', '-at_install')
class TestRabeh(KpiCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.marwan = cls._employee('Marwan', '2612345606')
        cls.ali = cls._employee('Ali', '2799999911')
        cls.saeed = cls.Employee.create({'name': 'Saeed',
                                         'mobile_phone': '0563677079'})
        cls.rabeh = cls.env['courier.kpi.rabeh']._ensure_setup()
        cls.rabeh.write({'username': 'ops', 'password': 'secret',
                         'days_back': 0, 'token': False})
        cls.today = dt.datetime.now(RIYADH).date()

    def _sync(self, server):
        with patch.object(rabeh_module.requests, 'get', server.get), \
                patch.object(rabeh_module.requests, 'post', server.post):
            return self.rabeh.action_sync()

    def _row(self, platform, employee):
        return self.env['courier.kpi.daily'].search([
            ('platform_id', '=', platform.id),
            ('employee_id', '=', employee.id), ('date', '=', self.today)])

    def test_the_servers_come_from_the_rabeh_address(self):
        self.assertEqual(api_urls('tabarikyan.nozomtech.com/'), (
            'https://tabarikyan.nozomtech.com',
            'https://api-tabarikyan.nozomtech.com',
            'https://api-tabarikyan-hunger.nozomtech.com'))

    def test_keeta_orders_become_one_line_per_courier(self):
        [line] = keeta_daily([
            {'courierID': 7, 'status': 'وصل', 'deliveryTime': 18, 'overtime': 0},
            {'courierID': 7, 'status': 'وصل', 'deliveryTime': 40, 'overtime': 2},
            {'courierID': 7, 'status': 'ملغى'},
        ])
        self.assertEqual((line['orderspushed'], line['ordersdelivered'],
                          line['orderscancelled'], line['lateorders'],
                          line['orders30min']), (3, 2, 1, 1, 1))
        self.assertEqual(line['avgdeliverydurationperorder'], 29)

    def test_one_pull_fills_the_three_platforms_and_logs_in_again(self):
        server = FakeRabeh(self.today)
        self._sync(server)
        self.assertEqual(self.rabeh.state, 'ok', self.rabeh.message)
        self.assertEqual(server.logins, 2, 'انتهى الرمز فسجّل الدخول ثانيةً')
        self.assertEqual(server.registered, {'T1', 'T2'},
                         'كل دخولٍ يُسجَّل عند خادم كيتا')

        jahez = self._row(self.rabeh.jahez_platform_id, self.marwan)
        self.assertEqual((jahez.orders_delivered, jahez.kpi_orders), (37, 37),
                         'جاهز مربوطٌ بالإقامة الكاملة')

        keeta = self._row(self.rabeh.keeta_platform_id, self.ali)
        self.assertEqual((keeta.orders_pushed, keeta.orders_delivered,
                          keeta.orders_cancelled, keeta.late_orders,
                          keeta.orders_30min, keeta.orders_20min),
                         (3, 2, 1, 1, 1, 1))
        self.assertEqual(keeta.delivery_minutes, 58)
        self.assertEqual(keeta.account_id.external_ref, '1785574411480947')

        hunger = self._row(self.rabeh.hunger_platform_id, self.saeed)
        self.assertTrue(hunger, 'هنقرستيشن مربوطٌ بالجوال وحده')
        self.assertEqual((hunger.orders_delivered, hunger.orders_cancelled,
                          hunger.worked_hours, hunger.present_days),
                         (14, 1, 11.5, 1))
        self.assertEqual(hunger.account_id.link_state, 'auto')

        # سحبٌ ثانٍ يحدّث ولا يكرّر.
        self._sync(FakeRabeh(self.today))
        self.assertEqual(len(self._row(self.rabeh.jahez_platform_id,
                                       self.marwan)), 1)

    def test_keeta_closed_to_the_user_says_so_and_the_others_still_come(self):
        self._sync(FakeRabeh(self.today, keeta_access=False))
        self.assertEqual(self.rabeh.state, 'error')
        self.assertIn('Keeta refused this Rabeh user', self.rabeh.message)
        self.assertTrue(self._row(self.rabeh.jahez_platform_id, self.marwan))
        self.assertTrue(self._row(self.rabeh.hunger_platform_id, self.saeed))

    def test_a_refused_password_says_so(self):
        self.rabeh.password = 'wrong'
        server = FakeRabeh(self.today)
        with patch.object(rabeh_module.requests, 'post', server.post), \
                self.assertRaises(UserError):
            self.rabeh.action_test()
