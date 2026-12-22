/** @odoo-module **/
import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";
import { KpiChart } from "./kpi_chart";

function iso(d) {
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** المدى الجاهز ← [من، إلى]. «هذا الشهر» حتى اليوم لا حتى آخر الشهر. */
function presetRange(preset) {
    const today = new Date();
    const y = today.getFullYear();
    const m = today.getMonth();
    const d = today.getDate();
    switch (preset) {
        case "today":
            return [iso(today), iso(today)];
        case "last_7":
            return [iso(new Date(y, m, d - 6)), iso(today)];
        case "last_month":
            return [iso(new Date(y, m - 1, 1)), iso(new Date(y, m, 0))];
        default:
            return [iso(new Date(y, m, 1)), iso(today)];
    }
}

const SORTERS = {
    rank: (c) => (c.rank === null ? Infinity : c.rank),
    name: (c) => c.name.toLowerCase(),
    orders: (c) => c.orders,
    orders_per_day: (c) => c.orders_per_day ?? -1,
    target_gap: (c) => c.target_gap ?? -Infinity,
    trend: (c) => c.trend ?? -Infinity,
    ontime_rate: (c) => c.ontime_rate ?? -1,
    hours_rate: (c) => c.hours_rate ?? -1,
    late_count: (c) => c.late_count,
    score: (c) => c.score ?? -1,
};

const PILLS = {
    all: () => true,
    below: (c) => c.target_gap !== null && c.target_gap < 0,
    major: (c) => c.major_delay_orders > 0,
    sla: (c) => c.fast30_rate === 100,
    rising: (c) => (c.trend || 0) > 0,
};

// نسبٌ تُعدّ «لكل 100» لا نسبةً مئوية: تُكتب بلا علامة %.
const LOWER_RATES = new Set(["late_rate", "missed_punch_rate", "major_delay_rate", "negative_feedback_rate", "premark_rate"]);

// علامة الاقتباس برمزها: مستخرج الترجمة يقرأ تعبيراً منتظماً فيه اقتباسٌ
// بدايةَ نص، فيُسقط ما بعده من عبارات الملف.
const QUOTE = String.fromCharCode(34);

/** خلية CSV: الفاصلة والاقتباس والسطر الجديد داخل علامتي اقتباس. */
function csvCell(value) {
    const text = value === null || value === undefined ? "" : String(value);
    if ([",", ";", "\n", QUOTE].some((ch) => text.includes(ch))) {
        return QUOTE + text.split(QUOTE).join(QUOTE + QUOTE) + QUOTE;
    }
    return text;
}

export class CourierKpiDashboard extends Component {
    static template = "courier_kpi.Dashboard";
    static components = { KpiChart };
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.root = useRef("root");
        const [dateFrom, dateTo] = presetRange("this_month");
        this.state = useState({
            preset: "this_month",
            dateFrom,
            dateTo,
            platformId: "",
            store: "",
            data: null,
            loading: false,
            error: "",
            search: "",
            pill: "all",
            sortKey: "rank",
            sortAsc: true,
            profile: null,
            profileLoading: false,
        });
        this.presets = [
            ["today", _t("Today")],
            ["last_7", _t("7 days")],
            ["this_month", _t("This month")],
            ["last_month", _t("Last month")],
            ["custom", _t("Custom")],
        ];
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.error = "";
        try {
            this.state.data = await this.orm.call("courier.kpi.dashboard", "get_data", [
                this.state.dateFrom,
                this.state.dateTo,
                this.platformArg,
                this.state.store || false,
            ]);
            if (this.state.profile) {
                await this.loadProfile(this.state.profile.employee_id);
            }
        } catch (error) {
            this.state.error = (error && error.data && error.data.message) || _t("The dashboard could not be loaded.");
        } finally {
            this.state.loading = false;
        }
    }

    // ------------------------------------------------------------ المرشّحات
    setPreset(preset) {
        this.state.preset = preset;
        if (preset !== "custom") {
            [this.state.dateFrom, this.state.dateTo] = presetRange(preset);
            this.load();
        }
    }

    onDate(field, ev) {
        this.state[field] = ev.target.value;
        if (this.state.dateFrom && this.state.dateTo) {
            this.load();
        }
    }

    onPlatform(ev) {
        this.state.platformId = ev.target.value;
        this.state.store = "";
        this.load();
    }

    onStore(ev) {
        this.state.store = ev.target.value;
        this.load();
    }

    get platformArg() {
        return this.state.platformId ? parseInt(this.state.platformId, 10) : false;
    }

    get rangeLabel() {
        if (!this.state.data) {
            return "";
        }
        const fmt = (s) =>
            new Date(s + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
        const { date_from, date_to } = this.state.data;
        return date_from === date_to ? fmt(date_from) : `${fmt(date_from)} – ${fmt(date_to)}`;
    }

    // ------------------------------------------------------------ التحديث
    get lastSyncText() {
        return _t("Last data received %(when)s", { when: this.state.data.sync.last });
    }

    get pendingText() {
        return _t("Update requested - waiting for the agent");
    }

    /** الزر يطلب ولا ينتظر: الوكيل يسأل كل دقيقة، فتُعاد قراءة الأرقام
     *  بعد دقيقتين تلقائياً. */
    async requestSync() {
        await this.orm.call("courier.kpi.platform", "action_request_sync_all", []);
        this.notification.add(
            _t("Update requested. The agent picks it up within a minute and the numbers follow shortly after."),
            { type: "info" }
        );
        await this.load();
        clearTimeout(this.syncTimer);
        this.syncTimer = setTimeout(() => this.load(), 120000);
    }

    // ------------------------------------------------------------ التنسيق
    fmt(value, unit = "") {
        if (value === null || value === undefined) {
            return "—";
        }
        return Number(value).toLocaleString("en-US", { maximumFractionDigits: 1 }) + unit;
    }

    /** التغيّر عن الفترة السابقة: نسبةٌ للأعداد، ونقاطٌ للنسب المئوية.
     *  lowerIsBetter يقلب اللون لا السهم: التأخير الأقلّ تحسّن. */
    delta(key, options = {}) {
        const data = this.state.data;
        if (!data || !data.previous) {
            return null;
        }
        return this.compare(data.totals[key], data.previous[key], options);
    }

    compare(now, before, { points = false, lowerIsBetter = false } = {}) {
        if (now === null || now === undefined || before === null || before === undefined) {
            return null;
        }
        let change;
        let text;
        if (points) {
            change = now - before;
            text = `${Math.abs(change).toFixed(1)} ${_t("pts")}`;
        } else {
            if (!before) {
                return now ? { cls: lowerIsBetter ? "o_down_bad" : "o_up_good", arrow: "▲", text: _t("new") } : null;
            }
            change = ((now - before) / before) * 100;
            text = `${Math.abs(change).toFixed(0)}%`;
        }
        if (Math.abs(change) < 0.05) {
            return { cls: "o_flat", arrow: "•", text: _t("no change") };
        }
        const up = change > 0;
        const good = lowerIsBetter ? !up : up;
        return { cls: good ? "o_up_good" : "o_down_bad", arrow: up ? "▲" : "▼", text };
    }

    get tiles() {
        const t = this.state.data.totals;
        return [
            { key: "couriers", icon: "fa-users", label: _t("Active couriers"), value: this.fmt(t.couriers),
              note: _t("%(n)s platform accounts", { n: this.fmt(t.accounts) }), delta: this.delta("couriers") },
            { key: "orders", icon: "fa-cubes", label: _t("Delivered orders"), value: this.fmt(t.orders),
              note: t.running
                  ? _t("%(n)s active days · %(r)s shifts still running", { n: this.fmt(t.active_days), r: this.fmt(t.running) })
                  : _t("%(n)s active days", { n: this.fmt(t.active_days) }),
              delta: this.delta("orders") },
            { key: "orders_per_day", icon: "fa-tachometer", label: _t("Orders per day"), value: this.fmt(t.orders_per_day),
              note: t.daily_target ? _t("per courier · target %(n)s", { n: this.fmt(t.daily_target) }) : _t("per courier"),
              delta: this.delta("orders_per_day") },
            { key: "attainment", icon: "fa-bullseye", label: _t("Target attainment"), value: this.fmt(t.attainment, "%"),
              note: t.target_couriers
                  ? _t("%(hit)s of %(n)s hit the daily target · team gap %(gap)s", {
                        hit: t.target_hit, n: t.target_couriers, gap: this.signed(t.team_gap) })
                  : _t("Set a target for Orders per attended day"),
              delta: this.delta("attainment", { points: true }) },
            { key: "hours_rate", icon: "fa-clock-o", label: _t("Attended hours"), value: this.fmt(t.hours_rate, "%"),
              note: t.hours_rate === null ? _t("No attendance data yet") : _t("Attended days %(p)s", { p: this.fmt(t.presence_rate, "%") }),
              delta: this.delta("hours_rate", { points: true }) },
            { key: "late_count", icon: "fa-hourglass-half", label: _t("Late arrivals"), value: this.fmt(t.late_count),
              note: _t("%(n)s missed check-ins/outs", { n: this.fmt(t.missed_punches) }),
              delta: this.delta("late_count", { lowerIsBetter: true }) },
            { key: "avg_score", icon: "fa-trophy", label: _t("Average score"), value: this.fmt(t.avg_score),
              note: _t("100 = on target"), delta: this.delta("avg_score", { points: true }), link: true },
        ];
    }

    // ------------------------------------------------------------ الرسوم
    get ordersPoints() {
        return (this.state.data ? this.state.data.series : []).map((p) => ({
            label: p.date.slice(8),
            tip: p.date,
            value: p.orders,
        }));
    }

    get hoursPoints() {
        return (this.state.data ? this.state.data.series : []).map((p) => ({
            label: p.date.slice(8),
            tip: p.date,
            value: p.hours_rate,
        }));
    }

    get hoursMax() {
        const values = this.hoursPoints.map((p) => p.value || 0);
        return Math.max(100, Math.ceil(Math.max(0, ...values) / 10) * 10);
    }

    get ordersSummary() {
        const series = this.state.data ? this.state.data.series : [];
        const active = series.filter((p) => p.orders > 0);
        if (!active.length) {
            return null;
        }
        const best = active.reduce((a, b) => (b.orders > a.orders ? b : a));
        const avg = active.reduce((s, p) => s + p.orders, 0) / active.length;
        return { best: best.orders, bestDay: best.date, avg };
    }

    // جملٌ كاملة بحوافظ مسمّاة: العربية تُقدّم وتُؤخّر، والمقطّعة لا تُترجم.
    get ordersSummaryText() {
        const s = this.ordersSummary;
        return _t("Best day %(best)s (%(day)s) · Average active day %(avg)s", {
            best: this.fmt(s.best),
            day: s.bestDay,
            avg: this.fmt(s.avg),
        });
    }

    podiumMeta(row) {
        return _t("%(orders)s orders · %(per)s per day", {
            orders: this.fmt(row.orders),
            per: this.fmt(row.orders_per_day),
        });
    }

    platformOrders(p) {
        return _t("%(n)s orders", { n: this.fmt(p.orders) });
    }

    platformMeta(p) {
        if (p.hours_rate === null) {
            return _t("%(n)s accounts", { n: this.fmt(p.couriers) });
        }
        return _t("%(n)s accounts · Attended hours %(h)s", {
            n: this.fmt(p.couriers),
            h: this.fmt(p.hours_rate, "%"),
        });
    }

    storeMeta(s) {
        return _t("%(n)s accounts · %(per)s per day · On time %(o)s", {
            n: this.fmt(s.couriers),
            per: this.fmt(s.orders_per_day),
            o: this.fmt(s.ontime_rate, "%"),
        });
    }

    pickStore(s) {
        if (s.name) {
            this.state.store = s.name;
            this.load();
        }
    }

    get noStoreLabel() {
        return _t("No store");
    }

    get bandsSub() {
        return _t("%(n)s scored", { n: this.bandTotal });
    }

    get couriersSub() {
        return _t("%(n)s couriers · click a courier to open his profile", {
            n: this.state.data.couriers.length,
        });
    }

    // ------------------------------------------------------------ الحضور
    get attendanceTitle() {
        const day = this.state.data.attendance.date;
        const label = new Date(day + "T00:00:00").toLocaleDateString(undefined, {
            weekday: "long", day: "numeric", month: "long",
        });
        return _t("Attendance on %(day)s", { day: label });
    }

    attLabel(key) {
        return {
            scheduled: _t("scheduled"),
            present: _t("present"),
            late: _t("late"),
            absent: _t("absent"),
            missing_out: _t("without check-out"),
            waiting: _t("not checked in yet"),
            carried: _t("yesterday's shift"),
            upcoming: _t("shift not started"),
            no_out: _t("No check-out"),
        }[key];
    }

    get attendanceSub() {
        const carried = this.state.data.attendance.carried;
        if (carried) {
            return _t("Check-in and check-out times as the platform recorded them · including %(n)s night shifts from yesterday still running", { n: carried });
        }
        return _t("Check-in and check-out times as the platform recorded them");
    }

    /** قبل نهاية الوردية نصُّنا لا نصُّ المنصة: قد تكتب «غائب» لمن لم
     *  تبدأ ورديته بعد. */
    attStatusText(row) {
        if (row.status === "waiting" || row.status === "upcoming") {
            return this.attLabel(row.status);
        }
        return row.status_text || this.attLabel(row.status);
    }

    minutes(value) {
        return _t("%(n)s min", { n: Math.round(value) });
    }

    openDaily(row) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "courier.kpi.daily",
            res_id: row.id,
            views: [[false, "form"]],
        });
    }

    // ------------------------------------------------------------ التوصيل
    get deliverySub() {
        const q = this.state.data.delivery;
        if (!q.has_data) {
            return _t("From the platform's delivery dashboard");
        }
        return _t("%(n)s couriers · %(orders)s assigned orders · weakest on-time first · rates by calendar day, as the platform reports them", {
            n: this.fmt(q.totals.couriers),
            orders: this.fmt(q.totals.pushed),
        });
    }

    /** المقارنة بالفترة السابقة فقط إن كان فيها توصيلٌ يُقارن به. */
    get deliveryStats() {
        const q = this.state.data.delivery;
        const t = q.totals;
        const p = q.previous && q.previous.pushed ? q.previous : null;
        const vs = (key, options) => (p ? this.compare(t[key], p[key], options) : null);
        return [
            { key: "ontime", label: _t("On-time delivery"), value: this.fmt(t.ontime_rate, "%"),
              note: _t("%(late)s late of %(n)s · target %(target)s", {
                  late: this.fmt(t.late_orders), n: this.fmt(t.pushed), target: this.fmt(q.ontime_target, "%") }),
              delta: vs("ontime_rate", { points: true }) },
            { key: "fast30", label: _t("Delivered within 30 min"), value: this.fmt(t.fast30_rate, "%"),
              note: _t("Within 20 min %(p)s · of %(n)s delivered", {
                  p: this.fmt(t.fast20_rate, "%"), n: this.fmt(t.delivered) }),
              delta: vs("fast30_rate", { points: true }) },
            { key: "avg", label: _t("Average delivery time"),
              value: t.avg_delivery_minutes === null ? "—" : this.decimalMinutes(t.avg_delivery_minutes),
              note: t.avg_pickup_minutes === null && t.avg_transit_minutes === null
                  ? _t("per delivered order")
                  : _t("Pickup %(p)s · In transit %(t)s", {
                        p: this.optMinutes(t.avg_pickup_minutes), t: this.optMinutes(t.avg_transit_minutes) }),
              delta: vs("avg_delivery_minutes", { lowerIsBetter: true }) },
            { key: "major", label: _t("Major delays"), value: this.fmt(t.major_delay_orders),
              note: _t("%(p)s of assigned orders", { p: this.fmt(t.major_delay_rate, "%") }),
              delta: vs("major_delay_orders", { lowerIsBetter: true }) },
            { key: "negative", label: _t("Negative feedback"), value: this.fmt(t.negative_feedback_orders),
              note: _t("%(n)s positive · %(c)s complaints", {
                  n: this.fmt(t.positive_feedback_orders), c: this.fmt(t.complaint_orders) }),
              delta: vs("negative_feedback_orders", { lowerIsBetter: true }) },
            { key: "premarked", label: _t("Pre-marked as delivered"), value: this.fmt(t.premarked_orders),
              note: _t("marked delivered before arriving"),
              delta: vs("premarked_orders", { lowerIsBetter: true }) },
        ];
    }

    decimalMinutes(value) {
        return _t("%(n)s min", { n: this.fmt(value) });
    }

    optMinutes(value) {
        return value === null || value === undefined ? "—" : this.decimalMinutes(value);
    }

    /** +3 / −5 بإشارةٍ صريحة: الفجوة عن التارقت تُقرأ من إشارتها. */
    signed(value) {
        if (value === null || value === undefined) {
            return "—";
        }
        return (value > 0 ? "+" : value < 0 ? "−" : "") + this.fmt(Math.abs(value));
    }

    trendState(row) {
        if (row.trend === null || row.trend === undefined) {
            return null;
        }
        if (Math.abs(row.trend) < 0.05) {
            return { cls: "o_flat", arrow: "•", text: "0" };
        }
        return row.trend > 0
            ? { cls: "o_up_good", arrow: "▲", text: this.fmt(row.trend) }
            : { cls: "o_down_bad", arrow: "▼", text: this.fmt(Math.abs(row.trend)) };
    }

    rankChangeText(row) {
        if (!row.rank_change) {
            return "";
        }
        return row.rank_change > 0
            ? _t("▲ %(n)s places", { n: row.rank_change })
            : _t("▼ %(n)s places", { n: -row.rank_change });
    }

    trendTitle(row) {
        return _t("Orders per day: %(now)s now, %(before)s in the previous period", {
            now: this.fmt(row.orders_per_day),
            before: this.fmt(row.prev_orders_per_day),
        });
    }

    /** الحالة بالرمز والنص لا باللون وحده. */
    ontimeState(rate) {
        if (rate === null || rate === undefined) {
            return { cls: "", icon: "" };
        }
        const target = this.state.data.delivery.ontime_target;
        if (rate >= target) {
            return { cls: "o_good", icon: "✓" };
        }
        if (rate >= target - 5) {
            return { cls: "o_warn", icon: "!" };
        }
        return { cls: "o_bad", icon: "✕" };
    }

    openAccountDays(row) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: row.name,
            res_model: "courier.kpi.daily",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            domain: [
                ["account_id", "=", row.account_id],
                ["date", ">=", this.state.data.date_from],
                ["date", "<=", this.state.data.date_to],
            ],
        });
    }

    // ------------------------------------------------------------ المناديب
    get podium() {
        return (this.state.data ? this.state.data.couriers : []).filter((c) => c.rank !== null).slice(0, 5);
    }

    /** الأزرار السريعة فوق الجدول: سؤال المشرف المعتاد بنقرةٍ واحدة. */
    get pills() {
        const all = this.state.data ? this.state.data.couriers : [];
        return [
            ["all", _t("All couriers")],
            ["below", _t("Below the daily target")],
            ["major", _t("Has major delays")],
            ["sla", _t("100% within 30 min")],
            ["rising", _t("Improving")],
        ].map(([key, label]) => ({ key, label, count: all.filter(PILLS[key]).length }));
    }

    setPill(key) {
        this.state.pill = key;
    }

    get couriers() {
        const all = this.state.data ? this.state.data.couriers : [];
        const term = this.state.search.trim().toLowerCase();
        const pill = PILLS[this.state.pill] || PILLS.all;
        const rows = all.filter(
            (c) => pill(c) && (!term || c.name.toLowerCase().includes(term) || (c.store || "").toLowerCase().includes(term))
        );
        const key = SORTERS[this.state.sortKey];
        const dir = this.state.sortAsc ? 1 : -1;
        return rows.sort((a, b) => (key(a) > key(b) ? dir : key(a) < key(b) ? -dir : 0));
    }

    sortBy(key) {
        if (this.state.sortKey === key) {
            this.state.sortAsc = !this.state.sortAsc;
        } else {
            this.state.sortKey = key;
            // الترتيب والاسم تصاعدياً بطبعهما، والأرقام الأعلى أولاً.
            this.state.sortAsc = key === "rank" || key === "name" || key === "late_count";
        }
    }

    sortIcon(key) {
        if (this.state.sortKey !== key) {
            return "fa-sort o_kpi_sort_idle";
        }
        return this.state.sortAsc ? "fa-sort-asc" : "fa-sort-desc";
    }

    initials(name) {
        const parts = (name || "?").trim().split(/\s+/);
        return ((parts[0] || "")[0] || "?") + ((parts[1] || "")[0] || "");
    }

    scoreWidth(score) {
        return Math.max(0, Math.min(100, score || 0));
    }

    get bandTotal() {
        const bands = this.state.data ? this.state.data.bands : [];
        return bands.reduce((sum, b) => sum + b.count, 0);
    }

    bandShare(band) {
        return this.bandTotal ? (band.count / this.bandTotal) * 100 : 0;
    }

    // ------------------------------------------------------------ التنبيهات
    /** جملةٌ كاملة بحوافظ مسمّاة: الجملة المقطّعة لا تُترجم. */
    get linkMessage() {
        const totals = this.state.data.totals;
        const count = totals.review_count + totals.unlinked_count;
        if (totals.unlinked_orders) {
            return _t(
                "%(count)s courier accounts are not linked to an employee. Their %(orders)s orders in this period count for nobody yet.",
                { count, orders: this.fmt(totals.unlinked_orders) }
            );
        }
        return _t("%(count)s courier accounts are not linked to an employee.", { count });
    }

    /** الوكيل المتوقف أهمُّ من أي رقم: أرقامٌ لا تتحدّث تبدو صحيحةً وهي قديمة. */
    agentAlertText(alert) {
        if (alert.kind === "login") {
            return _t("The %(platform)s agent needs you to sign in to the portal again.", {
                platform: alert.platform,
            });
        }
        if (alert.kind === "error") {
            return _t("The %(platform)s agent reported an error: %(message)s", {
                platform: alert.platform,
                message: alert.message,
            });
        }
        if (alert.seen_at) {
            return _t("No news from the %(platform)s agent since %(since)s (UTC). The numbers may be out of date.", {
                platform: alert.platform,
                since: alert.seen_at.slice(0, 16),
            });
        }
        return _t("The %(platform)s agent has not reported yet.", { platform: alert.platform });
    }

    // ------------------------------------------------------------ ملف المندوب
    /** النقرة على مندوب تفتح ملفه في المدى نفسه: مركزه، ومؤشراته بأهدافها،
     *  وأيامه، وإنجازاته - ومنه إلى سطوره اليومية إن أراد المصدر. */
    async openEmployee(row) {
        this.state.profileLoading = true;
        try {
            await this.loadProfile(row.employee_id);
            this.root.el && this.root.el.scrollTo(0, 0);
        } finally {
            this.state.profileLoading = false;
        }
    }

    async loadProfile(employeeId) {
        try {
            this.state.profile = await this.orm.call("courier.kpi.dashboard", "get_courier", [
                employeeId,
                this.state.dateFrom,
                this.state.dateTo,
                this.platformArg,
                this.state.store || false,
            ]);
        } catch (error) {
            this.state.profile = null;
            this.notification.add((error && error.data && error.data.message) || _t("The courier profile could not be loaded."), {
                type: "warning",
            });
        }
    }

    closeProfile() {
        this.state.profile = null;
    }

    get profileTiles() {
        const p = this.state.profile;
        const q = p.delivery;
        const tiles = [
            { key: "attainment", label: _t("Target attainment"), value: this.fmt(p.attainment, "%"),
              note: p.target
                  ? _t("%(orders)s of %(expected)s · gap %(gap)s", {
                        orders: this.fmt(p.orders), expected: this.fmt(p.target * p.days), gap: this.signed(p.target_gap) })
                  : _t("No daily target set") },
            { key: "days_hit", label: _t("Days on target"), value: p.target ? `${p.days_hit} / ${p.active_days}` : "—",
              note: p.target ? _t("days with %(n)s orders or more", { n: this.fmt(p.target) }) : "" },
            { key: "per_day", label: _t("Orders per day"), value: this.fmt(p.orders_per_day),
              note: p.best_day ? _t("Best day %(n)s (%(day)s)", { n: this.fmt(p.best_day), day: p.best_day_date }) : "" },
            { key: "per_hour", label: _t("Orders per hour"), value: this.fmt(p.orders_per_hour), note: _t("per effective hour") },
            { key: "ontime", label: _t("On-time delivery"), value: this.fmt(q.ontime_rate, "%"),
              note: _t("Within 30 min %(a)s · 20 min %(b)s", { a: this.fmt(q.fast30_rate, "%"), b: this.fmt(q.fast20_rate, "%") }) },
            { key: "completion", label: _t("Completion rate"), value: this.fmt(q.completion_rate, "%"),
              note: _t("%(d)s delivered of %(n)s assigned", { d: this.fmt(q.delivered), n: this.fmt(q.pushed) }) },
            { key: "late", label: _t("Late / major delay"), value: `${this.fmt(q.late_orders)} / ${this.fmt(q.major_delay_orders)}`,
              note: _t("Pre-marked %(a)s · Negative feedback %(b)s", {
                  a: this.fmt(q.premarked_orders), b: this.fmt(q.negative_feedback_orders) }) },
            { key: "duration", label: _t("Average delivery time"), value: this.optMinutes(q.avg_delivery_minutes),
              note: _t("Pickup %(p)s · In transit %(t)s", {
                  p: this.optMinutes(q.avg_pickup_minutes), t: this.optMinutes(q.avg_transit_minutes) }) },
        ];
        return tiles;
    }

    get profileAttendance() {
        const a = this.state.profile.attendance;
        return [
            { key: "presence", label: _t("Attended days"), value: `${this.fmt(a.present_days)} / ${this.fmt(a.required_days)}`,
              note: _t("%(p)s of scheduled days", { p: this.fmt(a.presence_rate, "%") }) },
            { key: "absent", label: _t("Unexcused absences"), value: this.fmt(a.absent_days),
              note: _t("%(n)s missed check-ins/outs", { n: this.fmt(a.missed_punches) }) },
            { key: "late", label: _t("Late arrivals"), value: this.fmt(a.late_days),
              note: _t("%(t)s min in total · %(a)s min on average", {
                  t: this.fmt(a.late_minutes), a: this.fmt(a.avg_late_minutes) }) },
            { key: "worked", label: _t("Attended hours per day"), value: this.fmt(a.avg_worked_hours),
              note: _t("%(n)s hours in total", { n: this.fmt(a.worked_hours) }) },
            { key: "effective", label: _t("Effective hours per day"), value: this.fmt(a.avg_effective_hours),
              note: _t("%(n)s hours in total", { n: this.fmt(a.effective_hours) }) },
        ];
    }

    badgeText(badge) {
        const p = this.state.profile;
        const target = this.fmt(p.target);
        return {
            target: [_t("On target"), _t("Average of %(n)s orders a day or more", { n: target })],
            streak: [_t("Consistent"), _t("On target on 80% of active days (5 days at least)")],
            top: [_t("Top 3"), _t("Among the three best scores of the period")],
            ontime: [_t("Always on time"), _t("98% of orders on time or better")],
            fast: [_t("Fast delivery"), _t("95% of orders delivered within 30 minutes")],
            clean: [_t("Clean record"), _t("No major delay, no negative feedback, no pre-marked order")],
            punctual: [_t("Punctual"), _t("No late arrival over 5 attended days or more")],
            attendance: [_t("Full attendance"), _t("Every scheduled day attended, no absence")],
        }[badge.key];
    }

    badgeIcon(badge) {
        return {
            target: "fa-bullseye",
            streak: "fa-calendar-check-o",
            top: "fa-trophy",
            ontime: "fa-clock-o",
            fast: "fa-bolt",
            clean: "fa-shield",
            punctual: "fa-hourglass-start",
            attendance: "fa-id-badge",
        }[badge.key];
    }

    get profileBadgesText() {
        const p = this.state.profile;
        return _t("%(n)s of %(t)s unlocked", { n: p.badges_unlocked, t: p.badges.length });
    }

    get profileRankText() {
        const p = this.state.profile;
        return p.rank ? _t("Rank %(r)s of %(n)s", { r: p.rank, n: p.ranked }) : _t("Not ranked");
    }

    get profilePoints() {
        const history = this.state.profile ? this.state.profile.history.slice().reverse() : [];
        return history.map((d) => ({ label: d.date.slice(8), tip: d.date, value: d.orders }));
    }

    attendanceLabel(state) {
        return {
            present: _t("present"),
            late: _t("late"),
            absent: _t("absent"),
            upcoming: _t("shift not ended"),
        }[state] || "—";
    }

    lineValue(line) {
        if (line.value === null) {
            return "—";
        }
        return this.fmt(line.value, line.metric.endsWith("_rate") && !LOWER_RATES.has(line.metric) ? "%" : "");
    }

    openProfileDays() {
        this.openEmployeeDays(this.state.profile);
    }

    // ------------------------------------------------------------ النسخ والتصدير
    /** ملخصٌ نصيٌّ للفترة يُلصق في واتساب أو بريد. */
    get summaryText() {
        const d = this.state.data;
        const t = d.totals;
        const q = d.delivery.totals;
        const lines = [
            _t("Courier KPI · %(range)s", { range: this.rangeLabel }),
            _t("Active couriers: %(n)s", { n: this.fmt(t.couriers) }),
            _t("Delivered orders: %(n)s · %(p)s per courier a day", { n: this.fmt(t.orders), p: this.fmt(t.orders_per_day) }),
        ];
        if (t.target_couriers) {
            lines.push(
                _t("Daily target %(target)s: %(hit)s of %(n)s couriers hit it · attainment %(a)s · team gap %(gap)s", {
                    target: this.fmt(t.daily_target), hit: t.target_hit, n: t.target_couriers,
                    a: this.fmt(t.attainment, "%"), gap: this.signed(t.team_gap) })
            );
        }
        if (d.delivery.has_data) {
            lines.push(
                _t("On time %(o)s · Within 30 min %(f)s · Major delays %(m)s · Negative feedback %(n)s", {
                    o: this.fmt(q.ontime_rate, "%"), f: this.fmt(q.fast30_rate, "%"),
                    m: this.fmt(q.major_delay_orders), n: this.fmt(q.negative_feedback_orders) })
            );
        }
        if (t.hours_rate !== null) {
            lines.push(_t("Attended hours %(h)s · Late arrivals %(l)s", { h: this.fmt(t.hours_rate, "%"), l: this.fmt(t.late_count) }));
        }
        const top = this.podium.slice(0, 3);
        if (top.length) {
            lines.push(_t("Top performers:"));
            top.forEach((c) => lines.push(`${c.rank}. ${c.name} · ${this.fmt(c.score)} · ${this.podiumMeta(c)}`));
        }
        return lines.join("\n");
    }

    async copySummary() {
        try {
            await navigator.clipboard.writeText(this.summaryText);
            this.notification.add(_t("Summary copied. Paste it in WhatsApp or an email."), { type: "success" });
        } catch {
            this.notification.add(_t("The browser did not allow copying."), { type: "warning" });
        }
    }

    /** الجدول كما يُرى - بمرشّحه وبحثه وترتيبه - ملفَّ CSV يفتحه Excel بالعربية. */
    exportCsv() {
        const header = [
            _t("Rank"), _t("Courier"), _t("Store"), _t("Platforms"), _t("Orders"), _t("Days"), _t("Per day"),
            _t("Daily target"), _t("Gap vs target"), _t("Days on target"), _t("Trend"), _t("On time %"),
            _t("Within 30 min %"), _t("Major delays"), _t("Attended hours %"), _t("Late arrivals"), _t("Score"), _t("Band"),
        ];
        const rows = this.couriers.map((c) => [
            c.rank, c.name, c.store, c.platforms, c.orders, c.days, c.orders_per_day, c.target, c.target_gap,
            c.days_hit, c.trend, c.ontime_rate, c.fast30_rate, c.major_delay_orders, c.hours_rate, c.late_count,
            c.score, c.band,
        ]);
        const csv = [header, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n");
        const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `courier-kpi-${this.state.data.date_from}-${this.state.data.date_to}.csv`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
    }

    // ------------------------------------------------------------ التنقّل
    /** سطور المندوب اليومية في المدى نفسه - من الرقم إلى مصدره. */
    openEmployeeDays(row) {
        const domain = [
            ["employee_id", "=", row.employee_id],
            ["date", ">=", this.state.data.date_from],
            ["date", "<=", this.state.data.date_to],
        ];
        if (this.state.platformId) {
            domain.push(["platform_id", "=", parseInt(this.state.platformId, 10)]);
        }
        if (this.state.store) {
            domain.push(["account_id.store", "=", this.state.store]);
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name: row.name,
            res_model: "courier.kpi.daily",
            views: [
                [false, "list"],
                [false, "graph"],
                [false, "form"],
            ],
            domain,
        });
    }

    onTile(tile) {
        if (tile.link) {
            this.openScorecards();
        }
    }

    openToLink() {
        this.action.doAction("courier_kpi.action_courier_kpi_account_to_link");
    }

    openScorecards() {
        this.action.doAction("courier_kpi.action_courier_kpi_scorecard");
    }

}

registry.category("actions").add("courier_kpi.dashboard", CourierKpiDashboard);
