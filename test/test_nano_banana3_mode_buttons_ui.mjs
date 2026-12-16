import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

class Element {
    constructor(tag) {
        this.tag = tag;
        this.style = {};
        this.children = [];
        this.attributes = {};
        this.listeners = {};
    }
    append(...children) { this.children.push(...children); }
    setAttribute(name, value) { this.attributes[name] = value; }
    addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
    focus() { this.focused = true; }
    click() { this.fire("click"); }
    fire(name, key) {
        const event = { key, preventDefault() { this.prevented = true; }, stopPropagation() { this.stopped = true; } };
        for (const fn of this.listeners[name] || []) fn(event);
        return event;
    }
}

let extension;
const source = fs.readFileSync(new URL("../js/relay_image_generator.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "");
const graph = { links: {}, getNodeById: () => null, setDirtyCanvas() {}, beforeChange() {}, afterChange() {} };
vm.runInNewContext(source, {
    app: { graph, registerExtension: value => { extension = value; } },
    document: { createElement: tag => new Element(tag) },
    console, setTimeout: fn => fn(), setInterval() {}, requestAnimationFrame: fn => fn(),
});

const modes = ["生图", "图像分层", "抠图", "联网生成", "图像放大"];
class Node {
    constructor(mode = "生图", comfyClass = "LLGeminiNanoBanana3") {
        this.comfyClass = comfyClass;
        this.size = [320, 700];
        this.graph = graph;
        this.inputs = [];
        this.changes = [];
        const values = {
            apikey: "", prompt: "poster", feature_mode: mode, ratio: "16:9", size: "8K", api_base: "https://cn.llai.xin",
            custom_width: 1024, custom_height: 1024, thinking_level: "high",
            background: "auto", output_format: "auto", response_format: "url", use_search: false,
            search_type: "网页搜索", timeout: 900, layer_count: 4,
        };
        this.widgets = Object.entries(values).map(([name, value]) => ({ name, value, type: "combo", options: {} }));
        this.find("prompt").type = "customtext";
        this.find("prompt").inputEl = new Element("textarea");
        this.find("prompt").inputEl.placeholder = "prompt";
        this.find("prompt").options.getMinHeight = () => 50;
        this.find("background").options.values = ["auto", "transparent", "opaque"];
        this.find("output_format").options.values = ["auto", "png", "jpeg"];
    }
    find(name) { return this.widgets.find(w => w.name === name); }
    computeSize() { return [240, 600]; }
    setSize(size) { this.size = size; }
    onWidgetChanged(...args) { this.changes.push(args); }
    addDOMWidget(name, type, element, options) {
        const widget = { name, type, element, options };
        Object.defineProperty(widget, "value", {
            get: () => options.getValue(),
            set(value) { options.setValue(value); this.callback?.(this.value); },
        });
        this.widgets.push(widget);
        return widget;
    }
}

const node = new Node();
const originalNames = node.widgets.map(w => w.name);
let callbacks = 0;
node.find("feature_mode").callback = () => { callbacks++; };
await extension.nodeCreated(node);
const modeWidget = node.find("feature_mode");
const { root, buttons } = modeWidget._llaiModeButtons;
assert.deepEqual(node.widgets.map(w => w.name), originalNames, "replace combo without shifting widget indices");
assert.equal(modeWidget.type, "LLAI_NANO_BANANA3_MODES");
assert.equal(modeWidget.options.serialize, true);
assert.equal(modeWidget.options.hideOnZoom, false);
assert.equal(modeWidget.options.getMinHeight(), modeWidget.options.getMaxHeight());
assert.equal(root.attributes.role, "radiogroup");
assert.notEqual(node.find("api_base").hidden, true, "keep the fixed API base visible at the bottom");
assert.deepEqual(Array.from(node.find("api_base").options.values), ["https://cn.llai.xin"]);
assert.deepEqual(Array.from(buttons, b => b.textContent), modes);
const checked = () => Array.from(buttons).filter(b => b.attributes["aria-checked"] === "true");
assert.equal(checked().length, 1);
assert.equal(checked()[0].textContent, "生图");
const promptMinHeight = node.find("prompt").options.getMinHeight;
assert.equal(promptMinHeight(), 140);
assert.equal(node.find("prompt").options.getMaxHeight, undefined, "keep the prompt resizable");

for (const mode of modes.slice(1).concat(modes[0])) {
    const button = buttons.find(b => b.textContent === mode);
    const before = callbacks;
    button.fire("click");
    assert.equal(modeWidget.value, mode);
    assert.equal(modeWidget._llaiModeButtons.layerRow.hidden, mode !== "图像分层");
    assert.equal(node.find("layer_count").hidden, true, "save the numeric widget without displaying a duplicate row");
    assert.equal(callbacks, before + 1, "invoke the original change callback once");
    assert.equal(checked().length, 1);
    assert.equal(checked()[0], button);
    assert.equal(node.widgets[2].value, mode, "preserve serialized mode position");
    assert.equal(node.find("search_type").hidden, true);
    assert.equal(node.find("search_type").value, "网页搜索");
    assert.equal(node.changes.at(-1)[0], "feature_mode");
    assert.equal(node.find("prompt").options.getMinHeight, promptMinHeight, "install sizing once");
    assert.equal(node.find("prompt").options.getMinHeight(), 140);
    assert.equal(node.find("prompt").value, "poster", "keep prompt content when switching modes");
    assert.equal(node.find("prompt").inputEl.placeholder, mode === "图像分层"
        ? "请输入需要分层的内容，比如：分5层..."
        : mode === "抠图" ? "请输入需要抠图的元素，比如：提取图片里的人物主体..."
        : mode === "联网生成" ? "请输入需要联网生图的内容，比如：根据今天上海市天气生成一张天气出行海报..." : "prompt");
    if (["抠图"].includes(mode)) {
        assert.equal(node.find("background").value, "transparent");
        assert.equal(node.find("output_format").value, "png");
    }
    if (mode === "图像放大") {
        assert.equal(node.find("prompt").hidden, true);
        assert.equal(node.find("ratio").hidden, true);
        assert.deepEqual(Array.from(node.find("size").options.values), ["2K", "4K", "8K"]);
    }
    if (mode === "联网生成") {
        assert.equal(node.find("use_search").value, true);
        assert.equal(node.find("search_type").hidden, true);
    }
    button.fire("click");
    assert.equal(callbacks, before + 1, "clicking the selected mode is a no-op");
}

modeWidget.value = "对象分割";
assert.equal(modeWidget.value, "抠图");
assert.equal(checked()[0].textContent, "抠图", "restore old labels into the matching button");
assert.equal(buttons[2].fire("keydown", "ArrowRight").prevented, true);
assert.equal(modeWidget.value, "联网生成");
assert.equal(buttons[3].focused, true);
buttons[3].fire("keydown", "Home");
assert.equal(modeWidget.value, "生图");
buttons[0].fire("keydown", "End");
assert.equal(modeWidget.value, "图像放大");
modeWidget.computedDisabled = true;
buttons[0].fire("click");
assert.equal(modeWidget.value, "图像放大");
modeWidget.computedDisabled = false;
for (const event of ["pointerdown", "mousedown", "click", "keydown", "wheel"]) {
    assert.equal(root.fire(event).stopped, true, "do not drag or zoom the graph from the selector");
}
node.size[0] = 240;
modeWidget.options.afterResize.call(modeWidget);
assert.equal(root.style.maxWidth, "220px");
assert.equal(modeWidget.width, 240);
node.size[0] = 600;
modeWidget.options.onDraw(modeWidget);
assert.equal(root.style.maxWidth, "580px");
assert.equal(modeWidget.width, 600);
const other = new Node("生图", "UnrelatedNode");
await extension.nodeCreated(other);
assert.equal(other.find("feature_mode").type, "combo");
assert.equal(other.find("prompt").options.getMinHeight(), 50, "do not resize other node types");
assert.equal(node.widgets.filter(w => w.name === "feature_mode").length, 1);

const taller = new Node();
let customMinimum = 220;
taller.find("prompt").options.getMinHeight = () => customMinimum;
await extension.nodeCreated(taller);
assert.equal(taller.find("prompt").options.getMinHeight(), 220);
customMinimum = 260;
assert.equal(taller.find("prompt").options.getMinHeight(), 260, "respect larger existing limits");

const layering = new Node("图像分层");
await extension.nodeCreated(layering);
const layerUI = layering.find("feature_mode")._llaiModeButtons;
assert.deepEqual(Array.from(layerUI.layerButtons, b => b.textContent), ["3", "4", "5", "6"]);
assert.equal(layerUI.layerRow.hidden, false);
assert.equal(layering.find("use_search").value, false);
assert.equal(layering.find("use_search").hidden, true);
for (const count of [3, 4, 5, 6]) {
    layerUI.layerButtons[count - 3].fire("click");
    assert.equal(layering.find("layer_count").value, count);
    assert.equal(layering.widgets.at(-1).value, count, "append the new saved value after existing widget values");
    assert.deepEqual(Array.from(layerUI.layerButtons).filter(b => b.attributes["aria-checked"] === "true")
        .map(b => b.textContent), [String(count)]);
}
layerUI.layerButtons[3].fire("keydown", "Home");
assert.equal(layering.find("layer_count").value, 3);
layerUI.layerButtons[0].fire("keydown", "End");
assert.equal(layering.find("layer_count").value, 6);
layering.onExecuted({ llai_layer_count: [{ requested: 6, actual: 5, matched: false, message: "要求6层，实际5层" }] });
assert.equal(layerUI.status.hidden, false);
assert.match(layerUI.status.textContent, /要求 6 层，实际 5 层/);
assert.equal(layering.find("feature_mode").options.getMinHeight(), 180);
layerUI.layerButtons[1].fire("click");
assert.equal(layerUI.status.hidden, true, "clear stale results after changing count");
layering.onExecuted({ llai_layer_count: [{ requested: 4, actual: 4, matched: true, message: "4层" }] });
assert.match(layerUI.status.textContent, /分层完成：4 \/ 4/);
layerUI.buttons[0].fire("click");
assert.equal(layerUI.layerRow.hidden, true);
assert.equal(layerUI.status.hidden, true);
assert.equal(layering.find("layer_count").value, 4);

const emptyLayer = new Node("图像分层");
emptyLayer.find("prompt").value = "";
emptyLayer.find("prompt").inputEl.placeholder = "original hint";
await extension.nodeCreated(emptyLayer);
assert.equal(emptyLayer.find("prompt").inputEl.placeholder, "请输入需要分层的内容，比如：分5层...");
assert.equal(emptyLayer.find("prompt").value, "", "placeholder must not become submitted prompt text");
emptyLayer.find("feature_mode")._llaiModeButtons.buttons[0].fire("click");
assert.equal(emptyLayer.find("prompt").inputEl.placeholder, "original hint");
assert.equal(emptyLayer.find("prompt").value, "");

const emptyCutout = new Node("抠图");
emptyCutout.find("prompt").value = "";
emptyCutout.find("prompt").inputEl.placeholder = "original hint";
await extension.nodeCreated(emptyCutout);
assert.equal(emptyCutout.find("prompt").inputEl.placeholder, "请输入需要抠图的元素，比如：提取图片里的人物主体...");
assert.equal(emptyCutout.find("prompt").value, "", "cutout hint must not become submitted prompt text");
emptyCutout.find("feature_mode")._llaiModeButtons.buttons[1].fire("click");
assert.equal(emptyCutout.find("prompt").inputEl.placeholder, "请输入需要分层的内容，比如：分5层...");
emptyCutout.find("feature_mode")._llaiModeButtons.buttons[0].fire("click");
assert.equal(emptyCutout.find("prompt").inputEl.placeholder, "original hint");
assert.equal(emptyCutout.find("prompt").value, "");

const emptySearch = new Node("联网生成");
emptySearch.find("prompt").value = "";
emptySearch.find("prompt").inputEl.placeholder = "original hint";
await extension.nodeCreated(emptySearch);
assert.equal(emptySearch.find("prompt").inputEl.placeholder,
    "请输入需要联网生图的内容，比如：根据今天上海市天气生成一张天气出行海报...");
assert.equal(emptySearch.find("prompt").value, "", "search hint must not become submitted prompt text");
emptySearch.find("feature_mode")._llaiModeButtons.buttons[1].fire("click");
assert.equal(emptySearch.find("prompt").inputEl.placeholder, "请输入需要分层的内容，比如：分5层...");
emptySearch.find("feature_mode")._llaiModeButtons.buttons[0].fire("click");
assert.equal(emptySearch.find("prompt").inputEl.placeholder, "original hint");
assert.equal(emptySearch.find("prompt").value, "");

for (const [legacy, expected] of [
    ["标准生成", "生图"], ["图层分解", "图像分层"], ["直接放大", "图像放大"],
    ["透明PNG", "抠图"], ["transparent_png", "抠图"],
]) {
    const restored = new Node(legacy);
    await extension.nodeCreated(restored);
    const widget = restored.find("feature_mode");
    assert.equal(widget.value, expected);
    assert.equal(widget._llaiModeButtons.buttons.length, 5);
    assert.deepEqual(Array.from(widget._llaiModeButtons.buttons)
        .filter(b => b.attributes["aria-checked"] === "true").map(b => b.textContent), [expected]);
}

console.log("Nano Banana 3 mode buttons: layout, selection, callbacks, persistence, keyboard, resize and scope passed.");
