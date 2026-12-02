import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

function viewUrl(record) {
    return api.apiURL(`/view?${new URLSearchParams({ filename: record.filename, subfolder: record.subfolder || "", type: record.type })}`);
}

export function createGIFPlayer(node) {
    const unified = node.comfyClass === "LLSaveMedia";
    const root = document.createElement("div");
    root.style.cssText = "display:flex;flex-direction:column;gap:8px;width:100%;min-width:0;max-width:100%;height:100%;box-sizing:border-box;padding:8px;background:#181818;color:#ddd;border-radius:6px;font:12px sans-serif;overflow:hidden;";
    const picture = document.createElement("img");
    picture.alt = unified ? "媒体预览" : "GIF播放预览";
    picture.style.cssText = "width:100%;min-width:0;max-width:100%;flex:1;min-height:100px;object-fit:contain;background:#111;";
    picture.hidden = true;
    const status = document.createElement("div");
    status.textContent = unified ? "连接 media，运行后自动保存并预览 PNG / GIF / SVG" : "连接 images 或 file_path，运行后播放";
    status.style.cssText = "text-align:center;min-width:0;min-height:18px;overflow-wrap:anywhere;";
    const controls = document.createElement("div");
    controls.style.cssText = "display:grid;width:100%;min-width:0;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:8px;align-items:center;";
    function button(label) {
        const element = document.createElement("button");
        element.type = "button";
        element.textContent = label;
        element.style.cssText = "background:#333;color:#eee;border:1px solid #555;border-radius:4px;padding:4px 7px;cursor:pointer;";
        return element;
    }
    const toggle = button("播放");
    const speedControl = document.createElement("div");
    speedControl.style.cssText = "position:relative;display:inline-flex;align-items:center;gap:3px;justify-self:end;padding:4px 0;color:#eee;";
    const speedLabel = document.createElement("span");
    speedLabel.textContent = "1×";
    speedLabel.setAttribute("aria-hidden", "true");
    const speedArrow = document.createElement("span");
    speedArrow.setAttribute("aria-hidden", "true");
    speedArrow.style.cssText = "width:10px;height:6px;flex:none;background:center/10px 6px no-repeat url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6' viewBox='0 0 10 6'%3E%3Cpath d='M1 1l4 4 4-4' fill='none' stroke='%23eee' stroke-width='1.5'/%3E%3C/svg%3E\");";
    const speed = document.createElement("select");
    speed.setAttribute("aria-label", "播放速度");
    for (const value of [0.25, 0.5, 1, 1.5, 2]) {
        const option = document.createElement("option");
        option.value = String(value);
        option.textContent = `${value}×`;
        speed.append(option);
    }
    speed.value = "1";
    speed.style.cssText = "position:absolute;inset:0;width:100%;height:100%;min-width:0;margin:0;padding:0;opacity:0;border:0;box-shadow:none;appearance:none;background:#333;color:#eee;cursor:pointer;";
    speed.addEventListener("change", () => { speedLabel.textContent = `${speed.value}×`; });
    speed.addEventListener("focus", () => { speedControl.style.outline = "1px solid #88caff"; });
    speed.addEventListener("blur", () => { speedControl.style.outline = "none"; });
    speedControl.append(speedLabel, speedArrow, speed);
    const download = document.createElement("a");
    download.textContent = "下载GIF";
    download.style.cssText = "color:#88caff;padding:4px;justify-self:start;white-space:nowrap;";
    download.hidden = true;
    controls.append(speedControl, toggle, download);
    const slider = document.createElement("input");
    slider.type = "range";
    slider.min = "0";
    slider.max = "0";
    slider.step = "1";
    slider.value = "0";
    slider.setAttribute("aria-label", "当前帧");
    slider.style.cssText = "width:100%;min-width:0;max-width:100%;box-sizing:border-box;margin:0;";
    root.append(picture, status, slider, controls);
    for (const type of ["pointerdown", "mousedown", "keydown", "wheel"]) {
        root.addEventListener(type, event => event.stopPropagation());
    }
    // Cap the content in graph units, even if the DOM wrapper lags a canvas resize.
    function syncWidth(currentWidget) {
        const width = Number(node.size?.[0]);
        if (!Number.isFinite(width)) return;
        const margin = currentWidget?.margin ?? currentWidget?.options?.margin ?? 10;
        const maxWidth = `${Math.max(0, width - 2 * margin)}px`;
        if (root.style.maxWidth !== maxWidth) root.style.maxWidth = maxWidth;
    }
    const widget = node.addDOMWidget("llai_gif_player", "LLAI_GIF_PLAYER", root, {
        serialize: false, hideOnZoom: false, getMinHeight: () => 280,
        onDraw: syncWidth,
        afterResize() { syncWidth(this); },
    });
    syncWidth(widget);
    widget.serialize = false;
    let info, frames = [], index = 0, playing = false, timer = null, revision = 0, disposed = false;
    const buttons = [toggle, slider, speed];
    const enabled = value => {
        for (const item of buttons) item.disabled = !value;
        speedControl.style.opacity = value ? "1" : "0.5";
    };
    enabled(false);
    function pause() {
        playing = false;
        clearTimeout(timer);
        timer = null;
        toggle.textContent = "播放";
    }
    function show() {
        if (!frames.length) return;
        picture.src = frames[index].url;
        slider.value = String(index);
        const total = frames.reduce((sum, frame) => sum + frame.duration, 0) / 1000;
        status.textContent = `${index + 1} / ${frames.length} 帧 · ${info.width}×${info.height} · ${total.toFixed(2)}秒${frames.length === 1 ? "（单帧）" : ""}`;
    }
    function schedule() {
        clearTimeout(timer);
        if (!playing || frames.length < 2) return;
        timer = setTimeout(() => {
            if (index + 1 >= frames.length && !info.loop) { pause(); return; }
            index = (index + 1) % frames.length;
            show();
            schedule();
        }, frames[index].duration / Number(speed.value));
    }
    function play() {
        if (frames.length < 2) return;
        if (!info.loop && index === frames.length - 1) { index = 0; show(); }
        playing = true;
        toggle.textContent = "暂停";
        schedule();
    }
    toggle.addEventListener("click", () => playing ? pause() : play());
    slider.addEventListener("input", () => { pause(); index = Math.min(frames.length - 1, Math.max(0, Number(slider.value))); show(); });
    speed.addEventListener("change", schedule);

    async function load(value) {
        if (disposed || !value) return;
        const still = unified && value.kind !== "gif";
        if (still ? !value.preview || !value.file : !value.frames?.length || !value.gif) return;
        const stamp = ++revision;
        pause();
        enabled(false);
        frames = [];
        info = value;
        picture.hidden = true;
        const file = still ? info.file : info.gif;
        download.href = viewUrl(file);
        download.download = file.filename;
        download.textContent = `下载${still ? String(info.kind).toUpperCase() : "GIF"}`;
        download.hidden = false;
        slider.hidden = still;
        toggle.style.visibility = still ? "hidden" : "visible";
        speedControl.style.visibility = still ? "hidden" : "visible";
        if (still) {
            status.textContent = "正在加载预览…";
            const url = viewUrl(info.preview);
            const image = new Image();
            image.onload = () => {
                if (stamp !== revision || disposed) return;
                picture.src = url;
                picture.hidden = false;
                status.textContent = `${String(info.kind).toUpperCase()} · ${info.width}×${info.height} · 已保存`;
            };
            image.onerror = () => {
                if (stamp === revision && !disposed) status.textContent = "预览文件不存在，请重新运行保存节点";
            };
            image.src = url;
            return;
        }
        status.textContent = "正在加载GIF帧…";
        const pending = value.frames.map(frame => ({ url: viewUrl(frame), duration: Math.max(20, Number(frame.duration_ms) || 100) }));
        try {
            await Promise.all(pending.map(frame => new Promise((resolve, reject) => {
                const image = new Image();
                image.onload = resolve;
                image.onerror = () => reject(new Error("预览文件不存在，请重新运行播放器"));
                image.src = frame.url;
            })));
        } catch (error) {
            if (stamp === revision && !disposed) status.textContent = error.message;
            return;
        }
        if (stamp !== revision || disposed) return;
        frames = pending;
        index = 0;
        slider.max = String(frames.length - 1);
        picture.hidden = false;
        enabled(true);
        show();
        play();
    }
    function dispose() {
        if (disposed) return;
        disposed = true;
        ++revision;
        pause();
        frames = [];
        root.remove();
    }
    widget.onRemove = dispose;
    return { load, dispose };
}

