const { default: makeWASocket, useMultiFileAuthState, DisconnectReason, Browsers, fetchLatestBaileysVersion, fetchLatestWaWebVersion } = require('@whiskeysockets/baileys');
const express = require('express');
const cors = require('cors');
const qrcode = require('qrcode-terminal');
const pino = require('pino');
const fs = require('fs');
const path = require('path');

const app = express();
app.use(cors());
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

const PORT = 3000;
const BOT_SECRET = process.env.WA_BOT_SECRET_KEY || 'unama_wa_secret_7f8e9d0a1b2c3d4e5f6a8b9c0d1e2f3a';
const AUTH_DIR = path.join(__dirname, 'baileys_auth_info');
let sock = null;
let latestQrString = null;
let latestQrTime = null;
let lastConnectionState = 'connecting';
let lastDisconnectError = null;
let reconnectAttempts = 0;
let reconnectTimer = null;
let isConnecting = false;
let activeSessionId = 0;
let cachedWaVersion = null;

// Inisialisasi direktori log terpadu untuk chatbot
function getLogFilePath() {
    const candidates = [
        path.join('/app', 'logs', 'chatbot.log'),
        path.join(__dirname, '..', 'logs', 'chatbot.log'),
        path.join(__dirname, 'logs', 'chatbot.log')
    ];
    for (const p of candidates) {
        const dir = path.dirname(p);
        try {
            if (!fs.existsSync(dir)) {
                fs.mkdirSync(dir, { recursive: true });
            }
            return p;
        } catch (e) {
            // Coba kandidat berikutnya
        }
    }
    return path.join(__dirname, 'chatbot.log');
}
const CHATBOT_LOG_FILE = getLogFilePath();

function logChatbot(level, message, component = 'WA-BOT') {
    const now = new Date();
    // Konversi ke zona waktu WIB (UTC+7)
    const wib = new Date(now.getTime() + (7 * 60 * 60 * 1000));
    const pad = (n) => String(n).padStart(2, '0');
    const ts = `${wib.getUTCFullYear()}-${pad(wib.getUTCMonth() + 1)}-${pad(wib.getUTCDate())} ${pad(wib.getUTCHours())}:${pad(wib.getUTCMinutes())}:${pad(wib.getUTCSeconds())} WIB`;
    const logLine = `[${ts}] [${level.toUpperCase()}] [${component}] ${message}\n`;
    
    console.log(`[${component}] ${level.toUpperCase()}: ${message}`);
    try {
        fs.appendFileSync(CHATBOT_LOG_FILE, logLine, 'utf8');
    } catch (err) {
        // Jangan crash jika ada kendala disk
    }
}

function clearReconnectTimer() {
    if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
    }
}

function scheduleReconnect(customDelayMs = null) {
    clearReconnectTimer();
    const delayMs = customDelayMs !== null
        ? customDelayMs
        : Math.min(3000 * Math.pow(2, Math.min(reconnectAttempts, 4)), 30000);
    reconnectAttempts += 1;
    logChatbot('INFO', `Menjadwalkan reconnect WhatsApp dalam ${Math.round(delayMs / 1000)} detik (percobaan ke-${reconnectAttempts})...`, 'GATEWAY');
    reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        connectToWhatsApp();
    }, delayMs);
}

function cleanupOldSocket() {
    if (sock) {
        try {
            if (sock.ev && typeof sock.ev.removeAllListeners === 'function') {
                sock.ev.removeAllListeners('connection.update');
                sock.ev.removeAllListeners('creds.update');
                sock.ev.removeAllListeners('messages.upsert');
            }
        } catch (e) {}
        try {
            if (typeof sock.end === 'function') {
                sock.end(new Error('Replacing socket instance'));
            }
        } catch (e) {}
        sock = null;
    }
}

