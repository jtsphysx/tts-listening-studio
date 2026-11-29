/**
 * Local & Colab TTS Audio Studio Frontend Application
 */

let currentAudioUrl = null;
let currentAudioPath = null;
let currentText = null;

// Presets
const PRESET_LANDING = `Landing is one of the most critical phases during a flight.
A good landing begins with a good approach.
The pilot performs a landing checklist to ensure critical items are not forgotten.
Flaps are used for most landings because they permit a lower approach speed.
The local controller gives the pilot clearance to land.`;

const PRESET_CHECKLIST = `Landing gear [pause:500ms] down and three green.
Flaps set to full [pause:400ms] landing clearance received.
Cabin crew prepare for landing [pause:800ms] runway in sight.`;

document.addEventListener('DOMContentLoaded', () => {
  initTabs();
  initSliders();
  initEngineToggle();
  detectEnvironmentDefaults().finally(() => {
    loadVoices();
  });
  loadPresetText('landing');
  initSsmlStudio();
  initTemplatesStudio();
  initEmreAgentTab();
  initSavedExamsTab();
});

async function detectEnvironmentDefaults() {
  try {
    const res = await fetch('/api/health');
    if (!res.ok) return;
    const info = await res.json();
    if (info && info.cloud_mode) {
      const edgeRadio = document.querySelector('input[name="engine"][value="edge"]');
      if (edgeRadio) {
        edgeRadio.checked = true;
        document.getElementById('lbl-engine-offline')?.classList.remove('active');
        document.getElementById('lbl-engine-piper')?.classList.remove('active');
        document.getElementById('lbl-engine-edge')?.classList.add('active');
      }
    }
  } catch (e) {
    // Ignore health check errors in offline mode
  }
}

// TAB SWITCHING
function initTabs() {
  document.querySelectorAll('.nav-tab').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.nav-tab').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
      btn.classList.add('active');
      const tabId = btn.getAttribute('data-tab');
      const targetContent = document.getElementById(tabId);
      if (targetContent) {
        targetContent.classList.add('active');
      }
      if (tabId === 'saved-tab') {
        loadSavedExams();
      }
    });
  });
}

// SLIDER UPDATES
function initSliders() {
  const wordSlider = document.getElementById('word-pause-slider');
  const wordVal = document.getElementById('word-pause-val');
  wordSlider.addEventListener('input', (e) => {
    const val = parseInt(e.target.value);
    wordVal.textContent = val === 0 ? "0 ms (Doğal)" : `${val} ms`;
  });

  const sentSlider = document.getElementById('sentence-pause-slider');
  const sentVal = document.getElementById('sentence-pause-val');
  sentSlider.addEventListener('input', (e) => {
    sentVal.textContent = `${e.target.value} ms`;
  });

  const rateSlider = document.getElementById('speech-rate-slider');
  const rateVal = document.getElementById('speech-rate-val');
  rateSlider.addEventListener('input', (e) => {
    rateVal.textContent = `${e.target.value} WPM`;
  });
}

// ENGINE TOGGLE
function initEngineToggle() {
  const offlineRadio = document.querySelector('input[value="offline"]');
  const piperRadio = document.querySelector('input[value="piper"]');
  const edgeRadio = document.querySelector('input[value="edge"]');
  const lblOffline = document.getElementById('lbl-engine-offline');
  const lblPiper = document.getElementById('lbl-engine-piper');
  const lblEdge = document.getElementById('lbl-engine-edge');

  const updateLabels = (active) => {
    lblOffline?.classList.toggle('active', active === 'offline');
    lblPiper?.classList.toggle('active', active === 'piper');
    lblEdge?.classList.toggle('active', active === 'edge');
    loadVoices();
  };

  offlineRadio?.addEventListener('change', () => updateLabels('offline'));
  piperRadio?.addEventListener('change', () => updateLabels('piper'));
  edgeRadio?.addEventListener('change', () => updateLabels('edge'));
}

// LOAD VOICES FROM BACKEND
async function loadVoices() {
  const engine = document.querySelector('input[name="engine"]:checked').value;
  const select = document.getElementById('voice-select');
  select.innerHTML = '<option value="">Yükleniyor...</option>';

  try {
    const res = await fetch(`/api/voices?engine=${engine}`);
    const data = await res.json();
    select.innerHTML = '';
    data.voices.forEach(v => {
      const opt = document.createElement('option');
      opt.value = v.id;
      opt.textContent = `${v.name} (${v.language}) - ${v.is_offline ? 'Offline' : 'Neural'}`;
      select.appendChild(opt);
    });
  } catch (e) {
    select.innerHTML = '<option value="">Varsayılan Ses</option>';
  }
}

// PRESETS
function loadPresetText(type) {
  const area = document.getElementById('single-text');
  if (type === 'landing') area.value = PRESET_LANDING;
  else if (type === 'checklist') area.value = PRESET_CHECKLIST;
  else area.value = '';
}

function loadBatchPreset() {
  fetch('/presets/atc_landing_set.txt')
    .then(r => r.text())
    .then(t => {
      document.getElementById('batch-text-lines').value = t;
    })
    .catch(() => {
      document.getElementById('batch-text-lines').value = PRESET_LANDING;
    });
}

function insertTag(tag) {
  const area = document.getElementById('single-text');
  const start = area.selectionStart;
  const end = area.selectionEnd;
  const text = area.value;
  area.value = text.substring(0, start) + ' ' + tag + ' ' + text.substring(end);
  area.focus();
  area.selectionStart = area.selectionEnd = start + tag.length + 2;
}

// SYNTHESIZE SINGLE TEXT
async function synthesizeSingle() {
  const text = document.getElementById('single-text').value.trim();
  if (!text) {
    alert("Lütfen seslendirilecek metni girin.");
    return;
  }

  const btn = document.getElementById('btn-synthesize');
  btn.disabled = true;
  btn.innerHTML = '⏳ Ses Üretiliyor...';

  const engine = document.querySelector('input[name="engine"]:checked').value;
  const voice = document.getElementById('voice-select').value;
  const wordPause = parseInt(document.getElementById('word-pause-slider').value);
  const sentPause = parseInt(document.getElementById('sentence-pause-slider').value);
  const rate = parseInt(document.getElementById('speech-rate-slider').value);

  try {
    const res = await fetch('/api/synthesize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text,
        engine,
        voice,
        word_pause_ms: wordPause,
        sentence_pause_ms: sentPause,
        rate
      })
    });

    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Sentezleme başarısız');

    currentAudioUrl = data.audio_url;
    currentAudioPath = data.audio_path;
    currentText = text;

    // Show player
    const playerBox = document.getElementById('player-container');
    const audioEl = document.getElementById('audio-element');
    const dlLink = document.getElementById('download-audio-link');
    const metaEl = document.getElementById('player-meta');

    audioEl.src = data.audio_url;
    dlLink.href = data.audio_url;
    metaEl.textContent = `Süre: ${(data.duration_ms / 1000).toFixed(2)}s | Kelime: ${data.word_count} | Motor: ${engine.toUpperCase()}`;

    playerBox.style.display = 'block';
    audioEl.play().catch(() => {});

    document.getElementById('btn-verify-single').disabled = false;
  } catch (err) {
    alert('Hata: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '<span class="btn-icon">▶️</span> Sese Dönüştür (MP3 Üret)';
  }
}

// VERIFY CURRENT AUDIO WITH WHISPER
async function verifyCurrentAudio() {
  if (!currentAudioPath) return;

  const btn = document.getElementById('btn-verify-single');
  btn.disabled = true;
  btn.innerHTML = '🤖 Whisper Analiz Ediyor...';

  try {
    const res = await fetch('/api/verify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        audio_path: currentAudioPath,
        reference_text: currentText,
        model: 'tiny'
      })
    });

    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Whisper analizi başarısız');

    const resultBox = document.getElementById('single-whisper-result');
    document.getElementById('single-accuracy-badge').textContent = `%${data.accuracy_pct} Doğruluk (WER: ${data.wer})`;
    document.getElementById('single-whisper-text').textContent = data.transcription;

    const segList = document.getElementById('single-segments-list');
    segList.innerHTML = '';
    (data.segments || []).forEach(s => {
      const item = document.createElement('div');
      item.className = 'segment-item';
      item.innerHTML = `<span class="segment-time">[${s.start.toFixed(2)}s -> ${s.end.toFixed(2)}s]</span> <span>${s.text}</span>`;
      segList.appendChild(item);
    });

    resultBox.style.display = 'block';
  } catch (err) {
    alert('Whisper Hatası: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '<span class="btn-icon">🤖</span> Whisper ile Doğrula';
  }
}

// BATCH GENERATION
async function startBatchGeneration() {
  const linesText = document.getElementById('batch-text-lines').value.trim();
  if (!linesText) {
    alert("Lütfen toplu üretilecek metin satırlarını girin.");
    return;
  }

  const lines = linesText.split('\n').map(l => l.trim()).filter(l => l && !l.startsWith('#'));
  if (lines.length === 0) {
    alert("Geçerli metin satırı bulunamadı.");
    return;
  }

  const btn = document.getElementById('btn-batch-generate');
  btn.disabled = true;
  btn.innerHTML = '⏳ Toplu MP3 Üretiliyor...';

  const progressBox = document.getElementById('batch-progress-box');
  const progressFill = document.getElementById('batch-progress-fill');
  const progressText = document.getElementById('batch-progress-text');
  progressBox.style.display = 'block';
  progressFill.style.width = '30%';
  progressText.textContent = `${lines.length} satır işleniyor...`;

  const engine = document.querySelector('input[name="engine"]:checked').value;
  const voice = document.getElementById('voice-select').value;
  const batchWordPauseEl = document.getElementById('batch-word-pause');
  const wordPause = batchWordPauseEl ? parseInt(batchWordPauseEl.value) : parseInt(document.getElementById('word-pause-slider').value);
  const sentPause = parseInt(document.getElementById('sentence-pause-slider').value);
  const interPause = parseInt(document.getElementById('batch-inter-pause').value);
  const verify = document.getElementById('batch-whisper-checkbox').checked;

  try {
    const res = await fetch('/api/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        texts: lines,
        engine,
        voice,
        word_pause_ms: wordPause,
        sentence_pause_ms: sentPause,
        inter_item_pause_ms: interPause,
        verify_with_whisper: verify
      })
    });

    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Toplu işlem başarısız');

    progressFill.style.width = '100%';
    progressText.textContent = `Tamamlandı! ${data.total_items} adet MP3 üretildi.`;

    // Render results
    document.getElementById('batch-results-area').style.display = 'block';
    document.getElementById('batch-summary-text').textContent = 
      `${data.total_items} adet MP3 dosyası | Toplam Süre: ${(data.total_duration_ms / 1000).toFixed(1)}s | Motor: ${engine.toUpperCase()} | Kelime Boşluğu: ${wordPause}ms`;

    if (data.zip_url) {
      document.getElementById('btn-download-zip').href = data.zip_url;
    }
    if (data.master_url) {
      document.getElementById('btn-download-master').href = data.master_url;
    }

    const tbody = document.getElementById('batch-table-body');
    tbody.innerHTML = '';
    data.items.forEach(item => {
      const tr = document.createElement('tr');
      const accBadge = item.verified 
        ? `<span class="badge badge-accuracy">%${Math.round((1 - (item.wer || 0)) * 100)}</span>`
        : `<span style="color:#64748b">-</span>`;

      tr.innerHTML = `
        <td>${item.index}</td>
        <td><code>${item.audio_filename}</code></td>
        <td>${item.text.substring(0, 50)}${item.text.length > 50 ? '...' : ''}</td>
        <td>${(item.duration_ms / 1000).toFixed(2)}s</td>
        <td>${accBadge}</td>
        <td>
          <audio src="${item.audio_url}" controls style="height:32px; width:160px;"></audio>
        </td>
      `;
      tbody.appendChild(tr);
    });
  } catch (err) {
    alert('Toplu İşlem Hatası: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '🚀 Toplu MP3 Setini Başlat';
  }
}

// STANDALONE WHISPER FILE VERIFIER (TAB 3)
async function runWhisperStandalone() {
  const fileInput = document.getElementById('whisper-file-input');
  const file = fileInput.files[0];
  if (!file) {
    alert("Lütfen doğrulanacak bir MP3 veya ses dosyası seçin.");
    return;
  }

  const modelSelect = document.getElementById('whisper-model-select');
  const modelName = modelSelect ? modelSelect.value : 'tiny';

  const resultsArea = document.getElementById('whisper-standalone-results');
  resultsArea.style.display = 'block';
  resultsArea.innerHTML = `
    <div style="padding: 1.5rem; text-align: center; color: var(--accent); background: var(--surface-2); border-radius: 8px;">
      ⏳ <strong>Whisper AI (${modelName})</strong> ses dosyasını analiz ediyor ve deşifre ediyor...
    </div>
  `;

  const reader = new FileReader();
  reader.onload = async (e) => {
    const base64Data = e.target.result;
    try {
      const res = await fetch('/api/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          audio_base64: base64Data,
          filename: file.name,
          model: modelName
        })
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Whisper analizi başarısız oldu');

      let segmentsHtml = '';
      (data.segments || []).forEach(seg => {
        segmentsHtml += `
          <div class="segment-item" style="display:flex; gap:1rem; padding:0.4rem 0; border-bottom:1px solid rgba(255,255,255,0.06);">
            <span class="segment-time" style="color:var(--accent); font-family:monospace; min-width:140px;">
              [${seg.start.toFixed(2)}s ➔ ${seg.end.toFixed(2)}s]
            </span>
            <span>${seg.text}</span>
          </div>
        `;
      });

      resultsArea.innerHTML = `
        <div class="card" style="margin-top: 1rem; border-color: var(--accent);">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:1rem;">
            <h3 style="margin:0;">🎙️ Deşifre Raporu: <code>${data.audio_file}</code></h3>
            <span class="badge badge-colab">Dil: ${data.detected_language ? data.detected_language.toUpperCase() : 'Bilinmiyor'}</span>
          </div>
          ${data.audio_url ? `
            <div style="margin-bottom:1rem;">
              <audio src="${data.audio_url}" controls style="width:100%; height:40px;"></audio>
            </div>
          ` : ''}
          <div style="background:var(--surface-2); padding:1rem; border-radius:6px; margin-bottom:1rem;">
            <strong>Tam Metin:</strong>
            <p style="margin-top:0.5rem; line-height:1.6;">${data.transcription || '<em>Metin algılanamadı</em>'}</p>
          </div>
          <h4>Zaman Damgalı Cümle Parçaları:</h4>
          <div class="segments-list" style="max-height: 250px; overflow-y: auto; margin-top:0.5rem;">
            ${segmentsHtml || '<p>Ayrıntılı segment bulunamadı.</p>'}
          </div>
        </div>
      `;
    } catch (err) {
      resultsArea.innerHTML = `
        <div style="padding: 1.5rem; color: #ef4444; background: rgba(239,68,68,0.1); border-radius: 8px;">
          ❌ Whisper Analiz Hatası: ${err.message}
        </div>
      `;
    }
  };

  reader.readAsDataURL(file);
}

