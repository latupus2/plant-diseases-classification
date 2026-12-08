'use strict';

const config = require('./config');
const log = require('./lib/log');
const { client, connect } = require('./lib/redis');
const storage = require('./lib/storage');
const consumer = require('./services/consumer');
const createApp = require('./app');

/** Start Redis, the result consumer, the cleanup timer and the HTTP server. */
async function main() {
  await storage.ensureDir();

  // API поднимается, даже если Redis ещё недоступен:
  // клиент будет переключаться в фоне, а эндпоинты вернут 503,
  // пока соединение не восстановлено.
  try {
    await connect();
  } catch (err) {
    log.warn(`redis is not reachable yet (${err.message}), will keep retrying in background`);
  }

  consumer.start();

  // Раз в час чистим файлы старше TTL (запросы без результата).
  const runCleanup = () =>
    storage
      .cleanupStale(config.resultTtlSeconds * 1000)
      .catch((err) => log.warn(`cleanup failed: ${err.message}`));
  runCleanup();
  const cleanupTimer = setInterval(runCleanup, 3600 * 1000);

  const app = createApp();
  const server = app.listen(config.port, config.host, () => {
    log.info(`api listening on http://${config.host}:${config.port}`);
  });

  let shuttingDown = false;
  const shutdown = (signal) => {
    if (shuttingDown) return;
    shuttingDown = true;
    log.info(`${signal} received, shutting down...`);
    clearInterval(cleanupTimer);
    consumer.stop();
    server.close(() => {
      client
        .quit()
        .catch(() => {})
        .finally(() => process.exit(0));
    });
    setTimeout(() => process.exit(0), 5000).unref();
  };

  process.on('SIGINT', () => shutdown('SIGINT'));
  process.on('SIGTERM', () => shutdown('SIGTERM'));
}

main().catch((err) => {
  log.error(`fatal: ${err.stack || err.message}`);
  process.exit(1);
});
