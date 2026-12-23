# -*- coding: utf-8 -*-
{
    'name': 'Courier KPI',
    'version': '19.0.1.13.1',
    'author': 'Tabarikyan',
    'category': 'Human Resources',
    'summary': 'مؤشرات أداء المناديب من كل تطبيقات التوصيل - Keeta وغيرها - '
               'في بطاقةٍ ولوحةٍ واحدة',
    # الموارد البشرية وحدها: النواة لا تعرف التوصيل الداخلي ولا السداد.
    # تطبيقُ التوصيل الخاص بنا يدخل لاحقاً منصةً من المنصات بجسرٍ صغير،
    # لا شرطاً لتثبيت المؤشرات.
    'depends': ['hr'],
    'data': [
        'security/courier_kpi_security.xml',
        'security/ir.model.access.csv',
        'data/courier_kpi_data.xml',
        'data/ir_cron_data.xml',
        # المعالجات قبل الشاشات: أزرارُ الشاشات تشير إلى إجراءاتها.
        'wizard/token_wizard_views.xml',
        'wizard/import_wizard_views.xml',
        'views/platform_views.xml',
        'views/account_views.xml',
        'views/daily_views.xml',
        'views/indicator_views.xml',
        'views/scorecard_views.xml',
        'views/pay_views.xml',
        'views/batch_views.xml',
        'views/rabeh_views.xml',
        'views/hr_employee_views.xml',
        'views/dashboard_action.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'courier_kpi/static/src/dashboard/*.js',
            'courier_kpi/static/src/dashboard/*.xml',
            'courier_kpi/static/src/dashboard/*.scss',
        ],
    },
    # openpyxl يأتي مع أودو 19 (requirements.txt)، والتصريح به يُظهر
    # العطل صريحاً على بيئةٍ مقلّصة بدل خطأ استيرادٍ وقت رفع الملف.
    'external_dependencies': {'python': ['openpyxl']},
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
