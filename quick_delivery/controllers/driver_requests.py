# -*- coding: utf-8 -*-
"""مسارات «طلباتي» في تطبيق المندوب.

كلُّ مسارٍ هنا يعمل على طلبات **صاحب رمز الجلسة وحده**: المُعرّف في
العنوان يُطابَق على مالكه قبل أي قراءة، فتغييرُ رقمٍ في الطلب لا يفتح
طلبَ مندوبٍ آخر ولا ملفَّه.
"""
import base64
from urllib.parse import quote

from odoo import http
from odoo.http import request, Response

from .main import (API_SECURITY_HEADERS, BadRequest, _body_json,
                   _json_response, _session_driver, _throttle,
                   _transport_headers, api_endpoint)

# ملفُّ الردّ كشفٌ أو خطاب: صفحاتٌ معدودة. وما فوق هذا خطأُ رفعٍ لا
# يُسحب على شبكة جوّال.
MAX_FILE_BYTES = 10 * 1024 * 1024


def _driver_env(driver, data):
    """البيئةُ بلغة شاشته الآن: رسالةُ الرفض تصله بلغته.

    التطبيقُ يُرسل لغته الحالية لأن المندوب يبدّلها بزرٍّ على جهازه ولا
    يُكتب ذلك في سجلّه. والعربيةُ أيُّ رمزٍ عربيٍّ مفعَّل - ar_001 على
    الخادم، وقد لا تكون مفعّلةً أصلاً على نسخةٍ محلية.
    """
    wanted = data.get('lang') if data.get('lang') in ('ar', 'en') \
        else driver.app_lang
    code = 'en_US'
    if wanted == 'ar':
        arabic = request.env['res.lang'].sudo().search(
            [('code', '=like', 'ar%'), ('active', '=', True)], limit=1)
        code = arabic.code or 'en_US'
    request.update_context(lang=code)
    return request.env['quick.delivery.driver.request'].sudo()


def _request_of_driver(Request, driver, request_id):
    record = Request.browse(int(request_id)).exists()
    if not record or record.driver_id.id != driver.id:
        raise BadRequest('Forbidden', 403)
    return record


class QuickDeliveryDriverRequests(http.Controller):

    @http.route('/api/v1/driver/requests', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_requests(self, **kwargs):
        """سجلُّ طلباته وأنواعُ ما يرفعه من هنا.

        readonly=False رغم أنه لا يكتب: عدّادُ حدّ المعدّل يكتب.
        """
        driver = _session_driver()
        _throttle('driver', 'requests-%s' % driver.id)
        Request = _driver_env(driver, _body_json())
        # الأحدثُ أولاً من كلّ المصادر معاً: سلفةُ اليوم فوق شكوى الأمس.
        items = sorted(Request._qd_app_items(driver),
                       key=lambda item: item.get('submitted_at') or '',
                       reverse=True)
        return _json_response({
            'status': 'success',
            'types': Request._qd_app_types(driver),
            'requests': items,
        })

    @http.route('/api/v1/driver/requests/new', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_request_new(self, **kwargs):
        driver = _session_driver()
        # حدُّ الدخول الضيّق لا حدُّ الاستطلاع: كلُّ نداءٍ هنا سجلٌّ في
        # صندوق موظّف، وحلقةٌ معطوبة تملؤه في دقيقة.
        _throttle('login', 'request-new-%s' % driver.id)
        data = _body_json()
        Request = _driver_env(driver, data)
        record = Request._qd_create_from_app(driver, data)
        return _json_response({'status': 'success',
                               'request': record._qd_payload()})

    @http.route('/api/v1/driver/requests/<int:request_id>/cancel',
                type='http', auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def driver_request_cancel(self, request_id, **kwargs):
        driver = _session_driver()
        _throttle('driver', 'requests-%s' % driver.id)
        Request = _driver_env(driver, _body_json())
        record = _request_of_driver(Request, driver, request_id)
        record._qd_cancel_by_driver()
        return _json_response({'status': 'success',
                               'request': record._qd_payload()})

    @http.route('/api/v1/driver/requests/<int:request_id>/file',
                type='http', auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def driver_request_file(self, request_id, **kwargs):
        """الملفُّ بحامل الجلسة لا برابطٍ عامّ: كشفُ حسابٍ برابطٍ
        يُنسخ ويُرسل يقرؤه كلُّ من وصله الرابط."""
        driver = _session_driver()
        _throttle('driver', 'requests-%s' % driver.id)
        Request = _driver_env(driver, _body_json())
        record = _request_of_driver(Request, driver, request_id)
        if record.state != 'done' or not record.response_file:
            raise BadRequest('No file on this request', 404)
        content = base64.b64decode(record.response_file)
        if len(content) > MAX_FILE_BYTES:
            raise BadRequest('File too large', 413)
        return Response(content, status=200, headers=[
            ('Content-Type', 'application/octet-stream'),
            ('Content-Disposition', _disposition(record)),
        ] + API_SECURITY_HEADERS + _transport_headers())


def _disposition(record):
    """اسمُ الملف في الترويسة: ASCII للقديم، وUTF-8 لمن يفهمه.

    "كشف ديسمبر.pdf" تُنزع عربيّتُه فيبقى ".pdf" - اسمٌ بلا اسم. فالجذعُ
    الفارغ يُستبدل برقم الطلب ويُبقى الامتداد، والاسمُ العربيُّ الأصليّ
    يُرسل أيضاً في filename* (RFC 6266) لمتصفّحٍ يقرؤه.
    """
    original = (record.response_filename or '').replace('"', '').strip()
    stem, dot, ext = original.rpartition('.')
    if not dot:
        stem, ext = original, ''

    def ascii_only(text):
        return text.encode('ascii', 'ignore').decode()

    ascii_stem = ascii_only(stem).strip(' ._-')
    ascii_ext = ascii_only(ext).strip()
    fallback = (ascii_stem or record.name) + (
        '.%s' % ascii_ext if ascii_ext else '')
    value = 'attachment; filename="%s"' % fallback
    if original and original != fallback:
        value += "; filename*=UTF-8''%s" % quote(original)
    return value
