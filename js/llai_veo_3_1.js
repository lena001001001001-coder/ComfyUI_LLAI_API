import { app } from "../../scripts/app.js";

function movePromptFirst(node) {
    const index = node.widgets?.findIndex(widget => widget.name === "prompt") ?? -1;
    if (index > 0) node.widgets.unshift(node.widgets.splice(index, 1)[0]);
}

function increasePromptHeight(node) {
    const prompt = node.widgets?.find(widget => widget.name === "prompt");
    if (!prompt || prompt._llaiVeoHeightAdjusted) return;
    const minimum = prompt.computeLayoutSize?.(node)?.minHeight ?? 50;
    prompt.options = { ...prompt.options, getMinHeight: () => minimum + 50 };
    prompt._llaiVeoHeightAdjusted = true;
    if (node.size) node.setSize([node.size[0], node.size[1] + 50]);
}

// 模型约束直接取后端 INPUT_TYPES，避免前后端参数表分叉。
export function applyVeoProfile(node, profiles) {
    // 仅隐藏控件，保留值与序列化位置，兼容已有工作流的轮询间隔。
    const pollInterval = node.widgets?.find(widget => widget.name === "poll_interval");
    if (pollInterval) {
        pollInterval.hidden = true;
        pollInterval.type = "hidden";
        pollInterval.options = { ...pollInterval.options, hidden: true };
        pollInterval.computeSize = () => [0, -4];
        pollInterval.computeLayoutSize = () => ({ minHeight: 0, maxHeight: 0, minWidth: 0 });
    }
    const model = node.widgets?.find(w => w.name === "model");
    const profile = profiles[model?.value];
    if (!profile) return;
    for (const [name, key] of [["size", "sizes"], ["resolution", "resolutions"], ["duration", "durations"]]) {
        const widget = node.widgets?.find(w => w.name === name);
        if (!widget) continue;
        widget.options = { ...widget.options, values: [...profile[key]] };
        if (!profile[key].includes(widget.value)) widget.value = profile[key][0];
    }
    // 只增删末尾的图像端口，不重建现有端口，保留连接和工作流兼容性。
    const thirdIndex = node.inputs?.findIndex(input => input.name === "image3") ?? -1;
    if (profile.max_images === 3 && thirdIndex === -1) {
        node.addInput("image3", "IMAGE");
    } else if (profile.max_images === 2 && thirdIndex !== -1 && node.inputs[thirdIndex].link == null) {
        node.removeInput(thirdIndex);
    }
    for (const input of node.inputs || []) {
        const match = /^image([123])$/.exec(input.name);
        if (!match) continue;
        const number = Number(match[1]);
        // 已连接的第三张图保留并提示，后端拒绝提交，避免静默丢图。
        input.label = number > profile.max_images
            ? `${input.name}（当前模型不支持，请断开）`
            : profile.image_mode === "frames"
                ? `${input.name}（${number === 1 ? "首帧" : "尾帧"}）`
                : `${input.name}（参考图 ${number}）`;
    }
    const computed = node.computeSize?.();
    if (computed) node.setSize([Math.max(node.size?.[0] || 0, computed[0]), Math.max(node.size?.[1] || 0, computed[1])]);
    node.setDirtyCanvas?.(true, true);
}

app.registerExtension({
    name: "LLAI.Veo31",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LLVeo31") return;
        const profiles = nodeData.input.required.model[1].llai_veo_profiles;
        const configure = nodeType.prototype.configure;
        nodeType.prototype.configure = function (info) {
            movePromptFirst(this);
            if (Array.isArray(info.widgets_values)) {
                // 旧工作流的顺序为 model、apikey、prompt；新工作流按名称恢复。
                const savedOrder = info.llai_veo_widget_order || this._llaiVeoOriginalOrder;
                if (Array.isArray(savedOrder)) {
                    const values = new Map(savedOrder.slice(0, info.widgets_values.length)
                        .map((name, index) => [name, info.widgets_values[index]]));
                    info = { ...info, widgets_values: this.widgets.map(widget =>
                        values.has(widget.name) ? values.get(widget.name) : widget.value) };
                }
            }
            return configure?.apply(this, [info, ...Array.from(arguments).slice(1)]);
        };
        const serialized = nodeType.prototype.onSerialize;
        nodeType.prototype.onSerialize = function (info) {
            const result = serialized?.apply(this, arguments);
            info.llai_veo_widget_order = this.widgets.map(widget => widget.name);
            return result;
        };
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            this._llaiVeoOriginalOrder = this.widgets?.map(widget => widget.name);
            movePromptFirst(this);
            increasePromptHeight(this);
            const model = this.widgets?.find(w => w.name === "model");
            if (model) {
                const callback = model.callback;
                model.callback = (...args) => {
                    const result = callback?.apply(model, args);
                    applyVeoProfile(this, profiles);
                    return result;
                };
            }
            applyVeoProfile(this, profiles);
            return result;
        };
        const configured = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = configured?.apply(this, arguments);
            applyVeoProfile(this, profiles);
            return result;
        };
        const connections = nodeType.prototype.onConnectionsChange;
        nodeType.prototype.onConnectionsChange = function () {
            const result = connections?.apply(this, arguments);
            // 断线回调完成后再清理不支持的空端口，避免图遍历期间递归删端口。
            queueMicrotask(() => applyVeoProfile(this, profiles));
            return result;
        };
    },
});
