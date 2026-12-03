'use strict';

const crypto = require('crypto');
const express = require('express');
const multer = require('multer');

const config = require('../config');
const log = require('../lib/log');
const { client } = require('../lib/redis');
const store = require('../lib/store');
const storage = require('../lib/storage');
const queue = require('../lib/queue');
const { parseJpegDimensions, JpegError } = require('../lib/jpg');

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const upload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: config.maxFileBytes, files: 1 },
});

const router = express.Router();

const allowedSizesText = () => config.allowedSizes.map((s) => `${s}x${s}`).join(', ');

/**
 * POST /api/v1/predictions
 * multipart/form-data, поле "file" (jpg).
 * 202 -> { request_id, status: "processing", report_url }
 */
router.post('/', upload.single('file'), async (req, res, next) => {
  try {
    if (!client.isReady) {
      return res.status(503).json({ error: 'service is temporarily unavailable' });
    }
    if (!req.file) {
      return res
        .status(400)
        .json({ error: 'multipart field "file" with a .jpg image is required' });
    }

    // 1. Валидация: это действительно JPEG?
    let width;
    let height;
    try {
      ({ width, height } = parseJpegDimensions(req.file.buffer));
    } catch (err) {
      return res.status(400).json({
        error: `invalid image: ${err instanceof JpegError ? err.message : 'cannot parse file'}`,
      });
    }

    // 2. Валидация: допустимый размер (набор настраивается через ALLOWED_SIZES)
    if (width !== height || !config.allowedSizes.includes(width)) {
      return res
        .status(400)
        .json({ error: `unsupported size ${width}x${height}, allowed: ${allowedSizesText()}` });
    }

    // 3. Сохранить файл, записать статус в кеш, поставить в очередь.
    const requestId = crypto.randomUUID();
    const job = {
      request_id: requestId,
      path: storage.filePath(requestId),
      format: 'jpg',
      width,
      height,
      created_at: new Date().toISOString(),
    };

    try {
      await storage.save(requestId, req.file.buffer);
      await store.putPending(requestId, job);
      await queue.enqueueJob(job);
    } catch (err) {
      // Компенсация: ничего не оставляем "висеть".
      await storage.remove(requestId).catch(() => {});
      await store.delReport(requestId).catch(() => {});
      log.error(`failed to accept ${requestId}: ${err.message}`);
      return res.status(503).json({ error: 'service is temporarily unavailable' });
    }

    log.info(`accepted ${requestId} (${width}x${height}, ${req.file.size} bytes)`);
    return res.status(202).json({
      request_id: requestId,
      status: 'processing',
      report_url: `/api/v1/predictions/${requestId}`,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * GET /api/v1/predictions/:requestId
 * Отчёт: processing / completed / unsupported / failed.
 * 404 — неизвестный id или результат истёк (TTL 24h).
 */
router.get('/:requestId', async (req, res, next) => {
  try {
    if (!client.isReady) {
      return res.status(503).json({ error: 'service is temporarily unavailable' });
    }
    const { requestId } = req.params;
    if (!UUID_RE.test(requestId)) {
      return res.status(404).json({ error: 'unknown request id' });
    }
    const report = await store.getReport(requestId);
    if (!report) {
      return res.status(404).json({ error: 'not found: unknown request id or result has expired' });
    }
    return res.json(report);
  } catch (err) {
    next(err);
  }
});

module.exports = router;
