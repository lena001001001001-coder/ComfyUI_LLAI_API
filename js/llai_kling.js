import { app } from "../../scripts/app.js";

function visibility(widget, visible) {
    if (!widget._llaiLayout) widget._llaiLayout = { type: widget.type, computeSize: widget.computeSize };
    widget.hidden = !visible;
    widget.type = visible ? widget._llaiLayout.type : "llai_hidden";
    widget.computeSize = visible ? widget._llaiLayout.computeSize : () => [0, -4];
    if (widget.inputEl) widget.inputEl.style.display = visible ? "" : "none";
}

function syncWidgetWidths(node) {
    const width = Number(node.size?.[0]);
    if (!Number.isFinite(width) || width <= 0) return;
    for (const widget of node.widgets || []) {
        widget.width = width;
    }
}

export function applyKlingProfile(node, profiles) {
    const find = name => node.widgets?.find(w => w.name === name);
    const apiBase = find("api_base");
    if (apiBase) apiBase.value = "https://cn.llai.xin/";
    const model = find("model")?.value;
    const p = profiles[model];
    if (!p) return;
    const choose = (name, values) => {
        const w = find(name);
        if (!w) return;
        w.options = { ...w.options, values: [...values] };
        if (!values.includes(w.value)) w.value = values[0];
    };
    choose("model_version", p.versions);
    const version = find("model_version")?.value;
    const v3 = ["kling-v3", "kling-v3-omni"].includes(version);
    const normal = model === "kling-video";
    const omni = model === "kling-omni-video";
    const v4 = model === "kling-video-v4";
    const v4Flash = model === "kling-video-v4-flash";
    const motion = model === "kling-motion-control";
    const avatar = model === "kling-avatar-image2video";
    const lip = model === "kling-advanced-lip-sync";
    const modelVersion = find("model_version");
    if (modelVersion) visibility(modelVersion, !v4 && !v4Flash);
    choose("size", p.sizes);
    choose("resolution", p.resolutions);
    choose("duration", (normal || omni) && !v3 ? ["5", "10"] : p.durations);
    choose("mode", (normal || omni) && !v3 ? ["std", "pro"] : p.modes);
    if (v4) {
        const modeToResolution = { std: "720p", pro: "1080p", "4k": "4k" };
        const resolutionW = find("resolution");
        const modeW = find("mode");
        if (resolutionW && modeW && modeToResolution[modeW.value]) {
            resolutionW.value = modeToResolution[modeW.value];
        }
    }
    const soundEnabled = v3 || (version === "kling-v2-6" && normal && find("mode")?.value === "pro");
    if (!soundEnabled && find("sound")) find("sound").value = false;
    const specific = {
        poll_interval: false,
        negative_prompt: normal || v4, cfg_scale: normal || v4, sound: soundEnabled,
        reference_video_url: motion, character_orientation: motion, keep_original_sound: motion,
        sound_file: avatar || lip, audio_id: avatar || lip,
        session_id: lip, face_id: lip, sound_start_time: lip, sound_end_time: lip,
        sound_insert_time: lip, sound_volume: lip, original_audio_volume: lip,
    };
    for (const [name, show] of Object.entries(specific)) {
        const w = find(name);
        if (w) visibility(w, show);
    }
    for (const input of node.inputs || []) {
        const match = /^image([1-9]|10)$/.exec(input.name);
        if (!match) continue;
        const index = Number(match[1]);
        input._llaiDisabled = index > p.max_images;
        // Preserve the IMAGE type and existing links; reject new links in onConnectInput.
        input.type = "IMAGE";
        input.color_on = input.color_off = input._llaiDisabled ? "#666666" : "#64b5f6";
        input.label = input.name;
    }
    const computed = node.computeSize?.();
    if (computed) node.setSize?.([Math.max(360, node.size?.[0] || 0, computed[0]), computed[1]]);
    syncWidgetWidths(node);
    node.setDirtyCanvas?.(true, true);
}

