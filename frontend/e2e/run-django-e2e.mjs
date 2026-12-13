import { existsSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn, spawnSync } from 'node:child_process';

import { prepareRuntimeDirectory, repositoryRootFromBootstrap } from './e2e-runtime-safety.mjs';

const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const projectRoot = repositoryRootFromBootstrap(scriptDirectory);

const pythonCandidates = process.platform === 'win32'
  ? [resolve(projectRoot, '.venv', 'Scripts', 'python.exe')]
  : [resolve(projectRoot, '.venv', 'bin', 'python'), 'python3'];
const python = pythonCandidates.find((candidate) => candidate === 'python3' || existsSync(candidate));

if (!python) {
  throw new Error('No project virtual-environment Python interpreter was found for E2E startup.');
}

prepareRuntimeDirectory(projectRoot);

const inheritedEnvironmentKeys = process.platform === 'win32'
  ? ['APPDATA', 'COMSPEC', 'LOCALAPPDATA', 'PATH', 'PATHEXT', 'SYSTEMROOT', 'TEMP', 'TMP', 'USERPROFILE', 'WINDIR']
  : ['HOME', 'LANG', 'LC_ALL', 'PATH', 'TEMP', 'TMP', 'TMPDIR', 'TZ'];
const environment = Object.fromEntries(
  inheritedEnvironmentKeys
    .filter((key) => process.env[key] !== undefined)
    .map((key) => [key, process.env[key]]),
);

Object.assign(environment, {
  DJANGO_SETTINGS_MODULE: 'config.settings.e2e',
  PYTHONDONTWRITEBYTECODE: '1',
});

function runStage(stage, command, args, options) {
  const result = spawnSync(command, args, { ...options, stdio: 'inherit' });
  if (result.error) {
    throw new Error(`${stage} could not start: ${result.error.message}`);
  }
  if (result.signal) {
    throw new Error(`${stage} stopped with signal ${result.signal}.`);
  }
  if (result.status !== 0) {
    throw new Error(`${stage} exited with status ${result.status}.`);
  }
}

const manageArguments = [resolve(projectRoot, 'manage.py')];
const frontendRoot = resolve(projectRoot, 'frontend');

try {
  if (process.platform === 'win32') {
    runStage(
      'frontend build',
      process.env.ComSpec ?? process.env.COMSPEC ?? 'cmd.exe',
      ['/d', '/s', '/c', 'npm.cmd run build'],
      { cwd: frontendRoot, env: environment },
    );
  } else {
    runStage('frontend build', 'npm', ['run', 'build'], { cwd: frontendRoot, env: environment });
  }

  runStage('Django migration', python, [...manageArguments, 'migrate', '--noinput'], {
    cwd: projectRoot,
    env: environment,
  });
  runStage('category bootstrap', python, [...manageArguments, 'bootstrap_categories'], {
    cwd: projectRoot,
    env: environment,
  });
  runStage('E2E fixture seed', python, [resolve(scriptDirectory, 'seed-django-e2e-fixtures.py')], {
    cwd: projectRoot,
    env: environment,
  });

  const server = spawn(
    python,
    [...manageArguments, 'runserver', '127.0.0.1:8014', '--noreload'],
    { cwd: projectRoot, env: environment, stdio: 'inherit' },
  );
  server.on('error', (error) => {
    console.error(`[e2e bootstrap] Django server could not start: ${error.message}`);
    process.exitCode = 1;
  });
  let stopping = false;
  server.on('exit', (code, signal) => {
    if (stopping) {
      process.exit(0);
      return;
    }
    if (signal) {
      console.error(`[e2e bootstrap] Django server stopped with signal ${signal}.`);
    } else if (code !== 0) {
      console.error(`[e2e bootstrap] Django server exited with status ${code}.`);
    } else {
      console.error('[e2e bootstrap] Django server exited unexpectedly with status 0.');
    }
    process.exit(code ?? 1);
  });

  function stopServer(signal) {
    stopping = true;
    if (!server.killed) {
      server.kill(signal);
    }
  }

  process.on('SIGINT', () => stopServer('SIGINT'));
  process.on('SIGTERM', () => stopServer('SIGTERM'));
} catch (error) {
  const message = error instanceof Error ? error.message : String(error);
  console.error(`[e2e bootstrap] ${message}`);
  process.exitCode = 1;
}
