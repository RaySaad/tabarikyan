# -*- coding: utf-8 -*-
"""مسارات تطبيق مندوب المبيعات.

كل مسارٍ بعد الدخول يعمل على **صاحب رمز الجلسة وحده**، مشتقّاً من
الرمز لا من معرّفٍ يرسله الجوال: لا يقبل مسارٌ واحد معرّفَ مندوبٍ في
جسمه - وإلا كفى تغييرُ رقمٍ في الطلب لقراءة عملاء غيره.

والرسائل عربيةٌ حرفاً: التطبيق عربيٌّ وحده، والمسارات بلا مستخدم ولا
لغة، فلا ترجمةَ تمرّ بها.
"""
import functools
import json
import logging

import psycopg2

from odoo import fields, http
from odoo.http import Response, request

from ..models.rep_app import RepAppError

_logger = logging.getLogger(__name__)

APP_DIR = '/branch_sales_rep/static/src/rep_app'


def _json(data, status=200):
    return Response(json.dumps(data, ensure_ascii=False), status=status,
                    content_type='application/json;charset=utf-8')


def api_endpoint(func):
    """كل استثناءٍ يصير رداً JSON مفهوماً لا صفحةَ خطأ."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except RepAppError as error:
            payload = {'status': 'error', 'error': str(error)}
            if error.code:
                payload['code'] = error.code
            response = _json(payload, error.status)
            retry_after = getattr(error, 'retry_after', 0)
            if retry_after:
                response.headers['Retry-After'] = str(retry_after)
            return response
        except psycopg2.DatabaseError:
            # لا تُلتقط: أودو تُعيد المحاولة عند تعارض المعاملات وعند
            # مؤشّر القراءة فقط، وذلك بانتشار هذا الاستثناء.
            raise
        except Exception:
            _logger.exception('خطأ غير متوقع في تطبيق المندوب: %s',
                              func.__name__)
            return _json({'status': 'error',
                          'error': 'تعذّر تنفيذ الطلب. أعد المحاولة، وإن '
                                   'تكرّر فراجع المنسّق.'}, 500)
    return wrapper


def _throttle(scope, ident):
    allowed, retry_after = request.env[
        'branch.sales.rep.throttle'].sudo()._hit(scope, ident)
    if not allowed:
        error = RepAppError('طلباتٌ كثيرة متتالية. أعد المحاولة بعد %d ثانية.'
                            % retry_after, 429)
        error.retry_after = retry_after
        raise error


def _body():
    try:
        data = json.loads(request.httprequest.get_data(as_text=True) or '{}')
    except ValueError:
        raise RepAppError('بيانات الطلب غير صالحة.')
    if not isinstance(data, dict):
        raise RepAppError('بيانات الطلب غير صالحة.')
    return data


def _session_rep():
    header = request.httprequest.headers.get('Authorization', '')
    token = header.removeprefix('Bearer ').strip()
    rep = request.env['branch.sales.rep'].sudo()._from_session(token)
    if not rep:
        raise RepAppError('انتهت الجلسة - ادخل من جديد.', 401,
                          code='session_expired')
    _throttle('rep', 'rep-%s' % rep.id)
    return rep


def _asset_version():
    module = request.env['ir.module.module'].sudo().search(
        [('name', '=', 'branch_sales_rep')], limit=1)
    return (module.latest_version or module.installed_version
            or 'dev').replace(' ', '')


API = dict(type='http', auth='none', methods=['POST'], csrf=False,
           save_session=False, readonly=False)


class BranchSalesRepApp(http.Controller):

    # ------------------------------------------------------------------
    # هيكل التطبيق
    # ------------------------------------------------------------------
    @http.route(['/rep', '/rep/'], type='http', auth='public',
                website=False, readonly=True)
    def rep_app_shell(self, **kwargs):
        """صفحةٌ عامة خاليةٌ من أي بيان: الدخول ثم الـAPI يملآنها."""
        return request.render('branch_sales_rep.rep_app_template',
                              {'asset_version': _asset_version()})

    @http.route('/rep/manifest.json', type='http', auth='public',
                methods=['GET'], readonly=True)
    def rep_app_manifest(self, **kwargs):
        version = _asset_version()
        manifest = {
            'name': 'مندوب المبيعات',
            'short_name': 'المبيعات',
            'description': 'رفع طلبات البيع لعملاء المندوب',
            'lang': 'ar',
            'dir': 'rtl',
            'start_url': '/rep',
            'scope': '/rep',
            'display': 'standalone',
            'orientation': 'portrait',
            'background_color': '#134e4a',
            'theme_color': '#134e4a',
            'icons': [
                {'src': '%s/icon-192.png?v=%s' % (APP_DIR, version),
                 'sizes': '192x192', 'type': 'image/png'},
                {'src': '%s/icon-512.png?v=%s' % (APP_DIR, version),
                 'sizes': '512x512', 'type': 'image/png'},
            ],
        }
        return Response(json.dumps(manifest, ensure_ascii=False),
                        content_type='application/manifest+json;charset=utf-8')

    # ------------------------------------------------------------------
    # الدخول والخروج
    # ------------------------------------------------------------------
    @http.route('/api/v1/rep/login', **API)
    @api_endpoint
    def rep_login(self, **kwargs):
        _throttle('login', request.httprequest.remote_addr)
        data = _body()
        phone = str(data.get('phone') or '').strip()
        pin = str(data.get('pin') or '').strip()
        if not phone or not pin:
            raise RepAppError('أدخل رقم الجوال ورمز الدخول.')
        Rep = request.env['branch.sales.rep'].sudo()
        _throttle('login', 'phone-%s' % Rep._phone_key(phone))
        locked = Rep._login_lock_minutes(phone)
        if locked:
            raise RepAppError('الدخول مقفول بعد محاولاتٍ خاطئة. أعد المحاولة '
                              'بعد %d دقيقة أو راجع المنسّق.' % locked, 429)
        rep = Rep._authenticate(phone, pin)
        if not rep:
            # رسالةٌ واحدة للرقم الخاطئ وللرمز الخاطئ.
            raise RepAppError('رقم الجوال أو رمز الدخول غير صحيح.', 401)
        if not rep._can_use_app():
            raise RepAppError('حسابك غير مفعّل لتطبيق المبيعات. راجع '
                              'المنسّق.', 403)
        device = request.httprequest.headers.get('User-Agent', '')
        token = rep._open_session(device)
        return _json({
            'status': 'success',
            'token': token,
            'expires_at': fields.Datetime.to_string(rep.session_expiry),
            'name': rep.name,
        })

    @http.route('/api/v1/rep/logout', **API)
    @api_endpoint
    def rep_logout(self, **kwargs):
        _session_rep()._close_session()
        return _json({'status': 'success'})

    # ------------------------------------------------------------------
    # البيانات
    # ------------------------------------------------------------------
    @http.route('/api/v1/rep/home', **API)
    @api_endpoint
    def rep_home(self, **kwargs):
        rep = _session_rep()
        return _json({
            'status': 'success',
            'summary': rep._app_summary(),
            'orders': rep._app_orders(limit=10),
            'labels': rep._app_status_labels(),
        })

    @http.route('/api/v1/rep/customers', **API)
    @api_endpoint
    def rep_customers(self, **kwargs):
        rep = _session_rep()
        data = _body()
        return _json({'status': 'success',
                      'customers': rep._app_customers(data.get('query'))})

    @http.route('/api/v1/rep/customer/new', **API)
    @api_endpoint
    def rep_new_customer(self, **kwargs):
        rep = _session_rep()
        _throttle('customer', 'rep-%s' % rep.id)
        data = _body()
        with request.env.cr.savepoint():
            partner = rep._app_create_customer(
                name=str(data.get('name') or ''),
                phone=str(data.get('phone') or ''),
                city=str(data.get('city') or ''),
                vat=str(data.get('vat') or ''))
        return _json({'status': 'success',
                      'customer': rep._app_customer_payload(partner)})

    @http.route('/api/v1/rep/products', **API)
    @api_endpoint
    def rep_products(self, **kwargs):
        rep = _session_rep()
        data = _body()
        result = rep._app_products(data.get('query'),
                                   customer_id=data.get('customer_id'))
        result['status'] = 'success'
        return _json(result)

    @http.route('/api/v1/rep/orders', **API)
    @api_endpoint
    def rep_orders(self, **kwargs):
        rep = _session_rep()
        return _json({'status': 'success',
                      'orders': rep._app_orders(limit=50),
                      'labels': rep._app_status_labels()})

    @http.route('/api/v1/rep/order', **API)
    @api_endpoint
    def rep_submit_order(self, **kwargs):
        rep = _session_rep()
        _throttle('order', 'rep-%s' % rep.id)
        data = _body()
        # نقطةُ حفظ: الردُّ على الخطأ ردٌّ عادي، وأودو تُثبّت المعاملة
        # بعده - فأمرٌ نصفُه مكتوب كان سيبقى. الطلبُ كلُّه أو لا شيء.
        with request.env.cr.savepoint():
            order = rep._app_submit_order(
                customer_id=data.get('customer_id'),
                lines=data.get('lines'),
                note=str(data.get('note') or ''),
                ref=str(data.get('ref') or ''))
        return _json({
            'status': 'success',
            'order': rep._app_order_payload(order),
            'message': 'رُفع الطلب %s وهو الآن بانتظار مراجعة المنسّق.'
                       % order.name,
        })
