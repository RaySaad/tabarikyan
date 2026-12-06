# -*- coding: utf-8 -*-
"""العنوان الوطني السعودي: ما يصل به المندوب إلى الباب.

الإحداثيتان تكفيان الخوارزمية ولا تكفيان الرجل. نقطةٌ على خريطة في
حيٍّ سكنيّ تضع المندوب في شارعٍ فيه عشرون مدخلاً، ويبقى يدور ويتصل -
وهذا أكثر ما يُهدر من وقت التوصيل في الرياض وجدة، لا الطريق إليها.

والسوق هنا تتكلّم بالعنوان الوطني: **الرمز المختصر** - أربعة أحرف
وأربعة أرقام - يُلصق في أي تطبيق خرائط فيصل إلى المبنى بعينه. ومعه
الحيُّ ورقم المبنى والرمز البريدي. وكلُّ تاجرٍ سعودي يحمل هذه الحقول
في نظامه أصلاً، فكنّا نرمي ما يُرسله ونُبقي "وصف العنوان" نصّاً
حرّاً يكتبه موظّف.

**واللِّين مقصود في الباب**: رمزٌ مختصر مُشوَّه لا يُسقط الشحنة. يُطرح
ويُسجَّل في السجل، وتمضي الشحنة ببقية عنوانها - فحقلُ راحةٍ اختياري
لا يُردّ عليه طردٌ له عميلٌ ينتظر. أما ما يُكتب بيدٍ في غرفة العمليات
فيُرفض وقتَه: عينٌ ترى وتُصحّح الآن، خيرٌ من مندوبٍ يُرسَل غداً إلى
مبنى غيره.
"""
import logging
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# أربعة أحرف ثم أربعة أرقام: RRRD2929. والفراغات والشُّرَط تُنزع قبل
# الفحص - أنظمة التجّار تكتبه "RRRD 2929" و"RRRD-2929" كما تشاء.
SHORT_ADDRESS_RE = re.compile(r'^[A-Z]{4}[0-9]{4}$')
SHORT_ADDRESS_CLEAN_RE = re.compile(r'[^A-Za-z0-9]')


def normalise_short_address(value):
    """الرمز مُكبَّراً بلا فواصل، أو '' إن لم يكن رمزاً.

    تُرجع '' لا None: القيمة تُكتب في حقل Char، و None تعني "لا
    تُكتب" في بعض المسارات و"امسح" في غيرها.
    """
    cleaned = SHORT_ADDRESS_CLEAN_RE.sub('', str(value or '')).upper()
    return cleaned if SHORT_ADDRESS_RE.match(cleaned) else ''


class QuickDeliveryOrderAddress(models.Model):
    _inherit = 'quick.delivery.order'

    customer_short_address = fields.Char(
        string='Short address', size=8, index=True,
        help='National address: four letters and four digits (like RRRD2929). '
             'Paste it into any maps app and it lands on the building itself.')
    customer_district = fields.Char(string='District')
    customer_street = fields.Char(string='Street')
    customer_building_no = fields.Char(string='Building number')
    customer_postal_code = fields.Char(string='Postal code')
    customer_extra_no = fields.Char(string='Additional number')

    # للمندوب سطرٌ واحد يقرؤه ويُنسخ بضغطة، لا ستة حقول يجمعها بعينه
    # وهو واقف. ومخزَّن لأنه يُبحث فيه ويُطبع في قوائم الحمولة.
    customer_full_address = fields.Char(
        string='National address', compute='_compute_customer_full_address',
        store=True)

    @api.depends('customer_building_no', 'customer_street',
                 'customer_district', 'customer_city',
                 'customer_postal_code', 'customer_extra_no',
                 'customer_short_address')
    def _compute_customer_full_address(self):
        for rec in self:
            # ترتيب العنوان الوطني الرسمي: المبنى، الشارع، الحي،
            # المدينة، البريدي - الإضافي.
            head = ' '.join(part for part in (
                rec.customer_building_no, rec.customer_street) if part)
            parts = [part for part in (head, rec.customer_district,
                                       rec.customer_city) if part]
            tail = '-'.join(part for part in (rec.customer_postal_code,
                                              rec.customer_extra_no) if part)
            if tail:
                parts.append(tail)
            line = '، '.join(parts)
            if rec.customer_short_address:
                line = ('%s (%s)' % (line, rec.customer_short_address)
                        if line else rec.customer_short_address)
            rec.customer_full_address = line

    @api.constrains('customer_short_address')
    def _check_short_address(self):
        """ما يُكتب بيدٍ يُرفض وقتَه.

        والباب ليس هنا: الوارد من أنظمة التجّار يُطبَّع ويُطرح
        المُشوَّه منه قبل الوصول إلى هذا القيد - انظر
        _qd_address_vals.
        """
        for rec in self:
            value = rec.customer_short_address
            if value and not SHORT_ADDRESS_RE.match(value):
                raise ValidationError(_('Short address "%s" is not in '
                                        'national address format: four '
                                        'letters then four digits, like '
                                        'RRRD2929.') % value)

    @api.model
    def _qd_address_vals(self, data, label=''):
        """حقول العنوان الوطني من حمولة واردة - بلا رفض.

        تقبل صيغتَي المفاتيح: snake_case وcamelCase. فالوسطاء يكتبون
        shortAddress في وثائقهم، ومن يرفض شحنةً على حرفٍ كبير فليس
        حارساً.
        """
        if not isinstance(data, dict):
            return {}
        vals = {}
        for field, keys in (
            ('customer_district', ('district', 'districtName')),
            ('customer_street', ('street', 'streetName')),
            ('customer_building_no', ('building_no', 'buildingNumber',
                                      'buildingNo')),
            ('customer_postal_code', ('postal_code', 'postalCode', 'zip')),
            ('customer_extra_no', ('extra_no', 'additionalNumber',
                                   'additionalNo')),
        ):
            for key in keys:
                if data.get(key):
                    vals[field] = str(data[key]).strip()[:64]
                    break
        raw = (data.get('short_address') or data.get('shortAddress')
               or data.get('nationalAddress'))
        if raw:
            code = normalise_short_address(raw)
            if code:
                vals['customer_short_address'] = code
            else:
                # يُسجَّل ولا يُرفض: شحنةٌ لها عميلٌ ينتظر أغلى من حقل
                # راحةٍ اختياري، والسجل يُصلح الربط لاحقاً.
                _logger.info('رمز مختصر مُشوَّه%s: %r - طُرح.',
                             (' (%s)' % label) if label else '', raw)
        return vals
