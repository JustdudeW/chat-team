const express = require('express');
const fs = require('fs');
const path = require('path');
const multer = require('multer');

const app = express();
app.use(express.json({ limit: '10mb' }));
app.use(require('cors')());

const DATA_DIR = path.join(__dirname, 'data');
const FILES_DIR = path.join(DATA_DIR, 'files');
const MSG_FILE = path.join(DATA_DIR, 'messages.json');

fs.mkdirSync(FILES_DIR, { recursive: true });
if (!fs.existsSync(MSG_FILE)) fs.writeFileSync(MSG_FILE, '[]');

const API_KEY = 'мой-ключ-123';

// раздача HTML и статики — БЕЗ ключа (браузер должен загрузить страницу)
app.use(express.static('public'));

// все /api требуют ключ
app.use('/api', (req, res, next) => {
  if (req.headers['x-api-key'] !== API_KEY)
    return res.status(401).json({ error: 'unauthorized' });
  next();
});

function readMessages() { return JSON.parse(fs.readFileSync(MSG_FILE, 'utf8')); }
function writeMessages(list) {
  const tmp = MSG_FILE + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(list, null, 2));
  fs.renameSync(tmp, MSG_FILE);
}

app.get('/api/messages', (req, res) => {
  const all = readMessages();
  const { chatId, since } = req.query;
  let out = all;
  if (chatId) out = out.filter(m => m.chatId === chatId);
  if (since) out = out.filter(m => m.timestamp > since);
  res.json(out);
});

app.post('/api/messages', (req, res) => {
  const msg = req.body;
  if (!msg || (!msg.text && !msg.fileId))
    return res.status(400).json({ error: 'need text or fileId' });
  msg.id = msg.id || (Date.now() + '-' + Math.random().toString(36).slice(2));
  msg.timestamp = msg.timestamp || new Date().toISOString();
  msg.chatId = msg.chatId || 'default';
  const all = readMessages();
  all.push(msg);
  writeMessages(all);
  res.json({ ok: true, message: msg });
});

const upload = multer({ dest: FILES_DIR, limits: { fileSize: 100 * 1024 * 1024 } });
app.post('/api/files', upload.single('file'), (req, res) => {
  if (!req.file) return res.status(400).json({ error: 'no file' });
  res.json({ fileId: req.file.filename, originalName: req.file.originalname });
});

app.get('/api/files/:id', (req, res) => {
  const p = path.join(FILES_DIR, req.params.id);
  if (!fs.existsSync(p)) return res.status(404).end();
  res.sendFile(p);
});

app.listen(3000, '0.0.0.0', () => console.log('Сервер работает: http://192.168.82.181:3000'));
