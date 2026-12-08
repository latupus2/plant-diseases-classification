'use strict';

const config = require('../config');
const { client } = require('./redis');

// Кеш отчетов: ключ pred:{uuid} -> JSON, TTL = RESULT_TTL_HOURS
const keyFor = (requestId) => `pred:${requestId}`;

/** Записать статус "обрабатывается" (сразу на весь TTL). */
async function putPending(requestId, meta = {}) {
  const value = {
    request_id: requestId,
    status: 'processing',
    created_at: new Date().toISOString(),
    width: meta.width,
    height: meta.height,
  };
  await client.set(keyFor(requestId), JSON.stringify(value), { EX: config.resultTtlSeconds });
}

/** Прочитать отчёт; null, если запрос неизвестен или истёк. */
async function getReport(requestId) {
  const raw = await client.get(keyFor(requestId));
  return raw ? JSON.parse(raw) : null;
}

/** Сохранить итоговый отчёт и (пере)запустить TTL 24 часа. */
async function putReport(requestId, report) {
  await client.set(keyFor(requestId), JSON.stringify(report), { EX: config.resultTtlSeconds });
}

/** Delete the cached report for ``requestId``. */
async function delReport(requestId) {
  await client.del(keyFor(requestId));
}

module.exports = { keyFor, putPending, getReport, putReport, delReport };
