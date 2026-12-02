import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// Direct LLAI nodes use the same API contract on these two relay sites.
// Keep the Volcengine/Ark node untouched: it has its own endpoint and key format.
const LLAI_BASE_OPTIONS = [
    "https://api.llaiapi.host",
    "https://cn.llai.xin",
];

const EXCLUDED_CLASSES = new Set([
    "LLGPTImage26Generator",
    "LLDoubaoSeedance2",
    "LLQuerenGrok",
    "LLVeo31",
    "LLViduQ3",
    "LLVolcengineSeedream",
    "RelayVideoGenerator",
    "RelayGrokVideo",
    "RelayGrokImagineVideo",
]);

const GROK_CLASSES = new Set(["RelayVideoGenerator", "RelayGrokVideo", "RelayGrokImagineVideo"]);
const GROK_BASES = ["https://cn.llai.xin/", "https://api.llaiapi.host/"];

app.registerExtension({
    name: "LLAI.ApiBaseSelector",

    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!GROK_CLASSES.has(nodeData.name)) return;
        const configure = nodeType.prototype.configure;
        nodeType.prototype.configure = function (info) {
            if (Array.isArray(info.widgets_values)) {
                const values = [...info.widgets_values];
                // Older Grok workflows stored the hidden address before model.
                if (nodeData.name !== "RelayGrokImagineVideo" && /^https?:\/\//.test(values[3])) {
                    values.push(values.splice(3, 1)[0]);
                }
                const last = values.length - 1;
                if (typeof values[last] === "string" && /^https?:\/\//.test(values[last])) {
                    const base = values[last].replace(/\/+$/, "") + "/";
                    values[last] = GROK_BASES.includes(base) ? base : GROK_BASES[0];
                }
                info = { ...info, widgets_values: values };
            }
            return configure.apply(this, [info, ...Array.from(arguments).slice(1)]);
        };
    },

    async nodeCreated(node) {
        if (EXCLUDED_CLASSES.has(node.comfyClass)) return;

        const apiBaseWidget = node.widgets?.find(widget => widget.name === "api_base");
        if (!apiBaseWidget || apiBaseWidget.hidden || apiBaseWidget.type === "hidden") return;

        await new Promise(resolve => setTimeout(resolve, 100));

        let values = [...LLAI_BASE_OPTIONS];
        try {
            const response = await api.fetchApi("/relayapi/api_bases");
            if (response.ok) {
                const bases = await response.json();
                if (Array.isArray(bases)) {
                    values = bases.filter(base => typeof base === "string" && base.trim());
                }
            }
        } catch (error) {
            console.warn("[LLAI] API 地址列表加载失败，使用默认地址列表", error);
        }

        for (const base of LLAI_BASE_OPTIONS) {
            if (!values.includes(base)) values.unshift(base);
        }

        const currentValue = String(apiBaseWidget.value || "").replace(/\/+$/, "");
        apiBaseWidget.type = "combo";
        apiBaseWidget.options = apiBaseWidget.options || {};
        apiBaseWidget.options.values = values;
        apiBaseWidget.value = values.includes(currentValue) ? currentValue : values[0];
        app.graph.setDirtyCanvas(true);
    },
});
