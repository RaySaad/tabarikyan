# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    qd_portal_user_count = fields.Integer(
        string='مستخدمو لوحة التاجر', compute='_compute_qd_portal_user_count',
        compute_sudo=True)

    def _compute_qd_portal_user_count(self):
        Users = self.env['res.users'].sudo()
        for rec in self:
            partner_id = rec._origin.id
            rec.qd_portal_user_count = Users.search_count([
                ('share', '=', True),
                ('partner_id', 'child_of', partner_id),
            ]) if partner_id else 0

    def action_qd_portal_invite(self):
        """معالج البوابة القياسي على التاجر وجهات اتصاله.

        لا معالج خاصّ: معالجُ أودو يرسل الدعوة ويُنشئ المستخدم ويسحبه -
        وكتابةُ نسخةٍ منه تعني صيانةَ ما لا نملكه.
        """
        self.ensure_one()
        return self.env['portal.wizard'].with_context(
            active_ids=self.ids, active_model='res.partner',
        ).action_open_wizard()

    @api.model
    def _qd_portal_merchant(self, user):
        """التاجر الذي يمثّله هذا المستخدم، أو سجلٌّ فارغ.

        الشركة الأمّ لا جهة الاتصال: موظفُ التاجر جهةُ اتصالٍ تحت بطاقته،
        ويرى طلبات شركته لا طلباتٍ باسمه هو.
        """
        if not user or user._is_public():
            return self.browse()
        merchant = user.partner_id.sudo().commercial_partner_id
        if merchant.is_qcommerce_client:
            return merchant
        return self.browse()
