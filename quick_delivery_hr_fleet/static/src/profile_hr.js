/* «وثائقي» و«مسيّر راتبي» في تبويب «ملفي» من تطبيق المندوب.
 *
 * يُسجَّلان في window.qdProfile من جسر الموظفين: بلا هذا الجسر لا وثائق
 * ولا رواتب في التطبيق أصلاً. والنصوصُ عُقدٌ لا innerHTML - إلا
 * الأيقونات الثابتة المكتوبة هنا.
 */
(function () {
    'use strict';

    var EN = {
        'وثائقي': 'My documents',
        'لا وثائق مسجّلة بعد. أضف صورة رخصتك أو إقامتك.': 'No documents yet. Add a photo of your licence or iqama.',
        'سارية': 'Valid',
        'منتهية': 'Expired',
        'تنتهي اليوم': 'Expires today',
        'تنتهي بعد {n} يوم': 'Expires in {n} days',
        'بانتظار الاعتماد': 'Awaiting approval',
        'بلا تاريخ': 'No date',
        'تنتهي {d}': 'Expires {d}',
        'عرض الصورة': 'View photo',
        'رفع النسخة المجدّدة': 'Upload the renewed copy',
        'إضافة وثيقة': 'Add a document',
        'نوع الوثيقة': 'Document type',
        'صورة الوثيقة': 'Document photo',
        'تاريخ الانتهاء': 'Expiry date',
        'رقم الوثيقة (اختياري)': 'Document number (optional)',
        'إرسال للاعتماد': 'Send for approval',
        'إلغاء': 'Cancel',
        'اختر صورة الوثيقة': 'Choose the document photo',
        'جارٍ الرفع...': 'Uploading...',
        'تعذّر فتح الملف': 'Could not open the file',
        'مسيّر راتبي': 'My payslips',
        'لا قسائم رواتب معتمدة بعد.': 'No approved payslips yet.',
        'صافي الراتب': 'Net pay',
        'الاستحقاقات': 'Earnings',
        'الاستقطاعات': 'Deductions',
        'تحميل القسيمة PDF': 'Download payslip PDF',
        'من الموارد البشرية': 'From HR',
        'التقط صورة أو اختر ملفاً': 'Take a photo or choose a file'
    };
    var I18N = window.qdI18n;
    if (I18N && I18N.add) { I18N.add(EN); }

    function t(text, vars) {
        if (I18N && I18N.t) { return I18N.t(text, vars); }
        var out = text;
        Object.keys(vars || {}).forEach(function (key) {
            out = out.split('{' + key + '}').join(String(vars[key]));
        });
        return out;
    }
    function lang() { return I18N && I18N.lang ? I18N.lang() : 'ar'; }
    function locale() { return lang() === 'en' ? 'en-GB' : 'ar-u-ca-gregory-nu-latn'; }

    var API_DOCS = '/api/v1/driver/documents';
    var API_UPLOAD = '/api/v1/driver/documents/upload';
    var API_DOC_FILE = '/api/v1/driver/documents/{id}/file';
    var API_SLIPS = '/api/v1/driver/payslips';
    var API_SLIP_PDF = '/api/v1/driver/payslips/{id}/pdf';
    var MAX_SIDE = 1600;

    var ICON_DOC = '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="11" r="2"/><path d="M6 16c.6-1.4 1.7-2 3-2s2.4.6 3 2M14 10h4M14 13h3"/>';
    var ICON_PAY = '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M7 9v.01M17 15v.01"/>';

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) { node.className = className; }
        if (text !== undefined && text !== null) { node.textContent = text; }
        return node;
    }
    function app() { return window.qdApp || {}; }
    function toast(message, kind) { if (app().toast) { app().toast(message, kind); } }

    function call(url, body, asBlob) {
        if (navigator.onLine === false) {
            return Promise.reject(new Error(t('لا يوجد اتصال بالإنترنت')));
        }
        var payload = body || {};
        payload.lang = lang();
        return window.fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json',
                       'Authorization': 'Bearer ' + (app().token ? app().token() : '') },
            body: JSON.stringify(payload)
        }).then(function (response) {
            if (asBlob && response.ok) { return response.blob(); }
            return response.json().catch(function () { return {}; }).then(function (json) {
                if (response.status === 401 && json.code === 'session_expired' && app().expired) {
                    app().expired();
                }
                if (!response.ok) { throw new Error(json.error || t('تعذّر تنفيذ الطلب')); }
                return json;
            });
        });
    }

    function cardTop(card, iconSvg, tone, title) {
        var top = el('div', 'qp-card__top');
        var icon = el('span', 'qp-icon ' + tone);
        icon.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + iconSvg + '</svg>';
        top.appendChild(icon);
        top.appendChild(el('h3', 'qp-card__title', title));
        card.appendChild(top);
    }

    function formatDate(value) {
        if (!value) { return ''; }
        var date = new Date(value + 'T00:00:00');
        if (isNaN(date.getTime())) { return value; }
        return date.toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' });
    }

    function openBlob(blob, name) {
        var url = URL.createObjectURL(blob);
        var link = document.createElement('a');
        link.href = url;
        link.target = '_blank';
        link.rel = 'noopener';
        if (name) { link.download = name; }
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
    }

    // صورةُ الجوال أربعةُ ميغابايت وأكثر: تُصغَّر قبل الرفع على باقة الجوال.
    function readFile(file) {
        return new Promise(function (resolve, reject) {
            var reader = new FileReader();
            reader.onerror = function () { reject(new Error(t('اختر صورة الوثيقة'))); };
            reader.onload = function () {
                var dataUrl = reader.result;
                if (!/^data:image\/(jpeg|png|webp)/.test(dataUrl)) {
                    resolve(dataUrl);
                    return;
                }
                var img = new Image();
                img.onload = function () {
                    var scale = Math.min(1, MAX_SIDE / Math.max(img.width, img.height));
                    if (scale === 1 && file.size < 1500000) { resolve(dataUrl); return; }
                    var canvas = document.createElement('canvas');
                    canvas.width = Math.round(img.width * scale);
                    canvas.height = Math.round(img.height * scale);
                    canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
                    resolve(canvas.toDataURL('image/jpeg', 0.85));
                };
                img.onerror = function () { resolve(dataUrl); };
                img.src = dataUrl;
            };
            reader.readAsDataURL(file);
        });
    }

    // ================================================================ الوثائق
    var docCard = el('div', 'qd-card qp-card qph-docs');
    var docs = null;
    var docTypes = [];
    var openRow = null;

    function statusPill(row) {
        if (row.pending) { return el('span', 'qr-pill tone-info', t('بانتظار الاعتماد')); }
        if (row.status === 'expired') { return el('span', 'qr-pill tone-bad', t('منتهية')); }
        if (row.status === 'expiring') {
            return el('span', 'qr-pill tone-warn', row.days_left === 0
                ? t('تنتهي اليوم') : t('تنتهي بعد {n} يوم', { n: row.days_left }));
        }
        if (row.status === 'no_expiry') { return el('span', 'qr-pill tone-mute', t('بلا تاريخ')); }
        return el('span', 'qr-pill tone-ok', t('سارية'));
    }

    function uploadForm(container, row) {
        container.textContent = '';
        var form = el('div', 'qph-form');
        var typeSelect = null;
        if (!row) {
            form.appendChild(el('label', 'qd-label', t('نوع الوثيقة')));
            typeSelect = el('select', 'qr-input');
            docTypes.forEach(function (type) {
                var option = el('option', '', type.label);
                option.value = type.code;
                typeSelect.appendChild(option);
            });
            form.appendChild(typeSelect);
        }
        form.appendChild(el('label', 'qd-label', t('صورة الوثيقة')));
        // الحقلُ الأصليّ مخفيّ: نصُّه بلغة المتصفح ("Choose File") لا بلغة
        // المندوب. وزرٌّ بلغته يفتحه ويُظهر اسمَ ما اختير.
        var file = el('input', 'qph-file');
        file.type = 'file';
        file.accept = 'image/*,application/pdf';
        var pick = el('button', 'qd-btn qd-btn--ghost qph-pick', t('التقط صورة أو اختر ملفاً'));
        pick.type = 'button';
        pick.addEventListener('click', function () { file.click(); });
        file.addEventListener('change', function () {
            pick.textContent = file.files && file.files[0]
                ? '✓ ' + file.files[0].name : t('التقط صورة أو اختر ملفاً');
            pick.classList.toggle('is-picked', !!(file.files && file.files[0]));
        });
        form.appendChild(file);
        form.appendChild(pick);
        form.appendChild(el('label', 'qd-label', t('تاريخ الانتهاء')));
        var expiry = el('input', 'qr-input');
        expiry.type = 'date';
        expiry.min = new Date().toISOString().slice(0, 10);
        form.appendChild(expiry);
        form.appendChild(el('label', 'qd-label', t('رقم الوثيقة (اختياري)')));
        var number = el('input', 'qr-input');
        number.type = 'text';
        number.maxLength = 40;
        number.dir = 'ltr';
        if (row && row.number) { number.value = row.number; }
        form.appendChild(number);

        var actions = el('div', 'qph-actions');
        var send = el('button', 'qd-btn qd-btn--primary', t('إرسال للاعتماد'));
        send.type = 'button';
        var cancel = el('button', 'qd-btn qd-btn--ghost', t('إلغاء'));
        cancel.type = 'button';
        cancel.addEventListener('click', function () { openRow = null; renderDocs(); });
        send.addEventListener('click', function () {
            if (!file.files || !file.files[0]) {
                toast(t('اختر صورة الوثيقة'), 'error');
                return;
            }
            send.disabled = true;
            send.textContent = t('جارٍ الرفع...');
            readFile(file.files[0]).then(function (dataUrl) {
                var body = { photo_base64: dataUrl, expiry_date: expiry.value || false,
                             number: number.value || '' };
                if (row && row.id) { body.document_id = row.id; }
                else { body.doc_type = row ? row.type : typeSelect.value; }
                return call(API_UPLOAD, body);
            }).then(function (res) {
                docs = res.documents || [];
                openRow = null;
                renderDocs();
                toast(res.message || t('بانتظار الاعتماد'), 'ok');
            }).catch(function (error) {
                toast((error && error.message) || t('تعذّر تنفيذ الطلب'), 'error');
                send.disabled = false;
                send.textContent = t('إرسال للاعتماد');
            });
        });
        actions.appendChild(send);
        actions.appendChild(cancel);
        form.appendChild(actions);
        container.appendChild(form);
    }

    function renderDocs() {
        docCard.textContent = '';
        cardTop(docCard, ICON_DOC, 'tone-blue', t('وثائقي'));
        if (docs === null) { return; }
        if (!docs.length && openRow !== 'new') {
            docCard.appendChild(el('p', 'qp-hint', t('لا وثائق مسجّلة بعد. أضف صورة رخصتك أو إقامتك.')));
        }
        var list = el('div', 'qph-list');
        docs.forEach(function (row) {
            var key = row.id ? 'd' + row.id : 'x' + row.type;
            var item = el('div', 'qph-row' + (openRow === key ? ' is-open' : ''));
            var line = el('button', 'qph-row__line');
            line.type = 'button';
            var text = el('div', 'qph-row__text');
            text.appendChild(el('div', 'qph-row__title', row.label));
            var sub = row.expiry_date ? t('تنتهي {d}', { d: formatDate(row.expiry_date) }) : '';
            if (row.source === 'employee') { sub += (sub ? ' · ' : '') + t('من الموارد البشرية'); }
            if (sub) { text.appendChild(el('div', 'qph-row__sub', sub)); }
            line.appendChild(text);
            line.appendChild(statusPill(row));
            line.addEventListener('click', function () {
                openRow = openRow === key ? null : key;
                renderDocs();
            });
            item.appendChild(line);
            if (openRow === key) {
                var body = el('div', 'qph-row__body');
                if (row.number) { body.appendChild(el('div', 'qph-row__sub', row.number)); }
                var buttons = el('div', 'qph-actions');
                if (row.has_file) {
                    var view = el('button', 'qd-btn qd-btn--ghost', t('عرض الصورة'));
                    view.type = 'button';
                    view.addEventListener('click', function () {
                        call(API_DOC_FILE.replace('{id}', row.id), {}, true).then(function (blob) {
                            openBlob(blob);
                        }).catch(function () { toast(t('تعذّر فتح الملف'), 'error'); });
                    });
                    buttons.appendChild(view);
                }
                if (!row.pending) {
                    var renew = el('button', 'qd-btn qd-btn--primary', t('رفع النسخة المجدّدة'));
                    renew.type = 'button';
                    renew.addEventListener('click', function () { uploadForm(body, row); });
                    buttons.appendChild(renew);
                }
                body.appendChild(buttons);
                item.appendChild(body);
            }
            list.appendChild(item);
        });
        docCard.appendChild(list);
        if (openRow === 'new') {
            var holder = el('div', 'qph-row__body');
            docCard.appendChild(holder);
            uploadForm(holder, null);
        } else {
            var add = el('button', 'qd-btn qd-btn--ghost qph-add', t('إضافة وثيقة'));
            add.type = 'button';
            add.addEventListener('click', function () { openRow = 'new'; renderDocs(); });
            docCard.appendChild(add);
        }
    }

    function loadDocs() {
        call(API_DOCS).then(function (res) {
            docs = res.documents || [];
            docTypes = res.types || [];
            // تنبيهٌ على التبويب ما دامت وثيقةٌ منتهيةً أو تنتهي.
            var alerting = docs.filter(function (row) {
                return !row.pending && (row.status === 'expired' || row.status === 'expiring');
            }).length;
            if (window.qdTabs && alerting) { window.qdTabs.badge('profile', alerting); }
            renderDocs();
        }).catch(function () { /* القسمُ يبقى بلا قائمة */ });
    }

    // ================================================================ الرواتب
    var slipCard = el('div', 'qd-card qp-card qph-slips hidden');
    var slips = null;
    var openSlip = null;

    function money(value, currency) {
        var number = Number(value || 0);
        return number.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 })
            + ' ' + (currency || 'ر.س');
    }

    function monthName(slip) {
        var date = new Date((slip.date_to || slip.date_from) + 'T00:00:00');
        if (isNaN(date.getTime())) { return slip.name; }
        return date.toLocaleDateString(locale(), { month: 'long', year: 'numeric' });
    }

    function renderSlips() {
        slipCard.textContent = '';
        cardTop(slipCard, ICON_PAY, 'tone-green', t('مسيّر راتبي'));
        if (!slips.length) {
            slipCard.appendChild(el('p', 'qp-hint', t('لا قسائم رواتب معتمدة بعد.')));
            return;
        }
        var list = el('div', 'qph-list');
        slips.forEach(function (slip) {
            var item = el('div', 'qph-row' + (openSlip === slip.id ? ' is-open' : ''));
            var line = el('button', 'qph-row__line');
            line.type = 'button';
            var text = el('div', 'qph-row__text');
            text.appendChild(el('div', 'qph-row__title', monthName(slip)));
            text.appendChild(el('div', 'qph-row__sub', slip.name));
            line.appendChild(text);
            line.appendChild(el('strong', 'qph-net', money(slip.net, slip.currency)));
            line.addEventListener('click', function () {
                openSlip = openSlip === slip.id ? null : slip.id;
                renderSlips();
            });
            item.appendChild(line);
            if (openSlip === slip.id) {
                var body = el('div', 'qph-row__body');
                [['الاستحقاقات', slip.earnings, ''], ['الاستقطاعات', slip.deductions, '-']]
                    .forEach(function (group) {
                        if (!group[1] || !group[1].length) { return; }
                        body.appendChild(el('div', 'qph-group', t(group[0])));
                        group[1].forEach(function (entry) {
                            var row = el('div', 'qph-line');
                            row.appendChild(el('span', '', entry.name));
                            row.appendChild(el('span', group[2] ? 'qph-minus' : '',
                                               group[2] + money(entry.amount, slip.currency)));
                            body.appendChild(row);
                        });
                    });
                var total = el('div', 'qph-line qph-total');
                total.appendChild(el('span', '', t('صافي الراتب')));
                total.appendChild(el('span', '', money(slip.net, slip.currency)));
                body.appendChild(total);
                var pdf = el('button', 'qd-btn qd-btn--ghost', t('تحميل القسيمة PDF'));
                pdf.type = 'button';
                pdf.addEventListener('click', function () {
                    pdf.disabled = true;
                    call(API_SLIP_PDF.replace('{id}', slip.id), {}, true).then(function (blob) {
                        openBlob(blob, 'payslip-' + slip.id + '.pdf');
                    }).catch(function () { toast(t('تعذّر فتح الملف'), 'error'); })
                        .then(function () { pdf.disabled = false; });
                });
                body.appendChild(pdf);
                item.appendChild(body);
            }
            list.appendChild(item);
        });
        slipCard.appendChild(list);
    }

    function loadSlips() {
        call(API_SLIPS).then(function (res) {
            // بلا تطبيق رواتب: لا قسمَ أصلاً.
            slipCard.classList.toggle('hidden', !res.available);
            if (!res.available) { return; }
            slips = res.payslips || [];
            renderSlips();
        }).catch(function () { slipCard.classList.add('hidden'); });
    }

    function register() {
        if (!window.qdProfile) { return false; }
        window.qdProfile.register({ id: 'documents', order: 10, el: docCard, refresh: loadDocs });
        window.qdProfile.register({ id: 'payslips', order: 20, el: slipCard, refresh: loadSlips });
        renderDocs();
        if (I18N && I18N.onChange) {
            I18N.onChange(function () {
                renderDocs();
                if (slips) { renderSlips(); }
            });
        }
        return true;
    }

    if (!register()) {
        document.addEventListener('DOMContentLoaded', register);
    }
}());
