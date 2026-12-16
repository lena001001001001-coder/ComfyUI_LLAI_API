import { app } from "../../scripts/app.js";

const PRO_MAX_IMAGES = 14;
const FLASH_MAX_IMAGES = 14;
const GPT_IMAGE2_MAX_IMAGES = 16;
// Ratio lists are platform-specific.
const IMAGE_RATIOS_BASE = ["auto", "1:1", "2:3", "3:2", "4:3", "3:4", "9:16", "16:9", "9:21", "21:9"];
const IMAGE_RATIOS_EXTREME = ["1:4", "4:1", "1:8", "8:1"];
const BANANA_PRO_RATIOS = ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"];
const GPT_IMAGE2_EXTRA_RATIOS = ["1:3", "3:1"];
const BANANA2_RATIOS = IMAGE_RATIOS_BASE.concat(IMAGE_RATIOS_EXTREME);
const GPT_IMAGE2_RATIOS = IMAGE_RATIOS_BASE.concat(GPT_IMAGE2_EXTRA_RATIOS);
const IMAGE_RATIOS = IMAGE_RATIOS_BASE.concat(IMAGE_RATIOS_EXTREME, GPT_IMAGE2_EXTRA_RATIOS);
const GPT_IMAGE25_MODELS = [
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2.5-sunburst-c",
    "gpt-image-2.5-flare-c",
];
const GPT_IMAGE25_QUALITIES = ["low", "medium", "high", "xhigh", "max", "auto"];
const GPT_IMAGE25_C_QUALITIES = ["low", "medium", "high", "auto"];

// ── 香蕉系模型能力表（与 nodes_image_generator.py 保持一致）───────────────
// 模型清单来自 https://cn.llai.xin/api/pricing，画幅/分辨率按各模型规格：
//   Nano Banana Pro  : 10 种常规画幅，1K/2K/4K
//   Nano Banana 2/2.1: 常规画幅 + 1:4、4:1、1:8、8:1，1K/2K/4K
//   Nano Banana 2 Lite / 旧版: 只出 1K
const BANANA_EXTREME_RATIOS = ["1:4", "4:1", "1:8", "8:1"];
const uniqueValues = (values) => values.filter((v, i) => values.indexOf(v) === i);
const BANANA_STANDARD_RATIOS = uniqueValues(["auto"].concat(BANANA_PRO_RATIOS));
const BANANA_RATIOS_ALL = uniqueValues(["auto"].concat(BANANA_PRO_RATIOS, BANANA_EXTREME_RATIOS));
const BANANA_MODEL_PROFILES = {
    "gemini-nano-banana-2.1": { ratios: BANANA_RATIOS_ALL, sizes: ["1K", "2K", "4K"] },
    "gemini-3.1-flash-image": { ratios: BANANA_RATIOS_ALL, sizes: ["1K", "2K", "4K"] },
    "gemini-3.1-flash-image-preview": { ratios: BANANA_RATIOS_ALL, sizes: ["1K", "2K", "4K"] },
    "gemini-3.1-flash-lite-image": { ratios: BANANA_RATIOS_ALL, sizes: ["1K"] },
    "gemini-3-pro-image": { ratios: BANANA_STANDARD_RATIOS, sizes: ["1K", "2K", "4K"] },
    "gemini-3-pro-image-preview": { ratios: BANANA_STANDARD_RATIOS, sizes: ["1K", "2K", "4K"] },
    "gemini-2.5-flash-image": { ratios: BANANA_STANDARD_RATIOS, sizes: ["1K"] },
};
const BANANA_MODEL_IDS = [
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-3.1-flash-lite-image",
    "gemini-3-pro-image",
    "gemini-3-pro-image-preview",
    "gemini-2.5-flash-image",
];
const BANANA_MODELS_BY_PLATFORM = {
    "banana-2": [
        "gemini-nano-banana-2.1",
        "gemini-3.1-flash-image",
        "gemini-3.1-flash-image-preview",
        "gemini-3.1-flash-lite-image",
        "gemini-2.5-flash-image",
    ],
    "banana-pro": ["gemini-3-pro-image", "gemini-3-pro-image-preview"],
};
const BANANA_PLATFORM_DEFAULT_MODEL = {
    "banana-2": "gemini-nano-banana-2.1",
    "banana-pro": "gemini-3-pro-image",
};
// 香蕉节点固定走 cn.llai.xin，api_base 下拉只保留这一项
const BANANA_FIXED_API_BASE = ["https://cn.llai.xin"];
const NANO_BANANA3_RATIOS = ["auto", "1:1", "16:9", "9:16", "4:3", "3:4", "2:3", "3:2", "4:5", "5:4", "21:9", "1:4", "4:1", "1:8", "8:1"];
const NANO_BANANA3_CUSTOM_SIZE = "自定义尺寸";
const NANO_BANANA3_SIZES = ["1K", "2K", "4K", "8K", NANO_BANANA3_CUSTOM_SIZE];
const NANO_BANANA3_UPSCALE_SIZES = ["2K", "4K", "8K"];
const NANO_BANANA3_FEATURE_MODE_LABELS = {
    standard: "生图",
    layer_decomposition: "图像分层",
    object_segmentation: "抠图",
    search_grounded: "联网生成",
    direct_upscale: "图像放大",
};
const NANO_BANANA3_FEATURE_MODE_VALUES = Object.values(NANO_BANANA3_FEATURE_MODE_LABELS);
const NANO_BANANA3_FEATURE_MODE_BY_LABEL = {
    ...Object.fromEntries(
        Object.entries(NANO_BANANA3_FEATURE_MODE_LABELS).map(([value, label]) => [label, value])
    ),
    "对象分割": "object_segmentation",
    "标准生成": "standard",
    "图层分解": "layer_decomposition",
    "直接放大": "direct_upscale",
    "透明PNG": "object_segmentation",
    transparent_png: "object_segmentation",
};
const NANO_BANANA3_FEATURE_CONFIG = {
    standard: {
        sizeValues: NANO_BANANA3_SIZES,
        defaultSize: "2K",
        showPrompt: true,
        showRatio: true,
        showSize: true,
        allowCustomSize: true,
        showThinking: true,
        showBackground: true,
        showOutputFormat: true,
        showSearch: true,
    },
    layer_decomposition: {
        sizeValues: NANO_BANANA3_SIZES,
        defaultSize: "2K",
        showPrompt: true,
        showRatio: true,
        showSize: true,
        allowCustomSize: true,
        showThinking: true,
        showBackground: false,
        showOutputFormat: false,
        showSearch: false,
        forced: { background: "auto", output_format: "png", use_search: false },
    },
    object_segmentation: {
        sizeValues: NANO_BANANA3_SIZES,
        defaultSize: "2K",
        showPrompt: true,
        showRatio: true,
        showSize: true,
        allowCustomSize: true,
        showThinking: true,
        showBackground: false,
        showOutputFormat: false,
        showSearch: true,
        forced: { background: "transparent", output_format: "png" },
    },
    search_grounded: {
        sizeValues: NANO_BANANA3_SIZES,
        defaultSize: "2K",
        showPrompt: true,
        showRatio: true,
        showSize: true,
        allowCustomSize: true,
        showThinking: true,
        showBackground: true,
        showOutputFormat: true,
        showSearch: false,
        forced: { use_search: true },
    },
    direct_upscale: {
        sizeValues: NANO_BANANA3_UPSCALE_SIZES,
        defaultSize: "4K",
        showPrompt: false,
        showRatio: false,
        showSize: true,
        allowCustomSize: false,
        showThinking: false,
        showBackground: false,
        showOutputFormat: false,
        showSearch: false,
        forced: { background: "auto", output_format: "png", use_search: false },
    },
};

