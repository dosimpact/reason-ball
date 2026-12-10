'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { remaining, outcome } = require('../scripts/collect-sec-coverage.cjs');

test('coverage rounds up to the first document reaching the requested percentage', () => {
  assert.equal(remaining({ total: 1057408, content: 159503 }, 30), 157720);
  assert.equal(remaining({ total: 101, content: 31 }, 30), 0);
  assert.equal(remaining({ total: 0, content: 0 }, 30), 0);
  assert.throws(() => remaining({ total: 100, content: 101 }, 30), /Invalid/);
});

test('download requires a terminal SSE result and distinguishes success from failure', () => {
  assert.equal(outcome('event: progress\ndata: {}\n\nevent: completed\ndata: {"downloaded":1,"failed":0}\n\n'), 'downloaded');
  assert.equal(outcome('event: completed\ndata: {"downloaded":0,"failed":1}\n\n'), 'failed');
  assert.equal(outcome('event: completed\ndata: {"skipped":true}\n\n'), 'skipped');
  assert.throws(() => outcome('event: error\ndata: {"statusCode":429,"message":"blocked"}\n\n'), /429/);
  assert.throws(() => outcome('event: progress\ndata: {}\n\n'), /terminal/);
});