async function connectToWhatsApp () {
    if (isConnecting) {
        logChatbot('INFO', 'Proses koneksi WhatsApp sedang berjalan, mengabaikan pemicu ganda.', 'GATEWAY');
        return;
    }
    isConnecting = true;
    clearReconnectTimer();
    cleanupOldSocket();

    const mySessionId = ++activeSessionId;
    lastConnectionState = 'connecting';

    try {
        const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
        let version;
        let isLatest = false;
        let verSource = 'live-wa-web';
        try {
            if (typeof fetchLatestWaWebVersion === 'function') {
                const verInfo = await fetchLatestWaWebVersion({});
                if (verInfo && Array.isArray(verInfo.version) && verInfo.version.length === 3) {
                    version = verInfo.version;
                    isLatest = Boolean(verInfo.isLatest);
                    cachedWaVersion = version;
                }
            }
            if (!version) {
                verSource = 'baileys-default';
                const verInfo = await fetchLatestBaileysVersion();
                version = verInfo.version;
                isLatest = Boolean(verInfo.isLatest);
                cachedWaVersion = version;
            }
        } catch (verErr) {
            try {
                verSource = 'baileys-fallback';
                const verInfo = await fetchLatestBaileysVersion();
                version = verInfo.version;
                isLatest = Boolean(verInfo.isLatest);
                cachedWaVersion = version;
            } catch (fallbackErr) {
                if (cachedWaVersion) {
                    verSource = 'cache';
                    version = cachedWaVersion;
                    logChatbot('WARN', `Gagal cek versi WA terbaru (${verErr.message}), memakai versi cache v${version.join('.')}.`, 'GATEWAY');
                } else {
                    throw verErr;
                }
            }
        }
        console.log(`Using WA v${version.join('.')}, isLatest: ${isLatest}, source: ${verSource}`);

        const newSock = makeWASocket({
            version,
            logger: pino({ level: 'silent' }),
            auth: state,
            browser: Browsers.ubuntu('Chrome'),
            connectTimeoutMs: 60000,
            defaultQueryTimeoutMs: 60000,
            keepAliveIntervalMs: 25000,
            markOnlineOnConnect: true,
            syncFullHistory: false
        });
        sock = newSock;
        isConnecting = false;

        newSock.ev.on('connection.update', (update) => {
            if (mySessionId !== activeSessionId) return;
            const { connection, lastDisconnect, qr } = update;
            
            if (qr) {
                latestQrString = qr;
                latestQrTime = Date.now();
                lastConnectionState = 'qr_pending';
                reconnectAttempts = 0;
                console.log('\nScan QR Code ini dengan WhatsApp Anda:');
                qrcode.generate(qr, { small: true });
                logChatbot('WARN', 'QR Code WhatsApp terdeteksi. Silakan scan QR code melalui Dashboard Admin atau terminal.', 'GATEWAY');
            }
            
            if (connection === 'close') {
                const statusCode = lastDisconnect?.error?.output?.statusCode;
                const isLoggedOut = statusCode === DisconnectReason.loggedOut || statusCode === 401;
                const shouldReconnect = !isLoggedOut;
                const errDetail = lastDisconnect?.error ? lastDisconnect.error.toString() : 'Unknown';
                lastDisconnectError = `${errDetail}${statusCode ? ` (statusCode: ${statusCode})` : ''}`;
                lastConnectionState = shouldReconnect ? 'reconnecting' : 'logged_out';
                logChatbot('WARN', `Koneksi WhatsApp terputus. Mencoba reconnect: ${shouldReconnect}. Error: ${lastDisconnectError}`, 'GATEWAY');
                
                if (shouldReconnect) {
                    if (reconnectAttempts >= 5 && (statusCode === 405 || errDetail.includes('Connection Failure'))) {
                        logChatbot('ERROR', 'Reconnect gagal beruntun (Connection Failure). Periksa koneksi internet server atau lakukan Reset Sesi & Scan QR Ulang di Dashboard Admin.', 'GATEWAY');
                    }
                    // Status 515 (restartRequired setelah scan QR) bisa langsung cepat 2 detik
                    const nextDelay = statusCode === DisconnectReason.restartRequired ? 2000 : null;
                    scheduleReconnect(nextDelay);
                } else {
                    clearReconnectTimer();
                    logChatbot('ERROR', 'Sesi WhatsApp telah logout (401). Admin dapat mereset & scan ulang QR melalui Dashboard Admin.', 'GATEWAY');
                }
            } else if (connection === 'open') {
                latestQrString = null;
                latestQrTime = null;
                lastDisconnectError = null;
                reconnectAttempts = 0;
                clearReconnectTimer();
                lastConnectionState = 'ready';
                const userPhone = newSock?.user?.id || 'Unknown';
                logChatbot('SUCCESS', `WhatsApp Client is READY! Berhasil login sebagai: ${userPhone}`, 'GATEWAY');
            }
        });

        newSock.ev.on('creds.update', saveCreds);

        // Cache untuk mencegah duplikasi pemrosesan pesan (Baileys replay / sync events)
        const processedMsgIds = new Map();
        function isMsgDuplicate(msgId) {
            if (!msgId) return false;
            const now = Date.now();
            // Bersihkan ID yang lebih lama dari 2 menit
            for (const [id, timestamp] of processedMsgIds.entries()) {
                if (now - timestamp > 120000) {
                    processedMsgIds.delete(id);
                }
            }
            if (processedMsgIds.has(msgId)) {
                return true;
            }
            processedMsgIds.set(msgId, now);
            return false;
        }

        // Menerima pesan masuk dan meneruskannya ke backend Python dengan Secret Token
        newSock.ev.on('messages.upsert', async (m) => {
            if (mySessionId !== activeSessionId) return;
            // Hanya proses notifikasi pesan baru (abaikan sinkronisasi riwayat chat saat reconnect)
            if (m.type && m.type !== 'notify') return;

            const msg = m.messages && m.messages[0];
            if (!msg || !msg.message || msg.key.fromMe) return;

            const msgId = msg.key && msg.key.id;
            if (isMsgDuplicate(msgId)) {
                logChatbot('WARN', `Pesan duplikat dengan id ${msgId} diabaikan (Baileys replay/sync).`, 'GATEWAY');
                return;
            }

            try {
                // Untuk chat pribadi, remoteJid adalah identitas pengirim utama
                const sender = msg.key.remoteJid;
                // Abaikan pesan dari grup atau status/stories WhatsApp
                if (!sender || sender.endsWith('@g.us') || sender === 'status@broadcast') return;

                // Ambil isi teks pesan
                const text = msg.message.conversation || 
                             (msg.message.extendedTextMessage && msg.message.extendedTextMessage.text) || '';
                             
                if (!text || !text.trim()) return;
                
                logChatbot('INFO', `Pesan masuk dari ${sender} (id: ${msgId}): "${text}"`, 'GATEWAY');

                // Kirim webhook ke FastAPI Python (hapus duplikat URL tujuan)
                const rawUrls = [
                    process.env.BACKEND_WEBHOOK_URL,
                    'http://backend:8000/api/webhook/wa',
                    'http://127.0.0.1:8000/api/webhook/wa'
                ].filter(Boolean);
                const webhookUrls = [...new Set(rawUrls)];

                let webhookSuccess = false;
                for (const url of webhookUrls) {
                    try {
                        const response = await fetch(url, {
                            method: 'POST',
                            headers: { 
                                'Content-Type': 'application/json',
                                'x-bot-secret': BOT_SECRET
                            },
                            body: JSON.stringify({ 
                                sender: sender, 
                                text: text.trim(),
                                msg_id: msgId || null
                            }),
                            signal: AbortSignal.timeout(25000)
                        });
                        if (response.ok) {
                            logChatbot('SUCCESS', `Pesan dari ${sender} berhasil diteruskan ke webhook ${url} (HTTP ${response.status})`, 'GATEWAY');
                            webhookSuccess = true;
                            break;
                        } else {
                            logChatbot('WARN', `Webhook ${url} merespon status bukan 200: HTTP ${response.status}`, 'GATEWAY');
                        }
                    } catch (err) {
                        logChatbot('WARN', `Gagal menghubungkan webhook ke ${url}: ${err.message}`, 'GATEWAY');
                    }
                }

                if (!webhookSuccess) {
                    logChatbot('ERROR', `Gagal meneruskan pesan dari ${sender} ke semua target backend webhook! Pastikan container backend berjalan normal.`, 'GATEWAY');
                }
            } catch (e) {
                logChatbot('ERROR', `Exception pada pemrosesan messages.upsert: ${e.message}`, 'GATEWAY');
            }
        });
    } catch (initErr) {
        isConnecting = false;
        lastConnectionState = 'reconnecting';
        lastDisconnectError = initErr ? initErr.toString() : 'Init connection error';
        logChatbot('ERROR', `Gagal menginisialisasi koneksi WhatsApp: ${lastDisconnectError}`, 'GATEWAY');
        scheduleReconnect();
    }
}

