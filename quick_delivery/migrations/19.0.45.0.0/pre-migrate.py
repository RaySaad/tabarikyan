# -*- coding: utf-8 -*-
"""رموز الجلسات تُحفظ بصمةً لا نصّاً.

يُعاد تسمية العمود ويُستبدل كلُّ رمزٍ قائم ببصمته في مكانه - قبل أن
تُحمَّل الحقول. فلا يخرج مندوبٌ واحد من التطبيق بسبب هذه الرفعة:
جوالُه يُرسل الرمز نفسه، والخادمُ يقارن بصمته.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 'quick_delivery_driver'
           AND column_name = 'session_token'
    """)
    if not cr.fetchone():
        return
    cr.execute('ALTER TABLE quick_delivery_driver '
               'DROP CONSTRAINT IF EXISTS '
               'quick_delivery_driver_session_token_uniq')
    cr.execute('ALTER TABLE quick_delivery_driver '
               'RENAME COLUMN session_token TO session_token_hash')
    cr.execute("""
        UPDATE quick_delivery_driver
           SET session_token_hash =
               encode(sha256(convert_to(session_token_hash, 'UTF8')), 'hex')
         WHERE session_token_hash IS NOT NULL AND session_token_hash != ''
    """)
    _logger.info('تطبيق المندوب: حُوّل %d رمز جلسة إلى بصمة.', cr.rowcount)
