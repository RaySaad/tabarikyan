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
    switch (preset) {
        case "last_month":
            return [iso(new Date(y, m - 1, 1)), iso(new Date(y, m, 0))];
        case "last_7":
            return [iso(new Date(y, m, today.getDate() - 6)), iso(today)];
        case "last_30":
            return [iso(new Date(y, m, today.getDate() - 29)), iso(today)];
        default:
            return [iso(new Date(y, m, 1)), iso(today)];
    }
}

export class CourierKpiDashboard extends Component {
    static template = "courier_kpi.Dashboard";
    static components = { KpiChart };
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        const [dateFrom, dateTo] = presetRange("this_month");
        this.state = useState({
            preset: "this_month",
            dateFrom,
            dateTo,
            platformId: "",
            data: null,
            loading: false,
            error: "",
        });
        this.presets = [
            ["this_month", _t("This month")],
            ["last_month", _t("Last month")],
            ["last_7", _t("Last 7 days")],
            ["last_30", _t("Last 30 days")],
            ["custom", _t("Custom range")],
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

    onPreset(ev) {
        this.state.preset = ev.target.value;
        if (this.state.preset !== "custom") {
            [this.state.dateFrom, this.state.dateTo] = presetRange(this.state.preset);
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

    fmt(value, unit = "") {
        if (value === null || value === undefined) {
            return "—";
        }
        return Number(value).toLocaleString("en-US", { maximumFractionDigits: 1 }) + unit;
    }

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

    /** جملةٌ كاملة بحوافظ مسمّاة: الجملة المقطّعة لا تُترجم، فالعربية
     * تُقدّم وتُؤخّر. */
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

    get bandTotal() {
        const bands = this.state.data ? this.state.data.bands : [];
        return bands.reduce((sum, b) => sum + b.count, 0);
    }

    bandShare(band) {
        return this.bandTotal ? (band.count / this.bandTotal) * 100 : 0;
    }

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

    openToLink() {
        this.action.doAction("courier_kpi.action_courier_kpi_account_to_link");
    }

    openScorecards() {
        this.action.doAction("courier_kpi.action_courier_kpi_scorecard");
    }
}

registry.category("actions").add("courier_kpi.dashboard", CourierKpiDashboard);