// Endpoint untuk menampilkan status sedang mengetik (typing indicator)
app.post('/typing', async (req, res) => {
    const reqSecret = req.headers['x-bot-secret'] || (req.headers['authorization'] || '').replace(/^Bearer\s+/i, '');
    if (!reqSecret || reqSecret !== BOT_SECRET) {
        return res.status(401).json({ status: 'error', message: 'Akses ditolak: Bot secret token tidak valid.' });
    }

    let { target, state } = req.body;
    if (!target) {
        return res.status(400).json({ status: 'error', message: 'Target diperlukan' });
    }

    let jid = target;
    if (!target.includes('@')) {
        target = target.replace(/\D/g, '');
        if (target.startsWith('0')) {
            target = '62' + target.substring(1);
        }
        jid = target + '@s.whatsapp.net';
    }

    try {
        if (sock && sock.sendPresenceUpdate) {
            await sock.sendPresenceUpdate(state || 'composing', jid);
        }
        res.json({ status: 'success', message: 'Status mengetik berhasil diperbarui' });
    } catch (error) {
        res.status(500).json({ status: 'error', message: 'Gagal update status mengetik', error: error.toString() });
    }
});

// Endpoint untuk mengirim pesan (Diproteksi dengan Secret Token)
app.post('/send', async (req, res) => {
    const reqSecret = req.headers['x-bot-secret'] || (req.headers['authorization'] || '').replace(/^Bearer\s+/i, '');
    if (!reqSecret || reqSecret !== BOT_SECRET) {
        logChatbot('WARN', 'Request /send ditolak: Secret token bot tidak valid.', 'GATEWAY');
        return res.status(401).json({ status: 'error', message: 'Akses ditolak: Bot secret token tidak valid.' });
    }

    let { target, message, typing } = req.body;
    
    if (!target || !message) {
        return res.status(400).json({ status: 'error', message: 'Target dan message diperlukan' });
    }
    
    let jid = target;
    // Jika belum mengandung '@', format sebagai nomor standar atau lid
    if (!target.includes('@')) {
        // Hapus karakter non-angka
        target = target.replace(/\D/g, '');
        if (target.startsWith('0')) {
            target = '62' + target.substring(1);
            jid = target + '@s.whatsapp.net';
        } else if (target.startsWith('62')) {
            jid = target + '@s.whatsapp.net';
        } else if (target.length >= 14) {
            // Identifier WhatsApp LID (misal akun privasi tanpa nomor HP publik)
            jid = target + '@lid';
        } else {
            jid = target + '@s.whatsapp.net';
        }
    }
    
    if (lastConnectionState !== 'ready' || !sock || !sock.user) {
        logChatbot('ERROR', `Gagal kirim pesan ke ${jid}: WhatsApp Client belum siap (state: ${lastConnectionState})!`, 'GATEWAY');
        return res.status(503).json({ status: 'error', message: `WhatsApp Client belum siap atau terputus (${lastConnectionState}).` });
    }

    try {
        // Animasi status sedang mengetik (composing) sebelum pesan terkirim (isolasi error agar tidak gagalkan sendMessage)
        if (typing !== false && sock && sock.sendPresenceUpdate) {
            try {
                await sock.sendPresenceUpdate('composing', jid);
                const typingDuration = Math.min(Math.max(1200, message.length * 20), 2800);
                await new Promise(resolve => setTimeout(resolve, typingDuration));
                await sock.sendPresenceUpdate('paused', jid);
            } catch (presenceErr) {
                // Abaikan error presence agar pengiriman pesan utama tetap berjalan
            }
        }
        await sock.sendMessage(jid, { text: message });
        logChatbot('SUCCESS', `Pesan berhasil dikirim via Baileys ke WhatsApp ${jid} (${message.length} chars)`, 'GATEWAY');
        res.json({ status: 'success', message: 'Pesan berhasil dikirim' });
    } catch (error) {
        logChatbot('ERROR', `Exception saat Baileys sendMessage ke ${jid}: ${error.toString()}`, 'GATEWAY');
        res.status(500).json({ status: 'error', message: 'Gagal mengirim pesan', error: error.toString() });
    }
});

