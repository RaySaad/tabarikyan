/* تطبيق المندوب - جافاسكربت خام، بلا إطار ولا مكتبة خارجية.
 *
 * بديل تطبيق Flutter/APK: نفس الوظائف، بلا توزيع ملف ولا تحديث يدوي
 * على كل جهاز - المندوب يفتح الرابط، يُثبّته على الشاشة الرئيسية، ثم
 * يدخل بجواله ورمزه السري.
 */
(function () {
    'use strict';

    // ==================================================================
    // اللغة
    // ==================================================================
    /**
     * العربيةُ هي المفتاح، والإنجليزيةُ جدولٌ بإزائها.
     *
     * وهذا عكسُ المعتاد لسببين: النصُّ العربي مكتوبٌ في موضعه فيُقرأ
     * الكودُ كما يُقرأ على الشاشة، ولا تُختلق مئةُ مفتاحٍ رمزيّ
     * يُخطأ في أحدها فيظهر فراغ. **ومفتاحٌ بلا ترجمة يعرض العربية
     * لا فراغاً** - فالنقصُ يُقرأ ولا يُعطّل.
     *
     * ومندوبو أساطيل السعودية أكثرُهم غيرُ ناطقين بالعربية: شاشةٌ
     * عربيةٌ فقط تجعل الرجل يحفظ مواضعَ الأزرار ويضغط بالعادة لا
     * بالقراءة - ويضغط الخطأ حين تتغيّر الشاشة.
     */
    var EN = {
        // الدخول والحالة
        'أدخل رقم الجوال ورمز الدخول': 'Enter your phone number and PIN',
        'رقم الجوال ناقص - اكتبه كاملاً (مثل 05XXXXXXXX)':
            'Phone number incomplete - type it in full (e.g. 05XXXXXXXX)',
        'جاري الدخول...': 'Signing in...',
        'تعذّر الدخول': 'Sign-in failed',
        'دخول': 'Sign in',
        'مندوب التوصيل': 'Delivery driver',
        'في مهمة توصيل': 'On a delivery',
        'متاح لاستقبال الطلبات': 'Available for orders',
        'غير متصل - لا تصلك طلبات': 'Offline - no orders will reach you',
        'انتهت الجلسة - يُرجى الدخول من جديد':
            'Session expired - please sign in again',
        'لا تخرج وعليك طلب لم يُغلق بعد':
            'Do not sign out while an order is still open',

        // الأخطاء العامة
        'رد غير مفهوم من الخادم': 'Unreadable response from the server',
        'تعذّر تنفيذ الطلب': 'The request could not be completed',
        'لا يوجد اتصال بالخادم - سنعيد المحاولة':
            'No connection to the server - we will retry',
        'حدث خطأ': 'Something went wrong',
        'راجع غرفة العمليات': 'Contact the dispatch room',
        'لا مفتاح دفع': 'No push key',
        'صلاحية الموقع مرفوضة - لن تصلك طلبات قريبة حتى تسمح بالموقع من إعدادات المتصفح':
            'Location permission denied - nearby orders will not reach you '
            + 'until you allow location in your browser settings',

        // الصندوق الصادر
        'خطوةٌ محفوظة على جوالك - لم تُرسل بعد':
            '1 step saved on your phone - not sent yet',
        '{n} خطوات محفوظة على جوالك - لم تُرسل بعد':
            '{n} steps saved on your phone - not sent yet',
        'خطوةٌ محفوظة مضى عليها وقت طويل فحُذفت - أبلغ غرفة العمليات':
            'A saved step was too old and was discarded - tell the dispatch room',
        'أُرسل ما كان محفوظاً على جوالك': 'What was saved on your phone has been sent',
        'خطوة محفوظة لم تُقبل: {why}': 'A saved step was not accepted: {why}',
        'محفوظ على جوالك - بانتظار الشبكة': 'Saved on your phone - waiting for network',
        'لا شبكة الآن - حُفظ على جوالك وسيُرسل تلقائياً':
            'No network - saved on your phone and will be sent automatically',
        'لا شبكة ولا مساحة للحفظ - أعد المحاولة بعد قليل':
            'No network and no room to save - try again shortly',

        // الإشعارات
        'طلب توصيل بانتظارك': 'A delivery order is waiting for you',
        'لم يُفتح بعد - افتح التطبيق': 'Not opened yet - open the app',
        'طلب توصيل جديد': 'New delivery order',
        'اضغط لفتح التطبيق واستلام الطلب': 'Tap to open the app and take the order',

        // الشاشة الفارغة
        'متاح وبانتظار أقرب طلب': 'Available - waiting for the nearest order',
        'أبقِ التطبيق مفتوحاً، وسيصلك تنبيه صوتي عند وصول طلب قريب منك.':
            'Keep the app open and you will hear an alert when an order near you arrives.',
        'بانتظار حمولتك من المستودع': 'Waiting for your warehouse load',
        'امسح الطرود التي أخذتها من مستودع التاجر لتُسجَّل في عهدتك، أو انتظر حمولةً يمسحها مستودعنا باسمك.':
            'Scan the parcels you took from the merchant warehouse to put them '
            + 'in your custody, or wait for a load our warehouse scans to your name.',

        // خطوات الطلب
        'التوجّه إلى فرع {store}': 'Head to {store}',
        'التاجر': 'the merchant',
        'التوجّه إلى موقع العميل': 'Head to the customer',
        'البضاعة معك - لا استلام من فرع':
            'The goods are already with you - no branch pickup',
        'عدد الأكياس: {n}': 'Bags: {n}',
        'وصلت إلى الفرع': 'I have arrived at the branch',
        'استلمت الأكياس - بدء التوصيل': 'Bags collected - start delivery',
        'تأكيد التسليم للعميل': 'Confirm delivery to the customer',
        'تم - الطلب لك': 'Done - the order is yours',
        'تم تسليم الطلب - أحسنت': 'Order delivered - well done',
        'رُدّ الطلب - سيُسنَد لمندوب آخر':
            'Order declined - it will go to another driver',
        'سُجِّل تعذّر التسليم': 'Delivery failure recorded',
        'بانتظار رد العميل': 'Waiting for the customer to answer',
        'بانتظار رد العميل ({n})': 'Waiting for the customer to answer ({n})',
        'اتصل بكل عميل مرة على الأقل كل يوم. إن ردّ، اضغط «ردّ العميل» وأكمل التسليم.':
            'Call each customer at least once a day. If they answer, tap '
            + '"Customer answered" and finish the delivery.',
        'اليوم {day} من {days}': 'Day {day} of {days}',
        'المحاولات: {n}': 'Attempts: {n}',
        'لم تتصل به اليوم': 'Not called today',
        'اتصلت اليوم': 'Called today',
        'لم يرد': 'No answer',
        'ردّ العميل - أكمل التسليم': 'Customer answered - deliver',
        'سُجّلت المحاولة - اليوم {day} من {days}. الطلب في «بانتظار رد العميل»':
            'Attempt recorded - day {day} of {days}. The order is in '
            + '"Waiting for the customer"',
        'عاد الطلب إلى شاشة التسليم': 'The order is back on the delivery screen',
        'لن يُغلق الطلب: يبقى معك {days} أيام تعاود فيها الاتصال بالعميل كل يوم، ويمكنك أخذ طلبات أخرى.':
            'The order will not close: it stays with you for {days} days to '
            + 'call the customer again each day, and you can take other orders.',
        'تسجيل محاولة - سأعاود الاتصال': 'Record the attempt - I will call again',
        'السلام عليكم، مندوب التوصيل - حاولت الاتصال بك لتسليم طلبك رقم {ref}. متى يناسبك؟':
            'Hello, this is the delivery driver - I tried to call you to '
            + 'deliver your order {ref}. When suits you?',
        'تجاوز الوقت المستهدف': 'Past the target time',
        'الوقت المتبقي للتسليم': 'Time left to deliver',
        '{n} ثانية': '{n} sec',
        'لحظات': 'moments',
        'جاري الإرسال...': 'Sending...',

        // العميل والعنوان
        'بلا وصف عنوان': 'No address notes',
        'نُسخ': 'Copied',
        'نُسخ العنوان': 'Address copied',
        'تعذّر النسخ - اضغط على النص مطوّلاً':
            'Copy failed - press and hold the text',
        'السلام عليكم، مندوب التوصيل - معي طلبك رقم {ref}. أنا في الطريق إليك.':
            'Hello, this is your delivery driver - I have your order {ref} '
            + 'and I am on my way.',
        'مطلوب تحصيل: {amount}': 'Collect on delivery: {amount}',
        'تحصيل {amount}': 'COD {amount}',
        '{amount} ر.س': 'SAR {amount}',
        '{n} كم': '{n} km',
        '{n} م': '{n} m',

        // الإثبات
        'أدخل رمز التحقق من العميل أو صوّر الطلب عند الباب':
            "Enter the customer's verification code, or photograph the order at the door",
        'صوّر الطلب عند الباب': 'Photograph the order at the door',
        'تم التقاط صورة الإثبات ✓': 'Proof photo captured ✓',
        'تعذّر قراءة الصورة': 'The image could not be read',
        'الملف ليس صورة': 'That file is not an image',

        // المسح
        'امسح الشحنة': 'Scan the shipment',
        'امسح الرمز أو اكتبه': 'Scan the code or type it',
        'جاري التحقّق...': 'Checking...',
        'الكاميرا غير متاحة - اكتب الرقم': 'Camera unavailable - type the number',
        'تعذّر فتح الكاميرا - اكتب الرقم': 'Camera would not open - type the number',
        'امسح للتأكّد أنها شحنتك. الاستلام يُسجَّل بالمسح بعد وصولك الفرع.':
            'Scan to confirm it is your shipment. Pickup is recorded by scanning '
            + 'once you reach the branch.',
        'امسح الرمز على الكيس ليُسجَّل في عهدتك. الشحنة التي ليست لك تُرفض هنا.':
            'Scan the code on the bag to put it in your custody. A shipment that '
            + 'is not yours is refused here.',
        'امسح للتأكّد أن هذا كيس هذا العميل قبل أن تطرق.':
            "Scan to confirm this is this customer's bag before you knock.",
        'أدخل الرقم التسلسلي للشريحة لإتمام التسليم':
            'Enter the SIM serial number to complete the handover',
        'من عهدتك': 'from your custody',

        // الأخذ من المستودع
        'خذ طرفاً من المستودع': 'Take a parcel from the warehouse',
        'امسح رمز الطرف الذي أخذته ليُسجَّل في عهدتك. المسح عند المستودع لا من بعيد.':
            'Scan the code of the parcel you took to put it in your custody. '
            + 'Scan at the warehouse, not from a distance.',
        'امسح الطرف الذي أخذته': 'Scan the parcel you took',
        'كلُّ مسحةٍ تُضيف طرفاً إلى حمولتك. والمسح عند المستودع لا من بعيد.':
            'Each scan adds a parcel to your load. Scan at the warehouse, not '
            + 'from a distance.',
        'جرد الراجع': 'Return check-in',
        'امسح باركود كلّ طرفٍ تُرجعه وهو في يدك عند المستودع. ولا يُسجَّل الإرجاع من بعيد - الطرف ما زال معك حتى يرجع فعلاً.':
            'Scan the barcode of every parcel you return, with it in your hand at '
            + 'the warehouse. A return is not recorded from a distance - the parcel '
            + 'stays with you until it is actually back.',
        'اختر المستودع': 'Choose the warehouse',
        'لا مستودعات بالعدد مُسجَّلة - راجع غرفة العمليات':
            'No count-only warehouses are registered - contact the dispatch room',
        'حمولة {name}': 'Load {name}',
        'أخذتَ {taken} · سُلّم {done} · رجع {back} · معك {open}':
            'taken {taken} · delivered {done} · returned {back} · with you {open}',
        'معك {n} طرفاً': 'You have {n} parcels',
        'سُلّم': 'Delivered',
        'رجع': 'Returned',
        'ما تمّ': 'Done',
        'أخفِ ما تمّ': 'Hide done',

        // ------------------------------------ نصوص الصفحة الثابتة
        'تطبيق مندوب التوصيل': 'Delivery Driver App',
        'ادخل برقم جوالك ورمز الدخول من غرفة العمليات':
            'Sign in with your phone number and the PIN from the dispatch room',
        'رقم الجوال': 'Phone number',
        'رمز الدخول': 'PIN',
        'نسيت الرمز؟ غرفة العمليات تُولّد لك رمزاً جديداً.':
            'Forgot your PIN? The dispatch room will issue you a new one.',
        'غير متصل': 'Offline',
        'لا يوجد اتصال - التطبيق يعيد المحاولة تلقائياً':
            'No connection - the app keeps retrying',
        'محفوظ على جوالك': 'Saved on your phone',
        'أرسل الآن': 'Send now',
        'الإشعارات محجوبة — فعّلها من إعدادات المتصفح لهذا الموقع، وإلا لن يصلك تنبيه والشاشة مطفأة':
            'Notifications are blocked - allow them for this site in your '
            + 'browser settings, otherwise no alert reaches you with the screen off',
        'عهدة التحصيل': 'Cash held',
        'طلبات اليوم': "Today's orders",
        'أرباح اليوم': "Today's earnings",
        'ثبّت التطبيق على الشاشة الرئيسية ليعمل كتطبيق مستقل.':
            'Install the app on your home screen to run it as a standalone app.',
        'تثبيت': 'Install',
        'أنت غير متصل': 'You are offline',
        'فعّل المفتاح بالأعلى لبدء الوردية واستقبال الطلبات.':
            'Flip the switch above to start your shift and receive orders.',
        'معي {n} شحنة': 'I have {n} parcels',
        'أو خذ بالعدد من مستودع': 'Or take by count from a warehouse',
        'مستودعٌ لا شحناتِ فيه مُسجَّلة عندنا: تمسح رموزَ ما أخذتَ، ثم تُعلّم كلَّ طرفٍ "سُلّم" أو "رجع".':
            'A warehouse whose shipments we do not hold: you scan the codes of '
            + 'what you took, then mark each parcel Delivered or Returned.',
        'افتح الحمولة': 'Open the load',
        'معك 0 طرفاً': 'You have 0 parcels',
        'ما تمّ (0)': 'Done (0)',
        'آخذ طروداً': 'Taking parcels',
        'كاميرا': 'Camera',
        'تأكيد المسح': 'Confirm scan',
        'رجوع إلى قائمة الشحنات': 'Back to the parcel list',
        'إلى الفرع': 'To branch',
        'استلام الأكياس': 'Collect bags',
        'التسليم للعميل': 'Deliver',
        'السوبرماركت': 'The store',
        'الاستلام من الفرع': 'Pickup branch',
        'التسليم إلى العميل': 'Delivery address',
        'نسخ': 'Copy',
        'التوجّه': 'Navigate',
        'اتصال': 'Call',
        'واتساب': 'WhatsApp',
        'إثبات التسليم': 'Proof of delivery',
        'اطلب من العميل رمز التحقق المرسل له، أو صوّر الطلب عند الباب. لا يُغلق الطلب بلا إثبات.':
            'Ask the customer for the verification code sent to them, or '
            + 'photograph the order at the door. No order closes without proof.',
        'أو': 'or',
        'الرقم التسلسلي للشريحة': 'SIM serial number',
        'رقم هوية المستلم': "Recipient's ID number",
        'يُسحب منك خلال': 'Reassigned in',
        'قبلت الطلب': 'I accept',
        'تحديث الحالة': 'Update status',
        'لا أستطيع - ردّ الطلب': 'I cannot - decline',
        'لماذا لا تستطيع؟': 'Why can you not?',
        'بعيد عني': 'Too far from me',
        'مشغول بطلب آخر': 'Busy with another order',
        'عطل في المركبة': 'Vehicle breakdown',
        'الحمولة لا تناسب مركبتي': 'The load does not fit my vehicle',
        'انتهت ورديتي': 'My shift has ended',
        'سبب آخر': 'Another reason',
        'تأكيد ردّ الطلب': 'Confirm decline',
        'تعذّر التسليم / مشكلة': 'Delivery failed / problem',
        'سبب تعذّر التسليم': 'Reason delivery failed',
        'العميل لا يرد على الاتصال': 'The customer does not answer',
        'العنوان أو الموقع غير صحيح': 'The address or location is wrong',
        'العميل رفض استلام الطلب': 'The customer refused the order',
        'تأخر تجهيز الطلب في الفرع': 'The branch was slow preparing the order',
        'تأكيد تعذّر التسليم': 'Confirm delivery failure',
        '0.00 ر.س': 'SAR 0.00',
        'تفعيل الوردية': 'Start shift',

        // النصوص النائبة في الحقول
        '10 أرقام': '10 digits',
        'تفصيل (اختياري)': 'Details (optional)',
        'رقم الشحنة أو الشريحة': 'Shipment or SIM number',
        'ملاحظات إضافية (اختياري)': 'Extra notes (optional)',

        // اسمُ الشركة يُنقل حرفياً لا يُترجم: علامةٌ لا عبارة.
        'تباري كيان': 'Tabari Kayan',
        'خروج': 'Sign out',
        'معي 0 شحنة': 'I have 0 parcels',

        'الرئيسية': 'Home',
        'التنقل بين الشاشات': 'Switch screens',
        '{n} تحديث': '{n} updates',
        'تم': 'Done',

        'مندوب منصّات التوصيل': 'Delivery-platform courier',
        'حسابك مخصّص لعملك على المنصّات': 'Your account is for your platform work',
        'لا تصلك طلبات توصيل الشركة على هذا التطبيق. تابع أداءك هنا، واطلب إجازتك وسلفتك وكشف حسابك من «طلباتي».':
            'Company delivery orders do not reach you in this app. Follow your performance here, and ask for leave, an advance or your statement from "My requests".',
        'طلب جديد': 'New request',
        'الدخول بالبصمة أو الوجه': 'Sign in with fingerprint or face',
        'أُلغي التحقّق - جرّب مرة أخرى أو ادخل برمزك': 'Verification cancelled - try again or use your PIN'
    };

    /**
     * نصوصُ الصفحة الثابتة: تُترجم بالمشي على عُقَد النصّ.
     *
     * ولا 'data-i18n' على أربعةٍ وسبعين عنصراً: سمةٌ تُنسى في عنصرٍ
     * واحد تتركه عربياً وسط إنجليزية، ولا يُكتشف إلا بالعين. والمشيُ
     * لا يُنسى شيئاً.
     *
     * والأصلُ يُحفظ في العقدة نفسها أولَ مرة، فالتحويل يعمل في
     * الاتجاهين: الإنجليزيةُ ليست مفتاحاً، فلو تُرجمت العقدةُ عن
     * نفسها لما عادت عربيةً أبداً.
     */
    var ORIGINAL = '__qdOriginal';

    function translateNode(node) {
        if (node[ORIGINAL] === undefined) {
            node[ORIGINAL] = node.nodeValue;
        }
        var raw = node[ORIGINAL];
        var trimmed = raw.trim();
        if (!trimmed) { return; }
        var translated = t(trimmed);
        if (translated === trimmed) { return; }
        node.nodeValue = raw.replace(trimmed, translated);
    }

    function translateStatic(root) {
        var walker = document.createTreeWalker(
            root || document.body, NodeFilter.SHOW_TEXT, null, false);
        var node = walker.nextNode();
        while (node) {
            if (/[\u0600-\u06FF]/.test(node[ORIGINAL] === undefined
                    ? node.nodeValue : node[ORIGINAL])) {
                translateNode(node);
            }
            node = walker.nextNode();
        }
        // النصوصُ النائبة في الحقول: لا تُدركها شجرةُ النصّ.
        var fields = document.querySelectorAll('[placeholder]');
        Array.prototype.forEach.call(fields, function (field) {
            if (field[ORIGINAL] === undefined) {
                field[ORIGINAL] = field.getAttribute('placeholder');
            }
            field.setAttribute('placeholder', t(field[ORIGINAL]));
        });
    }

    /**
     * الاتجاه يتبع اللغة، ولا يُكتب في CSS.
     *
     * والأنماط تستعمل الخصائص المنطقية (border-inline-start) لا
     * اليمين واليسار، فسمةُ dir واحدةٌ تكفي الصفحة كلها - ولا
     * تُعاد ورقةُ أنماطٍ ثانية.
     */
    function applyLang(next) {
        lang = LANGS.indexOf(next) === -1 ? 'ar' : next;
        var html = document.documentElement;
        html.setAttribute('lang', lang === 'en' ? 'en' : 'ar');
        html.setAttribute('dir', lang === 'en' ? 'ltr' : 'rtl');
        try { window.localStorage.setItem(LANG_KEY, lang); } catch (e) { }
        translateStatic();
        var btn = $('langBtn');
        if (btn) { btn.textContent = lang === 'en' ? 'العربية' : 'English'; }
        renderTabBar();
        langWatchers.forEach(function (fn) {
            try { fn(lang); } catch (error) { }
        });
    }

    function storedLang() {
        try { return window.localStorage.getItem(LANG_KEY); } catch (e) { }
        return null;
    }

    /**
     * سطحٌ مشترك للوحدات المُضافة بوراثة القالب.
     *
     * فشاشة "حسابي" سكربتٌ ثانٍ يُحمَّل بعد هذا، ولا يرى ما في نطاقه
     * المحصور. ولو بنى جدولَ ترجمةٍ ثانياً لصار للتطبيق لغتان
     * منفصلتان: يُبدّل المندوب اللغة فتتحوّل شاشةٌ وتبقى أخرى.
     *
     * وهو أربعُ دوالٍ لا أكثر - سطحٌ ضيّقٌ يُقرأ ويُحفظ: تُضيف
     * الوحدةُ جدولَها، وتسأل عن اللغة، وتُترجم، وتُشعَر بالتبديل.
     */
    var langWatchers = [];

    window.qdI18n = {
        add: function (table) {
            Object.keys(table).forEach(function (key) {
                EN[key] = table[key];
            });
        },
        t: function (text, vars) { return t(text, vars); },
        lang: function () { return lang; },
        onChange: function (fn) {
            if (typeof fn === 'function') { langWatchers.push(fn); }
        }
    };

    var LANGS = ['ar', 'en'];
    var LANG_KEY = 'qd_driver_lang';
    var lang = 'ar';

    /**
     * ترجمةٌ مع حوافظ.
     *
     * والحوافظ مسمّاةٌ لا مُرقَّمة: الإنجليزية تُقدّم وتُؤخّر غير ما
     * تُقدّمه العربية - 'Head to {store}' مقابل 'التوجّه إلى فرع
     * {store}'. ولو كانت الحافظة موضعاً لا اسماً لانقلبت الجملة.
     */
    function t(text, vars) {
        var out = (lang === 'en' && EN[text]) || text;
        if (vars) {
            Object.keys(vars).forEach(function (key) {
                out = out.split('{' + key + '}').join(String(vars[key]));
            });
        }
        return out;
    }

    var API_LOGIN = '/api/v1/driver/login';
    var API_LOGOUT = '/api/v1/driver/logout';
    var API_PASSKEY_OPTIONS = '/api/v1/driver/passkey/login/options';
    var API_PASSKEY_LOGIN = '/api/v1/driver/passkey/login';
    // على أيّ جوالٍ فُعّلت البصمة: الرقمُ ومعرّفُ المفتاح، ولا سرَّ فيهما -
    // السرُّ في شريحة الأمان بالجوال ولا يخرج منها.
    var PASSKEY_KEY = 'qd_passkey';
    var API_STATE = '/api/v1/driver/state';
    var API_PUSH_KEY = '/api/v1/driver/push/key';
    var API_ACCEPT = '/api/v1/driver/order/{id}/accept';
    var API_DECLINE = '/api/v1/driver/order/{id}/decline';
    var API_PUSH_SUB = '/api/v1/driver/push/subscribe';
    var SESSION_KEY = 'qd_driver_session';
    var POLL_MS = 8000;
    var pushSyncing = false;
    var acceptLeft = 0;
    var LATE_SECONDS = 600;

    var session = null;        // {token, name}
    var isOnline = false;      // حالة الوردية، لا حالة الشبكة
    var order = null;
    var remaining = 0;
    // الدقّة تُحفظ مع الإحداثيات: قاعدة "٢٠٠ متر" بلا معنى إن كان
    // الجوال يقول "±٥٠٠ متر"، فالخادم يحتاجها ليقرّر أيثق بالقراءة.
    // و at وقت القراءة: موقعٌ عمره دقائق لا يُثبت وقوفاً عند الباب.
    var position = { lat: null, lng: null, accuracy: null, at: 0 };
    var photoPayload = null;
    var pollTimer = null;
    var tickTimer = null;
    var geoWatch = null;
    var wakeLock = null;
    var busy = false;
    var audioCtx = null;
    var installEvent = null;
    var toastTimer = null;
    var swRegistration = null;
    // الطلب "مقروء" حين يراه المندوب فعلاً: قبلها يتكرّر التنبيه.
    // طلبٌ يصل والجوال في الجيب لا ينفع فيه تنبيه واحد.
    var orderSeen = false;
    var alertTimer = null;
    var ALERT_REPEAT_MS = 25000;
    // الطرف المختار والحمولة ونوع المندوب: كانت تُعلَن في وسط الملف
    // بعد أول من يقرؤها - تعمل بالرفع لا بالترتيب.
    var focusId = null;
    var parcels = [];
    // طلباتٌ لم يردّ عملاؤها: معه أياماً، ولا تشغله.
    var followups = [];
    var driverKind = 'instant';
    // أنواعُ عمله وقد تجتمع: طرودٌ وشرائح، أو منصّاتٌ وشرائح...
    var work = { instant: true, parcels: false, sims: false, platforms: false };
    // مندوبُ منصّاتٍ فقط: لا وردية ولا طلبات ولا موقع.
    var platformOnly = false;
    // حمولةُ اليوم التي يأخذ فيها بنفسه من مستودع تاجر، إن فُتحت.
    var load = {};
    // حمولةُ العدّ: مستودعٌ لا نحمل عن شحناته شيئاً. والسطرُ رمزٌ
    // وإقرار، لا عميلَ ولا عنوان - فلا تُعاد عليه شاشةُ الطلب.
    var blindLoad = {};
    var blindLines = [];
    var blindDone = [];
    var blindShowDone = false;
    var warehouses = [];
    // وضعُ المسح في حمولة العدّ: 'take' أو 'return'. ولا يُحفظ بين
    // الجلسات عمداً - فمن أنهى جردَ أمس يبدأ غداً على "آخذ"، ولا
    // تُمسح طرودُ الصباح في مسار الإرجاع.
    var blindMode = 'take';
    // الصندوق الصادر: ما ضغطه المندوب ولم تحمله الشبكة.
    var OUTBOX_KEY = 'qd_driver_outbox';
    // اثنتا عشرة ساعة: وردية كاملة وزيادة. وما مضى عليه أكثر لا
    // يُرسل - إثباتُ تسليمٍ عمره يومٌ لا يُحتجّ به، وغرفة العمليات
    // أحقّ به.
    var OUTBOX_TTL_MS = 12 * 3600 * 1000;
    var outbox = [];
    var flushing = false;
    var lastSyncAt = 0;
    // وردية تسع ساعات بنداءٍ كل ثماني ثوان تُنهك البطارية وحصّة
    // البيانات. والشاشة مغلقة لا تحتاج ثمانياً، لكنها تحتاج شيئاً:
    // موقع المندوب هو ما يُسنَد به، فتوقّفه كلّياً يجعله يُسنَد
    // بموقعٍ عمره ساعة.
    var HIDDEN_MIN_MS = 60000;
    // مندوبُ المنصّات لا ينتظر طلباً: نداءٌ كلَّ دقيقتين يكفي ليعرف أن
    // غرفة العمليات أعادته مندوبَ توصيل، ولا يستنزف بطاريته وباقته.
    var PLATFORM_POLL_MS = 120000;
    // المنتظرُ بلا عمل: نداءٌ كلَّ نصف دقيقة بدل ثماني ثوانٍ - والإشعارُ
    // يوقظه فوراً حين يُسند إليه طلب. والخادمُ يحدّد المدّة (يُضبط بلا
    // تحديثٍ للتطبيق). وهذا ما يجعل خمسمئة مندوبٍ نصفَ الحمل.
    var idlePollMs = 30000;
    // هل وصل اشتراكُ الإشعارات إلى الخادم؟ بلاه لا تُطال المدّة: طلبٌ
    // يُسند إليه لن يوقظه شيء، فيضيع نصفُ مهلة القبول قبل أن يراه.
    var pushActive = false;

    function $(id) { return document.getElementById(id); }

    // ==================================================================
    // التبويبات
    // ==================================================================
    /**
     * شريطٌ سفليّ تُسجَّل فيه الشاشات، لا قائمةٌ مكتوبةٌ هنا.
     *
     * فـ«طلباتي» ملفٌّ ثانٍ، و«الأداء» يأتي من وحدةٍ لا يعرفها التوصيل
     * (مؤشرات المناديب). ولو كُتبت التبويباتُ في هذا الملف لصار تثبيتُ
     * التوصيل يستلزمها كلَّها. كلُّ وحدةٍ تُسجّل تبويبها، وإزالتُها
     * تُزيله.
     *
     * والتسجيلُ يُقبل قبل الإقلاع وبعده: الملفّاتُ تُحمَّل بترتيب
     * القالب، ولا يُفترض أن يسبق أحدُها الآخر.
     */
    var tabs = [];
    var currentTab = 'home';

    function tabIcon(svgPath) {
        return '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" '
            + 'stroke="currentColor" stroke-width="1.9" stroke-linecap="round" '
            + 'stroke-linejoin="round">' + svgPath + '</svg>';
    }

    function renderTabBar() {
        var bar = $('tabBar');
        if (!bar) { return; }
        // تبويبٌ واحد لا شريطَ له: شريطٌ بزرٍّ وحيد مساحةٌ مأكولة.
        bar.classList.toggle('hidden', tabs.length < 2);
        document.body.classList.toggle('has-tabbar', tabs.length > 1);
        bar.textContent = '';
        tabs.forEach(function (tab) {
            var button = document.createElement('button');
            button.type = 'button';
            button.className = 'qd-tab' + (tab.id === currentTab ? ' is-on' : '');
            button.setAttribute('aria-current', tab.id === currentTab ? 'page' : 'false');
            button.dataset.tab = tab.id;
            button.innerHTML = tabIcon(tab.icon);
            var label = document.createElement('span');
            label.textContent = t(tab.label);
            button.appendChild(label);
            if (tab.badge) {
                var badge = document.createElement('b');
                badge.className = 'qd-tab__badge';
                badge.textContent = tab.badge > 9 ? '9+' : String(tab.badge);
                badge.setAttribute('aria-label', t('{n} تحديث', { n: tab.badge }));
                button.appendChild(badge);
            }
            button.addEventListener('click', function () { showTab(tab.id); });
            bar.appendChild(button);
        });
    }

    function showTab(id) {
        var target = null;
        tabs.forEach(function (tab) { if (tab.id === id) { target = tab; } });
        if (!target) { return; }
        currentTab = id;
        tabs.forEach(function (tab) {
            if (tab.pane) { tab.pane.classList.toggle('hidden', tab.id !== id); }
        });
        var wanted = id === 'home' ? '' : '#' + id;
        if (window.location.hash !== wanted) {
            try {
                window.history.replaceState(null, '',
                    window.location.pathname + window.location.search + wanted);
            } catch (e) { }
        }
        window.scrollTo(0, 0);
        renderTabBar();
        if (typeof target.onShow === 'function') {
            try { target.onShow(); } catch (error) { }
        }
    }

    window.qdTabs = {
        register: function (spec) {
            if (!spec || !spec.id || tabs.some(function (tab) {
                return tab.id === spec.id;
            })) { return; }
            tabs.push({
                id: spec.id, label: spec.label, icon: spec.icon || '',
                pane: spec.pane || null, onShow: spec.onShow,
                // الصفرُ ترتيبٌ صحيح (الرئيسية أولاً)، لا "غيرُ محدَّد".
                order: typeof spec.order === 'number' ? spec.order : 50,
                badge: 0
            });
            tabs.sort(function (a, b) { return a.order - b.order; });
            if (spec.pane && spec.id !== currentTab) {
                spec.pane.classList.add('hidden');
            }
            renderTabBar();
            if (window.location.hash === '#' + spec.id && session) {
                showTab(spec.id);
            }
        },
        show: function (id) { showTab(id); },
        current: function () { return currentTab; },
        badge: function (id, count) {
            tabs.forEach(function (tab) {
                if (tab.id === id) { tab.badge = Math.max(0, count || 0); }
            });
            renderTabBar();
        }
    };

    /**
     * ما تحتاجه الشاشاتُ المضافة من هذا الملف - أربعةُ أشياء لا أكثر.
     * والجلسةُ تُقرأ من هنا لا من التخزين: نافذةٌ خاصة تحجب التخزين،
     * فتبقى الجلسةُ في الذاكرة وحدها.
     */
    // ==================================================================
    // البصمة والوجه (WebAuthn)
    // ==================================================================
    function bufToB64url(buffer) {
        var bytes = new Uint8Array(buffer);
        var text = '';
        for (var i = 0; i < bytes.length; i++) {
            text += String.fromCharCode(bytes[i]);
        }
        return window.btoa(text).replace(/\+/g, '-').replace(/\//g, '_')
            .replace(/=+$/, '');
    }

    function b64urlToBuf(value) {
        var padded = String(value || '').replace(/-/g, '+').replace(/_/g, '/');
        padded += '='.repeat((4 - padded.length % 4) % 4);
        var raw = window.atob(padded);
        var bytes = new Uint8Array(raw.length);
        for (var i = 0; i < raw.length; i++) { bytes[i] = raw.charCodeAt(i); }
        return bytes.buffer;
    }

    function passkeyInfo() {
        try {
            var info = JSON.parse(window.localStorage.getItem(PASSKEY_KEY) || 'null');
            return info && info.phone && info.credential_id ? info : null;
        } catch (err) { return null; }
    }

    function savePasskeyInfo(info) {
        try {
            if (info) {
                window.localStorage.setItem(PASSKEY_KEY, JSON.stringify(info));
            } else {
                window.localStorage.removeItem(PASSKEY_KEY);
            }
        } catch (err) { /* بلا تخزين: يدخل برمزه */ }
        renderPasskeyLogin();
    }

    function passkeySupported() {
        return !!(window.PublicKeyCredential && navigator.credentials
                  && navigator.credentials.get && window.isSecureContext);
    }

    function renderPasskeyLogin() {
        var button = $('passkeyLoginBtn');
        if (button) {
            button.classList.toggle('hidden', !(passkeySupported() && passkeyInfo()));
        }
    }

    function doPasskeyLogin() {
        var info = passkeyInfo();
        if (!info) { return; }
        var button = $('passkeyLoginBtn');
        button.disabled = true;
        $('loginError').classList.add('hidden');
        callApi(API_PASSKEY_OPTIONS, { phone: info.phone }, false).then(function (data) {
            var options = data.publicKey;
            return navigator.credentials.get({ publicKey: {
                challenge: b64urlToBuf(options.challenge),
                rpId: options.rpId,
                timeout: options.timeout,
                userVerification: options.userVerification,
                allowCredentials: (options.allowCredentials || []).map(function (item) {
                    return { type: item.type, id: b64urlToBuf(item.id) };
                })
            } });
        }).then(function (credential) {
            var response = credential.response;
            return callApi(API_PASSKEY_LOGIN, {
                phone: info.phone,
                id: credential.id,
                clientDataJSON: bufToB64url(response.clientDataJSON),
                authenticatorData: bufToB64url(response.authenticatorData),
                signature: bufToB64url(response.signature)
            }, false);
        }).then(function (data) {
            session = { token: data.token, name: data.driver.name,
                        phone: info.phone,
                        kind: data.driver.kind || 'instant',
                        work: data.driver.work };
            saveSession(session);
            startApp();
        }).catch(function (error) {
            if (error && error.code === 'passkey_off') {
                // أُزيلت من غرفة العمليات أو فُقد الجهاز: لا زرَّ يَعِد بما لا يعمل.
                savePasskeyInfo(null);
            }
            if (error && (error.name === 'NotAllowedError'
                          || error.name === 'AbortError')) {
                showLoginError(t('أُلغي التحقّق - جرّب مرة أخرى أو ادخل برمزك'));
                return;
            }
            showLoginError((error && error.message) || t('تعذّر الدخول'));
        }).then(function () {
            button.disabled = false;
        });
    }

    window.qdApp = {
        token: function () { return session && session.token; },
        phone: function () { return session && session.phone; },
        passkey: {
            supported: passkeySupported,
            info: passkeyInfo,
            save: savePasskeyInfo,
            toBuf: b64urlToBuf,
            toB64: bufToB64url
        },
        toast: function (message, kind) { toast(message, kind); },
        isOnline: function () { return navigator.onLine !== false; },
        expired: function () { endSession(false); }
    };

    // ==================================================================
    // التخزين المحلي - قد يكون محجوباً في نافذة خاصة فلا نسقط لذلك
    // ==================================================================
    function loadSession() {
        try {
            var raw = window.localStorage.getItem(SESSION_KEY);
            return raw ? JSON.parse(raw) : null;
        } catch (err) { return null; }
    }

    function saveSession(value) {
        try {
            if (value) {
                window.localStorage.setItem(SESSION_KEY, JSON.stringify(value));
            } else {
                window.localStorage.removeItem(SESSION_KEY);
            }
        } catch (err) { /* الجلسة تبقى في الذاكرة لهذه الصفحة */ }
    }

    // ==================================================================
    // الصندوق الصادر - ما ضغطه المندوب ولم تحمله الشبكة
    // ==================================================================
    // القبو ومواقف المجمّعات والطرق بين المدن تقطع الشبكة كل يوم.
    // وكانت ضغطة "تم التسليم" تضيع برسالة خطأ: فيُعيد المندوب الضغط
    // عشراً، أو يَمضي ويَنسى - فيبقى الطلب مفتوحاً على من سلّمه فعلاً،
    // وعهدةُ تحصيله قائمةً عليه.
    //
    // ولا يُحفظ من النداءات إلا تغييرُ الحالة: فعلٌ مادّيٌّ جرى فعلاً
    // (وصل، استلم، سلّم) وتأخّرُ إبلاغه لا يُكذّبه. أما القبول فقرارُ
    // الخادم - قد يكون الطلب أُسنِد لغيره - والمسحُ سؤالٌ يُجيب عنه
    // الخادم، فحفظُهما يعني أن نقول "تم" ولا شيء تمّ.
    function loadOutbox() {
        try {
            var raw = window.localStorage.getItem(OUTBOX_KEY);
            var list = raw ? JSON.parse(raw) : [];
            return Array.isArray(list) ? list : [];
        } catch (err) { return []; }
    }

    function saveOutbox() {
        try {
            window.localStorage.setItem(OUTBOX_KEY, JSON.stringify(outbox));
            return true;
        } catch (err) {
            // حصّة التخزين ممتلئة (صورةُ إثباتٍ أو اثنتان تكفيان):
            // الصدق هنا واجب - لا نقول "محفوظ" وليس بمحفوظ.
            return false;
        }
    }

    function renderOutbox() {
        var bar = $('outboxBar');
        if (!bar) { return; }
        bar.classList.toggle('hidden', outbox.length === 0);
        if (outbox.length) {
            $('outboxText').textContent = outbox.length === 1
                ? t('خطوةٌ محفوظة على جوالك - لم تُرسل بعد')
                : t('{n} خطوات محفوظة على جوالك - لم تُرسل بعد',
                    { n: outbox.length });
        }
    }

    /** الحالة المحفوظة لهذا الطلب، إن كانت. */
    function pendingStateFor(orderId) {
        for (var i = 0; i < outbox.length; i++) {
            if (outbox[i].order_id === orderId) {
                return outbox[i].body.state;
            }
        }
        return null;
    }

    function pendingOutcomeFor(lineId) {
        for (var i = 0; i < outbox.length; i++) {
            if (outbox[i].body && outbox[i].body.line_id === lineId) {
                return outbox[i].body.outcome;
            }
        }
        return null;
    }

    /**
     * الصندوق يحمل عنوانَه: كان مربوطاً بمسار حالةِ الطلب وحده،
     * فإقرارُ طرفٍ في حمولة عدٍّ - "سُلّم"، "رجع" - لا يُحفظ. وهو
     * بعينه ما يجري في جوف المستودع حيث تموت الشبكة.
     *
     * و url اختياريّ ليبقى ما في جوال المندوب من النسخة السابقة
     * قابلاً للإرسال: مدخلٌ قديم بلا عنوان يُرسل إلى مسار الطلب
     * كما كان.
     */
    function enqueue(orderId, body, url) {
        outbox.push({ order_id: orderId, body: body, at: Date.now(),
                      url: url || null });
        if (!saveOutbox()) {
            outbox.pop();
            renderOutbox();
            return false;
        }
        renderOutbox();
        return true;
    }

    /**
     * fix_age يُحسب لحظة الإرسال لا لحظة الحفظ.
     *
     * والصدق هنا يخدم المندوب لا يضرّه: قراءةٌ عمرها نصف ساعة لا
     * تُحتجّ بها في الاتجاهين - فلا يُمنع الإغلاق بها، ولا تُسجَّل
     * كأنها إثبات وقوفٍ عند الباب.
     */
    function withFixAge(body) {
        var out = {};
        Object.keys(body).forEach(function (key) {
            if (key !== 'pos_at') { out[key] = body[key]; }
        });
        if (body.pos_at) {
            out.fix_age = Math.round((Date.now() - body.pos_at) / 1000);
        }
        return out;
    }

    function flushOutbox() {
        if (flushing || !outbox.length || !session) {
            return Promise.resolve();
        }
        flushing = true;
        var entry = outbox[0];
        if (Date.now() - entry.at > OUTBOX_TTL_MS) {
            outbox.shift();
            saveOutbox();
            renderOutbox();
            flushing = false;
            toast(t('خطوةٌ محفوظة مضى عليها وقت طويل فحُذفت - أبلغ غرفة العمليات'), 'error');
            return Promise.resolve();
        }
        var url = entry.url
            || ('/api/v1/driver/order/' + entry.order_id + '/status');
        return callApi(url, withFixAge(entry.body))
            .then(function () {
                outbox.shift();
                saveOutbox();
                flushing = false;
                renderOutbox();
                if (outbox.length) { return flushOutbox(); }
                toast(t('أُرسل ما كان محفوظاً على جوالك'), 'ok');
                return sync(null);
            })
            .catch(function (error) {
                flushing = false;
                // لا شبكة بعد: يبقى في مكانه ويُعاد لاحقاً.
                if (error && error.offline) { return; }
                // جلسةٌ انتهت: العمل محفوظ، ويُرسل بعد الدخول.
                if (error && error.code === 'session_expired') {
                    return handleApiError(error);
                }
                // رفضٌ من الخادم - "الطلب مغلق أصلاً" وأمثاله: لا
                // يُعاد إلى الأبد، ويُقال للمندوب لماذا.
                outbox.shift();
                saveOutbox();
                renderOutbox();
                toast(t('خطوة محفوظة لم تُقبل: {why}', {
                    why: (error && error.message)
                        || t('راجع غرفة العمليات')
                }), 'error');
                return sync(null);
            });
    }

    // ==================================================================
    // التنبيهات
    // ==================================================================
    function toast(message, kind) {
        var box = $('toast');
        box.textContent = message;
        box.className = 'qd-toast' + (kind ? ' qd-toast--' + kind : '');
        box.classList.remove('hidden');
        if (toastTimer) { window.clearTimeout(toastTimer); }
        toastTimer = window.setTimeout(function () {
            box.classList.add('hidden');
        }, kind === 'error' ? 6000 : 3200);
    }

    /**
     * قناة الصوت في المتصفحات المحمولة تُفتح بإيماءة مستخدم فقط.
     * كان الصوت يُرفض صامتاً حين يفتح المندوب التطبيق فيجد طلباً
     * بانتظاره: لا إيماءة سبقت، فلا صوت - ولا يعلم أن ثمة طلباً.
     */
    function unlockAudio() {
        try {
            if (!audioCtx) {
                var Ctor = window.AudioContext || window.webkitAudioContext;
                if (!Ctor) { return; }
                audioCtx = new Ctor();
            }
            if (audioCtx.state === 'suspended') { audioCtx.resume(); }
        } catch (err) { /* ignore */ }
    }

    function beep() {
        // صوت مُولَّد محلياً: النسخة السابقة كانت تجلبه من
        // actions.google.com - فلا صوت بلا إنترنت ولا على شبكة محجوبة.
        try {
            if (!audioCtx) {
                var Ctor = window.AudioContext || window.webkitAudioContext;
                if (!Ctor) { return; }
                audioCtx = new Ctor();
            }
            if (audioCtx.state === 'suspended') { audioCtx.resume(); }
            [0, 0.18].forEach(function (offset) {
                var osc = audioCtx.createOscillator();
                var gain = audioCtx.createGain();
                osc.type = 'sine';
                osc.frequency.value = 880;
                gain.gain.setValueAtTime(0.0001, audioCtx.currentTime + offset);
                gain.gain.exponentialRampToValueAtTime(
                    0.3, audioCtx.currentTime + offset + 0.02);
                gain.gain.exponentialRampToValueAtTime(
                    0.0001, audioCtx.currentTime + offset + 0.15);
                osc.connect(gain);
                gain.connect(audioCtx.destination);
                osc.start(audioCtx.currentTime + offset);
                osc.stop(audioCtx.currentTime + offset + 0.16);
            });
        } catch (err) { /* الصوت ترف، لا نُسقط التطبيق لأجله */ }
        try {
            if (navigator.vibrate) { navigator.vibrate([200, 90, 200]); }
        } catch (err) { /* ignore */ }
    }

    /**
     * إشعار نظام حقيقي - يظهر والشاشة مطفأة والتطبيق في الخلفية.
     *
     * الصوت والاهتزاز داخل الصفحة يتوقّفان حين يُجمّد المتصفح
     * المؤقّتات، والمندوب يضع جواله في جيبه طوال الوردية. هذا يصل.
     *
     * بلا تفاصيل عمداً: لا اسم عميل ولا عنوان ولا مبلغ على شاشة
     * مقفلة في جهاز قد يُسلَّم لمندوب آخر غداً.
     */
    function systemNotify(title, body) {
        if (!('Notification' in window)
                || Notification.permission !== 'granted') {
            return;
        }
        var options = {
            body: body,
            icon: '/quick_delivery/static/src/driver_app/icon-192.png',
            badge: '/quick_delivery/static/src/driver_app/icon-192.png',
            vibrate: [300, 120, 300, 120, 300],
            // tag واحد: التنبيه المتكرّر يستبدل السابق ولا يُراكم
            // عشرة إشعارات على الشاشة.
            tag: 'qd-order',
            renotify: true,
            requireInteraction: true,
            lang: 'ar',
            dir: 'rtl'
        };
        try {
            if (swRegistration && swRegistration.showNotification) {
                swRegistration.showNotification(title, options);
            } else {
                new Notification(title, options);
            }
        } catch (err) { /* بعض المتصفحات ترفض بلا عامل خدمي */ }
    }

    function askNotificationPermission() {
        if (!('Notification' in window)) { return; }
        if (Notification.permission !== 'default') {
            renderNotifyBar();
            return;
        }
        // يُطلب عند بدء الوردية لا عند فتح الصفحة: السياق واضح
        // ("لتصلك الطلبات")، والطلب بلا سياق يُرفض عادةً.
        try {
            Notification.requestPermission().then(function (result) {
                renderNotifyBar();
                if (result === 'granted') { ensurePushSubscription(); }
            });
        } catch (err) {
            Notification.requestPermission(function (result) {
                renderNotifyBar();
                if (result === 'granted') { ensurePushSubscription(); }
            });
        }
    }

    function renderNotifyBar() {
        var bar = $('notifyBar');
        if (!bar) { return; }
        var blocked = ('Notification' in window)
            && Notification.permission === 'denied';
        bar.classList.toggle('hidden', !(blocked && isOnline));
    }

    /** يتكرّر التنبيه حتى يرى المندوب الطلب. */
    function startAlertLoop() {
        stopAlertLoop();
        alertTimer = window.setInterval(function () {
            if (!order || orderSeen) { stopAlertLoop(); return; }
            beep();
            systemNotify(t('طلب توصيل بانتظارك'),
                         t('لم يُفتح بعد - افتح التطبيق'));
        }, ALERT_REPEAT_MS);
    }

    function stopAlertLoop() {
        if (alertTimer) { window.clearInterval(alertTimer); alertTimer = null; }
    }

    // ==================================================================
    // نداءات الخادم
    // ==================================================================
    function callApi(url, body, withAuth) {
        var headers = { 'Content-Type': 'application/json' };
        if (withAuth !== false && session) {
            headers.Authorization = 'Bearer ' + session.token;
        }
        return window.fetch(url, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify(body || {})
        }).then(function (response) {
            setNetworkBar(false);
            return response.json().catch(function () {
                return { status: 'error', error: t('رد غير مفهوم من الخادم') };
            }).then(function (data) {
                if (!response.ok) {
                    var error = new Error(data.error || t('تعذّر تنفيذ الطلب'));
                    error.code = data.code;
                    error.status = response.status;
                    throw error;
                }
                return data;
            });
        }, function () {
            setNetworkBar(true);
            var error = new Error(t('لا يوجد اتصال بالخادم - سنعيد المحاولة'));
            error.offline = true;
            throw error;
        });
    }

    // ==================================================================
    // الدفع من الخادم (Web Push)
    // ==================================================================
    // تنبيه الصفحة لا يعمل إلا والتطبيق مفتوح: لا كود يعمل بعد إغلاقه
    // فلا أحد يسأل الخادم. الاشتراك هنا يجعل الخادم هو من يدفع، فيوقظ
    // المتصفحُ العاملَ الخدمي ولو كان الجوال في الجيب والتطبيق مغلقاً.
    function urlBase64ToUint8Array(value) {
        var padded = (value + '='.repeat((4 - value.length % 4) % 4))
            .replace(/-/g, '+').replace(/_/g, '/');
        var raw = window.atob(padded);
        var output = new Uint8Array(raw.length);
        for (var i = 0; i < raw.length; i++) {
            output[i] = raw.charCodeAt(i);
        }
        return output;
    }

    function ensurePushSubscription() {
        if (!session || !swRegistration || !swRegistration.pushManager) {
            return;
        }
        if (!('Notification' in window)
                || Notification.permission !== 'granted') {
            return;
        }
        if (pushSyncing) { return; }
        pushSyncing = true;

        swRegistration.pushManager.getSubscription()
            .then(function (existing) {
                if (existing) { return existing; }
                return window.fetch(API_PUSH_KEY)
                    .then(function (response) { return response.json(); })
                    .then(function (data) {
                        if (!data || !data.public_key) {
                            throw new Error(t('لا مفتاح دفع'));
                        }
                        return swRegistration.pushManager.subscribe({
                            // إلزاميّ في كروم: كل دفعة تُنتج إشعاراً
                            // مرئياً، ولا دفع صامت يتتبّع المندوب.
                            userVisibleOnly: true,
                            applicationServerKey:
                                urlBase64ToUint8Array(data.public_key)
                        });
                    });
            })
            .then(function (subscription) {
                // التسجيل يتكرّر عند كل إقلاع عمداً: الخادم يُحدِّث ولا
                // يُكرّر، وجوالٌ انتقل إلى مندوب آخر ينتقل معه تسجيله.
                return callApi(API_PUSH_SUB, subscription.toJSON());
            })
            .then(function () { pushSyncing = false; pushActive = true; })
            .catch(function () {
                pushActive = false;
                // لا رسالة للمندوب: التنبيه داخل التطبيق يعمل على كل
                // حال، وهذه طبقةٌ فوقه لا بديلٌ عنه.
                pushSyncing = false;
            });
    }

    function handleApiError(error) {
        if (error && error.code === 'session_expired') {
            endSession(false);
            toast(t('انتهت الجلسة - يُرجى الدخول من جديد'), 'error');
            return;
        }
        if (error && error.code === 'platform_courier') {
            // حُوِّل إلى المنصّات وشاشتُه ما زالت شاشة توصيل.
            applyKind('platform');
            renderTopBar();
        }
        if (error && error.offline) { return; }   // شريط الشبكة يكفي
        toast((error && error.message) || t('حدث خطأ'), 'error');
    }

    // ==================================================================
    // الشبكة والموقع والشاشة
    // ==================================================================
    function setNetworkBar(down) {
        $('networkBar').classList.toggle('hidden', !down);
    }

    function startGeo() {
        if (geoWatch !== null || !navigator.geolocation) { return; }
        geoWatch = navigator.geolocation.watchPosition(function (pos) {
            position.lat = pos.coords.latitude;
            position.lng = pos.coords.longitude;
            position.accuracy = pos.coords.accuracy;
            position.at = Date.now();
        }, function (err) {
            if (err && err.code === 1) {
                toast(t('صلاحية الموقع مرفوضة - لن تصلك طلبات قريبة حتى تسمح بالموقع من إعدادات المتصفح'), 'error');
            }
        }, { enableHighAccuracy: true, maximumAge: 15000, timeout: 20000 });
    }

    function stopGeo() {
        if (geoWatch !== null && navigator.geolocation) {
            navigator.geolocation.clearWatch(geoWatch);
        }
        geoWatch = null;
    }

    function requestWakeLock() {
        if (!navigator.wakeLock || wakeLock) { return; }
        navigator.wakeLock.request('screen').then(function (lock) {
            wakeLock = lock;
            lock.addEventListener('release', function () { wakeLock = null; });
        }).catch(function () { /* غير مدعوم أو مرفوض */ });
    }

    function releaseWakeLock() {
        if (wakeLock) {
            try { wakeLock.release(); } catch (err) { /* ignore */ }
            wakeLock = null;
        }
    }

    // ==================================================================
    // الدخول والخروج
    // ==================================================================
    function showLoginError(message) {
        $('loginErrorText').textContent = message;
        $('loginError').classList.remove('hidden');
    }

    function showLogin() {
        $('screen-login').classList.remove('hidden');
        $('screen-app').classList.add('hidden');
    }

    function showApp() {
        $('screen-login').classList.add('hidden');
        $('screen-app').classList.remove('hidden');
    }

    function doLogin() {
        var phone = $('loginPhone').value.trim();
        var pin = $('loginPin').value.trim();
        if (!phone || !pin) {
            showLoginError(t('أدخل رقم الجوال ورمز الدخول'));
            return;
        }
        // فحص محلّي قبل أي نداء: رسالة الخادم عامة عمداً (لا تكشف من
        // هو مندوب)، فخطأ مطبعي بسيط كان يبدو كرمز خاطئ.
        if (phone.replace(/\D/g, '').length < 9) {
            showLoginError(t('رقم الجوال ناقص - اكتبه كاملاً (مثل 05XXXXXXXX)'));
            return;
        }
        var button = $('loginBtn');
        button.disabled = true;
        button.textContent = t('جاري الدخول...');
        $('loginError').classList.add('hidden');

        callApi(API_LOGIN, { phone: phone, pin: pin }, false).then(function (data) {
            session = { token: data.token, name: data.driver.name,
                        phone: phone,
                        kind: data.driver.kind || 'instant',
                        work: data.driver.work };
            saveSession(session);
            $('loginPin').value = '';
            startApp();
        }).catch(function (error) {
            showLoginError(error.message || t('تعذّر الدخول'));
        }).then(function () {
            button.disabled = false;
            button.textContent = t('دخول');
        });
    }

    function endSession(callServer) {
        stopPolling();
        stopGeo();
        releaseWakeLock();
        isOnline = false;
        order = null;
        var token = session && session.token;
        session = null;
        saveSession(null);
        // الصندوق الصادر لا يُمحى بالخروج: تسليمٌ جرى فعلاً لا
        // يُلغيه ضغطُ "خروج"، ويُرسل بعد الدخول من جديد.
        $('onlineSwitch').checked = false;
        // الدخولُ التالي يبدأ من شاشة التوصيل، لا من تبويبٍ تركه غيره.
        if (currentTab !== 'home') { showTab('home'); }
        showLogin();
        if (callServer && token) {
            window.fetch(API_LOGOUT, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json',
                           'Authorization': 'Bearer ' + token },
                body: '{}'
            }).catch(function () { /* الجلسة تنتهي بنفسها على الخادم */ });
        }
    }

    function startApp() {
        showApp();
        $('driverName').textContent = session.name || t('مندوب التوصيل');
        // النوعُ المحفوظ أولاً: فلا يرى مندوبُ المنصّات مفتاحَ الوردية
        // لحظةً قبل أن يصل النداء الأول.
        applyKind(session.kind || 'instant', session.work);
        renderTopBar();
        var hashTab = window.location.hash.replace('#', '');
        if (hashTab && hashTab !== currentTab) { showTab(hashTab); }
        startPolling();
        // نداء أول فوراً: المندوب قد يكون "متاح" على الخادم من جهاز آخر
        // أو من جلسة سابقة، وعليه طلب حيّ يجب أن يراه قبل ثماني ثوان.
        sync(null);
    }

    // ==================================================================
    // الوردية
    // ==================================================================
    function toggleOnline(checked) {
        isOnline = checked;
        renderTopBar();
        if (checked) {
            startGeo();
            requestWakeLock();
            unlockAudio();
            beep();            // يفتح قناة الصوت بإيماءة المستخدم
            askNotificationPermission();
        } else {
            releaseWakeLock();
            stopAlertLoop();
        }
        renderNotifyBar();
        sync(checked ? 'online' : 'offline');
    }

    /**
     * نوعُ المندوب يُشكّل الشاشة: مندوبُ المنصّات يرى أداءه وطلباته،
     * ولا وردية ولا مسحَ ولا موقعَ يُتتبَّع.
     */
    function applyKind(kind, workTypes) {
        driverKind = kind || 'instant';
        work = workTypes || {
            instant: driverKind === 'instant',
            parcels: driverKind === 'warehouse',
            sims: driverKind === 'sims',
            platforms: driverKind === 'platform'
        };
        platformOnly = !(work.instant || work.parcels || work.sims);
        $('screen-app').classList.toggle('is-platform', platformOnly);
        $('platformBox').classList.toggle('hidden', !platformOnly);
        if (platformOnly) {
            isOnline = false;
            stopGeo();
            releaseWakeLock();
            stopAlertLoop();
        }
        if (session && (session.kind !== driverKind
                || JSON.stringify(session.work) !== JSON.stringify(work))) {
            session.kind = driverKind;
            session.work = work;
            saveSession(session);
        }
    }

    function renderTopBar() {
        if (platformOnly) {
            $('topBar').classList.remove('is-online');
            $('statusLabel').textContent = t('مندوب منصّات التوصيل');
            return;
        }
        $('topBar').classList.toggle('is-online', isOnline);
        $('statusLabel').textContent = isOnline
            ? (order ? t('في مهمة توصيل') : t('متاح لاستقبال الطلبات'))
            : t('غير متصل - لا تصلك طلبات');
    }

    function startPolling() {
        stopPolling();
        ensurePushSubscription();
        pollTimer = window.setInterval(function () {
            // المختصَر في الخلفية لا المُلغى: الموقع هو ما يُسنَد به،
            // فتوقّفه كلّياً يجعل المندوب يُسنَد بموقعٍ عمره ساعة.
            if (document.visibilityState !== 'visible'
                    && Date.now() - lastSyncAt < HIDDEN_MIN_MS) {
                return;
            }
            if (platformOnly
                    && Date.now() - lastSyncAt < PLATFORM_POLL_MS) {
                return;
            }
            if (isIdle() && Date.now() - lastSyncAt < idlePollMs) {
                return;
            }
            sync(null);
        }, POLL_MS);
        tickTimer = window.setInterval(tickCountdown, 1000);
    }

    /**
     * لا عملَ في يده يتغيّر كلَّ ثوانٍ: لا طلبَ ولا حمولةَ ولا عدّ.
     *
     * - خارج الوردية: لا يُسند إليه شيءٌ أصلاً، فالمدّةُ الطويلة آمنة.
     * - في الوردية بلا طلب: آمنةٌ إن كان الإشعارُ يصله فقط.
     */
    function isIdle() {
        if (order || parcels.length || blindLoad.name || load.name) {
            return false;
        }
        if (outbox.length) { return false; }
        return !isOnline || pushActive;
    }

    function stopPolling() {
        if (pollTimer) { window.clearInterval(pollTimer); pollTimer = null; }
        if (tickTimer) { window.clearInterval(tickTimer); tickTimer = null; }
    }

    function sync(setStatus) {
        if (!session) { return; }
        // مندوبُ المنصّات لا يُرسل موقعه: لا يُسنَد إليه شيءٌ عندنا.
        var body = platformOnly ? {}
            : { lat: position.lat, lng: position.lng };
        if (setStatus) { body.set_status = setStatus; }
        // الطرف المختار يُعاد إرساله: بلا هذا يُعيدك كل استطلاع إلى
        // أول الحمولة وأنت واقف عند باب العاشر.
        if (focusId) { body.order_id = focusId; }
        lastSyncAt = Date.now();
        return callApi(API_STATE, body).then(function (data) {
            applyState(data);
            // الشبكة عادت وفيها عملٌ محفوظ: يُرسل الآن بلا انتظار
            // ضغطةٍ من المندوب - فهو لا يعلم أنها عادت.
            if (outbox.length) { flushOutbox(); }
        }).catch(function (error) {
            if (error && !error.offline && setStatus === 'offline') {
                // "لا يمكن الانصراف وعليك طلب حيّ": نُعيد المفتاح لحاله
                // بدل إظهار مندوب منصرف وهو في مهمة.
                isOnline = true;
                $('onlineSwitch').checked = true;
                renderTopBar();
            }
            handleApiError(error);
        });
    }

    function applyState(data) {
        if (data.driver_lang && !storedLang()) { applyLang(data.driver_lang); }
        if (data.driver_name) { $('driverName').textContent = data.driver_name; }
        // الخادم هو المرجع في الحالة: جهاز آخر أو غرفة العمليات قد
        // تُغيّرها.
        isOnline = data.driver_status !== 'offline'
            && data.driver_kind !== 'platform'
            && !(data.work && !data.work.instant && !data.work.parcels
                 && !data.work.sims);
        $('onlineSwitch').checked = isOnline;

        var wallet = data.wallet || {};
        $('walletCod').textContent = formatMoney(wallet.cod_custody);
        $('walletOrders').textContent = wallet.today_orders || 0;
        $('walletEarnings').textContent = formatMoney(wallet.today_earnings);

        var idle = Number(data.poll_idle_seconds);
        if (idle >= 8 && idle <= 300) { idlePollMs = idle * 1000; }
        parcels = data.parcels || [];
        followups = data.followups || [];
        renderFollowups();
        applyKind(data.driver_kind || 'instant', data.work);
        load = data.load || {};
        var hadLoad = blindLoad.name;
        blindLoad = data.blind_load || {};
        blindLines = data.blind_lines || [];
        blindDone = data.blind_done || [];
        // حمولةٌ جديدة تبدأ على "آخذ": فمن أقفل جردَ أمس ثم فتح
        // حمولةَ الصباح لا يمسح طرودَه في مسار الإرجاع.
        if (blindLoad.name !== hadLoad) { blindMode = 'take'; }
        renderParcels();
        renderLoad();
        renderBlind();
        // الطرف الذي خرج من الحمولة (سُلّم أو رجع) لا يبقى مختاراً.
        if (focusId && !parcels.some(function (item) {
            return item.id === focusId;
        }) && parcels.length) {
            focusId = null;
        }

        var hadOrder = !!order;
        if (data.has_order) {
            var isNew = !hadOrder || order.id !== data.order.id;
            order = data.order;
            remaining = order.remaining_seconds;
            if (isNew && currentTab !== 'home') {
                // طلبٌ جديد وهو يتصفّح طلباته: يُعاد إلى شاشة التوصيل
                // فوراً - وإلا رنّ الجرسُ والطلبُ في تبويبٍ لا يراه.
                showTab('home');
            }
            if (isNew) {
                // "رآه" فقط إن كان ينظر إلى الشاشة الآن.
                orderSeen = document.visibilityState === 'visible';
                beep();
                systemNotify(t('طلب توصيل جديد'),
                             t('اضغط لفتح التطبيق واستلام الطلب'));
                if (!orderSeen) { startAlertLoop(); }
            }
            renderOrder();
        } else {
            order = null;
            orderSeen = false;
            stopAlertLoop();
            renderEmpty();
        }
        renderTopBar();
    }

    /**
     * رقم واتساب بصيغته الدولية - والسوق السعودي يكتبه بأربع صيغ.
     *
     * 0551234567 و+966551234567 و00966551234567 و551234567 رقمٌ
     * واحد، ورابطُ واتساب لا يقبل إلا واحدةً منها. وفتحُ رابطٍ خاطئ
     * يُظهر للمندوب "الرقم غير مسجَّل" فيحسب العميل بلا واتساب.
     */
    function waNumber(phone) {
        var digits = String(phone || '').replace(/\D/g, '');
        if (!digits) { return ''; }
        if (digits.indexOf('00') === 0) { digits = digits.slice(2); }
        if (digits.indexOf('966') === 0) { return digits; }
        if (digits.indexOf('0') === 0) { return '966' + digits.slice(1); }
        if (digits.length === 9 && digits.indexOf('5') === 0) {
            return '966' + digits;
        }
        return digits;
    }

    function haversineKm(lat1, lng1, lat2, lng2) {
        var toRad = Math.PI / 180;
        var dLat = (lat2 - lat1) * toRad;
        var dLng = (lng2 - lng1) * toRad;
        var a = Math.sin(dLat / 2) * Math.sin(dLat / 2)
            + Math.cos(lat1 * toRad) * Math.cos(lat2 * toRad)
            * Math.sin(dLng / 2) * Math.sin(dLng / 2);
        return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    }

    function copyText(value, okMessage) {
        if (!value) { return; }
        var done = function () { toast(okMessage || t('نُسخ'), 'ok'); };
        try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(value).then(done, function () {
                    toast(t('تعذّر النسخ - اضغط على النص مطوّلاً'), 'error');
                });
                return;
            }
        } catch (err) { /* يسقط إلى البديل */ }
        // البديل لمتصفّحٍ بلا clipboard أو على اتصالٍ غير مؤمَّن.
        try {
            var field = document.createElement('textarea');
            field.value = value;
            field.setAttribute('readonly', 'readonly');
            field.style.position = 'fixed';
            field.style.opacity = '0';
            document.body.appendChild(field);
            field.select();
            document.execCommand('copy');
            document.body.removeChild(field);
            done();
        } catch (err) {
            toast(t('تعذّر النسخ - اضغط على النص مطوّلاً'), 'error');
        }
    }

    function formatMoney(value) {
        var number = Number(value || 0);
        return t('{amount} ر.س', { amount: number.toFixed(2) });
    }

    // ==================================================================
    // العرض
    // ==================================================================
    function renderEmpty() {
        $('orderBox').classList.add('hidden');
        $('failBox').classList.add('hidden');
        // صار الصندوق أخاً لبطاقة الطلب لا ابناً لها، فلا يختفي
        // بإخفائها - ويُقرَّر هنا صريحاً.
        renderScan(false);
        $('stateOffline').classList.toggle('hidden', isOnline);
        $('stateWaiting').classList.toggle('hidden', !isOnline);
        // مندوب المستودع لا يُسنَد إليه طلبٌ أبداً: ينتظر حمولته.
        if (work.parcels && !work.instant && !work.sims) {
            $('waitingTitle').textContent = t('بانتظار حمولتك من المستودع');
            // ونصٌّ واحد كان يكذب على نصفهم: مَن يأخذ بنفسه من مستودع
            // تاجرٍ لا "يُمسح له باسمه" أحد - يقف ينتظر ما لن يأتي.
            $('waitingHint').textContent = t('امسح الطرود التي أخذتها من مستودع التاجر لتُسجَّل في عهدتك، أو انتظر حمولةً يمسحها مستودعنا باسمك.');
        } else {
            $('waitingTitle').textContent = t('متاح وبانتظار أقرب طلب');
            $('waitingHint').textContent = t('أبقِ التطبيق مفتوحاً، وسيصلك تنبيه صوتي عند وصول طلب قريب منك.');
        }
    }

    function renderLoad() {
        var bar = $('loadBar');
        // حمولةُ العدّ أولاً إن كانت مفتوحة: هي ما يعمل فيه الآن.
        var shown = (blindLoad && blindLoad.name) ? blindLoad : load;
        if (!shown || !shown.name) {
            bar.classList.add('hidden');
            return;
        }
        bar.classList.remove('hidden');
        var head = t('حمولة {name}', { name: shown.name });
        if (shown.store) { head += ' - ' + shown.store; }
        $('loadText').textContent = head + ': ' + t(
            'أخذتَ {taken} · سُلّم {done} · رجع {back} · معك {open}', {
                taken: shown.issued || 0,
                done: shown.delivered || 0,
                back: shown.returned || 0,
                open: shown.open || 0
            });
    }

    // صندوقٌ واحد لكل مسح: تحقّقٌ من شحنةٍ في يده، أو أخذُ طرفٍ
    // من مستودع تاجر. والخادم يعرف أيَّهما من الرمز نفسه - وحقلان
    // يُختار بينهما في الشمس أكثرُ خطأً من حقلٍ يقبل كل شيء.
    //
    // وقد كان الصندوق داخل بطاقة الطلب، فمندوبٌ واقفٌ في المستودع
    // بلا طلبٍ بعد لا يرى حقلَ مسحٍ أصلاً - وما لا يراه يحسبه غير
    // موجود، فيتصل بغرفة العمليات بدل أن يمسح.
    // الصندوق واحدٌ وموضعُه اثنان: مع طلبٍ مفتوح في مجرى الخطوات
    // حيث يُمسح فعلاً (بعد العنوان وقبل إثبات التسليم)، وبلا طلبٍ
    // وحده في الشاشة. ونقلُ العنصر لا نسخُه - فحقلان يُختار بينهما
    // في الشمس أكثرُ خطأً من حقلٍ واحد، والكاميرا والصندوق الصادر
    // كلٌّ منهما يعرف عنصراً واحداً.
    function placeScan(inOrder) {
        var scan = $('scanBox');
        var home = inOrder ? $('scanSlot') : $('scanHome');
        if (scan.parentNode !== home) { home.appendChild(scan); }
    }

    /**
     * الوضعُ صريحٌ ومرئيّ، لا مُستنتَج.
     *
     * فلو استُنتج من "أهذا الرمز في الحمولة أصلاً؟" لصارت المسحةُ
     * المكرّرة أثناء التحميل - واليدُ ترتجف والمسحُ سريع - إرجاعاً
     * صامتاً: يُقرّ بإرجاع كرتونٍ في يده ولا يعلم.
     *
     * ولونُ الصندوق يتغيّر مع الوضع لأن الخطأ هنا لا يُرى في
     * النتيجة: مسحةٌ في الوضع الخطأ تُجاب "تمّ" في الحالتين.
     */
    function renderBlindMode() {
        var returning = blindMode === 'return';
        $('scanBox').classList.toggle('qd-scan--return', returning);
        $('blindModeRow').classList.remove('hidden');
        $('blindTakeBtn').classList.toggle('qd-seg--on', !returning);
        $('blindReturnBtn').classList.toggle('qd-seg--on', returning);
        if (returning) {
            $('scanTitle').textContent = t('جرد الراجع');
            $('scanHint').textContent = t('امسح باركود كلّ طرفٍ تُرجعه وهو في يدك عند المستودع. ولا يُسجَّل الإرجاع من بعيد - الطرف ما زال معك حتى يرجع فعلاً.');
        } else {
            $('scanTitle').textContent = t('امسح الطرف الذي أخذته');
            $('scanHint').textContent = t('كلُّ مسحةٍ تُضيف طرفاً إلى حمولتك. والمسح عند المستودع لا من بعيد.');
        }
    }

    function setBlindMode(mode) {
        blindMode = mode;
        renderBlindMode();
        $('scanInput').focus();
    }

    function renderScan(pending) {
        var scan = $('scanBox');
        placeScan(!!order);
        // شريطُ الوضع لحمولة العدّ وحدها: مسحُ شحنةٍ مُسجَّلة لا
        // وضعَ له.
        if (!blindLoad.name) {
            $('blindModeRow').classList.add('hidden');
            scan.classList.remove('qd-scan--return');
        }
        if (!order) {
            // مندوب المستودع وحده: مندوب الفوري لا يُؤخَذ له طرفٌ
            // بمسحة، وصندوقٌ يردّ كل رمزٍ يُرسله ليس حقلاً - هو وعدٌ
            // كاذب.
            var claiming = work.parcels;
            scan.classList.toggle('hidden', !claiming);
            if (claiming) {
                if (blindLoad.name) {
                    renderBlindMode();
                } else {
                    $('scanTitle').textContent = t('خذ طرفاً من المستودع');
                    $('scanHint').textContent = t('امسح رمز الطرف الذي أخذته ليُسجَّل في عهدتك. المسح عند المستودع لا من بعيد.');
                }
            } else {
                stopScanCamera();
            }
            return;
        }
        // يظهر في كل حالاتِ طلبٍ مقبول، لا عند الفرع وحده: المندوب
        // الذي لا يرى الحقل يحسبه غير موجود. وقبل القبول يُخفى لأن
        // الشاشة حينها سؤالٌ واحد - أتقبل أم تردّ.
        var scannable = !pending && (order.state === 'driver_assigned'
            || order.state === 'arrived_at_store'
            || order.state === 'picked_up');
        if (!scannable) {
            scan.classList.add('hidden');
            stopScanCamera();
            return;
        }
        scan.classList.remove('hidden');
        $('scanTitle').textContent = t('امسح الشحنة');
        // المسح يظهر عند الفرع ليُستلم به، وبعد الاستلام للتحقّق قبل
        // الباب: "أهذا كيس هذا العميل؟" سؤالٌ يُسأل مرتين لا مرة.
        if (order.state === 'driver_assigned') {
            $('scanHint').textContent = t('امسح للتأكّد أنها شحنتك. الاستلام يُسجَّل بالمسح بعد وصولك الفرع.');
        } else if (order.state === 'arrived_at_store') {
            $('scanHint').textContent = t('امسح الرمز على الكيس ليُسجَّل في عهدتك. الشحنة التي ليست لك تُرفض هنا.');
        } else {
            $('scanHint').textContent = t('امسح للتأكّد أن هذا كيس هذا العميل قبل أن تطرق.');
        }
    }

    // ==================================================================
    // الحمولة بالعدد
    // ==================================================================
    /**
     * شاشةٌ مقتضبةٌ عمداً: رمزٌ وزرّان.
     *
     * فلا عميلَ ولا عنوانَ ولا تحصيلَ نملكها هنا - وشاشةٌ تُشبه
     * شاشة الطلب تُوهم المندوب أن تحتها بياناً، فيبحث عن عنوانٍ
     * ليس له وجود. والقائمة تُظهر ما بقي في يده وحده: من أخذ
     * عشرين وأقرّ بسبعة عشر تقصر قائمتُه إلى ثلاثة - وهي الثلاثة
     * التي يُسأل عنها برموزها.
     */
    function renderBlind() {
        var open = $('blindOpenBox');
        var box = $('blindBox');
        var canOpen = work.parcels && !blindLoad.name && !order;
        open.classList.toggle('hidden', !canOpen);
        if (!blindLoad.name) {
            box.classList.add('hidden');
            return;
        }
        box.classList.remove('hidden');
        $('blindTitle').textContent = t('معك {n} طرفاً',
                                        { n: blindLines.length });
        renderBlindList($('blindList'), blindLines, true);
        var toggle = $('blindDoneToggle');
        toggle.classList.toggle('hidden', !blindDone.length);
        toggle.textContent = (blindShowDone ? t('أخفِ ما تمّ') : t('ما تمّ'))
            + ' (' + blindDone.length + ')';
        $('blindDoneList').classList.toggle(
            'hidden', !blindShowDone || !blindDone.length);
        if (blindShowDone) {
            renderBlindList($('blindDoneList'), blindDone, false);
        }
    }

    function renderBlindList(list, rows, isOpen) {
        list.textContent = '';
        rows.forEach(function (row) {
            var item = document.createElement('div');
            item.className = 'qd-blind__row';

            var code = document.createElement('div');
            code.className = 'qd-blind__code';
            code.textContent = row.code;
            item.appendChild(code);

            var pending = pendingOutcomeFor(row.id);
            if (pending) {
                var note = document.createElement('div');
                note.className = 'qd-mini';
                note.textContent = t('محفوظ على جوالك - بانتظار الشبكة');
                item.appendChild(note);
                list.appendChild(item);
                return;
            }
            if (!isOpen) {
                var state = document.createElement('div');
                state.className = 'qd-blind__state';
                state.textContent = row.outcome === 'delivered'
                    ? t('سُلّم') : t('رجع');
                item.appendChild(state);
            }
            var buttons = document.createElement('div');
            buttons.className = 'qd-blind__btns';
            // "سُلّم" ضغطةٌ لأنه فعلٌ عند بابٍ واحد والكرتون يخرج
            // من يده الآن. أمّا "رجع" فلا زرَّ له: جردٌ يُمسح -
            // وزرٌّ على سطرٍ في قائمةٍ من عشرين رمزاً متشابه
            // يُضغط على السطر الخطأ، ويُمكن ضغطُه والكرتون في
            // صندوق السيارة. فالإرجاع من صندوق المسح وحده.
            if (row.outcome !== 'delivered') {
                var deliver = document.createElement('button');
                deliver.type = 'button';
                deliver.className = 'qd-btn qd-btn--step qd-blind__btn';
                deliver.textContent = t('سُلّم');
                deliver.addEventListener('click', function () {
                    setBlindOutcome(row.id, 'delivered');
                });
                buttons.appendChild(deliver);
            }
            item.appendChild(buttons);
            list.appendChild(item);
        });
    }

    function setBlindOutcome(lineId, outcome) {
        if (busy) { return; }
        var body = { line_id: lineId, outcome: outcome };
        if (position.lat !== null && position.lng !== null) {
            body.lat = position.lat;
            body.lng = position.lng;
        }
        busy = true;
        callApi('/api/v1/driver/blind/outcome', body)
            .then(function (data) {
                toast(data.message || t('تم'), 'ok');
                applyState(data);
            })
            .catch(function (error) {
                // إقرارٌ عن فعلٍ مادّيّ جرى فعلاً: لا يضيع لأجل
                // برجٍ ضعيف. ويُحفظ بعنوانه فيُرسل من تلقائه.
                if (error && error.offline) {
                    if (enqueue(null, body, '/api/v1/driver/blind/outcome')) {
                        toast(t('لا شبكة الآن - حُفظ على جوالك وسيُرسل تلقائياً'), 'ok');
                        renderBlind();
                        return;
                    }
                }
                return handleApiError(error);
            })
            .then(function () { busy = false; });
    }

    function fetchWarehouses() {
        if (busy) { return; }
        busy = true;
        var body = {};
        if (position.lat !== null && position.lng !== null) {
            body.lat = position.lat;
            body.lng = position.lng;
        }
        callApi('/api/v1/driver/warehouses', body)
            .then(function (data) {
                warehouses = data.warehouses || [];
                var select = $('blindStore');
                select.textContent = '';
                if (!warehouses.length) {
                    toast(t('لا مستودعات بالعدد مُسجَّلة - راجع غرفة العمليات'), 'error');
                    return;
                }
                warehouses.forEach(function (row) {
                    var option = document.createElement('option');
                    option.value = String(row.id);
                    // المسافة في الاسم: "مستودع العثيم" قد يكون اسمَ
                    // ثلاثةٍ في ثلاث مدن، واختيارُ الخطأ يُعلّق
                    // حمولةً على تاجرٍ لم يُسلّم شيئاً.
                    option.textContent = row.name + (
                        row.distance_m === null || row.distance_m === undefined
                            ? '' : ' - ' + t('{n} كم', {
                                n: (row.distance_m / 1000).toFixed(1)
                            }));
                    select.appendChild(option);
                });
                $('blindPickRow').classList.remove('hidden');
                $('blindPickBtn').classList.add('hidden');
            })
            .catch(handleApiError)
            .then(function () { busy = false; });
    }

    function openBlindLoad() {
        if (busy) { return; }
        var select = $('blindStore');
        if (!select.value) {
            toast(t('اختر المستودع'), 'error');
            return;
        }
        var body = { store_id: Number(select.value) };
        if (position.lat !== null && position.lng !== null) {
            body.lat = position.lat;
            body.lng = position.lng;
            body.accuracy = position.accuracy;
            body.fix_age = Math.round((Date.now() - position.at) / 1000);
        }
        busy = true;
        callApi('/api/v1/driver/blind/open', body)
            .then(function (data) {
                toast(data.message || t('تم'), 'ok');
                applyState(data);
            })
            .catch(handleApiError)
            .then(function () { busy = false; });
    }

    /**
     * عملاءُ لم يردّوا. كل سطرٍ: اتصال، واتساب، "لم يرد" (محاولةٌ
     * تُسجَّل)، و"ردّ العميل" (يعود الطلب إلى شاشة التسليم).
     *
     * و"لم تتصل به اليوم" بالأحمر: يومٌ يمضي بلا محاولة يرفع الطلب
     * إلى المشرف بدل أن يمضي.
     */
    function renderFollowups() {
        var box = $('followBox');
        if (!followups.length) {
            box.classList.add('hidden');
            return;
        }
        box.classList.remove('hidden');
        $('followTitle').textContent = t('بانتظار رد العميل ({n})',
                                         { n: followups.length });
        var list = $('followList');
        list.textContent = '';
        followups.forEach(function (item) {
            var row = document.createElement('div');
            row.className = 'qd-follow__row';
            var name = document.createElement('div');
            name.className = 'qd-follow__name';
            name.textContent = item.customer_name || '-';
            // سطران لا سطر: رقمُ الطلب اللاتيني وسط جملةٍ عربية يقلب
            // ترتيبها، فيُقرأ "١ من ٣" مقلوباً. ورقمُ الطلب في عزلةٍ
            // (bdi) تحفظ اتجاهه.
            var meta = document.createElement('div');
            meta.className = 'qd-follow__meta';
            var ref = document.createElement('bdi');
            ref.textContent = item.merchant_order_id || item.tracking_number;
            meta.appendChild(ref);
            if (item.client_name) {
                meta.appendChild(document.createTextNode(
                    ' · ' + item.client_name));
            }
            var progress = document.createElement('div');
            progress.className = 'qd-follow__meta';
            progress.textContent = t('اليوم {day} من {days}',
                                     { day: item.day, days: item.days })
                + ' · ' + t('المحاولات: {n}', { n: item.attempts });
            var badge = document.createElement('span');
            badge.className = 'qd-follow__badge'
                + (item.tried_today ? '' : ' is-due');
            badge.textContent = item.tried_today ? t('اتصلت اليوم')
                : t('لم تتصل به اليوم');

            var actions = document.createElement('div');
            actions.className = 'qd-follow__actions';
            var call = document.createElement('a');
            call.className = 'qd-btn qd-btn--nav';
            call.href = 'tel:' + (item.customer_phone || '');
            call.textContent = t('اتصال');
            actions.appendChild(call);
            var wa = waNumber(item.customer_phone);
            if (wa) {
                var waLink = document.createElement('a');
                waLink.className = 'qd-btn qd-btn--wa';
                waLink.target = '_blank';
                waLink.rel = 'noopener';
                waLink.href = 'https://wa.me/' + wa + '?text='
                    + encodeURIComponent(t(
                        'السلام عليكم، مندوب التوصيل - حاولت الاتصال بك لتسليم طلبك رقم {ref}. متى يناسبك؟',
                        { ref: item.merchant_order_id || '' }));
                waLink.textContent = t('واتساب');
                actions.appendChild(waLink);
            }
            var again = document.createElement('button');
            again.type = 'button';
            again.className = 'qd-btn qd-btn--danger-ghost';
            again.textContent = t('لم يرد');
            again.addEventListener('click', function () {
                if (busy) { return; }
                submitStatus({ state: 'failed',
                               failure_reason: 'customer_no_answer' },
                             again, item.id);
            });
            actions.appendChild(again);
            var resume = document.createElement('button');
            resume.type = 'button';
            resume.className = 'qd-btn qd-btn--primary';
            resume.textContent = t('ردّ العميل - أكمل التسليم');
            resume.addEventListener('click', function () {
                resumeFollowup(item, resume);
            });
            actions.appendChild(resume);

            row.appendChild(name);
            row.appendChild(meta);
            row.appendChild(progress);
            row.appendChild(badge);
            row.appendChild(actions);
            list.appendChild(row);
        });
    }

    function resumeFollowup(item, button) {
        if (busy) { return; }
        busy = true;
        button.disabled = true;
        callApi('/api/v1/driver/order/' + item.id + '/resume', {})
            .then(function () {
                focusId = item.id;
                toast(t('عاد الطلب إلى شاشة التسليم'), 'ok');
                return sync(null);
            })
            .catch(handleApiError)
            .then(function () {
                busy = false;
                button.disabled = false;
            });
    }

    /** "لا يرد" عند تاجرٍ يُمهِل: يُقال للمندوب قبل الضغط ماذا سيحدث. */
    function renderFailHint() {
        var days = order ? (order.followup_days || 0) : 0;
        var deferred = days > 0
            && $('failReason').value === 'customer_no_answer';
        $('failHint').classList.toggle('hidden', !deferred);
        $('failHint').textContent = deferred ? t(
            'لن يُغلق الطلب: يبقى معك {days} أيام تعاود فيها الاتصال بالعميل كل يوم، ويمكنك أخذ طلبات أخرى.',
            { days: days }) : '';
        $('failSubmit').textContent = deferred
            ? t('تسجيل محاولة - سأعاود الاتصال')
            : t('تأكيد تعذّر التسليم');
    }

    function renderParcels() {
        var box = $('parcelBox');
        var showList = parcels.length > 1
            || (work.parcels && parcels.length > 0);
        if (!showList) {
            box.classList.add('hidden');
            $('backToList').classList.add('hidden');
            return;
        }
        box.classList.remove('hidden');
        $('parcelsTitle').textContent = t('معي {n} شحنة',
                                         { n: parcels.length });
        var list = $('parcelList');
        list.textContent = '';
        // الأقرب أولاً حين يُعرف موقع المندوب: خمسةٌ وعشرون طرفاً
        // مرتَّبةً برقم السجل تجعله يعبر الحي ثلاث مرات. وبلا موقعٍ
        // يبقى ترتيب الخادم - لا ترتيبٌ عشوائي.
        var ordered = parcels.slice();
        if (position.lat !== null && position.lng !== null) {
            ordered.forEach(function (parcel) {
                parcel._km = (parcel.lat && parcel.lng)
                    ? haversineKm(position.lat, position.lng,
                                  parcel.lat, parcel.lng)
                    : Number.MAX_VALUE;
            });
            ordered.sort(function (a, b) { return a._km - b._km; });
        }
        ordered.forEach(function (parcel) {
            var row = document.createElement('button');
            row.type = 'button';
            row.className = 'qd-parcel'
                + (parcel.id === focusId ? ' is-active' : '');
            var title = document.createElement('div');
            title.className = 'qd-parcel__name';
            title.textContent = parcel.customer_name || '-';
            var meta = document.createElement('div');
            meta.className = 'qd-parcel__meta';
            var bits = [parcel.tracking_number];
            if (parcel._km !== undefined && parcel._km !== Number.MAX_VALUE) {
                bits.push(parcel._km < 1
                    ? t('{n} م', { n: Math.round(parcel._km * 1000) })
                    : t('{n} كم', { n: parcel._km.toFixed(1) }));
            }
            if (parcel.district) { bits.push(parcel.district); }
            if (parcel.cod_amount > 0) {
                bits.push(t('تحصيل {amount}',
                            { amount: formatMoney(parcel.cod_amount) }));
            }
            meta.textContent = bits.join(' · ');
            row.appendChild(title);
            row.appendChild(meta);
            row.addEventListener('click', function () {
                focusId = parcel.id;
                sync(null);
            });
            list.appendChild(row);
        });
    }

    function renderOrder() {
        $('stateOffline').classList.add('hidden');
        $('stateWaiting').classList.add('hidden');
        $('orderBox').classList.remove('hidden');
        $('backToList').classList.toggle(
            'hidden', !(parcels.length > 1
                        || (work.parcels && parcels.length)));

        $('orderRef').textContent = order.merchant_order_id;
        $('clientChip').textContent = order.client_name || '';
        $('storeName').textContent = order.origin_type === 'driver_stock'
            ? (order.sim_operator || t('من عهدتك'))
            : (order.store_name || '-');
        $('customerName').textContent = order.customer_name || '-';
        // العنوان الوطني أولاً: الرمز المختصر يصل إلى المبنى بعينه،
        // ووصفُ الموظّف الحرّ يصل إلى الحي ثم يدور.
        var addr = order.full_address || order.short_address || '';
        $('customerAddrRow').classList.toggle('hidden', !addr);
        $('customerAddr').textContent = addr;
        $('customerMeta').textContent = order.address_notes
            || t('بلا وصف عنوان');
        $('callBtn').href = 'tel:' + (order.customer_phone || '');
        var wa = waNumber(order.customer_phone);
        $('waBtn').classList.toggle('hidden', !wa);
        if (wa) {
            $('waBtn').href = 'https://wa.me/' + wa + '?text='
                + encodeURIComponent(t(
                    'السلام عليكم، مندوب التوصيل - معي طلبك رقم {ref}. أنا في الطريق إليك.',
                    { ref: order.merchant_order_id || '' }));
        }

        var codBox = $('codBox');
        if (order.cod_amount > 0) {
            codBox.textContent = t('مطلوب تحصيل: {amount}',
                                   { amount: formatMoney(order.cod_amount) });
            codBox.classList.remove('hidden');
        } else {
            codBox.classList.add('hidden');
        }

        // بضاعةُ المندوب معه: لا فرعَ يُقصد، وإحداثياتُ الفرع صفر.
        // وكانت الملاحة تُرسله إلى (0,0) - خليج غينيا - ويقول له
        // الزرّ "التوجّه إلى فرع" لطلبٍ لا فرعَ له.
        var toStore = order.origin_type !== 'driver_stock'
            && (order.state === 'driver_assigned'
                || order.state === 'arrived_at_store');
        var lat = toStore ? order.store_lat : order.customer_lat;
        var lng = toStore ? order.store_lng : order.customer_lng;
        $('navBtn').href = 'https://www.google.com/maps/dir/?api=1'
            + '&destination=' + lat + ',' + lng + '&travelmode=driving';
        $('navBtn').textContent = toStore
            ? t('التوجّه إلى فرع {store}',
                { store: order.store_name || t('التاجر') })
            : t('التوجّه إلى موقع العميل');
        $('wazeBtn').href = 'https://waze.com/ul?ll=' + lat + ',' + lng
            + '&navigate=yes';
        $('storeMeta').textContent = order.origin_type === 'driver_stock'
            ? t('البضاعة معك - لا استلام من فرع')
            : t('عدد الأكياس: {n}', { n: order.bags_count || 1 });

        renderTrack();

        // قبل القبول: لا شيء إلا "قبلت" أو "لا أستطيع". إظهار بقية
        // الأزرار يجعل المندوب يمضي بلا تأكيد، فيبقى العدّاد يسحب
        // منه طلباً هو في طريقه إليه فعلاً.
        var pending = (order.state === 'driver_assigned' && !order.accepted);
        acceptLeft = pending ? (order.accept_seconds_left || 0) : 0;
        $('acceptBox').classList.toggle('hidden', !pending);
        $('stepBtn').classList.toggle('hidden', pending);
        $('failToggle').classList.toggle('hidden', pending);
        renderFailHint();
        // الردّ متاحٌ حتى يصل الفرع، لا قبل القبول وحده: الخادم
        // يقبله طالما الحالة "أُسند"، وإخفاؤه بعد القبول كان يترك
        // من انفجر إطاره بـ"تعذّر التسليم" وحدها - فيُغلق الطلب
        // إخفاقاً بدل أن يعود لمندوب آخر.
        $('declineBtn').classList.toggle(
            'hidden', order.state !== 'driver_assigned');
        renderAcceptTimer();

        var step = $('stepBtn');
        var pod = $('podBox');
        renderScan(pending);
        $('simBox').classList.toggle('hidden', !order.needs_sim);
        $('simOperator').textContent = order.sim_operator || '';
        if (order.state === 'driver_assigned') {
            pod.classList.add('hidden');
            step.textContent = t('وصلت إلى الفرع');
            step.className = 'qd-btn qd-btn--step';
        } else if (order.state === 'arrived_at_store') {
            pod.classList.add('hidden');
            step.textContent = t('استلمت الأكياس - بدء التوصيل');
            step.className = 'qd-btn qd-btn--nav';
        } else {
            pod.classList.remove('hidden');
            step.textContent = t('تأكيد التسليم للعميل');
            step.className = 'qd-btn qd-btn--primary';
        }
        // خطوةٌ محفوظة لهذا الطلب: الزرّ يُقفل ويقول حاله. وبلا هذا
        // يضغط المندوب عشراً وهو لا يرى تغييراً، فيُحفظ عشرُ نسخ
        // يرفض الخادم تسعاً منها.
        var waiting = pendingStateFor(order.id);
        if (waiting) {
            step.disabled = true;
            step.textContent = t('محفوظ على جوالك - بانتظار الشبكة');
            step.className = 'qd-btn qd-btn--ghost';
        } else {
            step.disabled = false;
        }
        tickCountdown(true);
    }

    function renderTrack() {
        // المرحلة المنجَزة والمرحلة الحالية: ثلاث خطوات لا خمس -
        // المندوب لا يعنيه "جارٍ البحث" ولا ما بعد التسليم.
        var reached = { driver_assigned: 0, arrived_at_store: 1,
                        picked_up: 2 }[order.state];
        if (reached === undefined) { reached = 0; }
        for (var i = 0; i < 3; i++) {
            var node = $('qdTrack' + i);
            if (!node) { continue; }
            node.classList.toggle('is-done', i < reached);
            node.classList.toggle('is-current', i === reached);
        }
    }

    function tickCountdown(force) {
        if (!order) { return; }
        if (!force && remaining > 0) { remaining -= 1; }
        var minutes = Math.floor(Math.abs(remaining) / 60);
        var seconds = Math.abs(remaining) % 60;
        var text = (remaining < 0 ? '-' : '')
            + String(minutes).padStart(2, '0') + ':'
            + String(seconds).padStart(2, '0');
        $('slaValue').textContent = text;
        $('slaBox').classList.toggle('is-late', remaining < LATE_SECONDS);
        $('slaLabel').textContent = remaining <= 0
            ? t('تجاوز الوقت المستهدف')
            : t('الوقت المتبقي للتسليم');
        if (!force && acceptLeft > 0) {
            acceptLeft -= 1;
            renderAcceptTimer();
        }
    }

    function renderAcceptTimer() {
        var box = $('acceptBox');
        if (!box || box.classList.contains('hidden')) { return; }
        $('acceptTimer').textContent = acceptLeft > 0
            ? t('{n} ثانية', { n: acceptLeft }) : t('لحظات');
        box.classList.toggle('is-urgent', acceptLeft <= 15);
    }

    // ==================================================================
    // القبول والردّ
    // ==================================================================
    function acceptOrder() {
        if (!order) { return; }
        var button = $('acceptBtn');
        button.disabled = true;
        callApi(API_ACCEPT.replace('{id}', order.id), {})
            .then(function (data) {
                button.disabled = false;
                stopAlertLoop();
                applyState(data);
                toast(t('تم - الطلب لك'), 'ok');
            })
            .catch(function (error) {
                button.disabled = false;
                handleApiError(error);
            });
    }

    function declineOrder() {
        if (!order) { return; }
        // سببٌ من قائمة لا نافذةُ prompt: النافذة مكتومةٌ في بعض
        // التطبيقات المثبَّتة، وكتابةُ سببٍ بإصبعٍ واحد على الطريق
        // تجعله يصمت بدل أن يردّ - والصمت هو ما نحاربه. والقائمة
        // ضغطةٌ واحدة، وأسبابُها هي ما يقع فعلاً.
        var picked = $('declineReason').value;
        var extra = $('declineNotes').value.trim();
        var reason = [picked, extra].filter(function (part) {
            return part;
        }).join(' - ');
        var button = $('declineSubmit');
        button.disabled = true;
        callApi(API_DECLINE.replace('{id}', order.id), { reason: reason })
            .then(function (data) {
                button.disabled = false;
                $('declineBox').classList.add('hidden');
                $('declineNotes').value = '';
                stopAlertLoop();
                applyState(data);
                toast(t('رُدّ الطلب - سيُسنَد لمندوب آخر'), 'ok');
            })
            .catch(function (error) {
                button.disabled = false;
                handleApiError(error);
            });
    }

    // ==================================================================
    // الصورة: تصغير قبل الإرسال
    // ==================================================================
    function preparePhoto(file) {
        // صورة جوال خام = أربعة ميجابايت، أي خمسة ونصف بعد base64 على
        // شبكة جوال. نُصغّرها في الجهاز: الإثبات لا يحتاج دقة كاملة.
        return new Promise(function (resolve, reject) {
            var reader = new FileReader();
            reader.onerror = function () { reject(new Error(t('تعذّر قراءة الصورة'))); };
            reader.onload = function () {
                var image = new Image();
                image.onerror = function () { reject(new Error(t('الملف ليس صورة'))); };
                image.onload = function () {
                    var max = 1280;
                    var scale = Math.min(1, max / Math.max(image.width, image.height));
                    var canvas = document.createElement('canvas');
                    canvas.width = Math.round(image.width * scale);
                    canvas.height = Math.round(image.height * scale);
                    canvas.getContext('2d').drawImage(
                        image, 0, 0, canvas.width, canvas.height);
                    resolve(canvas.toDataURL('image/jpeg', 0.72));
                };
                image.src = reader.result;
            };
            reader.readAsDataURL(file);
        });
    }

    function onPhotoChosen(event) {
        var file = event.target.files && event.target.files[0];
        if (!file) { return; }
        preparePhoto(file).then(function (dataUrl) {
            photoPayload = dataUrl;
            $('photoLabel').classList.add('is-set');
            $('photoLabelText').textContent = t('تم التقاط صورة الإثبات ✓');
        }).catch(function (error) {
            photoPayload = null;
            toast(error.message, 'error');
        });
    }

    // ==================================================================
    // الانتقالات
    // ==================================================================
    function nextState() {
        if (!order) { return null; }
        if (order.state === 'driver_assigned') { return 'arrived_at_store'; }
        if (order.state === 'arrived_at_store') { return 'picked_up'; }
        if (order.state === 'picked_up') { return 'delivered'; }
        return null;
    }

    function advance() {
        if (busy || !order) { return; }
        var target = nextState();
        if (!target) { return; }
        var body = { state: target };
        if (target === 'delivered') {
            var otp = $('otpInput').value.trim();
            if (!otp && !photoPayload) {
                toast(t('أدخل رمز التحقق من العميل أو صوّر الطلب عند الباب'),
                      'error');
                return;
            }
            if (otp) { body.otp_code = otp; }
            if (photoPayload) { body.photo_base64 = photoPayload; }
            // طلب شريحة: رقمها هو ما يُجيب لاحقاً على "أي شريحة بيد
            // من". وكان يُسأل بنافذة prompt - وهي مكتومةٌ في بعض
            // التطبيقات المثبَّتة، فلا يستطيع المندوب تسليم شريحةٍ
            // أصلاً ولا يرى سبباً. فصارت حقولاً في الصفحة.
            if (order.needs_sim) {
                var serial = $('simSerial').value.trim();
                if (!serial) {
                    toast(t('أدخل الرقم التسلسلي للشريحة لإتمام التسليم'),
                          'error');
                    $('simSerial').focus();
                    return;
                }
                body.sim_serial = serial;
                body.recipient_id = $('simRecipient').value.trim();
            }
        }
        submitStatus(body, $('stepBtn'));
    }

    // ==================================================================
    // المسح
    // ==================================================================
    var scanStream = null;
    var scanTimer = null;

    function submitScan() {
        // بلا شرطِ طلبٍ مفتوح: الأخذُ من مستودع تاجرٍ يجري وما على
        // الشاشة طلبٌ بعد - وكان الشرط يُسكت الزرَّ بلا رسالة، فيحسب
        // المندوب الماسحَ معطَّلاً.
        if (busy) { return; }
        var code = $('scanInput').value.trim();
        if (!code) {
            toast(t('امسح الرمز أو اكتبه'), 'error');
            $('scanInput').focus();
            return;
        }
        var body = { code: code };
        if (blindLoad.name && blindMode === 'return') {
            body.mode = 'return';
        }
        if (position.lat !== null && position.lng !== null) {
            body.lat = position.lat;
            body.lng = position.lng;
            body.accuracy = position.accuracy;
            body.fix_age = Math.round((Date.now() - position.at) / 1000);
        }
        busy = true;
        var button = $('scanBtn');
        var label = button.textContent;
        button.disabled = true;
        button.textContent = t('جاري التحقّق...');
        callApi('/api/v1/driver/scan', body)
            .then(function (data) {
                $('scanInput').value = '';
                toast(data.message || t('تم'), 'ok');
                // الرفض يهتزّ والقبول لا: اليد مشغولة بالكيس والعين
                // على الكاونتر، فالفرق يُحسّ لا يُقرأ.
                return sync(null);
            })
            .catch(function (error) {
                // الرفضُ الذي يستدعي فعلاً من الرجل يهتزّ: أعِد
                // الكيس، أو اقترب من المستودع، أو أقفِل حمولتك. أما
                // "رمزٌ غير معروف" فيُعيد التركيز بلا إفزاع - كيسٌ
                // لشركةٍ أخرى لا شأن له به.
                if (error.code === 'not_your_shipment'
                    || error.code === 'too_far'
                    || error.code === 'claim_limit') {
                    buzz([120, 60, 120]);
                }
                $('scanInput').select();
                return handleApiError(error);
            })
            .then(function () {
                busy = false;
                button.disabled = false;
                button.textContent = label;
            });
    }

    function buzz(pattern) {
        if (window.navigator && window.navigator.vibrate) {
            try { window.navigator.vibrate(pattern); } catch (error) { }
        }
    }

    function scanCameraSupported() {
        return typeof window.BarcodeDetector !== 'undefined'
            && window.navigator.mediaDevices
            && window.navigator.mediaDevices.getUserMedia;
    }

    function stopScanCamera() {
        if (scanTimer) { window.clearInterval(scanTimer); scanTimer = null; }
        if (scanStream) {
            scanStream.getTracks().forEach(function (track) {
                track.stop();
            });
            scanStream = null;
        }
        var video = $('scanVideo');
        if (video) { video.classList.add('hidden'); video.srcObject = null; }
    }

    function startScanCamera() {
        // BarcodeDetector أصليٌّ في كروم أندرويد - بلا مكتبة تُحمَّل
        // على شبكة الجوال. ومن لا يدعمه يكتب الرقم، فالحقل لا يُخفى
        // أبداً: ملصقٌ ممزَّق أو ماسحٌ فارغ البطارية يُقرأ بالعين.
        if (!scanCameraSupported()) {
            toast(t('الكاميرا غير متاحة - اكتب الرقم'), 'error');
            return;
        }
        var video = $('scanVideo');
        var detector = new window.BarcodeDetector({
            formats: ['code_128', 'code_39', 'ean_13', 'qr_code', 'itf']
        });
        window.navigator.mediaDevices.getUserMedia({
            video: { facingMode: 'environment' }
        }).then(function (stream) {
            scanStream = stream;
            video.srcObject = stream;
            video.classList.remove('hidden');
            return video.play();
        }).then(function () {
            scanTimer = window.setInterval(function () {
                detector.detect(video).then(function (codes) {
                    if (!codes || !codes.length) { return; }
                    $('scanInput').value = codes[0].rawValue || '';
                    stopScanCamera();
                    submitScan();
                }).catch(function () { });
            }, 400);
        }).catch(function () {
            toast(t('تعذّر فتح الكاميرا - اكتب الرقم'), 'error');
            stopScanCamera();
        });
    }

    function submitFailure() {
        if (busy || !order) { return; }
        submitStatus({
            state: 'failed',
            failure_reason: $('failReason').value,
            failure_notes: $('failNotes').value
        }, $('failSubmit'));
    }

    function submitStatus(body, button, targetId) {
        // الموقع يُرفق بكل تغيير حالة: الخادم كان يعرف آخر نبضة
        // استطلاع (كل ثماني ثوان) لا موقع لحظة الضغط - والفرق بينهما
        // هو ما يُحتجّ به. و pos_at وقتُ القراءة مطلقاً: fix_age
        // يُحسب لحظة الإرسال، وقد يكون بعد حفظٍ في الصندوق الصادر.
        if (position.lat !== null && position.lng !== null) {
            body.lat = position.lat;
            body.lng = position.lng;
            body.accuracy = position.accuracy;
            body.pos_at = position.at;
        }
        // targetId: طلبٌ من قائمة "بانتظار رد العميل" لا الطلب المعروض.
        var orderId = targetId || order.id;
        var isCurrent = !!order && order.id === orderId;
        busy = true;
        var label = button.textContent;
        button.disabled = true;
        button.textContent = t('جاري الإرسال...');
        callApi('/api/v1/driver/order/' + orderId + '/status',
                withFixAge(body))
            .then(function (result) {
                // حقولُ الطلب المعروض لا تُمسح لأجل سطرٍ من قائمة الانتظار.
                if (isCurrent) {
                    $('otpInput').value = '';
                    $('photoInput').value = '';
                    photoPayload = null;
                    $('photoLabel').classList.remove('is-set');
                    $('photoLabelText').textContent = t('صوّر الطلب عند الباب');
                    $('failBox').classList.add('hidden');
                    $('failNotes').value = '';
                    $('simSerial').value = '';
                    $('simRecipient').value = '';
                }
                var followup = result && result.followup;
                if (followup) {
                    toast(t('سُجّلت المحاولة - اليوم {day} من {days}. الطلب في «بانتظار رد العميل»',
                            { day: followup.day, days: followup.days }), 'ok');
                } else if (body.state === 'delivered') {
                    toast(t('تم تسليم الطلب - أحسنت'), 'ok');
                } else if (body.state === 'failed') {
                    toast(t('سُجِّل تعذّر التسليم'), 'ok');
                }
                return sync(null);
            })
            .catch(function (error) {
                // لا شبكة: الفعل جرى فعلاً (وصل، استلم، سلّم) فلا
                // يُهدر لأجل برجٍ ضعيف. يُحفظ على الجوال ويُرسل من
                // تلقائه حين تعود.
                if (error && error.offline) {
                    if (enqueue(orderId, body)) {
                        toast(t('لا شبكة الآن - حُفظ على جوالك وسيُرسل تلقائياً'), 'ok');
                        if (order) { renderOrder(); }
                        return;
                    }
                    toast(t('لا شبكة ولا مساحة للحفظ - أعد المحاولة بعد قليل'), 'error');
                    return;
                }
                return handleApiError(error);
            })
            .then(function () {
                busy = false;
                button.disabled = false;
                button.textContent = label;
            });
    }

    // ==================================================================
    // التثبيت على الشاشة الرئيسية والعامل الخدمي
    // ==================================================================
    function setupInstall() {
        window.addEventListener('beforeinstallprompt', function (event) {
            event.preventDefault();
            installEvent = event;
            $('installBox').classList.remove('hidden');
        });
        $('installBtn').addEventListener('click', function () {
            if (!installEvent) { return; }
            installEvent.prompt();
            installEvent = null;
            $('installBox').classList.add('hidden');
        });
        window.addEventListener('appinstalled', function () {
            $('installBox').classList.add('hidden');
        });
    }

    function setupServiceWorker() {
        if (!('serviceWorker' in navigator)) { return; }
        // النطاق /driver يحتاج ترويسة Service-Worker-Allowed، وهي
        // تُرسَل من مسار أودو لا من ملف static.
        navigator.serviceWorker.register('/driver/sw.js', { scope: '/driver' })
            .then(function () { return navigator.serviceWorker.ready; })
            .then(function (registration) {
                swRegistration = registration;
                ensurePushSubscription();
            })
            .catch(function () { /* يعمل التطبيق بلا تخزين مؤقت */ });
    }

    // ==================================================================
    // الإقلاع
    // ==================================================================
    function boot() {
        $('loginBtn').addEventListener('click', doLogin);
        $('passkeyLoginBtn').addEventListener('click', doPasskeyLogin);
        renderPasskeyLogin();
        $('platformRequestsBtn').addEventListener('click', function () {
            showTab('requests');
        });
        $('loginPin').addEventListener('keydown', function (event) {
            if (event.key === 'Enter') { doLogin(); }
        });
        $('onlineSwitch').addEventListener('change', function (event) {
            toggleOnline(event.target.checked);
        });
        $('logoutBtn').addEventListener('click', function () {
            if (order) {
                toast(t('لا تخرج وعليك طلب لم يُغلق بعد'), 'error');
                return;
            }
            endSession(true);
        });
        $('stepBtn').addEventListener('click', advance);
        $('scanBtn').addEventListener('click', submitScan);
        $('blindPickBtn').addEventListener('click', fetchWarehouses);
        $('blindTakeBtn').addEventListener('click', function () {
            setBlindMode('take');
        });
        $('blindReturnBtn').addEventListener('click', function () {
            setBlindMode('return');
        });
        $('blindOpenBtn').addEventListener('click', openBlindLoad);
        $('blindDoneToggle').addEventListener('click', function () {
            blindShowDone = !blindShowDone;
            renderBlind();
        });
        $('backToList').addEventListener('click', function () {
            focusId = null;
            $('orderBox').classList.add('hidden');
            renderParcels();
        });
        // الماسح السلكي يكتب الرقم ثم Enter: فالمسح يُرسل بلا ضغطة.
        $('scanInput').addEventListener('keydown', function (event) {
            if (event.key === 'Enter') { event.preventDefault(); submitScan(); }
        });
        if (scanCameraSupported()) {
            $('scanCamBtn').classList.remove('hidden');
            $('scanCamBtn').addEventListener('click', startScanCamera);
        }
        $('acceptBtn').addEventListener('click', acceptOrder);
        // الزرّ يفتح الصندوق، والتأكيد يردّ: ردُّ طلبٍ بضغطةٍ واحدة
        // بلا سبب كان يُفقد غرفةَ العمليات علمَ ما يجري في الميدان.
        $('declineBtn').addEventListener('click', function () {
            $('declineBox').classList.toggle('hidden');
        });
        $('declineSubmit').addEventListener('click', declineOrder);
        $('outboxBtn').addEventListener('click', function () {
            flushOutbox();
        });
        $('copyAddrBtn').addEventListener('click', function () {
            copyText($('customerAddr').textContent, t('نُسخ العنوان'));
        });
        $('failToggle').addEventListener('click', function () {
            $('failBox').classList.toggle('hidden');
        });
        $('failSubmit').addEventListener('click', submitFailure);
        $('failReason').addEventListener('change', renderFailHint);
        $('photoInput').addEventListener('change', onPhotoChosen);

        window.addEventListener('online', function () {
            setNetworkBar(false);
            // عودةُ الشبكة حدثٌ نعرفه قبل أن يعرفه المندوب: يُرسل ما
            // حُفظ فوراً، لا عند أول استطلاع بعد ثماني ثوان.
            flushOutbox();
        });
        window.addEventListener('offline', function () { setNetworkBar(true); });
        // إشعارٌ وصل والتطبيقُ مفتوح: يُسأل الخادمُ الآن، لا عند النداء
        // التالي بعد نصف دقيقة.
        if (navigator.serviceWorker && navigator.serviceWorker.addEventListener) {
            navigator.serviceWorker.addEventListener('message', function (event) {
                if (event.data && event.data.type === 'qd-push' && session) {
                    sync(null);
                }
            });
        }
        document.addEventListener('visibilitychange', function () {
            if (document.visibilityState !== 'visible' || !session) { return; }
            // العودة من الخلفية: المتصفح يُوقف المؤقّتات، فنُحدّث فوراً
            // بدل إظهار طلب قديم ومؤقّت متأخّر.
            if (isOnline) { requestWakeLock(); }
            // عاد ينظر إلى الشاشة: الطلب صار مرئياً فيتوقّف التكرار.
            if (order) { orderSeen = true; stopAlertLoop(); }
            if (outbox.length) { flushOutbox(); }
            sync(null);
        });

        // أول لمسة على الصفحة تفتح قناة الصوت: قد يكون المندوب
        // "متاح" من جلسة سابقة فلا يمرّ على مفتاح الوردية أصلاً.
        document.addEventListener('pointerdown', function onFirstTouch() {
            unlockAudio();
            document.removeEventListener('pointerdown', onFirstTouch);
        }, { once: true });

        // لمس بطاقة الطلب = رآه: يتوقّف التكرار.
        $('orderBox').addEventListener('pointerdown', function () {
            orderSeen = true;
            stopAlertLoop();
        });

        window.qdTabs.register({
            id: 'home', label: 'الرئيسية', order: 0, pane: $('tabHome'),
            icon: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>'
        });
        // رابطُ الإشعار يفتح التبويبَ المقصود: "قُبل طلبك" تُفتح على
        // «طلباتي» لا على شاشة التوصيل.
        window.addEventListener('hashchange', function () {
            var id = window.location.hash.replace('#', '') || 'home';
            if (id !== currentTab) { showTab(id); }
        });

        applyLang(storedLang() || 'ar');
        $('langBtn').addEventListener('click', function () {
            applyLang(lang === 'en' ? 'ar' : 'en');
            // ما رسمه الجافاسكربت قبل التبديل مكتوبٌ باللغة السابقة
            // وأصلُه محفوظٌ بها - فلا يُترجم عن نفسه. والجلبُ يعيد
            // رسمه كلَّه من جديد.
            if (session && session.token) { sync(null); }
        });

        setupInstall();
        setupServiceWorker();

        // الصندوق الصادر يُقرأ قبل أي شيء: التطبيق قد يكون أُغلق
        // قسراً وفيه تسليمٌ لم يُرسل، ففتحُه من جديد هو أول فرصةٍ له.
        outbox = loadOutbox();
        renderOutbox();

        session = loadSession();
        if (session && session.token) { startApp(); } else { showLogin(); }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
