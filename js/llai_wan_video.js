import { app } from "../../scripts/app.js";

const widgetState = new WeakMap();
function visible(widget, show) {
    if (!widgetState.has(widget)) widgetState.set(widget, { type: widget.type, computeSize: widget.computeSize });
    const original = widgetState.get(widget);
    widget.hidden = !show;
    widget.type = show ? original.type : "hidden";
    widget.computeSize = show ? original.computeSize : () => [0, -4];
    if (widget.inputEl) widget.inputEl.style.display = show ? "" : "none";
}

function movePromptBelowImages(node) {
    if (!Array.isArray(node.widgets)) return;
    const prompt = node.widgets.find(w => w.name === "prompt");
    if (!prompt) return;
    const rest = node.widgets.filter(w => w !== prompt);
    // ComfyUI renders input sockets first, then widgets. Keeping prompt first
    // in the widget array places it immediately below the image sockets.
    node.widgets = [prompt, ...rest];
    // 使用原生弹性布局：只设置最小值，不添加固定 computeSize 或 CSS 高度。
    prompt.options = { ...prompt.options, getMinHeight: () => 120 };
    if (prompt.inputEl) {
        prompt.inputEl.style.removeProperty("min-height");
        prompt.inputEl.placeholder = "prompt";
    }
    const computed = node.computeSize?.();
    if (computed) node.setSize?.([
        Math.max(node.size?.[0] || 0, computed[0]),
        Math.max(node.size?.[1] || 0, computed[1]),
    ]);
    node.setDirtyCanvas?.(true, true);
}

function hidePollInterval(node) {
    const poll = node.widgets?.find(w => w.name === "poll_interval");
    if (!poll) return;
    poll.hidden = true;
    poll.type = "hidden";
    poll.computeSize = () => [0, -4];
    if (poll.inputEl) poll.inputEl.style.display = "none";
}

export function applyWanProfile(node, profiles) {
    const widget = name => node.widgets?.find(w => w.name === name);
    const profile = profiles[widget("model")?.value];
    if (!profile) return;
    for (const [name, key] of [["size", "sizes"], ["ratio", "ratios"], ["duration", "durations"], ["image_mode", "image_modes"]]) {
        const w = widget(name);
        if (!w) continue;
        w.options = { ...w.options, values: [...profile[key]] };
        if (!profile[key].includes(w.value)) w.value = name === "duration" && profile[key].includes("5") ? "5" : profile[key][0];
    }
    for (const name of ["audio", "prompt_extend", "negative_prompt"]) {
        const w = widget(name);
        if (w) visible(w, profile.advanced);
    }
    const mode = widget("image_mode");
    if (mode) visible(mode, profile.image_modes.length > 1);
    const limit = mode?.value === "firstlast" ? Math.min(2, profile.max_images) : profile.max_images;
    // 使用标准端口增删接口，画布不会为单图模型保留多余图像行。
    for (let index = (node.inputs?.length || 0) - 1; index >= 0; index--) {
        const match = /^image([1-9])$/.exec(node.inputs[index].name);
        if (match && Number(match[1]) > limit) node.removeInput(index);
    }
    for (let number = 1; number <= limit; number++) {
        if (!node.inputs?.some(input => input.name === `image${number}`)) {
            node.addInput(`image${number}`, "IMAGE");
        }
    }
    for (const input of node.inputs || []) {
        const match = /^image([1-9])$/.exec(input.name);
        if (!match) continue;
        const number = Number(match[1]);
        const unavailable = number > limit;
        input.disabled = unavailable;
        input.color_on = input.disabled ? "#666666" : "#64b5f6";
        input.color_off = input.disabled ? "#555555" : "#64b5f6";
        input.label = input.disabled ? input.name
            : mode?.value === "firstlast" ? `${input.name}（${number === 1 ? "首帧" : "尾帧"}）`
            : profile.max_images === 1 ? `${input.name}（首帧，必填）` : input.name;
    }
    const key = widget("apikey");
    if (key?.inputEl) key.inputEl.type = "password";
    node.setDirtyCanvas?.(true, true);
}

app.registerExtension({
    name: "LLAI.WanVideo",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LLWanVideo") return;
        const profiles = nodeData.input.required.model[1].llai_wan_profiles;
        const configure = nodeType.prototype.configure;
        nodeType.prototype.configure = function (info) {
            movePromptBelowImages(this);
            if (Array.isArray(info.widgets_values)) {
                const values = info.widgets_values;
                const original = this._llaiWanOriginalOrder;
                // 旧版未记录顺序：第二项为合法模型时是 prompt-first，否则使用后端原顺序。
                const isModel = value => Object.hasOwn(profiles, value) || value === "wan3.0-video";
                let order = info.llai_wan_widget_order;
                if (!Array.isArray(order)) {
                    order = isModel(values[1]) ? ["prompt", ...original.filter(name => name !== "prompt")] : original;
                    // api_base 是后续添加的字段，早期工作流没有这一项。
                    if (values.length === order.length - 1) order = order.filter(name => name !== "api_base");
                }
                const named = new Map(order.map((name, index) => [name, values[index]]));
                info = { ...info, widgets_values: this.widgets.map(widget =>
                    named.has(widget.name) && named.get(widget.name) !== undefined ? named.get(widget.name) : widget.value) };
            }
            return configure?.apply(this, [info, ...Array.from(arguments).slice(1)]);
        };
        const serialize = nodeType.prototype.onSerialize;
        nodeType.prototype.onSerialize = function (info) {
            const result = serialize?.apply(this, arguments);
            info.llai_wan_widget_order = this.widgets.map(widget => widget.name);
            return result;
        };
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            this._llaiWanOriginalOrder = this.widgets.map(widget => widget.name);
            movePromptBelowImages(this);
            hidePollInterval(this);
            for (const name of ["model", "image_mode"]) {
                const widget = this.widgets?.find(w => w.name === name);
                if (!widget) continue;
                const callback = widget.callback;
                widget.callback = (...args) => {
                    const result = callback?.apply(widget, args);
                    applyWanProfile(this, profiles);
                    return result;
                };
            }
            applyWanProfile(this, profiles);
            return result;
        };
        const configured = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = configured?.apply(this, arguments);
            applyWanProfile(this, profiles);
            hidePollInterval(this);
            return result;
        };
        const connect = nodeType.prototype.onConnectInput;
        nodeType.prototype.onConnectInput = function (slot) {
            if (this.inputs?.[slot]?.disabled) return false;
            return connect?.apply(this, arguments) ?? true;
        };
        const changed = nodeType.prototype.onConnectionsChange;
        nodeType.prototype.onConnectionsChange = function () {
            const result = changed?.apply(this, arguments);
            queueMicrotask(() => applyWanProfile(this, profiles));
            return result;
        };
    },
});
