/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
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
    ontime_rate: (c) => c.ontime_rate ?? -1,
    hours_rate: (c) => c.hours_rate ?? -1,
    late_count: (c) => c.late_count,
    score: (c) => c.score ?? -1,
};

export class CourierKpiDashboard extends Component {
    static template = "courier_kpi.Dashboard";
    static components = { KpiChart };
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        const [dateFrom, dateTo] = presetRange("this_month");
        this.state = useState({
            preset: "this_month",
            dateFrom,
            dateTo,
            platformId: "",
            data: null,
            loading: false,
            error: "",
            search: "",
            sortKey: "rank",
            sortAsc: true,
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
                this.state.platformId ? parseInt(this.state.platformId, 10) : false,
            ]);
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
        this.load();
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
              note: _t("%(n)s active days", { n: this.fmt(t.active_days) }), delta: this.delta("orders") },
            { key: "orders_per_day", icon: "fa-tachometer", label: _t("Orders per day"), value: this.fmt(t.orders_per_day),
              note: _t("per courier"), delta: this.delta("orders_per_day") },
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

    get bandsSub() {
        return _t("%(n)s scored", { n: this.bandTotal });
    }

    get couriersSub() {
        return _t("%(n)s couriers · click a courier to open his days", {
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
            no_out: _t("No check-out"),
        }[key];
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
        return _t("%(n)s couriers · %(orders)s assigned orders · weakest on-time first", {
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
              note: _t("of %(n)s delivered", { n: this.fmt(t.delivered) }),
              delta: vs("fast30_rate", { points: true }) },
            { key: "avg", label: _t("Average delivery time"),
              value: t.avg_delivery_minutes === null ? "—" : this.decimalMinutes(t.avg_delivery_minutes),
              note: _t("per delivered order"),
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

    get couriers() {
        const all = this.state.data ? this.state.data.couriers : [];
        const term = this.state.search.trim().toLowerCase();
        const rows = term ? all.filter((c) => c.name.toLowerCase().includes(term)) : all.slice();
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

    // ------------------------------------------------------------ التنقّل
    /** النقرة على مندوب تفتح أيامه في المدى نفسه - من الرقم إلى مصدره. */
    openEmployee(row) {
        const domain = [
            ["employee_id", "=", row.employee_id],
            ["date", ">=", this.state.data.date_from],
            ["date", "<=", this.state.data.date_to],
        ];
        if (this.state.platformId) {
            domain.push(["platform_id", "=", parseInt(this.state.platformId, 10)]);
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
