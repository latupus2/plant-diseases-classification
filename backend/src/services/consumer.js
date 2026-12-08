'use strict';

const config = require('../config');
const log = require('../lib/log');
const store = require('../lib/store');
const storage = require('../lib/storage');
const queue = require('../lib/queue');

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

let running = false;

function isNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

/**
 * Собирает итоговый отчёт из сообщения обработчика.
 * Держит контракт:
 *  - status "completed"   -> prediction обязателен, валидируем структуру
 *  - status "unsupported" -> prediction = null, top_k может быть пустым
 *  - всё остальное        -> status "failed"
 */
function buildReport(msg, prev) {
  const base = {
    request_id: msg.request_id,
    created_at: (prev && prev.created_at) || new Date().toISOString(),
    completed_at: new Date().toISOString(),
  };
  const inferenceMs = isNumber(msg.inference_ms) ? msg.inference_ms : 0;
  const topK = Array.isArray(msg.top_k)
    ? msg.top_k
        .filter((item) => item && typeof item === 'object')
        .sort(
          (a, b) =>
            (isNumber(b.confidence) ? b.confidence : 0) -
            (isNumber(a.confidence) ? a.confidence : 0),
        )
    : [];

  if (msg.status === 'completed') {
    const problems = [];
    const p = msg.prediction;
    if (!p || typeof p !== 'object') {
      problems.push('prediction is required');
    } else {
      if (typeof p.label !== 'string') problems.push('prediction.label must be a string');
      if (!p.crop || typeof p.crop.id !== 'string' || !isNumber(p.crop.confidence)) {
        problems.push('prediction.crop must be {id, confidence}');
      }
      if (
        !p.condition ||
        typeof p.condition.id !== 'string' ||
        typeof p.condition.is_healthy !== 'boolean' ||
        !isNumber(p.condition.confidence)
      ) {
        problems.push('prediction.condition must be {id, is_healthy, confidence}');
      }
      if (!isNumber(p.confidence)) problems.push('prediction.confidence must be a number');
    }
    if (problems.length > 0) {
      return {
        ...base,
        status: 'failed',
        error: `invalid result payload: ${problems.join('; ')}`,
        model: msg.model || null,
        inference_ms: inferenceMs,
      };
    }
    return {
      ...base,
      status: 'completed',
      model: msg.model || null,
      prediction: p,
      top_k: topK,
      inference_ms: inferenceMs,
    };
  }

  if (msg.status === 'unsupported') {
    return {
      ...base,
      status: 'unsupported',
      model: msg.model || null,
      prediction: null,
      top_k: topK,
      inference_ms: inferenceMs,
      error: typeof msg.error === 'string' ? msg.error : null,
    };
  }

  return {
    ...base,
    status: 'failed',
    model: msg.model || null,
    error:
      typeof msg.error === 'string' && msg.error ? msg.error : `unknown status "${msg.status}"`,
  };
}

/** Validate one raw result message, update the cached report and drop the image. */
async function processResult(raw) {
  let msg;
  try {
    msg = JSON.parse(raw);
  } catch {
    await queue.pushDeadLetter(raw, 'invalid json');
    return;
  }

  if (!msg || typeof msg.request_id !== 'string' || !UUID_RE.test(msg.request_id)) {
    await queue.pushDeadLetter(raw, 'missing or invalid request_id');
    return;
  }

  const prev = await store.getReport(msg.request_id);
  if (!prev) {
    // Запрос неизвестен или истёк — кеш обновлять нечего, файл убираем.
    await storage.remove(msg.request_id);
    log.warn(`result for expired/unknown request ${msg.request_id} dropped`);
    return;
  }

  const report = buildReport(msg, prev);
  await store.putReport(msg.request_id, report);
  await storage.remove(msg.request_id);
  log.info(`request ${msg.request_id} finished with status "${report.status}"`);
}

/** Keep popping result messages until the consumer is stopped. */
async function loop() {
  while (running) {
    let res = null;
    try {
      res = await queue.popResult(0);
    } catch (err) {
      // Сброс соединения и т.п. — ждём и повторяем.
      log.error(`consumer: ${err.message}`);
    }
    if (!running) break;

    if (res) {
      try {
        const raw = res.element ?? res[1];
        if (typeof raw !== 'string') {
          throw new Error('BRPOP returned an invalid result');
        }
        await processResult(raw);
      } catch (err) {
        log.error(`consumer: failed to process message: ${err.stack || err.message}`);
      }
      continue;
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

/** Begin the background result-consumer loop. */
function start() {
  if (running) return;
  running = true;
  log.info(`consumer started (queue: ${config.queueResults})`);
  setImmediate(loop);
}

/** Ask the result-consumer loop to stop. */
function stop() {
  running = false;
  log.info('consumer stopped');
}

module.exports = { start, stop, processResult, buildReport };
