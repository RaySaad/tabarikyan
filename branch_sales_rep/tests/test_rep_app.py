# -*- coding: utf-8 -*-
"""المرحلة الثانية - منطق التطبيق: المندوب يطلب ولا يعتمد، ولا يُقبل
من الجوال إلا ما يملك أن يختاره."""
from odoo import SUPERUSER_ID
from odoo.tests import tagged

from ..models.rep_app import RepAppError
from .common import BranchSalesCommon


@tagged('post_install', '-at_install')
class TestRepApp(BranchSalesCommon):

    def _submit(self, rep=None, customer=None, lines=None, **kwargs):
        rep = rep or self.rep
        return rep._app_submit_order(
            customer_id=(customer or self.customer).id,
            lines=lines if lines is not None else [
                {'product_id': self.product.id, 'qty': 3}],
            **kwargs)

    # ------------------------------------------- العملاء والأصناف
    def test_the_rep_sees_only_their_customers(self):
        names = [c['name'] for c in self.rep._app_customers()]
        self.assertEqual(names, ['Branch Customer'])
        self.assertEqual(self.rep._app_customers('0500000001')[0]['id'],
                         self.customer.id)

    def test_products_are_those_sold_in_the_branch(self):
        result = self.rep._app_products(customer_id=self.customer.id)
        ids = {p['id'] for p in result['products']}
        self.assertIn(self.product.id, ids)
        self.assertNotIn(self.main_only_product.id, ids,
                         'صنفُ الشركة الأم ظهر للمندوب')
        widget = [p for p in result['products']
                  if p['id'] == self.product.id][0]
        self.assertEqual(widget['price'], 50.0)
        self.assertEqual(result['max_discount'], 10.0)

    # ------------------------------------------- رفع الطلب
    def test_the_order_is_a_draft_quotation_in_the_branch(self):
        order = self._submit(note='deliver before noon')
        self.assertEqual(order.state, 'draft')
        self.assertEqual(order.company_id, self.branch)
        self.assertEqual(order.branch_rep_id, self.rep)
        self.assertTrue(order.rep_app_submitted)
        self.assertEqual(order.order_line.product_uom_qty, 3)
        self.assertEqual(order.order_line.price_unit, 50.0,
                         'السعرُ لم يُحسب من النظام')
        self.assertIn('deliver before noon',
                      order.message_ids.mapped('body')[0])

    def test_the_salesperson_is_the_reviewer_never_odoobot(self):
        """البيئةُ بالمستخدم الأعلى: والافتراضيُّ كان سيجعل OdooBot بائعاً."""
        order = self._submit()
        self.assertEqual(order.user_id, self.reviewer)
        self.assertTrue(order.activity_ids.filtered(
            lambda a: a.user_id == self.reviewer))
        order_2 = self._submit(rep=self.rep_2, customer=self.customer_2)
        self.assertFalse(order_2.user_id)
        self.assertNotEqual(order_2.user_id.id, SUPERUSER_ID)

    def test_the_same_reference_does_not_create_a_second_order(self):
        """الشبكة تنقطع بعد الإنشاء وقبل الرد، فيُعيد الجوال الإرسال."""
        first = self._submit(ref='abc123')
        again = self._submit(ref='abc123')
        self.assertEqual(first, again)
        self.assertEqual(self.env['sale.order'].search_count(
            [('rep_app_ref', '=', 'abc123')]), 1)

    def test_another_reps_customer_is_refused(self):
        with self.assertRaises(RepAppError):
            self._submit(customer=self.customer_2)

    def test_a_product_of_another_company_is_refused(self):
        with self.assertRaises(RepAppError):
            self._submit(lines=[{'product_id': self.main_only_product.id,
                                 'qty': 1}])

    def test_a_price_from_the_phone_is_ignored(self):
        order = self._submit(lines=[{'product_id': self.product.id,
                                     'qty': 1, 'price_unit': 0.01}])
        self.assertEqual(order.order_line.price_unit, 50.0)

    def test_the_discount_limit_is_enforced(self):
        order = self._submit(lines=[{'product_id': self.product.id,
                                     'qty': 1, 'discount': 10}])
        self.assertEqual(order.order_line.discount, 10)
        with self.assertRaises(RepAppError):
            self._submit(lines=[{'product_id': self.product.id,
                                 'qty': 1, 'discount': 10.5}])
        with self.assertRaises(RepAppError):
            # المندوب الثاني بلا حدّ خصم: لا خصم من التطبيق.
            self._submit(rep=self.rep_2, customer=self.customer_2,
                         lines=[{'product_id': self.product.id, 'qty': 1,
                                 'discount': 1}])

    def test_bad_lines_are_refused(self):
        for lines in ([], [{'product_id': self.product.id, 'qty': 0}],
                      [{'product_id': self.product.id, 'qty': 'x'}],
                      [{'product_id': 'abc', 'qty': 1}], ['junk']):
            with self.assertRaises(RepAppError, msg=repr(lines)):
                self._submit(lines=lines)

    # ------------------------------------------- السجلّ والملخّص
    def test_history_and_summary(self):
        draft = self._submit()
        confirmed = self._submit()
        confirmed.action_confirm()
        invoice = confirmed._create_invoices()
        invoice.action_post()

        orders = self.rep._app_orders()
        by_id = {o['id']: o for o in orders}
        self.assertEqual(by_id[draft.id]['status'], 'draft')
        self.assertEqual(by_id[confirmed.id]['status'], 'invoiced')

        summary = self.rep._app_summary()
        self.assertEqual(summary['pending_count'], 1)
        self.assertEqual(summary['confirmed_count'], 1)
        self.assertAlmostEqual(summary['confirmed_amount'],
                               confirmed.amount_untaxed)
        self.assertAlmostEqual(summary['invoiced_amount'],
                               invoice.amount_untaxed)
        # المندوب الثاني لا يرى شيئاً من هذا.
        self.assertFalse(self.rep_2._app_orders())
        self.assertEqual(self.rep_2._app_summary()['pending_count'], 0)
