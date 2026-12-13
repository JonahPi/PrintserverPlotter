'use strict';

const BROKER_URL    = 'wss://broker.hivemq.com:8884/mqtt';
const TOPIC_DATA    = 'easylabel/data';
const TOPIC_RELEASE = 'easylabel/release';
const TOPIC_STATUS  = 'easylabel/status';
const TOPIC_PLOT_RELEASE = 'easyplot/release';
const TOPIC_PLOT_STATUS  = 'easyplot/status';
const TOPIC_PLOT_TEXT    = 'easyplot/text';

let mqttClient  = null;
let isConnected = false;

// ── Date helpers ──────────────────────────────────────────────────────────────

function isoDate(offsetDays = 0) {
    const d = new Date();
    d.setDate(d.getDate() + offsetDays);
    return d.toISOString().split('T')[0]; // YYYY-MM-DD
}

// ── Landscape (x-zeilig) labels ───────────────────────────────────────────────

function landscapeType(count) {
    const ids = Array.from({ length: count }, (_, i) => 'line' + (i + 1));
    return {
        title: count === 1 ? '1-zeilig (riesig!)' : `${count}-zeilig`,
        fields: [
            ...ids.map((id, i) => ({
                id, label: count === 1 ? 'Text' : `Zeile ${i + 1}`, type: 'text',
                required: true, maxLength: 40,
            })),
            { id: 'bold_first', label: 'Erste Zeile fett', type: 'checkbox', printOnly: true },
            {
                id: 'copies', label: 'Anzahl Kopien', type: 'number', printOnly: true,
                min: 1, max: 99, defaultValue: '1',
            },
        ],
        buildPayload: (f) => ({
            label_type: 'landscape',
            data: {
                lines: ids.map((id) => f[id].trim()),
                bold_first: f.bold_first,
                copies: Math.max(1, parseInt(f.copies) || 1),
            },
        }),
    };
}

// ── Pen plotter options ───────────────────────────────────────────────────────
// Shown on every label page except QR-Code when «Stiftplotter» is chosen.

const PLOT_FIELDS = [
    {
        id: 'plot_format', label: 'Papierformat', type: 'select',
        options: [
            { value: 'adress',    label: 'Adressetikett 74 × 52 mm' },
            { value: 'halbe',     label: 'Halbe Postkarte 148 × 52 mm' },
            { value: 'postkarte', label: 'Postkarte 148 × 105 mm' },
        ],
        defaultValue: 'adress',
    },
    {
        id: 'plot_font', label: 'Schrift', type: 'select',
        options: [
            { value: 'hand', label: 'Handschrift' },
            { value: 'norm', label: 'Normschrift (ISO 3098)' },
        ],
        defaultValue: 'hand',
    },
    {
        id: 'plot_fontsize', label: 'Schriftgrösse', type: 'select',
        options: [
            { value: 'var', label: 'var (so gross wie möglich)' },
            { value: '3',   label: '3 mm' },
            { value: '4',   label: '4 mm' },
            { value: '5',   label: '5 mm' },
            { value: '6',   label: '6 mm' },
        ],
        defaultValue: 'var',
    },
    {
        id: 'plot_copies', label: 'Anzahl Kopien', type: 'number',
        required: true, min: 1, max: 20, defaultValue: '1',
    },
];

// ── Label type configuration ──────────────────────────────────────────────────

