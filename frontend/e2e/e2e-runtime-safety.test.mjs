import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, test } from 'node:test';

import { inspectRuntimeTarget, prepareRuntimeDirectory } from './e2e-runtime-safety.mjs';

const temporaryRoots = [];

function createSandbox() {
  const sandbox = mkdtempSync(join(tmpdir(), 'ecotrace-e2e-runtime-'));
  temporaryRoots.push(sandbox);
  const repository = join(sandbox, 'repository');
  mkdirSync(repository);
  return { sandbox, repository };
}

function expectRejected(callback, pattern) {
  assert.throws(callback, pattern);
}

afterEach(() => {
  while (temporaryRoots.length > 0) {
    rmSync(temporaryRoots.pop(), { recursive: true, force: true });
  }
});

test('accepts a missing runtime directory and creates the expected child', () => {
  const { repository } = createSandbox();

  const runtime = prepareRuntimeDirectory(repository);

  assert.equal(runtime.exists, true);
  assert.equal(existsSync(join(repository, '.e2e')), true);
});

test('accepts an ordinary expected runtime directory', () => {
  const { repository } = createSandbox();
  mkdirSync(join(repository, '.e2e'));

  const runtime = inspectRuntimeTarget(repository);

  assert.equal(runtime.exists, true);
});

test('rejects a regular file at the runtime target without deleting it', () => {
  const { repository } = createSandbox();
  const runtimeFile = join(repository, '.e2e');
  writeFileSync(runtimeFile, 'sentinel');

  expectRejected(() => prepareRuntimeDirectory(repository), /refusing a regular file/);
  assert.equal(readFileSync(runtimeFile, 'utf8'), 'sentinel');
});

test('rejects an external symbolic runtime target without touching its sentinel', (t) => {
  const { repository, sandbox } = createSandbox();
  const external = join(sandbox, 'external');
  const sentinel = join(external, 'sentinel.txt');
  mkdirSync(external);
  writeFileSync(sentinel, 'external sentinel');

  try {
    symlinkSync(external, join(repository, '.e2e'), process.platform === 'win32' ? 'junction' : 'dir');
  } catch (error) {
    if (process.platform === 'win32' && error && error.code === 'EPERM') {
      t.skip('Windows denied synthetic directory-link creation.');
      return;
    }
    throw error;
  }

  expectRejected(() => prepareRuntimeDirectory(repository), /symbolic link or Windows junction/);
  assert.equal(readFileSync(sentinel, 'utf8'), 'external sentinel');
});

test('rejects a Windows directory junction without touching its sentinel', { skip: process.platform !== 'win32' }, () => {
  const { repository, sandbox } = createSandbox();
  const external = join(sandbox, 'external-junction');
  const sentinel = join(external, 'sentinel.txt');
  mkdirSync(external);
  writeFileSync(sentinel, 'external junction sentinel');
  symlinkSync(external, join(repository, '.e2e'), 'junction');

  expectRejected(() => prepareRuntimeDirectory(repository), /symbolic link or Windows junction/);
  assert.equal(readFileSync(sentinel, 'utf8'), 'external junction sentinel');
});

test('rejects a candidate outside the expected runtime location', () => {
  const { repository, sandbox } = createSandbox();
  const external = join(sandbox, 'outside-e2e');
  mkdirSync(external);

  expectRejected(() => inspectRuntimeTarget(repository, external), /differs from the expected direct .e2e child/);
  assert.equal(existsSync(external), true);
});

test('rejects a nested symbolic link without touching its external sentinel', (t) => {
  const { repository, sandbox } = createSandbox();
  const runtime = join(repository, '.e2e');
  const external = join(sandbox, 'external-nested');
  const sentinel = join(external, 'sentinel.txt');
  mkdirSync(runtime);
  mkdirSync(external);
  writeFileSync(sentinel, 'nested sentinel');

  try {
    symlinkSync(external, join(runtime, 'nested-link'), process.platform === 'win32' ? 'junction' : 'dir');
  } catch (error) {
    if (process.platform === 'win32' && error && error.code === 'EPERM') {
      t.skip('Windows denied synthetic directory-link creation.');
      return;
    }
    throw error;
  }

  expectRejected(() => prepareRuntimeDirectory(repository), /refusing link or junction/);
  assert.equal(readFileSync(sentinel, 'utf8'), 'nested sentinel');
});
