# -*- coding: utf-8 -*-
"""مسح طرود الحمولة - تحميلاً وجرداً.

لا حقلَ يُمسح فيه طرفٌ واحد ثم يُحفظ: أمين المستودع يمسح عشرين طرفاً
متتابعة، والماسح يكتب الرمز ثم سطراً جديداً. فحقلٌ نصّي يبتلعها كلها
ثم زرٌّ واحد - وهو النمط نفسه في صرف الشرائح، يعرفه من يستعمله.

ويُعالَج كل سطرٍ على حدة: طرفٌ مرفوض لا يُسقط التسعة عشر الباقية،
ويُعرض سببُه باسمه. والبديل - رفض الدفعة كلها لأجل رمزٍ واحد - يجعل
الرجل يعيد المسح من أوله.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class QuickDeliveryLoadScan(models.TransientModel):
    _name = 'quick.delivery.load.scan'
    _description = 'Scan load parcels'

    load_id = fields.Many2one('quick.delivery.load', string='Load',
                              required=True, ondelete='cascade')
    load_state = fields.Selection(related='load_id.state',
                                  string='Load status')
    # الزرُّ يسأل الموديل، ولا يُعيد قاعدته في الـXML: حمولةُ المندوب
    # الذي أخذ بنفسه تبقى تقبل التحميل وهي "مع المندوب" - فقاعدةٌ
    # مكتوبةً في الشاشة تنحرف عن قاعدةٍ في الكود، ولا يُدرى أيُّهما
    # يحكم.
    load_takes_out = fields.Boolean(string='Accepts loading',
                                    compute='_compute_load_takes_out')

    @api.depends('load_id.state', 'load_id.self_claimed')
    def _compute_load_takes_out(self):
        for rec in self:
            rec.load_takes_out = bool(
                rec.load_id) and rec.load_id._qd_accepts_scan_out()
    driver_id = fields.Many2one(related='load_id.driver_id',
                                string='Driver')
    codes = fields.Text(
        string='Scanned codes',
        help='One code per line. Scan the parcels one after another, then '
             'press the button.')
    result = fields.Text(string='Result', readonly=True)

    def _qd_codes(self):
        """أسطرٌ نظيفة بلا تكرار، وبترتيب المسح.

        التكرار يُحذف هنا لا عند الطرف: الماسح يقرأ الملصق مرتين حين
        تهتزّ اليد، ورسالة "ممسوح بالفعل" عشرين مرة تُخفي الرفض
        الحقيقي بينها.
        """
        self.ensure_one()
        seen, codes = set(), []
        for line in (self.codes or '').splitlines():
            code = line.strip()
            key = code.upper()
            if code and key not in seen:
                seen.add(key)
                codes.append(code)
        if not codes:
            raise UserError(_('Nothing was scanned.'))
        return codes

    def _qd_run(self, method):
        self.ensure_one()
        done, failed = [], []
        for code in self._qd_codes():
            # نقطة حفظ لكل طرف: رفضُ واحدٍ لا يرتدّ بما قبله، وبلا
            # هذا تضيع تسعة عشر مسحةً لأجل العشرين.
            try:
                with self.env.cr.savepoint():
                    line = method(code)
                done.append(line.order_id.name)
            except UserError as error:
                failed.append('%s: %s' % (code, error))
        report = []
        if done:
            report.append(_('Done %(count)s: %(names)s')
                          % {'count': len(done), 'names': '، '.join(done)})
        if failed:
            report.append(_('Rejected %(count)s:') % {'count': len(failed)})
            report.extend(failed)
        self.write({'result': '\n'.join(report), 'codes': False})
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_scan_out(self):
        return self._qd_run(self.load_id.action_scan_out)

    def action_scan_return(self):
        return self._qd_run(self.load_id.action_scan_return)