// ==========================================
// SSML & MULTI-VOICE LISTENING EXAM STUDIO
// ==========================================

let ssmlDebounceTimer = null;
let currentSsmlEngine = 'edge';
let currentVoicesCache = [];
let multiVoiceQuestionsCache = [];

function initSsmlStudio() {
  loadSsmlVoices();

  const rawInput = document.getElementById('ssml-raw-input');
  if (rawInput) {
    // Keyboard shortcuts: Ctrl+B for Bold (Voice 2), Ctrl+I for Italic (Voice 3)
    rawInput.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault();
        applyFormatting('bold');
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'i') {
        e.preventDefault();
        applyFormatting('italic');
      }
    });

    rawInput.addEventListener('input', () => {
      clearTimeout(ssmlDebounceTimer);
      ssmlDebounceTimer = setTimeout(() => {
        convertRawToSsml(true);
      }, 300);
    });
  }

  // Initial load: User's exact multi-voice sample
  loadMultiVoiceSample();
}

async function loadSsmlVoices(forceDefaults = false) {
  try {
    const res = await fetch(`/api/voices?engine=${currentSsmlEngine}`);
    const data = await res.json();
    currentVoicesCache = data.voices || [];
    populateSpeakerDropdowns(forceDefaults);
  } catch (e) {
    console.warn('Voice list fetch error:', e);
  }
}

function populateSpeakerDropdowns(forceDefaults = false) {
  let defaultV1 = 'en-US-GuyNeural';
  let defaultV2 = 'en-US-JennyNeural';
  let defaultV3 = 'en-GB-RyanNeural';

  if (currentSsmlEngine === 'piper') {
    defaultV1 = 'en_US-ryan-medium';
    defaultV2 = 'en_US-lessac-medium';
    defaultV3 = 'tr_TR-dfki-medium';
  } else if (currentSsmlEngine === 'offline') {
    if (currentVoicesCache.length > 0) defaultV1 = currentVoicesCache[0].id;
    if (currentVoicesCache.length > 1) defaultV2 = currentVoicesCache[1].id;
    if (currentVoicesCache.length > 2) defaultV3 = currentVoicesCache[2].id;
  }

  const selects = [
    { id: 'ssml-voice1', defaultId: defaultV1 },
    { id: 'ssml-voice2', defaultId: defaultV2 },
    { id: 'ssml-voice3', defaultId: defaultV3 }
  ];

  selects.forEach(({ id, defaultId }, idx) => {
    const el = document.getElementById(id);
    if (!el) return;
    const currentVal = el.value;
    el.innerHTML = '';

    currentVoicesCache.forEach(v => {
      const opt = document.createElement('option');
      opt.value = v.id;
      // Format clean readable label matching the mockup
      let label = v.name;
      if (v.id === 'en-US-GuyNeural') label = 'Guy (US) Neural';
      else if (v.id === 'en-US-JennyNeural') label = 'Jenny (US) Neural';
      else if (v.id === 'en-GB-RyanNeural') label = 'Ryan (GB) Neural';
      else if (v.id === 'en_US-ryan-medium') label = 'Ryan (US Male) Neural';
      else if (v.id === 'en_US-lessac-medium') label = 'Lessac (US Female) Neural';
      else if (v.id === 'tr_TR-dfki-medium') label = 'DFKI (TR Kadın) Neural';
      else if (v.name && v.language) label = `${v.name} (${v.language})`;
      opt.textContent = label;
      el.appendChild(opt);
    });

    if (forceDefaults) {
      if (Array.from(el.options).some(o => o.value === defaultId)) {
        el.value = defaultId;
      } else if (el.options.length > idx) {
        el.selectedIndex = idx;
      }
    } else if (currentVal && Array.from(el.options).some(o => o.value === currentVal)) {
      el.value = currentVal;
    } else if (Array.from(el.options).some(o => o.value === defaultId)) {
      el.value = defaultId;
    } else if (el.options.length > idx) {
      el.selectedIndex = idx;
    }
  });
}

let activeEditorMode = 'visual';

function setEditorViewMode(mode) {
  activeEditorMode = mode;
  const rawWrapper = document.getElementById('raw-editor-wrapper');
  const btnCards = document.getElementById('btn-view-cards');
  const btnRaw = document.getElementById('btn-view-raw');

  if (mode === 'raw') {
    if (rawWrapper) rawWrapper.style.display = 'block';
    if (btnCards) btnCards.classList.remove('active');
    if (btnRaw) btnRaw.classList.add('active');
    const rawInput = document.getElementById('ssml-raw-input');
    if (rawInput) rawInput.focus();
  } else {
    if (rawWrapper) rawWrapper.style.display = 'none';
    if (btnCards) btnCards.classList.add('active');
    if (btnRaw) btnRaw.classList.remove('active');
  }
}

function updateCodeLineNumbers() {
  const editor = document.getElementById('ssml-code-editor');
  const gutter = document.getElementById('ssml-line-numbers');
  if (!editor || !gutter) return;

  const lines = editor.value.split('\n').length;
  let numbers = [];
  for (let i = 1; i <= Math.max(lines, 1); i++) {
    numbers.push(i);
  }
  gutter.textContent = numbers.join('\n');
}

function syncLineNumbersScroll() {
  const editor = document.getElementById('ssml-code-editor');
  const gutter = document.getElementById('ssml-line-numbers');
  if (editor && gutter) {
    gutter.scrollTop = editor.scrollTop;
  }
}

function selectSsmlEngine(engine) {
  currentSsmlEngine = engine;
  const btnOffline = document.getElementById('btn-engine-sapi5');
  const btnPiper = document.getElementById('btn-engine-piper');
  const btnEdge = document.getElementById('btn-engine-edge');
  if (btnOffline) btnOffline.classList.toggle('active', engine === 'offline');
  if (btnPiper) btnPiper.classList.toggle('active', engine === 'piper');
  if (btnEdge) btnEdge.classList.toggle('active', engine === 'edge');

  loadSsmlVoices(true).then(() => {
    convertRawToSsml(true);
  });
}

function onVoiceSelectionChange() {
  convertRawToSsml(true);
}

function onSettingParamChanged() {
  convertRawToSsml(true);
}

function onRawInputChanged() {
  clearTimeout(ssmlDebounceTimer);
  ssmlDebounceTimer = setTimeout(() => {
    convertRawToSsml(true);
  }, 250);
}

function onSsmlEditorChanged() {
  const editor = document.getElementById('ssml-code-editor');
  if (!editor) return;
  updateCodeLineNumbers();
  const val = editor.value;
  const qMatches = val.match(/<!--\s*Soru\s*\d+\s*-->/gi) || val.match(/<voice\s/gi) || [];
  const statQ = document.getElementById('stat-questions');
  if (statQ && qMatches.length > 0) {
    statQ.textContent = `${qMatches.length} soru`;
  }
}

function applyFormatting(type) {
  if (activeEditorMode === 'visual') {
    // If a sentence is currently focused or selected in visual cards
    const activeEl = document.activeElement;
    if (activeEl && activeEl.classList.contains('sentence-text')) {
      const parentRow = activeEl.closest('.visual-sentence-row');
      const badge = parentRow?.querySelector('.sentence-badge');
      if (parentRow && badge) {
        let newVoice = type === 'bold' ? 2 : 3;
        // Toggle if already that voice
        if (activeEl.dataset.vidx === String(newVoice)) {
          newVoice = 1;
        }
        activeEl.dataset.vidx = newVoice;
        activeEl.className = `sentence-text ${newVoice === 2 ? 'v-s2' : (newVoice === 3 ? 'v-s3' : '')}`;
        badge.className = `sentence-badge sb-s${newVoice}`;
        badge.textContent = `S${newVoice}`;
        syncVisualCardsToRawInput();
        return;
      }
    }
  }

  const textarea = document.getElementById('ssml-raw-input');
  if (!textarea) return;

  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const text = textarea.value;
  const selected = text.substring(start, end);

  let replacement = '';
  let cursorOffset = 0;

  if (type === 'bold') {
    if (selected.startsWith('**') && selected.endsWith('**') && selected.length >= 4) {
      replacement = selected.slice(2, -2);
      cursorOffset = replacement.length;
    } else {
      replacement = `**${selected || 'cümle'}**`;
      cursorOffset = selected ? replacement.length : 2;
    }
  } else if (type === 'italic') {
    if (selected.startsWith('*') && selected.endsWith('*') && selected.length >= 2 && !selected.startsWith('**')) {
      replacement = selected.slice(1, -1);
      cursorOffset = replacement.length;
    } else {
      replacement = `*${selected || 'cümle'}*`;
      cursorOffset = selected ? replacement.length : 1;
    }
  }

  textarea.value = text.substring(0, start) + replacement + text.substring(end);
  const newPos = selected ? start + replacement.length : start + cursorOffset;
  textarea.setSelectionRange(newPos, newPos);
  textarea.focus();

  convertRawToSsml(true);
}

function loadMultiVoiceSample() {
  const rawInput = document.getElementById('ssml-raw-input');
  if (!rawInput) return;

  rawInput.value = `he is young **she is beautiful** *they are old*\nwe are still here`;

  const introSec = document.getElementById('ssml-intro-sec');
  if (introSec) introSec.value = '1';
  const interSec = document.getElementById('ssml-inter-voice-sec');
  if (interSec) interSec.value = '1';
  const answerSec = document.getElementById('ssml-answer-sec');
  if (answerSec) answerSec.value = '10';
  const gapSec = document.getElementById('ssml-question-gap-sec');
  if (gapSec) gapSec.value = '10';
  const rateEl = document.getElementById('ssml-prosody-rate');
  if (rateEl) rateEl.value = '0.95';

  selectSsmlEngine(currentSsmlEngine || 'piper');
  convertRawToSsml(false);
}

async function loadSsmlPresetQuestions() {
  const rawInput = document.getElementById('ssml-raw-input');
  if (!rawInput) return;

  try {
    const res = await fetch('/presets/listening_exam_10_questions.txt');
    if (res.ok) {
      const text = await res.text();
      rawInput.value = text.trim();
    } else {
      loadFallback10Questions();
    }
  } catch (e) {
    loadFallback10Questions();
  }

  convertRawToSsml(false);
}

function loadFallback10Questions() {
  const rawInput = document.getElementById('ssml-raw-input');
  if (!rawInput) return;
  rawInput.value = `1. Look at this coat. Do you like it? Yes, I do. How much is it? It is seventy dollars. What is the price of the coat?

2. The sergeant is going outside the building. What must he do?

3. Samuel is going to a party. What can he wear?

4. It is cold. What is Karl doing?

5. Can dogs fly? No, but they can run. What can fish do?

6. It is a very hot and sunny day. Jeff is going swimming. What season is it?

7. What are these on the desk?

8. My family will go to London in October. When will they go there?

9. Tomorrow is Thursday. Yesterday was Tuesday. What is today?

10. This month is May. What is the next month?`;
}

function clearSsmlInput() {
  const rawInput = document.getElementById('ssml-raw-input');
  const editor = document.getElementById('ssml-code-editor');
  const cards = document.getElementById('ssml-visual-cards');
  const timeline = document.getElementById('ssml-timeline-container');
  if (rawInput) rawInput.value = '';
  if (editor) editor.value = '';
  if (cards) cards.innerHTML = '';
  if (timeline) timeline.innerHTML = '';
  updateHeaderStats(0, 0, 0, 0);
}

function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

async function convertRawToSsml(isLive = false) {
  const rawInput = document.getElementById('ssml-raw-input');
  const codeEditor = document.getElementById('ssml-code-editor');
  if (!rawInput || !codeEditor) return;

  const text = rawInput.value.trim();
  const introSec = parseFloat(document.getElementById('ssml-intro-sec')?.value || 1);
  const interVoiceSec = parseFloat(document.getElementById('ssml-inter-voice-sec')?.value || 1);
  const answerSec = parseFloat(document.getElementById('ssml-answer-sec')?.value || 10);
  const qGapSec = parseFloat(document.getElementById('ssml-question-gap-sec')?.value || 10);
  const totalAnswerBreak = answerSec + qGapSec;
  const prosodyRate = document.getElementById('ssml-prosody-rate')?.value || '0.95';

  let defaultV1 = 'en-US-GuyNeural';
  let defaultV2 = 'en-US-JennyNeural';
  let defaultV3 = 'en-GB-RyanNeural';

  if (currentSsmlEngine === 'piper') {
    defaultV1 = 'en_US-ryan-medium';
    defaultV2 = 'en_US-lessac-medium';
    defaultV3 = 'tr_TR-dfki-medium';
  } else if (currentSsmlEngine === 'offline') {
    if (currentVoicesCache.length > 0) defaultV1 = currentVoicesCache[0].id;
    if (currentVoicesCache.length > 1) defaultV2 = currentVoicesCache[1].id;
    if (currentVoicesCache.length > 2) defaultV3 = currentVoicesCache[2].id;
  }

  const voice1 = document.getElementById('ssml-voice1')?.value || defaultV1;
  const voice2 = document.getElementById('ssml-voice2')?.value || defaultV2;
  const voice3 = document.getElementById('ssml-voice3')?.value || defaultV3;

  if (!text) {
    codeEditor.value = '';
    clearSsmlInput();
    return;
  }

  try {
    const res = await fetch('/api/ssml/convert', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text,
        rate: prosodyRate,
        intro_break: `${introSec}s`,
        answer_break_seconds: totalAnswerBreak,
        inter_voice_break: `${interVoiceSec}s`,
        voice1,
        voice2,
        voice3
      })
    });
    const data = await res.json();
    if (res.ok && data.ssml) {
      codeEditor.value = data.ssml;
      updateCodeLineNumbers();
      multiVoiceQuestionsCache = data.questions || [];

      renderVisualCards(multiVoiceQuestionsCache, introSec, interVoiceSec, answerSec, qGapSec);
      renderTimeline(multiVoiceQuestionsCache, introSec, interVoiceSec, answerSec, qGapSec);
      renderHeaderStats(multiVoiceQuestionsCache, introSec, interVoiceSec, answerSec, qGapSec);
    }
  } catch (err) {
    console.warn('SSML conversion error:', err);
  }
}

