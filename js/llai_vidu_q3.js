import { app } from "../../scripts/app.js";

function positionPrompt(node, displayOrder) {
    const widgets = node.widgets;
    const prompt = widgets?.find(w => w.name === "prompt");
    const apikey = widgets?.find(w => w.name === "apikey");
    if (!prompt || !apikey) return;
    widgets.splice(widgets.indexOf(prompt), 1);
    // 保存格式仍为 model、apikey、prompt；界面上 prompt 排在所有参数之前。
    widgets.splice(displayOrder ? 0 : widgets.indexOf(apikey) + 1, 0, prompt);
}

// 从后端取约束，模型切换、接线及工作流恢复使用同一份参数表。
export function applyViduProfile(node, profiles) {
    const widget = name => node.widgets?.find(w => w.name === name);
    const pollInterval = widget("poll_interval");
    if (pollInterval) {
        // 仅隐藏界面，保留控件和值，继续按原位置保存并传给后端。
        pollInterval.hidden = true;
        pollInterval.type = "hidden";
        pollInterval.options = { ...pollInterval.options, hidden: true };
        pollInterval.computeSize = () => [0, -4];
    }
    const profile = profiles?.[widget("model")?.value];
    if (!profile) return;
    const hasImage = node.inputs?.some(input => /^image[1-7]$/.test(input.name) && input.link != null);
    const hasTail = node.inputs?.some(input => input.name === "image2" && input.link != null);
    const mode = !hasImage ? "text2video" : profile.image_mode === "references" ? "reference2video" : hasTail ? "firstlast" : "image2video";
    const choices = (name, values, fallback) => {
        const w = widget(name);
        if (!w) return;
        w.options = { ...w.options, values: [...values] };
        if (!values.includes(w.value)) w.value = values.includes(fallback) ? fallback : values[0];
    };
    const frameMode = mode === "image2video" || mode === "firstlast";
    choices("size", frameMode ? ["auto"] : hasImage ? [...profile.ratios, "auto"] : profile.text_ratios, "16:9");
    choices("resolution", profile.resolutions, "720p");
    choices("duration", profile.durations, "5");
    choices("audio", profile.audio_modes.includes(mode) ? ["平台默认", "开启", "关闭"] : ["平台默认"], "平台默认");
    choices("bgm", profile.bgm_modes.includes(mode) && Number(widget("duration")?.value) <= 8 ? ["关闭", "开启"] : ["关闭"], "关闭");
    if (widget("size")) widget("size").label = frameMode ? "尺寸比例（跟随首帧）" : "尺寸比例";
    if (widget("model")) widget("model").label = !hasImage && !profile.text_to_video ? "模型（需连接参考图）" : "模型";

    // 先从后往前移除不支持的空接点，已连接端口保留并显示文字提示。
    for (let index = (node.inputs?.length || 0) - 1; index >= 0; index--) {
        const input = node.inputs[index];
        const match = /^image([1-7])$/.exec(input.name);
        if (match && Number(match[1]) > profile.max_images && input.link == null) node.removeInput(index);
    }
    for (let number = 1; number <= profile.max_images; number++) {
        if (!node.inputs?.some(input => input.name === `image${number}`)) node.addInput(`image${number}`, "IMAGE");
    }
    for (const input of node.inputs || []) {
        const match = /^image([1-7])$/.exec(input.name);
        if (!match) continue;
        const number = Number(match[1]);
        input.label = number > profile.max_images ? `${input.name}（不支持，请断开）`
            : profile.image_mode === "frames" ? `${input.name}（${number === 1 ? "首帧" : "尾帧"}）`
            : input.name;
    }
    node.setDirtyCanvas?.(true, true);
}

app.registerExtension({
    name: "LLAI.ViduQ3",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LLViduQ3") return;
        const profiles = nodeData.input.required.model[1].llai_vidu_profiles;
        // widgets_values 是按位置映射的。只在同步加载/保存期间恢复旧顺序，
        // 保留框架本身的序列化处理（含 seed 后的生成控制及转接点控件）。
        for (const method of ["configure", "serialize"]) {
            const original = nodeType.prototype[method];
            nodeType.prototype[method] = function (...args) {
                positionPrompt(this, false);
                try {
                    return original?.apply(this, args);
                } finally {
                    positionPrompt(this, true);
                }
            };
        }
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            for (const name of ["model", "duration"]) {
                const w = this.widgets?.find(w => w.name === name);
                if (!w) continue;
                const callback = w.callback;
                w.callback = (...args) => {
                    const result = callback?.apply(w, args);
                    applyViduProfile(this, profiles);
                    return result;
                };
            }
            applyViduProfile(this, profiles);
            positionPrompt(this, true);
            const prompt = this.widgets?.find(w => w.name === "prompt");
            if (prompt && !prompt._llaiExtraPromptHeight) {
                const height = prompt.options?.getMinHeight?.() ?? prompt.computeLayoutSize?.(this)?.minHeight;
                const defaultHeight = Number.isFinite(height) ? height : 50;
                prompt.options ??= {};
                prompt.options.getMinHeight = () => defaultHeight + 50;
                prompt._llaiExtraPromptHeight = true;
                // 给文本框留出新增空间，不挤占下方参数；只在创建时增加一次。
                if (this.size && this.setSize) this.setSize([this.size[0], this.size[1] + 50]);
            }
            if (!this.widgets?.some(w => w.name === "api_base")) {
                const base = "https://cn.llai.xin/";
                const apiBase = this.addWidget("combo", "api_base", base, () => {}, {
                    values: [base], serialize: false,
                });
                // 仅展示固定调用地址，不新增请求参数或改变旧工作流的值序列。
                apiBase.serialize = false;
            }
            return result;
        };
        const configured = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = configured?.apply(this, arguments);
            applyViduProfile(this, profiles);
            return result;
        };
        const connections = nodeType.prototype.onConnectionsChange;
        nodeType.prototype.onConnectionsChange = function () {
            const result = connections?.apply(this, arguments);
            queueMicrotask(() => applyViduProfile(this, profiles));
            return result;
        };
    },
});
