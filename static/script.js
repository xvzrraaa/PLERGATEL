// ==================== NAVIGATION (SPA ROUTER + BROWSER HISTORY) ====================
const views = ["home", "photo-upscale", "video-upscale", "fps-smooth", "transcribe", "inspector"];
const backHomeBtn = document.getElementById("back-home-btn");

function renderView(viewName) {
  const targetView = views.includes(viewName) ? viewName : "home";
  views.forEach((v) => {
    document.getElementById(`view-${v}`).classList.add("hidden");
  });
  document.getElementById(`view-${targetView}`).classList.remove("hidden");
  backHomeBtn.classList.toggle("hidden", targetView === "home");
}

function navigateTo(viewName, pushToHistory = true) {
  const targetView = views.includes(viewName) ? viewName : "home";
  renderView(targetView);

  if (pushToHistory) {
    const newUrl = targetView === "home" ? window.location.pathname : `#${targetView}`;
    if (window.location.hash !== newUrl) {
      history.pushState({ view: targetView }, "", newUrl);
    }
  }
}

// Tangkap event saat thumb button Back / Forward di mouse (atau tombol Back browser) ditekan
window.addEventListener("popstate", (event) => {
  const stateView = event.state?.view || window.location.hash.replace("#", "") || "home";
  renderView(stateView);
});

// Inisialisasi state awal saat halaman pertama kali dimuat atau di-refresh
const initialView = window.location.hash.replace("#", "") || "home";
history.replaceState({ view: initialView }, "", initialView === "home" ? window.location.pathname : `#${initialView}`);
renderView(initialView);

document.querySelectorAll(".tool-card").forEach((card) => {
  card.addEventListener("click", () => navigateTo(card.dataset.target));
});
backHomeBtn.addEventListener("click", () => navigateTo("home"));
document.getElementById("home-logo-btn").addEventListener("click", () => navigateTo("home"));

function setupOptionGroup(groupId, callback) {
  const btns = document.querySelectorAll(`#${groupId} .option-btn`);
  btns.forEach((btn) => {
    btn.addEventListener("click", () => {
      btns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      callback(parseInt(btn.dataset.val, 10));
    });
  });
}

function showStatus(boxId, msg, type) {
  const box = document.getElementById(boxId);
  box.textContent = msg;
  box.className = `status-box ${type}`;
  box.classList.remove("hidden");
}

// ==================== TILE SIZE PRESET & VRAM ESTIMATOR ====================
function setupTileController(prefix, modelSelectId) {
  const presetSelect = document.getElementById(`${prefix}-tile-preset`);
  const customBox = document.getElementById(`${prefix}-tile-custom-box`);
  const customInput = document.getElementById(`${prefix}-tile-custom`);
  const estBadge = document.getElementById(`${prefix}-vram-est`);
  const modelSelect = document.getElementById(modelSelectId);

  function updateVramEstimate() {
    const px = Math.max(64, Math.min(2048, parseInt(customInput.value, 10) || 256));
    const modelId = parseInt(modelSelect.value, 10);

    const isHeavyModel = modelId === 0 || modelId === 1;
    const baseOverhead = isHeavyModel ? 1.4 : 0.9;
    const scaleFactor = isHeavyModel ? 12.5 : 6.2;
    const estimatedGb = (baseOverhead + Math.pow(px / 512, 2) * scaleFactor).toFixed(1);

    let tierLabel = "Aman untuk GPU 4GB–6GB";
    estBadge.className = "vram-est-badge";

    if (estimatedGb > 10.0) {
      tierLabel = "Butuh GPU High-End (12GB–16GB+ VRAM)";
      estBadge.classList.add("heavy");
    } else if (estimatedGb > 5.5) {
      tierLabel = "Disarankan GPU 8GB+ VRAM";
      estBadge.classList.add("warn");
    }

    estBadge.textContent = `Estimasi Kebutuhan: ~${estimatedGb} GB VRAM (${tierLabel})`;
  }

  presetSelect.addEventListener("change", () => {
    if (presetSelect.value === "custom") {
      customBox.classList.remove("hidden");
      updateVramEstimate();
    } else {
      customBox.classList.add("hidden");
    }
  });

  customInput.addEventListener("input", updateVramEstimate);
  modelSelect.addEventListener("change", () => {
    if (presetSelect.value === "custom") updateVramEstimate();
  });

  return () => {
    if (presetSelect.value === "custom") {
      const val = parseInt(customInput.value, 10);
      return isNaN(val) ? 256 : Math.max(64, Math.min(2048, val));
    }
    return parseInt(presetSelect.value, 10);
  };
}

