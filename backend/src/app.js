'use strict';

const express = require('express');
const multer = require('multer');

const config = require('./config');
const log = require('./lib/log');
const { client } = require('./lib/redis');
const predictionsRouter = require('./routes/predictions');
const modelRouter = require('./routes/model');
const classesRouter = require('./routes/classes');

/** Build the Express app: middleware, routes, health check and error handling. */
function createApp() {
  const app = express();
  app.disable('x-powered-by');
  app.use(express.json({ limit: '100kb' }));

  // Простой health-check для оркестраторов/мониторов.
  app.get('/health', (req, res) => {
    const redisUp = client.isReady;
    res.status(redisUp ? 200 : 503).json({
      status: redisUp ? 'ok' : 'degraded',
      redis: redisUp ? 'up' : 'down',
    });
  });

  app.use('/api/v1/predictions', predictionsRouter);
  app.use('/api/v1/model', modelRouter);
  app.use('/api/v1/classes', classesRouter);

  app.use((req, res) => {
    res.status(404).json({ error: 'not found' });
  });

  // eslint-disable-next-line no-unused-vars
  app.use((err, req, res, next) => {
    if (err instanceof multer.MulterError) {
      const message =
        err.code === 'LIMIT_FILE_SIZE'
          ? `file too large, max ${Math.round(config.maxFileBytes / 1024 / 1024)} MB`
          : `upload error: ${err.message}`;
      return res.status(400).json({ error: message });
    }
    if (err && err.type === 'entity.parse.failed') {
      return res.status(400).json({ error: 'invalid request body' });
    }
    log.error(`unhandled error: ${err.stack || err.message}`);
    res.status(500).json({ error: 'internal server error' });
  });

  return app;
}

module.exports = createApp;