function normalizeNanoBanana3Mode(value) {
    if (NANO_BANANA3_FEATURE_CONFIG[value]) return value;
    return NANO_BANANA3_FEATURE_MODE_BY_LABEL[value] || "standard";
}
const IMAGE_RATIOS_BY_PLATFORM = {
    "banana-pro": BANANA_PRO_RATIOS,
    "banana-2": BANANA2_RATIOS,
    "banana-3": NANO_BANANA3_RATIOS,
    "gpt-image2": GPT_IMAGE2_RATIOS,
    "gpt-image2.5": GPT_IMAGE2_RATIOS,
};
const MODEL_VALUES_BY_PLATFORM = {
    "banana-pro": ["gemini-3-pro-image-preview"],
    "banana-2": ["gemini-3.1-flash-image-preview"],
    "gpt-image2.5": GPT_IMAGE25_MODELS,
};
const MODEL_BY_PLATFORM = {
    "banana-pro": "gemini-3-pro-image-preview",
    "banana-2": "gemini-3.1-flash-image-preview",
    "gpt-image2.5": "gpt-image-2.5-sunburst",
};
const DEFAULT_IMAGE_SIZES = ["1K", "2K", "4K"];
const GPT_IMAGE2_SIZES = ["1K", "2K", "4K"];
const GPT_IMAGE2_DEFAULTS = {
    size: "2K",
    quality: "medium",
    moderation: "low",
};

function sameValues(a, b) {
    return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((v, i) => v === b[i]);
}

function applyMinSize(node, preferred) {
    if (!node || typeof node.computeSize !== "function") return;
    const computed = node.computeSize();
    const current = Array.isArray(preferred) ? preferred : (Array.isArray(node.size) ? node.size : computed);
    node.setSize([
        Math.max(current[0] || 0, computed[0] || 0),
        Math.max(current[1] || 0, computed[1] || 0),
    ]);
}

function preserveNodeSize(node, preferred) {
    if (!Array.isArray(preferred)) return;
    applyMinSize(node, preferred);
    setTimeout(() => applyMinSize(node, preferred), 0);
    requestAnimationFrame(() => applyMinSize(node, preferred));
}

function isWidgetHidden(widget) {
    return widget?.hidden || widget?.type === "hidden";
}

function hideWidget(widget) {
    if (!widget || isWidgetHidden(widget)) return;
    widget._origType = widget.type;
    widget._origComputeSize = widget.computeSize;
    widget.hidden = true;
    widget.type = "hidden";
    widget.computeSize = () => [0, 0];
    if (widget.inputEl) {
        widget.inputEl.style.display = "none";
        widget.inputEl.style.visibility = "hidden";
        widget.inputEl.style.pointerEvents = "none";
        widget.inputEl.tabIndex = -1;
    }
}