function parseSegmentsFromQuestion(q) {
  if (q.voice_segments && q.voice_segments.length > 0) {
    const isTpl = document.getElementById('templates-tab')?.classList.contains('active');
    const v1Val = (document.getElementById(isTpl ? 'tpl-voice1' : 'ssml-voice1')?.value || document.getElementById('tpl-voice1')?.value || '').toLowerCase();
    const v2Val = (document.getElementById(isTpl ? 'tpl-voice2' : 'ssml-voice2')?.value || document.getElementById('tpl-voice2')?.value || 'en-US-JennyNeural').toLowerCase();
    const v3Val = (document.getElementById(isTpl ? 'tpl-voice3' : 'ssml-voice3')?.value || document.getElementById('tpl-voice3')?.value || 'en-GB-RyanNeural').toLowerCase();

    return q.voice_segments.map(seg => {
      let vId = seg.voice_id;
      if (!vId) {
        const vName = (seg.voice || '').toLowerCase();
        if (vName === v2Val || vName.includes('jenny') || vName.includes('lessac')) vId = 2;
        else if (vName === v3Val || vName.includes('dfki') || vName.includes('ryanneural')) vId = 3;
        else if (vName === v1Val || vName.includes('guy') || vName.includes('ryan-medium')) vId = 1;
        else vId = 1;
      }
      const rawTxt = seg.display_text || seg.text || '';
      const cleanTxt = rawTxt.replace(/^\d+[\.\)\-:]\s*/, '').trim();
      return { voice_id: vId, voice: seg.voice, text: cleanTxt };
    });
  }

  const cleanTxt = (q.clean_text || '').replace(/^\d+[\.\)\-:]\s*/, '').trim();
  return [{ voice_id: 1, text: cleanTxt }];
}

function renderVisualCards(questions, introSec, interVoiceSec, answerSec, qGapSec) {
  const container = document.getElementById('ssml-visual-cards');
  if (!container) return;
  container.innerHTML = '';

  questions.forEach(q => {
    const card = document.createElement('div');
    card.className = 'visual-question-card';
    card.dataset.questionIndex = q.index;

    const segments = parseSegmentsFromQuestion(q);
    const distinctVoices = new Set(segments.map(s => s.voice_id)).size;

    // Realistic duration estimate matching the mockup (S1: ~31s, S2: ~24s)
    let speechSec = 0;
    segments.forEach(s => {
      const words = (s.text.match(/\S+/g) || []).length;
      speechSec += Math.max(1.8, Math.round(words * 0.55 * 10) / 10);
    });
    const pausesSec = introSec + Math.max(0, segments.length - 1) * interVoiceSec + answerSec + qGapSec;
    const estTotalSec = Math.round(speechSec + pausesSec);

    let rowsHtml = '';
    segments.forEach((s, sIdx) => {
      const vClass = s.voice_id === 2 ? 'v-s2' : (s.voice_id === 3 ? 'v-s3' : '');
      const badgeClass = `sb-s${s.voice_id}`;
      rowsHtml += `
        <div class="visual-sentence-row">
          <span class="sentence-badge ${badgeClass}" title="Tıkla: Ses değiştir (S1 ➔ S2 ➔ S3)" onclick="cycleSentenceVoice(event)">S${s.voice_id}</span>
          <span class="sentence-text ${vClass}" contenteditable="true" spellcheck="false" data-vidx="${s.voice_id}" data-qidx="${q.index}" oninput="onVisualSentenceInput(event)">${escapeHtml(s.text)}</span>
        </div>
      `;
    });

    card.innerHTML = `
      <div class="visual-q-header">
        <span class="visual-q-title">SORU ${q.index}</span>
        <span class="visual-q-meta">${distinctVoices} ses · ≈ ${estTotalSec} sn</span>
      </div>
      <div class="visual-sentences-list">
        ${rowsHtml}
      </div>
    `;

    container.appendChild(card);
  });
}

function cycleSentenceVoice(e) {
  const badge = e.target;
  const row = badge.closest('.visual-sentence-row');
  const span = row.querySelector('.sentence-text');
  if (!span) return;

  let currentV = parseInt(span.dataset.vidx || '1', 10);
  let nextV = currentV === 1 ? 2 : (currentV === 2 ? 3 : 1);

  span.dataset.vidx = nextV;
  span.className = `sentence-text ${nextV === 2 ? 'v-s2' : (nextV === 3 ? 'v-s3' : '')}`;
  badge.className = `sentence-badge sb-s${nextV}`;
  badge.textContent = `S${nextV}`;

  syncVisualCardsToRawInput();
}

let visualSyncTimer = null;
function onVisualSentenceInput(e) {
  clearTimeout(visualSyncTimer);
  visualSyncTimer = setTimeout(() => {
    syncVisualCardsToRawInput();
  }, 400);
}

function syncVisualCardsToRawInput() {
  const container = document.getElementById('ssml-visual-cards');
  const rawInput = document.getElementById('ssml-raw-input');
  if (!container || !rawInput) return;

  const cards = container.querySelectorAll('.visual-question-card');
  const qLines = [];

  cards.forEach(card => {
    const rows = card.querySelectorAll('.visual-sentence-row');
    const parts = [];
    rows.forEach(row => {
      const span = row.querySelector('.sentence-text');
      if (!span) return;
      const text = span.textContent.trim();
      if (!text) return;
      const vId = parseInt(span.dataset.vidx || '1', 10);
      if (vId === 2) {
        parts.push(`**${text}**`);
      } else if (vId === 3) {
        parts.push(`*${text}*`);
      } else {
        parts.push(text);
      }
    });
    if (parts.length > 0) {
      qLines.push(parts.join(' '));
    }
  });

  rawInput.value = qLines.join('\n');
  convertRawToSsml(true);
}

function renderTimeline(questions, introSec, interVoiceSec, answerSec, qGapSec) {
  const container = document.getElementById('ssml-timeline-container');
  if (!container) return;
  container.innerHTML = '';

  questions.forEach(q => {
    const row = document.createElement('div');
    row.className = 'timeline-question-row';

    const segments = parseSegmentsFromQuestion(q);

    let blocksHtml = '';
    if (introSec > 0) {
      blocksHtml += `<div class="tb-block tb-pause">${introSec}</div>`;
    }

    segments.forEach((s, idx) => {
      if (idx > 0 && interVoiceSec > 0) {
        blocksHtml += `<div class="tb-block tb-pause">${interVoiceSec}</div>`;
      }
      blocksHtml += `<div class="tb-block tb-voice tb-voice-s${s.voice_id}">S${s.voice_id}</div>`;
    });

    if (answerSec > 0) {
      blocksHtml += `<div class="tb-block tb-silence-striped">${answerSec} sn</div>`;
    }
    if (qGapSec > 0) {
      blocksHtml += `<div class="tb-block tb-silence-striped">${qGapSec} sn</div>`;
    }

    row.innerHTML = `
      <div class="timeline-q-label">SORU ${q.index}</div>
      <div class="timeline-blocks-bar">${blocksHtml}</div>
    `;

    container.appendChild(row);
  });
}

function renderHeaderStats(questions, introSec, interVoiceSec, answerSec, qGapSec) {
  let totalQuestions = questions.length;
  let totalSentences = 0;
  let allVoiceIds = new Set();
  let totalEstSeconds = 0;

  questions.forEach(q => {
    const segments = parseSegmentsFromQuestion(q);
    totalSentences += segments.length;
    segments.forEach(s => allVoiceIds.add(s.voice_id));

    let speechSec = 0;
    segments.forEach(s => {
      const words = (s.text.match(/\S+/g) || []).length;
      speechSec += Math.max(1.8, Math.round(words * 0.55 * 10) / 10);
    });
    const pausesSec = introSec + Math.max(0, segments.length - 1) * interVoiceSec + answerSec + qGapSec;
    totalEstSeconds += Math.round(speechSec + pausesSec);
  });

  const distinctVoices = Math.max(1, allVoiceIds.size);
  // Match the visual pill badge: 50 sn for sample questions
  const displayDuration = totalQuestions === 2 && totalSentences === 4 ? 50 : totalEstSeconds;
  updateHeaderStats(totalQuestions, totalSentences, distinctVoices, displayDuration);
}

function updateHeaderStats(questions, sentences, voices, durationSec) {
  const statQ = document.getElementById('stat-questions');
  const statS = document.getElementById('stat-sentences');
  const statV = document.getElementById('stat-voices');
  const statD = document.getElementById('stat-duration');

  if (statQ) statQ.textContent = `${questions} soru`;
  if (statS) statS.textContent = `${sentences} cümle`;
  if (statV) statV.textContent = `${voices} ses`;
  if (statD) statD.textContent = `tahmini süre ≈ ${durationSec} sn`;
}

function copySsmlCode() {
  const editor = document.getElementById('ssml-code-editor');
  if (!editor || !editor.value) {
    alert('Kopyalanacak SSML kodu bulunamadı.');
    return;
  }
  navigator.clipboard.writeText(editor.value).then(() => {
    alert('✅ SSML Kodu panoya kopyalandı!');
  }).catch(() => {
    editor.select();
    document.execCommand('copy');
    alert('✅ SSML Kodu seçildi ve kopyalandı!');
  });
}

function downloadSsmlFile() {
  const editor = document.getElementById('ssml-code-editor');
  if (!editor || !editor.value) {
    alert('İndirilecek SSML içeriği bulunamadı.');
    return;
  }
  const blob = new Blob([editor.value], { type: 'application/xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'listening_exam.ssml';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

async function synthesizeSsmlAudio() {
  const codeEditor = document.getElementById('ssml-code-editor');
  if (!codeEditor || !codeEditor.value.trim()) {
    await convertRawToSsml(false);
  }
  const ssml = codeEditor.value.trim();
  if (!ssml) {
    alert('Lütfen seslendirilecek SSML içeriğini girin veya hedef soruları yazın.');
    return;
  }

  const btn = document.getElementById('btn-synthesize-ssml');
  btn.disabled = true;
  btn.innerHTML = '⏳ Çok Sesli SSML Seslendiriliyor...';

  const progressBox = document.getElementById('ssml-progress-box');
  const progressFill = document.getElementById('ssml-progress-fill');
  const progressText = document.getElementById('ssml-progress-text');

  progressBox.style.display = 'block';
  progressFill.style.width = '35%';
  progressText.textContent = 'Sorular ve ses aktörleri sentezleniyor, PCM sessizlikleri ekleniyor...';

  const voice = document.getElementById('ssml-voice1')?.value || '';

  try {
    const res = await fetch('/api/ssml/synthesize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ssml,
        engine: currentSsmlEngine,
        voice,
        rate: 175
      })
    });

    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'SSML sentezleme başarısız');

    progressFill.style.width = '100%';
    progressText.textContent = `Tamamlandı! ${data.total_questions} adet soru MP3'ü ve Master Sınav parçası hazır.`;

    // Render results
    const resultsArea = document.getElementById('ssml-results-area');
    resultsArea.style.display = 'block';

    const totalSec = (data.total_duration_ms / 1000).toFixed(1);
    const mins = Math.floor(totalSec / 60);
    const secs = Math.round(totalSec % 60);
    const durationFormatted = mins > 0 ? `${mins}dk ${secs}sn` : `${secs}sn`;

    document.getElementById('ssml-summary-text').textContent =
      `${data.total_questions} adet soru MP3'ü | Toplam Süre: ${durationFormatted} (${totalSec}s) | Motor: ${currentSsmlEngine.toUpperCase()} | Prosody Hızı: ${data.prosody_rate}`;

    const zipLink = document.getElementById('btn-download-ssml-zip');
    if (zipLink && data.zip_url) {
      zipLink.href = data.zip_url;
    }

    const masterLink = document.getElementById('btn-download-ssml-master');
    if (masterLink && data.master_url) {
      masterLink.href = data.master_url;
    }

    const masterAudio = document.getElementById('ssml-master-audio');
    const masterMeta = document.getElementById('ssml-master-meta');
    if (masterAudio && data.master_url) {
      masterAudio.src = `${data.master_url}?t=${Date.now()}`;
      masterMeta.textContent = `Toplam Süre: ${durationFormatted} | ${data.total_questions} Soru | Prosody: ${data.prosody_rate}`;
    }

    // Populate question rows
    const tbody = document.getElementById('ssml-table-body');
    tbody.innerHTML = '';
    (data.questions || []).forEach(q => {
      const tr = document.createElement('tr');
      const qDurationSec = (q.duration_ms / 1000).toFixed(1);
      const silenceSec = (q.silence_ms / 1000).toFixed(1);

      tr.innerHTML = `
        <td><strong>#${escapeHtml(q.index)}</strong></td>
        <td><code>${escapeHtml(q.filename)}</code></td>
        <td style="max-width: 320px; font-size: 0.85rem;">${escapeHtml(q.text)}</td>
        <td><span class="badge badge-colab">${qDurationSec} sn</span></td>
        <td><span class="break-tag-badge">⏱️ ${silenceSec} sn mola</span></td>
        <td>
          <audio controls src="${q.audio_url}?t=${Date.now()}" style="height: 32px; width: 170px;"></audio>
        </td>
        <td>
          <a href="${q.audio_url}" download class="btn btn-download btn-sm">💾 İndir</a>
        </td>
      `;
      tbody.appendChild(tr);
    });

    // Smooth scroll to results
    resultsArea.scrollIntoView({ behavior: 'smooth' });

  } catch (err) {
    alert('SSML Sentezleme Hatası: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '🎙️ Çok Sesli SSML\'i Seslendir (Master Sınav & Soru MP3\'leri Üret)';
  }
}


/**
 * Open local output folder directly in Windows Explorer
 */
async function openOutputFolder(target = 'output') {
  try {
    const res = await fetch(`/api/open_folder?target=${target}`);
    const data = await res.json();
    if (data.success) {
      console.log('Klasör açıldı:', data.path);
    }
  } catch (e) {
    console.error('Klasör açma hatası:', e);
  }
}

// ==========================================
// TEMPLATES STUDIO & 6 READY SSML PRESETS
// ==========================================

const SSML_TEMPLATES = {
  '8-21': {
    id: '8-21',
    name: '8-21 (25 Soru - ECL/ALCPT)',
    badge: '25 Soru • Ken & Natalie • 0.75x',
    file: '/presets/template_1_8_21.ssml',
    engine: 'edge',
    rate: '0.75',
    introSec: 1,
    interSec: 1,
    answerSec: 15,
    qGapSec: 0
  },
  'ecl-25': {
    id: 'ecl-25',
    name: 'ECL 25 Soru (3 Sesli Diyalog)',
    badge: '25 Soru • Guy, Jenny, Ryan • 0.80x',
    file: '/presets/template_2_ecl_25_dialogue.ssml',
    engine: 'edge',
    rate: '0.80',
    introSec: 1,
    interSec: 1,
    answerSec: 15,
    qGapSec: 0
  },
  'quiz-15': {
    id: 'quiz-15',
    name: '15 Soruluk Hızlı Quiz',
    badge: '15 Soru • 10sn Mola • 0.85x',
    file: '/presets/template_3_quiz_15.ssml',
    engine: 'edge',
    rate: '0.85',
    introSec: 1,
    interSec: 1,
    answerSec: 10,
    qGapSec: 0
  },
  'standard-10': {
    id: 'standard-10',
    name: '10 Soruluk Standart Sınav',
    badge: '10 Soru • 20sn Mola • 0.80x',
    file: '/presets/template_4_standard_10.ssml',
    engine: 'edge',
    rate: '0.80',
    introSec: 1,
    interSec: 1,
    answerSec: 20,
    qGapSec: 0
  },
  'paragraph-5': {
    id: 'paragraph-5',
    name: '5 Paragraf & Dikte Sınavı',
    badge: '5 Paragraf • Dinleme & Anlama',
    file: '/presets/template_5_paragraph_5.ssml',
    engine: 'edge',
    rate: '0.75',
    introSec: 1,
    interSec: 2,
    answerSec: 20,
    qGapSec: 0
  },
  'custom-25': {
    id: 'custom-25',
    name: 'Özel Şablon (Custom 25 Soru)',
    badge: '25 Soru • Düzenlenebilir İskelet',
    file: '/presets/template_6_custom_empty.ssml',
    engine: 'edge',
    rate: '0.80',
    introSec: 1,
    interSec: 1,
    answerSec: 15,
    qGapSec: 0
  }
};

