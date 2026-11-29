# -*- coding: utf-8 -*-
"""إسقاط قيد "رقم هوية واحد إلى الأبد" قبل تحميل النموذج الجديد.

أودو يُسقط القيود المهجورة في نهاية الترقية، لكن الترتيب هنا يهمّ:
init() ينشئ الفهرس الجزئي الجديد **أثناء** الترقية، والقيد القديم ما
زال قائماً حينها - فأي طلب محوَّل يسقط قبل أن يصل أودو إلى التنظيف.
الإسقاط هنا يجعل الترقية قابلةً للتكرار بلا اعتماد على ذلك الترتيب.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("""
        ALTER TABLE recruitment_request
        DROP CONSTRAINT IF EXISTS recruitment_request_identification_uniq
    """)
    _logger.info('أُسقط قيد تفرّد رقم الهوية المطلق - حلّ محلّه فهرس '
                 'جزئي على الطلبات المفتوحة وحدها.')
