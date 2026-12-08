'use strict';

const fs = require('fs');
const fsp = fs.promises;
const path = require('path');

const config = require('../config');
const log = require('./log');

/** Create the upload directory if it does not exist. */
async function ensureDir() {
  await fsp.mkdir(config.uploadDir, { recursive: true });
}

/** Absolute path of the stored image for ``requestId``. */
function filePath(requestId) {
  return path.join(config.uploadDir, `${requestId}.jpg`);
}

/** Persist an uploaded JPEG under the request id. */
async function save(requestId, buffer) {
  await fsp.writeFile(filePath(requestId), buffer);
}

/** Удалить файл; отсутствие файла — не ошибка. */
async function remove(requestId) {
  try {
    await fsp.unlink(filePath(requestId));
  } catch (err) {
    if (err.code !== 'ENOENT') throw err;
  }
}

/**
 * Удалить файлы старше specified ms (остатки запросов, которые
 * так и не получили результата до истечения TTL).
 */
async function cleanupStale(olderThanMs) {
  let entries;
  try {
    entries = await fsp.readdir(config.uploadDir, { withFileTypes: true });
  } catch (err) {
    if (err.code === 'ENOENT') return 0;
    throw err;
  }

  const now = Date.now();
  let removed = 0;
  for (const entry of entries) {
    if (!entry.isFile()) continue;
    const full = path.join(config.uploadDir, entry.name);
    const stat = await fsp.stat(full).catch(() => null);
    if (stat && now - stat.mtimeMs > olderThanMs) {
      await fsp.unlink(full).catch(() => {});
      removed += 1;
    }
  }
  if (removed > 0) {
    log.info(`cleanup: removed ${removed} stale file(s)`);
  }
  return removed;
}

module.exports = { ensureDir, filePath, save, remove, cleanupStale };
