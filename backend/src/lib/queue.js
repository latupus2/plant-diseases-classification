'use strict';

const config = require('../config');
const { client, consumerClient } = require('./redis');

function enqueueJob(job) {
  return client.lPush(config.queueJobs, JSON.stringify(job));
}

function popResult(timeoutSeconds = 0) {
  return consumerClient.brPop([config.queueResults], timeoutSeconds);
}

function pushDeadLetter(raw, reason) {
  return client.lPush(
    config.queueDeadLetter,
    JSON.stringify({
      reason,
      received_at: new Date().toISOString(),
      raw,
    }),
  );
}

module.exports = { enqueueJob, popResult, pushDeadLetter };
