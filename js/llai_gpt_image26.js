import { app } from "../../scripts/app.js";

const states = new WeakMap();
function visible(widget, show) {
    if (!widget) return;
    if (!states.has(widget)) states.set(widget, { type: widget.type, computeSize: widget.computeSize });
    const original = states.get(widget);
    widget.hidden = !show;
    widget.type = show ? original.type : "hidden";
    if (!show) widget.computeSize = () => [0, -4];
    else if (original.computeSize) widget.computeSize = original.computeSize;
    else delete widget.computeSize;
    if (widget.inputEl) widget.inputEl.style.display = show ? "" : "none";
}

function syncModeWidgetWidths(node) {
    const width = Number(node.size?.[0]);
    if (!Number.isFinite(width) || width <= 0) return;
    // LiteGraph draws and hit-tests with widget.width before falling back to node.size.
    // Hidden widgets can retain their old width, so include them when resizing.
    for (const widget of node.widgets || []) {
        if (states.has(widget)) widget.width = width;
    }
}

export function applyImage26Mode(node) {
    const widget = name => node.widgets?.find(w => w.name === name);
    const mode = widget("generation_mode")?.value || "原图";
    visible(widget("complexity"), false);
    visible(widget("frame_count"), mode === "GIF");
    visible(widget("frame_duration_ms"), mode === "GIF");
    visible(widget("svg_model"), mode === "SVG");
    visible(widget("svg_reasoning"), mode === "SVG");
    visible(widget("transparent"), mode === "原图");
    for (const [index, input] of (node.inputs || []).entries()) {
        if (!/^image\d+$/.test(input.name)) continue;
        const disabled = mode === "SVG";
        input.disabled = disabled;
        input.label = disabled ? `${input.name}（仅支持文生svg）` : input.name;
        // Keep the IMAGE type and socket order compatible with saved workflows.
        if (disabled) {
            input.color_on = input.color_off = "#555555";
            if (input.link != null || input._floatingLinks?.size) node.disconnectInput(index);
        } else {
            delete input.color_on;
            delete input.color_off;
        }
    }
    const key = widget("apikey");
    if (key?.inputEl) {
        key.inputEl.type = "password";
        key.inputEl.autocomplete = "off";
    }
    const base = widget("api_base");
    if (base) {
        base.value = "https://cn.llai.xin/";
        base.options.values = [base.value];
    }
    const minimum = node.computeSize?.();
    if (minimum) node.setSize?.([Math.max(node.size?.[0] || 0, minimum[0]), Math.max(node.size?.[1] || 0, minimum[1])]);
    syncModeWidgetWidths(node);
    node.setDirtyCanvas?.(true, true);
}

function scheduleImage26Mode(node) {
    if (node._llaiImage26ModePending) return;
    node._llaiImage26ModePending = true;
    queueMicrotask(() => {
        node._llaiImage26ModePending = false;
        applyImage26Mode(node);
    });
}

app.registerExtension({
    name: "LLAI.GPTImage26",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LLGPTImage26Generator") return;
        const resized = nodeType.prototype.onResize;
        nodeType.prototype.onResize = function () {
            const result = resized?.apply(this, arguments);
            syncModeWidgetWidths(this);
            return result;
        };
        const labels = { generation_mode: "生图模式", ratio: "比例", size: "尺寸", quality: "画质",
            complexity: "复杂度", transparent: "透明底开关", frame_count: "GIF帧数",
            frame_duration_ms: "每帧时长(ms)", svg_model: "SVG作者模型", svg_reasoning: "SVG推理强度" };
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            for (const w of this.widgets || []) if (labels[w.name]) w.label = labels[w.name];
            const mode = this.widgets?.find(w => w.name === "generation_mode");
            if (mode) {
                const callback = mode.callback;
                mode.callback = (...args) => {
                    const result = callback?.apply(mode, args);
                    if (mode.value === "GIF" && this._llaiImage26Mode !== "GIF") {
                        const size = this.widgets.find(w => w.name === "size");
                        if (size && ["2K", "4K"].includes(size.value)) size.value = "1K";
                    }
                    this._llaiImage26Mode = mode.value;
                    applyImage26Mode(this);
                    return result;
                };
            }
            if (!this.widgets?.some(w => w.name === "api_base")) {
                const base = this.addWidget("combo", "api_base", "https://cn.llai.xin/", () => {},
                    { values: ["https://cn.llai.xin/"], serialize: false });
                base.serialize = false;
            }
            this._llaiImage26Mode = mode?.value;
            applyImage26Mode(this);
            return result;
        };
        const configured = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = configured?.apply(this, arguments);
            // Older workflows serialize five or six slots; append without shifting links.
            for (const [index, name, type] of [[5, "svg", "SVG"], [6, "media", "LLAI_MEDIA"]]) {
                if (this.outputs?.length === index) this.addOutput?.(name, type);
            }
            this._llaiImage26Mode = this.widgets?.find(w => w.name === "generation_mode")?.value;
            applyImage26Mode(this);
            // Graph loading may restore links after the node's onConfigure hook.
            scheduleImage26Mode(this);
            return result;
        };
        const connect = nodeType.prototype.onConnectInput;
        nodeType.prototype.onConnectInput = function (slot) {
            const isReference = /^image\d+$/.test(this.inputs?.[slot]?.name || "");
            if (isReference && this.widgets?.find(w => w.name === "generation_mode")?.value === "SVG") return false;
            return connect?.apply(this, arguments) ?? true;
        };
        const changed = nodeType.prototype.onConnectionsChange;
        nodeType.prototype.onConnectionsChange = function () {
            const result = changed?.apply(this, arguments);
            if (this.widgets?.find(w => w.name === "generation_mode")?.value === "SVG") {
                scheduleImage26Mode(this);
            }
            return result;
        };
    },
});
