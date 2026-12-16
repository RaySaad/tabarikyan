# -*- coding: utf-8 -*-
"""قراءة صفوف المنصات إلى الصيغة الموحّدة - بلا أودو، فتُختبر وحدها.

المفاتيح تُطبَّع قبل المطابقة: حروفٌ صغيرة بلا مسافاتٍ ولا رموز. فعمود
الملف المصدَّر `Total Delivery Orders` ومفتاح JSON `totalDeliveryOrders`
يصيران كلاهما `totaldeliveryorders` - فقائمةٌ واحدة تخدم الوكيل والملف.

ما يخص Keeta معروفٌ من بوابتها (2026-12-16): صفوف المناديب من
`staff/list/query` مؤكَّدة المفاتيح. أما الحضور فكان فارغاً يومها،
فمفاتيحه مأخوذةٌ من عناوين أعمدة الجدول - وأول بياناتٍ حقيقية تُراجَع
بها هذه القائمة.
"""
import datetime as dt
import re

import pytz

# pytz لا zoneinfo: ويندوز بلا قاعدة مناطق زمنية، وأودو يعتمد pytz أصلاً.
RIYADH = pytz.timezone('Asia/Riyadh')


def norm_key(key):
    return re.sub(r'[^a-z0-9]', '', str(key or '').lower())


# حقلٌ موحّد ← أسماؤه المحتملة (مطبَّعة). الأول الموجود يُؤخذ.
STAFF_KEYS = {
    'external_ref': ('riderid', 'courierid', 'externalref'),
    'staff_code': ('staffid', 'staffcode'),
    'name': ('name', 'ridername', 'couriername'),
    'login': ('mis', 'misaccount', 'login'),
    'identity_masked': ('identityid', 'idnumber', 'iqama', 'identitymasked'),
    'mobile_masked': ('mobile', 'mobilenumber', 'cellphonenumber',
                      'mobilemasked'),
    'city': ('cityname', 'currentcity', 'city'),
    'store': ('belongingstore', 'affiliatedstore', 'bindsitelist',
              'sitename', 'store'),
    'status': ('dutystatus', 'employmentstatus', 'status'),
    'joined_on': ('entrytime', 'registrationtime', 'joinedon'),
    'left_on': ('resigntime', 'jobexittime', 'lefton'),
}

DAILY_KEYS = {
    'external_ref': ('riderid', 'courierid', 'externalref'),
    'name': ('ridername', 'name', 'couriername'),
    'date': ('date', 'attendancedate', 'statdate', 'day'),
    'orders_delivered': ('totaldeliveryorders', 'deliveryordercount',
                         'finishordercount', 'ordersdelivered',
                         'deliveredorders'),
    'orders_cancelled': ('cancelordercount', 'orderscancelled',
                         'cancelledorders'),
    'required_days': ('requiredattendancedays', 'requireddays'),
    'present_days': ('actualattendancedays', 'presentdays', 'attendeddays'),
    'required_hours': ('requiredattendancedurationhours',
                       'requiredattendanceduration', 'requiredhours'),
    'worked_hours': ('actualattendancedurationhours',
                     'actualattendanceduration', 'workedhours',
                     'attendedhours'),
    'effective_hours': ('effectiveattendanceduration', 'effectivehours'),
    'leave_count': ('leavecount',),
    'leave_hours': ('leavedurationincludingcrossingdays', 'leaveduration',
                    'leavehours'),
    'late_count': ('latearrivalcount', 'latecount'),
    'late_minutes': ('latearrivalduration', 'lateminutes'),
    'early_leave_count': ('earlyleavecount',),
    'early_leave_minutes': ('earlyleaveduration', 'earlyleaveminutes'),
    'missed_punches': ('missedcheckinsandcheckouts', 'misscardcount',
                       'missedpunches'),
}

INTEGER_FIELDS = {'orders_delivered', 'orders_cancelled', 'leave_count',
                  'late_count', 'early_leave_count', 'missed_punches'}


def _pick(row, aliases):
    for alias in aliases:
        if alias in row and row[alias] not in (None, ''):
            return row[alias]
    return None


