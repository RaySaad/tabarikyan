# -*- coding: utf-8 -*-
{
    'name': 'Branch Sales Representatives',
    'version': '19.0.1.1.0',
    'author': 'Tabarikyan',
    'category': 'Sales/Sales',
    'summary': 'مناديب مبيعات الفرع بلا رخص أودو: المندوب موظفٌ يرفع '
               'طلباته من تطبيق الجوال، والمنسّق يعتمد ويفوتر',
    # مستقلٌّ عن التوصيل عمداً: نشاطٌ آخر في شركةٍ أخرى. ونمطُ الدخول
    # (جوال + رمز سري + جلسةٌ تنتهي) منسوخٌ منه لا مُستورَد، فتثبيتُ
    # المبيعات لا يستلزم تثبيت التوصيل ولا يمسّ تطبيقَ السائقين.
    # وصفٌ صريح: بدونه يقرأ أودو README.md وصفاً ويُحلّله RST، فتظهر
    # قوائمُه المتداخلة تحذيراتٍ في السجل وصفحةً مشوّهةً في التطبيقات.
    'description': 'Branch sales representatives without Odoo users. '
                   'Setup steps: see README.md in the module folder.',
    'depends': ['sale', 'hr'],
    'data': [
        'security/branch_sales_rep_security.xml',
        'security/ir.model.access.csv',
        'data/ir_cron_data.xml',
        'views/sales_rep_views.xml',
        'views/res_company_views.xml',
        'views/res_partner_views.xml',
        'views/sale_order_views.xml',
        'views/account_move_views.xml',
        'views/report_views.xml',
        'views/menus.xml',
        'views/rep_app_template.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