const LABEL_TYPES = {
    freetext: {
        title: 'Freitext Standard',
        fields: [
            {
                id: 'text', label: 'Text', type: 'textarea',
                required: true, maxLength: 500,
            },
            {
                id: 'bold_first', label: 'Erste Zeile fett', type: 'checkbox', checked: true, printOnly: true,
                hint: 'Die erste Zeile wird als Titel gedruckt (größer und fett).',
            },
            {
                id: 'copies', label: 'Anzahl Kopien', type: 'number', printOnly: true,
                min: 1, max: 99, defaultValue: '1',
            },
        ],
        buildPayload: (f) => ({
            label_type: 'freetext',
            data: {
                text: f.text.trim(),
                bold_first: f.bold_first,
                copies: Math.max(1, parseInt(f.copies) || 1),
            },
        }),
    },

    qrcode: {
        title: 'QR-Code',
        printerOnly: true,      // a QR code cannot be plotted
        fields: [
            {
                id: 'content', label: 'Inhalt / URL', type: 'text',
                required: true, maxLength: 500,
                placeholder: 'https://example.com',
            },
            {
                id: 'title', label: 'Titel (optional)', type: 'text', maxLength: 30,
                hint: 'Wird unter dem QR-Code gedruckt.',
            },
        ],
        buildPayload: (f) => ({
            label_type: 'qrcode',
            data: { content: f.content.trim(), title: f.title.trim() },
        }),
    },

    landscape1: landscapeType(1),
    landscape2: landscapeType(2),
    landscape3: landscapeType(3),
    landscape4: landscapeType(4),

    material_storage: {
        title: 'Privates Material',
        fields: [
            {
                id: 'member', label: 'Mitglied', type: 'text', required: true,
            },
            {
                id: 'pieces', label: 'Anzahl Stücke', type: 'number', printOnly: true,
                min: 1, max: 99, defaultValue: '1',
                hint: 'Es wird für jedes Stück ein eigenes Label gedruckt. Abholdatum wird automatisch auf 3 Wochen ab heute gesetzt.',
            },
        ],
        buildPayload: (f) => ({
            label_type: 'material_storage',
            data: {
                member: f.member.trim(),
                pieces: Math.max(1, parseInt(f.pieces) || 1),
            },
        }),
    },

    filament: {
        title: 'Filament',
        fields: [
            {
                id: 'filament_type', label: 'Filament-Typ', type: 'text',
                required: true,
                list: [
                    'PLA 1.75mm', 'PLA+ 1.75mm', 'PETG 1.75mm', 'ABS 1.75mm',
                    'TPU 1.75mm', 'ASA 1.75mm', 'Nylon 1.75mm', 'Resin',
                ],
            },
            {
                id: 'opened', label: 'Geöffnet am', type: 'date',
                required: true, defaultValue: isoDate(0),
            },
        ],
        buildPayload: (f) => ({
            label_type: 'filament',
            data: { filament_type: f.filament_type.trim(), opened: f.opened },
        }),
    },

    '3d_print': {
        title: '3D Print Pickup',
        fields: [
            {
                id: 'member', label: 'Mitglied', type: 'text', required: true,
            },
            {
                id: 'pickup_date', label: 'Abholung am', type: 'date',
                required: true, defaultValue: isoDate(7),
            },
        ],
        buildPayload: (f) => ({
            label_type: '3d_print',
            data: { member: f.member.trim(), pickup_date: f.pickup_date },
        }),
    },
};

// Home page layout
const CATEGORIES = [
    { title: 'Allgemein',    types: ['freetext', 'qrcode'] },
    { title: 'Querformat',   types: ['landscape1', 'landscape2', 'landscape3', 'landscape4'] },
    { title: 'Beschriftung', types: ['filament', 'material_storage', '3d_print'] },
];

// ── MQTT ──────────────────────────────────────────────────────────────────────

function initMQTT() {
    const clientId = 'pwa_' + Math.random().toString(36).slice(2, 10);
    mqttClient = mqtt.connect(BROKER_URL, {
        clientId,
        clean: true,
        reconnectPeriod: 3000,
        connectTimeout: 10000,
    });
    mqttClient.on('connect', () => {
        isConnected = true;
        setStatusDot(true);
        setStatusBar('Verbunden', 'ok');
        mqttClient.subscribe(TOPIC_STATUS, { qos: 1 });
    });
    mqttClient.on('offline', () => {
        isConnected = false;
        setStatusDot(false);
        setStatusBar('Verbindung getrennt — wird neu verbunden...', '');
    });
    mqttClient.on('error', (e) => {
        setStatusBar('Verbindungsfehler: ' + e.message, 'err');
    });
    mqttClient.on('message', (topic, message) => {
        if (topic === TOPIC_PLOT_STATUS) { onPlotStatus(message); return; }
        if (topic !== TOPIC_STATUS) return;
        try {
            const payload = JSON.parse(message.toString());
            setPrinterStatus(payload.printer === 'online');
        } catch (_) {}
    });
}

