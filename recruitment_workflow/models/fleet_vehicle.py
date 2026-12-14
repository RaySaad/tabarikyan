# -*- coding: utf-8 -*-
from odoo import models, fields, api, _


class FleetVehicle(models.Model):
    _inherit = 'fleet.vehicle'

    project_id = fields.Many2one(
        'project.project',
        string='المشروع / المنصة',
        help='المنصة التي تتبعها هذه السيارة ضمن الأسطول (اختياري). إن تُرك '
             'فارغاً، تكون السيارة متاحة لأي منصة عند طلب سيارة في التوظيف.',
    )
    branch_history_ids = fields.One2many(
        'fleet.vehicle.branch.history',
        'vehicle_id',
        string='تاريخ الفروع',
    )
    branch_history_count = fields.Integer(
        string='عدد فترات الفروع',
        compute='_compute_branch_history_count',
    )
    # under_repair/out_of_service أُضيفتا مع "طلب تغيير المركبة" (حادث/
    # عطل) - وليس مجرد وصف: كل فلاتر التوفر في طلبات التوظيف تشترط
    # 'available' تحديداً (انظر domain حقل vehicle_id و_check_vehicle_
    # availability في recruitment_request.py)، فأي مركبة تحت الإصلاح أو
    # خارج الخدمة تختفي تلقائياً من المركبات القابلة للتخصيص لمندوب جديد
    # بلا أي كود إضافي.
    recruitment_state = fields.Selection(
        selection=[
            ('available', 'متاحة'),
            ('reserved', 'محجوزة (طلب توظيف)'),
            ('assigned', 'مخصصة'),
            # مؤجَّرةٌ لعميلٍ من خارج المجموعة: تُكتب عند إصدار عقد
            # تأجيرٍ لعميل وتُمسح عند إرجاعه. ولا حارسَ جديداً يلزمها -
            # المواضعُ الستةُ التي تسأل عن 'available' ترفضها كما ترفض
            # "تحت الإصلاح"، فلا تُسنَد لمندوبٍ وهي في يد مستأجر.
            ('rented_out', 'مؤجَّرة لعميل'),
            ('under_repair', 'تحت الإصلاح'),
            ('out_of_service', 'خارج الخدمة'),
            ('unavailable', 'غير متاحة'),
        ],
        string='حالة التوفر للتوظيف',
        default='available',
        tracking=True,
        help='تحدد ما إذا كانت السيارة متاحة لتخصيصها في طلبات التوظيف.',
    )
    change_request_ids = fields.One2many(
        'fleet.vehicle.change.request',
        'current_vehicle_id',
        string='طلبات تغيير المركبة',
        help='الطلبات التي كانت هذه المركبة هي "المركبة الحالية" فيها.',
    )
    change_request_count = fields.Integer(
        string='عدد طلبات التغيير',
        compute='_compute_change_request_count',
    )
    recruitment_request_ids = fields.One2many(
        'recruitment.request',
        'vehicle_id',
        string='طلبات التوظيف المرتبطة',
    )
    recruitment_request_count = fields.Integer(
        string='عدد الطلبات',
        compute='_compute_recruitment_request_count',
    )

    @api.depends('recruitment_request_ids')
    def _compute_recruitment_request_count(self):
        for rec in self:
            rec.recruitment_request_count = len(rec.recruitment_request_ids)

    @api.depends('branch_history_ids')
    def _compute_branch_history_count(self):
        for rec in self:
            rec.branch_history_count = len(rec.branch_history_ids)

    @api.depends('change_request_ids')
    def _compute_change_request_count(self):
        for rec in self:
            rec.change_request_count = len(rec.change_request_ids)

    def _get_current_driver_employee(self):
        """سجل الموظف المطابق لسائق المركبة الحالي (driver_id شريك وليس
        موظفاً في أودو القياسية) - بنفس ترتيب الاحتياطات المستخدَم في
        recruitment_request._get_employee_partner لكن بالاتجاه المعاكس.

        sudo(): work_contact_id حقل "خاص" من منظور hr.employee.public -
        بدونه يفشل أي مستخدم أسطول/حركة بلا hr.group_hr_user بمجرد فتح
        شاشة بلاغ حادث أو طلب تغيير مركبة (نفس صنف الثغرة المكتشفة
        سابقاً في السداد البنكي)."""
        self.ensure_one()
        if not self.driver_id:
            return self.env['hr.employee']
        Employee = self.env['hr.employee'].sudo()
        employee = Employee.search([('work_contact_id', '=', self.driver_id.id)], limit=1)
        if not employee:
            employee = Employee.search([('user_id.partner_id', '=', self.driver_id.id)], limit=1)
        return employee

    def action_view_change_requests(self):
        self.ensure_one()
        return {
            'name': _('طلبات تغيير المركبة - %s') % self.display_name,
            'type': 'ir.actions.act_window',
            'res_model': 'fleet.vehicle.change.request',
            'view_mode': 'list,form',
            'domain': [('current_vehicle_id', '=', self.id)],
            'context': {'default_current_vehicle_id': self.id},
        }

    def action_set_available(self):
        self.write({'recruitment_state': 'available'})

    def action_set_unavailable(self):
        self.write({'recruitment_state': 'unavailable'})

    def _open_branch_history(self, company, note=False, date_start=None):
        """يفتح فترة جديدة في تاريخ الفروع ويغلق الفترة المفتوحة الحالية
        (إن وُجدت)، ثم يحدّث فرع/شركة السيارة الحالية - نفس مبدأ
        hr.employee._open_platform_history تماماً، لكن للفروع بدل المنصات.
        تنفيذ فوري بلا خط سير موافقة (بعكس نقل المنصة للمناديب) - طلب صريح:
        زر مباشر مع تسجيل الحركة فقط، وليس خط سير موافقة."""
        self.ensure_one()
        if not company:
            return False
        date_start = date_start or fields.Date.context_today(self)
        open_lines = self.branch_history_ids.filtered(lambda l: not l.date_end)
        # لا داعي لفتح فترة جديدة إن كان نفس الفرع الحالي بدون تغيير فعلي
        if open_lines and open_lines[0].company_id.id == company.id:
            return open_lines[0]
        # sudo() على كل الكتابات هنا (بما فيها company_id على السيارة نفسها
        # أدناه) - ثغرة حقيقية اكتُشفت من الاستخدام الفعلي: قاعدة أودو
        # الأساسية "Fleet vehicle: Multi Company" (ir_rule_fleet_vehicle في
        # موديول fleet) تقيّد الكتابة على fleet.vehicle بـ company_id ضمن
        # شركات المستخدم (company_ids) - فمستخدم قسم الأسطول الذي لا تشمل
        # عضويته الفرع الهدف تحديداً كانت كتابة company_id عليه تُرفَض
        # بصمت (سجل تاريخ الفروع يُنشأ بنجاح لأنه مُسنَد أصلاً، لكن حقل
        # company_id نفسه على السيارة يبقى بلا تغيير) - رغم أن صلاحية هذا
        # الإجراء بالذات محكومة أصلاً عبر مجموعة قسم الأسطول على مستوى
        # المعالج (wizard) نفسه، فلا داعي لتقييد إضافي هنا يمنع بالضبط
        # الغرض من الميزة (نقل سيارة *إلى* فرع قد لا يكون المستخدم عضواً
        # فيه أصلاً).
        open_lines.sudo().write({'date_end': date_start})
        new_line = self.env['fleet.vehicle.branch.history'].sudo().create({
            'vehicle_id': self.id,
            'company_id': company.id,
            'date_start': date_start,
            'note': note or False,
        })
        self.sudo().company_id = company.id
        # self.sudo().message_post() (وليس company.sudo() فقط للاسم): نفس
        # سبب sudo() أعلاه بالضبط - إنشاء رسالة دردشة على سيارة صار
        # company_id عليها الآن فرعاً لا يملك المستخدم عضوية فيه يفشل هو
        # الآخر بـ AccessError (قاعدة أودو الأساسية على mail.message
        # تتحقق من company_id أيضاً)، فيمنع حتى مجرد تسجيل رسالة إعلامية
        # بسيطة بالنقل - ثغرة حقيقية مكتشفة بالاختبار الفعلي.
        self.sudo().message_post(body=_(
            'تم نقل السيارة إلى الفرع: %s%s'
        ) % (company.sudo().display_name, (' — %s' % note) if note else ''))
        return new_line

    _DRIVER_FIELDS = ('driver_id', 'future_driver_id')

    def _share_driver_partners(self, vals):
        """سائق المركبة جهة اتصال مشتركة لا مملوكة لفرع.

        أودو (hr) تُنشئ جهة اتصال العمل بشركة الموظف، أي الفرع. والمركبة
        مملوكة لشركة الأسطول، فأي شاشة تعرض سائقها لمستخدم الأسطول كانت
        تسقط بـ"سجلات سرية للغاية" على جهة الاتصال - قاعدة أودو
        res_partner_rule تحجب جهة اتصال شركة أخرى.

        تفريغ الشركة يجعلها مرئية للجميع، وهو المطلوب: السائق نفسه يعمل
        على مركبة الأسطول عند الفرع، ولا عزل مالياً في جهة الاتصال ذاتها
        (الفواتير والقيود تحتفظ بشركاتها)."""
        partner_ids = [
            vals[field] for field in self._DRIVER_FIELDS if vals.get(field)]
        if not partner_ids:
            return
        owned = self.env['res.partner'].sudo().browse(partner_ids).filtered(
            'company_id')
        if owned:
            owned.write({'company_id': False})

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._share_driver_partners(vals)
        return super().create(vals_list)

    def write(self, vals):
        """تحرّر المركبة يُنبّه أقدم طلب ينتظرها.

        هنا لا في كل مكان يُحرِّر مركبة (انتهاء عقد، رفض طلب، خروج
        مندوب، تصحيح يدوي): كلها تمر بكتابة recruitment_state، فمسك
        الحدث عند مصدره يغني عن تتبّعه في كل مستدعٍ - ولا يُنسى واحد."""
        self._share_driver_partners(vals)
        becoming_available = self.filtered(
            lambda v: v.recruitment_state != 'available'
        ) if vals.get('recruitment_state') == 'available' else self.browse()
        res = super().write(vals)
        for vehicle in becoming_available:
            self.env['recruitment.request'].sudo()._notify_vehicle_available(
                vehicle)
        return res

    def action_open_branch_transfer_wizard(self):
        self.ensure_one()
        return {
            'name': _('نقل لفرع آخر'),
            'type': 'ir.actions.act_window',
            'res_model': 'fleet.vehicle.branch.transfer.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_vehicle_id': self.id},
        }

    def action_view_branch_history(self):
        self.ensure_one()
        return {
            'name': _('تاريخ الفروع - %s') % self.display_name,
            'type': 'ir.actions.act_window',
            'res_model': 'fleet.vehicle.branch.history',
            'view_mode': 'list,form',
            'domain': [('vehicle_id', '=', self.id)],
            'context': {'default_vehicle_id': self.id},
        }