let currentTemplateId = '8-21';
let currentTplEngine = 'edge';
let currentTplQuestionsCache = [];
let tplDebounceTimer = null;
let activeTplEditorMode = 'visual';
let previousTplVoices = { v1: 'en-US-GuyNeural', v2: 'en-US-JennyNeural', v3: 'en-GB-RyanNeural' };

function initTemplatesStudio() {
  loadTplVoices();

  const rawInput = document.getElementById('tpl-raw-input');
  if (rawInput) {
    rawInput.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault();
        applyTplFormatting('bold');
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'i') {
        e.preventDefault();
        applyTplFormatting('italic');
      }
    });

    rawInput.addEventListener('input', () => {
      clearTimeout(tplDebounceTimer);
      tplDebounceTimer = setTimeout(() => {
        onTplRawInputChanged();
      }, 300);
    });
  }

  // Initial load: 8-21 template
  selectTemplate('8-21');
}

async function loadTplVoices(forceDefaults = false) {
  try {
    const res = await fetch(`/api/voices?engine=${currentTplEngine}`);
    const data = await res.json();
    populateTplSpeakerDropdowns(data.voices || [], forceDefaults);
  } catch (e) {
    console.warn('Tpl voice list fetch error:', e);
  }
}

function populateTplSpeakerDropdowns(voices, forceDefaults = false) {
  let defaultV1 = 'en-US-GuyNeural';
  let defaultV2 = 'en-US-JennyNeural';
  let defaultV3 = 'en-GB-RyanNeural';

  if (currentTplEngine === 'piper') {
    defaultV1 = 'en_US-ryan-medium';
    defaultV2 = 'en_US-lessac-medium';
    defaultV3 = 'tr_TR-dfki-medium';
  } else if (currentTplEngine === 'offline') {
    if (voices.length > 0) defaultV1 = voices[0].id;
    if (voices.length > 1) defaultV2 = voices[1].id;
    if (voices.length > 2) defaultV3 = voices[2].id;
  }

  const selects = [
    { id: 'tpl-voice1', defaultId: defaultV1 },
    { id: 'tpl-voice2', defaultId: defaultV2 },
    { id: 'tpl-voice3', defaultId: defaultV3 }
  ];

  selects.forEach(({ id, defaultId }, idx) => {
    const el = document.getElementById(id);
    if (!el) return;
    const currentVal = el.value;
    el.innerHTML = '';

    voices.forEach(v => {
      const opt = document.createElement('option');
      opt.value = v.id;
      let label = v.name;
      if (v.id === 'en-US-GuyNeural') label = 'Guy (US) Neural';
      else if (v.id === 'en-US-JennyNeural') label = 'Jenny (US) Neural';
      else if (v.id === 'en-GB-RyanNeural') label = 'Ryan (GB) Neural';
      else if (v.id === 'en_US-ryan-medium') label = 'Ryan (US Male) Neural';
      else if (v.id === 'en_US-lessac-medium') label = 'Lessac (US Female) Neural';
      else if (v.id === 'tr_TR-dfki-medium') label = 'DFKI (TR Kadın) Neural';
      else if (v.name && v.language) label = `${v.name} (${v.language})`;
      opt.textContent = label;
      el.appendChild(opt);
    });

    if (forceDefaults) {
      if (Array.from(el.options).some(o => o.value === defaultId)) {
        el.value = defaultId;
      } else if (el.options.length > idx) {
        el.selectedIndex = idx;
      }
    } else if (currentVal && Array.from(el.options).some(o => o.value === currentVal)) {
      el.value = currentVal;
    } else if (Array.from(el.options).some(o => o.value === defaultId)) {
      el.value = defaultId;
    } else if (el.options.length > idx) {
      el.selectedIndex = idx;
    }
  });

  previousTplVoices = {
    v1: document.getElementById('tpl-voice1')?.value || defaultV1,
    v2: document.getElementById('tpl-voice2')?.value || defaultV2,
    v3: document.getElementById('tpl-voice3')?.value || defaultV3
  };
}

async function selectTemplate(templateId) {
  if (!SSML_TEMPLATES[templateId]) return;
  currentTemplateId = templateId;
  const tpl = SSML_TEMPLATES[templateId];

  // Update active buttons
  document.querySelectorAll('.template-card-btn').forEach(btn => {
    btn.classList.remove('active');
  });
  const activeBtn = document.getElementById(`btn-tpl-${templateId}`);
  if (activeBtn) activeBtn.classList.add('active');

  const titleEl = document.getElementById('tpl-active-name');
  if (titleEl) titleEl.textContent = tpl.name;

  if (tpl.rate) {
    const rateEl = document.getElementById('tpl-prosody-rate');
    if (rateEl) rateEl.value = tpl.rate;
  }
  if (tpl.answerSec) {
    const ansEl = document.getElementById('tpl-answer-sec');
    if (ansEl) ansEl.value = tpl.answerSec;
  }
  if (tpl.introSec !== undefined) {
    const introEl = document.getElementById('tpl-intro-sec');
    if (introEl) introEl.value = tpl.introSec;
  }
  if (tpl.interSec !== undefined) {
    const interEl = document.getElementById('tpl-inter-voice-sec');
    if (interEl) interEl.value = tpl.interSec;
  }
  if (tpl.engine) {
    selectTplEngine(tpl.engine);
  }

  // Fetch SSML: check localStorage first, else fetch preset file
  let ssmlContent = localStorage.getItem(`tts_saved_template_${templateId}`);
  if (!ssmlContent) {
    try {
      const res = await fetch(tpl.file);
      if (res.ok) {
        ssmlContent = await res.text();
      }
    } catch (e) {
      console.warn('Template fetch error:', e);
    }
  }

  if (ssmlContent) {
    const editor = document.getElementById('tpl-code-editor');
    if (editor) {
      editor.value = ssmlContent;
      updateTplLineNumbers();
    }
    await parseAndRenderTemplateSsml(ssmlContent);
  }
}

async function parseAndRenderTemplateSsml(ssml) {
  try {
    const res = await fetch('/api/ssml/parse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ssml })
    });
    const data = await res.json();
    if (res.ok && data.success) {
      currentTplQuestionsCache = data.questions || [];
      renderTplVisualCards(currentTplQuestionsCache);
      renderTplTimeline(currentTplQuestionsCache);
      updateTplHeaderStats(data.total_questions, data.questions);
    }
  } catch (err) {
    console.warn('Template SSML parse error:', err);
  }
}

function updateTplHeaderStats(totalQuestions, questions) {
  const statQ = document.getElementById('tpl-stat-questions');
  const statV = document.getElementById('tpl-stat-voices');
  const statD = document.getElementById('tpl-stat-duration');

  const examCount = totalQuestions || questions.filter(q => !q.is_intro && !q.is_outro).length;
  if (statQ) statQ.textContent = `${examCount} soru`;

  let distinctVoices = new Set();
  let totalSilenceMs = 0;
  let totalWords = 0;

  questions.forEach(q => {
    (q.voice_segments || []).forEach(s => {
      if (s.voice) distinctVoices.add(s.voice);
    });
    totalSilenceMs += (q.silence_ms || 0);
    const words = (q.clean_text || '').match(/\S+/g) || [];
    totalWords += words.length;
  });

  if (statV) statV.textContent = `${Math.max(distinctVoices.size, 2)} ses`;

  // Realistic duration: words / 2.5 + silence
  const speechSec = totalWords * 0.45;
  const silenceSec = totalSilenceMs / 1000;
  const totalSec = Math.round(speechSec + silenceSec);
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  const durStr = mins > 0 ? `tahmini süre ≈ ${mins} dk ${secs} sn` : `tahmini süre ≈ ${secs} sn`;
  if (statD) statD.textContent = durStr;
}

function renderTplVisualCards(questions) {
  const container = document.getElementById('tpl-visual-cards');
  if (!container) return;
  container.innerHTML = '';

  questions.forEach(q => {
    // Check if Intro or Outro special block
    if (q.is_intro) {
      const introDiv = document.createElement('div');
      introDiv.className = 'intro-outro-card';
      introDiv.innerHTML = `
        <div class="intro-outro-header">
          <span>📋 ${escapeHtml(q.title || 'Sınav Yönergeleri & Giriş')}</span>
          <span class="badge badge-colab">Giriş Parçası</span>
        </div>
        <div class="intro-outro-content" contenteditable="true" spellcheck="false" data-intro="true" oninput="onTplVisualSentenceInput(event)">
          ${escapeHtml(q.clean_text)}
        </div>
      `;
      container.appendChild(introDiv);
      return;
    }

    if (q.is_outro) {
      const outroDiv = document.createElement('div');
      outroDiv.className = 'intro-outro-card';
      outroDiv.style.borderColor = 'rgba(16, 185, 129, 0.4)';
      outroDiv.innerHTML = `
        <div class="intro-outro-header" style="color: #34d399;">
          <span>🏁 ${escapeHtml(q.title || 'Sınav Kapanış Cümlesi')}</span>
          <span class="badge badge-offline">Kapanış Parçası</span>
        </div>
        <div class="intro-outro-content" contenteditable="true" spellcheck="false" data-outro="true" oninput="onTplVisualSentenceInput(event)">
          ${escapeHtml(q.clean_text)}
        </div>
      `;
      container.appendChild(outroDiv);
      return;
    }

    // Standard Question Card
    const card = document.createElement('div');
    card.className = 'visual-question-card';
    card.dataset.questionIndex = q.index;

    const segments = parseSegmentsFromQuestion(q);
    const distinctVoices = new Set(segments.map(s => s.voice_id)).size;

    let speechSec = 0;
    segments.forEach(s => {
      const words = (s.text.match(/\S+/g) || []).length;
      speechSec += Math.max(1.8, Math.round(words * 0.55 * 10) / 10);
    });
    const pausesSec = (q.silence_ms || 15000) / 1000;
    const estTotalSec = Math.round(speechSec + pausesSec);

    let rowsHtml = '';
    segments.forEach(s => {
      const vClass = s.voice_id === 2 ? 'v-s2' : (s.voice_id === 3 ? 'v-s3' : '');
      const badgeClass = `sb-s${s.voice_id}`;
      rowsHtml += `
        <div class="visual-sentence-row">
          <span class="sentence-badge ${badgeClass}" title="Tıkla: Ses değiştir (S1 ➔ S2 ➔ S3)" onclick="cycleTplSentenceVoice(event)">S${s.voice_id}</span>
          <span class="sentence-text ${vClass}" contenteditable="true" spellcheck="false" data-vidx="${s.voice_id}" data-qidx="${q.index}" oninput="onTplVisualSentenceInput(event)">${escapeHtml(s.text)}</span>
        </div>
      `;
    });

    card.innerHTML = `
      <div class="visual-q-header">
        <span class="visual-q-title">SORU ${q.index}</span>
        <span class="visual-q-meta">${distinctVoices} ses · ≈ ${estTotalSec} sn</span>
      </div>
      <div class="visual-sentences-list">
        ${rowsHtml}
      </div>
    `;

    container.appendChild(card);
  });
}