function waitForConnect(timeoutMs = 15000) {
    return new Promise((resolve, reject) => {
        if (isConnected) { resolve(); return; }
        const timer = setTimeout(
            () => reject(new Error('Verbindungs-Timeout. Bitte Internetverbindung prüfen.')),
            timeoutMs,
        );
        mqttClient.once('connect', () => { clearTimeout(timer); resolve(); });
    });
}

function mqttPublish(topic, payload) {
    return new Promise((resolve, reject) => {
        mqttClient.publish(topic, JSON.stringify(payload), { qos: 1 }, (err) => {
            if (err) reject(err); else resolve();
        });
    });
}

// ── UI helpers ────────────────────────────────────────────────────────────────

function setStatusDot(ok) {
    const dot = document.getElementById('status-dot');
    if (dot) dot.className = 'status-dot' + (ok ? ' ok' : '');
}

let _printerOnline = null;

function setPrinterStatus(online) {
    _printerOnline = online;
    const el = document.getElementById('printer-status');
    if (el) {
        el.textContent = online ? 'Printer ON' : 'Printer OFF';
        el.className = 'printer-status ' + (online ? 'online' : 'offline');
    }
    // Update warning banner if visible on label pages
    const warn = document.getElementById('printer-warning');
    if (warn) warn.style.display = online ? 'none' : 'block';
}

function setStatusBar(msg, cls = '') {
    const bar = document.getElementById('status-bar');
    if (!bar) return;
    bar.textContent = msg;
    bar.className = 'status-bar' + (cls ? ' ' + cls : '');
}

function setPageTitle(t) {
    const el = document.getElementById('page-title');
    if (el) el.textContent = t;
    document.title = t ? t + ' — EasyLabel' : 'EasyLabel';
}

function showBack(show) {
    document.getElementById('back-btn').classList.toggle('hidden', !show);
}

function setApp(html) {
    document.getElementById('app').innerHTML = html;
}

function showFeedback(msg, success) {
    const el = document.getElementById('feedback');
    if (!el) return;
    el.textContent = msg;
    el.className = 'feedback ' + (success ? 'success' : 'error');
}

// ── Field renderer ────────────────────────────────────────────────────────────

function renderField(f) {
    const val = f.defaultValue || '';
    let input;

    if (f.type === 'checkbox') {
        return `
        <div class="form-group">
            <label class="checkbox-label">
                <input type="checkbox" id="${f.id}" name="${f.id}" ${f.checked ? 'checked' : ''}>
                ${escHTML(f.label)}
            </label>
            ${f.hint ? `<p class="hint">${escHTML(f.hint)}</p>` : ''}
        </div>`;
    }

    if (f.type === 'select') {
        const opts = f.options.map(o =>
            `<option value="${escAttr(o.value)}" ${o.value === val ? 'selected' : ''}>${escHTML(o.label)}</option>`
        ).join('');
        input = `<select id="${f.id}" name="${f.id}">${opts}</select>`;

    } else if (f.type === 'textarea') {
        input = `<textarea id="${f.id}" name="${f.id}"
            ${f.required  ? 'required'               : ''}
            ${f.maxLength ? `maxlength="${f.maxLength}"` : ''}
            ${f.placeholder ? `placeholder="${escAttr(f.placeholder)}"` : ''}
        ></textarea>`;

    } else if (f.list) {
        const listId = f.id + '-list';
        const opts   = f.list.map(v => `<option value="${escAttr(v)}">`).join('');
        input = `
            <input type="text" id="${f.id}" name="${f.id}" list="${listId}"
                ${f.required ? 'required' : ''}
                value="${escAttr(val)}">
            <datalist id="${listId}">${opts}</datalist>`;

    } else {
        input = `<input type="${f.type}" id="${f.id}" name="${f.id}"
            ${f.required    ? 'required'                  : ''}
            ${f.min  !== undefined ? `min="${f.min}"`     : ''}
            ${f.max  !== undefined ? `max="${f.max}"`     : ''}
            ${f.maxLength   ? `maxlength="${f.maxLength}"` : ''}
            ${f.placeholder ? `placeholder="${escAttr(f.placeholder)}"` : ''}
            value="${escAttr(val)}">`;
    }

    return `
        <div class="form-group">
            <label for="${f.id}">${escHTML(f.label)}</label>
            ${input}
            ${f.hint ? `<p class="hint">${escHTML(f.hint)}</p>` : ''}
        </div>`;
}

