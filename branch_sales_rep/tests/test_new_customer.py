# -*- coding: utf-8 -*-
"""عميلٌ غير موجود في النظام: المندوب يُضيفه ويُكمل طلبه، والمنسّق يراجعه."""
import json

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from ..models.rep_app import RepAppError
from .common import PIN, BranchSalesCommon


@tagged('post_install', '-at_install')
class TestNewCustomer(BranchSalesCommon):

    def test_a_new_customer_is_created_pending_in_the_branch(self):
        partner = self.rep._app_create_customer(
            'New Grocery', '0577001122', city='Jeddah', vat='300000000000003')
        self.assertTrue(partner.rep_app_pending_review)
        self.assertEqual(partner.company_id, self.branch)
        self.assertEqual(partner.city, 'Jeddah')
        self.assertEqual(partner.with_company(self.branch).branch_rep_id,
                         self.rep)
        self.assertTrue(partner.activity_ids.filtered(
            lambda a: a.user_id == self.reviewer),
            'المراجع لم تصله مهمةُ مراجعة العميل')
        # يظهر في قائمته فوراً، بعلامة "جديد".
        listed = {c['id']: c for c in self.rep._app_customers()}
        self.assertTrue(listed[partner.id]['pending'])

    def test_the_rep_can_order_for_the_new_customer_at_once(self):
        partner = self.rep._app_create_customer('New Grocery', '0577001122')
        order = self.rep._app_submit_order(
            customer_id=partner.id,
            lines=[{'product_id': self.product.id, 'qty': 1}])
        self.assertEqual(order.partner_id, partner)
        self.assertTrue(order.partner_rep_app_pending)

    def test_approval_clears_the_flag_and_the_to_do(self):
        partner = self.rep._app_create_customer('New Grocery', '0577001122')
        partner.with_user(self.reviewer).action_rep_app_approve()
        self.assertFalse(partner.rep_app_pending_review)
        # أودو 19 يؤرشف المهمةَ المنجزة ولا يحذفها: يُبحث عن القائمة منها.
        self.assertFalse(self.env['mail.activity'].search([
            ('res_model', '=', 'res.partner'), ('res_id', '=', partner.id)]))

    def test_a_plain_salesperson_cannot_approve(self):
        partner = self.rep._app_create_customer('New Grocery', '0577001122')
        seller = self.env['res.users'].sudo().create({
            'name': 'Plain Seller', 'login': 'brs_plain_seller',
            'company_id': self.branch.id,
            'company_ids': [(6, 0, self.branch.ids)],
            'group_ids': [(6, 0, (
                self.env.ref('sales_team.group_sale_salesman')
                | self.env.ref('base.group_partner_manager')).ids)],
        })
        with self.assertRaises(AccessError):
            partner.with_user(seller).action_rep_app_approve()
        self.assertTrue(partner.rep_app_pending_review)

    def test_the_coordinator_can_assign_customers_to_reps(self):
        """العيبُ الذي كشفه الاعتماد: البائعُ وحده لا يُعدّل العميل، فلم
        يكن المنسّق يستطيع إسنادَ عميلٍ لمندوب - وهو عملُه الأساسي."""
        customer = self.env['res.partner'].create({'name': 'Walk-in'})
        customer.with_user(self.reviewer).with_company(
            self.branch).branch_rep_id = self.rep
        self.assertEqual(customer.with_company(self.branch).branch_rep_id,
                         self.rep)

    def test_name_and_mobile_are_required(self):
        for name, phone in (('', '0577001122'), ('A', '0577001122'),
                            ('New Grocery', ''), ('New Grocery', '12345')):
            with self.assertRaises(RepAppError, msg=(name, phone)):
                self.rep._app_create_customer(name, phone)

    def test_a_mobile_of_another_customer_is_refused_without_naming_it(self):
        """الرقم لعميل المندوب الآخر: يُرفض، ولا يُذكر اسمُ صاحبه."""
        self.customer_2.phone = '+966 50 999 8877'
        with self.assertRaises(RepAppError) as caught:
            self.rep._app_create_customer('Someone', '0509998877')
        self.assertNotIn(self.customer_2.name, str(caught.exception))
        self.assertEqual(caught.exception.code, 'duplicate_phone')

    def test_a_main_company_customer_is_not_duplicated(self):
        self.env['res.partner'].create({
            'name': 'Main Customer', 'phone': '0533334444',
            'company_id': self.main_company.id})
        with self.assertRaises(RepAppError):
            self.rep._app_create_customer('Main Customer Again', '966533334444')

    def test_resending_returns_the_same_customer(self):
        """انقطعت الشبكة بعد الإنشاء: إعادةُ الإرسال لا تُنشئ ثانياً."""
        first = self.rep._app_create_customer('New Grocery', '0577001122')
        again = self.rep._app_create_customer('New Grocery', '0577 001 122')
        self.assertEqual(first, again)
        # ومندوبه القائم على العميل لا يتغيّر: عميلُ رقمه ليس عميلَه.
        with self.assertRaises(RepAppError):
            self.rep_2._app_create_customer('New Grocery', '0577001122')


@tagged('post_install', '-at_install')
class TestNewCustomerApi(BranchSalesCommon, HttpCase):

    def _post(self, path, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer %s' % token
        response = self.url_open('/api/v1/rep/%s' % path,
                                 data=json.dumps(body or {}), headers=headers)
        return response.status_code, response.json()

    def test_new_customer_over_http(self):
        status, login = self._post('login', {'phone': '0551234567',
                                             'pin': PIN})
        token = login['token']
        status, data = self._post('customer/new', {
            'name': 'Corner Shop', 'phone': '0566778899'}, token=token)
        self.assertEqual(status, 200, data)
        self.assertTrue(data['customer']['pending'])
        status, placed = self._post('order', {
            'customer_id': data['customer']['id'],
            'lines': [{'product_id': self.product.id, 'qty': 1}],
        }, token=token)
        self.assertEqual(status, 200, placed)

        status, data = self._post('customer/new', {
            'name': 'Bad', 'phone': '05'}, token=token)
        self.assertEqual(status, 400)

    def test_the_form_is_in_the_page(self):
        page = self.url_open('/rep').text
        for element in ('newCustomerBtn', 'newCustomerBox', 'ncName',
                        'ncPhone', 'ncCity', 'ncVat', 'ncSaveBtn'):
            self.assertIn('id="%s"' % element, page, element)
