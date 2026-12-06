# -*- coding: utf-8 -*-
"""صرف الشرائح لمندوب - الشاشة الوحيدة في العملية اليومية.

بلا هذه الشاشة يكون الصرف خمسين تعديلاً يدوياً على خمسين سجلّاً، وهو
ما لا يُفعل - فتبقى الشرائح "في المخزن" وهي في جيب المندوب، ويصير
المخزون رقماً لا يُصدَّق بعد أسبوع.

واللصق هو المدخل المقصود: أرقام الشرائح تأتي من المشغّل في ملف، أو
تُمسح بالماسح سطراً بعد سطر - وكلاهما يُلصق هنا كما هو.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.sim import normalise_serial


class QuickDeliverySimIssue(models.TransientModel):
    _name = 'quick.delivery.sim.issue'
    _description = 'Issue SIMs to Driver'

    driver_id = fields.Many2one(
        'quick.delivery.driver', string='Driver', required=True,
        domain=[('is_sandbox', '=', False)])
    operator_id = fields.Many2one(
        'quick.delivery.sim.operator', string='Operator', required=True)
    serials = fields.Text(
        string='Serial numbers', required=True,
        help='One number per line. Pasting from the operator file or scanning '
             'with the scanner are both accepted. An existing one is moved '
             'into the custody of the driver, and a new one is registered '
             'then issued.')

    def action_issue(self):
        self.ensure_one()
        Sim = self.env['quick.delivery.sim'].sudo()
        serials, seen = [], set()
        for line in (self.serials or '').splitlines():
            serial = normalise_serial(line)
            # التكرار داخل اللصقة نفسها شائع (ملف فيه سطر مكرر)، ولو
            # مرّ لأخرج قيد التفرّد خطأً خاماً من بوستجرس.
            if serial and serial not in seen:
                seen.add(serial)
                serials.append(serial)
        if not serials:
            raise UserError(_('No valid serial number was read.'))

        existing = Sim.search([('serial', 'in', serials)])
        by_serial = {sim.serial: sim for sim in existing}
        created = Sim.create([
            {'serial': serial, 'operator_id': self.operator_id.id}
            for serial in serials if serial not in by_serial
        ])
        wrong = existing.filtered(
            lambda sim: sim.operator_id != self.operator_id)
        if wrong:
            raise UserError(_('Numbers registered to another operator: %s'
            ) % ', '.join(wrong.mapped('serial')[:10]))

        (existing | created)._qd_issue_to(self.driver_id)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('%d SIMs issued') % len(serials),
                'message': _('%(new)d new and %(old)d already present, all '
                             'now in the custody of %(driver)s (total held: '
                             '%(total)d).'
                ) % {'new': len(created), 'old': len(existing),
                     'driver': self.driver_id.name,
                     'total': self.driver_id.sim_count},
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
