'use strict';

const { createClient } = require('redis');
const config = require('../config');
const log = require('./log');

/** Create a reconnecting Redis client tagged with ``name`` in log lines. */
function createRedisClient(name) {
  const client = createClient({
    url: config.redisUrl,
    socket: {
      reconnectStrategy: (retries) => Math.min(1000 * 2 ** retries, 15000),
    },
  });

  client.on('error', (err) => log.error(`${name} redis error: ${err.message}`));

  client.on('ready', () => log.info(`${name} redis connected`));

  client.on('reconnecting', () => log.warn(`${name} redis reconnecting`));

  return client;
}

const client = createRedisClient('API');
const consumerClient = createRedisClient('CONSUMER');

/** Connect both the API and consumer clients if they are not open yet. */
async function connect() {
  if (!client.isOpen) {
    await client.connect();
  }

  if (!consumerClient.isOpen) {
    await consumerClient.connect();
  }
}

module.exports = { client, consumerClient, connect };