function escAttr(s) {
    return String(s).replace(/"/g, '&quot;');
}
function escHTML(s) {
    return String(s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

// ── Pages ─────────────────────────────────────────────────────────────────────

function showHome() {
    setPageTitle('EasyLabel');
    showBack(false);
    const button = (type) =>
        `<a class="label-btn" href="?type=${encodeURIComponent(type)}">${escHTML(LABEL_TYPES[type].title)}</a>`;
    setApp(`<button type="button" class="btn-primary" id="home-scan">QR-Code scannen &amp; Auftrag freigeben</button>`
        + CATEGORIES.map((c) => `
        <h2 class="category-title">${escHTML(c.title)}</h2>
        <div class="home-grid">${c.types.map(button).join('')}</div>`).join(''));
    document.getElementById('home-scan').addEventListener('click', showScannerPage);
}

// Buttons below a result: scan the next QR code, or back to the main page.
const AFTER_BUTTONS = '<button type="button" class="btn-primary" id="plot-scan" style="margin-top:24px">N&auml;chsten QR-Code scannen</button>'
    + '<button type="button" class="btn-secondary" id="plot-home">Zur Startseite</button>';
function wireAfterButtons() {
    const s = document.getElementById('plot-scan');
    if (s) s.addEventListener('click', showScannerPage);
    const h = document.getElementById('plot-home');
    if (h) h.addEventListener('click', showHome);
}

function showLabelPage(type) {
    const cfg = LABEL_TYPES[type];
    if (!cfg) { showHome(); return; }

    setPageTitle(cfg.title);
    showBack(true);

    const canPlot = !cfg.printerOnly;
    // the last font and font size are remembered on this device (not sensitive)
    const plotFields = PLOT_FIELDS.map((f) => {
        const last = localStorage.getItem(f.id);
        return f.options && f.options.some((o) => o.value === last) ? { ...f, defaultValue: last } : f;
    });
    const fields = cfg.fields
        .map((f) => f.printOnly ? `<div class="only-print">${renderField(f)}</div>` : renderField(f))
        .join('');
    const printerOffline = _printerOnline === false;
    setApp(`
        <div class="only-print">
            <div id="printer-warning" class="printer-warning" style="${printerOffline ? '' : 'display:none'}">
                &#9888; Drucker nicht erreichbar — Label wird trotzdem vorbereitet.
            </div>
        </div>
        <div class="card">
            ${canPlot ? `<div class="target-switch" role="group" aria-label="Ausgabe">
                <button type="button" data-target="print" class="active" aria-pressed="true">Etikettendrucker</button>
                <button type="button" data-target="plot" aria-pressed="false">Stiftplotter</button>
            </div>` : ''}
            <form id="label-form" novalidate>
                ${fields}
                ${canPlot ? `<div class="only-plot hidden">${plotFields.map(renderField).join('')}</div>` : ''}
                <button type="submit" class="btn-primary" id="prepare-btn">Vorbereiten</button>
            </form>
            <div id="feedback" class="feedback"></div>
        </div>
    `);

    let target = 'print';
    const btn = document.getElementById('prepare-btn');
    const buttonLabel = () => target === 'plot' ? 'Zum Plotter senden' : 'Vorbereiten';
    document.querySelectorAll('.target-switch button').forEach((b) => b.addEventListener('click', () => {
        target = b.dataset.target;
        document.querySelectorAll('.target-switch button').forEach((other) => {
            other.classList.toggle('active', other === b);
            other.setAttribute('aria-pressed', other === b);
        });
        document.querySelectorAll('.only-print').forEach((el) => el.classList.toggle('hidden', target !== 'print'));
        document.querySelectorAll('.only-plot').forEach((el) => el.classList.toggle('hidden', target !== 'plot'));
        document.getElementById('feedback').className = 'feedback';
        btn.textContent = buttonLabel();
    }));

    document.getElementById('label-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const toPlotter = target === 'plot';
        const all  = canPlot ? [...cfg.fields, ...PLOT_FIELDS] : cfg.fields;
        const used = toPlotter ? all.filter((f) => !f.printOnly) : cfg.fields;

        // Collect values
        const formData = {};
        for (const f of all) {
            const el = document.getElementById(f.id);
            formData[f.id] = f.type === 'checkbox' ? el.checked : el.value;
        }

        // Validate required fields
        for (const f of used) {
            if (f.required && !formData[f.id].trim()) {
                showFeedback(`Bitte "${f.label}" ausfüllen.`, false);
                document.getElementById(f.id).focus();
                return;
            }
        }
        const copies = parseInt(formData.plot_copies, 10);
        if (toPlotter && !(copies >= 1 && copies <= 20)) {
            showFeedback('Kopien: Zahl von 1 bis 20.', false);
            return;
        }

        btn.disabled = true;
        btn.textContent = 'Sende…';

        try {
            if (!isConnected) {
                setStatusBar('Warte auf Verbindung…', '');
                await waitForConnect();
            }
            const payload = cfg.buildPayload(formData);
            if (toPlotter) {
                await sendToPlotter(payload, formData, copies);
            } else {
                await mqttPublish(TOPIC_DATA, payload);
                showScannerPage();
            }
        } catch (err) {
            showFeedback('Fehler: ' + err.message, false);
            btn.disabled = false;
            btn.textContent = buttonLabel();
        }
    });
}

// The Pi renders the text and queues one job per copy. Each one is then released like any other
// plotter job: QR code on the display, «Rahmen» to check the place, «Start».
async function sendToPlotter(payload, formData, copies) {
    localStorage.setItem('plot_font', formData.plot_font);
    localStorage.setItem('plot_fontsize', formData.plot_fontsize);
    const reply = await plotRequest(TOPIC_PLOT_TEXT, {
        ...payload,
        format: formData.plot_format,
        copies,
        font: formData.plot_font,
        fontsize: formData.plot_fontsize === 'var' ? 'var' : parseInt(formData.plot_fontsize, 10),
    }, 100000);                                   // rendering takes a while on the Pi 2
    if (reply.state !== 'text_queued') {
        throw new Error(reply.reason === 'busy'
            ? 'Gerade wird ein anderer Text vorbereitet. Bitte kurz warten.'
            : reply.reason || 'Abgelehnt.');
    }
    const jobs = reply.jobs.map((j) => '#' + String(j).padStart(4, '0')).join(', ');
    setPageTitle('Stiftplotter');
    plotCard('&#10003;', 'In der Warteschlange', `Auftrag ${jobs}<br><br>
        Papier einlegen und den Stift von Hand auf die linke obere Ecke des Feldes stellen.
        Dann den QR-Code auf dem Display scannen.${copies > 1 ? ' Jede Kopie hat ihren eigenen QR-Code.' : ''}`,
        '<button type="button" class="btn-primary" id="plot-scan" style="margin-top:24px">QR-Code scannen</button>');
    document.getElementById('plot-scan').addEventListener('click', showScannerPage);
}

async function showReleasePage(key) {
    setPageTitle('Drucken');
    showBack(false);
    setApp(`
        <div class="card release-card">
            <div class="spinner"></div>
            <div class="release-title">Druckauftrag wird gesendet…</div>
            <div class="release-sub">Bitte warten</div>
        </div>
    `);

    try {
        if (!isConnected) await waitForConnect();
        await mqttPublish(TOPIC_RELEASE, { key });
        setApp(`
            <div class="card release-card">
                <div class="release-icon">&#10003;</div>
                <div class="release-title">Druckauftrag gesendet!</div>
                <div class="release-sub">Das Label wird jetzt gedruckt.</div>
                ${AFTER_BUTTONS}
            </div>
        `);
        wireAfterButtons();
    } catch (err) {
        setApp(`
            <div class="card release-card">
                <div class="release-icon">&#10007;</div>
                <div class="release-title">Fehler beim Senden</div>
                <div class="release-sub">${escHTML(err.message)}</div>
                ${AFTER_BUTTONS}
            </div>
        `);
        wireAfterButtons();
    }
}

// ── Plotter release ───────────────────────────────────────────────────────────
// Opening the link never starts the blade: the user must tap "Start".
// The page shows a result only after the Pi has answered with the same request id.

const _plotWaiters = new Map();   // req -> function(payload)
let   _plotJobWatch = null;       // { job, onResult }

function onPlotStatus(message) {
    let p;
    try { p = JSON.parse(message.toString()); } catch (_) { return; }
    if (p.req && _plotWaiters.has(p.req)) {
        _plotWaiters.get(p.req)(p);
    } else if (!p.req && _plotJobWatch && p.job === _plotJobWatch.job) {
        _plotJobWatch.onResult(p.state);
    }
}

function plotSubscribe() {
    return new Promise((resolve, reject) => {
        mqttClient.subscribe(TOPIC_PLOT_STATUS, { qos: 1 }, (err) => err ? reject(err) : resolve());
    });
}

// Publish with a new request id and resolve with the Pi's answer. If the first answer is `framing` or
// `testing`, `onMoving` is called and the promise waits (without a time limit) for the second one.
async function plotRequest(topic, payload, timeoutMs = 10000, onMoving = () => {}) {
    if (!isConnected) await waitForConnect();
    await plotSubscribe();   // be subscribed before sending, or the reply could be missed
    const req = Math.random().toString(36).slice(2, 12);
    const reply = new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
            _plotWaiters.delete(req);
            reject(new Error('Keine Antwort vom Plotter. Bitte erneut versuchen.'));
        }, timeoutMs);
        _plotWaiters.set(req, (p) => {
            clearTimeout(timer);
            if (p.state === 'framing' || p.state === 'testing') { onMoving(p.state); return; }
            _plotWaiters.delete(req);
            resolve(p);
        });
    });
    await mqttPublish(topic, { ...payload, req });
    return reply;
}

