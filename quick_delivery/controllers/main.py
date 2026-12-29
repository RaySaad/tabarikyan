# -*- coding: utf-8 -*-
import functools
import json
import logging

import psycopg2

from odoo import http, fields, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request, Response
from odoo.tools import file_open

from ..models.custody import ScanError
from ..models.intake import MAX_BODY_BYTES
from ..models.service_level import ServiceLevelError
from ..models.warehouse import _blind_line_payload, _load_payload

_logger = logging.getLogger(__name__)

DISPATCHER_GROUP = 'quick_delivery.group_qd_dispatcher'

# حدودُ كتابة الموقع. الموقعُ يُستهلك في الإسناد والخريطة وحدهما،
# وكلاهما يحتمل دقيقةً من القِدَم.
PRESENCE_MOVE_METRES = 150
PRESENCE_MAX_AGE_SECONDS = 60

# مجلد تطبيق المندوب: صفحة واحدة عامة لا تحمل بياناً، والبيانات تأتي
# بعد الدخول عبر مسارات الـAPI بحاملِ رمز الجلسة.
DRIVER_APP_DIR = 'quick_delivery/static/src/driver_app'


# ترويساتُ كلِّ ردٍّ من الـAPI. البياناتُ هنا أسماءُ عملاء وعناوينُهم
# ومبالغُ عهدة: لا تُخزَّن في ذاكرة المتصفح ولا في وسيطٍ بالطريق، ولا
# يُخمِّن المتصفحُ نوعها فيُشغّلها، ولا تُسرَّب في ترويسة Referer.
API_SECURITY_HEADERS = [
    ('Cache-Control', 'no-store, max-age=0'),
    ('Pragma', 'no-cache'),
    ('X-Content-Type-Options', 'nosniff'),
    ('Referrer-Policy', 'no-referrer'),
]


def _transport_headers():
    """HSTS على الاتصال المشفَّر وحده: يُلزم المتصفح بـHTTPS سنةً كاملة.

    فلا تُفتح الصفحةُ على http في شبكة مقهى مزوَّرة ولو كتبها المندوب
    بيده. وعلى http (نسخةٌ محلية) لا تُرسل: هناك تعني إغلاق الباب.
    """
    httprequest = request.httprequest
    scheme = (httprequest.headers.get('X-Forwarded-Proto')
              or httprequest.scheme or '').lower()
    if scheme == 'https':
        return [('Strict-Transport-Security',
                 'max-age=31536000; includeSubDomains')]
    return []


def _json_response(data, status=200):
    return Response(
        json.dumps(data, ensure_ascii=False),
        status=status,
        content_type='application/json;charset=utf-8',
        headers=API_SECURITY_HEADERS + _transport_headers(),
    )


class BadRequest(Exception):
    """خطأ متوقع في طلب خارجي - يُترجم إلى رد JSON برمز حالة مناسب."""

    def __init__(self, message, status=400, code=None):
        super().__init__(message)
        self.status = status
        # رمزٌ يفهمه التطبيق بلا قراءة نص عربي: session_expired يُعيده
        # إلى شاشة الدخول بدل إظهار رسالة خطأ لا حلّ لها.
        self.code = code


