import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

let extension;
const source = readFileSync(new URL("../js/llai_doubao_seedance2.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "").replace("export function", "function");
new Function("app", source)({ registerExtension(value) { extension = value; } });

const order = ["model", "apikey", "prompt", "size", "duration", "poll_interval", "max_wait_time", "api_base"];
const values = ["newer", "test-key", "A running cat", "1920x1080", "10", 7, 900, "https://cn.llai.xin/"];
const profiles = {
    normal: { sizes: ["1280x720", "960x960"], durations: ["5", "10"] },
    newer: { sizes: ["1280x720", "960x960", "1920x1080"], durations: ["5", "10"] },
};
class Node {
    constructor() {
        this.widgets = order.map((name, i) => ({ name, value: values[i], callback() {} }));
        this.inputs = [{ name: "image1", type: "IMAGE", link: 42 }];
        this.onNodeCreated();
    }
    configure(data) {
        this.widgets.forEach((widget, i) => { widget.value = data.widgets_values[i]; });
        this.onConfigure();
    }
    serialize() { return { widgets_values: this.widgets.map(widget => widget.value) }; }
}
extension.beforeRegisterNodeDef(Node, {
    name: "LLDoubaoSeedance2", input: { required: { model: [[], { llai_seedance_profiles: profiles }] } },
});
const node = new Node();
const originals = new Map(node.widgets.map(widget => [widget.name, widget]));
const check = () => {
    assert.deepEqual(node.widgets.map(widget => widget.name), ["prompt", "model", "apikey", ...order.slice(3)]);
    assert.deepEqual(Object.fromEntries(node.widgets.map(widget => [widget.name, widget.value])),
        Object.fromEntries(order.map((name, i) => [name, values[i]])));
    for (const widget of node.widgets) assert.equal(widget, originals.get(widget.name));
    assert.equal(node.inputs[0].link, 42);
};
check();
node.configure({ widgets_values: [...values.slice(0, -1), "https://cn.llai.xin"] });
check();
node.configure({ widgets_values: values.slice(0, -1) });
check();
let selector;
const selectorSource = readFileSync(new URL("../js/llai_api_base_selector.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/gm, "");
new Function("app", "api", selectorSource)(
    { registerExtension(value) { selector = value; } },
    { fetchApi() { throw new Error("固定平台节点不应请求通用地址列表"); } },
);
node.comfyClass = "LLDoubaoSeedance2";
await selector.nodeCreated(node);
assert.deepEqual(originals.get("api_base").options.values, ["https://cn.llai.xin/"]);
check();
// 旧工作流、重复载入、新工作流 round-trip、复制节点均沿用原存储顺序。
node.configure({ widgets_values: [...values] });
check();
for (let i = 0; i < 3; i++) {
    const saved = node.serialize();
    assert.deepEqual(saved.widgets_values, values);
    check();
    node.configure(saved);
    check();
    const clone = new Node();
    clone.configure(saved);
    assert.deepEqual(clone.serialize(), saved);
}
const model = originals.get("model");
model.value = "normal";
model.callback();
assert.equal(originals.get("size").value, "1280x720");
assert.equal(originals.get("prompt").value, values[2]);
assert.equal(originals.get("apikey").value, values[1]);
assert.equal(node.widgets[0].name, "prompt");
assert.deepEqual(node.serialize().widgets_values, ["normal", ...values.slice(1, 3), "1280x720", ...values.slice(4)]);
console.log("PASS: prompt layout, widget identity, old/new workflows, cloning, named inputs and model callbacks");
