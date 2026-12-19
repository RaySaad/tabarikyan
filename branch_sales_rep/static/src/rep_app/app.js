/* تطبيق مندوب المبيعات - بلا أي مكتبة خارجية.
 *
 * صفحةٌ واحدة: الدخول برقم الجوال ورمزٍ سري، ثم رفعُ طلبات البيع
 * لعملاء المندوب. كل البيانات من الخادم بعد الدخول، ورمزُ الجلسة وحده
 * يُحفظ على الجوال.
 */
(function () {
    'use strict';

    var SESSION_KEY = 'brs_session';
    var API = '/api/v1/rep/';

    var state = {
        session: null,
        labels: {},
        currency: '',
        maxDiscount: 0,
        customer: null,
        cart: [],          // {product_id, name, code, uom, price, qty, discount}
        orderRef: null,    // معرّفٌ ثابت للطلب الجاري: إعادةُ الإرسال لا تُكرّره
        submitting: false,
    };

    // ------------------------------------------------------------------
    // أدوات
    // ------------------------------------------------------------------
    function $(id) { return document.getElementById(id); }

    function show(screen) {
        var screens = document.querySelectorAll('.screen');
        for (var i = 0; i < screens.length; i++) {
            screens[i].classList.add('hidden');
        }
        $('screen-' + screen).classList.remove('hidden');
        window.scrollTo(0, 0);
    }

    function toast(message, isError) {
        var el = $('toast');
        el.textContent = message;
        el.classList.toggle('toast--error', !!isError);
        el.classList.remove('hidden');
        clearTimeout(toast.timer);
        toast.timer = setTimeout(function () { el.classList.add('hidden'); }, 4000);
    }

    function money(value, currency) {
        var number = Number(value || 0);
        var text = number.toLocaleString('en-US', {
            minimumFractionDigits: 2, maximumFractionDigits: 2,
        });
        return text + ' ' + (currency === undefined ? state.currency : currency);
    }

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) { node.className = className; }
        if (text !== undefined && text !== null) { node.textContent = text; }
        return node;
    }

    function debounce(fn, wait) {
        var timer = null;
        return function () {
            var args = arguments;
            clearTimeout(timer);
            timer = setTimeout(function () { fn.apply(null, args); }, wait);
        };
    }

    function newRef() {
        if (window.crypto && window.crypto.randomUUID) {
            return window.crypto.randomUUID().replace(/-/g, '');
        }
        return Date.now().toString(36) + Math.random().toString(36).slice(2);
    }

    // ------------------------------------------------------------------
    // الجلسة والـAPI
    // ------------------------------------------------------------------
    function loadSession() {
        try {
            var raw = window.localStorage.getItem(SESSION_KEY);
            return raw ? JSON.parse(raw) : null;
        } catch (e) { return null; }
    }

    function saveSession(value) {
        state.session = value;
        try {
            if (value) {
                window.localStorage.setItem(SESSION_KEY, JSON.stringify(value));
            } else {
                window.localStorage.removeItem(SESSION_KEY);
            }
        } catch (e) { /* تخزينٌ ممتلئ أو مُعطَّل: الجلسة تبقى في الذاكرة */ }
    }

    function api(path, body) {
        var headers = { 'Content-Type': 'application/json' };
        if (state.session && state.session.token) {
            headers.Authorization = 'Bearer ' + state.session.token;
        }
        return window.fetch(API + path, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify(body || {}),
            credentials: 'omit',
        }).then(function (response) {
            return response.json().catch(function () {
                return { status: 'error', error: 'ردٌّ غير مفهوم من الخادم.' };
            }).then(function (data) {
                if (response.status === 401 && data.code === 'session_expired') {
                    saveSession(null);
                    show('login');
                }
                if (!response.ok || data.status !== 'success') {
                    var error = new Error(data.error || 'تعذّر تنفيذ الطلب.');
                    error.status = response.status;
                    throw error;
                }
                return data;
            });
        }, function () {
            throw new Error('لا اتصال بالخادم. تحقّق من الشبكة وأعد المحاولة.');
        });
    }

    // ------------------------------------------------------------------
    // الدخول
    // ------------------------------------------------------------------
    function onLogin(event) {
        event.preventDefault();
        var phone = $('loginPhone').value.trim();
        var pin = $('loginPin').value.trim();
        var error = $('loginError');
        error.classList.add('hidden');
        $('loginBtn').disabled = true;
        api('login', { phone: phone, pin: pin }).then(function (data) {
            saveSession({ token: data.token, name: data.name,
                          expires_at: data.expires_at });
            $('loginPin').value = '';
            loadHome();
        }).catch(function (err) {
            error.textContent = err.message;
            error.classList.remove('hidden');
        }).then(function () {
            $('loginBtn').disabled = false;
        });
    }

    function onLogout() {
        api('logout').catch(function () { /* الخروج محليٌّ على كل حال */ });
        saveSession(null);
        show('login');
    }

    // ------------------------------------------------------------------
    // الطلبات
    // ------------------------------------------------------------------
    var STATUS_CLASS = {
        draft: 'badge--amber', sent: 'badge--blue', sale: 'badge--green',
        invoiced: 'badge--green', cancel: 'badge--red',
    };

    function renderOrders(list, orders) {
        list.innerHTML = '';
        if (!orders.length) {
            list.appendChild(el('li', 'list__empty', 'لا طلبات بعد.'));
            return;
        }
        orders.forEach(function (order) {
            var item = el('li', 'list__item');
            var main = el('div', 'list__main');
            main.appendChild(el('div', 'list__title', order.customer));
            main.appendChild(el('div', 'list__sub',
                order.name + ' · ' + order.date + ' · ' + order.lines + ' صنف'));
            var side = el('div', 'list__side');
            side.appendChild(el('div', 'list__amount', money(order.total, order.currency)));
            side.appendChild(el('span', 'badge ' + (STATUS_CLASS[order.status] || ''),
                state.labels[order.status] || order.status));
            item.appendChild(main);
            item.appendChild(side);
            list.appendChild(item);
        });
    }

    function loadHome() {
        show('home');
        $('homeName').textContent = (state.session && state.session.name) || '';
        api('home').then(function (data) {
            var summary = data.summary;
            state.labels = data.labels || {};
            state.currency = summary.currency || '';
            state.maxDiscount = Number(summary.max_discount || 0);
            $('homeName').textContent = summary.name;
            $('homeCompany').textContent = summary.company;
            $('statPending').textContent = summary.pending_count;
            $('statConfirmed').textContent = money(summary.confirmed_amount);
            $('statConfirmedCount').textContent = summary.confirmed_count + ' طلب';
            $('statInvoiced').textContent = money(summary.invoiced_amount);
            renderOrders($('homeOrders'), data.orders);
        }).catch(function (err) { toast(err.message, true); });
    }

    function loadAllOrders() {
        show('orders');
        $('allOrders').innerHTML = '';
        api('orders').then(function (data) {
            state.labels = data.labels || state.labels;
            renderOrders($('allOrders'), data.orders);
        }).catch(function (err) { toast(err.message, true); });
    }

    // ------------------------------------------------------------------
    // طلب جديد: العميل
    // ------------------------------------------------------------------
    function startNewOrder() {
        state.customer = null;
        state.cart = [];
        state.orderRef = newRef();
        $('orderNote').value = '';
        $('customerSearch').value = '';
        $('productSearch').value = '';
        $('productList').innerHTML = '';
        $('stepCustomer').classList.remove('hidden');
        $('stepProducts').classList.add('hidden');
        $('newCustomerBox').classList.add('hidden');
        show('new');
        searchCustomers('');
    }

    function searchCustomers(query) {
        api('customers', { query: query }).then(function (data) {
            var list = $('customerList');
            list.innerHTML = '';
            $('customerEmpty').classList.toggle('hidden',
                !!(data.customers.length || query));
            if (!data.customers.length && query) {
                list.appendChild(el('li', 'list__empty', 'لا نتائج.'));
            }
            data.customers.forEach(function (customer) {
                var item = el('li', 'list__item list__item--tap');
                var main = el('div', 'list__main');
                main.appendChild(el('div', 'list__title', customer.name));
                var sub = [customer.phone, customer.city].filter(Boolean).join(' · ');
                if (sub) { main.appendChild(el('div', 'list__sub', sub)); }
                item.appendChild(main);
                if (customer.pending) {
                    item.appendChild(el('span', 'badge badge--amber', 'جديد'));
                }
                item.addEventListener('click', function () { chooseCustomer(customer); });
                list.appendChild(item);
            });
        }).catch(function (err) { toast(err.message, true); });
    }

    function showCustomerForm(open) {
        $('newCustomerBox').classList.toggle('hidden', !open);
        $('stepCustomer').classList.toggle('hidden', open);
        $('newCustomerError').classList.add('hidden');
        if (open) {
            // ما كتبه في البحث غالباً هو اسمُ العميل أو جوالُه: لا يُعاد كتابته.
            var query = $('customerSearch').value.trim();
            var digits = query.replace(/\D/g, '');
            $('ncName').value = digits.length >= 9 ? '' : query;
            $('ncPhone').value = digits.length >= 9 ? query : '';
            $('ncCity').value = '';
            $('ncVat').value = '';
            $('ncName').focus();
        }
    }

    function onCreateCustomer(event) {
        event.preventDefault();
        var error = $('newCustomerError');
        error.classList.add('hidden');
        $('ncSaveBtn').disabled = true;
        api('customer/new', {
            name: $('ncName').value,
            phone: $('ncPhone').value,
            city: $('ncCity').value,
            vat: $('ncVat').value,
        }).then(function (data) {
            $('newCustomerBox').classList.add('hidden');
            chooseCustomer(data.customer);
        }).catch(function (err) {
            error.textContent = err.message;
            error.classList.remove('hidden');
        }).then(function () {
            $('ncSaveBtn').disabled = false;
        });
    }

    function chooseCustomer(customer) {
        if (state.customer && state.customer.id !== customer.id) {
            // سعرُ الصنف من قائمة أسعار العميل: سلّةٌ سُعّرت لغيره تُفرَّغ.
            state.cart = [];
        }
        state.customer = customer;
        $('chosenCustomer').textContent = customer.name;
        $('stepCustomer').classList.add('hidden');
        $('stepProducts').classList.remove('hidden');
        renderCart();
        searchProducts($('productSearch').value.trim());
    }

    // ------------------------------------------------------------------
    // طلب جديد: الأصناف والسلة
    // ------------------------------------------------------------------
    function searchProducts(query) {
        if (!state.customer) { return; }
        api('products', { query: query, customer_id: state.customer.id }).then(function (data) {
            state.currency = data.currency || state.currency;
            state.maxDiscount = Number(data.max_discount || 0);
            var list = $('productList');
            list.innerHTML = '';
            if (!data.products.length) {
                list.appendChild(el('li', 'list__empty', 'لا أصناف مطابقة.'));
            }
            data.products.forEach(function (product) {
                var item = el('li', 'list__item list__item--tap');
                var main = el('div', 'list__main');
                main.appendChild(el('div', 'list__title', product.name));
                main.appendChild(el('div', 'list__sub',
                    money(product.price) + (product.uom ? ' / ' + product.uom : '')));
                var add = el('span', 'add', '+');
                item.appendChild(main);
                item.appendChild(add);
                item.addEventListener('click', function () { addToCart(product); });
                list.appendChild(item);
            });
        }).catch(function (err) { toast(err.message, true); });
    }

    function addToCart(product) {
        var line = state.cart.find(function (l) { return l.product_id === product.id; });
        if (line) {
            line.qty += 1;
        } else {
            state.cart.push({ product_id: product.id, name: product.name,
                              uom: product.uom, price: product.price,
                              qty: 1, discount: 0 });
        }
        renderCart();
        toast('أُضيف: ' + product.name);
    }

    function lineTotal(line) {
        return line.price * line.qty * (1 - (line.discount || 0) / 100);
    }

    function renderCart() {
        var list = $('cartList');
        list.innerHTML = '';
        var total = 0;
        state.cart.forEach(function (line, index) {
            total += lineTotal(line);
            var item = el('li', 'cart');
            var head = el('div', 'cart__head');
            head.appendChild(el('div', 'list__title', line.name));
            var remove = el('button', 'btn btn--link btn--danger', 'حذف');
            remove.type = 'button';
            remove.addEventListener('click', function () {
                state.cart.splice(index, 1);
                renderCart();
            });
            head.appendChild(remove);
            item.appendChild(head);

            var row = el('div', 'cart__row');
            var minus = el('button', 'qty-btn', '−');
            minus.type = 'button';
            var qty = el('input', 'qty');
            qty.type = 'number';
            qty.inputMode = 'decimal';
            qty.min = '0';
            qty.step = 'any';
            qty.value = line.qty;
            var plus = el('button', 'qty-btn', '+');
            plus.type = 'button';
            minus.addEventListener('click', function () {
                line.qty = Math.max(1, line.qty - 1);
                renderCart();
            });
            plus.addEventListener('click', function () {
                line.qty += 1;
                renderCart();
            });
            qty.addEventListener('change', function () {
                var value = parseFloat(qty.value);
                line.qty = value > 0 ? value : 1;
                renderCart();
            });
            row.appendChild(minus);
            row.appendChild(qty);
            row.appendChild(plus);
            row.appendChild(el('span', 'cart__uom', line.uom || ''));
            row.appendChild(el('strong', 'cart__total', money(lineTotal(line))));
            item.appendChild(row);

            if (state.maxDiscount > 0) {
                var discountRow = el('label', 'cart__discount');
                discountRow.appendChild(el('span', null,
                    'خصم % (حتى ' + state.maxDiscount + ')'));
                var discount = el('input', 'qty');
                discount.type = 'number';
                discount.inputMode = 'decimal';
                discount.min = '0';
                discount.max = String(state.maxDiscount);
                discount.step = 'any';
                discount.value = line.discount || 0;
                discount.addEventListener('change', function () {
                    var value = parseFloat(discount.value) || 0;
                    if (value > state.maxDiscount) {
                        toast('الخصم الأعلى المسموح ' + state.maxDiscount + '%', true);
                        value = state.maxDiscount;
                    }
                    line.discount = Math.max(0, value);
                    renderCart();
                });
                discountRow.appendChild(discount);
                item.appendChild(discountRow);
            }
            list.appendChild(item);
        });
        $('cartEmpty').classList.toggle('hidden', state.cart.length > 0);
        $('cartCount').textContent = state.cart.length ? state.cart.length + ' صنف' : '';
        $('cartTotal').textContent = money(total);
        $('submitOrderBtn').disabled = !state.cart.length || state.submitting;
    }

    function submitOrder() {
        if (!state.customer || !state.cart.length || state.submitting) { return; }
        state.submitting = true;
        $('submitOrderBtn').disabled = true;
        $('submitOrderBtn').textContent = 'جارٍ الرفع…';
        api('order', {
            customer_id: state.customer.id,
            ref: state.orderRef,
            note: $('orderNote').value,
            lines: state.cart.map(function (line) {
                return { product_id: line.product_id, qty: line.qty,
                         discount: line.discount || 0 };
            }),
        }).then(function (data) {
            state.cart = [];
            state.orderRef = null;
            $('doneTitle').textContent = data.order.name;
            $('doneMessage').textContent = data.message;
            // سطران لا سطرٌ واحد: اسمٌ لاتينيٌّ ومبلغٌ في جملةٍ عربية كانا
            // يُقلبان، فيقفز رمزُ العملة إلى الطرف الآخر.
            $('doneCustomer').textContent = data.order.customer;
            $('doneTotal').textContent = money(data.order.total, data.order.currency);
            show('done');
        }).catch(function (err) {
            // المعرّفُ نفسه يبقى: إعادةُ المحاولة بعد انقطاعٍ لا تُنشئ طلباً ثانياً.
            toast(err.message, true);
        }).then(function () {
            state.submitting = false;
            $('submitOrderBtn').textContent = 'رفع الطلب';
            renderCart();
        });
    }

    // ------------------------------------------------------------------
    // الربط
    // ------------------------------------------------------------------
    function bind() {
        $('loginForm').addEventListener('submit', onLogin);
        $('logoutBtn').addEventListener('click', onLogout);
        $('newOrderBtn').addEventListener('click', startNewOrder);
        $('doneNewBtn').addEventListener('click', startNewOrder);
        $('allOrdersBtn').addEventListener('click', loadAllOrders);
        $('submitOrderBtn').addEventListener('click', submitOrder);
        $('newCustomerBtn').addEventListener('click', function () { showCustomerForm(true); });
        $('ncCancelBtn').addEventListener('click', function () { showCustomerForm(false); });
        $('newCustomerBox').addEventListener('submit', onCreateCustomer);
        $('changeCustomerBtn').addEventListener('click', function () {
            $('stepProducts').classList.add('hidden');
            $('stepCustomer').classList.remove('hidden');
            searchCustomers($('customerSearch').value.trim());
        });
        $('customerSearch').addEventListener('input', debounce(function () {
            searchCustomers($('customerSearch').value.trim());
        }, 300));
        $('productSearch').addEventListener('input', debounce(function () {
            searchProducts($('productSearch').value.trim());
        }, 300));
        var homes = document.querySelectorAll('.js-home');
        for (var i = 0; i < homes.length; i++) {
            homes[i].addEventListener('click', function () {
                if (state.cart.length && !$('screen-new').classList.contains('hidden')
                        && !window.confirm('تُلغى السلة الحالية. متابعة؟')) {
                    return;
                }
                state.cart = [];
                loadHome();
            });
        }
    }

    function start() {
        bind();
        state.session = loadSession();
        var expired = state.session && state.session.expires_at
            && new Date(state.session.expires_at.replace(' ', 'T') + 'Z') < new Date();
        if (!state.session || !state.session.token || expired) {
            saveSession(null);
            show('login');
            return;
        }
        loadHome();
    }

    document.addEventListener('DOMContentLoaded', start);
}());
