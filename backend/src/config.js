'use strict';

const path = require('path');

require('dotenv').config();

/** Parse a comma-separated list of positive integers, or return the fallback. */
function parseIntList(value, fallback) {
  if (!value) return fallback;
  const parsed = String(value)
    .split(',')
    .map((part) => parseInt(part.trim(), 10))
    .filter((num) => Number.isInteger(num) && num > 0);
  return parsed.length > 0 ? parsed : fallback;
}

/** Parse a positive integer, or return the fallback for invalid input. */
function toPositiveInt(value, fallback) {
  const num = parseInt(value, 10);
  return Number.isInteger(num) && num > 0 ? num : fallback;
}

const config = {
  env: process.env.NODE_ENV || 'development',
  host: process.env.HOST || '0.0.0.0',
  port: toPositiveInt(process.env.PORT, 8081),

  // Redis: и кеш, и брокер сообщений
  redisUrl: process.env.REDIS_URL || 'redis://localhost:6379/0',
  queueJobs: process.env.QUEUE_JOBS || 'q:jobs',
  queueResults: process.env.QUEUE_RESULTS || 'q:results',
  queueDeadLetter: process.env.QUEUE_DEAD_LETTER || 'q:results:dead',

  // Файлы и валидация изображений
  uploadDir: process.env.UPLOAD_DIR || path.join(__dirname, '..', 'data', 'uploads'),
  allowedSizes: parseIntList(process.env.ALLOWED_SIZES, [256, 512, 1024]),
  maxFileBytes: toPositiveInt(process.env.MAX_FILE_MB, 15) * 1024 * 1024,
  resultTtlSeconds: toPositiveInt(process.env.RESULT_TTL_HOURS, 24) * 3600,

  // Информация о модели
  model: {
    name: process.env.MODEL_NAME || 'resnet50_twohead',
    version: process.env.MODEL_VERSION || '2026.2',
  },

  // Справочник классов
  classesFile:
    process.env.CLASSES_FILE || path.join(__dirname, '..', '..', 'data', 'classes', 'classes.json'),

  logLevel: process.env.LOG_LEVEL || 'info',
};

module.exports = config;