function plotCard(icon, title, sub, extra = '') {
    setApp(`
        <div class="card release-card">
            <div class="release-icon">${icon}</div>
            <div class="release-title">${title}</div>
            <div class="release-sub">${sub}</div>
            ${extra}
        </div>
    `);
}

function showPlotterPage(job, key, dev = '') {
    const n = String(job).padStart(4, '0');
    const pen = dev === 'axidraw';          // the AxiDraw draws with a pen; the vinyl plotter cuts
    setPageTitle(pen ? 'Penplotter' : 'Plotter');
    showBack(false);
    setApp(`
        <div class="card release-card">
            <div class="release-title">${pen ? 'Penplotter Auftrag' : 'Schneidauftrag'} #${n}</div>
            <div class="release-sub">${pen
                ? 'Papier und Stift eingelegt, Stift in der Ausgangsposition?<br>Bei Text: auf der linken oberen Ecke des Feldes.<br>«Rahmen» zeigt die Lage, ohne zu zeichnen.'
                : 'Material eingelegt und Startpunkt gesetzt?<br>«Testquadrat» prüft die Messereinstellung, «Rahmen» zeigt die Lage ohne zu schneiden.<br>Das Messer fährt, sobald der Plotter auf ONLINE steht.'}</div>
            <div id="plot-note" class="feedback"></div>
            <button type="button" class="btn-primary plot-choice" id="plot-start" style="margin-top:24px">Start</button>
            <button type="button" class="btn-secondary plot-choice" id="plot-frame">Rahmen</button>
            ${pen ? '' : '<button type="button" class="btn-secondary plot-choice" id="plot-test">Testquadrat 15 mm</button>'}
            <button type="button" class="btn-secondary" id="plot-cancel">Abbrechen</button>
        </div>
    `);

    const cancelBtn = document.getElementById('plot-cancel');
    const note = (text, ok) => {
        const el = document.getElementById('plot-note');
        if (!el) return;
        el.textContent = text;
        el.className = 'feedback' + (text ? (ok ? ' success' : ' error') : '');
    };
    let moving = false;                      // the head moves for «Rahmen» or «Testquadrat»
    const setBusy = (busy, whileMoving = false) => {
        moving = whileMoving;
        document.querySelectorAll('.plot-choice').forEach((b) => { b.disabled = busy; });
        cancelBtn.disabled = busy && !whileMoving;
        cancelBtn.textContent = whileMoving ? 'Anhalten' : 'Abbrechen';
    };
    const invalidKey = () => plotCard('&#10007;', 'QR-Code ung&uuml;ltig oder abgelaufen',
        'Bitte den aktuellen QR-Code auf dem Plotter-Display scannen.', AFTER_BUTTONS);
    const offerScan = wireAfterButtons;

    const run = async (action) => {
        if (action === 'cancel' && moving) {  // stops the head only; the job stays waiting
            cancelBtn.disabled = true;
            plotRequest(TOPIC_PLOT_RELEASE, { job, key, action }).catch((err) => note(err.message, false));
            return;
        }
        setBusy(true);
        note('', true);
        try {
            const { state } = await plotRequest(TOPIC_PLOT_RELEASE, { job, key, action }, 10000, (s) => {
                setBusy(true, true);
                note(s === 'framing'
                    ? `Rahmen wird gefahren — ${pen ? 'der Stift' : 'das Messer'} bleibt oben…`
                    : 'Testquadrat wird geschnitten…', true);
            });
            if (state === 'released') {
                const again = AFTER_BUTTONS;
                plotCard('&#10003;', 'Gestartet', pen ? 'Der Plotter zeichnet jetzt.' : 'Bitte den Plotter auf ONLINE stellen, falls noch nicht geschehen.',
                    '<button type="button" class="btn-secondary" id="plot-home" style="margin-top:24px">Zur Startseite</button>');
                offerScan();
                _plotJobWatch = { job, onResult: (s) => {
                    if (s === 'done')        { plotCard('&#10003;', 'Fertig', pen ? 'Die Zeichnung ist fertig.' : 'Der Schnitt wurde gesendet.', again); offerScan(); }
                    else if (s === 'failed') { plotCard('&#10007;', pen ? 'Nicht gezeichnet' : 'Nicht geschnitten', 'Siehe Anzeige am Plotter.', again); offerScan(); }
                } };
                return;
            }
            if (state === 'cancelled') {
                plotCard('&#10003;', 'Abgebrochen', 'Der Auftrag wurde verworfen.', AFTER_BUTTONS);
                offerScan();
                return;
            }
            if (state === 'rejected') { invalidKey(); offerScan(); return; }
            setBusy(false);
            if (state === 'framed') {
                note('Rahmen gefahren. Passt die Lage? Dann Start.', true);
            } else if (state === 'tested') {
                note('Testquadrat gesendet. Lässt es sich sauber abziehen, ohne das Trägerpapier zu durchschneiden? '
                   + 'Sonst Messer oder Druck anpassen und nochmals testen (das neue Quadrat liegt daneben). '
                   + 'Startpunkt so lassen: der Auftrag beginnt automatisch 20 mm weiter.', true);
            } else if (state === 'stopped') {
                note('Angehalten. Der Auftrag wartet noch.', false);
            } else if (state === 'busy') {
                note('Ein Plotter ist gerade in Betrieb. Bitte warten und nochmals tippen.', false);
            } else {
                note('Das hat nicht geklappt. Bitte den Plotter prüfen und nochmals versuchen.', false);
            }
        } catch (err) {
            setBusy(false);
            note(err.message, false);
        }
    };
    document.getElementById('plot-start').addEventListener('click', () => {
        // Speed and pressure can only be set on the cutter's panel; it ignores values sent by the Pi.
        if (pen || window.confirm('Empfohlene Einstellung am Plotter (im ONLINE-Modus):\n\n'
            + 'Geschwindigkeit: 75 mm/s\nAndruck: 100 g\n\nJetzt starten?')) run('start');
    });
    document.getElementById('plot-frame').addEventListener('click', () => run('frame'));
    if (!pen) document.getElementById('plot-test').addEventListener('click', () => run('testsquare'));
    cancelBtn.addEventListener('click', () => run('cancel'));
}

