'use strict';

const config = require('../config');

const LEVELS = { debug: 10, info: 20, warn: 30, error: 40 };
const threshold = LEVELS[config.logLevel] !== undefined ? LEVELS[config.logLevel] : LEVELS.info;

/** Print one log line if it passes the configured level threshold. */
function write(level, message, meta) {
  if (LEVELS[level] < threshold) return;
  let suffix = '';
  if (meta !== undefined) {
    try {
      suffix = ` ${typeof meta === 'string' ? meta : JSON.stringify(meta)}`;
    } catch {
      suffix = ` ${String(meta)}`;
    }
  }
  const line = `[${new Date().toISOString()}] [${level
    .toUpperCase()
    .padEnd(5)}] ${message}${suffix}`;
  if (level === 'error') {
    console.error(line);
  } else {
    console.log(line);
  }
}

module.exports = {
  debug: (message, meta) => write('debug', message, meta),
  info: (message, meta) => write('info', message, meta),
  warn: (message, meta) => write('warn', message, meta),
  error: (message, meta) => write('error', message, meta),
};
