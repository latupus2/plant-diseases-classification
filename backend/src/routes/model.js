'use strict';

const express = require('express');
const config = require('../config');

const router = express.Router();

/** GET /api/v1/model — информация о модели и ограничениях ввода. */
router.get('/', (req, res) => {
  res.json({
    name: config.model.name,
    version: config.model.version,
    input: {
      formats: ['jpg'],
      sizes: config.allowedSizes.map((s) => `${s}x${s}`),
      max_file_size_mb: Math.round(config.maxFileBytes / 1024 / 1024),
    },
    result_ttl_hours: config.resultTtlSeconds / 3600,
  });
});

module.exports = router;