// ── Camera scanner ────────────────────────────────────────────────────────────

let _scannerStream     = null;
let _scannerIntervalId = null;
let _scannerRoot       = null;

function showScannerPage() {
    stopScanner();
    setPageTitle('QR scannen');
    showBack(false);

    _scannerRoot = document.createElement('div');
    _scannerRoot.className = 'scanner-root';
    _scannerRoot.innerHTML = `
        <video id="scanner-video" autoplay muted playsinline></video>
        <canvas id="scanner-canvas"></canvas>
        <div class="scanner-overlay">
            <p class="scanner-hint">Halte die Kamera auf den QR-Code am Drucker</p>
            <div class="scanner-frame"></div>
            <button class="scanner-cancel-btn" type="button">Abbrechen</button>
        </div>
    `;
    document.body.appendChild(_scannerRoot);

    _scannerRoot.querySelector('.scanner-cancel-btn').addEventListener('click', () => {
        stopScanner();
        showHome();
    });

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        _showScannerError('Kamera nicht verfügbar. Bitte mit der nativen Kamera-App scannen.');
        return;
    }

    navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false })
        .then(stream => {
            _scannerStream = stream;
            const video  = _scannerRoot.querySelector('#scanner-video');
            const canvas = _scannerRoot.querySelector('#scanner-canvas');
            const ctx    = canvas.getContext('2d', { willReadFrequently: true });
            video.srcObject = stream;

            _scannerIntervalId = setInterval(() => {
                if (!_scannerRoot || video.readyState !== video.HAVE_ENOUGH_DATA) return;
                canvas.width  = video.videoWidth;
                canvas.height = video.videoHeight;
                ctx.drawImage(video, 0, 0);
                const img  = ctx.getImageData(0, 0, canvas.width, canvas.height);
                const code = jsQR(img.data, img.width, img.height, { inversionAttempts: 'dontInvert' });
                if (!code) return;
                try {
                    const sp  = new URL(code.data).searchParams;
                    const key = sp.get('key');
                    if (sp.get('plotter') === '1' && key && /^[0-9]+$/.test(sp.get('job') || '')) {
                        stopScanner(); showPlotterPage(parseInt(sp.get('job'), 10), key, sp.get('dev') || '');
                    } else if (key && sp.get('plotter') !== '1') { stopScanner(); showReleasePage(key); }
                } catch (_) {}
            }, 150);
        })
        .catch(err => _showScannerError('Kamera nicht verfügbar: ' + err.message));
}

