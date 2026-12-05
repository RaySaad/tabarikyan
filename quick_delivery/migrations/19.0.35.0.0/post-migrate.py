# -*- coding: utf-8 -*-
"""الوساطةُ صفةٌ لا نوعُ حساب.

كان qd_account_kind يجعل الوسيطَ والتاجرَ متضادَّين، فمَن كان
وسيطاً لم يكن تاجراً - فاحتلّ الوسيطُ بطاقةَ تاجرٍ ونُسبت إليه
شحناتُ غيره. وصار علَمان مستقلّان.

ولا يُربط التجّارُ بوسيطهم هنا: الربطُ يحتاج معرِّفاً لكل تاجر
عند الوسيط، ولا يُخترع. فيُحوّل العَلم، ويُترك الربطُ لمن يعرفه -
ويُسجّل في السجل ما يلزم فعلُه.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("""
        SELECT column_name FROM information_schema.columns
         WHERE table_name = 'res_partner'
           AND column_name = 'qd_account_kind'
    """)
    if not cr.fetchone():
        return
    cr.execute("""
        UPDATE res_partner SET qd_is_broker = TRUE
         WHERE qd_account_kind = 'broker'
    """)
    moved = cr.rowcount
    # والحساب الذي كان "وسيطاً" يبقى عميلَ توصيلٍ كما كان:
    # إسقاطُ العَلم عنه يُسقط مفتاحَه وشحناتِه، ومن يُصلح
    # التسمية لا يُخرج حساباً من الخدمة.
    cr.execute("ALTER TABLE res_partner DROP COLUMN qd_account_kind")
    if moved:
        _logger.warning(
            'التوصيل: حُوّل %d حساب إلى عَلم "وسيط". وشحناتُه '
            'السابقة ما زالت منسوبةً إليه - اربط كلَّ تاجرٍ بوسيطه '
            'ومعرّفه عنده من بطاقة التاجر، فما يأتي بعد اليوم '
            'يُنسب لأهله.', moved)