// Endpoint status kesehatan gateway WhatsApp & QR Code login untuk Dashboard Admin
app.get('/status', (req, res) => {
    const isReady = !!(lastConnectionState === 'ready' && sock && sock.user);
    res.json({
        status: 'success',
        ready: isReady,
        state: isReady ? 'ready' : lastConnectionState,
        user: sock?.user || null,
        qr: isReady ? null : latestQrString,
        qr_updated_at: latestQrTime,
        reconnect_attempts: reconnectAttempts,
        last_error: lastDisconnectError
    });
});

// Endpoint reconnect / reset sesi QR dari Dashboard Admin
app.post('/reconnect', async (req, res) => {
    const reqSecret = req.headers['x-bot-secret'] || (req.headers['authorization'] || '').replace(/^Bearer\s+/i, '');
    if (!reqSecret || reqSecret !== BOT_SECRET) {
        return res.status(401).json({ status: 'error', message: 'Akses ditolak: Bot secret token tidak valid.' });
    }
    const { reset_session } = req.body || {};
    try {
        clearReconnectTimer();
        activeSessionId += 1; // Batalkan listener socket lama agar tidak memicu double-reconnect
        cleanupOldSocket();
        reconnectAttempts = 0;
        lastDisconnectError = null;
        latestQrString = null;

        if (reset_session) {
            if (fs.existsSync(AUTH_DIR)) {
                // Hapus isi folder satu per satu agar aman saat AUTH_DIR adalah Docker bind-mount/volume
                for (const entry of fs.readdirSync(AUTH_DIR)) {
                    fs.rmSync(path.join(AUTH_DIR, entry), { recursive: true, force: true });
                }
            }
            logChatbot('WARN', 'Sesi baileys_auth_info di-reset oleh Admin untuk generate QR baru.', 'GATEWAY');
        }
        scheduleReconnect(800);
        res.json({ status: 'success', message: reset_session ? 'Sesi WA di-reset, QR baru sedang disiapkan...' : 'Memulai ulang koneksi WhatsApp...' });
    } catch (err) {
        res.status(500).json({ status: 'error', message: err.toString() });
    }
});

app.listen(PORT, () => {
    console.log(`Server Express sedang bersiap di port ${PORT}...`);
    connectToWhatsApp();
});