def api_endpoint(func):
    """يحوّل كل استثناء إلى رد JSON مفهوم بدل صفحة خطأ 500.

    النسخة السابقة كانت تُرجع تتبّع كود بايثون كاملاً للعثيم/بندة عند
    أي حقل ناقص أو JSON معطوب (لا try حول json.loads، والحقول المطلوبة
    في النموذج تُخرج استثناءً غير ملتقط).
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except BadRequest as error:
            payload = {'status': 'error', 'error': str(error)}
            if error.code:
                payload['code'] = error.code
            response = _json_response(payload, error.status)
            retry_after = getattr(error, 'retry_after', 0)
            if retry_after:
                response.headers['Retry-After'] = str(retry_after)
            return response
        except (UserError, ValidationError) as error:
            payload = {'status': 'error',
                       'error': error.args[0] if error.args
                       else _('Invalid data')}
            # رمزُ الرفض يَعبُر وإن رُفع من عمق النموذج: حُرّاس
            # الباب (الفرع، صنف الخدمة) يُرفعون من create لا من
            # المسار، وبلا هذا السطر يصل الشريك نصٌّ عربي بلا رمزٍ
            # يُفرّق به بين علّةٍ في حمولته وعلّةٍ في جدولنا.
            code = getattr(error, 'qd_code', None)
            if code:
                payload['code'] = code
            return _json_response(payload, 400)
        except AccessError:
            return _json_response({'status': 'error',
                                   'error': 'Forbidden'}, 403)
        except psycopg2.DatabaseError:
            # لا نلتقط أخطاء قاعدة البيانات: أودو تبني عليها آليتها.
            # ReadOnlySqlTransaction تحديداً: المسارات بـauth='none'
            # تبدأ بمؤشّر قراءة فقط افتراضياً (http.py:947)، وأودو
            # تُعيد المحاولة بمؤشّر كتابة *عند انتشار* هذا الاستثناء
            # (http.py:2277). التقاطه كان يحوّل محاولة ناجحة إلى 500
            # دائم - وكذلك يُبطل إعادة المحاولة عند تعارض المعاملات
            # (SerializationFailure) ورسالة التكرار المفهومة
            # (IntegrityError).
            raise
        except Exception:
            # السجل يحمل التفصيل، والرد لا يحمله: لا نسرّب بنية النظام
            # لمن يستدعي الـAPI.
            _logger.exception('خطأ غير متوقع في %s', func.__name__)
            return _json_response({'status': 'error',
                                   'error': 'Internal error'}, 500)
    return wrapper


def _throttle(scope, ident):
    """يرفع 429 عند تجاوز الحدّ، مع ترويسة Retry-After.

    الترويسة ليست تجميلاً: أنظمة التجّار تقرأها فتهدأ، وبدونها
    تُعيد المحاولة فوراً فتُضاعف الضغط الذي نحاول تخفيفه.
    """
    allowed, retry_after = request.env[
        'quick.delivery.throttle'].sudo()._qd_hit(scope, ident)
    if not allowed:
        error = BadRequest(
            'تجاوزت حدّ عدد الطلبات. أعد المحاولة بعد %d ثانية.'
            % retry_after, 429)
        error.retry_after = retry_after
        raise error


def _body_json():
    try:
        raw = request.httprequest.get_data(as_text=True)
        data = json.loads(raw or '{}')
    except Exception:
        raise BadRequest('JSON غير صالح في جسم الطلب')
    if not isinstance(data, dict):
        raise BadRequest('جسم الطلب يجب أن يكون كائن JSON')
    return data


def _require(data, *names):
    missing = [name for name in names
               if data.get(name) in (None, '', [], {})]
    if missing:
        raise BadRequest('حقول مطلوبة ناقصة: %s' % ', '.join(missing))


def _coordinate(value, label, optional=False):
    """إحداثية من الحمولة. و optional لمن كَفَلها جدولُ الفروع.

    الكفالة لا التهاون: من أرسل كودَ فرعٍ مسجَّلٍ عندنا فإحداثيتُه
    في جدولنا أصحُّ من نسخةٍ يُعيد كتابتها في كل طرد. وإن لم يُطابق
    كودُه فرعاً رفَضه create باسم العلّة، فلا يَمرّ صفرٌ صامت.
    """
    if optional and value in (None, '', 0, 0.0, '0'):
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise BadRequest('قيمة %s ليست رقماً: %r' % (label, value))
    if not number:
        raise BadRequest('قيمة %s مفقودة - لا يمكن الإسناد بلا موقع' % label)
    return number


def _driver_asset_version():
    """إصدار الموديول، يُلحَق بعناوين ملفّات التطبيق لكسر التخزين.

    كان الرقم مكتوباً بيدٍ في القالب (`?v=12.0.0`). غُيّر app.js ثلاث
    مرات ولم يُحرَّك، فبقي العنوان نفسه وبقي المتصفح يُقدّم النسخة
    القديمة: صفحةٌ جديدة فيها أزرار، وجافاسكربت قديم لا يعرف أن
    يُظهرها. ربطُه بإصدار الموديول يُنهي هذا الصنف من الأعطال - من
    يُعدّل الملف يرفع الإصدار على كل حال.
    """
    module = request.env['ir.module.module'].sudo().search(
        [('name', '=', 'quick_delivery')], limit=1)
    return (module.latest_version or module.installed_version
            or 'dev').replace(' ', '')


def _optional_float(value):
    """رقمٌ قد لا يصل: التطبيق يُرسل الموقع إن توفّر فقط، وقيمة غير
    رقمية من عميل مزوَّر يجب ألّا تُخرج 500."""
    if value in (None, '', False):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _session_driver():
    """المندوب من رمز الجلسة في ترويسة Authorization.

    الرمز هنا جلسة تنتهي بعد وردية، لا رمزاً أبدياً كما كان: جوال
    مفقود يخرج من الخدمة بانتهاء الجلسة أو بزر "إنهاء الجلسات"،
    والمندوب المؤرشف يُرفض فوراً (search يستبعد المؤرشف).
    """
    header = request.httprequest.headers.get('Authorization', '')
    token = header.removeprefix('Bearer ').strip()
    if not token:
        raise BadRequest('الجلسة غير صالحة - يُرجى الدخول من جديد', 401,
                         code='session_expired')
    driver = request.env['quick.delivery.driver'].sudo(
    )._qd_driver_from_session(token)
    if not driver:
        raise BadRequest('انتهت الجلسة - يُرجى الدخول من جديد', 401,
                         code='session_expired')
    return driver


DEFAULT_IDLE_POLL_SECONDS = 30


def _idle_poll_seconds():
    """مدّةُ نداء المنتظر بلا عمل، من الإعدادات وبين حدّين.

    أقلُّ من ثمانٍ لا معنى له (هو نداءُ من معه طلب)، وأكثرُ من دقيقتين
    يجعل موقعه على الخريطة قديماً يُسنَد به طلبٌ من حيٍّ غادره.
    """
    raw = request.env['ir.config_parameter'].sudo().get_param(
        'quick_delivery.driver_idle_poll_seconds')
    try:
        value = int(raw) if raw else DEFAULT_IDLE_POLL_SECONDS
    except (TypeError, ValueError):
        value = DEFAULT_IDLE_POLL_SECONDS
    return max(8, min(120, value))


def _delivery_driver():
    """مندوبُ الجلسة إن كان يعمل في توصيل الشركة - وإلا رُفض.

    مندوبُ المنصّات لا يرى الطلبات ولا المسح في شاشته. لكن المسار عامّ
    والتطبيقُ عميلٌ لا يُوثق به: الرفضُ هنا لا في الشاشة وحدها.
    """
    driver = _session_driver()
    if driver._qd_is_platform():
        raise BadRequest('هذا الحساب لمندوب منصّات التوصيل - لا تصله طلبات '
                         'الشركة ولا طرودها ولا شرائحها.', 403,
                         code='platform_courier')
    return driver


def _order_of_driver(driver, order_id):
    order = request.env['quick.delivery.order'].sudo().browse(int(order_id))
    if not order.exists() or order.driver_id.id != driver.id:
        raise BadRequest('Forbidden', 403)
    return order


def _order_payload(order):
    remaining = 0
    if order.sla_deadline:
        remaining = max(0, int((order.sla_deadline
                                - fields.Datetime.now()).total_seconds()))
    return {
        'id': order.id,
        'tracking_number': order.name,
        'merchant_order_id': order.merchant_order_id,
        'client_name': order.client_id.name,
        'store_name': order.store_name,
        'store_lat': order.store_lat,
        'store_lng': order.store_lng,
        'customer_name': order.customer_name,
        'customer_phone': order.customer_phone,
        'customer_lat': order.customer_lat,
        'customer_lng': order.customer_lng,
        'address_notes': order.address_notes or '',
        'short_address': order.customer_short_address or '',
        'district': order.customer_district or '',
        'full_address': order.customer_full_address or '',
        'bags_count': order.bags_count,
        'cod_amount': order.cod_amount,
        # التطبيق يحتاج أن يعرف أن هذا طلب شريحة ليطلب رقمها عند
        # التسليم - وإلا رُفض الإغلاق ولم يفهم المندوب لماذا.
        'origin_type': order.origin_type,
        'needs_sim': order.origin_type == 'driver_stock',
        'sim_operator': order.sim_operator_id.name or '',
        'payment_method': order.payment_method,
        'state': order.state,
        # مهلةُ "لا يرد" عند هذا التاجر: التطبيق يقول للمندوب قبل
        # الضغط إن الطلب سيبقى معه أياماً لا أنه سيُغلق.
        'followup_days': ((order.qd_followup_days
                           or order.client_id.sudo().qd_no_answer_days)
                          if order._qd_followup_applies() else 0),
        'remaining_seconds': remaining,
        'accepted': bool(order.accepted_at),
        'accept_seconds_left': order._accept_seconds_left(),
    }


def _parcel_payload(order):
    """سطرٌ في قائمة "ما معي" - لا حمولة الطلب كاملة.

    مندوب المستودع يحمل عشرين طرفاً، وإرسال حمولة الطلب الكاملة لكل
    واحد منها كل ثماني ثوانٍ على شبكة جوال ترفٌ لا يُحتمل. القائمة
    تحتاج اسماً وحياً ومبلغاً، والتفصيل يأتي عند الاختيار.
    """
    return {
        'id': order.id,
        'tracking_number': order.name,
        'merchant_order_id': order.merchant_order_id,
        'customer_name': order.customer_name,
        'address_notes': order.address_notes or '',
        'district': order.customer_district or '',
        # الإحداثية في سطر الحمولة: التطبيق يرتّب الطرود بالأقرب
        # إليه، فطريق خمسةٍ وعشرين طرفاً لا يُرتَّب برقم السجل.
        'lat': order.customer_lat,
        'lng': order.customer_lng,
        'cod_amount': order.cod_amount,
        'state': order.state,
    }


def _wallet_payload(driver):
    return {
        'cod_custody': driver.cod_custody_balance,
        'today_orders': driver.today_delivered_count,
        'today_earnings': driver.today_earnings,
        'sim_custody': driver.sim_count,
    }


class QuickCommerceController(http.Controller):

    # ==================================================================
    # 1. استقبال الطلب من السوبرماركت (العثيم / بندة)
    # ==================================================================
    @http.route('/api/v1/qcommerce/orders', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def create_qcommerce_order(self, **kwargs):
        # الترتيب مقصود: المفتاحُ والحدّ أولاً، ثم الحمولة، ثم
        # نسبُ التاجر منها. وعكسُه يجعل محلِّل JSON يعمل لمجهولٍ
        # بلا حدّ - وهو انحدارٌ وقع حين جُمع الاستيثاق بالنسبة.
        sender = self._qd_sender()
        data = _body_json()
        client, broker = self._qd_owner(sender, data)
        store = data.get('store') or {}
        cust = data.get('customer') or {}
        pay = data.get('payment') or {}

        _require(data, 'order_id')
        # اسم الفرع يُفحص قبل العميل لا بعده: الترتيب هو ما يقرؤه
        # المُتَّصِل في رسالة الرفض، وحمولةٌ ناقصةٌ من طرفَيها ينبغي
        # أن تُسمّي أولَ ما ينقصها كما كانت تُسمّيه. أما قراءةُ
        # الإحداثيات فتبقى بعد فحص التكرار: إعادةُ إرسالِ طلبٍ قائم
        # تُجاب بـ200 ولو كانت حمولتها الثانية أردأ من الأولى.
        if not (store.get('store_code') or '').strip():
            _require(store, 'store_name')
        _require(cust, 'name', 'phone')

        merchant_order_id = str(data['order_id']).strip()
        Order = request.env['quick.delivery.order'].sudo()
        existing = Order.search([
            ('client_id', '=', client.id),
            ('merchant_order_id', '=', merchant_order_id),
        ], limit=1)
        if existing:
            payload = self._intake_result(existing)
            payload['message'] = 'Order already exists'
            return _json_response(payload, 200)

        method = str(pay.get('method') or 'PREPAID').upper()
        if method not in ('PREPAID', 'COD'):
            raise BadRequest('طريقة دفع غير معروفة: %s' % method)
        try:
            sla_minutes = int(data.get('sla_minutes') or 30)
        except (TypeError, ValueError):
            raise BadRequest('sla_minutes ليست رقماً')

        order = Order.create({
            'client_id': client.id,
            'broker_id': broker.id or False,
            'merchant_order_id': merchant_order_id,
            'sla_minutes': sla_minutes,
            **self._qd_service_vals(client, data, sla_minutes),
            **self._qd_store_vals(store),
            'customer_name': cust['name'],
            'customer_phone': cust['phone'],
            'customer_lat': _coordinate(cust.get('lat'), 'customer.lat'),
            'customer_lng': _coordinate(cust.get('lng'), 'customer.lng'),
            # الكود إن أُرسل، وإلا الاسم: شريكٌ بلا أكواد يُرسل الاسم
            # فيُطبَّع مُكبَّراً ويعمل - خيرٌ من رفض شحنته.
            'customer_city': cust.get('city') or '',
            'customer_city_code': cust.get('city_code') or cust.get('city'),
            'address_notes': cust.get('address_notes', ''),
            # العنوان الوطني: الإحداثية تكفي الخوارزمية ولا تكفي
            # الرجل الواقف في شارعٍ فيه عشرون مدخلاً.
            **Order._qd_address_vals(cust, 'api'),
            **Order._qd_address_vals(cust.get('address'), 'api'),
            'bags_count': int(data.get('bags_count') or 1),
            **self._qd_origin_vals(data),
            'payment_method': method,
            # مبلغ التحصيل للـCOD وحده: مبلغ على طلب مدفوع مسبقاً يعني
            # عهدة وهمية على المندوب.
            'cod_amount': (float(pay.get('cod_amount') or 0.0)
                           if method == 'COD' else 0.0),
        })

        return _json_response(self._intake_result(order), 201)

    # ==================================================================
    # 1-ب. إلغاء شحنة من نظام التاجر
    # ==================================================================
    # لم يكن ثمة نداء إلغاء: التاجر يُلغي عنده ولا سبيل لإخبارنا، فيذهب
    # المندوب إلى فرعٍ لطلبٍ أُلغي قبل نصف ساعة. والشريك الذي يختبر
    # ربطه يحتاجه أيضاً ليُنشئ ويُلغي بحرية.
    @http.route('/api/v1/qcommerce/orders/<string:order_ref>/cancel',
                type='http', auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def cancel_qcommerce_order(self, order_ref, **kwargs):
        # والإلغاءُ كالإنشاء: الوسيط يُلغي لتاجره، فيلزمه المعرّف.
        # وبلا هذا كان مفتاحُه يُردّ على كل إلغاء - يُنشئ ولا
        # يستطيع التراجع.
        sender = self._qd_sender()
        client, _broker = self._qd_owner(sender, _body_json())
        order = self._qd_find_order(client, order_ref)

        # إلغاء ما أُلغي نجاحٌ لا خطأ: إعادة المحاولة بعد انقطاع شبكة
        # لا ينبغي أن تُرجع خطأً يوقف نظام الشريك.
        if order.state == 'cancelled':
            return _json_response(self._qd_cancel_result(order), 200)
        if order.state in ('delivered', 'failed'):
            raise BadRequest(
                'الطلب %s أُغلق بالفعل (%s) - لا يُلغى بعد تنفيذه.'
                % (order.name, order.state), 409, code='already_closed')
        if order.state == 'picked_up':
            raise BadRequest(
                'البضاعة مع المندوب في الطريق: الإلغاء بعد الاستلام '
                'يحتاج إرجاعاً، فاتصل بغرفة العمليات.',
                409, code='already_picked_up')

        reason = str((_body_json().get('reason') or '')).strip()[:200]
        order.write({
            'state': 'cancelled',
            'failure_reason': 'cancelled_by_merchant',
            'failure_notes': reason or 'ألغاه التاجر عبر الـAPI',
        })
        return _json_response(self._qd_cancel_result(order), 200)

    def _qd_origin_vals(self, data):
        """مصدر البضاعة من حمولة التاجر.

        المستودع لا قيمة له هنا: يُرسَل كأي فرع بإحداثياته. والذي
        يحتاج تصريحاً هو ما لا فرع له - البضاعة مع المندوب.
        """
        origin = str(data.get('origin_type') or 'merchant').strip().lower()
        if origin != 'driver_stock':
            return {}
        code = data.get('sim_operator') or data.get('operator')
        operator = request.env['quick.delivery.sim.operator'].sudo()             ._qd_by_code(code)
        if not operator:
            raise BadRequest(
                'مشغّل غير معروف: %r - سجّله أولاً في المشغّلين.' % code,
                400, code='unknown_operator')
        return {'origin_type': 'driver_stock',
                'sim_operator_id': operator.id}

    def _qd_store_vals(self, store):
        """نقطة الاستلام من الحمولة - أو من جدول الفروع.

        من أرسل كودَ فرعٍ لم يُطالَب باسمٍ ولا إحداثية: الجدول عندنا
        موضعُ الحقيقة، وعشرون طرداً من فرعٍ واحد لا تحمل عشرين نسخةً
        من موقعه. وحلُّ الكود يجري في create - موضعٌ واحد تمرّ منه
        الطرق الثلاث جميعاً - فيُصحّح هذه القيم أو يرفض الطرد باسم
        العلّة.

        ومن لا كودَ له يُطالَب بالاسم والإحداثية كما كان أمس: لا
        يُفرَض جدولُ فروعٍ على تاجرٍ قائم ليلةَ النشر.
        """
        code = (store.get('store_code') or '').strip()
        if not code:
            _require(store, 'store_name')      # حارسٌ ثانٍ للوارد الداخلي
        return {
            'store_code': code,
            'store_name': store.get('store_name') or '',
            'store_lat': _coordinate(store.get('lat'), 'store.lat',
                                     optional=bool(code)),
            'store_lng': _coordinate(store.get('lng'), 'store.lng',
                                     optional=bool(code)),
            'store_city': store.get('city') or '',
            'store_city_code': store.get('city_code') or store.get('city'),
        }

    def _qd_service_vals(self, client, data, sla_minutes):
        """صنف الخدمة من الحمولة - أو رفضٌ على الباب.

        الرفض يُترجَم هنا من ValidationError إلى BadRequest برمزه:
        القاعدة تسكن في النموذج ليراها الوارد الداخلي أيضاً، والترجمة
        إلى لغة الـHTTP تسكن عند الباب.
        """
        # serviceLevel أيضاً: الوسطاء يكتبونها camelCase في وثائقهم،
        # ورفض شحنة على حرفٍ كبير ليس حراسةً بل عناد.
        code = data.get('service_level') or data.get('serviceLevel')
        Order = request.env['quick.delivery.order'].sudo()
        try:
            return Order._qd_service_vals(client, code, sla_minutes)
        except ServiceLevelError as error:
            raise BadRequest(str(error), 400, code=error.qd_code)

    # ------------------------------------------------------------------
    def _qd_sender(self):
        """حاملُ المفتاح - بالحدّ قبل البصمة.

        **ومفصولٌ عن نسبِ الطلب عمداً**: نسبُ التاجر يحتاج الحمولة
        (المعرِّف فيها لا في الترويسة)، وقراءةُ الحمولة قبل هذا
        تجعل المحلِّلَ يعمل لمجهولٍ بلا حدٍّ ولا مفتاح - وهو ما وقع
        حين جُمعا في دالةٍ واحدة.
        """
        api_key = (request.httprequest.headers.get('X-API-Key') or '').strip()
        if not api_key:
            raise BadRequest('Invalid API Key', 401)
        _throttle('orders', request.httprequest.remote_addr)
        sender = request.env['res.partner'].sudo()._qd_client_from_api_key(
            api_key)
        if not sender:
            raise BadRequest('Invalid API Key', 401)
        _throttle('orders', 'client-%s' % sender.id)
        return sender

    def _qd_owner(self, sender, data):
        """(التاجر، الوسيط) من المُرسِل وحمولته."""
        if not sender.qd_is_broker:
            # تاجرٌ يُرسل بمفتاحه: المُرسِلُ هو المالك كما كان.
            return sender, sender.browse()
        Partner = request.env['res.partner'].sudo()
        ref = Partner._qd_merchant_ref_in(data)
        merchant = Partner._qd_merchant_of_broker(sender, ref) if ref else None
        if merchant:
            return merchant, sender

        # **الحمولة تُحفظ قبل الرفض**: المعرِّف لا يُعرف قبل أول
        # طلبٍ حقيقيّ، ووثيقةُ الشريك تقول 'merchantId' ونظامُه
        # يُرسل 'store_ref' - والفرقُ لا يُكتشف إلا من حمولةٍ وصلت.
        self._qd_capture_broker_call(sender, ref)
        if not ref:
            raise BadRequest(
                'merchant_ref is required: this key belongs to a broker '
                'sending on behalf of several merchants. The payload was '
                'stored for mapping.', 400, code='merchant_ref_required')
        # ويُفرّق الجوابان: "لم تُرسل معرّفاً" علّةٌ في حمولته،
        # و"معرّفٌ لا أعرفه" علّةٌ في جدولنا.
        raise BadRequest(
            'Unknown merchant_ref for this broker: %s' % ref, 404,
            code='unknown_merchant')

    def _qd_capture_broker_call(self, broker, ref):
        """يحفظ نداءَ الوسيط الذي تعذّر نسبُ تاجرِه.

        فيُفتح "الوارد من التجّار"، ويُقرأ الجسمُ كما وصل، ويُنسخ
        المعرِّفُ منه إلى بطاقة التاجر. ثم تُعاد المحاولة وتمضي.
        """
        Inbox = request.env['quick.delivery.inbox'].sudo()
        try:
            captured = Inbox._qd_capture(
                broker, 'broker',
                request.httprequest.get_data(as_text=True),
                Inbox._qd_safe_headers(request.httprequest.headers),
                request.httprequest.remote_addr)
            if captured:
                captured.write({
                    'state': 'failed',
                    'error': ('وسيط "%s": تعذّر نسبُ التاجر. '
                              'المعرّف المُرسل: %s'
                              % (broker.name, ref or '(لم يُرسل)')),
                })
        except Exception:
            # حفظُ الحمولة خدمةٌ لا شرط: فشلُه لا يُغيّر جوابَ
            # الـAPI ولا يُخفي سببَ الرفض عن الشريك.
            _logger.exception('تعذّر حفظ نداء الوسيط %s', broker.name)

    def _qd_find_order(self, client, order_ref):
        """برقم التاجر أولاً ثم برقم التتبّع - أيّهما كان بيده.

        والبحث محصورٌ بعميل المفتاح دائماً: بدونه يُلغي تاجرٌ طلب تاجرٍ
        آخر بتخمين رقم.
        """
        ref = (order_ref or '').strip()
        Order = request.env['quick.delivery.order'].sudo()
        order = Order.search([('client_id', '=', client.id),
                              ('merchant_order_id', '=', ref)], limit=1)
        if not order:
            order = Order.search([('client_id', '=', client.id),
                                  ('name', '=', ref)], limit=1)
        if not order:
            raise BadRequest('لا يوجد طلب بهذا الرقم: %s' % ref, 404,
                             code='not_found')
        return order

    def _qd_cancel_result(self, order):
        return {
            'status': 'success',
            'tracking_number': order.name,
            'order_id': order.merchant_order_id,
            'state': order.state,
        }

    # ==================================================================
    # 1-ج. مسار الاستقبال الخاص بكل تاجر
    # ==================================================================
    @http.route('/api/v1/intake/<string:code>', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def merchant_intake(self, code, **kwargs):
        """يستقبل بصيغة التاجر، لا بصيغتنا.

        المواصفة تأتي من العثيم وبندة لا منّا. وهذا المسار يُحفظ فيه
        النداء **كما وصل** قبل أي محاولة فهم: نكتب المُحوّل من نداء
        حقيقي لا من وثيقة، وما التُقط قبل كتابته يُعاد تحويله بزر.

        الرمز في الرابط سرّ بذاته (جزء عشوائي)، فالمسار غير مُخمَّن.
        """
        Inbox = request.env['quick.delivery.inbox'].sudo()
        client = request.env['res.partner'].sudo().search([
            ('qd_intake_code', '=', code),
            ('is_qcommerce_client', '=', True),
        ], limit=1)
        if not client:
            raise BadRequest('Unknown endpoint', 404)
        _throttle('intake', 'client-%s' % client.id)

        length = request.httprequest.content_length or 0
        if length > MAX_BODY_BYTES:
            raise BadRequest(
                'جسم الطلب أكبر من الحدّ (%d بايت)' % MAX_BODY_BYTES, 413)
        raw_body = request.httprequest.get_data(as_text=True)

        if not client.qd_capture_mode:
            # وضع الإنتاج: صارم. قبول طلب لا نفهمه يعني طلباً لن يصل
            # أحداً والتاجر يظنّه مقبولاً.
            try:
                data = json.loads(raw_body or '')
            except Exception:
                raise BadRequest('JSON غير صالح في جسم الطلب')
            if not isinstance(data, dict):
                raise BadRequest('جسم الطلب يجب أن يكون كائن JSON')
            instruction = Inbox._qd_map_payload(client, data)
            order, note, created = Inbox._qd_apply(client, instruction)
            if not order:
                # حدث لا يخصّ الطلبات: مقبولٌ ومفهوم، لا خطأ.
                return _json_response({'status': 'ignored', 'note': note}, 202)
            payload = self._intake_result(order)
            payload['note'] = note
            return _json_response(payload, 201 if created else 200)

        # وضع الالتقاط: يُحفظ أولاً، ثم يُحاول الفهم - فلا يضيع نداء
        # ولو كانت صيغته مجهولة تماماً.
        record = Inbox._qd_capture(
            client, code, raw_body,
            Inbox._qd_safe_headers(request.httprequest.headers.items()),
            request.httprequest.remote_addr)
        if not record:
            raise BadRequest('بلغ هذا التاجر سقف الالتقاط', 429)

        order = record._qd_try_map()
        payload = {'status': 'accepted', 'intake_id': record.id}
        if order:
            payload.update(self._intake_result(order))
        else:
            payload['note'] = ('استُلم وحُفظ - بانتظار مُحوّل الصيغة. '
                               'لن يضيع، ويُعاد تحويله لاحقاً.')
        return _json_response(payload, 202)

    def _intake_result(self, order):
        return {
            'status': 'success',
            'tracking_number': order.name,
            # الرمز يُسلَّم هنا مرة واحدة ليعرضه التاجر لعميله - وأُزيل
            # من إبلاغات تغيير الحالة.
            'delivery_otp': order.delivery_otp,
            # ورابط التتبع: يضعه التاجر في رسالته لعميله، فيصل الرمز
            # إلى صاحبه بدل أن يبقى في سجلات التاجر.
            'tracking_url': order.tracking_url,
            'assigned_driver': order.driver_id.name or 'searching',
            'state': order.state,
            # الصنف المقبول يُردّ صريحاً: الشريك يرسل INSTANT ويرى أننا
            # قرأناها كذلك. وبلا هذا الصدى لا يُكتشف سوء الفهم إلا من
            # شكوى عميل - أو لا يُكتشف.
            'service_level': order.service_level_id.code or '',
            # كالصنف: صدى الفرع الذي حُلَّ من كوده. والوسيط يُرسل عن
            # متاجرَ كثيرة، فيرى بأيّها فُهم طردُه قبل أن يذهب
            # المندوب إلى الفرع الخطأ.
            'store_code': order.store_code or '',
            'fulfilment': 'warehouse' if order.is_warehouse else 'dispatch',
        }

    # ==================================================================
    # 2. غرفة العمليات
    # ==================================================================
    @http.route('/api/v1/qcommerce/dashboard', type='jsonrpc', auth='user',
                readonly=True)
    def get_dashboard_data(self, client_id=None):
        """غرفة العمليات - كلها أو لسوبرماركت واحد.

        بلا client_id تُرجع العرض العام كما كانت. ومعه تُرشَّح
        **الطلبات** وحدها: المندوب مشترك بين العثيم وبندة في نفس
        الوردية، فإخفاء من يعمل لغيرها يُفقد رؤية الطاقة المتاحة -
        وهي نصف فائدة الخريطة، إذ منها يُسنَد يدوياً. يبقى الجميع
        ظاهرين، ومن هو في مهمة لشركة أخرى يُعلَّم بذلك.
        """
        if not request.env.user.has_group(DISPATCHER_GROUP):
            raise AccessError(_('The ops room is limited to the delivery '
                                'team.'))

        Order = request.env['quick.delivery.order'].sudo()
        client = request.env['res.partner'].sudo().browse(int(client_id)) \
            if client_id else request.env['res.partner'].browse()
        if client_id and (not client.exists()
                          or not client.is_qcommerce_client):
            raise BadRequest('سوبرماركت غير معروف', 404)

        # العرض العام بلا التجريبي: شحنةٌ وهمية على الخريطة تُربك
        # المرسِل. وفتح بطاقة الشريك نفسه يُظهر اختباره كاملاً.
        scope = ([('client_id', '=', client.id)] if client
                 else [('is_sandbox', '=', False)])
        active_orders = Order.search(
            [('state', 'in', Order.OPEN_STATES)] + scope)
        now = fields.Datetime.now()

        orders_list = []
        for order in active_orders:
            remaining_sec = int((order.sla_deadline - now).total_seconds()) \
                if order.sla_deadline else 0
            waiting = order.qd_awaiting_customer
            orders_list.append({
                'id': order.id,
                'name': order.name,
                'merchant_order_id': order.merchant_order_id,
                'client_name': order.client_id.name,
                'store_name': order.store_name,
                'store_lat': order.store_lat,
                'store_lng': order.store_lng,
                'customer_name': order.customer_name,
                'customer_lat': order.customer_lat,
                'customer_lng': order.customer_lng,
                'driver_id': order.driver_id.id or False,
                'driver_name': order.driver_id.name or 'بانتظار مندوب!',
                'state': order.state,
                'cod_amount': order.cod_amount,
                'remaining_minutes': round(remaining_sec / 60, 1),
                # المنتظرُ ردَّ عميله لا يُعدّ بالدقائق: مهلتُه أيام.
                # والعاجلُ فيه يومٌ فاته المندوب بلا اتصال.
                'is_urgent': (order.qd_followup_missed if waiting
                              else remaining_sec < 600),
                'awaiting_customer': waiting,
                'followup_label': order.qd_followup_label or '',
                'followup_missed': order.qd_followup_missed,
            })

        drivers = request.env['quick.delivery.driver'].sudo().search([])
        # لمن يعمل كل مندوب الآن: نداء واحد لكل الطلبات الحيّة، لا
        # استعلام لكل مندوب.
        busy_for = {}
        for order in Order.search([('state', 'in', Order.OPEN_STATES),
                                   ('qd_awaiting_customer', '=', False),
                                   ('driver_id', '!=', False)]):
            busy_for.setdefault(order.driver_id.id, order.client_id)
        drivers_list = []
        for driver in drivers:
            engaged = busy_for.get(driver.id)
            drivers_list.append({
                'id': driver.id,
                'name': driver.name,
                'status': driver.driver_status,
                'lat': driver.current_lat,
                'lng': driver.current_lng,
                'cod_balance': driver.cod_custody_balance,
                'today_orders': driver.today_delivered_count,
                'busy_for': engaged.name if engaged else '',
                # في مهمة لشركة أخرى: يظهر باهتاً على الخريطة، فتُرى
                # الطاقة ولا يختلط عمل الشركات.
                'busy_for_other': bool(client and engaged
                                       and engaged.id != client.id),
            })

        day_start = Order._day_start_utc_for_env()
        today_delivered = Order.search([
            ('state', '=', 'delivered'),
            ('delivered_at', '>=', day_start),
        ] + scope)
        total_cod_today = sum(today_delivered.filtered(
            lambda rec: rec.payment_method == 'COD').mapped('cod_amount'))

        return {
            # اسم الشركة المختارة ليعرف المستخدم ما ينظر إليه، وقائمة
            # الشركات للتنقّل بلا رجوع.
            'scope': {
                'client_id': client.id or False,
                'client_name': client.name or '',
                'clients': [{'id': rec.id, 'name': rec.name} for rec in
                            request.env['res.partner'].sudo().search(
                                [('is_qcommerce_client', '=', True)],
                                order='name')],
            },
            'kpis': {
                'active_count': len(active_orders),
                'unassigned_count': len(active_orders.filtered(
                    lambda rec: rec.state == 'searching_driver')),
                'online_drivers': len(drivers.filtered(
                    lambda drv: drv.driver_status == 'online')),
                'busy_drivers': len(drivers.filtered(
                    lambda drv: drv.driver_status == 'busy')),
                'delivered_today': len(today_delivered),
                'total_cod_today': total_cod_today,
            },
            'orders': orders_list,
            'drivers': drivers_list,
        }

    @http.route('/api/v1/qcommerce/manual_assign', type='jsonrpc',
                auth='user')
    def manual_assign_driver(self, order_id, driver_id):
        if not request.env.user.has_group(DISPATCHER_GROUP):
            raise AccessError(_('Dispatch is limited to the delivery team.'))

        order = request.env['quick.delivery.order'].sudo().browse(
            int(order_id))
        driver = request.env['quick.delivery.driver'].sudo().browse(
            int(driver_id))
        if not order.exists() or not driver.exists():
            return {'status': 'error', 'error': 'Not found'}
        if not driver.active:
            return {'status': 'error', 'error': 'هذا المندوب موقوف'}
        if order.state not in ('searching_driver', 'driver_assigned'):
            return {'status': 'error',
                    'error': 'لا يمكن تغيير المندوب بعد استلام الطلب'}

        try:
            # write() يحرّر المندوب السابق ويتحقّق من الانتقال.
            # والإسناد اليدوي تجاوزٌ مقصود: يرفع علامة "يحتاج غرفة
            # العمليات" ويعتبر الطلب مقبولاً - من أسنده إنسانٌ يعرف
            # ما يفعل، فلا يُسحب منه بعد دقيقة.
            order.write({
                'driver_id': driver.id,
                'state': 'driver_assigned',
                'needs_attention': False,
                'accepted_at': fields.Datetime.now(),
            })
            driver.write({'driver_status': 'busy'})
        except (UserError, ValidationError) as error:
            return {'status': 'error',
                    'error': error.args[0] if error.args else 'خطأ'}
        return {'status': 'success'}

    # ==================================================================
    # 2-ب. صفحة تتبع العميل النهائي
    # ==================================================================
    # الحارس الوحيد هو الرمز في الرابط. لا رقم تتبع متسلسل: QCK-2026-
    # 000047 يُخمَّن، فيقرأ أي أحد رمز تسليم أي طلب ويستلم بدل صاحبه.
    TRACK_STEPS = (
        ('جارٍ تجهيز طلبك', 'نبحث عن أقرب مندوب إليك'),
        ('تم تعيين مندوب', 'في طريقه إلى الفرع'),
        ('المندوب في الفرع', 'يستلم طلبك الآن'),
        ('في الطريق إليك', 'أبقِ جوالك قريباً'),
        ('تم التسليم', ''),
    )

    def _tracked_order(self, token):
        token = (token or '').strip()
        if len(token) < 16:
            # رمز قصير = محاولة تخمين، لا رابط حقيقي. لا نبحث أصلاً.
            return request.env['quick.delivery.order'].browse()
        return request.env['quick.delivery.order'].sudo().search(
            [('tracking_token', '=', token)], limit=1)

    @http.route('/track/<string:token>', type='http', auth='public',
                website=False, readonly=True)
    def public_tracking_page(self, token, **kwargs):
        order = self._tracked_order(token)
        if not order:
            return request.render('quick_delivery.tracking_missing_template',
                                  {}, status=404)
        data = order._public_tracking_data()

        steps = []
        for index, (title, note) in enumerate(self.TRACK_STEPS):
            if data['state'] in ('failed', 'cancelled'):
                css = 'is-done' if index < data['step'] else ''
            elif data['is_delivered'] or index < data['step']:
                css = 'is-done'
            elif index == data['step']:
                css = 'is-current'
            else:
                css = ''
            steps.append({'title': title, 'note': note, 'cls': css})

        status_class = 'tk-card tk-status'
        if data['state'] in ('failed', 'cancelled'):
            status_class += ' tk-status--failed'
        elif data['is_delivered']:
            status_class += ' tk-status--done'
        elif data['is_open'] and not data['remaining_seconds']:
            status_class += ' tk-status--late'

        return request.render('quick_delivery.tracking_page_template', {
            'd': data, 'steps': steps, 'token': token,
            'status_class': status_class,
        })

    @http.route('/api/v1/track/<string:token>', type='http', auth='public',
                methods=['GET'], csrf=False, save_session=False,
                readonly=True)
    @api_endpoint
    def public_tracking_data(self, token, **kwargs):
        order = self._tracked_order(token)
        if not order:
            raise BadRequest('Not found', 404)
        return _json_response(order._public_tracking_data())

    # ==================================================================
    # 3. تطبيق المندوب - ويب مستقل (PWA)
    # ==================================================================
    @http.route(['/driver', '/driver/'], type='http', auth='public',
                website=False, readonly=True)
    def driver_app_shell(self, **kwargs):
        """هيكل التطبيق - عامٌّ وخالٍ من أي بيان.

        لا auth='user': المندوب ليس مستخدم أودو. والصفحة نفسها لا تحمل
        اسماً ولا طلباً - الدخول ثم الـAPI يملآنها، فلا يُسرَّب شيء لمن
        يفتح الرابط.
        """
        # الصفحةُ لا تُعرض داخل إطار موقعٍ آخر (فخُّ النقر)، والكاميرا
        # والموقع لها وحدها لا لإطارٍ مضمَّن.
        return request.render('quick_delivery.driver_app_template',
                              {'asset_version': _driver_asset_version()},
                              headers=[
                                  ('X-Frame-Options', 'DENY'),
                                  ('Content-Security-Policy',
                                   "frame-ancestors 'none'"),
                                  ('X-Content-Type-Options', 'nosniff'),
                                  ('Referrer-Policy', 'no-referrer'),
                                  ('Permissions-Policy',
                                   'camera=(self), geolocation=(self), '
                                   'microphone=()'),
                              ] + _transport_headers())

    @http.route('/driver/manifest.json', type='http', auth='public',
                methods=['GET'], readonly=True)
    def driver_app_manifest(self, **kwargs):
        """ملف التعريف الذي يجعله تطبيقاً مُثبَّتاً على الشاشة الرئيسية."""
        version = _driver_asset_version()
        icon_dir = '/quick_delivery/static/src/driver_app'
        manifest = {
            'name': 'تباري كيان',
            # هذا ما يظهر تحت الأيقونة على الشاشة الرئيسية. الأجهزة
            # تقتصّ ما زاد على اثني عشر محرفاً تقريباً، فليكن قصيراً.
            'short_name': 'تباري كيان',
            'description': 'تطبيق مندوب التوصيل - استلام وتسليم '
                           'وإثبات تسليم',
            'lang': 'ar',
            'dir': 'rtl',
            'start_url': '/driver',
            'scope': '/driver',
            'display': 'standalone',
            'orientation': 'portrait',
            'background_color': '#0f172a',
            'theme_color': '#0f172a',
            # رقم النسخة على العناوين: الأيقونة تُخزَّن في المتصفح،
            # فتغييرها بلا تغيير العنوان يُبقي القديمة ظاهرة.
            'icons': [
                {'src': '%s/icon-192.png?v=%s' % (icon_dir, version),
                 'sizes': '192x192', 'type': 'image/png'},
                {'src': '%s/icon-512.png?v=%s' % (icon_dir, version),
                 'sizes': '512x512', 'type': 'image/png'},
                {'src': '%s/icon-512.png?v=%s' % (icon_dir, version),
                 'sizes': '512x512', 'type': 'image/png',
                 'purpose': 'maskable'},
            ],
        }
        return Response(
            json.dumps(manifest, ensure_ascii=False),
            content_type='application/manifest+json;charset=utf-8')

    @http.route('/driver/sw.js', type='http', auth='public', methods=['GET'],
                readonly=True)
    def driver_app_service_worker(self, **kwargs):
        """العامل الخدمي يُخدَم من هنا لا من static.

        السبب ترويسة Service-Worker-Allowed: ملفٌ داخل /static نطاقه
        /static فلا يتحكم بـ/driver. وهذا ما يجعل التطبيق يفتح على شبكة
        متقطعة بدل صفحة "لا يوجد اتصال".
        """
        with file_open('%s/sw.js' % DRIVER_APP_DIR, 'r') as handle:
            content = handle.read()
        # اسم الذاكرة يحمل إصدار الموديول: فيُستبدل المخزون كلّه عند كل
        # رفعة بلا أن يتذكّر أحد تحريك رقم بيده.
        content = content.replace('__QD_VERSION__', _driver_asset_version())
        return Response(content, content_type='text/javascript;charset=utf-8',
                        headers=[('Service-Worker-Allowed', '/driver'),
                                 ('Cache-Control', 'no-cache')])

    # ------------------------------------------------------------------
    # مسارات الـAPI لتطبيق المندوب
    # ------------------------------------------------------------------
    @http.route('/api/v1/driver/login', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_login(self, **kwargs):
        """جوال + رمز سري ← رمز جلسة.

        الرمز السري مُعمّى في قاعدة البيانات، والمحاولات الفاشلة تُقفل
        الحساب: أربعة إلى ستة أرقام تُخمَّن في دقائق بلا قفل.
        """
        # حدّان: على العنوان وعلى الرقم. القفل بعد خمس محاولات يحمي
        # مندوباً بعينه، وهذا يحمي من تجريب رقم سرّي واحد على ألف رقم -
        # ولا يُحتسب فشلٌ على رقم غير مسجَّل أصلاً.
        _throttle('login', request.httprequest.remote_addr)
        data = _body_json()
        phone = str(data.get('phone') or '').strip()
        pin = str(data.get('pin') or '').strip()
        if not phone or not pin:
            raise BadRequest('يُرجى إدخال رقم الجوال ورمز الدخول', 400)
        _throttle('login', 'phone-%s' % request.env[
            'quick.delivery.driver'].sudo()._phone_key(phone))

        Driver = request.env['quick.delivery.driver'].sudo()
        locked_minutes = Driver._qd_login_lock_minutes(phone)
        if locked_minutes:
            raise BadRequest(
                'الدخول مقفول بعد محاولات خاطئة - أعد المحاولة بعد %d دقيقة '
                'أو راجع غرفة العمليات.' % locked_minutes, 429)

        driver = Driver._qd_authenticate(phone, pin)
        if not driver:
            # رسالة واحدة للرقم الخاطئ وللرمز الخاطئ: التمييز يُفشي من
            # هو مندوب ومن ليس.
            raise BadRequest('رقم الجوال أو رمز الدخول غير صحيح', 401)

        device = request.httprequest.headers.get('User-Agent', '')
        token = driver._qd_open_session(device)
        return _json_response({
            'status': 'success',
            'token': token,
            'expires_at': fields.Datetime.to_string(driver.session_expiry),
            'driver': {
                'id': driver.id,
                'name': driver.name,
                'status': driver.driver_status,
                'kind': driver.driver_kind,
                'work': driver._qd_work_payload(),
            },
        })

    @http.route('/api/v1/driver/logout', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_logout(self, **kwargs):
        driver = _session_driver()
        # الخروج من التطبيق انصرافٌ أيضاً - إلا إن كان عليه طلب حيّ،
        # فحالته تبقى "في مهمة" حتى يُغلق.
        if not driver._qd_has_open_order():
            driver.sudo().write({'driver_status': 'offline'})
        driver._qd_close_session()
        return _json_response({'status': 'success'})

    @http.route('/api/v1/driver/state', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_state(self, **kwargs):
        """نداء واحد: يُحدِّث الموقع والحالة، ويُعيد الطلب والمحفظة.

        النسخة السابقة كانت أربعة مسارات (ping، active-order، وزوج
        jsonrpc للويب) - أي رحلات متعددة على شبكة الجوال كل ثماني ثوان.
        """
        driver = _session_driver()
        _throttle('driver', 'driver-%s' % driver.id)
        data = _body_json()
        # نصٌّ مكان الرقم من تطبيقٍ قديم أو عميل مزوَّر لا يُخرج 500:
        # الطرف المختار تفضيلُ عرضٍ لا صلاحية - وتجاهلُه أسلم من
        # إسقاط النداء كلّه.
        try:
            focus_id = int(data.get('order_id') or 0) or None
        except (TypeError, ValueError):
            focus_id = None
        return _json_response(self._driver_state(
            driver, data.get('lat'), data.get('lng'),
            data.get('set_status'), focus_id=focus_id))

    @http.route('/api/v1/driver/order/<int:order_id>/accept',
                type='http', auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def driver_accept_order(self, order_id, **kwargs):
        """تأكيد أخذ الطلب - يوقف عدّاد السحب."""
        driver = _delivery_driver()
        order = _order_of_driver(driver, order_id)
        order._qd_accept(driver)
        return _json_response(self._driver_state(driver))

    @http.route('/api/v1/driver/order/<int:order_id>/decline',
                type='http', auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def driver_decline_order(self, order_id, **kwargs):
        """ردّ الطلب صراحةً.

        الرفض أصدق من الصمت: يُحرّر الطلب فوراً لمندوب آخر بدل
        انتظار المهلة كاملةً.
        """
        driver = _delivery_driver()
        order = _order_of_driver(driver, order_id)
        data = _body_json()
        order._qd_decline(driver, (data.get('reason') or '')[:200])
        _logger.info('ردّ المندوب %s (id=%s) الطلب %s: %s',
                     driver.name, driver.id, order.name,
                     data.get('reason') or '(بلا سبب)')
        # لا يُعاد البحث هنا: المجدول يلتقطه خلال دقيقة، وإعادة
        # الإسناد داخل نداء المندوب قد تُعيده إليه إن كان الوحيد.
        return _json_response(self._driver_state(driver))

    @http.route('/api/v1/driver/push/key', type='http', auth='none',
                methods=['GET'], csrf=False, save_session=False,
                readonly=True)
    @api_endpoint
    def driver_push_key(self, **kwargs):
        """المفتاح العام لـVAPID - عامٌّ بطبيعته، فلا جلسة له.

        التطبيق يحتاجه قبل الاشتراك، والاشتراك يسبق تسجيل الدخول
        أحياناً (يُسأل الإذن أول فتح).
        """
        return _json_response({
            'public_key': request.env['quick.delivery.push.config'].sudo(
            )._vapid_public(),
        })

    @http.route('/api/v1/driver/push/subscribe', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_push_subscribe(self, **kwargs):
        """يربط جهاز المندوب بحسابه.

        الاشتراك من المتصفح يُعرَّف بنقطة الدفع وحدها، ومن يملك الجلسة
        هو صاحبها - فلا يُقبل تسجيل جهاز باسم مندوب آخر.
        """
        driver = _session_driver()
        _throttle('driver', 'push-%s' % driver.id)
        data = _body_json()
        keys = data.get('keys') or {}
        device = request.env['quick.delivery.push.subscription'].sudo(
        )._register_device(
            driver,
            data.get('endpoint'),
            keys.get('p256dh'),
            keys.get('auth'),
            request.httprequest.headers.get('User-Agent', ''),
        )
        return _json_response({'status': 'subscribed', 'device_id': device.id})

    @http.route('/api/v1/driver/push/unsubscribe', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_push_unsubscribe(self, **kwargs):
        driver = _session_driver()
        data = _body_json()
        endpoint = (data.get('endpoint') or '').strip()
        devices = request.env['quick.delivery.push.subscription'].sudo(
        ).search([('driver_id', '=', driver.id),
                  ('endpoint', '=', endpoint)])
        devices.unlink()
        return _json_response({'status': 'unsubscribed'})

    # ================================================================
    # الحمولة بالعدد: مستودعٌ لا نحمل عن شحناته شيئاً
    # ================================================================
    _BLIND_STATUS = {
        'not_warehouse_driver': 403,
        'not_blind_store': 403,
        'load_open': 409,
        'load_closed': 409,
        'already_scanned': 409,
        'with_another_driver': 409,
        'too_far': 403,
        'empty_code': 400,
        'bad_outcome': 400,
        'not_blind_line': 400,
        'not_in_load': 404,
        'already_returned': 409,
        'return_needs_scan': 400,
    }

    def _blind_refusal(self, error):
        return BadRequest(str(error),
                          self._BLIND_STATUS.get(error.qd_code, 400),
                          code=error.qd_code)

    @http.route('/api/v1/driver/warehouses', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=True)
    @api_endpoint
    def driver_warehouses(self, **kwargs):
        """المستودعات التي يُؤخذ منها بالعدد، الأقربُ أولاً.

        والمسافة تُرسل ليختار بعينه لا بالاسم: "مستودع العثيم" قد
        يكون اسمَ ثلاثةٍ في ثلاث مدن، واختيارُ الخطأ يُعلّق حمولةً
        على تاجرٍ لم يُسلّم شيئاً.
        """
        driver = _delivery_driver()
        data = _body_json()
        lat = _optional_float(data.get('lat'))
        lng = _optional_float(data.get('lng'))
        stores = request.env['quick.delivery.store'].sudo().search(
            [('load_mode', '=', 'by_driver_blind')])
        Order = request.env['quick.delivery.order'].sudo()
        rows = []
        for store in stores:
            distance = None
            if lat is not None and lng is not None:
                distance = int(round(Order._haversine(
                    lat, lng, store.lat, store.lng) * 1000))
            rows.append({'id': store.id, 'name': store.display_name,
                         'city': store.city or '', 'distance_m': distance})
        rows.sort(key=lambda row: (row['distance_m'] is None,
                                   row['distance_m'] or 0))
        return _json_response({'status': 'success', 'warehouses': rows})

    @http.route('/api/v1/driver/blind/open', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_blind_open(self, **kwargs):
        """يفتح حمولةَ عدٍّ على مستودعٍ اختاره المندوب."""
        driver = _delivery_driver()
        _throttle('driver', 'blind-open-%s' % driver.id)
        data = _body_json()
        store_id = data.get('store_id')
        try:
            store_id = int(store_id)
        except (TypeError, ValueError):
            raise BadRequest(_('Choose the warehouse.'), 400,
                             code='store_required')
        store = request.env['quick.delivery.store'].sudo().browse(store_id)
        if not store.exists():
            raise BadRequest(_('Unknown warehouse.'), 404,
                             code='unknown_store')
        try:
            load = request.env['quick.delivery.load'].sudo(
            )._qd_open_blind_load(
                driver, store,
                lat=_optional_float(data.get('lat')),
                lng=_optional_float(data.get('lng')),
                accuracy=_optional_float(data.get('accuracy')),
                fix_age=_optional_float(data.get('fix_age')))
        except ScanError as error:
            raise self._blind_refusal(error)
        payload = {'status': 'success',
                   'message': _('Load %(load)s opened from %(store)s. Scan '
                                'the parcels you are taking.')
                   % {'load': load.name,
                      'store': store.display_name}}
        payload.update(self._driver_state(driver))
        return _json_response(payload)

    @http.route('/api/v1/driver/blind/outcome', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_blind_outcome(self, **kwargs):
        """إقرارُ المندوب عن طرفٍ بعينه: سُلّم أو رجع للمستودع."""
        driver = _delivery_driver()
        _throttle('driver', 'blind-outcome-%s' % driver.id)
        data = _body_json()
        try:
            line_id = int(data.get('line_id'))
        except (TypeError, ValueError):
            raise BadRequest(_('Unknown line.'), 400, code='bad_line')
        line = request.env['quick.delivery.load.line'].sudo().browse(line_id)
        # سطرُ غيره لا يُغلق من جواله: الحمولة لمندوبٍ بعينه.
        if not line.exists() or line.load_id.driver_id != driver:
            raise BadRequest(_('This line is not in your load.'), 403,
                             code='not_your_line')
        # الإرجاع لا يُقبل بضغطة: جردٌ يلزمه الكرتون في اليد عند
        # المستودع. وبابٌ ثانٍ بلا حارس المسافة يُفرّغ الحارسَ الأول
        # من معناه.
        if (data.get('outcome') or '') == 'returned':
            raise BadRequest(_('A return is recorded by scanning the '
                               'parcel barcode at the warehouse, not by a '
                               'tap.'), 400, code='return_needs_scan')
        try:
            line.action_qd_set_outcome(
                data.get('outcome'),
                lat=_optional_float(data.get('lat')),
                lng=_optional_float(data.get('lng')))
        except ScanError as error:
            raise self._blind_refusal(error)
        payload = {'status': 'success',
                   'message': _('%s delivered.') % line.parcel_code
                   if line.outcome == 'delivered'
                   else _('%s returned to the warehouse.') % line.parcel_code}
        payload.update(self._driver_state(driver))
        return _json_response(payload)

    # مسحٌ واحد لكل شيء: رقم الشحنة (رقمنا أو رقم التاجر) أو رقم
    # الشريحة. والمندوب لا يختار النوع - يمسح والخادم يعرف.
    _SCAN_STATUS = {
        'empty_code': 400,
        'unknown_code': 404,
        'not_your_shipment': 403,
        'not_warehouse_driver': 403,
        'too_far': 403,
        'claim_limit': 409,
    }

    @http.route('/api/v1/driver/scan', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_scan(self, **kwargs):
        """يُطابق الرمز على عهدة هذا المندوب، ويستلم إن كان عند الفرع.

        الاستلام في نداء المسح نفسه مقصود: شبكة الجوال في مواقف
        السوبرماركت رديئة، ونداءان (امسح ثم استلم) يعني نصف استلام
        حين ينقطع الثاني. والمسح وحده لا يُغيّر شيئاً إن لم تكن
        الشحنة جاهزة للاستلام، فمسحُ التحقّق آمن.
        """
        driver = _delivery_driver()
        _throttle('driver', 'scan-%s' % driver.id)
        data = _body_json()
        Order = request.env['quick.delivery.order'].sudo()
        Load = request.env['quick.delivery.load'].sudo()

        # حمولةُ عدٍّ مفتوحة تُحوّل معنى المسح كلَّه: الرموزُ هناك لم
        # نرَها قبل أن تُمسح، فلا "غير معروف" في مستودعٍ لا نحمل عن
        # شحناته شيئاً. ويبقى ما في عهدته أسبقَ - فلو مسح طرفاً
        # مُسجَّلاً بيده أُجيب عنه لا عن حمولة العدّ.
        blind = Load._qd_find_blind_load(driver)
        if blind and (data.get('mode') or '') == 'return':
            # جردُ الراجع: مسارٌ مستقلٌّ لا يمرّ بما في عهدته ولا
            # بالأخذ. فالوضعُ صريحٌ من التطبيق عمداً - ولو استُنتج
            # من "أهذا الرمز في الحمولة؟" لصارت المسحةُ المكرّرة
            # أثناء التحميل إرجاعاً صامتاً، فيُقرّ بإرجاع ما في يده.
            try:
                line = blind.action_return_blind(
                    data.get('code'),
                    lat=_optional_float(data.get('lat')),
                    lng=_optional_float(data.get('lng')),
                    accuracy=_optional_float(data.get('accuracy')),
                    fix_age=_optional_float(data.get('fix_age')))
            except ScanError as error:
                raise self._blind_refusal(error)
            payload = {'status': 'success', 'kind': 'blind_return',
                       'code': line.parcel_code,
                       'message': _('%s returned to the warehouse.')
                                  % line.parcel_code}
            payload.update(self._driver_state(driver))
            return _json_response(payload)

        if blind:
            held = Order._qd_scan_held(driver, data.get('code'))
            if not held:
                try:
                    line = blind.action_take_blind(
                        data.get('code'),
                        lat=_optional_float(data.get('lat')),
                        lng=_optional_float(data.get('lng')),
                        accuracy=_optional_float(data.get('accuracy')),
                        fix_age=_optional_float(data.get('fix_age')))
                except ScanError as error:
                    raise self._blind_refusal(error)
                blind.invalidate_recordset()
                payload = {
                    'status': 'success', 'kind': 'blind', 'took': True,
                    'code': line.parcel_code,
                    'message': _('You claimed %(code)s. You hold %(count)s '
                                 'parcels.')
                    % {'code': line.parcel_code,
                       'count': blind.missing_count},
                }
                payload.update(self._driver_state(driver))
                return _json_response(payload)

        try:
            match = Order._qd_scan(driver, data.get('code'))
        except ScanError as error:
            raise BadRequest(str(error),
                             self._SCAN_STATUS.get(error.qd_code, 400),
                             code=error.qd_code)

        took = False
        record = match['record']
        if match['kind'] == 'claim':
            # الأخذ بمسحة: الطرفُ حرٌّ في مستودعٍ لا أمينَ لنا فيه،
            # والمسحةُ تُسنده وتستلمه وتفتح له حمولةَ اليوم. والموقع
            # يُفحص هنا لا في البحث - فمَن يأخذ من بيته يأخذ الأقرب
            # إليه ويترك البعيد لمن يصل المستودع.
            try:
                line = record._qd_claim(
                    driver, code=(data.get('code') or '')[:64],
                    lat=_optional_float(data.get('lat')),
                    lng=_optional_float(data.get('lng')),
                    accuracy=_optional_float(data.get('accuracy')),
                    fix_age=_optional_float(data.get('fix_age')))
            except ScanError as error:
                raise BadRequest(str(error),
                                 self._SCAN_STATUS.get(error.qd_code, 400),
                                 code=error.qd_code)
            record.sudo().custody_scan_code = (data.get('code') or '')[:64]
            payload = record._qd_claim_payload(line)
            payload['status'] = 'success'
            payload.update(self._driver_state(driver, focus_id=record.id))
            return _json_response(payload)

        if match['kind'] == 'order' and record.state == 'arrived_at_store':
            # الطريق المعتاد نفسه: حارس المسافة والسجل والإبلاغ - لا
            # كتابةُ حالةٍ مباشرة تتخطّى ما يحرس الضغطة اليدوية.
            self._apply_driver_state(
                driver, record, 'picked_up',
                lat=_optional_float(data.get('lat')),
                lng=_optional_float(data.get('lng')),
                accuracy=_optional_float(data.get('accuracy')),
                fix_age=_optional_float(data.get('fix_age')))
            record.sudo().custody_scan_code = (data.get('code') or '')[:64]
            took = True

        payload = Order._qd_scan_payload(match['kind'], record, took)
        payload['status'] = 'success'
        payload.update(self._driver_state(driver))
        return _json_response(payload)

    @http.route('/api/v1/driver/order/<int:order_id>/status', type='http',
                auth='none', methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_update_status(self, order_id, **kwargs):
        driver = _delivery_driver()
        data = _body_json()
        order = _order_of_driver(driver, order_id)
        followup = self._apply_driver_state(
            driver, order, data.get('state'), data.get('otp_code'),
            data.get('photo_base64'), data.get('failure_reason'),
            data.get('failure_notes'),
            sim_serial=data.get('sim_serial'),
            recipient_id=data.get('recipient_id'),
            lat=_optional_float(data.get('lat')),
            lng=_optional_float(data.get('lng')),
            accuracy=_optional_float(data.get('accuracy')),
            fix_age=_optional_float(data.get('fix_age')))
        return _json_response({'status': 'success', 'state': order.state,
                               'followup': followup or None,
                               'wallet': _wallet_payload(driver)})

    @http.route('/api/v1/driver/order/<int:order_id>/resume', type='http',
                auth='none', methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_resume_order(self, order_id, **kwargs):
        """العميل ردّ: يعود الطلب من قائمة الانتظار إلى شاشة التسليم."""
        driver = _delivery_driver()
        order = _order_of_driver(driver, order_id)
        try:
            order._qd_resume_followup(driver)
        except UserError as error:
            raise BadRequest(str(error), 409, code='not_waiting')
        return _json_response(self._driver_state(driver, focus_id=order.id))

    # ------------------------------------------------------------------
    # منطق مشترك
    # ------------------------------------------------------------------
    def _qd_presence_needs_write(self, driver, lat, lng):
        """أيستحقّ هذا الموقعُ كتابةً في قاعدة البيانات؟

        الموقعُ المخزَّن يُستهلك في **موضعين لا ثالث لهما**: ترتيبُ
        أقرب مندوب عند الإسناد، وخريطةُ غرفة العمليات. وكلاهما
        يحتمل دقيقةً من القِدَم - نطاقُ الإسناد بالكيلومترات، وعينُ
        الموظّف تنظر على مهل.

        **وحارسُ المسافة لا يقرؤه أصلاً**: يأخذ الإحداثيات من جسم
        الطلب لحظةَ الضغط. فالموقعُ القديم لا يُفسد إثباتَ وصولٍ ولا
        تسليم - وهذه هي الحقيقة التي تجعل التخفيف مأموناً.

        وكان كلُّ نبضةٍ تكتب: سبعٌ ونصف في الدقيقة لكل مندوب، وأكثرُ
        مندوبيك **واقفون ينتظرون** - فتُكتب الإحداثيةُ نفسها سبع
        مرات.
        """
        # أولُ موقع يُكتب دائماً: نطاقُ المرشّحين يشترط
        # current_lat != 0، فمن لا موقعَ له لا يُسنَد إليه شيء أبداً.
        if not driver.current_lat or not driver.current_lng:
            return True
        if not driver.last_ping:
            return True
        age = (fields.Datetime.now() - driver.last_ping).total_seconds()
        # نبضةُ حياةٍ كل دقيقة ولو لم يتحرّك: من وقف ساعةً كان يظهر
        # في غرفة العمليات بوقتِ نبضةٍ عمرها ساعة - فيبدو منقطعاً
        # وهو عامل.
        if age >= PRESENCE_MAX_AGE_SECONDS:
            return True
        if lat is None or lng is None:
            return False
        moved = self._qd_presence_move(driver, lat, lng)
        return moved is None or moved >= PRESENCE_MOVE_METRES

    def _qd_presence_move(self, driver, lat, lng):
        try:
            new_lat = _coordinate(lat, 'lat')
            new_lng = _coordinate(lng, 'lng')
        except BadRequest:
            return None
        Order = request.env['quick.delivery.order']
        return Order._haversine(driver.current_lat, driver.current_lng,
                                new_lat, new_lng) * 1000

    def _write_driver_presence(self, driver, lat=None, lng=None,
                               set_status=None):
        if driver._qd_is_platform():
            # لا وردية عندنا ولا إسناد: موقعُه لا يُسأل عنه ولا يُحفظ،
            # فلا سببَ لتتبّع رجلٍ يعمل لمنصّةٍ أخرى.
            if set_status == 'online':
                raise BadRequest('حسابك لمندوب منصّات التوصيل - لا وردية '
                                 'لطلبات الشركة عليه.', 403,
                                 code='platform_courier')
            lat = lng = None
            set_status = None
        # تغييرُ الحالة يُكتب دائماً: هو سببُ النداء لا أثرُه.
        if set_status is None and not self._qd_presence_needs_write(
                driver, lat, lng):
            return
        vals = {'last_ping': fields.Datetime.now()}
        if lat is not None and lng is not None:
            vals['current_lat'] = _coordinate(lat, 'lat')
            vals['current_lng'] = _coordinate(lng, 'lng')
        if set_status is not None:
            # الحالة من الطلب كانت تُكتب كما وصلت: قيمة غير موجودة في
            # القائمة تُخرج خطأ 500، و"busy" من التطبيق تُفسد التوزيع.
            if set_status not in ('online', 'offline'):
                raise BadRequest('حالة مندوب غير مسموحة: %r' % set_status)
            if set_status == 'offline' and driver._qd_has_open_order():
                raise BadRequest('لا يمكن الانصراف وعليك طلب لم يُغلق بعد')
            # بدء وردية ومعه طلب حيّ (عاد من انقطاع، أو فتح التطبيق على
            # جهاز آخر) يعني "في مهمة" لا "متاح": الإسناد كان يتجنّبه
            # بالقفل، لكن غرفة العمليات كانت تراه شاغراً في العدّاد
            # والخريطة فتنتظر منه ما لا يستطيع.
            if set_status == 'online' and driver._qd_has_open_order():
                vals['driver_status'] = 'busy'
            else:
                vals['driver_status'] = set_status
        driver.sudo().write(vals)

    def _driver_state(self, driver, lat=None, lng=None, set_status=None,
                      focus_id=None):
        self._write_driver_presence(driver, lat, lng, set_status)
        Order = request.env['quick.delivery.order'].sudo()
        Load = request.env['quick.delivery.load'].sudo()
        warehouse = driver.work_parcels
        blind = (Load._qd_find_blind_load(driver) if warehouse
                 else Load.browse())
        # كلّها لا واحدة: مندوب المستودع يحمل حمولة. و limit=1 كانت
        # تُعطيه طرفاً واحداً عشوائياً من عشرين، فلا يستطيع إغلاق
        # البقية أصلاً.
        # المنتظرُ ردَّ عميله في قائمته الخاصة، لا طلباً حالياً: وإلا
        # صار هو "الطلب" على الشاشة أياماً ويُحجب ما يُسند بعده.
        orders = Order.search([
            ('driver_id', '=', driver.id),
            ('state', 'in', ('driver_assigned', 'arrived_at_store',
                             'picked_up')),
            ('qd_awaiting_customer', '=', False),
        ], order='id')
        order = orders.browse()
        if focus_id:
            order = orders.filtered(lambda rec: rec.id == focus_id)[:1]
        if not order:
            order = orders[:1]
        payload = {
            'status': 'success',
            'has_order': bool(order),
            'driver_name': driver.name,
            'driver_lang': driver.app_lang,
            'driver_status': driver.driver_status,
            'wallet': _wallet_payload(driver),
            # النوع يصل التطبيق: مندوب المستودع لا ينتظر "أقرب طلب"
            # أبداً - هو خارج الإسناد التلقائي أصلاً، فنصُّ الانتظار
            # عنده كذبٌ يجعله يقف ساعةً ينتظر ما لن يأتي.
            'driver_kind': driver.driver_kind,
            'work': driver._qd_work_payload(),
            # كم ينتظر التطبيقُ بين نداءين وهو بلا عمل - والإشعارُ يوقظه.
            'poll_idle_seconds': _idle_poll_seconds(),
            # القائمة لمندوب المستودع ولو حمل طرفاً واحداً: حمولتُه
            # قائمةٌ بطبعها. ومندوب الفوري لا يراها إلا إن اجتمع
            # عليه أكثر من طرف.
            'parcels': ([_parcel_payload(rec) for rec in orders]
                        if (len(orders) > 1
                            or driver.work_parcels) else []),
            # حمولةُ اليوم التي يأخذ فيها بنفسه، إن فُتحت. والتطبيق
            # يحتاجها ليقول "معك ١٢ من حمولة QDL-0003" - فالرجل الذي
            # لا يرى عدَّ ما أخذه يعدُّه بيده على الكرتون.
            'load': _load_payload(Load._qd_find_driver_load(driver)
                                  if warehouse else Load.browse()),
            # حمولةُ العدّ وما بقي في يده منها: لا عنوانَ ولا عميل -
            # رمزٌ وزرّان. وهذا كلُّ ما نملك عن هذه الطرود.
            'blind_load': _load_payload(blind),
            'blind_lines': [_blind_line_payload(line) for line
                            in blind.line_ids.filtered(
                                lambda rec: rec.outcome == 'open')],
            'blind_done': [_blind_line_payload(line) for line
                           in blind.line_ids.filtered(
                               lambda rec: rec.outcome != 'open')[-20:]],
            'followups': [rec._qd_followup_payload()
                          for rec in driver._qd_followup_orders()],
        }
        if order:
            payload['order'] = _order_payload(order)
            # أول ظهور للطلب على جواله: هذه لحظة "علم به" التي نقيس
            # بها زمن وصول الإشعار. تُكتب مرة واحدة لا في كل استطلاع.
            order._mark_seen_by_driver()
        return payload

    def _apply_driver_state(self, driver, order, new_state, otp_code=None,
                            photo_base64=None, failure_reason=None,
                            failure_notes=None, sim_serial=None,
                            recipient_id=None, lat=None, lng=None,
                            accuracy=None, fix_age=None):
        """آلة الحالات في النموذج هي الحاكم - لا نص الطلب.

        والسجل هنا هو أثر المراجعة: المندوب ليس مستخدم أودو، فلا
        create_uid ولا write_uid يحمل اسمه. كل انتقال يُسجَّل باسمه
        ورقمه وعنوانه.
        """
        _logger.info(
            'تطبيق المندوب: %s (id=%s) ← الطلب %s: %s ← %s [IP %s]',
            driver.name, driver.id, order.name, new_state, order.state,
            request.httprequest.remote_addr)
        # الفحص قبل التنفيذ: المنع بعد كتابة الحالة يترك الطلب مغلقاً
        # ورسالة الخطأ ظاهرة - وهو أسوأ من الاثنين.
        distance = order._qd_check_location(new_state, lat=lat, lng=lng,
                                            accuracy=accuracy,
                                            fix_age=fix_age)
        if new_state == 'delivered':
            order.action_mark_delivered(otp_code=otp_code,
                                        photo_base64=photo_base64,
                                        sim_serial=sim_serial,
                                        recipient_id=recipient_id)
        elif new_state == 'failed':
            # "لا يرد" عند تاجرٍ يُمهِل: محاولةٌ تُسجَّل لا إغلاق.
            if (failure_reason == 'customer_no_answer'
                    and order._qd_followup_applies()):
                return order._qd_log_no_answer(driver, lat=lat, lng=lng,
                                               note=failure_notes)
            order.action_mark_failed(failure_reason=failure_reason,
                                     failure_notes=failure_notes)
        elif new_state in ('arrived_at_store', 'picked_up'):
            order.write({'state': new_state})
        else:
            raise BadRequest('حالة غير مسموحة من تطبيق المندوب: %r'
                             % new_state)
        order._qd_record_distance(new_state, distance)