function showWidget(widget) {
    if (!widget || !isWidgetHidden(widget)) return;
    widget.hidden = false;
    widget.type = widget._origType || "combo";
    if (widget._origComputeSize) {
        widget.computeSize = widget._origComputeSize;
    } else {
        delete widget.computeSize;
    }
    if (widget.inputEl) {
        widget.inputEl.style.display = "";
        widget.inputEl.style.visibility = "";
        widget.inputEl.style.pointerEvents = "";
        widget.inputEl.tabIndex = 0;
    }
}

function getPlatformFromSource(node) {
    if (node.comfyClass === "RelayGPTImage2Generator") return "gpt-image2";
    if (node.comfyClass === "LLGPTImage25Generator") return "gpt-image2.5";
    if (node.comfyClass === "RelayBanana2ImageGenerator") {
        const pw = node.widgets?.find(w => w.name === "platform");
        return pw ? pw.value : "banana-2";
    }

    const infoSlot = node.inputs?.find(i => i.name === "info");
    if (!infoSlot || !infoSlot.link) return "banana-pro";

    const link = app.graph.links[infoSlot.link];
    if (!link) return "banana-pro";

    const srcNode = app.graph.getNodeById(link.origin_id);
    if (!srcNode) return "banana-pro";

    const pw = srcNode.widgets?.find(w => w.name === "platform");
    return pw ? pw.value : "banana-pro";
}

function hasImageConnected(node) {
    for (const input of node.inputs || []) {
        if (/^image\d+$/.test(input.name) && input.link) return true;
    }
    return false;
}

function applyDeprecatedWidgets(node, preferredSize) {
    const formatW = node.widgets?.find(w => w.name === "format");
    if (!formatW) return;

    if (!isWidgetHidden(formatW)) {
        hideWidget(formatW);
        preserveNodeSize(node, preferredSize);
        app.graph.setDirtyCanvas(true);
    }
}

function applyFixedImage25Widgets(node, preferredSize) {
    if (node.comfyClass !== "LLGPTImage25Generator") return;

    let changed = false;
    for (const name of ["task_type", "platform", "api_format"]) {
        const widget = node.widgets?.find(w => w.name === name);
        if (!widget || isWidgetHidden(widget)) continue;
        hideWidget(widget);
        changed = true;
    }

    if (changed) {
        preserveNodeSize(node, preferredSize);
        app.graph.setDirtyCanvas(true);
    }
}

function applyBananaOnlyWidgets(node, preferredSize) {
    if (node.comfyClass !== "RelayBanana2ImageGenerator") return false;
    // 香蕉节点固定为 image 任务、固定走 cn.llai.xin 的 v1beta/models，模型已覆盖
    // 平台全部型号。这四行不在节点上显示，但字段和值都保留，已保存的工作流执行
    // 时仍按原值提交（api_base 会被后端纠正为 cn.llai.xin）。
    let changed = false;
    for (const name of ["task_type", "platform", "api_format", "api_base"]) {
        const widget = node.widgets?.find(w => w.name === name);
        if (!widget || isWidgetHidden(widget)) continue;
        hideWidget(widget);
        changed = true;
    }
    // api_base 只保留 cn.llai.xin；旧工作流里存的其它地址直接纠正
    const apiBaseW = node.widgets?.find(w => w.name === "api_base");
    if (apiBaseW) {
        if (!sameValues(apiBaseW.options?.values, BANANA_FIXED_API_BASE)) {
            apiBaseW.options.values = BANANA_FIXED_API_BASE.slice();
            changed = true;
        }
        if (!BANANA_FIXED_API_BASE.includes(apiBaseW.value)) {
            apiBaseW.value = BANANA_FIXED_API_BASE[0];
            changed = true;
        }
    }
    if (changed) {
        preserveNodeSize(node, preferredSize);
        app.graph.setDirtyCanvas(true);
    }
    return changed;
}

