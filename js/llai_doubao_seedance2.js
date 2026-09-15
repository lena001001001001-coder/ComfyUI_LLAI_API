import { app } from "../../scripts/app.js";

// 工作流仍按原顺序保存，显示时仅将原有 prompt 控件移至第一位。
const savedOrder = ["model", "apikey", "prompt", "size", "duration", "poll_interval", "max_wait_time", "api_base"];

function increasePromptHeight(node) {
    const prompt = node.widgets?.find(widget => widget.name === "prompt");
    if (!prompt || prompt._llaiHeightIncreased) return;
    prompt._llaiHeightIncreased = true;
    if (prompt.computeSize) {
        const computeSize = prompt.computeSize;
        prompt.computeSize = function (...args) {
            const [width, height] = computeSize.apply(this, args);
            return [width, height + 50];
        };
    } else if (prompt.computeLayoutSize) {
        const computeLayoutSize = prompt.computeLayoutSize;
        prompt.computeLayoutSize = function (...args) {
            const layout = computeLayoutSize.apply(this, args);
            if (this.type === "hidden") return layout;
            return {
                ...layout,
                minHeight: layout.minHeight + 50,
                maxHeight: Number.isFinite(layout.maxHeight) ? layout.maxHeight + 50 : layout.maxHeight,
            };
        };
    }
    // 为文本框增加空间，不挤压下方参数；仅初始化一次，避免切模型时累加。
    if (node.size && node.setSize) {
        node.setSize([node.size[0], node.size[1] + 50]);
    }
}

function arrangeWidgets(node, forStorage = false) {
    if (!node.widgets) return;
    const order = forStorage ? savedOrder : ["prompt", ...savedOrder.filter(name => name !== "prompt")];
    const rank = name => order.includes(name) ? order.indexOf(name) : order.length;
    node.widgets.sort((a, b) => rank(a.name) - rank(b.name));
}

function hidePollInterval(node) {
    const widget = node.widgets?.find(widget => widget.name === "poll_interval");
    if (!widget) return;
    // 保留控件、数值和序列化位置，避免旧工作流的 max_wait_time 错位。
    widget.hidden = true;
    widget.type = "hidden";
    widget.options = { ...widget.options, hidden: true };
    widget.computeSize = () => [0, -4];
}

export function applySeedanceProfile(node, profiles) {
    hidePollInterval(node);
    // 固定站点不参与通用地址列表；修复旧工作流被去掉末尾斜杠的值。
    const apiBase = node.widgets?.find(widget => widget.name === "api_base");
    if (apiBase) {
        apiBase.options = { ...apiBase.options, values: ["https://cn.llai.xin/"] };
        apiBase.value = "https://cn.llai.xin/";
    }
    const profile = profiles[node.widgets?.find(w => w.name === "model")?.value];
    if (!profile) return;
    for (const [name, key] of [["size", "sizes"], ["duration", "durations"]]) {
        const widget = node.widgets?.find(w => w.name === name);
        if (!widget) continue;
        widget.options = { ...widget.options, values: [...profile[key]] };
        if (!profile[key].includes(widget.value)) widget.value = profile[key][0];
    }
    node.setDirtyCanvas?.(true, true);
}

app.registerExtension({
    name: "LLAI.DoubaoSeedance2",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LLDoubaoSeedance2") return;
        const profiles = nodeData.input.required.model[1].llai_seedance_profiles;
        // LiteGraph 按 widgets_values 的位置载入，必须先恢复原顺序。
        const configure = nodeType.prototype.configure;
        nodeType.prototype.configure = function () {
            arrangeWidgets(this, true);
            try {
                return configure?.apply(this, arguments);
            } finally {
                arrangeWidgets(this);
            }
        };
        const serialize = nodeType.prototype.serialize;
        nodeType.prototype.serialize = function () {
            arrangeWidgets(this, true);
            try {
                return serialize?.apply(this, arguments);
            } finally {
                arrangeWidgets(this);
            }
        };
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            const model = this.widgets?.find(w => w.name === "model");
            if (model) {
                const callback = model.callback;
                model.callback = (...args) => {
                    const result = callback?.apply(model, args);
                    applySeedanceProfile(this, profiles);
                    return result;
                };
            }
            arrangeWidgets(this);
            increasePromptHeight(this);
            applySeedanceProfile(this, profiles);
            return result;
        };
        const configured = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = configured?.apply(this, arguments);
            applySeedanceProfile(this, profiles);
            return result;
        };
    },
});
