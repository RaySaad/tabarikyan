# -*- coding: utf-8 -*-
"""شركتان: فرعٌ مفعّلةٌ له الميزة، وأمٌّ غيرُ مفعّلة - وهذا هو الواقع.

كل اختبارٍ يمرّ بالحدّ بينهما: ما يُرى في الفرع لا يتسرّب إلى الأم،
وما في الأم لا يدخل تطبيق الفرع.
"""
from odoo.addons.account.tests.common import AccountTestInvoicingCommon

PIN = '482913'


class BranchSalesCommon(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.env.user.sudo().group_ids |= (
            cls.env.ref('hr.group_hr_user')
            | cls.env.ref('sales_team.group_sale_manager')
            | cls.env.ref('branch_sales_rep.group_branch_sales_manager'))
        # الفرعُ كما يُنشئه أودو في اختباراته: شركةٌ فرعية تشارك أمَّها
        # دليلَ الحسابات واليوميات.
        cls.main_company = cls.env.company
        cls.branch = cls._create_company(name='Branch Co (test)',
                                         parent_id=cls.main_company.id)
        cls.branch.sales_rep_enabled = True
        cls.env.user.sudo().company_ids |= cls.branch

        cls.reviewer = cls.env['res.users'].sudo().create({
            'name': 'Branch Reviewer',
            'login': 'brs_reviewer',
            'company_id': cls.branch.id,
            'company_ids': [(6, 0, cls.branch.ids)],
            'group_ids': [(6, 0, [
                cls.env.ref('sales_team.group_sale_salesman').id,
                cls.env.ref('branch_sales_rep.group_branch_sales_user').id,
            ])],
        })

        Employee = cls.env['hr.employee']
        cls.employee = Employee.create({
            'name': 'Rep One', 'company_id': cls.branch.id,
            'mobile_phone': '0551234567'})
        cls.employee_2 = Employee.create({
            'name': 'Rep Two', 'company_id': cls.branch.id})
        cls.main_employee = Employee.create({
            'name': 'Main Employee', 'company_id': cls.main_company.id})

        Rep = cls.env['branch.sales.rep']
        cls.rep = Rep.create({
            'employee_id': cls.employee.id,
            'phone': '0551234567',
            'reviewer_user_id': cls.reviewer.id,
            'max_discount': 10.0,
        })
        cls.rep.pin = PIN
        cls.rep_2 = Rep.create({
            'employee_id': cls.employee_2.id,
            'phone': '0559876543',
        })

        Partner = cls.env['res.partner']
        cls.customer = Partner.create({'name': 'Branch Customer',
                                       'phone': '0500000001'})
        cls.customer_2 = Partner.create({'name': 'Customer of Rep Two'})
        cls.customer.with_company(cls.branch).branch_rep_id = cls.rep
        cls.customer_2.with_company(cls.branch).branch_rep_id = cls.rep_2

        cls.product = cls._create_product(
            name='Branch Widget', lst_price=50.0, default_code='BW-1',
            taxes_id=False)
        cls.main_only_product = cls._create_product(
            name='Main Only Widget', lst_price=70.0, taxes_id=False,
            company_id=cls.main_company.id)

    @classmethod
    def branch_env(cls, model):
        return cls.env[model].with_company(cls.branch)
