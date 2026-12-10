'use strict';

/**
 * E2E-тест: поднимает сервер как дочерний процесс, эмулирует
 * внешний сервис обработки (BRPOP q:jobs / LPUSH q:results)
 * и проверяет весь сценарий: upload -> processing -> completed,
 * валидацию, unsupported, dead-letter, TTL, удаление файла.
 *
 * Требования: запущенный Redis (REDIS_URL), npm i. Запуск: npm test
 */

const { spawn } = require('child_process');
const os = require('os');
const fs = require('fs');
const path = require('path');
const http = require('http');
const { createClient } = require('redis');
const jpeg = require('jpeg-js');
const config = require('../src/config');

const PORT = 18080;

function makeJpeg(size) {
  const data = Buffer.alloc(size * size * 4);
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const o = (y * size + x) * 4;
      data[o] = x % 256;
      data[o + 1] = y % 256;
      data[o + 2] = (x + y) % 256;
      data[o + 3] = 255;
    }
  }
  return Buffer.from(jpeg.encode({ data, width: size, height: size }, 80).data);
}

function request(port, method, urlPath, body, headers = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port, method, path: urlPath, headers }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => {
        const text = Buffer.concat(chunks).toString('utf8');
        let json = null;
        try {
          json = JSON.parse(text);
        } catch {
          /* не json */
        }
        resolve({ status: res.statusCode, json, text });
      });
    });
    req.on('error', reject);
    if (body) req.write(body);
    req.end();
  });
}

function uploadFile(port, filename, buffer, contentType = 'image/jpeg') {
  const boundary = '----ldsrvtestboundary';
  const head = Buffer.from(
    `--${boundary}\r\nContent-Disposition: form-data; name="file"; filename="${filename}"\r\nContent-Type: ${contentType}\r\n\r\n`,
  );
  const tail = Buffer.from(`\r\n--${boundary}--\r\n`);
  const body = Buffer.concat([head, buffer, tail]);
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        host: '127.0.0.1',
        port,
        method: 'POST',
        path: '/api/v1/predictions',
        headers: {
          'Content-Type': `multipart/form-data; boundary=${boundary}`,
          'Content-Length': body.length,
        },
      },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          const text = Buffer.concat(chunks).toString('utf8');
          let json = null;
          try {
            json = JSON.parse(text);
          } catch {
            /* не json */
          }
          resolve({ status: res.statusCode, json });
        });
      },
    );
    req.on('error', reject);
    req.write(body);
    req.end();
  });
}

