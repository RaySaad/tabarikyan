# -*- coding: utf-8 -*-
"""المنصة: تطبيقُ توصيلٍ يعمل عليه مناديبنا (Keeta، جاهز، ...).

كل منصةٍ تصل بياناتُها بطريقتها - وكيلٌ يسحب من بوابتها، أو ملفٌّ
يُصدَّر منها - لكنها تنتهي كلُّها إلى الصيغة الموحّدة نفسها في
courier.kpi.daily، فلا يعرف حسابُ المؤشرات من أين جاء السطر.
"""
import hashlib
import secrets

from odoo import api, fields, models, _

# الوكيل يسحب كل نصف ساعة افتراضاً: ثلاث ساعاتٍ بلا خبرٍ منه انقطاعٌ لا تأخير.
AGENT_SILENCE_HOURS = 3


def token_digest(token):
    """الرمز لا يُخزَّن: بصمته وحدها. من يقرأ قاعدة البيانات لا يرسل باسم
    الوكيل."""
    return hashlib.sha256((token or '').encode()).hexdigest()


class CourierKpiPlatform(models.Model):
    _name = 'courier.kpi.platform'
    _inherit = ['courier.kpi.recompute.mixin']
    _recompute_fields = ('orders_basis',)
    _description = 'Delivery Platform'
    _order = 'sequence, name'

    name = fields.Char(string='Platform', required=True, translate=True)
    code = fields.Char(
        string='Code', required=True,
        help='A short unique code the agent uses, such as "keeta".')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    color = fields.Integer(string='Color')
    adapter = fields.Selection(
        [('keeta', 'Keemart portal (agent)'),
         ('rabeh_jahez', 'Rabeh - Jahez'),
         ('rabeh_keeta', 'Rabeh - Keeta'),
         ('rabeh_hunger', 'Rabeh - HungerStation'),
         ('generic', 'Generic columns')],
        string='Data Format', required=True, default='generic',
        help='How the rows of this platform are read. Keemart is the Keeta '
             'fleet portal the agent reads, and its exported files. Rabeh '
             'platforms are read from the Rabeh system (Configuration > '
             'Rabeh). Generic expects columns named like the fields of the '
             'daily performance.')
    # وردية 2 م - 2 ص سلّم فيها 20 طلباً قبل منتصف الليل و7 بعده: بالوردية
    # 27 في يومها، وبالتقويم 20 و7 على يومين - فلا يبلغ تارقتاً بلغه.
    orders_basis = fields.Selection(
        [('day', 'Calendar day (delivery dashboard)'),
         ('shift', 'Shift (attendance record)')],
        string='Count Orders By', required=True, default='day',
        help='Shift: the orders of a shift count on the day it started, even '
             'those delivered after midnight - productivity, the daily target '
             'and pay use them. Calendar day: the delivered orders of each '
             'day as the delivery dashboard reports them. Delivery quality '
             'rates always use the delivery dashboard.')
    token_digest = fields.Char(
        copy=False, groups='courier_kpi.group_kpi_manager')
    token_hint = fields.Char(
        string='Agent Token', readonly=True, copy=False,
        help='The last characters of the current agent token. The full token '
             'is shown once, when it is generated.')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company,
        help='The company whose couriers work on this platform. Data the '
             'agent sends is filed under it.')
    last_sync_at = fields.Datetime(string='Last Data Received', readonly=True)
    # الوكيل يبلغ حاله في كل دورة: أهمُّ ما يُعرف عنه أنه توقّف - جلسة
    # البوابة انتهت مثلاً - وصمتُه وحده لا يقول ذلك لأحد.
    agent_state = fields.Selection(
        [('ok', 'Running'), ('login', 'Needs Portal Login'),
         ('error', 'Error')],
        string='Agent Status', readonly=True, copy=False)
    agent_message = fields.Char(string='Agent Message', readonly=True,
                                copy=False)
    agent_seen_at = fields.Datetime(string='Agent Last Seen', readonly=True,
                                    copy=False)
    # أودو لا يصل إلى الوكيل - الوكيل خلف شبكةٍ لا تُفتح من الإنترنت - فالزر
    # يسجّل طلباً، والوكيل يسأل عنه كل دقيقة ويسحب فور وجوده.
    sync_requested_at = fields.Datetime(string='Update Requested',
                                        readonly=True, copy=False)
    account_ids = fields.One2many(
        'courier.kpi.account', 'platform_id', string='Courier Accounts')
    account_count = fields.Integer(compute='_compute_counts')
    review_count = fields.Integer(compute='_compute_counts')

    _code_uniq = models.Constraint(
        'unique(code)', 'Another platform already uses this code.')

    def _compute_counts(self):
        Account = self.env['courier.kpi.account']
        totals = dict(Account._read_group(
            [('platform_id', 'in', self.ids)], ['platform_id'],
            ['__count']))
        review = dict(Account._read_group(
            [('platform_id', 'in', self.ids),
             ('link_state', 'in', ('unlinked', 'review'))],
            ['platform_id'], ['__count']))
        for rec in self:
            rec.account_count = totals.get(rec, 0)
            rec.review_count = review.get(rec, 0)

    def action_generate_token(self):
        """رمزٌ جديد يُبطل القديم فوراً: الوكيل على الجهاز القديم يتوقف حتى
        يُعطى الجديد - وهذا المقصود حين يُفقد جهاز."""
        self.ensure_one()
        token = secrets.token_urlsafe(32)
        self.sudo().write({
            'token_digest': token_digest(token),
            'token_hint': '…' + token[-4:],
        })
        wizard = self.env['courier.kpi.token.wizard'].create({
            'platform_id': self.id,
            'token': token,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Agent Token'),
            'res_model': 'courier.kpi.token.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_open_accounts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'courier_kpi.action_courier_kpi_account')
        action['domain'] = [('platform_id', '=', self.id)]
        action['context'] = {'default_platform_id': self.id}
        return action

    def action_request_sync(self):
        """يُطلب من الوكيل تحديثٌ فوري. sudo: المتابع يطلب ولا يعدّل المنصة."""
        platforms = self.filtered('token_hint') or self.search(
            [('token_hint', '!=', False)])
        platforms.sudo().write({'sync_requested_at': fields.Datetime.now()})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'info',
                'message': _('Update requested. The agent picks it up within '
                             'a minute and the numbers follow shortly after.'),
            },
        }

    @api.model
    def action_request_sync_all(self):
        return self.browse().action_request_sync()

    def _agent_poll(self):
        """سؤال الوكيل: هل طُلب تحديث؟ - يُستهلك الطلب لحظة تسليمه."""
        self.ensure_one()
        platform = self.sudo()
        wanted = bool(platform.sync_requested_at)
        values = {'agent_seen_at': fields.Datetime.now()}
        if wanted:
            values['sync_requested_at'] = False
        platform.write(values)
        return wanted

    def _agent_report(self, state, message=False):
        self.sudo().write({
            'agent_state': state,
            'agent_message': (message or '')[:250] or False,
            'agent_seen_at': fields.Datetime.now(),
        })

    @api.model
    def _agent_alerts(self, platforms=None):
        """منصاتٌ لها وكيل ويحتاج انتباهاً: أبلغ عن مشكلة، أو صمت طويلاً.

        ما لا رمز له لا وكيل له، فلا يُنبَّه عن صمته.
        """
        platforms = platforms if platforms is not None else self.search([])
        silent_since = fields.Datetime.subtract(fields.Datetime.now(),
                                                hours=AGENT_SILENCE_HOURS)
        alerts = []
        for platform in platforms.filtered('token_hint'):
            if platform.agent_state in ('login', 'error'):
                kind = platform.agent_state
            elif not platform.agent_seen_at \
                    or platform.agent_seen_at < silent_since:
                kind = 'silent'
            else:
                continue
            alerts.append({
                'platform': platform.name,
                'kind': kind,
                'message': platform.agent_message or '',
                'seen_at': fields.Datetime.to_string(platform.agent_seen_at)
                if platform.agent_seen_at else False,
            })
        return alerts

    @api.model
    def _from_token(self, token):
        if not token:
            return self.browse()
        return self.sudo().search([
            ('token_digest', '=', token_digest(token)),
            ('active', '=', True),
        ], limit=1)