def to_number(value):
    """'1,250' و'12.5' و'-' و None. ما لا يُقرأ رقماً صفر لا خطأ: خانةٌ
    فارغة في تقريرٍ تعني لا شيء."""
    if value is None or isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(',', '')
    found = re.search(r'-?\d+(?:\.\d+)?', text)
    return float(found.group()) if found else 0.0


def to_date(value):
    """تاريخٌ من طابعٍ زمني (ثوانٍ أو ملّي) أو نصٍّ أو قيمة Excel.

    الطوابع تُقرأ بتوقيت الرياض: مندوبٌ سُجّل الساعة الواحدة فجراً
    بتوقيتنا سُجّل أمس بتوقيت غرينتش.
    """
    if value in (None, '', 0, '0'):
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, (int, float)) or re.fullmatch(r'\d{9,13}',
                                                         str(value)):
        number = float(value)
        if number <= 0:
            return None
        if number > 1e11:
            number /= 1000.0
        return dt.datetime.fromtimestamp(number, RIYADH).date()
    text = str(value).strip()
    text = re.sub(r'\s+at\s+', ' ', text)
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%d/%m/%Y', '%d-%m-%Y',
                '%d %b %Y', '%d %B %Y'):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    head = re.match(r'(\d{4}-\d{2}-\d{2})|(\d{1,2} [A-Za-z]{3,9} \d{4})',
                    text)
    if head:
        return to_date(head.group(0))
    raise ValueError('Unreadable date: %s' % text[:40])


def _ref(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def staff_values(raw):
    """صف مندوب ← قيم courier.kpi.account. صفٌّ بلا رقم مندوب يُرفض."""
    row = {norm_key(k): v for k, v in (raw or {}).items()}
    out = {key: _pick(row, aliases) for key, aliases in STAFF_KEYS.items()}
    out['external_ref'] = _ref(out['external_ref'])
    if not out['external_ref']:
        raise ValueError('Row without a courier ID')
    if not out['name'] and (row.get('firstname') or row.get('secondname')):
        out['name'] = ' '.join(filter(None, (row.get('firstname'),
                                             row.get('secondname'))))
    status = out.pop('status')
    # Keeta: dutyStatus 1 على رأس العمل. والملف المصدَّر يكتب Employed.
    if status is None:
        out['platform_state'] = 'active'
    elif isinstance(status, (int, float)) or str(status).isdigit():
        out['platform_state'] = 'active' if int(float(status)) == 1 \
            else 'left'
    else:
        out['platform_state'] = 'active' \
            if norm_key(status) in ('employed', 'active', 'working') \
            else 'left'
    store = out['store']
    if isinstance(store, list):
        names = [s.get('siteName') or s.get('name') for s in store
                 if isinstance(s, dict)]
        store = ', '.join(n for n in names if n)
    out['store'] = store or False
    for key in ('joined_on', 'left_on'):
        try:
            out[key] = to_date(out[key]) or False
        except ValueError:
            out[key] = False
    for key in ('staff_code', 'name', 'login', 'identity_masked',
                'mobile_masked', 'city'):
        out[key] = _ref(out[key]) or False
    return out


def daily_values(raw, default_date=None):
    """صف أداء ← (رقم المندوب، اسمه، التاريخ، قيم courier.kpi.daily)."""
    row = {norm_key(k): v for k, v in (raw or {}).items()}
    ref = _ref(_pick(row, DAILY_KEYS['external_ref']))
    if not ref:
        raise ValueError('Row without a courier ID')
    day = to_date(_pick(row, DAILY_KEYS['date'])) or default_date
    if not day:
        raise ValueError('Row without a date')
    vals = {}
    for field, aliases in DAILY_KEYS.items():
        if field in ('external_ref', 'name', 'date'):
            continue
        number = to_number(_pick(row, aliases))
        vals[field] = int(round(number)) if field in INTEGER_FIELDS \
            else number
    name = _ref(_pick(row, DAILY_KEYS['name'])) or False
    return ref, name, day, vals