app.registerExtension({
    name: "LLAI.Kling",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LLKling") return;
        const profiles = nodeData.input.required.model[1].llai_kling_profiles;
        const oldResize = nodeType.prototype.onResize;
        nodeType.prototype.onResize = function () {
            const result = oldResize?.apply(this, arguments);
            syncWidgetWidths(this);
            return result;
        };
        const oldCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = oldCreated?.apply(this, arguments);
            // Keep the original workflow value order for loading older saved nodes.
            this._llaiOriginalWidgetOrder = (this.widgets || []).map(w => w.name);
            // Display-only fixed platform; append after all existing parameter widgets.
            if (!this.widgets?.some(w => w.name === "api_base")) {
                this.addWidget("combo", "api_base", "https://cn.llai.xin/", () => {}, {
                    values: ["https://cn.llai.xin/"],
                });
            }
            const promptIndex = this.widgets?.findIndex(w => w.name === "prompt") ?? -1;
            if (promptIndex > 0) {
                const [prompt] = this.widgets.splice(promptIndex, 1);
                this.widgets.unshift(prompt);
            }
            const prompt = this.widgets?.find(w => w.name === "prompt");
            if (prompt && !prompt._llaiHeightIncreased) {
                prompt._llaiHeightIncreased = true;
                if (typeof prompt.computeLayoutSize === "function") {
                    const layout = prompt.computeLayoutSize;
                    prompt.computeLayoutSize = function (...args) {
                        const size = layout.apply(this, args);
                        return { ...size, minHeight: size.minHeight + 50,
                            maxHeight: Number.isFinite(size.maxHeight) ? size.maxHeight + 50 : size.maxHeight };
                    };
                } else {
                    const compute = prompt.computeSize;
                    prompt.computeSize = function (...args) {
                        const size = compute?.apply(this, args) || [args[0] || 0, 100];
                        return [size[0], size[1] + 50];
                    };
                }
            }
            for (const name of ["model", "model_version", "mode", "resolution"]) {
                const w = this.widgets?.find(w => w.name === name);
                if (!w) continue;
                const callback = w.callback;
                w.callback = (...args) => {
                    const result = callback?.apply(w, args);
                    if (name === "mode" && this.widgets?.find(w => w.name === "model")?.value === "kling-video-v4") {
                        const mapped = { std: "720p", pro: "1080p", "4k": "4k" }[w.value];
                        const resolution = this.widgets.find(widget => widget.name === "resolution");
                        if (mapped && resolution) resolution.value = mapped;
                    }
                    if (name === "resolution" && this.widgets?.find(w => w.name === "model")?.value === "kling-video-v4") {
                        const mapped = { "720p": "std", "1080p": "pro", "4k": "4k" }[w.value];
                        const mode = this.widgets.find(widget => widget.name === "mode");
                        if (mapped && mode) mode.value = mapped;
                    }
                    applyKlingProfile(this, profiles);
                    return result;
                };
            }
            applyKlingProfile(this, profiles);
            return result;
        };
        const oldSerialize = nodeType.prototype.onSerialize;
        nodeType.prototype.onSerialize = function (data) {
            const result = oldSerialize?.apply(this, arguments);
            data.llai_widget_order = (this.widgets || []).map(w => w.name);
            return result;
        };
        // LiteGraph applies widgets_values by index before onConfigure is called.
        // Remap by name before that assignment, without changing the source workflow.
        const oldConfigureNode = nodeType.prototype.configure;
        nodeType.prototype.configure = function (data) {
            if (Array.isArray(data?.widgets_values)) {
                const order = data.llai_widget_order || this._llaiOriginalWidgetOrder;
                if (Array.isArray(order)) {
                    const values = new Map(order.map((name, i) => [name, data.widgets_values[i]]));
                    data = { ...data, widgets_values: (this.widgets || []).map(w =>
                        values.has(w.name) ? values.get(w.name) : w.value) };
                }
            }
            return oldConfigureNode?.call(this, data);
        };
        const oldConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = oldConfigure?.apply(this, arguments);
            applyKlingProfile(this, profiles);
            return result;
        };
        const oldConnect = nodeType.prototype.onConnectInput;
        nodeType.prototype.onConnectInput = function (slot) {
            if (this.inputs?.[slot]?._llaiDisabled) return false;
            return oldConnect?.apply(this, arguments) ?? true;
        };
    },
});
