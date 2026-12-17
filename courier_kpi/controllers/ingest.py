# -*- coding: utf-8 -*-
"""مدخل الوكيل: يستقبل صفوف المنصة كما سحبها من بوابتها.

الوكيل يعمل على جهازٍ مسجّلٍ دخوله في البوابة، لأن بوابات مثل Keeta
توقّع طلباتها داخل المتصفح (حماية H5guard) فلا يصلها خادمٌ من الخارج.
فيسحب هو، ويرسل الخام هنا، وكل ما بعد ذلك في أودو.

    POST /courier_kpi/ingest
    Authorization: Bearer <رمز المنصة>
    {"kind": "staff" | "daily", "date": "2026-12-16", "rows": [...]}
    {"kind": "status", "state": "ok" | "login" | "error", "message": "..."}

الرمز يحدد المنصة: لا يُرسَل اسمها في الحمولة فيُزوَّر.
"""
import json
import logging

from odoo import http
from odoo.fields import Date
from odoo.http import Response, request

_logger = logging.getLogger(__name__)

MAX_BODY = 20 * 1024 * 1024
MAX_ROWS = 20000


def _reply(data, status=200):
    return Response(json.dumps(data, ensure_ascii=False), status=status,
                    content_type='application/json;charset=utf-8')


class CourierKpiIngest(http.Controller):

    @http.route('/courier_kpi/agent/poll', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    def agent_poll(self, **kwargs):
        """الوكيل يسأل كل دقيقة: هل طُلب تحديثٌ من زر أودو؟"""
        header = request.httprequest.headers.get('Authorization') or ''
        token = header[7:].strip() if header.lower().startswith('bearer ') \
            else ''
        platform = request.env['courier.kpi.platform'].sudo()._from_token(
            token)
        if not platform:
            return _reply({'ok': False, 'error': 'invalid token'}, 401)
        return _reply({'ok': True, 'sync': platform._agent_poll()})

    @http.route('/courier_kpi/ingest', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    def ingest(self, **kwargs):
        # الرمز قبل قراءة الحمولة: مجهولٌ لا يُشغّل محلّل JSON على 20 ميغا.
        header = request.httprequest.headers.get('Authorization') or ''
        token = header[7:].strip() if header.lower().startswith('bearer ') \
            else ''
        platform = request.env['courier.kpi.platform'].sudo()._from_token(
            token)
        if not platform:
            return _reply({'ok': False, 'error': 'invalid token'}, 401)
        length = request.httprequest.content_length or 0
        if length > MAX_BODY:
            return _reply({'ok': False, 'error': 'body too large'}, 413)
        try:
            data = json.loads(request.httprequest.get_data() or b'{}')
        except ValueError:
            return _reply({'ok': False, 'error': 'body is not JSON'}, 400)
        if not isinstance(data, dict):
            return _reply({'ok': False, 'error': 'body must be an object'},
                          400)
        kind = data.get('kind')
        rows = data.get('rows')
        if kind == 'status':
            # الوكيل يبلغ حاله: انتهت جلسة البوابة، أو خطأ، أو يعمل.
            state = data.get('state')
            if state not in ('ok', 'login', 'error'):
                return _reply({'ok': False, 'error': 'state must be "ok", '
                               '"login" or "error"'}, 400)
            platform._agent_report(state, str(data.get('message') or ''))
            return _reply({'ok': True})
        if kind not in ('staff', 'daily'):
            return _reply({'ok': False, 'error': 'kind must be "staff", '
                           '"daily" or "status"'}, 400)
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            return _reply({'ok': False, 'error': 'rows must be a list of at '
                           'most %d items' % MAX_ROWS}, 400)
        day = None
        if data.get('date'):
            try:
                day = Date.to_date(data['date'])
            except ValueError:
                return _reply({'ok': False, 'error': 'date must be '
                               'YYYY-MM-DD'}, 400)
        # المدخل بلا جلسة، والصلاحية هي الرمز نفسه: الدفعة تُنشأ بالمسؤول
        # في شركة المنصة.
        env = request.env(user=request.env.ref('base.user_root').id)
        platform = platform.with_env(env)
        batch = env['courier.kpi.batch']._receive(
            platform, kind, rows, 'agent', day=day,
            company=platform.company_id)
        platform._agent_report('ok')
        _logger.info('courier_kpi: %s batch %s from %s - %d rows, '
                     '%d errors', kind, batch.name, platform.code,
                     batch.row_count, batch.error_count)
        return _reply({
            'ok': True,
            'batch': batch.name,
            'state': batch.state,
            'created': batch.created_count,
            'updated': batch.updated_count,
            'errors': batch.error_count,
            # أول خطأ بنصّه: الوكيل يكتبه في سجله، فيُعرف السبب من مكانه.
            'first_error': (batch.log or '').splitlines()[0][:300]
            if batch.log else '',
        })
