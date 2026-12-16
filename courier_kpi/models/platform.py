# -*- coding: utf-8 -*-
"""المنصة: تطبيقُ توصيلٍ يعمل عليه مناديبنا (Keeta، جاهز، ...).

كل منصةٍ تصل بياناتُها بطريقتها - وكيلٌ يسحب من بوابتها، أو ملفٌّ
يُصدَّر منها - لكنها تنتهي كلُّها إلى الصيغة الموحّدة نفسها في
courier.kpi.daily، فلا يعرف حسابُ المؤشرات من أين جاء السطر.
"""
import hashlib
import secrets

from odoo import api, fields, models, _


def token_digest(token):
    """الرمز لا يُخزَّن: بصمته وحدها. من يقرأ قاعدة البيانات لا يرسل باسم
    الوكيل."""
    return hashlib.sha256((token or '').encode()).hexdigest()


class CourierKpiPlatform(models.Model):
    _name = 'courier.kpi.platform'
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
        [('keeta', 'Keeta portal'), ('generic', 'Generic columns')],
        string='Data Format', required=True, default='generic',
        help='How the rows of this platform are read. Keeta understands the '
             'portal fields and its exported files; Generic expects columns '
             'named like the fields of the daily performance.')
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

    @api.model
    def _from_token(self, token):
        if not token:
            return self.browse()
        return self.sudo().search([
            ('token_digest', '=', token_digest(token)),
            ('active', '=', True),
        ], limit=1)
