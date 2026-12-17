/** @odoo-module **/
/**
 * رسمٌ بسلسلةٍ واحدة (أعمدة أو خط) بـSVG خالص - بلا مكتبة.
 *
 * سلسلةٌ واحدة لكل رسم عمداً: الطلبات والنسبة المئوية مقياسان مختلفان،
 * ومحوران في رسمٍ واحد يُقرأ خطأً. فلكلٍّ رسمه.
 *
 * القيمة null فجوةٌ لا صفر: يومٌ بلا ساعاتٍ مطلوبة لا نسبة له، ورسمه صفراً
 * يوهم بغيابٍ تام.
 */
import { Component, useState } from "@odoo/owl";

const W = 720;
const H = 220;
const PAD = { top: 12, right: 12, bottom: 26, left: 44 };

function niceMax(value) {
    if (!value || value <= 0) {
        return 1;
    }
    const exp = Math.pow(10, Math.floor(Math.log10(value)));
    for (const step of [1, 2, 2.5, 5, 10]) {
        if (step * exp >= value) {
            return step * exp;
        }
    }
    return 10 * exp;
}

export class KpiChart extends Component {
    static template = "courier_kpi.KpiChart";
    static props = {
        points: Array, // [{ label, tip, value }]
        kind: { type: String, optional: true },
        unit: { type: String, optional: true },
        fixedMax: { type: Number, optional: true },
        // عرض لوحة الرسم بنقاطه: بطاقةٌ ضيقة تأخذ عرضاً أصغر فيبقى النص
        // مقروءاً بعد التصغير بدل أن يتقلّص معها.
        width: { type: Number, optional: true },
    };

    setup() {
        this.state = useState({ hover: -1 });
        this.W = this.props.width || W;
        this.H = H;
        this.PAD = PAD;
    }

    get plotW() {
        return this.W - PAD.left - PAD.right;
    }

    get plotH() {
        return H - PAD.top - PAD.bottom;
    }

    get max() {
        const values = this.props.points.map((p) => p.value || 0);
        return this.props.fixedMax || niceMax(Math.max(0, ...values));
    }

    get slot() {
        return this.plotW / Math.max(1, this.props.points.length);
    }

    x(i) {
        return PAD.left + this.slot * i + this.slot / 2;
    }

    y(value) {
        return PAD.top + this.plotH - (value / this.max) * this.plotH;
    }

    get ticks() {
        return [0, 0.25, 0.5, 0.75, 1].map((f) => ({
            y: this.y(this.max * f),
            label: this.format(this.max * f),
        }));
    }

    get labelEvery() {
        return Math.max(1, Math.ceil(this.props.points.length / (this.W < 600 ? 7 : 12)));
    }

    format(value) {
        if (value === null || value === undefined) {
            return "—";
        }
        const rounded = Math.abs(value) >= 100 ? Math.round(value) : Math.round(value * 10) / 10;
        return rounded.toLocaleString("en-US") + (this.props.unit || "");
    }

    /** أعمدةٌ رفيعة بفجوة 2px وطرفٍ علويّ مدوّر 4px مثبّتٍ على خط الصفر. */
    barPath(i, value) {
        if (!value) {
            return "";
        }
        const width = Math.max(2, Math.min(28, this.slot - 2));
        const left = this.x(i) - width / 2;
        const top = this.y(value);
        const base = this.y(0);
        const r = Math.min(4, width / 2, base - top);
        return [
            `M${left},${base}`,
            `V${top + r}`,
            `Q${left},${top} ${left + r},${top}`,
            `H${left + width - r}`,
            `Q${left + width},${top} ${left + width},${top + r}`,
            `V${base}`,
            "Z",
        ].join(" ");
    }

    /** الخط يُقطع عند كل null فيصير مقاطع. */
    get lineSegments() {
        const segments = [];
        let current = [];
        this.props.points.forEach((p, i) => {
            if (p.value === null || p.value === undefined) {
                if (current.length) {
                    segments.push(current.join(" "));
                }
                current = [];
            } else {
                current.push(`${this.x(i)},${this.y(p.value)}`);
            }
        });
        if (current.length) {
            segments.push(current.join(" "));
        }
        return segments;
    }

    get hovered() {
        const i = this.state.hover;
        if (i < 0 || i >= this.props.points.length) {
            return null;
        }
        const p = this.props.points[i];
        const value = p.value === null || p.value === undefined ? null : p.value;
        return {
            tip: p.tip || p.label,
            value: this.format(value),
            left: (this.x(i) / this.W) * 100,
            top: value === null ? PAD.top : this.y(value),
            cx: this.x(i),
            cy: value === null ? null : this.y(value),
            flip: this.x(i) > this.W * 0.7,
        };
    }

    onEnter(i) {
        this.state.hover = i;
    }

    onLeave() {
        this.state.hover = -1;
    }
}
