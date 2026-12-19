# -*- coding: utf-8 -*-
"""حدّ معدّل الطلبات على مسارات تطبيق المندوب.

منسوخٌ من التوصيل بتصرّف يسير، لا مُستورَدٌ منه: الوحدتان مستقلّتان.

**لماذا في قاعدة البيانات لا في الذاكرة:** أودو تعمل بعدّة عمليات،
وعدّادٌ في ذاكرة كل عملية يعني الحدّ مضروباً في عددها. والعدّ بجملة
SQL واحدة ذرّية: نداءان متزامنان لا يقرآن العدّاد نفسه ثم يكتبان فوق
بعضهما.
"""
import logging

from odoo import models, fields, api

_logger = logging.getLogger(__name__)

# (عدد، ثوانٍ). تُضبط من معلمات النظام بلا كود:
#   branch_sales_rep.rate_<scope>  =  "عدد/ثوانٍ"
DEFAULTS = {
    # الدخول ضيّق: القفل بعد خمس محاولات يحمي مندوباً بعينه، وهذا يحمي
    # من تجريب رقمٍ واحد على كل الأرقام من عنوانٍ واحد.
    'login': (12, 300),
    # رفعُ الطلب يُنشئ عرض سعر: حلقةٌ معطوبة في الجوال تملأ صندوق المنسّق.
    'order': (20, 300),
    # العميلُ الجديد يُنشئ بطاقةً في النظام: عشرون في الساعة تكفي يوماً
    # ميدانياً مزدحماً، وتوقف حلقةً معطوبة قبل أن تملأ دليل العملاء.
    'customer': (20, 3600),
    # البحث والقراءة: واسعٌ، فالكتابة في خانة البحث تُطلق نداءً لكل حرف.
    'rep': (240, 60),
}


class BranchSalesRepThrottle(models.Model):
    _name = 'branch.sales.rep.throttle'
    _description = 'Representative app rate limit counter'
    _order = 'id desc'

    scope = fields.Char(string='Endpoint', required=True, index=True)
    ident = fields.Char(string='Identifier', required=True, index=True)
    window_start = fields.Datetime(string='Window start', required=True)
    hits = fields.Integer(string='Call count', default=0)

    _scope_ident_uniq = models.Constraint(
        'unique(scope, ident)',
        'A duplicate counter for the same scope and identifier.',
    )

    @api.model
    def _limit_for(self, scope):
        raw = self.env['ir.config_parameter'].sudo().get_param(
            'branch_sales_rep.rate_%s' % scope, '')
        if raw and '/' in raw:
            try:
                count, seconds = raw.split('/', 1)
                return max(1, int(count)), max(1, int(seconds))
            except (TypeError, ValueError):
                _logger.warning('حدّ معدّل غير صالح لـ%s: %r', scope, raw)
        return DEFAULTS.get(scope, (120, 60))

    @api.model
    def _hit(self, scope, ident):
        """يُسجّل نداءً ويُرجع (مسموح، ثوانٍ حتى تُفتح النافذة)."""
        ident = (ident or 'anonymous')[:120]
        limit, window = self._limit_for(scope)
        now = fields.Datetime.now()
        cutoff = fields.Datetime.subtract(now, seconds=window)
        self.env.cr.execute("""
            INSERT INTO branch_sales_rep_throttle
                (scope, ident, window_start, hits,
                 create_uid, create_date, write_uid, write_date)
            VALUES (%(scope)s, %(ident)s, %(now)s, 1, 1, %(now)s, 1, %(now)s)
            ON CONFLICT (scope, ident) DO UPDATE SET
                window_start = CASE
                    WHEN branch_sales_rep_throttle.window_start <= %(cutoff)s
                    THEN %(now)s ELSE branch_sales_rep_throttle.window_start END,
                hits = CASE
                    WHEN branch_sales_rep_throttle.window_start <= %(cutoff)s
                    THEN 1 ELSE branch_sales_rep_throttle.hits + 1 END,
                write_date = %(now)s
            RETURNING hits, window_start
        """, {'scope': scope, 'ident': ident, 'now': now, 'cutoff': cutoff})
        hits, window_start = self.env.cr.fetchone()
        if hits <= limit:
            return True, 0
        retry_after = max(1, int(
            window - (now - window_start).total_seconds()))
        _logger.warning('تجاوز حدّ المعدّل في تطبيق المندوب: %s/%s (%d في %ds)',
                        scope, ident, hits, window)
        return False, retry_after

    @api.model
    def cron_purge(self):
        """عدّادات نوافذ انقضت منذ يوم: لا تُقرأ ولا تُفيد."""
        cutoff = fields.Datetime.subtract(fields.Datetime.now(), days=1)
        stale = self.search([('window_start', '<', cutoff)], limit=5000)
        stale.unlink()
