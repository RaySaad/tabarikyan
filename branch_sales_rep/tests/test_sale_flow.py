# -*- coding: utf-8 -*-
"""المرحلة الأولى: المندوب من العميل إلى أمر البيع إلى الفاتورة والتقارير."""
from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import BranchSalesCommon


@tagged('post_install', '-at_install')
class TestSaleFlow(BranchSalesCommon):

    def _order(self, partner=None, company=None):
        company = company or self.branch
        return self.env['sale.order'].with_company(company).create({
            'partner_id': (partner or self.customer).id,
            'company_id': company.id,
            'order_line': [Command.create({'product_id': self.product.id,
                                           'product_uom_qty': 2})],
        })

    # ------------------------------------------- العميل
    def test_the_customer_rep_is_per_company(self):
        """العميلُ المشترك: له مندوبٌ في الفرع، ولا شيء في الأم."""
        self.assertEqual(
            self.customer.with_company(self.branch).branch_rep_id, self.rep)
        self.assertFalse(
            self.customer.with_company(self.main_company).branch_rep_id)

    def test_a_branch_rep_cannot_be_set_from_the_main_company(self):
        with self.assertRaises(ValidationError):
            self.customer_2.with_company(self.main_company).branch_rep_id = \
                self.rep

    def test_the_rep_lists_only_their_customers(self):
        self.assertEqual(self.rep._customers(), self.customer)
        self.assertEqual(self.rep_2._customers(), self.customer_2)

    # ------------------------------------------- أمر البيع
    def test_a_branch_order_takes_the_customer_rep(self):
        order = self._order()
        self.assertEqual(order.branch_rep_id, self.rep)

    def test_a_main_company_order_has_no_rep(self):
        order = self._order(company=self.main_company)
        self.assertFalse(order.branch_rep_id)

    def test_a_contact_inherits_the_rep_of_its_company(self):
        contact = self.env['res.partner'].create({
            'name': 'Buyer at Branch Customer',
            'parent_id': self.customer.id, 'type': 'contact'})
        self.assertEqual(self._order(contact).branch_rep_id, self.rep)

    def test_the_rep_must_belong_to_the_order_company(self):
        main_order = self._order(company=self.main_company)
        with self.assertRaises(Exception):
            main_order.branch_rep_id = self.rep
            main_order.flush_recordset()

    def test_changing_the_rep_by_hand_is_kept(self):
        order = self._order()
        order.branch_rep_id = self.rep_2
        order.action_confirm()
        self.assertEqual(order.branch_rep_id, self.rep_2)

    # ------------------------------------------- الفاتورة
    def test_the_invoice_and_its_credit_note_carry_the_rep(self):
        order = self._order()
        order.branch_rep_id = self.rep_2      # يدوياً - لا من العميل
        order.action_confirm()
        invoice = order._create_invoices()
        self.assertEqual(invoice.branch_rep_id, self.rep_2,
                         'الفاتورة أخذت مندوب العميل لا مندوب الأمر')
        invoice.action_post()
        reversal = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=invoice.ids).create({
                'journal_id': invoice.journal_id.id,
                'reason': 'test',
            })
        credit_note = self.env['account.move'].browse(
            reversal.refund_moves()['res_id'])
        self.assertEqual(credit_note.branch_rep_id, self.rep_2)

    def test_orders_of_two_reps_are_not_merged_in_one_invoice(self):
        first = self._order()
        second = self._order()
        second.branch_rep_id = self.rep_2
        (first | second).action_confirm()
        invoices = (first | second)._create_invoices()
        self.assertEqual(len(invoices), 2)
        self.assertEqual(set(invoices.mapped('branch_rep_id').ids),
                         {self.rep.id, self.rep_2.id})

    def test_a_direct_invoice_takes_the_customer_rep(self):
        invoice = self.env['account.move'].with_company(self.branch).create({
            'move_type': 'out_invoice',
            'partner_id': self.customer.id,
            'company_id': self.branch.id,
            'invoice_line_ids': [Command.create({
                'product_id': self.product.id, 'quantity': 1,
                'price_unit': 50.0})],
        })
        self.assertEqual(invoice.branch_rep_id, self.rep)

    def test_a_vendor_bill_never_gets_a_rep(self):
        bill = self.env['account.move'].with_company(self.branch).create({
            'move_type': 'in_invoice',
            'partner_id': self.customer.id,
            'company_id': self.branch.id,
        })
        self.assertFalse(bill.branch_rep_id)

    # ------------------------------------------- التقارير
    def test_the_reports_group_by_rep(self):
        order = self._order()
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        self.env.flush_all()

        sales = self.env['sale.report'].with_company(self.branch)._read_group(
            [('branch_rep_id', '=', self.rep.id)], ['branch_rep_id'],
            ['price_subtotal:sum'])
        self.assertEqual(sales[0][0], self.rep)
        self.assertAlmostEqual(sales[0][1], order.amount_untaxed)

        invoiced = self.env['account.invoice.report'].with_company(
            self.branch)._read_group(
            [('branch_rep_id', '=', self.rep.id)], ['branch_rep_id'],
            ['price_subtotal:sum'])
        self.assertEqual(invoiced[0][0], self.rep)
        self.assertAlmostEqual(invoiced[0][1], invoice.amount_untaxed)

    # ------------------------------------------- الصلاحيات
    def test_the_coordinator_reads_reps_without_hr_rights(self):
        """السبب الذي جعل المندوب سجلاً مستقلاً: المنسّق بلا صلاحية
        موارد بشرية يختار المندوب ويقرأ اسمه بلا خطأ صلاحية."""
        Rep = self.env['branch.sales.rep'].with_user(self.reviewer) \
            .with_company(self.branch)
        reps = Rep.search([('company_id', '=', self.branch.id)])
        self.assertEqual(set(reps.ids), {self.rep.id, self.rep_2.id})
        self.assertEqual(reps.filtered(lambda r: r == self.rep).name,
                         'Rep One')

    def test_main_company_users_do_not_see_branch_reps(self):
        main_user = self.env['res.users'].sudo().create({
            'name': 'Main Seller', 'login': 'brs_main_seller',
            'company_id': self.main_company.id,
            'company_ids': [(6, 0, self.main_company.ids)],
            'group_ids': [(6, 0, self.env.ref(
                'sales_team.group_sale_salesman').ids)],
        })
        reps = self.env['branch.sales.rep'].with_user(main_user).search([])
        self.assertFalse(reps)

    def test_the_menu_is_hidden_from_users_without_the_group(self):
        menu = self.env.ref('branch_sales_rep.menu_branch_sales_root')
        self.assertEqual(menu.group_ids, self.env.ref(
            'branch_sales_rep.group_branch_sales_user'))
