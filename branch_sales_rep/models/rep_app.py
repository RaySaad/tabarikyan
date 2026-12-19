# -*- coding: utf-8 -*-
"""ما يفعله المندوب من جواله: عملاؤه، الأصناف بأسعارها، رفعُ طلب، سجلُّه.

**المندوب يطلب ولا يعتمد** - كالسلفة في تطبيق التوصيل. الطلب يُنشأ عرضَ
سعرٍ مسودّةً في شركة المندوب، والمنسّق في المكتب يراجعه ويؤكّده ويفوتره.

**ولا شيء يُقبل من الجوال إلا ما يختاره المندوب:** المعرِّفُ من رمز
الجلسة لا من جسم الطلب، والعميلُ يُفحص أنه من عملائه، والصنفُ أنه
قابلٌ للبيع في شركته، والسعرُ يحسبه أودو من قائمة أسعار العميل - ولا
يُرسَل سعرٌ من الجوال أصلاً. والخصمُ وحده يُقبل، ضمن حدٍّ يضعه المدير.

**والبيئة:** المسارات بلا مستخدم (auth='none')، و`sudo()` يرفع الصلاحية
ولا يُعطي شركة: فتُبنى البيئة بالمستخدم الأعلى وتُثبَّت على شركة المندوب
صراحةً، كما في سلفة التوصيل. ورسائلُ هذا الملف عربيةٌ حرفاً لا عبر
الترجمة: تصل جوالَ المندوب كما هي، والتطبيق عربيٌّ وحده.
"""
import logging
import uuid
from datetime import datetime, time

from odoo import SUPERUSER_ID, api, fields, models
from odoo.tools import float_compare, float_round

_logger = logging.getLogger(__name__)

MAX_LINES = 60
MAX_QTY = 100000.0
OPEN_STATES = ('draft', 'sent')