function updatePlayer(node, message) {
    const unified = node.comfyClass === "LLSaveMedia";
    const info = (unified ? message?.llai_media : message?.llai_gif)?.[0];
    if (!info) return;
    // onExecuted and API events may deliver the same result; load it once.
    const key = JSON.stringify(info);
    if (node._llaiGifResultKey === key) return;
    node._llaiGifResultKey = key;
    node.properties ||= {};
    node.properties[unified ? "llai_media_preview" : "llai_gif_preview"] = info;
    node._llaiGifPlayer ||= createGIFPlayer(node);
    node._llaiGifPlayer.load(info);
}

app.registerExtension({
    name: "LLAI.PlayGIF",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!["LLPlayGIF", "LLSaveMedia"].includes(nodeData.name)) return;
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            this._llaiGifPlayer ||= createGIFPlayer(this);
            for (const w of this.widgets || []) {
                if (w.name === "frame_duration_ms") w.label = "每帧时长(ms)";
                if (w.name === "loop") w.label = "循环播放";
                if (w.name === "filename_prefix") w.label = "文件名前缀";
            }
            this.setSize?.([Math.max(360, this.size?.[0] || 0), Math.max(420, this.size?.[1] || 0)]);
            return result;
        };
        const executed = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            const result = executed?.apply(this, arguments);
            updatePlayer(this, message);
            return result;
        };
        const configured = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = configured?.apply(this, arguments);
            if (this.properties?.llai_gif_preview) updatePlayer(this, { llai_gif: [this.properties.llai_gif_preview] });
            if (this.properties?.llai_media_preview) updatePlayer(this, { llai_media: [this.properties.llai_media_preview] });
            return result;
        };
        const removed = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            this._llaiGifPlayer?.dispose();
            return removed?.apply(this, arguments);
        };
    },
});

api.addEventListener("executed", event => {
    const detail = event.detail || {};
    const node = app.graph?.getNodeById(detail.node ?? detail.node_id);
    if (["LLPlayGIF", "LLSaveMedia"].includes(node?.comfyClass)) updatePlayer(node, detail.output);
});