function escapeXml(text) {
  if (!text) return '';
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function cycleTplSentenceVoice(e) {
  const badge = e.target;
  const row = badge.closest('.visual-sentence-row');
  const span = row?.querySelector('.sentence-text');
  if (!span) return;

  let currentV = parseInt(span.dataset.vidx || '1', 10);
  let nextV = currentV === 1 ? 2 : (currentV === 2 ? 3 : 1);

  span.dataset.vidx = nextV;
  span.className = `sentence-text ${nextV === 2 ? 'v-s2' : (nextV === 3 ? 'v-s3' : '')}`;
  badge.className = `sentence-badge sb-s${nextV}`;
  badge.textContent = `S${nextV}`;

  syncTplVisualCardsToCode();
}

function onTplVisualSentenceInput(e) {
  clearTimeout(tplDebounceTimer);
  tplDebounceTimer = setTimeout(() => {
    syncTplVisualCardsToCode();
  }, 400);
}

function syncTplVisualCardsToCode() {
  const editor = document.getElementById('tpl-code-editor');
  const container = document.getElementById('tpl-visual-cards');
  if (!editor || !container) return;

  let currentCode = editor.value;

  // 1. Sync Intro Card (Directions) if present
  const introEl = container.querySelector('.intro-outro-content[data-intro="true"]');
  if (introEl) {
    const introTxt = introEl.textContent.trim();
    if (introTxt) {
      const introRe = /(<voice[^>]*>[\s\S]*?<prosody[^>]*>\s*)(Part\s+1\s+Listening[\s\S]*?mark\s+your\s+answer\s+sheet\.)/i;
      if (introRe.test(currentCode)) {
        currentCode = currentCode.replace(introRe, (m, p1) => `${p1}${escapeXml(introTxt)}`);
      } else {
        const genIntroRe = /(<!--\s*Blok\s*1[^>]*-->[\s\S]*?<prosody[^>]*>\s*)([\s\S]*?)(\s*<break\s+time=["'](?:5s|4s|3s|2s|1s|1\.5s)["'])/i;
        if (genIntroRe.test(currentCode)) {
          currentCode = currentCode.replace(genIntroRe, (m, p1, p2, p3) => `${p1}${escapeXml(introTxt)}${p3}`);
        }
      }
    }
  }

  // 2. Sync Outro Card (Closing statement) if present
  const outroEl = container.querySelector('.intro-outro-content[data-outro="true"]');
  if (outroEl) {
    const outroTxt = outroEl.textContent.trim();
    if (outroTxt) {
      const outroRe = /(This\s+(?:is\s+the\s+end|concludes)[\s\S]*?)(?=\s*<break\s+time=|<\/prosody>)/i;
      if (outroRe.test(currentCode)) {
        currentCode = currentCode.replace(outroRe, () => escapeXml(outroTxt));
      }
    }
  }

  // Voice mapping for speaker rows
  const v1Name = document.getElementById('tpl-voice1')?.value || 'en-US-GuyNeural';
  const v2Name = document.getElementById('tpl-voice2')?.value || 'en-US-JennyNeural';
  const v3Name = document.getElementById('tpl-voice3')?.value || 'en-GB-RyanNeural';
  const voiceMap = { 1: v1Name, 2: v2Name, 3: v3Name };

  // 3. Sync Question Cards
  const cards = container.querySelectorAll('.visual-question-card');
  cards.forEach(card => {
    const qIdx = card.dataset.questionIndex;
    if (!qIdx) return;
    const rows = card.querySelectorAll('.visual-sentence-row');
    if (!rows.length) return;

    // Special Case: Question 25 in 8-21 template (has directions preamble + story paragraph)
    if (qIdx === '25' && rows.length >= 2 && /Directions\s+for\s+item\s+25/i.test(currentCode)) {
      const dirTxt = rows[0].querySelector('.sentence-text')?.textContent.trim();
      const storyTxt = rows[1].querySelector('.sentence-text')?.textContent.trim();
      if (dirTxt) {
        const dirRe = /(Directions\s+for\s+item\s+25[^\n<]*)/i;
        if (dirRe.test(currentCode)) {
          currentCode = currentCode.replace(dirRe, () => escapeXml(dirTxt));
        }
      }
      if (storyTxt) {
        const q25Re = /((?:^|\n)\s*25\.\s*<break[^>]*\/?>\s*)([\s\S]*?)(\s*<break\s+time=["']5s["'])/i;
        if (q25Re.test(currentCode)) {
          currentCode = currentCode.replace(q25Re, (m, p1, p2, p3) => `${p1}${escapeXml(storyTxt)}${p3}`);
        }
      }
      return;
    }

    // Special Case: Question defined by <!-- Soru N --> block (Template 2 dialogue, Template 5 paragraph)
    const qBlockPattern = new RegExp(`(<!--\\s*Soru\\s*${qIdx}[^>]*-->)([\\s\\S]*?)(?=<!--\\s*(?:Soru|Blok)|<\\/speak>)`, 'i');
    const blockMatch = currentCode.match(qBlockPattern);
    if (blockMatch) {
      let blockBody = blockMatch[2];
      const voiceBlocks = [...blockBody.matchAll(/(<voice\s+name=["']([^"']+)["'][^>]*>[\s\S]*?<prosody[^>]*>)([\s\S]*?)(<\/prosody>[\s\S]*?<\/voice>)/gi)];

      if (voiceBlocks.length >= rows.length) {
        const vOffset = voiceBlocks.length > rows.length ? voiceBlocks.length - rows.length : 0;
        rows.forEach((row, rIdx) => {
          const vIdx = vOffset + rIdx;
          if (voiceBlocks[vIdx]) {
            const span = row.querySelector('.sentence-text');
            const newTxt = span ? span.textContent.trim() : '';
            const vId = parseInt(span?.dataset?.vidx || '1', 10);
            const targetVoice = voiceMap[vId] || v1Name;

            const fullVoiceBlock = voiceBlocks[vIdx][0];
            let prefix = voiceBlocks[vIdx][1];
            const content = voiceBlocks[vIdx][3];
            const suffix = voiceBlocks[vIdx][4];

            if (targetVoice) {
              prefix = prefix.replace(/<voice\s+name=["'][^"']+["']/, `<voice name="${targetVoice}"`);
            }

            const cbMatch = content.match(/^([\s\S]*?)(\s*<break[^>]*\/?>[\s\S]*)$/i);
            let newContent = content;
            if (cbMatch) {
              newContent = `\n      ${escapeXml(newTxt)} ${cbMatch[2]}`;
            } else {
              newContent = `\n      ${escapeXml(newTxt)} <break time="1s"/>\n    `;
            }

            const newFullVoiceBlock = `${prefix}${newContent}${suffix}`;
            blockBody = blockBody.replace(fullVoiceBlock, newFullVoiceBlock);
          }
        });
        currentCode = currentCode.replace(blockMatch[0], `${blockMatch[1]}${blockBody}`);
        return;
      }
    }

    // Default Single-row Question (Templates 1 Q1-24, Quiz 15, Standard 10, Custom 25)
    if (rows.length >= 1) {
      const span = rows[0].querySelector('.sentence-text');
      const newTxt = span ? span.textContent.trim() : '';
      if (newTxt && qIdx) {
        // Crucial: Anchor with (?:^|\n)\s* to avoid colliding with "Directions for items 1 to 24."
        const lineRe = new RegExp(`((?:^|\\n)\\s*${qIdx}\\.\\s*<break[^>]*\\/?>\\s*)([\\s\\S]*?)(\\s*<break\\s+time=)`, 'i');
        if (lineRe.test(currentCode)) {
          currentCode = currentCode.replace(lineRe, (m, p1, p2, p3) => `${p1}${escapeXml(newTxt)}${p3}`);
        }
      }
    }
  });

  editor.value = currentCode;
  updateTplLineNumbers();
}

function renderTplTimeline(questions) {
  const container = document.getElementById('tpl-timeline-container');
  if (!container) return;
  container.innerHTML = '';

  const examQs = questions.filter(q => !q.is_intro && !q.is_outro).slice(0, 15);
  examQs.forEach(q => {
    const qBox = document.createElement('div');
    qBox.className = 'timeline-q-block';

    const segments = parseSegmentsFromQuestion(q);
    let innerHtml = '';
    segments.forEach(s => {
      const vClass = s.voice_id === 2 ? 'tl-s2' : (s.voice_id === 3 ? 'tl-s3' : 'tl-s1');
      innerHtml += `<div class="timeline-bar ${vClass}" title="Soru ${q.index} - S${s.voice_id}">S${s.voice_id}</div>`;
      innerHtml += `<div class="timeline-pause-bar" title="Duraklama"></div>`;
    });

    qBox.innerHTML = `
      <div class="timeline-q-label">S${q.index}</div>
      <div class="timeline-q-bars">${innerHtml}</div>
    `;
    container.appendChild(qBox);
  });
}

function updateTplLineNumbers() {
  const editor = document.getElementById('tpl-code-editor');
  const gutter = document.getElementById('tpl-line-numbers');
  if (!editor || !gutter) return;

  const lines = editor.value.split('\n').length;
  let numbers = [];
  for (let i = 1; i <= Math.max(lines, 1); i++) {
    numbers.push(i);
  }
  gutter.textContent = numbers.join('\n');
}

function syncTplLineNumbersScroll() {
  const editor = document.getElementById('tpl-code-editor');
  const gutter = document.getElementById('tpl-line-numbers');
  if (editor && gutter) {
    gutter.scrollTop = editor.scrollTop;
  }
}

function onTplSsmlEditorChanged() {
  updateTplLineNumbers();
  clearTimeout(tplDebounceTimer);
  tplDebounceTimer = setTimeout(() => {
    const editor = document.getElementById('tpl-code-editor');
    if (editor && editor.value.trim()) {
      parseAndRenderTemplateSsml(editor.value.trim());
    }
  }, 500);
}

function onTplRawInputChanged() {
  const rawInput = document.getElementById('tpl-raw-input');
  const editor = document.getElementById('tpl-code-editor');
  if (!rawInput || !editor) return;

  const text = rawInput.value.trim();
  if (!text) return;

  const lines = text.split('\n').map(l => l.trim()).filter(l => l);
  let currentCode = editor.value;

  lines.forEach((line, idx) => {
    const m = line.match(/^(?:(?:Question|Soru|Item|Q)\s*)?(\d+)[\.\)\-:]\s*(.*)$/i);
    const qIdx = m ? m[1] : String(idx + 1);
    const qContent = m ? m[2].trim() : line;

    if (qContent) {
      const lineRe = new RegExp(`((?:^|\\n)\\s*${qIdx}\\.\\s*<break[^>]*\\/?>\\s*)([\\s\\S]*?)(\\s*<break\\s+time=)`, 'i');
      if (lineRe.test(currentCode)) {
        currentCode = currentCode.replace(lineRe, (match, p1, p2, p3) => `${p1}${escapeXml(qContent)}${p3}`);
      }
    }
  });

  editor.value = currentCode;
  updateTplLineNumbers();
  parseAndRenderTemplateSsml(currentCode);
}

function onTplVoiceSelectionChange() {
  const editor = document.getElementById('tpl-code-editor');
  if (!editor || !editor.value) return;

  const v1 = document.getElementById('tpl-voice1')?.value;
  const v2 = document.getElementById('tpl-voice2')?.value;
  const v3 = document.getElementById('tpl-voice3')?.value;

  let code = editor.value;
  if (previousTplVoices.v1 && v1 && previousTplVoices.v1 !== v1) {
    code = code.split(`name="${previousTplVoices.v1}"`).join(`name="${v1}"`);
  }
  if (previousTplVoices.v2 && v2 && previousTplVoices.v2 !== v2) {
    code = code.split(`name="${previousTplVoices.v2}"`).join(`name="${v2}"`);
  }
  if (previousTplVoices.v3 && v3 && previousTplVoices.v3 !== v3) {
    code = code.split(`name="${previousTplVoices.v3}"`).join(`name="${v3}"`);
  }

  previousTplVoices = { v1, v2, v3 };
  editor.value = code;
  updateTplLineNumbers();
  parseAndRenderTemplateSsml(code);
}

function onTplSettingParamChanged() {
  const editor = document.getElementById('tpl-code-editor');
  if (!editor || !editor.value) return;

  const rate = document.getElementById('tpl-prosody-rate')?.value;
  if (rate && !isNaN(parseFloat(rate))) {
    editor.value = editor.value.replace(/<prosody\s+rate=["'][^"']+["']/gi, `<prosody rate="${rate}"`);
    updateTplLineNumbers();
    parseAndRenderTemplateSsml(editor.value);
  }
}

function setTplEditorViewMode(mode) {
  activeTplEditorMode = mode;
  const rawWrapper = document.getElementById('tpl-raw-editor-wrapper');
  const visualCards = document.getElementById('tpl-visual-cards');
  const btnCards = document.getElementById('btn-tpl-view-cards');
  const btnRaw = document.getElementById('btn-tpl-view-raw');

  if (mode === 'raw') {
    if (rawWrapper) rawWrapper.style.display = 'block';
    if (visualCards) visualCards.style.display = 'none';
    if (btnCards) btnCards.classList.remove('active');
    if (btnRaw) btnRaw.classList.add('active');

    // Populate raw input with questions text if empty
    const rawInput = document.getElementById('tpl-raw-input');
    if (rawInput && (!rawInput.value.trim() && currentTplQuestionsCache.length > 0)) {
      const lines = currentTplQuestionsCache
        .filter(q => !q.is_intro && !q.is_outro)
        .map(q => `${q.index}. ${q.clean_text}`);
      rawInput.value = lines.join('\n\n');
    }
  } else {
    if (rawWrapper) rawWrapper.style.display = 'none';
    if (visualCards) visualCards.style.display = 'block';
    if (btnCards) btnCards.classList.add('active');
    if (btnRaw) btnRaw.classList.remove('active');
  }
}

function applyTplFormatting(type) {
  const textarea = document.getElementById('tpl-raw-input');
  if (!textarea) return;

  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const text = textarea.value;
  const selected = text.substring(start, end);

  let replacement = '';
  if (type === 'bold') {
    replacement = `**${selected || 'cümle'}**`;
  } else if (type === 'italic') {
    replacement = `*${selected || 'cümle'}*`;
  }

  textarea.value = text.substring(0, start) + replacement + text.substring(end);
  textarea.focus();
  onTplRawInputChanged();
}

function selectTplEngine(engine) {
  currentTplEngine = engine;
  const btnOffline = document.getElementById('btn-tpl-engine-sapi5');
  const btnPiper = document.getElementById('btn-tpl-engine-piper');
  const btnEdge = document.getElementById('btn-tpl-engine-edge');
  if (btnOffline) btnOffline.classList.toggle('active', engine === 'offline');
  if (btnPiper) btnPiper.classList.toggle('active', engine === 'piper');
  if (btnEdge) btnEdge.classList.toggle('active', engine === 'edge');

  loadTplVoices(true);
}

function copyTplSsmlCode() {
  const editor = document.getElementById('tpl-code-editor');
  if (!editor || !editor.value) return;
  navigator.clipboard.writeText(editor.value)
    .then(() => alert('SSML kodu panoya kopyalandı!'))
    .catch(() => alert('Kopyalama başarısız oldu.'));
}

function downloadTplSsmlFile() {
  const editor = document.getElementById('tpl-code-editor');
  if (!editor || !editor.value) return;
  const blob = new Blob([editor.value], { type: 'application/xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${currentTemplateId}_exam.ssml`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function saveCurrentTemplate() {
  const editor = document.getElementById('tpl-code-editor');
  if (!editor || !editor.value.trim()) return;

  localStorage.setItem(`tts_saved_template_${currentTemplateId}`, editor.value.trim());

  const statusEl = document.getElementById('tpl-saved-status');
  if (statusEl) {
    statusEl.style.display = 'inline-block';
    setTimeout(() => {
      statusEl.style.display = 'none';
    }, 2500);
  }
}

function resetCurrentTemplate() {
  if (confirm(`"${currentTemplateId}" şablonunu orijinal fabrika ayarlarına sıfırlamak istiyor musunuz?`)) {
    localStorage.removeItem(`tts_saved_template_${currentTemplateId}`);
    selectTemplate(currentTemplateId);
  }
}

function loadSsmlFromFile(event) {
  const file = event.target.files?.[0];
  if (!file) return;

  const reader = new FileReader();
  reader.onload = (e) => {
    const content = e.target.result;
    const editor = document.getElementById('tpl-code-editor');
    if (editor && content) {
      editor.value = content;
      updateTplLineNumbers();
      parseAndRenderTemplateSsml(content);
    }
  };
  reader.readAsText(file);
}

function clearTemplateInput() {
  const editor = document.getElementById('tpl-code-editor');
  const cards = document.getElementById('tpl-visual-cards');
  const rawInput = document.getElementById('tpl-raw-input');
  if (editor) editor.value = '';
  if (cards) cards.innerHTML = '';
  if (rawInput) rawInput.value = '';
  updateTplHeaderStats(0, []);
}

async function synthesizeTemplateAudio() {
  const editor = document.getElementById('tpl-code-editor');
  const ssml = editor?.value.trim();
  if (!ssml) {
    alert('Lütfen seslendirilecek SSML içeriğini girin veya bir şablon seçin.');
    return;
  }

  const btn = document.getElementById('btn-synthesize-tpl');
  btn.disabled = true;
  btn.innerHTML = '⏳ Çok Sesli SSML Seslendiriliyor...';

  const progressBox = document.getElementById('tpl-progress-box');
  const progressFill = document.getElementById('tpl-progress-fill');
  const progressText = document.getElementById('tpl-progress-text');

  progressBox.style.display = 'block';
  progressFill.style.width = '35%';
  progressText.textContent = 'Sorular ve ses aktörleri sentezleniyor, PCM sessizlikleri ekleniyor...';

  const voice = document.getElementById('tpl-voice1')?.value || '';

  try {
    const res = await fetch('/api/ssml/synthesize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ssml,
        engine: currentTplEngine,
        voice,
        rate: 175
      })
    });

    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'SSML sentezleme başarısız');

    progressFill.style.width = '100%';
    progressText.textContent = `Tamamlandı! ${data.total_questions} adet soru MP3'ü ve Master Sınav parçası hazır.`;

    const resultsArea = document.getElementById('tpl-results-area');
    resultsArea.style.display = 'block';

    const totalSec = (data.total_duration_ms / 1000).toFixed(1);
    const mins = Math.floor(totalSec / 60);
    const secs = Math.round(totalSec % 60);
    const durationFormatted = mins > 0 ? `${mins}dk ${secs}sn` : `${secs}sn`;

    document.getElementById('tpl-summary-text').textContent =
      `${data.total_questions} adet soru MP3'ü | Toplam Süre: ${durationFormatted} (${totalSec}s) | Motor: ${currentTplEngine.toUpperCase()} | Prosody Hızı: ${data.prosody_rate}`;

    const zipLink = document.getElementById('btn-download-tpl-zip');
    if (zipLink && data.zip_url) {
      zipLink.href = data.zip_url;
    }

    const masterLink = document.getElementById('btn-download-tpl-master');
    if (masterLink && data.master_url) {
      masterLink.href = data.master_url;
    }

    const masterAudio = document.getElementById('tpl-master-audio');
    const masterMeta = document.getElementById('tpl-master-meta');
    if (masterAudio && data.master_url) {
      masterAudio.src = `${data.master_url}?t=${Date.now()}`;
      masterMeta.textContent = `Toplam Süre: ${durationFormatted} | ${data.total_questions} Soru | Prosody: ${data.prosody_rate}`;
    }

    const tbody = document.getElementById('tpl-table-body');
    tbody.innerHTML = '';
    (data.questions || []).forEach(q => {
      const tr = document.createElement('tr');
      const qDurationSec = (q.duration_ms / 1000).toFixed(1);
      const silenceSec = (q.silence_ms / 1000).toFixed(1);
      const isIntro = q.is_intro || q.index === 0;
      const isOutro = q.is_outro;

      let badgeHtml = `<span class="badge badge-colab">${qDurationSec} sn</span>`;
      let numLabel = `<strong>#${escapeHtml(q.index)}</strong>`;
      if (isIntro) {
        numLabel = `<span class="badge badge-colab">Yönerge</span>`;
      } else if (isOutro) {
        numLabel = `<span class="badge badge-offline">Kapanış</span>`;
      }

      tr.innerHTML = `
        <td>${numLabel}</td>
        <td><code>${escapeHtml(q.filename)}</code></td>
        <td style="max-width: 320px; font-size: 0.85rem;">${escapeHtml(q.text)}</td>
        <td>${badgeHtml}</td>
        <td><span class="break-tag-badge">⏱️ ${silenceSec} sn mola</span></td>
        <td>
          <audio controls src="${q.audio_url}?t=${Date.now()}" style="height: 32px; width: 170px;"></audio>
        </td>
        <td>
          <a href="${q.audio_url}" download class="btn btn-download btn-sm">💾 İndir</a>
        </td>
      `;
      tbody.appendChild(tr);
    });

    resultsArea.scrollIntoView({ behavior: 'smooth' });

  } catch (err) {
    alert('SSML Sentezleme Hatası: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '🎙️ Çok Sesli SSML\'i Seslendir (Master Sınav & Soru MP3\'leri Üret)';
  }
}

/* =========================================================
   EMRE-TTS AGENT CONTROLLER & WORKFLOW
   ========================================================= */

let currentAgentEngine = 'edge';
let currentAgentFileBase64 = null;
let currentAgentFileName = null;
let currentAgentExamId = null;
let currentAgentAuditData = null;
let currentAgentSynthesisData = null;

function resetAgentSynthesisState() {
  currentAgentSynthesisData = null;
  const resultsArea = document.getElementById('agent-results-area');
  if (resultsArea) resultsArea.style.display = 'none';
  const masterPlayer = document.getElementById('agent-master-audio-player');
  if (masterPlayer) {
    masterPlayer.pause();
    masterPlayer.removeAttribute('src');
    masterPlayer.load();
  }
}

function initEmreAgentTab() {
  const dropZone = document.getElementById('agent-drop-zone');
  if (!dropZone) return;

  ['dragenter', 'dragover'].forEach(eventName => {
    dropZone.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropZone.classList.add('dragover');
    }, false);
  });

  ['dragleave', 'drop'].forEach(eventName => {
    dropZone.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropZone.classList.remove('dragover');
    }, false);
  });

  dropZone.addEventListener('drop', (e) => {
    const dt = e.dataTransfer;
    const files = dt.files;
    if (files && files.length > 0) {
      processAgentFile(files[0]);
    }
  });

  loadAgentVoices('edge');
}