function _showScannerError(msg) {
    if (!_scannerRoot) return;
    const overlay = _scannerRoot.querySelector('.scanner-overlay');
    overlay.innerHTML = `
        <div class="scanner-error-box">
            <p>${escHTML(msg)}</p>
            <p class="scanner-error-hint">Sie können den QR-Code am Drucker auch mit der nativen Kamera-App scannen.</p>
            <button class="scanner-cancel-btn" type="button">Zurück</button>
        </div>
    `;
    overlay.querySelector('.scanner-cancel-btn').addEventListener('click', () => {
        stopScanner();
        showHome();
    });
}

function stopScanner() {
    if (_scannerIntervalId) { clearInterval(_scannerIntervalId); _scannerIntervalId = null; }
    if (_scannerStream)     { _scannerStream.getTracks().forEach(t => t.stop()); _scannerStream = null; }
    if (_scannerRoot)       { _scannerRoot.remove(); _scannerRoot = null; }
}

// ── Router ────────────────────────────────────────────────────────────────────

function route() {
    const p    = new URLSearchParams(location.search);
    const type = p.get('type');
    const key  = p.get('key');

    if (p.get('plotter') === '1' && key && /^[0-9]+$/.test(p.get('job') || ''))
                                       showPlotterPage(parseInt(p.get('job'), 10), key, p.get('dev') || '');
    else if (key && p.get('plotter') !== '1') showReleasePage(key);
    else if (type && LABEL_TYPES[type]) showLabelPage(type);
    else                               showHome();
}

// ── Init ──────────────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('back-btn').addEventListener('click', () => history.back());
    initMQTT();
    route();
});

if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => navigator.serviceWorker.register('sw.js'));
}
