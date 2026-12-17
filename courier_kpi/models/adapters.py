# -*- coding: utf-8 -*-
"""قراءة صفوف المنصات إلى الصيغة الموحّدة - بلا أودو، فتُختبر وحدها.

المفاتيح تُطبَّع قبل المطابقة: حروفٌ صغيرة بلا مسافاتٍ ولا رموز. فعمود
الملف المصدَّر `Total Delivery Orders` ومفتاح JSON `totalDeliveryOrders`
يصيران كلاهما `totaldeliveryorders` - فقائمةٌ واحدة تخدم الوكيل والملف.

ما يخص Keeta معروفٌ من بوابتها (2026-12-16): صفوف المناديب من
`staff/list/query` مؤكَّدة المفاتيح. أما الحضور فكان فارغاً يومها،
فأُخذت مفاتيحه من عناوين الأعمدة - ثم تأكّدت من ردٍّ حقيقي (2026-12-17):
صف «التجميع اليومي» لا يعطي أعداداً بل مُدَداً ونصوصاً - التأخير بالساعات
(0.43)، والبصمة نصٌّ بلغة البوابة («17/12/2026، 12:56:08 م») - فتُشتقّ
منه الأعداد هنا (keeta_attendance).
"""
import datetime as dt
import re
import unicodedata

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
                       'requiredattendanceduration', 'arrangetimeduration',
                       'requiredhours'),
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


_AMPM = {'ص': 'AM', 'م': 'PM', 'am': 'AM', 'pm': 'PM'}


def clean_text(value):
    """النصّ كما تكتبه البوابة بالعربية يحمل ما لا يُرى: علامات الاتجاه
    (U+200F وU+061C) ومسافاتٍ خاصة (U+00A0 وU+202F قبل «م»). تبدو في
    الشاشة كالنص العادي، ويفشل بها التحليل - وقد أسقطت صفوف حضورٍ حقيقية.
    فتُحذف علامات التنسيق كلُّها (Cf)، وتصير كل مسافةٍ مسافةً عادية."""
    text = ''.join(
        ' ' if unicodedata.category(ch) == 'Zs' else ch
        for ch in str(value or '')
        if unicodedata.category(ch) != 'Cf')
    return re.sub(r'\s+', ' ', text).strip()
_ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


_TIME_FORMATS = (
    # الإنجليزية في البوابة: «17 Dec 2026 at 13:10:29» (رأيناها في تاريخ
    # التسجيل)، والعربية: «17/12/2026، 1:10:29 م».
    '%d %b %Y %H:%M:%S', '%d %b %Y %H:%M', '%d %B %Y %H:%M:%S',
    '%d %b %Y %I:%M:%S %p', '%b %d %Y %I:%M:%S %p', '%b %d %Y %H:%M:%S',
    '%d/%m/%Y %I:%M:%S %p', '%d/%m/%Y %I:%M %p', '%d/%m/%Y %H:%M:%S',
    '%d/%m/%Y %H:%M', '%m/%d/%Y %I:%M:%S %p', '%m/%d/%Y %H:%M:%S',
    '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y/%m/%d %H:%M:%S',
)


def portal_datetime(value, near=None):
    """«17/12/2026، 12:56:08 م» أو «17/12/2026, 12:56:08 PM» بتوقيت الرياض
    ← datetime بتوقيت UTC بلا منطقة، كما يخزّن أودو. الفارغ None."""
    if value in (None, ''):
        return None
    if isinstance(value, (int, float)):
        moment = dt.datetime.fromtimestamp(
            value / 1000.0 if value > 1e11 else value, RIYADH)
        return moment.astimezone(pytz.utc).replace(tzinfo=None)
    text = clean_text(value).translate(_ARABIC_DIGITS).replace('،', ',')
    marker = re.search(r'(ص|م|am|pm)\s*$', text, re.I)
    suffix = ''
    if marker:
        suffix = ' ' + _AMPM[marker.group(1).lower()]
        text = text[:marker.start()].strip()
    text = re.sub(r'\s+at\s+', ' ', text.replace(',', ' '), flags=re.I)
    text = re.sub(r'\s+', ' ', text).strip() + suffix
    # 05/12 يوم وشهر أم شهر ويوم؟ اليوم المطلوب يحسم: يُؤخذ أقرب قراءةٍ
    # إليه (الوردية الليلية تعبر منتصف الليل، فيومٌ قبله أو بعده مقبول).
    readings = []
    for fmt in _TIME_FORMATS:
        try:
            readings.append(dt.datetime.strptime(text, fmt))
        except ValueError:
            continue
    if not readings:
        raise ValueError('Unreadable time: %s' % str(value)[:40])
    local = readings[0]
    if near:
        local = min(readings, key=lambda r: abs((r.date() - near).days))
    return RIYADH.localize(local).astimezone(pytz.utc).replace(tzinfo=None)


def _safe_time(value, near=None):
    try:
        return portal_datetime(value, near)
    except ValueError:
        return None


def keeta_attendance(row, day, vals, today=None):
    """صف «التجميع اليومي» من Keeta ← الأعداد التي لا يعطيها.

    - مجدول: له ساعاتٌ مطلوبة. حاضر: له بصمة دخول أو ساعات حضور.
    - التأخير والخروج المبكر يأتيان بالساعات فيُحفظان دقائق، وكلُّ يومٍ
      فيه تأخيرٌ مرةُ تأخيرٍ واحدة.
    - بصمةٌ ناقصة: دخل ولم يسجّل انصرافاً - في يومٍ انتهى فقط، فاليوم
      الجاري لم ينتهِ دوامه بعد.
    """
    if 'arrangetimeduration' not in row and 'startworktime' not in row:
        return vals
    # وقتٌ لا يُقرأ لا يُسقط الصف: الحضور نفسه يبقى معلوماً من وجود
    # البصمة، ويُترك الوقت فارغاً - خيرٌ من يومٍ كامل يضيع.
    started = bool(clean_text(row.get('startworktime')))
    check_in = _safe_time(row.get('startworktime'), day)
    check_out = _safe_time(row.get('endworktime'), day)
    late_hours = to_number(row.get('arrivelateduration'))
    early_hours = to_number(row.get('leaveearlyduration'))
    today = today or dt.datetime.now(RIYADH).date()
    vals.update({
        'required_days': 1.0 if vals.get('required_hours') else 0.0,
        'present_days': 1.0 if (started or vals.get('worked_hours'))
        else 0.0,
        'late_minutes': round(late_hours * 60, 1),
        'late_count': 1 if late_hours > 0 else 0,
        'early_leave_minutes': round(early_hours * 60, 1),
        'early_leave_count': 1 if early_hours > 0 else 0,
        'missed_punches': 1 if (started and not clean_text(
            row.get('endworktime')) and day < today) else 0,
        'check_in': check_in or False,
        'check_out': check_out or False,
        'shift': _ref(row.get('arrangerange')) or False,
        'attendance_status': _ref(row.get('statusdesc')) or False,
    })
    return vals


def daily_values(raw, default_date=None, today=None):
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
    vals = keeta_attendance(row, day, vals, today)
    name = _ref(_pick(row, DAILY_KEYS['name'])) or False
    return ref, name, day, vals
