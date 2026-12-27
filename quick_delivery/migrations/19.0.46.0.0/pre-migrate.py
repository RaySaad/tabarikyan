# -*- coding: utf-8 -*-
"""نوعُ المندوب الواحد يصير أنواعَ عملٍ تجتمع.

يُملأ كلُّ مربّعٍ من النوع القديم قبل أن تُحمَّل الحقول، فلا يتغيّر
عملُ أحدٍ بهذه الرفعة:

- الفوري يبقى فورياً، والمستودع طروداً، والمنصّات منصّات.
- **ومن صُرفت له شريحةٌ يوماً يُعلَّم له "شرائح"**: طلباتُ الشرائح
  كانت تُسند إلى مندوب الفوري الذي يحملها، ولو لم يُعلَّم لتوقّف
  إسنادُها إليه صامتاً.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    for column in ('work_instant', 'work_parcels', 'work_sims',
                   'work_platforms'):
        cr.execute('ALTER TABLE quick_delivery_driver '
                   'ADD COLUMN IF NOT EXISTS %s boolean' % column)
    cr.execute("""
        UPDATE quick_delivery_driver d
           SET work_instant = COALESCE(d.driver_kind, 'instant') = 'instant',
               work_parcels = d.driver_kind = 'warehouse',
               work_platforms = d.driver_kind = 'platform',
               work_sims = EXISTS (SELECT 1 FROM quick_delivery_sim s
                                    WHERE s.driver_id = d.id)
                           AND COALESCE(d.driver_kind, 'instant') != 'platform'
    """)
    cr.execute("""
        UPDATE quick_delivery_driver
           SET driver_kind = CASE
               WHEN (work_instant::int + work_parcels::int + work_sims::int
                     + work_platforms::int) > 1 THEN 'mixed'
               WHEN work_parcels THEN 'warehouse'
               WHEN work_sims THEN 'sims'
               WHEN work_platforms THEN 'platform'
               ELSE 'instant' END
    """)
    cr.execute("SELECT count(*) FROM quick_delivery_driver WHERE work_sims")
    _logger.info('تطبيق المندوب: أنواع العمل - %d مندوباً يحمل الشرائح.',
                 cr.fetchone()[0])
