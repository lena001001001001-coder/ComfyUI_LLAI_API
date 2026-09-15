import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

let extension;
vm.runInNewContext(fs.readFileSync(new URL("../js/llai_wan_video.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "").replace("export function", "function"),
    { app: { registerExtension: value => { extension = value; } }, queueMicrotask });
const model = "happyhorse-1.1-r2v";
const order = ["model", "apikey", "prompt", "size", "ratio", "duration", "image_mode", "watermark", "audio", "prompt_extend", "negative_prompt", "api_base", "poll_interval", "max_wait_time"];
const values = [model, "test-key", "A horse running", "720P", "16:9", "5", "reference", false, true, true, "", "https://cn.llai.xin/", 7, 1800];
class Node {
    constructor() {
        this.widgets = order.map((name, i) => ({ name, value: values[i], type: "text", options: {} }));
        this.inputs = [];
        this.onNodeCreated();
    }
    configure(info) {
        info.widgets_values.forEach((value, index) => { this.widgets[index].value = value; });
        this.onConfigure();
    }
    addInput(name, type) { this.inputs.push({name, type, link: null}); }
    removeInput(index) { this.inputs.splice(index, 1); }
}
extension.beforeRegisterNodeDef(Node, { name: "LLWanVideo", input: { required: { model: [[model], { llai_wan_profiles: {
    [model]: { sizes: ["720P"], ratios: ["16:9"], durations: ["5"], image_modes: ["reference"], max_images: 9, advanced: false },
    "wan2.6-i2v": { sizes: ["720P"], ratios: ["auto"], durations: ["5"], image_modes: ["auto"], max_images: 1, advanced: false },
    "happyhorse-1.1-i2v": { sizes: ["720P"], ratios: ["auto"], durations: ["5"], image_modes: ["auto"], max_images: 1, advanced: false },
} }] } } });
const check = node => {
    assert.equal(node.widgets[0].name, "prompt");
    for (const name of ["prompt", "model", "apikey", "poll_interval", "max_wait_time"])
        assert.equal(node.widgets.find(w => w.name === name).value, values[order.indexOf(name)]);
};
const node = new Node();
check(node);
node.configure({ widgets_values: [...values] });
check(node);
const promptFirst = [values[2], values[0], values[1], ...values.slice(3)];
node.configure({ widgets_values: promptFirst });
check(node);
const saved = { widgets_values: node.widgets.map(w => w.value) };
node.onSerialize(saved);
const reloaded = new Node();
reloaded.configure(saved);
check(reloaded);
const oldValues = values.filter((_, i) => order[i] !== "api_base");
reloaded.configure({ widgets_values: oldValues });
check(reloaded);
assert.equal(reloaded.widgets.find(w => w.name === "api_base").value, "https://cn.llai.xin/");
console.log("WAN UI: creation, legacy orders, named roundtrip and older api_base migration passed");
for (const single of ["wan2.6-i2v", "happyhorse-1.1-i2v"]) {
    const modelWidget = node.widgets.find(w => w.name === "model");
    node.inputs[0].link = 42;
    modelWidget.value = single;
    modelWidget.callback();
    assert.equal(node.inputs.length, 1);
    assert.equal(node.inputs[0].name, "image1");
    assert.equal(node.inputs[0].link, 42);
    assert.match(node.inputs[0].label, /首帧/);
    modelWidget.value = model;
    modelWidget.callback();
    assert.equal(node.inputs.length, 9);
    assert.equal(node.inputs[0].link, 42);
}
console.log("WAN UI: both I2V models remove extra sockets; R2V restores nine sockets");