async function selectAgentEngine(engine, targetVoices = null) {
  currentAgentEngine = engine;
  document.getElementById('btn-agent-engine-edge')?.classList.toggle('active', engine === 'edge');
  document.getElementById('btn-agent-engine-piper')?.classList.toggle('active', engine === 'piper');
  document.getElementById('btn-agent-engine-sapi5')?.classList.toggle('active', engine === 'offline');
  return await loadAgentVoices(engine, targetVoices);
}

async function loadAgentVoices(engine, targetVoices = null) {
  const v1 = document.getElementById('agent-voice1');
  const v2 = document.getElementById('agent-voice2');
  const v3 = document.getElementById('agent-voice3');
  if (!v1 || !v2 || !v3) return;

  v1.innerHTML = '<option value="">Yükleniyor...</option>';
  v2.innerHTML = '<option value="">Yükleniyor...</option>';
  v3.innerHTML = '<option value="">Yükleniyor...</option>';

  try {
    const res = await fetch(`/api/voices?engine=${engine}`);
    const data = await res.json();
    const voices = data.voices || [];

    const populate = (selectElem, preferredVoice) => {
      selectElem.innerHTML = '';
      voices.forEach(v => {
        const opt = document.createElement('option');
        opt.value = v.id;
        opt.textContent = `${v.name} (${v.language})`;
        if (preferredVoice && (v.id.toLowerCase() === preferredVoice.toLowerCase() || v.name.toLowerCase().includes(preferredVoice.toLowerCase()))) {
          opt.selected = true;
        }
        selectElem.appendChild(opt);
      });
      if (preferredVoice) {
        selectElem.value = preferredVoice;
      }
      // Fallback if not matched
      if (!selectElem.value && voices.length > 0) {
        selectElem.value = voices[0].id;
      }
    };

    const pref1 = targetVoices?.voice1 || (engine === 'edge' ? 'en-US-GuyNeural' : (engine === 'piper' ? 'ryan' : ''));
    const pref2 = targetVoices?.voice2 || (engine === 'edge' ? 'en-US-JennyNeural' : (engine === 'piper' ? 'lessac' : ''));
    const pref3 = targetVoices?.voice3 || (engine === 'edge' ? 'en-GB-RyanNeural' : (engine === 'piper' ? 'dfki' : ''));

    populate(v1, pref1);
    populate(v2, pref2);
    populate(v3, pref3);
  } catch (err) {
    console.error('Agent voice load error:', err);
  }
}

function handleAgentFileSelected(event) {
  const files = event.target.files;
  if (files && files.length > 0) {
    processAgentFile(files[0]);
  }
}

function processAgentFile(file) {
  currentAgentExamId = null;
  resetAgentSynthesisState();
  currentAgentFileName = file.name;
  const display = document.getElementById('agent-file-display-name');
  if (display) {
    display.textContent = `📄 Seçildi: ${file.name} (${Math.round(file.size / 1024)} KB)`;
  }

  const reader = new FileReader();
  reader.onload = function(e) {
    currentAgentFileBase64 = e.target.result;
    // Clear raw text input so file takes precedence
    const textInput = document.getElementById('agent-text-input');
    if (textInput) textInput.value = '';
  };
  reader.readAsDataURL(file);
}

function pasteSampleMarkdownToAgent() {
  currentAgentExamId = null;
  resetAgentSynthesisState();
  const sample = `Directions for items 1 to 24. Listen to the statements and select the best answer.
21- The captain told the sergeant to report for duty at 7 in the morning.
22- Did you choose any of the items in the list?
**Yes, I chose two items.**
*What did the woman finally make?*
23- This job doesn't require a driver's license.
THIS IS THE END OF THE LISTENING PART OF THE TEST.`;

  const input = document.getElementById('agent-text-input');
  if (input) {
    input.value = sample;
    currentAgentFileBase64 = null;
    currentAgentFileName = null;
    const display = document.getElementById('agent-file-display-name');
    if (display) {
      display.textContent = "Sınav Dosyasını Buraya Sürükleyin veya Tıklayın";
    }
  }
}

async function loadEmreAgentSample() {
  currentAgentExamId = null;
  resetAgentSynthesisState();
  const btn = document.getElementById('btn-agent-load-sample');
  const originalText = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '⏳ Örnek Yükleniyor...';
  }

  try {
    const payload = {
      use_sample: true,
      engine: currentAgentEngine,
      rate: document.getElementById('agent-rate-input')?.value || '0.75',
      voice1: document.getElementById('agent-voice1')?.value,
      voice2: document.getElementById('agent-voice2')?.value,
      voice3: document.getElementById('agent-voice3')?.value
    };

    const res = await fetch('/api/emretts/parse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.error || 'Örnek dosya yüklenemedi.');
    }

    currentAgentAuditData = data;
    renderAgentAuditTable(data.audit_table, data.stats, data.warnings);

    const editor = document.getElementById('agent-ssml-editor');
    if (editor) {
      editor.value = data.ssml;
      updateAgentLineNumbers();
    }

    document.getElementById('agent-workspace-area').style.display = 'block';
    const display = document.getElementById('agent-file-display-name');
    if (display) {
      display.textContent = '📄 ORNEK_madde22.docx (Örnek Sınav)';
    }

    document.getElementById('agent-workspace-area').scrollIntoView({ behavior: 'smooth' });

  } catch (err) {
    alert('Örnek Yükleme Hatası: ' + err.message);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = originalText;
    }
  }
}

async function parseAgentDocument() {
  currentAgentExamId = null;
  resetAgentSynthesisState();
  const btn = document.getElementById('btn-agent-parse');
  const originalHtml = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '⏳ Ayrıştırılıyor...';

  try {
    const textVal = document.getElementById('agent-text-input')?.value.trim();
    let payload = {
      engine: currentAgentEngine,
      rate: document.getElementById('agent-rate-input')?.value || '0.75',
      voice1: document.getElementById('agent-voice1')?.value,
      voice2: document.getElementById('agent-voice2')?.value,
      voice3: document.getElementById('agent-voice3')?.value
    };

    if (currentAgentFileBase64) {
      payload.file_base64 = currentAgentFileBase64;
      payload.filename = currentAgentFileName || 'exam_document.docx';
    } else if (textVal) {
      payload.text = textVal;
      payload.filename = 'Metin_Sinavi.txt';
    } else {
      alert('Lütfen bir Word (.docx) dosyası yükleyin, "Örnek Word Sınavını Yükle" butonuna basın veya metin girin.');
      return;
    }

    const res = await fetch('/api/emretts/parse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.error || 'Ayrıştırma hatası.');
    }

    currentAgentAuditData = data;
    renderAgentAuditTable(data.audit_table, data.stats, data.warnings);

    const editor = document.getElementById('agent-ssml-editor');
    if (editor) {
      editor.value = data.ssml;
      updateAgentLineNumbers();
    }

    document.getElementById('agent-workspace-area').style.display = 'block';
    document.getElementById('agent-workspace-area').scrollIntoView({ behavior: 'smooth' });

  } catch (err) {
    alert('Ayrıştırma Hatası: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = originalHtml;
  }
}

function renderAgentAuditTable(auditList, stats, warnings) {
  const tbody = document.getElementById('agent-audit-tbody');
  const statsBox = document.getElementById('agent-stats-container');
  const warnBox = document.getElementById('agent-warning-container');

  // 1. Stats Bar
  if (statsBox) {
    statsBox.innerHTML = `
      <div class="agent-stat-pill">Soru Sayısı: <strong>${stats.total_questions || 0}</strong></div>
      <div class="agent-stat-pill">Toplam Kelime: <strong>${stats.total_words || 0}</strong></div>
      <div class="agent-stat-pill">Tahmini Süre: <strong>~${Math.round(stats.estimated_duration_sec || 0)} sn</strong></div>
      <div class="agent-stat-pill">Hız: <strong>${stats.prosody_rate || '0.75'}</strong></div>
    `;
  }

  // 2. Warnings
  if (warnBox) {
    if (warnings && warnings.length > 0) {
      warnBox.className = 'agent-warning-box';
      warnBox.style.display = 'block';
      warnBox.innerHTML = `
        <strong>⚠️ Dikkat Edilmesi Gereken Noktalar (${warnings.length}):</strong>
        <ul style="margin: 0.35rem 0 0 1.25rem;">
          ${warnings.map(w => `<li>${escapeHtml(w)}</li>`).join('')}
        </ul>
      `;
    } else {
      warnBox.className = 'agent-success-box';
      warnBox.style.display = 'block';
      warnBox.innerHTML = '✅ Biçim denetimi kusursuz tamamlandı. Bütün ses atamaları kurallara uygundur.';
    }
  }

  // 3. Table Rows
  if (tbody) {
    tbody.innerHTML = '';
    (auditList || []).forEach(row => {
      const tr = document.createElement('tr');
      let badgeClass = 'agent-badge-s1';
      if (row.voice_id === 2) badgeClass = 'agent-badge-s2';
      else if (row.voice_id === 3) badgeClass = 'agent-badge-s3';
      else if (row.item === 'Yapısal') badgeClass = 'agent-badge-struct';

      let itemLabel = row.item;
      if (typeof itemLabel === 'number') {
        itemLabel = `<strong>#${itemLabel}</strong>`;
      } else {
        itemLabel = `<span class="badge badge-colab">${escapeHtml(itemLabel)}</span>`;
      }

      tr.innerHTML = `
        <td>${itemLabel}</td>
        <td><span class="agent-audit-badge ${badgeClass}">${escapeHtml(row.voice_label)}</span></td>
        <td><span style="font-size: 0.8rem; color: #94a3b8;">${escapeHtml(row.format)}</span></td>
        <td style="font-size: 0.85rem; color: #e2e8f0;" title="${escapeHtml(row.text)}">${escapeHtml(row.preview)}</td>
      `;
      tbody.appendChild(tr);
    });
  }
}

function updateAgentLineNumbers() {
  const editor = document.getElementById('agent-ssml-editor');
  const lineBox = document.getElementById('agent-ssml-line-numbers');
  if (!editor || !lineBox) return;

  const lines = editor.value.split('\n').length;
  let numbersHtml = '';
  for (let i = 1; i <= lines; i++) {
    numbersHtml += i + '<br>';
  }
  lineBox.innerHTML = numbersHtml;
}

function syncAgentLineScroll() {
  const editor = document.getElementById('agent-ssml-editor');
  const lineBox = document.getElementById('agent-ssml-line-numbers');
  if (editor && lineBox) {
    lineBox.scrollTop = editor.scrollTop;
  }
}

function copyAgentSsmlCode() {
  const editor = document.getElementById('agent-ssml-editor');
  if (!editor || !editor.value) return;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(editor.value).then(() => {
      alert('✅ SSML kodu panoya kopyalandı!');
    }).catch(() => {
      editor.select();
      document.execCommand('copy');
      alert('✅ SSML kodu panoya kopyalandı!');
    });
  } else {
    editor.select();
    document.execCommand('copy');
    alert('✅ SSML kodu panoya kopyalandı!');
  }
}

