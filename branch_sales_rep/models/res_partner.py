# -*- coding: utf-8 -*-
"""مندوب العميل - لكل شركةٍ قيمتها.

الحقلُ مرتبطٌ بالشركة (company_dependent): العميل المشترك بين الشركة
الأم والفرع يكون له مندوبٌ في الفرع، ولا يظهر له شيءٌ في الأم. والقيمةُ
المعروضة دائماً هي قيمةُ الشركة الحالية.
"""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError


class ResPartner(models.Model):
    _inherit = 'res.partner'

    branch_rep_id = fields.Many2one(
        'branch.sales.rep', string='Branch representative',
        company_dependent=True,
        domain=lambda self: [('company_id', '=', self.env.company.id)],
        help='The branch sales representative who serves this customer in '
             'the current company. New orders for the customer take this '
             'representative, and only they see the customer in the app.')

    rep_app_pending_review = fields.Boolean(
        string='New from the representative app', copy=False, index=True,
        tracking=True,
        help='Added by a representative from the app. Check the details, '
             'merge it if it duplicates an existing customer, then approve '
             'it.')

    def action_rep_app_approve(self):
        """اعتمادُ المنسّق: البيانات راجعها، والعميلُ ليس مكرراً."""
        # الزرُّ محصورٌ بالمجموعة في الشاشة، والدالةُ تُنادى بـRPC أيضاً.
        if not self.env.user.has_group(
                'branch_sales_rep.group_branch_sales_user'):
            raise AccessError(_('Only branch sales coordinators can approve '
                                'customers added from the app.'))
        self.write({'rep_app_pending_review': False})
        self.activity_feedback(['mail.mail_activity_data_todo'],
                               feedback=_('Customer approved.'))
        return True

    @api.constrains('branch_rep_id')
    def _check_branch_rep_company(self):
        company = self.env.company
        for partner in self:
            rep = partner.branch_rep_id
            if rep and rep.sudo().company_id != company:
                raise ValidationError(_(
                    'Representative %(rep)s belongs to %(rep_company)s, not '
                    'to %(company)s. Switch to their company before assigning '
                    'them.') % {'rep': rep.sudo().name,
                                'rep_company': rep.sudo().company_id.name,
                                'company': company.name})
