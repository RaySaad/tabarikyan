# -*- coding: utf-8 -*-
"""نقلُ "مفوتَرٌ حتى" من العقد إلى الفاتورة.

صار الحقلُ محسوباً من فواتير العقد بدل أن يُكتب كتابةً مستقلّة. ولولا
هذه الهجرة لأعاد أودو حسابَه عند الترقية فوجد الفواتيرَ القديمة بلا
مدة، فصفّره - فعادت مددٌ فُوترت فعلاً "غيرَ مفوترة" وجاز إصدارُها
مرتين.

وتُضاف الأعمدةُ هنا قبل أن يراها المحرّك: فمتى وجدها مملوءةً حَسَب
`invoiced_until` صحيحاً من أول ترقية.
"""


def migrate(cr, version):
    cr.execute("""
        ALTER TABLE account_move
          ADD COLUMN IF NOT EXISTS fleet_rental_date_from date,
          ADD COLUMN IF NOT EXISTS fleet_rental_date_to   date
    """)
    # المدةُ تُنسب إلى آخر فاتورةٍ للعقد: هي وحدها التي يُشتقّ منها
    # الحدُّ الأعلى، وما قبلها لا يُغيّر `max`. ولا نُلفّق بدايةً لا
    # نعرفها - يبقى "أجرةٌ من" فارغاً في الفواتير القديمة وحدها.
    cr.execute("""
        UPDATE account_move m
           SET fleet_rental_date_to = c.invoiced_until
          FROM fleet_rental_contract c
         WHERE m.fleet_rental_contract_id = c.id
           AND c.invoiced_until IS NOT NULL
           AND m.fleet_rental_date_to IS NULL
           AND m.id = (SELECT max(m2.id) FROM account_move m2
                        WHERE m2.fleet_rental_contract_id = c.id)
    """)