async function waitForReport(port, id, statuses, timeoutMs = 10000) {
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    const rep = await request(port, 'GET', `/api/v1/predictions/${id}`);
    last = rep;
    if (rep.json && statuses.includes(rep.json.status)) return rep;
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  return last;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function main() {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ld-srv-test-'));
  let serverLog = '';

  const server = spawn(process.execPath, [path.join(__dirname, '..', 'src', 'server.js')], {
    env: { ...process.env, PORT: String(PORT), UPLOAD_DIR: tmpDir, REDIS_URL: config.redisUrl },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  server.stdout.on('data', (d) => {
    serverLog += d;
  });
  server.stderr.on('data', (d) => {
    serverLog += d;
  });

  const r = createClient({ url: config.redisUrl });
  await r.connect();
  // Очистка очередей от предыдущих прогонов теста.
  await r.del([config.queueJobs, config.queueResults, config.queueDeadLetter]);

  let failures = 0;
  const check = (name, cond, extra) => {
    if (cond) {
      console.log(`  PASS  ${name}`);
    } else {
      failures += 1;
      console.log(`  FAIL  ${name}${extra !== undefined ? ' -> ' + JSON.stringify(extra) : ''}`);
    }
  };

  try {
    // Ждём, пока сервер и Redis будут готовы.
    const deadline = Date.now() + 20000;
    let healthy = false;
    while (Date.now() < deadline && !healthy) {
      try {
        const h = await request(PORT, 'GET', '/health');
        healthy = h.status === 200;
      } catch {
        /* ещё не поднялся */
      }
      if (!healthy) await sleep(300);
    }
    if (!healthy) throw new Error(`server did not become healthy:\n${serverLog}`);
    console.log('server is up, running checks...\n');

    // GET /api/v1/model
    const model = await request(PORT, 'GET', '/api/v1/model');
    check(
      'GET /model: 200 + name/version',
      model.status === 200 &&
        model.json.name === config.model.name &&
        model.json.version === config.model.version,
      model.json,
    );
    check(
      'GET /model: input sizes',
      model.json.input.sizes.join() === config.allowedSizes.map((s) => `${s}x${s}`).join() &&
        model.json.input.formats[0] === 'jpg',
      model.json.input,
    );

    // GET /api/v1/classes
    // Проверка отключена: classes.json появляется только после скачивания и
    // подготовки датасета, а бэкенд-тесты по README гоняются до этого.
    // const classes = await request(PORT, 'GET', '/api/v1/classes');
    // check(
    //   'GET /classes: 200 + version/crops/conditions',
    //   classes.status === 200 &&
    //     !!classes.json.version &&
    //     Array.isArray(classes.json.crops) &&
    //     Array.isArray(classes.json.conditions),
    //   classes.json && classes.json.version,
    // );

    // Валидный upload 512x512
    const jpg512 = makeJpeg(512);
    const up = await uploadFile(PORT, 'leaf.jpg', jpg512);
    check(
      'POST jpg 512: 202 + request_id',
      up.status === 202 && typeof up.json.request_id === 'string',
      up.json,
    );
    const id = up.json && up.json.request_id;
    const filePath = path.join(tmpDir, `${id}.jpg`);
    check('файл сохранён на диске', fs.existsSync(filePath));

    // Задача попала в брокер
    const jobItem = await r.brPop([config.queueJobs], 5);

    check('job в очереди q:jobs', !!jobItem, jobItem);

    // Поддержка форматов node-redis и redis-py
    const rawJob = jobItem ? jobItem.element ?? jobItem[1] : null;

    const job = rawJob ? JSON.parse(rawJob) : null;
    check(
      'job payload: request_id/path/size',
      job &&
        job.request_id === id &&
        job.width === 512 &&
        job.height === 512 &&
        job.path === filePath,
      job,
    );

    // Отчёт до результата: processing
    const rep1 = await request(PORT, 'GET', `/api/v1/predictions/${id}`);
    check(
      'report до результата: processing',
      rep1.status === 200 && rep1.json.status === 'processing',
      rep1.json,
    );

    // Эмулируем внешний сервис обработки
    await r.lPush(
      config.queueResults,
      JSON.stringify({
        request_id: id,
        status: 'completed',
        model: { name: 'baseline', version: '0.1.0' },
        prediction: {
          label: 'tomato___late_blight',
          crop: { id: 'tomato', confidence: 0.99 },
          condition: { id: 'late_blight', is_healthy: false, confidence: 0.93 },
          confidence: 0.92,
        },
        top_k: [
          { label: 'tomato___late_blight', confidence: 0.92 },
          { label: 'tomato___early_blight', confidence: 0.05 },
          { label: 'potato___late_blight', confidence: 0.02 },
        ],
        inference_ms: 42,
      }),
    );

    const rep2 = await waitForReport(PORT, id, ['completed', 'failed', 'unsupported']);
    check(
      'report completed: prediction/top_k/inference_ms',
      rep2 &&
        rep2.json.status === 'completed' &&
        rep2.json.prediction &&
        rep2.json.prediction.label === 'tomato___late_blight' &&
        rep2.json.prediction.crop.id === 'tomato' &&
        rep2.json.prediction.condition.is_healthy === false &&
        rep2.json.top_k.length === 3 &&
        rep2.json.inference_ms === 42,
      rep2 && rep2.json,
    );
    check('файл удалён после результата', !fs.existsSync(filePath));
    const ttl = await r.ttl(`pred:${id}`);
    check(`TTL результата ~24h (получено ${ttl}s)`, ttl > 80000 && ttl <= 86400, ttl);

    // Невалидный: PNG под видом JPG
    const png = Buffer.from('89504e470d0a1a0a0000000d49484452', 'hex');
    const upPng = await uploadFile(PORT, 'fake.jpg', png);
    check('POST png: 400', upPng.status === 400, upPng.json);

    // Невалидный: неподдерживаемый размер 300x300
    const jpg300 = makeJpeg(300);
    const up300 = await uploadFile(PORT, 'wrong.jpg', jpg300);
    check(
      'POST 300x300: 400 + список размеров',
      up300.status === 400 && /300x300/.test(up300.json.error),
      up300.json,
    );

    // Отсутствует поле file
    const noField = await request(PORT, 'POST', '/api/v1/predictions', 'hello');
    check('POST без файла: 400', noField.status === 400, noField.json);

    // Неизвестный id
    const unknown = await request(
      PORT,
      'GET',
      '/api/v1/predictions/00000000-0000-4000-8000-000000000000',
    );
    check('GET неизвестный id: 404', unknown.status === 404, unknown.json);

    // Поток unsupported
    const up2 = await uploadFile(PORT, 'u.jpg', makeJpeg(256));
    const id2 = up2.json.request_id;
    await r.brPop([config.queueJobs], 5); // забираем job
    await r.lPush(
      config.queueResults,
      JSON.stringify({
        request_id: id2,
        status: 'unsupported',
        model: { name: 'baseline', version: '0.1.0' },
        prediction: null,
        top_k: [],
        inference_ms: 3,
      }),
    );
    const repU = await waitForReport(PORT, id2, ['unsupported', 'failed']);
    check(
      'unsupported: prediction=null, top_k=[]',
      repU &&
        repU.json.status === 'unsupported' &&
        repU.json.prediction === null &&
        repU.json.top_k.length === 0,
      repU && repU.json,
    );

    // Poison message -> dead letter
    await r.lPush(config.queueResults, 'not-a-json{{{');
    await sleep(1500);
    const deadLen = await r.lLen(config.queueDeadLetter);
    check('битое сообщение -> dead-letter', deadLen >= 1, deadLen);

    console.log(failures === 0 ? '\nALL TESTS PASSED' : `\n${failures} TEST(S) FAILED`);
    if (failures > 0) {
      console.log(`\n--- server log tail ---\n${serverLog.split('\n').slice(-40).join('\n')}`);
    }
    process.exitCode = failures === 0 ? 0 : 1;
  } finally {
    server.kill();
    await r.quit().catch(() => {});
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error('E2E error:', err);
  process.exit(1);
});
