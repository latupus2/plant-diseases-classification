'use strict';

const config = require('../config');
const { client, consumerClient } = require('./redis');

/** Push a job onto the worker queue. */
function enqueueJob(job) {
  return client.lPush(config.queueJobs, JSON.stringify(job));
}

/** Block until a result message is available (or the timeout expires). */
function popResult(timeoutSeconds = 0) {
  return consumerClient.brPop([config.queueResults], timeoutSeconds);
}

/** Store an unprocessable result message with its reason. */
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