const getPhotoTileSize = setupTileController("photo", "photo-model");
const getVidupTileSize = setupTileController("vidup", "vidup-model");

// State File per Tool
const toolFiles = { photo: null, vidup: null, fps: null, trans: null };

function setupDropzone(key, onFileLoaded) {
  const dz = document.getElementById(`drop-${key}`);
  const inp = document.getElementById(`input-${key}`);

  dz.addEventListener("click", () => inp.click());
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    if (e.dataTransfer.files.length > 0) onFileLoaded(e.dataTransfer.files[0]);
  });
  inp.addEventListener("change", (e) => {
    if (e.target.files.length > 0) onFileLoaded(e.target.files[0]);
  });
}

function resetTool(key) {
  toolFiles[key] = null;
  document.getElementById(`input-${key}`).value = "";
  document.getElementById(`preview-${key}`).classList.add("hidden");
  document.getElementById(`drop-${key}`).classList.remove("hidden");
  document.getElementById(`btn-run-${key}`).disabled = true;
  document.getElementById(`status-${key}`).classList.add("hidden");
  const prog = document.getElementById(`prog-${key}`);
  if (prog) prog.classList.add("hidden");
}

// ==================== 1. UPSCALE FOTO ====================
let photoScale = 4;
setupOptionGroup("photo-scale-group", (val) => (photoScale = val));

const compBox = document.getElementById("comp-box");
const imgBefore = document.getElementById("img-before");
const imgAfter = document.getElementById("img-after");
const beforeClip = document.getElementById("before-clip");
const sliderHandle = document.getElementById("slider-handle");

setupDropzone("photo", (file) => {
  toolFiles.photo = file;
  const url = URL.createObjectURL(file);
  imgBefore.src = url;
  imgAfter.src = url;
  document.getElementById("after-tag").textContent = "Original";
  document.getElementById("info-photo").textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
  document.getElementById("drop-photo").classList.add("hidden");
  document.getElementById("preview-photo").classList.remove("hidden");
  document.getElementById("btn-run-photo").disabled = false;
  imgBefore.style.width = `${compBox.clientWidth}px`;
});

let draggingSlider = false;
sliderHandle.addEventListener("mousedown", () => (draggingSlider = true));
window.addEventListener("mouseup", () => (draggingSlider = false));
compBox.addEventListener("mousemove", (e) => {
  if (!draggingSlider) return;
  const rect = compBox.getBoundingClientRect();
  const pct = (Math.max(0, Math.min(e.clientX - rect.left, rect.width)) / rect.width) * 100;
  beforeClip.style.width = `${pct}%`;
  sliderHandle.style.left = `${pct}%`;
});

