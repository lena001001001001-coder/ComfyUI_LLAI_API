// Regression test for the LL-Banana-image model/ratio/size wiring.
// Loads the real js/relay_image_generator.js with a stubbed ComfyUI `app`.
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const source = fs.readFileSync(new URL("../js/relay_image_generator.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "")
    .replace(/app\.registerExtension\(\{[\s\S]*$/, "");
const sandbox = {
    app: { graph: { links: {}, getNodeById: () => null, setDirtyCanvas: () => {} } },
    console,
    setTimeout: (fn) => fn(),
    requestAnimationFrame: (fn) => fn(),
    module: { exports: {} },
};
sandbox.globalThis = sandbox;
vm.runInNewContext(
    `${source}\nmodule.exports = { applyPlatform, applyBananaPlatformModel, applyBananaOnlyWidgets, applyNanoBanana3Widgets, BANANA_MODEL_PROFILES, BANANA_MODEL_IDS };`,
    sandbox,
);
const {
    applyPlatform,
    applyBananaPlatformModel,
    applyBananaOnlyWidgets,
    applyNanoBanana3Widgets,
    BANANA_MODEL_PROFILES,
    BANANA_MODEL_IDS,
} = sandbox.module.exports;

// Arrays created inside the vm realm have a different prototype, so compare as JSON
const list = (value) => JSON.parse(JSON.stringify(value));
const is = (actual, expected, label) => assert.equal(JSON.stringify(list(actual)), JSON.stringify(list(expected)), label);

function makeNode({ comfyClass = "RelayBanana2ImageGenerator", platform, model, ratio, size, ratioValues, sizeValues }) {
    const w = (name, value, values) => ({ name, value, options: { values }, type: "combo" });
    return {
        comfyClass,
        widgets: [
            w("task_type", "image", ["image"]),
            w("platform", platform, ["banana-2", "banana-pro"]),
            w("api_format", "v1beta/models", ["v1beta/models"]),
            w("api_base", "https://api.llaiapi.host", ["https://api.llaiapi.host", "https://cn.llai.xin"]),
            w("model", model, [model]),
            w("ratio", ratio, ratioValues || ["auto"]),
            w("size", size, sizeValues || ["2K"]),
        ],
        inputs: [],
        size: [320, 420],
        computeSize: () => [300, 400],
        setSize() {},
    };
}
const widget = (node, name) => node.widgets.find((w) => w.name === name);
const bananaSizes = ["1K", "2K", "4K"];
const wide241 = BANANA_MODEL_PROFILES["gemini-nano-banana-2.1"];

// 模型清单覆盖平台全部 7 款香蕉模型，且前端下拉始终是完整清单
is(BANANA_MODEL_IDS, [
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-3.1-flash-lite-image",
    "gemini-3-pro-image",
    "gemini-3-pro-image-preview",
    "gemini-2.5-flash-image",
], "model ids");

// 默认模型是 2.1（模型值缺失/非法时回落到它）
const nodeDefault = makeNode({ platform: "banana-2", model: "unknown-model", ratio: "1:1", size: "2K" });
applyPlatform(nodeDefault, "banana-2", null);
assert.equal(widget(nodeDefault, "model").value, "gemini-nano-banana-2.1");

// 旧工作流里的 9:21 非法画幅要被收敛，模型与尺寸保留
let node = makeNode({ platform: "banana-2", model: "gemini-nano-banana-2.1", ratio: "9:21", size: "2K" });
applyPlatform(node, "banana-2", null);
is(widget(node, "model").options.values, BANANA_MODEL_IDS);
assert.equal(widget(node, "ratio").options.values.length, 15);
assert.equal(widget(node, "ratio").value, "1:1");
is(widget(node, "size").options.values, bananaSizes);
assert.equal(widget(node, "size").value, "2K");

// Lite 只出 1K：4K 选不中，极端画幅仍可用
node = makeNode({ platform: "banana-2", model: "gemini-3.1-flash-lite-image", ratio: "1:8", size: "4K" });
applyPlatform(node, "banana-2", null);
is(widget(node, "size").options.values, ["1K"]);
assert.equal(widget(node, "size").value, "1K");
assert.equal(widget(node, "ratio").value, "1:8");

// 切到 banana-pro：不属于新家族的模型跳到 Pro 默认，极端画幅移除，4K 保留
node = makeNode({
    platform: "banana-2", model: "gemini-nano-banana-2.1", ratio: "1:8", size: "4K",
    ratioValues: wide241.ratios, sizeValues: bananaSizes,
});
applyBananaPlatformModel(node, "banana-pro", null);
assert.equal(widget(node, "model").value, "gemini-3-pro-image");
is(widget(node, "model").options.values, BANANA_MODEL_IDS);
is(widget(node, "ratio").options.values, BANANA_MODEL_PROFILES["gemini-3-pro-image"].ratios);
assert.equal(widget(node, "ratio").value, "1:1");
assert.equal(widget(node, "size").value, "4K");

// 平台是香蕉-pro 但手动选了 2.1：保留 2.1 并按其能力给画幅
node = makeNode({
    platform: "banana-pro", model: "gemini-nano-banana-2.1", ratio: "21:9", size: "2K",
    ratioValues: wide241.ratios, sizeValues: bananaSizes,
});
applyPlatform(node, "banana-pro", null);
assert.equal(widget(node, "model").value, "gemini-nano-banana-2.1");
assert.equal(widget(node, "ratio").value, "21:9");

// 2.1 的 1:8 + 4K 组合合法，列表不变时保留用户选择
node = makeNode({
    platform: "banana-2", model: "gemini-nano-banana-2.1", ratio: "1:8", size: "4K",
    ratioValues: wide241.ratios, sizeValues: bananaSizes,
});
applyBananaPlatformModel(node, "banana-2", null);
assert.equal(widget(node, "model").value, "gemini-nano-banana-2.1");
assert.equal(widget(node, "ratio").value, "1:8");
assert.equal(widget(node, "size").value, "4K");

// 非香蕉节点行为不变
node = makeNode({ comfyClass: "RelayGPTImage2Generator", platform: "banana-2", model: "gpt-image-2", ratio: "1:3", size: "2K" });
applyPlatform(node, "gpt-image2", null);
assert.equal(widget(node, "model").value, "gpt-image-2");
assert.equal(widget(node, "ratio").value, "1:3");

// 香蕉节点隐藏 task_type / platform / api_format / api_base 行：字段与值保留，其它控件仍可见
node = makeNode({ platform: "banana-2", model: "gemini-nano-banana-2.1", ratio: "1:1", size: "2K" });
assert.equal(applyBananaOnlyWidgets(node, null), true);
for (const name of ["task_type", "platform", "api_format", "api_base"]) {
    assert.equal(widget(node, name).hidden, true, `${name} hidden`);
    assert.equal(widget(node, name).type, "hidden", `${name} type`);
}
assert.equal(widget(node, "task_type").value, "image");
assert.equal(widget(node, "platform").value, "banana-2");
assert.equal(widget(node, "api_format").value, "v1beta/models");
assert.deepEqual(Array.from(widget(node, "platform").computeSize()), [0, 0]);
// api_base 只剩 cn.llai.xin，旧地址被纠正
assert.deepEqual(list(widget(node, "api_base").options.values), ["https://cn.llai.xin"]);
assert.equal(widget(node, "api_base").value, "https://cn.llai.xin");
assert.notEqual(widget(node, "model").type, "hidden");
assert.notEqual(widget(node, "ratio").type, "hidden");
assert.notEqual(widget(node, "size").type, "hidden");
// 重复调用不再改动（幂等）
assert.equal(applyBananaOnlyWidgets(node, null), false);

// 非香蕉节点不会被隐藏
node = makeNode({ comfyClass: "RelayGPTImage2Generator", platform: "banana-2", model: "gpt-image-2", ratio: "1:1", size: "2K" });
assert.equal(applyBananaOnlyWidgets(node, null), false);
for (const name of ["task_type", "platform", "api_format", "api_base"]) {
    assert.notEqual(widget(node, name).type, "hidden", `${name} visible`);
}

const nanoModes = ["生图", "图像分层", "抠图", "联网生成", "图像放大"];
function makeNanoNode(mode) {
    const w = (name, value) => ({ name, value, type: "combo", options: { values: [] } });
    return {
        comfyClass: "LLGeminiNanoBanana3",
        widgets: Object.entries({
            feature_mode: mode, prompt: "poster", ratio: "16:9", size: "8K",
            custom_width: 1024, custom_height: 1024, thinking_level: "high",
            background: "auto", output_format: "auto", use_search: false, search_type: "网页搜索",
        }).map(([name, value]) => w(name, value)),
        inputs: [{ name: "image1", type: "IMAGE" }, { name: "mask", type: "IMAGE" }],
        size: [320, 420], computeSize: () => [300, 400], setSize() {},
    };
}
for (const mode of nanoModes) {
    node = makeNanoNode(mode);
    // Forced settings use real combo choices.
    widget(node, "background").options.values = ["auto", "transparent", "opaque"];
    widget(node, "output_format").options.values = ["auto", "png", "jpeg"];
    delete widget(node, "use_search").options.values;
    applyNanoBanana3Widgets(node, null);
    is(widget(node, "feature_mode").options.values, nanoModes, "remaining nano modes");
    assert.equal(widget(node, "feature_mode").value, mode);
    assert.equal(node.inputs[1]._hidden, true, "legacy mask stays hidden");
    assert.equal(node.inputs[0].type, "IMAGE");
    assert.equal(widget(node, "size").value, "8K");
    assert.equal(widget(node, "search_type").hidden, true);
    assert.equal(widget(node, "search_type").value, "网页搜索");
    assert.equal(widget(node, "prompt").hidden === true, mode === "图像放大");
    if (["图像分层", "抠图", "图像放大"].includes(mode)) {
        assert.equal(widget(node, "output_format").value, "png");
    }
    if (["抠图"].includes(mode)) {
        assert.equal(widget(node, "background").value, "transparent");
    }
    if (mode === "联网生成") {
        assert.equal(widget(node, "use_search").value, true);
        assert.equal(widget(node, "search_type").hidden, true);
    }
}
for (const legacy of ["对象分割", "object_segmentation"]) {
    node = makeNanoNode(legacy);
    widget(node, "background").options.values = ["auto", "transparent", "opaque"];
    widget(node, "output_format").options.values = ["auto", "png", "jpeg"];
    applyNanoBanana3Widgets(node, null);
    assert.equal(widget(node, "feature_mode").value, "抠图");
    assert.equal(widget(node, "background").value, "transparent");
    assert.equal(widget(node, "output_format").value, "png");
    assert.equal(applyNanoBanana3Widgets(node, null), false);
}
for (const retired of ["SVG图层", "svg_layering", "遮罩编辑", "binary_mask_edit"]) {
    node = makeNanoNode(retired);
    applyNanoBanana3Widgets(node, null);
    assert.equal(widget(node, "feature_mode").value, "生图");
    assert.equal(applyNanoBanana3Widgets(node, null), false, "migration is idempotent");
}
node = makeNanoNode("生图");
widget(node, "size").value = "自定义尺寸";
applyNanoBanana3Widgets(node, null);
assert.notEqual(widget(node, "custom_width").hidden, true);
assert.notEqual(widget(node, "custom_height").hidden, true);

for (const mode of nanoModes) {
    for (const useSearch of [false, true]) {
        for (const searchType of ["网页搜索", "图片搜索", "网页+图片"]) {
            node = makeNanoNode(mode);
            widget(node, "use_search").value = useSearch;
            delete widget(node, "use_search").options.values;
            widget(node, "search_type").value = searchType;
            applyNanoBanana3Widgets(node, null);
            assert.equal(widget(node, "search_type").hidden, true);
            assert.equal(widget(node, "search_type").value, searchType, "keep saved search settings");
        }
    }
}

console.log("banana image ui: all assertions passed");