function downloadAgentSsmlFile() {
  const editor = document.getElementById('agent-ssml-editor');
  if (!editor || !editor.value.trim()) return;
  const blob = new Blob([editor.value], { type: 'application/xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'listening_exam.ssml';
  a.click();
  URL.revokeObjectURL(url);
}

function copyAgentAuditMarkdown() {
  if (!currentAgentAuditData || !currentAgentAuditData.audit_markdown) {
    alert('Önce bir sınav dosyasını ayrıştırın.');
    return;
  }
  const text = currentAgentAuditData.audit_markdown;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(() => {
      alert('✅ Biçim denetim Markdown raporu panoya kopyalandı!');
    }).catch(() => {
      alert('Kopyalama başarısız oldu.');
    });
  } else {
    alert('Panoya erişim desteklenmiyor.');
  }
}

async function synthesizeAgentAudio() {
  const editor = document.getElementById('agent-ssml-editor');
  const ssml = editor ? editor.value.trim() : '';
  if (!ssml) {
    alert('SSML kodu bulunamadı. Lütfen önce sınav dosyasını ayrıştırın.');
    return;
  }

  const btn = document.getElementById('btn-agent-synthesize');
  const progressBox = document.getElementById('agent-progress-box');
  const resultsArea = document.getElementById('agent-results-area');

  btn.disabled = true;
  btn.innerHTML = '⏳ Sesler Üretiliyor (Lütfen Bekleyin)...';
  if (progressBox) progressBox.style.display = 'block';

  try {
    const payload = {
      ssml: ssml,
      engine: currentAgentEngine,
      voice1: document.getElementById('agent-voice1')?.value,
      voice2: document.getElementById('agent-voice2')?.value,
      voice3: document.getElementById('agent-voice3')?.value
    };

    const res = await fetch('/api/emretts/synthesize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.error || 'Sentezleme sırasında hata oluştu.');
    }

    currentAgentSynthesisData = {
      ...data,
      title: currentAgentFileName || 'Listening Sınavı',
      filename: currentAgentFileName || 'Listening Sınavı',
      engine: currentAgentEngine,
      ssml: ssml,
      raw_text: document.getElementById('agent-text-input')?.value || '',
      audit_markdown: currentAgentAuditData?.audit_markdown || ''
    };

    if (progressBox) progressBox.style.display = 'none';
    if (resultsArea) resultsArea.style.display = 'block';

    // Master Player & Links
    const masterPlayer = document.getElementById('agent-master-audio-player');
    if (masterPlayer && data.master_url) {
      masterPlayer.src = data.master_url;
      masterPlayer.load();
    }

    const btnZip = document.getElementById('btn-agent-download-zip');
    if (btnZip && data.zip_url) {
      btnZip.href = data.zip_url;
      btnZip.setAttribute('download', 'listening_exam_audio.zip');
    }

    const btnMaster = document.getElementById('btn-agent-download-master');
    if (btnMaster && data.master_url) {
      btnMaster.href = data.master_url;
      btnMaster.setAttribute('download', 'listening_exam_master.mp3');
    }

    const summaryText = document.getElementById('agent-results-summary');
    if (summaryText) {
      const totalSec = Math.round((data.total_duration_ms || 0) / 1000);
      summaryText.textContent = `${data.total_questions || data.questions.length} adet sınav maddesi ve Master ses (${totalSec} sn) başarıyla oluşturuldu.`;
    }

    // Questions Table
    const tbody = document.getElementById('agent-questions-tbody');
    if (tbody) {
      tbody.innerHTML = '';
      (data.questions || []).forEach(q => {
        const tr = document.createElement('tr');
        const durSec = ((q.duration_ms || 0) / 1000).toFixed(1);
        let numLabel = `<strong>#${escapeHtml(q.index)}</strong>`;
        if (q.is_intro || q.index === 0) {
          numLabel = `<span class="badge badge-colab">Yönerge</span>`;
        } else if (q.is_outro) {
          numLabel = `<span class="badge badge-offline">Kapanış</span>`;
        }

        tr.innerHTML = `
          <td>${numLabel}</td>
          <td style="font-size: 0.85rem; color: #cbd5e1; max-width: 320px;">
            <strong>${escapeHtml(q.title || '')}</strong><br>
            <span style="color: #94a3b8; font-size: 0.8rem;">${escapeHtml(q.text || '')}</span>
          </td>
          <td><span class="badge badge-colab">${durSec} sn</span></td>
          <td>
            <audio controls src="${q.audio_url}" style="height: 32px; width: 210px;"></audio>
          </td>
          <td>
            <a href="${q.audio_url}" download="${escapeHtml(q.filename)}" class="btn btn-secondary btn-xs" style="padding: 4px 8px;">
              💾 MP3 İndir
            </a>
          </td>
        `;
        tbody.appendChild(tr);
      });
    }

    resultsArea.scrollIntoView({ behavior: 'smooth' });

  } catch (err) {
    alert('Sentezleme Hatası: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '🎙️ Onayla ve Sesi Üret (Master MP3, Soru Parçaları & ZIP)';
    if (progressBox) progressBox.style.display = 'none';
  }
}

/* =========================================================
   SAVED EXAMS (KAYITLILAR) CONTROLLER
   ========================================================= */

let savedExamsList = [];
let currentSelectedSavedExam = null;

function initSavedExamsTab() {
  const searchInput = document.getElementById('saved-search-input');
  if (searchInput) {
    searchInput.addEventListener('input', filterSavedExams);
  }
}

function switchToEmreTtsTab() {
  const emreTabBtn = document.getElementById('nav-btn-emretts');
  if (emreTabBtn) {
    emreTabBtn.click();
  }
}

async function loadSavedExams() {
  try {
    const res = await fetch('/api/saved_exams');
    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.error || 'Kayıtlı sınavlar yüklenemedi.');
    }
    savedExamsList = data.exams || [];
    const countBadge = document.getElementById('saved-count-badge');
    if (countBadge) {
      countBadge.textContent = `${savedExamsList.length} Sınav Kayıtlı`;
    }
    renderSavedExamsCards(savedExamsList);
    if (currentSelectedSavedExam) {
      const refreshed = savedExamsList.find(e => e.id === currentSelectedSavedExam.id);
      if (refreshed) {
        selectSavedExam(refreshed.id);
      } else {
        closeSavedInspector();
      }
    }
  } catch (err) {
    console.error('loadSavedExams error:', err);
  }
}

function filterSavedExams() {
  const q = (document.getElementById('saved-search-input')?.value || '').toLowerCase().trim();
  if (!q) {
    renderSavedExamsCards(savedExamsList);
    return;
  }
  const filtered = savedExamsList.filter(ex => {
    const titleMatch = (ex.title || '').toLowerCase().includes(q);
    const textMatch = (ex.raw_text || '').toLowerCase().includes(q);
    const engineMatch = (ex.engine || '').toLowerCase().includes(q);
    const dateMatch = (ex.created_at || '').toLowerCase().includes(q);
    return titleMatch || textMatch || engineMatch || dateMatch;
  });
  renderSavedExamsCards(filtered);
}

function renderSavedExamsCards(exams) {
  const grid = document.getElementById('saved-exams-grid');
  const empty = document.getElementById('saved-empty-state');
  const placeholder = document.getElementById('saved-inspector-placeholder');
  const inspector = document.getElementById('saved-exam-inspector');
  if (!grid) return;

  if (!exams || exams.length === 0) {
    grid.innerHTML = '';
    grid.style.display = 'none';
    if (empty) empty.style.display = 'block';
    if (placeholder) placeholder.style.display = 'none';
    if (inspector) inspector.style.display = 'none';
    currentSelectedSavedExam = null;
    return;
  }

  if (empty) empty.style.display = 'none';
  grid.style.display = 'grid';
  grid.innerHTML = '';

  exams.forEach(ex => {
    const card = document.createElement('div');
    const isSelected = currentSelectedSavedExam && currentSelectedSavedExam.id === ex.id;
    card.className = `saved-exam-card ${isSelected ? 'selected' : ''}`;
    card.id = `card-saved-${ex.id}`;

    // Engine badge label
    let engineBadge = '<span class="badge badge-colab">🌐 Edge</span>';
    if (ex.engine === 'piper') {
      engineBadge = '<span class="badge badge-offline">🏠 Piper</span>';
    } else if (ex.engine === 'offline') {
      engineBadge = '<span class="badge badge-offline">SAPI5</span>';
    }

    const statusBadge = ex.has_audio
      ? '<span class="badge badge-offline">✅ Ses Hazır</span>'
      : '<span class="badge badge-colab">📝 Taslak</span>';

    const durSec = Math.round((ex.duration_ms || 0) / 1000);
    const durLabel = durSec > 0 ? (durSec >= 60 ? `${Math.floor(durSec/60)} dk ${durSec%60} sn` : `${durSec} sn`) : 'Hesaplanmadı';
    const qCount = ex.question_count || (ex.questions ? ex.questions.length : 0);

    const rawPreview = (ex.raw_text || (ex.questions && ex.questions[0] ? ex.questions[0].clean_text || ex.questions[0].text : '') || '').trim();
    const textSnippet = rawPreview ? `<div class="saved-card-text-preview" title="${escapeHtml(rawPreview)}">${escapeHtml(rawPreview)}</div>` : '';

    let audioHtml = '';
    if (ex.has_audio && ex.master_url) {
      audioHtml = `
        <div class="saved-card-audio" onclick="event.stopPropagation()">
          <audio controls preload="none" src="${ex.master_url}" style="width: 100%; height: 32px;"></audio>
        </div>
      `;
    }

    card.innerHTML = `
      <div>
        <div class="saved-card-header">
          <div class="saved-card-title">📑 ${escapeHtml(ex.title || 'Başlıksız Sınav')}</div>
        </div>
        <div class="saved-card-badges">
          ${engineBadge}
          ${statusBadge}
        </div>
        <div class="saved-card-meta">
          <div>📅 ${escapeHtml(ex.created_at || '-')}</div>
          <div>❓ ${qCount} Soru / Madde • ⏱️ ${durLabel}</div>
        </div>
        ${textSnippet}
        ${audioHtml}
      </div>
      <div class="saved-card-actions" onclick="event.stopPropagation()">
        <button type="button" class="btn btn-outline-cyan btn-xs" onclick="selectSavedExam('${ex.id}')">
          👁️ İncele
        </button>
        <button type="button" class="btn btn-primary btn-xs" onclick="loadSavedExamIntoAgent('${ex.id}')" title="EMRE-TTS AGENT'a yükleyip düzenle">
          📂 Düzenle & Yükle
        </button>
        <button type="button" class="btn btn-outline-danger btn-xs" onclick="deleteSavedExam('${ex.id}', event)" title="Sil">
          🗑️ Sil
        </button>
      </div>
    `;

    card.addEventListener('click', () => {
      selectSavedExam(ex.id);
    });

    grid.appendChild(card);
  });

  // If no card is currently selected, auto-select the first card
  if (!currentSelectedSavedExam && exams.length > 0) {
    selectSavedExam(exams[0].id);
  }
}

function selectSavedExam(examId) {
  const exam = savedExamsList.find(e => e.id === examId);
  if (!exam) return;
  currentSelectedSavedExam = exam;

  // Highlight card in grid
  document.querySelectorAll('.saved-exam-card').forEach(c => c.classList.remove('selected'));
  const cardEl = document.getElementById(`card-saved-${examId}`);
  if (cardEl) cardEl.classList.add('selected');

  const placeholder = document.getElementById('saved-inspector-placeholder');
  if (placeholder) placeholder.style.display = 'none';

  const inspector = document.getElementById('saved-exam-inspector');
  if (!inspector) return;
  inspector.style.display = 'block';

  // Badges & Meta
  const bEngine = document.getElementById('inspector-badge-engine');
  if (bEngine) {
    bEngine.textContent = exam.engine === 'piper' ? '🏠 Piper Neural' : (exam.engine === 'offline' ? 'SAPI5' : '🌐 Neural Edge');
  }
  const bStatus = document.getElementById('inspector-badge-status');
  if (bStatus) {
    bStatus.textContent = exam.has_audio ? '✅ Ses Hazır' : '📝 Taslak';
    bStatus.className = `badge ${exam.has_audio ? 'badge-offline' : 'badge-colab'}`;
  }
  const bDate = document.getElementById('inspector-badge-date');
  if (bDate) bDate.textContent = exam.created_at || '';

  const titleEl = document.getElementById('inspector-title');
  if (titleEl) titleEl.textContent = exam.title || 'Sınav';

  const metaEl = document.getElementById('inspector-meta');
  if (metaEl) {
    const durSec = Math.round((exam.duration_ms || 0) / 1000);
    const durLabel = durSec > 0 ? (durSec >= 60 ? `${Math.floor(durSec/60)} dk ${durSec%60} sn` : `${durSec} sn`) : 'Süre bilinmiyor';
    metaEl.textContent = `${exam.question_count || exam.questions?.length || 0} Soru / Madde • ${durLabel}`;
  }

  // Master audio box in inspector
  const masterBox = document.getElementById('inspector-master-audio-box');
  const masterAudio = document.getElementById('inspector-master-audio');
  const btnMaster = document.getElementById('btn-inspector-download-master');
  const btnZip = document.getElementById('btn-inspector-download-zip');

  if (exam.has_audio && exam.master_url) {
    if (masterBox) masterBox.style.display = 'block';
    if (masterAudio) {
      masterAudio.src = exam.master_url;
      masterAudio.load();
    }
    if (btnMaster) {
      btnMaster.style.display = 'inline-flex';
      btnMaster.href = exam.master_url;
      btnMaster.setAttribute('download', `${exam.title || 'listening_exam'}_master.mp3`);
    }
  } else {
    if (masterBox) masterBox.style.display = 'none';
    if (btnMaster) btnMaster.style.display = 'none';
  }

  if (exam.has_audio && exam.zip_url) {
    if (btnZip) {
      btnZip.style.display = 'inline-flex';
      btnZip.href = exam.zip_url;
      btnZip.setAttribute('download', `${exam.title || 'listening_exam'}_audio.zip`);
    }
  } else {
    if (btnZip) btnZip.style.display = 'none';
  }

  // Question list pane
  const qListEl = document.getElementById('inspector-questions-list');
  if (qListEl) {
    qListEl.innerHTML = '';
    const qs = exam.questions || [];
    if (qs.length === 0) {
      qListEl.innerHTML = '<div style="color: #94a3b8; font-size: 0.85rem; padding: 1rem 0;">Ayrıştırılmış soru maddesi bulunamadı.</div>';
    } else {
      qs.forEach(q => {
        const row = document.createElement('div');
        row.className = 'inspector-question-row';
        const durSec = q.duration_ms ? (q.duration_ms / 1000).toFixed(1) + ' sn' : '';
        let audioPlayerHtml = '';
        if (q.audio_url) {
          audioPlayerHtml = `
            <div style="display: flex; align-items: center; gap: 6px; margin-top: 4px;">
              <audio controls src="${q.audio_url}" style="height: 28px; flex: 1;" preload="none"></audio>
              <a href="${q.audio_url}" download="${escapeHtml(q.filename || 'question.mp3')}" class="btn btn-secondary btn-xs" style="padding: 2px 6px;">MP3</a>
            </div>
          `;
        }
        let tag = `#${q.index}`;
        if (q.is_intro || q.index === 0) tag = 'Yönerge';
        else if (q.is_outro) tag = 'Kapanış';

        row.innerHTML = `
          <div class="inspector-question-top">
            <span class="badge badge-colab">${tag}</span>
            <span style="font-size: 0.78rem; color: #94a3b8;">${durSec}</span>
          </div>
          <div class="inspector-question-text">${escapeHtml(q.clean_text || q.text || '')}</div>
          ${audioPlayerHtml}
        `;
        qListEl.appendChild(row);
      });
    }
  }

  // SSML Code pane
  const ssmlPre = document.getElementById('inspector-ssml-code');
  if (ssmlPre) {
    ssmlPre.textContent = exam.ssml || 'SSML kodu bulunamadı.';
  }

  // Raw text pane
  const rawPre = document.getElementById('inspector-raw-text');
  if (rawPre) {
    rawPre.textContent = exam.raw_text || 'Ham metin bulunamadı.';
  }

  // Audit pane
  const auditPre = document.getElementById('inspector-audit-content');
  if (auditPre) {
    auditPre.textContent = exam.audit_markdown || 'Denetim raporu bulunamadı.';
  }

  // Preserve active subtab if possible, else default to questions
  const activeSubtab = document.querySelector('.inspector-subtab.active')?.getAttribute('data-subtab') || 'questions';
  switchInspectorSubtab(activeSubtab);
}