document.getElementById("btn-run-photo").addEventListener("click", async () => {
  if (!toolFiles.photo) return;
  const btn = document.getElementById("btn-run-photo");
  const fd = new FormData();
  fd.append("file", toolFiles.photo);
  fd.append("scale", photoScale);
  fd.append("model_id", document.getElementById("photo-model").value);
  fd.append("tilesize", getPhotoTileSize());
  fd.append("output_dir", document.getElementById("photo-outdir").value);

  btn.disabled = true;
  btn.textContent = "Memproses Foto...";
  try {
    const res = await fetch("/api/upscale-image", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    if (data.preview_url) imgAfter.src = `${data.preview_url}?t=${Date.now()}`;
    document.getElementById("after-tag").textContent = `Upscaled ${photoScale}x`;
    showStatus("status-photo", `Selesai! Disimpan di:\n${data.saved_path}`, "success");
  } catch (e) {
    showStatus("status-photo", `Error: ${e.message}`, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Proses Foto";
  }
});

// ==================== 2 & 3. SHARED VIDEO JOB POLLING ====================
async function startVideoJob(key, formData, defaultBtnText) {
  const btn = document.getElementById(`btn-run-${key}`);
  const prog = document.getElementById(`prog-${key}`);
  const lbl = document.getElementById(`lbl-${key}`);
  const pct = document.getElementById(`pct-${key}`);
  const bar = document.getElementById(`bar-${key}`);

  btn.disabled = true;
  btn.textContent = "Sedang Memproses...";
  document.getElementById(`status-${key}`).classList.add("hidden");
  prog.classList.remove("hidden");
  bar.style.width = "0%";
  pct.textContent = "0%";
  lbl.textContent = "Inisialisasi GPU...";

  try {
    const res = await fetch("/api/process-video", { method: "POST", body: formData });
    const { job_id, error } = await res.json();
    if (!res.ok) throw new Error(error);

    const timer = setInterval(async () => {
      const sRes = await fetch(`/api/video-status/${job_id}`);
      const job = await sRes.json();

      if (job.status === "processing") {
        bar.style.width = `${job.percent}%`;
        pct.textContent = `${job.percent}%`;
        lbl.textContent = `Frame ${job.current} / ${job.total}`;
      } else if (job.status === "done") {
        clearInterval(timer);
        bar.style.width = "100%";
        pct.textContent = "100%";
        lbl.textContent = "Selesai!";
        if (job.preview_url) {
          document.getElementById(`player-${key}`).src = `${job.preview_url}?t=${Date.now()}`;
        }
        showStatus(`status-${key}`, `Selesai! Video disimpan di:\n${job.saved_path}`, "success");
        btn.disabled = false;
        btn.textContent = defaultBtnText;
      } else if (job.status === "error") {
        clearInterval(timer);
        showStatus(`status-${key}`, `Error: ${job.error}`, "error");
        btn.disabled = false;
        btn.textContent = defaultBtnText;
      }
    }, 1000);
  } catch (e) {
    showStatus(`status-${key}`, `Error: ${e.message}`, "error");
    btn.disabled = false;
    btn.textContent = defaultBtnText;
  }
}

// Tool 2: Upscale Video
let vidupRes = 1080;
setupOptionGroup("vidup-res-group", (val) => (vidupRes = val));
setupDropzone("vidup", (file) => {
  toolFiles.vidup = file;
  document.getElementById("player-vidup").src = URL.createObjectURL(file);
  document.getElementById("info-vidup").textContent = `${file.name} (${(file.size / 1048576).toFixed(2)} MB)`;
  document.getElementById("drop-vidup").classList.add("hidden");
  document.getElementById("preview-vidup").classList.remove("hidden");
  document.getElementById("btn-run-vidup").disabled = false;
});

document.getElementById("btn-run-vidup").addEventListener("click", () => {
  if (!toolFiles.vidup) return;
  const fd = new FormData();
  fd.append("file", toolFiles.vidup);
  fd.append("target_height", vidupRes);
  fd.append("upscale_model_id", document.getElementById("vidup-model").value);
  fd.append("fps_multiplier", 1);
  fd.append("tilesize", getVidupTileSize());
  fd.append("output_dir", document.getElementById("vidup-outdir").value);
  startVideoJob("vidup", fd, "Render Upscale Video");
});

// Tool 3: Smoothing FPS + GPU Gain Controller
let fpsMult = 2;
setupOptionGroup("fps-mult-group", (val) => (fpsMult = val));

const fpsEngineSelect = document.getElementById("fps-engine");
const fpsGainGroup = document.getElementById("fps-rife-gain-group");
const fpsGainPreset = document.getElementById("fps-gain-preset");
const fpsGainCustomBox = document.getElementById("fps-gain-custom-box");
const fpsCustomWorkers = document.getElementById("fps-custom-workers");
const fpsCustomUhd = document.getElementById("fps-custom-uhd");
const fpsVramEst = document.getElementById("fps-vram-est");

function updateRifeVramEstimate() {
  const workers = Math.max(1, Math.min(4, parseInt(fpsCustomWorkers.value, 10) || 1));
  const useUhd = fpsCustomUhd.checked;
  const baseMem = useUhd ? 1.1 : 2.3;
  const perWorker = useUhd ? 1.2 : 2.6;
  const estGb = (baseMem + workers * perWorker).toFixed(1);

  fpsVramEst.className = "vram-est-badge";
  let note = "Aman untuk VRAM 2GB–4GB (iGPU)";
  if (estGb > 7.5) {
    fpsVramEst.classList.add("heavy");
    note = "Butuh GPU Desktop 8GB–12GB+ VRAM";
  } else if (estGb > 4.2) {
    fpsVramEst.classList.add("warn");
    note = "Disarankan GPU 6GB+ VRAM";
  }
  fpsVramEst.textContent = `Estimasi Kebutuhan: ~${estGb} GB VRAM (${note})`;
}

fpsEngineSelect.addEventListener("change", () => {
  fpsGainGroup.classList.toggle("hidden", fpsEngineSelect.value !== "rife");
});

fpsGainPreset.addEventListener("change", () => {
  if (fpsGainPreset.value === "custom") {
    fpsGainCustomBox.classList.remove("hidden");
    updateRifeVramEstimate();
  } else {
    fpsGainCustomBox.classList.add("hidden");
  }
});

fpsCustomWorkers.addEventListener("input", updateRifeVramEstimate);
fpsCustomUhd.addEventListener("change", updateRifeVramEstimate);

function getRifeGainParams() {
  const preset = fpsGainPreset.value;
  if (preset === "low") return { threads: "1:1:1", uhd: true };
  if (preset === "medium") return { threads: "1:2:1", uhd: true };
  if (preset === "high") return { threads: "2:3:2", uhd: false };

  const w = Math.max(1, Math.min(4, parseInt(fpsCustomWorkers.value, 10) || 1));
  return { threads: `${w}:${w}:${w}`, uhd: fpsCustomUhd.checked };
}

setupDropzone("fps", (file) => {
  toolFiles.fps = file;
  document.getElementById("player-fps").src = URL.createObjectURL(file);
  document.getElementById("info-fps").textContent = `${file.name} (${(file.size / 1048576).toFixed(2)} MB)`;
  document.getElementById("drop-fps").classList.add("hidden");
  document.getElementById("preview-fps").classList.remove("hidden");
  document.getElementById("btn-run-fps").disabled = false;
});

document.getElementById("btn-run-fps").addEventListener("click", () => {
  if (!toolFiles.fps) return;
  const gain = getRifeGainParams();
  const fd = new FormData();
  fd.append("file", toolFiles.fps);
  fd.append("target_height", 0);
  fd.append("fps_multiplier", fpsMult);
  fd.append("interp_engine", fpsEngineSelect.value);
  fd.append("rife_threads", gain.threads);
  fd.append("rife_uhd", gain.uhd);
  fd.append("output_dir", document.getElementById("fps-outdir").value);
  startVideoJob("fps", fd, "Mulai Smoothing FPS");
});

// ==================== 4. TRANSCRIBE VIDEO (MULTI-BAHASA & TIMELINE) ====================
const transMediaPlayer = document.getElementById("trans-media-player");
const tlViewSegments = document.getElementById("tl-view-segments");
const tlViewWords = document.getElementById("tl-view-words");
const transOutputText = document.getElementById("trans-output-text");

document.querySelectorAll(".tl-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tl-tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");

    const mode = tab.dataset.tl;
    tlViewSegments.classList.toggle("hidden", mode !== "segments");
    tlViewWords.classList.toggle("hidden", mode !== "words");
    transOutputText.classList.toggle("hidden", mode !== "raw");
  });
});

