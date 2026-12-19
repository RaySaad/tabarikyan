# -*- coding: utf-8 -*-
"""المسارات كما يناديها الجوال فعلاً: HTTP بلا مستخدم أودو."""
import json

from odoo.tests import HttpCase, tagged

from .common import PIN, BranchSalesCommon


@tagged('post_install', '-at_install')
class TestRepApi(BranchSalesCommon, HttpCase):

    def _post(self, path, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer %s' % token
        response = self.url_open('/api/v1/rep/%s' % path,
                                 data=json.dumps(body or {}),
                                 headers=headers)
        return response.status_code, response.json()

    def _login(self, phone='0551234567', pin=PIN):
        status, data = self._post('login', {'phone': phone, 'pin': pin})
        self.assertEqual(status, 200, data)
        return data['token']

    # ------------------------------------------- الهيكل
    def test_the_shell_is_public_and_carries_no_data(self):
        response = self.url_open('/rep')
        self.assertEqual(response.status_code, 200)
        for element in ('loginForm', 'screen-home', 'screen-new',
                        'customerSearch', 'productSearch', 'cartList',
                        'submitOrderBtn'):
            self.assertIn('id="%s"' % element, response.text, element)
        self.assertNotIn('Branch Customer', response.text)
        manifest = self.url_open('/rep/manifest.json').json()
        self.assertEqual(manifest['start_url'], '/rep')
        self.assertEqual(self.url_open(
            '/branch_sales_rep/static/src/rep_app/app.js').status_code, 200)

    # ------------------------------------------- الدخول
    def test_a_wrong_pin_and_an_unknown_mobile_get_the_same_answer(self):
        status_pin, wrong_pin = self._post(
            'login', {'phone': '0551234567', 'pin': '999111'})
        status_phone, wrong_phone = self._post(
            'login', {'phone': '0599999999', 'pin': '999111'})
        self.assertEqual(status_pin, 401)
        self.assertEqual(status_phone, 401)
        self.assertEqual(wrong_pin['error'], wrong_phone['error'])

    def test_a_failed_attempt_is_counted_despite_the_error_reply(self):
        """الردُّ على الخطأ ردٌّ عادي - والعدّاد يجب أن يبقى مكتوباً."""
        self._post('login', {'phone': '0551234567', 'pin': '999111'})
        self.rep.invalidate_recordset(['login_fail_count'])
        self.assertEqual(self.rep.login_fail_count, 1)

    def test_no_token_means_session_expired(self):
        status, data = self._post('home')
        self.assertEqual(status, 401)
        self.assertEqual(data['code'], 'session_expired')

    def test_a_disabled_branch_refuses_sign_in(self):
        self.branch.sales_rep_enabled = False
        status, data = self._post('login', {'phone': '0551234567',
                                            'pin': PIN})
        self.assertEqual(status, 403, data)

    # ------------------------------------------- الدورة كاملة
    def test_the_full_round(self):
        token = self._login()

        status, home = self._post('home', token=token)
        self.assertEqual(status, 200, home)
        self.assertEqual(home['summary']['name'], 'Rep One')
        self.assertEqual(home['summary']['company'], 'Branch Co (test)')

        status, customers = self._post('customers', {}, token=token)
        self.assertEqual([c['id'] for c in customers['customers']],
                         [self.customer.id])

        status, products = self._post(
            'products', {'query': 'BW-1', 'customer_id': self.customer.id},
            token=token)
        self.assertEqual([p['id'] for p in products['products']],
                         [self.product.id])

        status, placed = self._post('order', {
            'customer_id': self.customer.id,
            'ref': 'round-1',
            'lines': [{'product_id': self.product.id, 'qty': 2}],
        }, token=token)
        self.assertEqual(status, 200, placed)
        order = self.env['sale.order'].browse(placed['order']['id'])
        self.assertEqual(order.branch_rep_id, self.rep)
        self.assertEqual(order.state, 'draft')
        self.assertEqual(placed['order']['status'], 'draft')

        status, orders = self._post('orders', token=token)
        self.assertEqual(orders['orders'][0]['id'], order.id)

        status, _data = self._post('logout', token=token)
        self.assertEqual(status, 200)
        status, data = self._post('home', token=token)
        self.assertEqual(status, 401)

    def test_another_reps_customer_is_refused_over_http(self):
        token = self._login()
        status, data = self._post('order', {
            'customer_id': self.customer_2.id,
            'lines': [{'product_id': self.product.id, 'qty': 1}],
        }, token=token)
        self.assertEqual(status, 400)
        self.assertFalse(self.env['sale.order'].search(
            [('partner_id', '=', self.customer_2.id)]))
