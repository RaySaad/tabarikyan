{
    # الاسم كان يصف أقدمَ حالةٍ فيه وحدها - ولا شيءَ فوريّاً في
    # أكثر ما يُدار به اليوم: خطوطُ سير المستودعات، وحمولاتٌ
    # بالعدد، وتسليمُ شرائح. و'30 دقيقة' صارت صنفَ خدمةٍ من
    # أصنافٍ لا قاعدةً للكل.
    'name': 'التوصيل',
    'version': '19.0.46.0.0',
    'author': 'Tabarikyan',
    'category': 'Operations/Logistics',
    'summary': 'توصيلٌ فوري من الفروع، وخطوطُ سير المستودعات، وحمولاتٌ بالعدد، وتسليمُ شرائح - بتطبيق مندوبٍ وAPI للتجّار',
    'depends': ['base', 'web', 'bus', 'contacts'],
    'data': [
        'security/quick_delivery_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'data/service_level_data.xml',
        # شاشةٌ لكل شأن، والقوائم آخرَ الكل: كل فعلٍ تُعلّق عليه
        # قائمةٌ يكون قد حُمّل قبلها، فلا ترتيبَ خفيّ.
        'views/order_views.xml',
        'views/driver_views.xml',
        'views/merchant_views.xml',
        'views/store_views.xml',
        'views/service_level_views.xml',
        'views/custody_views.xml',
        'views/warehouse_views.xml',
        'views/sim_views.xml',
        'views/intake_views.xml',
        'views/messaging_views.xml',
        'views/ops_views.xml',
        'views/driver_request_views.xml',
        'views/menus.xml',
        'views/driver_app_template.xml',
        'views/tracking_page_template.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'quick_delivery/static/src/scss/quick_delivery_home.scss',
            'quick_delivery/static/src/xml/quick_delivery_home.xml',
            'quick_delivery/static/src/js/quick_delivery_home.js',
            'quick_delivery/static/src/js/sla_dashboard.js',
            'quick_delivery/static/src/xml/sla_dashboard.xml',
        ],
    },
    # requests و pytz مثبّتتان مع أودو، لكن التصريح بهما يجعل العطل
    # واضحاً على بيئة مقلّصة بدل خطأ استيراد غامض وقت التحميل.
    # أسماء PyPI لا أسماء الاستيراد: أودو 19 يفحصها عبر
    # importlib.metadata.version (modules/module.py)، فـ'jwt' يُنتج
    # تحذيراً - وهو أيضاً اسم حزمة أخرى مختلفة على PyPI. الصحيح PyJWT.
    'external_dependencies': {'python': ['requests', 'pytz',
                                         'cryptography', 'PyJWT']},
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