function ensureNanoBanana3ModeButtons(node) {
    const original = node.widgets?.find(w => w.name === "feature_mode");
    if (!original || original._llaiModeButtons || typeof node.addDOMWidget !== "function") return original;

    const root = document.createElement("div");
    root.setAttribute("role", "radiogroup");
    root.setAttribute("aria-label", "功能模式");
    root.style.cssText = "display:flex;flex-direction:column;gap:6px;width:100%;min-width:0;height:100%;box-sizing:border-box;font:12px sans-serif;letter-spacing:0;color:var(--input-text,#ddd);";
    const title = document.createElement("div");
    title.textContent = "功能模式";
    title.style.cssText = "height:16px;flex:none;line-height:16px;color:var(--descrip-text,#aaa);";
    const grid = document.createElement("div");
    grid.style.cssText = "display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-rows:repeat(2,32px);gap:6px;min-width:0;";
    const status = document.createElement("div");
    status.setAttribute("role", "status");
    status.hidden = true;
    status.style.cssText = "height:28px;flex:none;line-height:14px;font-size:11px;overflow-wrap:anywhere;";
    const layerRow = document.createElement("div");
    layerRow.setAttribute("role", "radiogroup");
    layerRow.setAttribute("aria-label", "分层数量（含背景）");
    layerRow.hidden = true;
    layerRow.style.cssText = "min-width:0;height:32px;flex:none;";
    const layerLayout = document.createElement("div");
    layerLayout.style.cssText = "display:grid;grid-template-columns:52px repeat(4,minmax(0,1fr));gap:4px;align-items:center;height:32px;min-width:0;";
    const layerLabel = document.createElement("span");
    layerLabel.textContent = "分层数量";
    layerLabel.title = "含背景层，共 3～6 层";
    layerLayout.append(layerLabel);
    layerRow.append(layerLayout);
    const layerButtons = [3, 4, 5, 6].map(count => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = String(count);
        button.title = `${count} 层（含背景层）`;
        button.setAttribute("role", "radio");
        button.style.cssText = "width:100%;min-width:0;height:32px;box-sizing:border-box;border:1px solid var(--border-color,#555);border-radius:4px;padding:2px;font:inherit;cursor:pointer;";
        layerLayout.append(button);
        return button;
    });
    root.append(title, grid, layerRow, status);
    let value = NANO_BANANA3_FEATURE_MODE_LABELS[normalizeNanoBanana3Mode(original.value)];
    const buttons = NANO_BANANA3_FEATURE_MODE_VALUES.map(label => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.setAttribute("role", "radio");
        button.style.cssText = "width:100%;min-width:0;height:32px;box-sizing:border-box;border:1px solid var(--border-color,#555);border-radius:4px;padding:2px 4px;font:inherit;line-height:14px;letter-spacing:0;overflow-wrap:anywhere;cursor:pointer;";
        grid.append(button);
        return button;
    });
    function sync() {
        for (const button of buttons) {
            const selected = button.textContent === value;
            button.setAttribute("aria-checked", String(selected));
            button.tabIndex = selected ? 0 : -1;
            button.style.background = selected ? "#254d6a" : "var(--comfy-input-bg,#292929)";
            button.style.borderColor = selected ? "#86bce5" : "var(--border-color,#555)";
            button.style.color = selected ? "#fff" : "var(--input-text,#ddd)";
        }
    }
    function syncWidth(currentWidget) {
        const margin = currentWidget?.margin ?? 10;
        if (currentWidget && currentWidget.width !== node.size[0]) currentWidget.width = node.size[0];
        root.style.maxWidth = `${Math.max(0, node.size[0] - 2 * margin)}px`;
    }
    const index = node.widgets.indexOf(original);
    const widget = node.addDOMWidget("feature_mode", "LLAI_NANO_BANANA3_MODES", root, {
        ...original.options,
        serialize: true,
        hideOnZoom: false,
        getMinHeight: () => 104 + (layerRow.hidden ? 0 : 42) + (status.hidden ? 0 : 34),
        getMaxHeight: () => 104 + (layerRow.hidden ? 0 : 42) + (status.hidden ? 0 : 34),
        getHeight: () => 104 + (layerRow.hidden ? 0 : 42) + (status.hidden ? 0 : 34),
        getValue: () => value,
        setValue(next) {
            value = NANO_BANANA3_FEATURE_MODE_LABELS[normalizeNanoBanana3Mode(next)];
            sync();
        },
        onDraw: syncWidth,
        afterResize() { syncWidth(this); },
    });
    // Replace the combo in place: saved widget values keep their original indices.
    node.widgets.splice(node.widgets.indexOf(widget), 1);
    node.widgets.splice(index, 1, widget);
    widget.callback = original.callback;
    widget._llaiModeButtons = { root, buttons, status, layerRow, layerButtons };
    for (const [index, button] of layerButtons.entries()) {
        function chooseLayer() {
            const countW = node.widgets?.find(w => w.name === "layer_count");
            if (!countW || countW.computedDisabled || countW.options?.read_only || widget.computedDisabled) return;
            const count = Number(button.textContent);
            if (Number(countW.value) === count) return;
            const previous = countW.value;
            node.graph?.beforeChange?.();
            node._llaiLayerResult = null;
            countW.value = count;
            countW.callback?.call(countW, count);
            node.onWidgetChanged?.(countW.name, count, previous, countW);
            applyNanoBanana3Widgets(node, [...node.size]);
            node.graph?.afterChange?.();
            app.graph.setDirtyCanvas(true);
        }
        button.addEventListener("click", chooseLayer);
        button.addEventListener("keydown", event => {
            const offset = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
            if (offset === undefined && event.key !== "Home" && event.key !== "End") return;
            event.preventDefault();
            const next = event.key === "Home" ? 0 : event.key === "End" ? 3 : (index + offset + 4) % 4;
            layerButtons[next].click();
            layerButtons[next].focus();
        });
    }
    function select(label) {
        if (widget.value === label || widget.computedDisabled || widget.options.read_only) return;
        const previous = widget.value;
        node.graph?.beforeChange?.();
        node._llaiLayerResult = null;
        widget.options.setValue(label);
        widget.callback?.call(widget, label);
        applyNanoBanana3Widgets(node, Array.isArray(node.size) ? [...node.size] : null);
        node.onWidgetChanged?.(widget.name, label, previous, widget);
        node.graph?.afterChange?.();
        app.graph.setDirtyCanvas(true);
    }
    for (const [index, button] of buttons.entries()) {
        button.addEventListener("click", () => select(button.textContent));
        button.addEventListener("keydown", event => {
            const offset = { ArrowRight: 1, ArrowDown: 3, ArrowLeft: -1, ArrowUp: -3 }[event.key];
            if (offset === undefined && event.key !== "Home" && event.key !== "End") return;
            event.preventDefault();
            const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
                : (index + offset + buttons.length) % buttons.length;
            select(buttons[next].textContent);
            buttons[next].focus();
        });
    }
    for (const type of ["pointerdown", "mousedown", "click", "keydown", "wheel"]) {
        root.addEventListener(type, event => event.stopPropagation());
    }
    sync();
    syncWidth(widget);
    return widget;
}

