'use strict';

const fs = require('fs');
const express = require('express');
const config = require('../config');

const router = express.Router();

/** GET /api/v1/classes — справочник культур и состояний. */
router.get('/', (req, res, next) => {
  fs.readFile(config.classesFile, 'utf8', (err, raw) => {
    if (err) {
      if (err.code === 'ENOENT') {
        return res.status(503).json({ error: `classes file is not found: ${config.classesFile}` });
      }
      return next(err);
    }
    try {
      res.json(JSON.parse(raw));
    } catch {
      next(new Error(`classes file is not valid json: ${config.classesFile}`));
    }
  });
});

module.exports = router;