function jumpToMediaTime(seconds) {
  if (!transMediaPlayer.src) return;
  transMediaPlayer.currentTime = seconds;
  transMediaPlayer.play().catch(() => {});
}

setupDropzone("trans", (file) => {
  toolFiles.trans = file;
  const objUrl = URL.createObjectURL(file);
  transMediaPlayer.src = objUrl;

  document.getElementById("info-trans").textContent = `${file.name} (${(file.size / 1048576).toFixed(2)} MB)`;
  tlViewSegments.innerHTML = `<p class="tl-placeholder">Siap ditranskrip. Klik "Mulai Transcribe" di panel kiri...</p>`;
  tlViewWords.innerHTML = "";
  transOutputText.value = "";

  document.getElementById("drop-trans").classList.add("hidden");
  document.getElementById("preview-trans").classList.remove("hidden");
  document.getElementById("btn-run-trans").disabled = false;
});

document.getElementById("btn-run-trans").addEventListener("click", async () => {
  if (!toolFiles.trans) return;
  const btn = document.getElementById("btn-run-trans");
  const fd = new FormData();
  fd.append("file", toolFiles.trans);
  fd.append("model_size", document.getElementById("trans-model").value);
  fd.append("language", document.getElementById("trans-lang").value);
  fd.append("output_dir", document.getElementById("trans-outdir").value);

  btn.disabled = true;
  btn.textContent = "Mentranskrip Audio...";
  tlViewSegments.innerHTML = `<p class="tl-placeholder">Sedang mengekstrak suara dan mengenali kata per detik... Mohon tunggu.</p>`;
  tlViewWords.innerHTML = "";

  try {
    const res = await fetch("/api/transcribe", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);

    transOutputText.value = data.full_text || "(Tidak ada ucapan terdeteksi)";

    if (!data.segments || data.segments.length === 0) {
      tlViewSegments.innerHTML = `<p class="tl-placeholder">Tidak ada ucapan terdeteksi dalam audio.</p>`;
    } else {
      tlViewSegments.innerHTML = data.segments.map((seg) => `
        <div class="tl-segment-item" onclick="jumpToMediaTime(${seg.start})" title="Klik untuk lompat ke detik ${seg.start}s">
          <span class="tl-time-pill">${seg.time_range}</span>
          <span class="tl-segment-text">${seg.text}</span>
        </div>
      `).join("");

      const allWordsHtml = data.segments.flatMap((seg) =>
        (seg.words || []).map((w) => `
          <span class="tl-word-chip" onclick="jumpToMediaTime(${w.start})" title="Muncul pada ${w.start}s - ${w.end}s">
            <span>${w.word}</span>
            <span class="tl-word-sec">${w.start}s</span>
          </span>
        `)
      ).join("");

      tlViewWords.innerHTML = allWordsHtml || `<p class="tl-placeholder">Data timestamp per kata tidak tersedia.</p>`;
    }

    showStatus(
      "status-trans",
      `Bahasa Terdeteksi: ${data.detected_language}\nFile TXT: ${data.txt_path}\nFile SRT: ${data.srt_path}`,
      "success"
    );
  } catch (e) {
    tlViewSegments.innerHTML = "";
    showStatus("status-trans", `Error: ${e.message}`, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Mulai Transcribe";
  }
});

document.getElementById("btn-copy-trans").addEventListener("click", () => {
  const txt = transOutputText.value;
  navigator.clipboard.writeText(txt);
  alert("Teks transkrip berhasil disalin!");
});

// ==================== 5. MEDIA INSPECTOR ====================
async function handleInspectFile(file) {
  if (!file) return;
  const dz = document.getElementById("drop-inspect");
  const resArea = document.getElementById("inspect-result");
  const cardsContainer = document.getElementById("inspect-cards");
  const resetBtn = document.getElementById("btn-reset-inspect");

  dz.innerHTML = `<p class="drop-title">Membaca metadata ${file.name}...</p>`;
  const fd = new FormData();
  fd.append("file", file);

  try {
    const res = await fetch("/api/inspect-media", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);

    const sections = [
      { title: "Informasi Umum", items: data.general },
      { title: "Stream Video", items: data.video },
      { title: "Stream Audio", items: data.audio }
    ];

    cardsContainer.innerHTML = sections.map((sec) => `
      <div class="inspect-card">
        <h4>${sec.title}</h4>
        ${Object.entries(sec.items).map(([k, v]) => `
          <div class="inspect-row">
            <span class="inspect-key">${k}</span>
            <span class="inspect-val">${v}</span>
          </div>
        `).join("")}
      </div>
    `).join("");

    dz.classList.add("hidden");
    resArea.classList.remove("hidden");
    resetBtn.classList.remove("hidden");
  } catch (e) {
    dz.innerHTML = `<p class="drop-title" style="color:#fca5a5;">Error: ${e.message}</p>`;
  }
}

setupDropzone("inspect", handleInspectFile);

document.getElementById("btn-reset-inspect").addEventListener("click", () => {
  document.getElementById("inspect-result").classList.add("hidden");
  document.getElementById("btn-reset-inspect").classList.add("hidden");
  const dz = document.getElementById("drop-inspect");
  dz.classList.remove("hidden");
  dz.innerHTML = `
    <input type="file" id="input-inspect" accept="video/*,audio/*" hidden />
    <div>
      <p class="drop-title">Drag & drop file video ke sini untuk melihat metadata lengkap</p>
      <p class="drop-sub">Menampilkan Resolusi, Bitrate, FPS Asli, Codec, Pixel Format, & Audio Stream</p>
    </div>`;
  setupDropzone("inspect", handleInspectFile);
});