class RepAppError(Exception):
    """خطأٌ يصل المندوبَ برسالته العربية كما هي."""

    def __init__(self, message, status=400, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


class BranchSalesRep(models.Model):
    _inherit = 'branch.sales.rep'

    # ------------------------------------------------------------------
    # البيئة
    # ------------------------------------------------------------------
    def _app_env_self(self):
        """المندوب في بيئةٍ صالحةٍ للمحاسبة والمبيعات: مستخدمٌ أعلى
        حقيقي، وشركةُ المندوب وحدها، ولغةُ شركته."""
        self.ensure_one()
        company = self.sudo().company_id
        lang = company.partner_id.lang or self.env.context.get('lang') \
            or 'en_US'
        env = self.env(user=SUPERUSER_ID, context=dict(
            self.env.context, allowed_company_ids=company.ids, lang=lang))
        return self.with_env(env).with_company(company)

    # ------------------------------------------------------------------
    # العملاء
    # ------------------------------------------------------------------
    def _app_customers(self, query='', limit=50):
        rep = self._app_env_self()
        domain = [
            ('branch_rep_id', '=', rep.id),
            ('company_id', 'in', [False, rep.company_id.id]),
        ]
        query = (query or '').strip()[:60]
        if query:
            domain += ['|', '|', ('name', 'ilike', query),
                       ('phone', 'ilike', query), ('ref', 'ilike', query)]
        partners = rep.env['res.partner'].search(domain, limit=limit,
                                                 order='name')
        return [rep._app_customer_payload(partner) for partner in partners]

    def _app_customer_payload(self, partner):
        return {
            'id': partner.id,
            'name': partner.display_name,
            'phone': partner.phone or '',
            'city': partner.city or '',
            'pending': partner.rep_app_pending_review,
        }

    def _app_create_customer(self, name, phone, city='', vat=''):
        """عميلٌ جديد من الجوال: يُنشأ فوراً في الفرع مسنداً للمندوب،
        وعليه علامةُ "بانتظار المراجعة" حتى يعتمده المنسّق.

        **والتكرارُ بالجوال:** رقمٌ مسجّلٌ لعميلٍ في النظام لا يُنشأ له
        عميلٌ ثانٍ. فإن كان عميلَ هذا المندوب نفسه أُعيد - وهذا يجعل
        إعادةَ الإرسال بعد انقطاع الشبكة آمنةً. وإلا رُفض **دون أن يُقال
        لمن الرقم**: المندوب لا يعرف عملاءَ غيره ولا عملاءَ الشركة الأم.
        """
        rep = self._app_env_self()
        name = ' '.join((name or '').split())[:120]
        phone = (phone or '').strip()[:32]
        city = ' '.join((city or '').split())[:60]
        vat = (vat or '').strip()[:32]
        if len(name) < 2:
            raise RepAppError('أدخل اسم العميل.')
        key = rep._phone_key(phone)
        if len(key) < 9:
            raise RepAppError('أدخل جوال العميل كاملاً (تسعة أرقام على الأقل).')

        Partner = rep.env['res.partner'].with_context(active_test=False)
        # استعلامٌ مباشر: ما كُتب في المعاملة ولم يُرسَل بعدُ لا يراه.
        Partner.flush_model(['phone', 'active'])
        rep.env.cr.execute("""
            SELECT id FROM res_partner
             WHERE active
               AND RIGHT(REGEXP_REPLACE(COALESCE(phone, ''), '\\D', '', 'g'),
                         9) = %s
             ORDER BY id
        """, (key,))
        existing = Partner.browse([row[0] for row in rep.env.cr.fetchall()])
        if existing:
            own = existing.filtered(lambda p: p.branch_rep_id == rep)
            if own:
                return own[:1]
            raise RepAppError('هذا الجوال مسجّلٌ لعميلٍ في النظام. راجع '
                              'المنسّق ليُسنده إليك.', code='duplicate_phone')

        partner = Partner.create({
            'name': name,
            'phone': phone,
            'city': city or False,
            'vat': vat or False,
            'company_id': rep.company_id.id,
            'customer_rank': 1,
            'rep_app_pending_review': True,
        })
        # الحقل مرتبطٌ بالشركة: يُكتب في سياق الفرع ليكون قيمةَ الفرع.
        partner.with_company(rep.company_id).branch_rep_id = rep
        partner.message_post(
            body='أُضيف من تطبيق المندوب: %s - بانتظار المراجعة.' % rep.name,
            message_type='comment', subtype_xmlid='mail.mt_note')
        if rep.reviewer_user_id:
            partner.activity_schedule(
                'mail.mail_activity_data_todo',
                user_id=rep.reviewer_user_id.id,
                summary='مراجعة عميل جديد من المندوب %s' % rep.name)
        _logger.info('عميل جديد %s (id=%s) من تطبيق مندوب المبيعات %s',
                     partner.name, partner.id, rep.name)
        return partner

    def _app_customer(self, customer_id):
        """العميل إن كان من عملاء هذا المندوب، وإلا خطأ."""
        rep = self._app_env_self()
        try:
            customer_id = int(customer_id or 0)
        except (TypeError, ValueError):
            customer_id = 0
        partner = rep.env['res.partner'].browse(customer_id).exists()
        if not partner or partner.branch_rep_id != rep \
                or partner.company_id not in (rep.company_id,
                                              rep.env['res.company']):
            raise RepAppError('هذا العميل ليس من عملائك. راجع المنسّق '
                              'ليُسنده إليك.')
        return partner

    # ------------------------------------------------------------------
    # الأصناف
    # ------------------------------------------------------------------
    def _app_product_domain(self):
        return [
            ('sale_ok', '=', True),
            ('company_id', 'in', [False, self.company_id.id]),
        ]

    def _app_products(self, query='', customer_id=None, limit=30):
        rep = self._app_env_self()
        domain = rep._app_product_domain()
        query = (query or '').strip()[:60]
        if query:
            domain += ['|', '|', ('name', 'ilike', query),
                       ('default_code', 'ilike', query),
                       ('barcode', '=', query)]
        products = rep.env['product.product'].search(domain, limit=limit,
                                                     order='name')
        pricelist = rep.env['product.pricelist']
        if customer_id:
            pricelist = rep._app_customer(customer_id) \
                .property_product_pricelist
        currency = pricelist.currency_id or rep.company_id.currency_id
        result = []
        for product in products:
            if pricelist:
                price = pricelist._get_product_price(product, 1.0)
            else:
                price = product.lst_price
            result.append({
                'id': product.id,
                'name': product.display_name,
                'code': product.default_code or '',
                'uom': product.uom_id.name or '',
                'price': currency.round(price),
            })
        return {'products': result, 'currency': currency.symbol or '',
                'max_discount': rep.max_discount}

    # ------------------------------------------------------------------
    # رفع الطلب
    # ------------------------------------------------------------------
    def _app_parse_lines(self, lines):
        if not isinstance(lines, list) or not lines:
            raise RepAppError('أضف صنفاً واحداً على الأقل.')
        if len(lines) > MAX_LINES:
            raise RepAppError('الطلب أطول من %d سطراً - قسّمه على طلبين.'
                              % MAX_LINES)
        Product = self.env['product.product']
        allowed = Product.search(self._app_product_domain() + [
            ('id', 'in', [line.get('product_id') for line in lines
                          if isinstance(line, dict)
                          and isinstance(line.get('product_id'), int)])])
        parsed = []
        for line in lines:
            if not isinstance(line, dict):
                raise RepAppError('سطرٌ غير صالح في الطلب.')
            product = allowed.filtered(
                lambda p, pid=line.get('product_id'): p.id == pid)
            if not product:
                raise RepAppError('صنفٌ في الطلب غير متاحٍ للبيع. حدّث '
                                  'القائمة وأعد المحاولة.')
            try:
                qty = float(line.get('qty'))
                discount = float(line.get('discount') or 0.0)
            except (TypeError, ValueError):
                raise RepAppError('الكمية أو الخصم ليس رقماً.')
            if qty <= 0 or qty > MAX_QTY:
                raise RepAppError('كمية "%s" غير مقبولة.'
                                  % product.display_name)
            if discount < 0 or float_compare(
                    discount, self.max_discount, precision_digits=2) > 0:
                if self.max_discount:
                    raise RepAppError('الخصم الأعلى المسموح لك %s%%.'
                                      % float_round(self.max_discount, 2))
                raise RepAppError('لا خصم من التطبيق - اطلبه من المنسّق.')
            parsed.append((product, qty, discount))
        return parsed

    def _app_submit_order(self, customer_id, lines, note='', ref=''):
        """يُنشئ عرض سعرٍ مسودّةً باسم المندوب، ويُنبّه المراجع.

        `ref` معرّفٌ يولّده الجوال لكل طلب: إن انقطعت الشبكة بعد
        الإنشاء وقبل الردّ، أعاد الجوال الإرسال بالمعرّف نفسه فيُعاد
        الطلبُ القائم ولا يُنشأ ثانٍ.
        """
        rep = self._app_env_self()
        ref = (ref or '').strip()[:64]
        Order = rep.env['sale.order']
        if ref:
            existing = Order.search([('branch_rep_id', '=', rep.id),
                                     ('rep_app_ref', '=', ref)], limit=1)
            if existing:
                return existing
        partner = rep._app_customer(customer_id)
        parsed = rep._app_parse_lines(lines)
        note = (note or '').strip()[:1000]

        vals = {
            'partner_id': partner.id,
            'company_id': rep.company_id.id,
            'branch_rep_id': rep.id,
            'rep_app_submitted': True,
            'rep_app_ref': ref or uuid.uuid4().hex,
            # صريحاً لا افتراضاً: البيئةُ بالمستخدم الأعلى، والافتراضيُّ
            # كان سيجعل OdooBot بائعَ الطلب. فإما المراجعُ أو لا أحد -
            # و"لا أحد" يراه كلُّ بائعٍ في الشركة بقاعدة أودو نفسها.
            'user_id': rep.reviewer_user_id.id or False,
            'order_line': [(0, 0, {'product_id': product.id,
                                   'product_uom_qty': qty})
                           for product, qty, _discount in parsed],
        }
        order = Order.create(vals)
        # الخصمُ بعد الإنشاء: أودو يحسب خصمَ قائمة الأسعار عند الإنشاء،
        # وخصمُ المندوب يحلّ محلّه فقط إن أدخل خصماً.
        for line, (_product, _qty, discount) in zip(order.order_line, parsed):
            if discount:
                line.discount = discount
        body = 'رُفع من تطبيق المندوب: %s' % rep.name
        if note:
            body += '\n%s' % note
        order.message_post(body=body, message_type='comment',
                           subtype_xmlid='mail.mt_note')
        if rep.reviewer_user_id:
            order.activity_schedule(
                'mail.mail_activity_data_todo',
                user_id=rep.reviewer_user_id.id,
                summary='مراجعة طلب المندوب %s' % rep.name)
        _logger.info('طلب %s من تطبيق مندوب المبيعات %s (id=%s) للعميل %s',
                     order.name, rep.name, rep.id, partner.id)
        return order

    # ------------------------------------------------------------------
    # السجلّ والملخّص
    # ------------------------------------------------------------------
    def _app_order_payload(self, order):
        status = order.state
        if order.state == 'sale' and order.invoice_status == 'invoiced':
            status = 'invoiced'
        return {
            'id': order.id,
            'name': order.name,
            'customer': order.partner_id.display_name,
            'date': fields.Date.to_string(order.date_order.date())
                    if order.date_order else '',
            'untaxed': order.amount_untaxed,
            'total': order.amount_total,
            'currency': order.currency_id.symbol or '',
            'status': status,
            'from_app': order.rep_app_submitted,
            'lines': len(order.order_line.filtered(
                lambda line: not line.display_type)),
        }

    def _app_orders(self, limit=30):
        rep = self._app_env_self()
        orders = rep.env['sale.order'].search(
            [('branch_rep_id', '=', rep.id)], limit=limit,
            order='date_order desc, id desc')
        return [rep._app_order_payload(order) for order in orders]

    def _app_month_start(self):
        today = fields.Date.context_today(self)
        return datetime.combine(today.replace(day=1), time.min)

    def _app_summary(self):
        """أرقام الشهر الجاري: بانتظار المراجعة، والمؤكَّد، والمفوتر.

        المبالغ قبل الضريبة: هي ما تُحسب عليه العمولة لاحقاً. والمفوترُ
        من الفواتير المرحَّلة صافياً من المرتجعات.
        """
        rep = self._app_env_self()
        start = rep._app_month_start()
        Order = rep.env['sale.order']
        pending = Order.search_count([('branch_rep_id', '=', rep.id),
                                      ('state', 'in', OPEN_STATES)])
        confirmed = Order._read_group(
            [('branch_rep_id', '=', rep.id), ('state', '=', 'sale'),
             ('date_order', '>=', start)],
            [], ['amount_untaxed:sum', '__count'])[0]
        invoiced = rep.env['account.move']._read_group(
            [('branch_rep_id', '=', rep.id), ('state', '=', 'posted'),
             ('move_type', 'in', ('out_invoice', 'out_refund')),
             ('invoice_date', '>=', start.date())],
            [], ['amount_untaxed_signed:sum'])[0]
        return {
            'name': rep.name,
            'company': rep.company_id.name,
            'currency': rep.company_id.currency_id.symbol or '',
            'month_start': fields.Date.to_string(start.date()),
            'pending_count': pending,
            'confirmed_count': confirmed[1],
            'confirmed_amount': confirmed[0] or 0.0,
            'invoiced_amount': invoiced[0] or 0.0,
            'max_discount': rep.max_discount,
        }

    @api.model
    def _app_status_labels(self):
        return {
            'draft': 'بانتظار المراجعة',
            'sent': 'أُرسل للعميل',
            'sale': 'مؤكَّد',
            'invoiced': 'مفوتر',
            'cancel': 'ملغى',
        }
