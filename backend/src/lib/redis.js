'use strict';

const { createClient } = require('redis');
const config = require('../config');
const log = require('./log');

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

async function connect() {
  if (!client.isOpen) {
    await client.connect();
  }

  if (!consumerClient.isOpen) {
    await consumerClient.connect();
  }
}

module.exports = { client, consumerClient, connect };
