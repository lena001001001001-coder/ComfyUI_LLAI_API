import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

class Element {
    constructor(tag) { this.tag = tag; this.style = {}; this.children = []; this.listeners = {}; this.attributes = {}; }
    append(...children) { this.children.push(...children); }
    addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
    setAttribute(name, value) { this.attributes[name] = value; }
    remove() { this.removed = true; }
    fire(name) { for (const fn of this.listeners[name] || []) fn({ stopPropagation() {} }); }
}
let extension, lastId = 0;
const timers = new Map();
const apiEvents = {};
const nodes = new Map();
class LoadedImage { set src(value) { this._src = value; queueMicrotask(() => this.onload?.()); } }
const source = fs.readFileSync(new URL("../js/llai_play_gif.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/gm, "").replace("export function", "function");
vm.runInNewContext(source, {
    app: { registerExtension: e => { extension = e; }, graph: { getNodeById: id => nodes.get(id) } },
    api: { apiURL: path => path, addEventListener: (name, fn) => { apiEvents[name] = fn; } },
    document: { createElement: tag => new Element(tag) }, Image: LoadedImage, URLSearchParams,
    setTimeout: (fn, ms) => { timers.set(++lastId, { fn, ms }); return lastId; },
    clearTimeout: id => timers.delete(id),
});
class Node {
    constructor() { this.widgets = [{ name: "frame_duration_ms" }, { name: "loop" }]; this.size = [300, 200]; this.properties = {}; this.comfyClass = "LLPlayGIF"; }
    addDOMWidget(name, type, element, options) {
        this.element = element; const w = { name, type, element, options }; this.widgets.push(w); return w;
    }
    setSize(size) { this.size = size; }
}
extension.beforeRegisterNodeDef(Node, { name: "LLPlayGIF" });
const node = new Node(); nodes.set(1, node); node.onNodeCreated();
const [picture, status, slider, controls] = node.element.children;
const [speedControl, toggle, download] = controls.children;
const [speedLabel, , speed] = speedControl.children;
assert.equal(controls.children.length, 3);
const playerWidget = node.widgets.at(-1);
node.setSize([600, 500]);
playerWidget.options.afterResize.call(playerWidget, node);
assert.equal(node.element.style.maxWidth, "580px");
node.setSize([300, 500]);
playerWidget.options.afterResize.call(playerWidget, node);
assert.equal(node.element.style.maxWidth, "280px");
node.size[0] = 420;
playerWidget.options.onDraw(playerWidget);
assert.equal(node.element.style.maxWidth, "400px");
const flush = async () => { for (let i=0;i<6;i++) await Promise.resolve(); };
const tick = () => { const [id, timer] = timers.entries().next().value; timers.delete(id); timer.fn(); return timer.ms; };
const info = { gif: { filename: "original.gif", subfolder: "LLAI/GPTImage26", type: "output" }, width: 32, height: 24, loop: true,
    frames: [120,240,360].map((ms,i) => ({filename:"frame_"+i+".png",subfolder:"LLAI/PlayGIF/test",type:"temp",duration_ms:ms})) };
assert.equal(toggle.disabled, true);
assert.equal(node.widgets.at(-1).serialize, false);
node.onExecuted({ llai_gif: [info] });
await flush();
assert.equal(toggle.textContent, "暂停");
assert.equal(timers.size, 1);
assert.equal(tick(), 120);
assert.match(status.textContent, /2 \/ 3 帧/);
assert.equal(slider.value, "1");
toggle.fire("click");
assert.equal(timers.size, 0);
assert.equal(toggle.textContent, "播放");
slider.value = "2"; slider.fire("input");
assert.match(status.textContent, /3 \/ 3 帧/);
slider.value = "0"; slider.fire("input");
assert.match(picture.src, /frame_0.png/);
toggle.fire("click"); speed.value = "2"; speed.fire("change");
assert.equal(speedLabel.textContent, "2×");
assert.equal(tick(), 60);
assert.equal(tick(), 120);
assert.equal(tick(), 180);
assert.match(status.textContent, /1 \/ 3 帧/);
assert.match(download.href, /type=output/);
assert.equal(download.download, "original.gif");
assert.equal(node.properties.llai_gif_preview, info);
const timerBeforeDuplicate = lastId;
apiEvents.executed({detail:{node:1,output:{llai_gif:[info]}}});
assert.equal(lastId, timerBeforeDuplicate);
node.onExecuted({llai_gif:[{...info,loop:false}]}); await flush();
tick(); tick(); tick();
assert.equal(timers.size, 0);
assert.equal(toggle.textContent, "播放");
assert.match(status.textContent, /3 \/ 3 帧/);
toggle.fire("click");
assert.match(status.textContent, /1 \/ 3 帧/);
assert.equal(timers.size, 1);
node.onRemoved();
assert.equal(timers.size, 0);
assert.equal(node.element.removed, true);
const restored = new Node(); restored.onNodeCreated(); restored.properties.llai_gif_preview=info; restored.onConfigure(); await flush();
assert.match(restored.element.children[1].textContent, /1 \/ 3 帧/);
restored.onRemoved();
const race = new Node(); race.onNodeCreated(); race.onExecuted({llai_gif:[info]}); race.onRemoved(); await flush();
assert.equal(timers.size, 0);
class Unrelated {}
extension.beforeRegisterNodeDef(Unrelated, {name:"LLGPTImage26Generator"});
assert.equal(Unrelated.prototype.onNodeCreated, undefined);
// Reuse the same player across media modes; in-flight GIF loads must not revive timers.
const unified = new Node(); unified.comfyClass = "LLSaveMedia"; unified.onNodeCreated();
const [mp, ms, range, mc] = unified.element.children;
const [rate, playButton, link] = mc.children;
const still = kind => ({kind, file:{filename:`original.${kind}`,type:"output"}, preview:{filename:"preview.png",type:"temp"},width:32,height:24});
for (const kind of ["png", "gif", "svg", "gif", "png"]) {
    unified.onExecuted({llai_media:[kind === "gif" ? {...info,kind} : still(kind)]}); await flush();
    assert.equal(range.hidden, kind !== "gif");
    assert.equal(playButton.style.visibility, kind === "gif" ? "visible" : "hidden");
    assert.equal(timers.size, kind === "gif" ? 1 : 0);
    assert.equal(mp.hidden, false);
    assert.equal(link.download, `original.${kind}`);
    assert.match(ms.textContent, kind === "gif" ? /帧/ : new RegExp(kind.toUpperCase()));
}
unified.onExecuted({llai_media:[{...info,kind:"gif"}]});
unified.onExecuted({llai_media:[still("svg")]}); await flush();
assert.equal(timers.size, 0);
assert.match(ms.textContent, /SVG/);
unified.onRemoved();
const reload = new Node(); reload.comfyClass = "LLSaveMedia"; reload.onNodeCreated();
reload.properties.llai_media_preview = still("svg"); reload.onConfigure(); await flush();
assert.match(reload.element.children[1].textContent, /SVG/);
reload.onRemoved();
console.log("GIF and unified media UI: mode switching, autoplay, pause, seek, speed, loop, download, reload, resize and cleanup passed.");