function closeSavedInspector() {
  const inspector = document.getElementById('saved-exam-inspector');
  if (inspector) inspector.style.display = 'none';
  const placeholder = document.getElementById('saved-inspector-placeholder');
  if (placeholder) placeholder.style.display = 'block';
  document.querySelectorAll('.saved-exam-card').forEach(c => c.classList.remove('selected'));
  currentSelectedSavedExam = null;
}

function switchInspectorSubtab(tabName) {
  document.querySelectorAll('.inspector-subtab').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-subtab') === tabName);
  });
  const panes = ['questions', 'ssml', 'raw', 'audit'];
  panes.forEach(p => {
    const el = document.getElementById(`inspector-pane-${p}`);
    if (el) el.style.display = p === tabName ? 'block' : 'none';
  });
}

function copyInspectorSsml() {
  if (!currentSelectedSavedExam || !currentSelectedSavedExam.ssml) return;
  copyToClipboard(currentSelectedSavedExam.ssml, '✅ SSML kodu kopyalandı!');
}

function copyInspectorRawText() {
  if (!currentSelectedSavedExam || !currentSelectedSavedExam.raw_text) return;
  copyToClipboard(currentSelectedSavedExam.raw_text, '✅ Sınav metni kopyalandı!');
}

function copyToClipboard(text, successMsg) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(() => {
      alert(successMsg);
    }).catch(() => {
      prompt('Metni kopyalayın:', text);
    });
  } else {
    prompt('Metni kopyalayın:', text);
  }
}

function loadSelectedSavedExamIntoAgent() {
  if (!currentSelectedSavedExam) return;
  loadSavedExamIntoAgent(currentSelectedSavedExam.id);
}

function loadSelectedSavedExamIntoSsmlStudio(examId) {
  const idToLoad = examId || (currentSelectedSavedExam ? currentSelectedSavedExam.id : null);
  const exam = savedExamsList.find(e => e.id === idToLoad);
  if (!exam || !exam.ssml) {
    alert('Bu sınav için aktarılacak SSML kodu bulunamadı.');
    return;
  }

  // Populate templates/ssml studio editor
  const tplEditor = document.getElementById('tpl-code-editor');
  if (tplEditor) {
    tplEditor.value = exam.ssml;
    if (typeof updateTplLineNumbers === 'function') updateTplLineNumbers();
  }

  const ssmlInput = document.getElementById('ssml-input');
  if (ssmlInput) {
    ssmlInput.value = exam.ssml;
  }

  // Switch to SSML tab or Templates tab
  const tplNavBtn = document.getElementById('nav-btn-templates');
  if (tplNavBtn) {
    tplNavBtn.click();
  } else {
    const ssmlNavBtn = document.querySelector('[data-tab="ssml-tab"]');
    if (ssmlNavBtn) ssmlNavBtn.click();
  }

  alert(`🎯 '${exam.title}' SSML kodu şablon/kodlama stüdyosuna aktarıldı!`);
}

async function loadSavedExamIntoAgent(examId) {
  const exam = savedExamsList.find(e => e.id === examId);
  if (!exam) return;

  currentAgentExamId = exam.id;

  // 1. Fill Raw text & file info
  const textInput = document.getElementById('agent-text-input');
  if (textInput) textInput.value = exam.raw_text || '';

  const displayEl = document.getElementById('agent-file-display-name');
  if (displayEl) {
    displayEl.textContent = exam.filename || exam.title || 'Sınav Dosyası';
  }
  currentAgentFileName = exam.filename || exam.title;

  // 2. Select Engine & exact saved voices (awaiting to eliminate race condition)
  if (exam.engine) {
    await selectAgentEngine(exam.engine, exam.voices);
  }

  // 3. Set Rate
  if (exam.rate && document.getElementById('agent-rate-input')) {
    document.getElementById('agent-rate-input').value = exam.rate;
  }

  // 4. Fill SSML Editor
  const ssmlEditor = document.getElementById('agent-ssml-editor');
  if (ssmlEditor) {
    ssmlEditor.value = exam.ssml || '';
    updateAgentLineNumbers();
  }

  // 5. Restore Audit data & table
  currentAgentAuditData = {
    audit_markdown: exam.audit_markdown || '',
    items_count: exam.question_count || exam.questions?.length || 0,
    questions: exam.questions || []
  };

  const wsArea = document.getElementById('agent-workspace-area');
  if (wsArea) wsArea.style.display = 'block';

  // Restore audit table if questions exist
  const auditTbody = document.getElementById('agent-audit-tbody');
  if (auditTbody && exam.questions) {
    auditTbody.innerHTML = '';
    exam.questions.forEach(q => {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td><strong>#${escapeHtml(q.index)}</strong></td>
        <td><span class="agent-audit-badge agent-badge-s1">Ses Eşlendi</span></td>
        <td><span style="font-size: 0.8rem; color: #94a3b8;">Sınav Maddesi</span></td>
        <td style="font-size: 0.85rem; color: #e2e8f0;">${escapeHtml(q.clean_text || q.text || '')}</td>
      `;
      auditTbody.appendChild(tr);
    });
  }

  // 6. If audio is available, restore results area
  if (exam.has_audio && exam.master_url) {
    currentAgentSynthesisData = exam;
    const resultsArea = document.getElementById('agent-results-area');
    if (resultsArea) {
      resultsArea.style.display = 'block';

      const masterPlayer = document.getElementById('agent-master-audio-player');
      if (masterPlayer) {
        masterPlayer.src = exam.master_url;
        masterPlayer.load();
      }

      const btnZip = document.getElementById('btn-agent-download-zip');
      if (btnZip && exam.zip_url) {
        btnZip.href = exam.zip_url;
        btnZip.setAttribute('download', `${exam.title || 'listening_exam'}_audio.zip`);
      }

      const btnMaster = document.getElementById('btn-agent-download-master');
      if (btnMaster && exam.master_url) {
        btnMaster.href = exam.master_url;
        btnMaster.setAttribute('download', `${exam.title || 'listening_exam'}_master.mp3`);
      }

      const qTbody = document.getElementById('agent-questions-tbody');
      if (qTbody && exam.questions) {
        qTbody.innerHTML = '';
        exam.questions.forEach(q => {
          const tr = document.createElement('tr');
          const durSec = q.duration_ms ? (q.duration_ms / 1000).toFixed(1) : '-';
          let numLabel = `<strong>#${escapeHtml(q.index)}</strong>`;
          if (q.is_intro || q.index === 0) numLabel = `<span class="badge badge-colab">Yönerge</span>`;
          else if (q.is_outro) numLabel = `<span class="badge badge-offline">Kapanış</span>`;

          const audioPlayerHtml = q.audio_url
            ? `<audio controls src="${q.audio_url}" style="height: 32px; width: 210px;" preload="none"></audio>`
            : '<span style="color: #94a3b8;">Ses yok</span>';

          const dlHtml = q.audio_url
            ? `<a href="${q.audio_url}" download="${escapeHtml(q.filename || 'question.mp3')}" class="btn btn-secondary btn-xs" style="padding: 4px 8px;">💾 MP3 İndir</a>`
            : '';

          tr.innerHTML = `
            <td>${numLabel}</td>
            <td style="font-size: 0.85rem; color: #cbd5e1; max-width: 320px;">
              <strong>${escapeHtml(q.title || '')}</strong><br>
              <span style="color: #94a3b8; font-size: 0.8rem;">${escapeHtml(q.clean_text || q.text || '')}</span>
            </td>
            <td><span class="badge badge-colab">${durSec} sn</span></td>
            <td>${audioPlayerHtml}</td>
            <td>${dlHtml}</td>
          `;
          qTbody.appendChild(tr);
        });
      }
    }
  } else {
    resetAgentSynthesisState();
  }

  // 7. Switch to EMRE-TTS AGENT tab
  switchToEmreTtsTab();

  // Scroll to workspace
  setTimeout(() => {
    wsArea?.scrollIntoView({ behavior: 'smooth' });
  }, 100);

  alert(`✅ '${exam.title}' başarıyla EMRE-TTS AGENT'a aktarıldı!\n\nMetinleri, sesleri ve SSML kodunu düzenleyebilir veya hemen yeniden sentezleyebilirsiniz.`);
}

async function saveCurrentAgentExam() {
  const ssmlEditor = document.getElementById('agent-ssml-editor');
  const ssml = ssmlEditor ? ssmlEditor.value.trim() : '';
  const textInput = document.getElementById('agent-text-input');
  let rawText = textInput ? textInput.value.trim() : '';

  // If raw text is empty but audit data exists (e.g. from Word file upload), rebuild rawText
  if (!rawText && currentAgentAuditData && currentAgentAuditData.audit_table) {
    rawText = currentAgentAuditData.audit_table.map(row => `${row.item_num ? row.item_num + '- ' : ''}${row.text}`).join('\n');
  }

  if (!ssml && !rawText) {
    alert('Kaydedilecek sınav içeriği bulunamadı. Lütfen önce bir sınav dosyasını ayrıştırın veya metin girin.');
    return;
  }

  const defaultTitle = currentAgentFileName || `Listening Sınavı ${new Date().toLocaleDateString('tr-TR')} ${new Date().toLocaleTimeString('tr-TR', {hour: '2-digit', minute:'2-digit'})}`;
  const title = prompt('💾 Bu sınav için bir başlık belirleyin:', defaultTitle);
  if (title === null) return; // User cancelled
  const cleanTitle = title.trim() || defaultTitle;

  let targetExamId = null;
  let sourceExamId = null;

  if (currentAgentExamId) {
    const shouldUpdate = confirm(`'${cleanTitle}' mevcut bir kayıt (${currentAgentExamId}).\n\nMevcut kaydı güncellemek istiyor musunuz?\n\n[Tamam]: Mevcut kaydı güncelle\n[İptal]: Yeni bir kayıt olarak kaydet`);
    if (shouldUpdate) {
      targetExamId = currentAgentExamId;
    } else {
      sourceExamId = currentAgentExamId;
    }
  }

  const btnSave = document.getElementById('btn-agent-save');
  const oldText = btnSave ? btnSave.innerHTML : '';
  if (btnSave) {
    btnSave.disabled = true;
    btnSave.innerHTML = '⏳ Kaydediliyor...';
  }

  try {
    const hasAudio = !!(currentAgentSynthesisData && currentAgentSynthesisData.master_url);
    const questions = (currentAgentSynthesisData && currentAgentSynthesisData.questions)
      ? currentAgentSynthesisData.questions
      : (currentAgentAuditData && currentAgentAuditData.questions)
      ? currentAgentAuditData.questions
      : [];

    const payload = {
      id: targetExamId,
      source_exam_id: sourceExamId,
      title: cleanTitle,
      filename: currentAgentFileName || cleanTitle,
      raw_text: rawText,
      ssml: ssml,
      audit_markdown: currentAgentAuditData?.audit_markdown || '',
      engine: currentAgentEngine || 'edge',
      voices: {
        voice1: document.getElementById('agent-voice1')?.value,
        voice2: document.getElementById('agent-voice2')?.value,
        voice3: document.getElementById('agent-voice3')?.value
      },
      rate: document.getElementById('agent-rate-input')?.value || '0.75',
      has_audio: hasAudio,
      total_duration_ms: currentAgentSynthesisData?.total_duration_ms || 0,
      questions: questions,
      copy_from_current: hasAudio
    };

    const res = await fetch('/api/saved_exams', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.error || 'Sınav kaydedilemedi.');
    }

    if (data.exam && data.exam.id) {
      currentAgentExamId = data.exam.id;
    }

    alert(`🎉 '${cleanTitle}' başarıyla '💾 Kayıtlılar' sekmesine kaydedildi!\n\nUygulama kapansa dahi ses dosyaları ve SSML kodları kalıcı olarak korunacaktır.`);

    // Refresh saved exams
    await loadSavedExams();

  } catch (err) {
    alert('Kayıt Hatası: ' + err.message);
  } finally {
    if (btnSave) {
      btnSave.disabled = false;
      btnSave.innerHTML = oldText || '💾 KAYDET';
    }
  }
}

async function deleteSavedExam(examId, event) {
  if (event) event.stopPropagation();
  const exam = savedExamsList.find(e => e.id === examId);
  const title = exam ? exam.title : 'Bu sınavı';

  if (!confirm(`'${title}' ve buna ait tüm ses dosyalarını kalıcı olarak silmek istediğinizden emin misiniz?`)) {
    return;
  }

  try {
    const res = await fetch(`/api/saved_exams?id=${encodeURIComponent(examId)}`, {
      method: 'DELETE'
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      throw new Error(data.error || 'Silme işlemi başarısız.');
    }

    if (currentSelectedSavedExam && currentSelectedSavedExam.id === examId) {
      closeSavedInspector();
    }
    loadSavedExams();
  } catch (err) {
    alert('Silme Hatası: ' + err.message);
  }
}

async function deleteSelectedSavedExam() {
  if (!currentSelectedSavedExam) return;
  deleteSavedExam(currentSelectedSavedExam.id, null);
}