function applyNanoBanana3Widgets(node, preferredSize) {
    if (node.comfyClass !== "LLGeminiNanoBanana3") return false;

    const modeW = ensureNanoBanana3ModeButtons(node);
    let changed = false;
    const apiBaseW = node.widgets?.find(w => w.name === "api_base");
    if (apiBaseW) {
        if (!sameValues(apiBaseW.options?.values, BANANA_FIXED_API_BASE)) {
            apiBaseW.options.values = BANANA_FIXED_API_BASE.slice();
            changed = true;
        }
        if (apiBaseW.value !== BANANA_FIXED_API_BASE[0]) {
            apiBaseW.value = BANANA_FIXED_API_BASE[0];
            changed = true;
        }
        if (isWidgetHidden(apiBaseW)) {
            showWidget(apiBaseW);
            changed = true;
        }
    }
    if (modeW) {
        if (modeW.label !== "功能模式") {
            modeW.label = "功能模式";
            changed = true;
        }
        if (!sameValues(modeW.options?.values, NANO_BANANA3_FEATURE_MODE_VALUES)) {
            modeW.options.values = NANO_BANANA3_FEATURE_MODE_VALUES.slice();
            changed = true;
        }
    }
    const mode = normalizeNanoBanana3Mode(modeW?.value);
    const modeLabel = NANO_BANANA3_FEATURE_MODE_LABELS[mode] || NANO_BANANA3_FEATURE_MODE_LABELS.standard;
    if (modeW && modeW.value !== modeLabel) {
        modeW.value = modeLabel;
        changed = true;
    }
    const config = NANO_BANANA3_FEATURE_CONFIG[mode] || NANO_BANANA3_FEATURE_CONFIG.standard;

    const layerCountW = node.widgets?.find(w => w.name === "layer_count");
    if (layerCountW && layerCountW.label !== "分层数量（含背景）") {
        layerCountW.label = "分层数量（含背景）";
        changed = true;
    }
    const countUI = modeW?._llaiModeButtons;
    if (countUI) {
        const showLayerRow = mode === "layer_decomposition" && !!layerCountW;
        if (countUI.layerRow.hidden === showLayerRow) {
            countUI.layerRow.hidden = !showLayerRow;
            changed = true;
        }
        for (const button of countUI.layerButtons) {
            const selected = Number(button.textContent) === Number(layerCountW?.value);
            button.setAttribute("aria-checked", String(selected));
            button.tabIndex = selected ? 0 : -1;
            button.style.background = selected ? "#254d6a" : "var(--comfy-input-bg,#292929)";
            button.style.borderColor = selected ? "#86bce5" : "var(--border-color,#555)";
            button.style.color = selected ? "#fff" : "var(--input-text,#ddd)";
        }
    }
    const status = modeW?._llaiModeButtons?.status;
    if (status) {
        const result = node._llaiLayerResult;
        const showStatus = mode === "layer_decomposition" && !!result
            && (!layerCountW || Number(layerCountW.value) === result.requested);
        const text = showStatus ? (result.matched
            ? `分层完成：${result.actual} / ${result.requested} 层`
            : `层数不符：要求 ${result.requested} 层，实际 ${result.actual} 层`) : "";
        if (status.hidden === showStatus || status.textContent !== text) {
            status.hidden = !showStatus;
            status.textContent = text;
            status.title = showStatus ? result.message : "";
            status.style.color = result?.matched ? "#99d6b7" : "#f0bf77";
            changed = true;
        }
    }

    const promptW = node.widgets?.find(w => w.name === "prompt");
    if (promptW?.inputEl && !promptW._llaiPromptMinHeight) {
        promptW._llaiDefaultPlaceholder = promptW.inputEl.placeholder ?? "";
        const originalMinHeight = promptW.options.getMinHeight;
        // Extra controls in standard mode must not consume the text area's minimum height.
        promptW.options.getMinHeight = function () {
            return Math.max(140, Number(originalMinHeight?.call(this)) || 0);
        };
        promptW._llaiPromptMinHeight = true;
        changed = true;
    }
    if (promptW?.inputEl) {
        const placeholder = mode === "layer_decomposition"
            ? "请输入需要分层的内容，比如：分5层..."
            : mode === "object_segmentation"
                ? "请输入需要抠图的元素，比如：提取图片里的人物主体..."
                : mode === "search_grounded"
                    ? "请输入需要联网生图的内容，比如：根据今天上海市天气生成一张天气出行海报..."
                    : promptW._llaiDefaultPlaceholder;
        if (promptW.inputEl.placeholder !== placeholder) promptW.inputEl.placeholder = placeholder;
    }

    const ratioW = node.widgets?.find(w => w.name === "ratio");
    if (ratioW) {
        if (!sameValues(ratioW.options?.values, NANO_BANANA3_RATIOS)) {
            ratioW.options.values = NANO_BANANA3_RATIOS.slice();
            changed = true;
        }
        if (!NANO_BANANA3_RATIOS.includes(ratioW.value)) {
            ratioW.value = "1:1";
            changed = true;
        }
    }

    const sizeW = node.widgets?.find(w => w.name === "size");
    if (sizeW) {
        const values = config.sizeValues || NANO_BANANA3_SIZES;
        const defaultSize = config.defaultSize || "2K";
        if (!sameValues(sizeW.options?.values, values)) {
            sizeW.options.values = values.slice();
            changed = true;
        }
        if (!values.includes(sizeW.value)) {
            sizeW.value = values.includes(defaultSize) ? defaultSize : values[0];
            changed = true;
        }
    }

    for (const [name, value] of Object.entries(config.forced || {})) {
        changed = setWidgetValue(node, name, value) || changed;
    }

    const showCustomSize = !!config.allowCustomSize && sizeW?.value === NANO_BANANA3_CUSTOM_SIZE;
    const visibility = {
        prompt: config.showPrompt,
        ratio: config.showRatio,
        size: config.showSize,
        custom_width: showCustomSize,
        custom_height: showCustomSize,
        thinking_level: config.showThinking,
        background: config.showBackground,
        output_format: config.showOutputFormat,
        use_search: config.showSearch,
        search_type: false,
        layer_count: mode === "layer_decomposition" && !countUI,
    };
    for (const [name, shouldShow] of Object.entries(visibility)) {
        const widget = node.widgets?.find(w => w.name === name);
        if (!widget) continue;
        if (shouldShow && isWidgetHidden(widget)) {
            showWidget(widget);
            changed = true;
        }
        if (!shouldShow && !isWidgetHidden(widget)) {
            hideWidget(widget);
            changed = true;
        }
    }

    // Older workflows may still carry the retired mask input.
    const maskInput = node.inputs?.find(input => input.name === "mask");
    if (maskInput && !maskInput._hidden) {
        maskInput._hidden = true;
        maskInput.type = -1;
        changed = true;
    }

    if (changed) {
        preserveNodeSize(node, preferredSize);
        app.graph.setDirtyCanvas(true);
    }
    return changed;
}

function applyPlatformOnlyWidgets(node, platform) {
    const showGptOnly = ["gpt-image2", "gpt-image2.5"].includes(platform);
    let changed = false;

    for (const name of ["quality", "moderation"]) {
        const widget = node.widgets?.find(w => w.name === name);
        if (!widget) continue;
        const shouldShow = showGptOnly
            && !(node.comfyClass === "RelayGPTImage2Generator" && name === "moderation");

        if (shouldShow && isWidgetHidden(widget)) {
            showWidget(widget);
            changed = true;
        }
        if (!shouldShow && !isWidgetHidden(widget)) {
            hideWidget(widget);
            changed = true;
        }
    }

    return changed;
}

function setWidgetValue(node, name, value) {
    const widget = node.widgets?.find(w => w.name === name);
    if (!widget || widget.value === value) return false;
    if (widget.options?.values && !widget.options.values.includes(value)) return false;
    widget.value = value;
    return true;
}

function applyPlatform(node, platform, preferredSize, options = {}) {
    const resetDefaults = !!options.resetDefaults;
    const maxImg = ["gpt-image2", "gpt-image2.5"].includes(platform)
        ? GPT_IMAGE2_MAX_IMAGES
        : (platform === "banana-2" ? FLASH_MAX_IMAGES : PRO_MAX_IMAGES);
    const isBananaNode = node.comfyClass === "RelayBanana2ImageGenerator";
    const modelW = node.widgets?.find(w => w.name === "model");
    let changed = false;

    changed = applyPlatformOnlyWidgets(node, platform) || changed;

    for (const input of node.inputs || []) {
        const m = input.name.match(/^image(\d+)$/);
        if (!m) continue;
        const idx = parseInt(m[1], 10);
        const shouldHide = idx > maxImg;

        if (shouldHide && !input._hidden) {
            if (input.link) {
                const linkInfo = app.graph.links[input.link];
                if (linkInfo) {
                    const srcNode = app.graph.getNodeById(linkInfo.origin_id);
                    if (srcNode) srcNode.disconnectOutput(linkInfo.origin_slot);
                }
            }
            input._hidden = true;
            input._origType = input.type;
            input.type = -1;
            changed = true;
        }
        if (!shouldHide && input._hidden) {
            input._hidden = false;
            input.type = input._origType || "IMAGE";
            changed = true;
        }
    }

    // 先定模型（香蕉节点始终展示平台全部香蕉模型），再按该模型的能力排 ratio / size
    if (modelW) {
        // 香蕉节点不做家族过滤：模型下拉始终是完整清单，平台只作快捷切换
        const values = isBananaNode ? BANANA_MODEL_IDS : MODEL_VALUES_BY_PLATFORM[platform];
        const desired = isBananaNode ? null : MODEL_BY_PLATFORM[platform];
        if (values && !sameValues(modelW.options?.values, values)) {
            modelW.options.values = values;
            changed = true;
        }
        if (values && !values.includes(modelW.value)) {
            modelW.value = isBananaNode
                ? (BANANA_PLATFORM_DEFAULT_MODEL[platform] || values[0])
                : values[0];
            changed = true;
        } else if (desired && node.comfyClass !== "LLGPTImage25Generator" && modelW.value !== desired) {
            modelW.value = desired;
            changed = true;
        }
    }

    // 香蕉节点：画幅/分辨率由"具体模型"决定，而不是只看平台
    const bananaProfile = isBananaNode
        ? (BANANA_MODEL_PROFILES[modelW?.value] || BANANA_MODEL_PROFILES[BANANA_MODEL_IDS[0]])
        : null;

    const ratioW = node.widgets?.find(w => w.name === "ratio");
    if (ratioW) {
        const values = bananaProfile
            ? bananaProfile.ratios
            : (IMAGE_RATIOS_BY_PLATFORM[platform] || IMAGE_RATIOS_BASE);
        if (!sameValues(ratioW.options?.values, values)) {
            ratioW.options.values = values;
            changed = true;
        }
        if (!values.includes(ratioW.value)) {
            // 香蕉系回落到 1:1；其它平台保持原来的首项（如 gpt-image2 的 auto）
            ratioW.value = bananaProfile
                ? (values.includes("1:1") ? "1:1" : values[0])
                : values[0];
            changed = true;
        }
    }

    const qualityW = node.widgets?.find(w => w.name === "quality");
    if (qualityW && platform === "gpt-image2.5") {
        const values = (modelW?.value || "").endsWith("-c")
            ? GPT_IMAGE25_C_QUALITIES
            : GPT_IMAGE25_QUALITIES;
        if (!sameValues(qualityW.options?.values, values)) {
            qualityW.options.values = values;
            changed = true;
        }
        if (!values.includes(qualityW.value)) {
            qualityW.value = "medium";
            changed = true;
        }
    }

    const sizeW = node.widgets?.find(w => w.name === "size");
    if (sizeW) {
        const isGpt = ["gpt-image2", "gpt-image2.5"].includes(platform);
        const values = bananaProfile
            ? bananaProfile.sizes
            : (isGpt ? GPT_IMAGE2_SIZES : DEFAULT_IMAGE_SIZES);
        // 各平台的默认档位：gpt-image2 / banana 系默认 2K；只支持 1K 的模型回落 1K
        const defaultSize = values.includes("2K") ? "2K" : values[0];
        const listChanged = !sameValues(sizeW.options?.values, values);
        if (listChanged) {
            sizeW.options.values = values;
            changed = true;
        }
        // 列表变了（例如切换到只出 1K 的 Lite）或当前值不在新列表里，都回落默认档位；
        // 能力相同的模型之间切换列表不变，用户手选的 1K / 2K / 4K 会被保留
        if (listChanged || !values.includes(sizeW.value)) {
            if (sizeW.value !== defaultSize) {
                sizeW.value = defaultSize;
                changed = true;
            }
        }
    }

    if (resetDefaults && platform === "gpt-image2") {
        changed = setWidgetValue(node, "size", GPT_IMAGE2_DEFAULTS.size) || changed;
        changed = setWidgetValue(node, "quality", GPT_IMAGE2_DEFAULTS.quality) || changed;
        changed = setWidgetValue(node, "moderation", GPT_IMAGE2_DEFAULTS.moderation) || changed;
    }

    if (changed) {
        preserveNodeSize(node, preferredSize);
        app.graph.setDirtyCanvas(true);
    }
}

function applyBananaPlatformModel(node, platform, preferredSize) {
    // 香蕉节点的模型下拉始终是完整清单；切换平台时仅当当前模型不属于
    // 该平台的家族，才跳到该平台的默认模型（比如 2.1 → Pro 默认）。
    const family = BANANA_MODELS_BY_PLATFORM[platform] || BANANA_MODEL_IDS;
    const modelWidget = node.widgets?.find(w => w.name === "model");
    if (modelWidget) {
        modelWidget.options.values = BANANA_MODEL_IDS;
        if (!family.includes(modelWidget.value)) {
            modelWidget.value = BANANA_PLATFORM_DEFAULT_MODEL[platform] || family[0];
        }
    }
    applyPlatform(node, platform, preferredSize);
}

app.registerExtension({
    name: "RelayAPI.ImageGenerator",

    async nodeCreated(node) {
        const isImageNode = [
            "RelayImageGenerator",
            "RelayGPTImage2Generator",
            "RelayBanana2ImageGenerator",
            "LLGeminiNanoBanana3",
            "LLGPTImage25Generator",
        ].includes(node.comfyClass);
        if (!isImageNode) return;

        await new Promise(r => setTimeout(r, 200));

        const initialPlatform = getPlatformFromSource(node);
        node._lastPlatform = initialPlatform;
        node._lastHasImage = hasImageConnected(node);
        const initialPreferredSize = Array.isArray(node.size) ? [...node.size] : null;
        applyPlatform(node, initialPlatform, initialPreferredSize);
        applyDeprecatedWidgets(node, initialPreferredSize);
        applyFixedImage25Widgets(node, initialPreferredSize);
        applyBananaOnlyWidgets(node, initialPreferredSize);
        applyNanoBanana3Widgets(node, initialPreferredSize);

        if (node.comfyClass !== "RelayImageGenerator") {
            const apiBaseW = node.widgets?.find(w => w.name === "api_base");
            // Keep the API base visible so users can choose between the LLAI relay sites.
            // The Volcengine/Ark node is separate and is not handled by this extension.
            if (apiBaseW && node.comfyClass !== "RelayGPTImage2Generator" && node.comfyClass !== "RelayBanana2ImageGenerator" && node.comfyClass !== "LLGeminiNanoBanana3" && node.comfyClass !== "LLGPTImage25Generator") {
                hideWidget(apiBaseW);
            }
            const formatW = node.widgets?.find(w => w.name === "api_format");
            if (formatW) {
                formatW.options.values = [node.comfyClass === "RelayBanana2ImageGenerator" || node.comfyClass === "LLGeminiNanoBanana3" ? "v1beta/models" : "v1/images"];
                formatW.value = formatW.options.values[0];
            }
            const modelW = node.widgets?.find(w => w.name === "model");
            if (modelW && node.comfyClass === "LLGPTImage25Generator") {
                const originalModelCb = modelW.callback;
                modelW.callback = function (value) {
                    if (originalModelCb) originalModelCb.call(this, value);
                    const preferredSize = Array.isArray(node.size) ? [...node.size] : null;
                    applyPlatform(node, "gpt-image2.5", preferredSize);
                    app.graph.setDirtyCanvas(true);
                };
            }
            if (modelW && node.comfyClass === "RelayBanana2ImageGenerator") {
                // 换模型就按该模型的能力重排 ratio / size（Lite 只有 1K 等）
                const originalModelCb = modelW.callback;
                modelW.callback = function (value) {
                    if (originalModelCb) originalModelCb.call(this, value);
                    const preferredSize = Array.isArray(node.size) ? [...node.size] : null;
                    const platformW = node.widgets?.find(w => w.name === "platform");
                    applyPlatform(node, platformW?.value || "banana-2", preferredSize);
                    app.graph.setDirtyCanvas(true);
                };
            }
            const platformW = node.widgets?.find(w => w.name === "platform");
            if (platformW && node.comfyClass === "RelayBanana2ImageGenerator") {
                const originalPlatformCb = platformW.callback;
                platformW.callback = function (value) {
                    if (originalPlatformCb) originalPlatformCb.call(this, value);
                    const preferredSize = Array.isArray(node.size) ? [...node.size] : null;
                    node._lastPlatform = value;
                    applyBananaPlatformModel(node, value, preferredSize);
                    app.graph.setDirtyCanvas(true);
                };
            }
            const featureModeW = node.widgets?.find(w => w.name === "feature_mode");
            if (featureModeW && node.comfyClass === "LLGeminiNanoBanana3") {
                const originalFeatureModeCb = featureModeW.callback;
                featureModeW.callback = function (value) {
                    if (originalFeatureModeCb) originalFeatureModeCb.call(this, value);
                    const preferredSize = Array.isArray(node.size) ? [...node.size] : null;
                    applyNanoBanana3Widgets(node, preferredSize);
                    app.graph.setDirtyCanvas(true);
                };
            }
            if (node.comfyClass === "LLGeminiNanoBanana3") {
                const originalExecuted = node.onExecuted;
                node.onExecuted = function (message) {
                    originalExecuted?.apply(this, arguments);
                    this._llaiLayerResult = message?.llai_layer_count?.[0] || null;
                    applyNanoBanana3Widgets(this, Array.isArray(this.size) ? [...this.size] : null);
                };
                for (const widgetName of ["size", "use_search", "layer_count"]) {
                    const modeSensitiveW = node.widgets?.find(w => w.name === widgetName);
                    if (!modeSensitiveW) continue;
                    const originalModeSensitiveCb = modeSensitiveW.callback;
                    modeSensitiveW.callback = function (value) {
                        if (originalModeSensitiveCb) originalModeSensitiveCb.call(this, value);
                        if (widgetName === "layer_count") node._llaiLayerResult = null;
                        const preferredSize = Array.isArray(node.size) ? [...node.size] : null;
                        applyNanoBanana3Widgets(node, preferredSize);
                        app.graph.setDirtyCanvas(true);
                    };
                }
            }
            const apikeyW = node.widgets?.find(w => w.name === "apikey");
            if (apikeyW?.inputEl) {
                apikeyW.inputEl.type = "text";
                apikeyW.inputEl.autocomplete = "off";
                apikeyW.inputEl.spellcheck = false;
            }
            preserveNodeSize(node, initialPreferredSize);
        }

        setInterval(() => {
            const preferredSize = Array.isArray(node.size) ? [...node.size] : null;
            const plat = getPlatformFromSource(node);
            if (plat !== node._lastPlatform) {
                const prevPlat = node._lastPlatform;
                node._lastPlatform = plat;
                applyPlatform(node, plat, preferredSize);

                // prevPlat === null 代表是节点刚加载时的首次同步（不是用户手动切换），
                // 这种情况下必须尊重工作流里保存的 size，不做任何调整。
                // 只有真正的"用户切平台"才把 banana-pro ↔ banana-2 的 1K 自动升到 2K。
                // （gpt-image2 ↔ banana 之间的切换由 applyPlatform 里列表变更逻辑负责）
            }

            applyFixedImage25Widgets(node, preferredSize);
            applyBananaOnlyWidgets(node, preferredSize);
            applyNanoBanana3Widgets(node, preferredSize);

            const hasImg = hasImageConnected(node);
            if (hasImg !== node._lastHasImage) {
                node._lastHasImage = hasImg;
                applyDeprecatedWidgets(node, preferredSize);
                const ratioW = node.widgets?.find(w => w.name === "ratio");
                if (ratioW) {
                    // 接了参考图默认切 auto（按原图比例出），没接则回 1:1
                    const target = hasImg ? "auto" : "1:1";
                    if (ratioW.options.values.includes(target) && ratioW.value !== target) {
                        ratioW.value = target;
                        preserveNodeSize(node, preferredSize);
                        app.graph.setDirtyCanvas(true);
                    }
                }
            }
        }, 500);
    },
});
