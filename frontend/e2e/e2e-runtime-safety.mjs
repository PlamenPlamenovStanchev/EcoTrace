import { lstatSync, mkdirSync, readdirSync, realpathSync, rmSync } from 'node:fs';
import { dirname, relative, resolve } from 'node:path';

function safetyError(stage, message) {
  return new Error(`[e2e runtime] ${stage}: ${message}`);
}

function samePath(left, right) {
  return process.platform === 'win32'
    ? left.toLowerCase() === right.toLowerCase()
    : left === right;
}

function physicalDirectory(path, stage) {
  let physicalPath;
  try {
    physicalPath = realpathSync.native(path);
  } catch (error) {
    throw safetyError(stage, `could not resolve the physical path (${error.message}).`);
  }

  let metadata;
  try {
    metadata = lstatSync(physicalPath);
  } catch (error) {
    throw safetyError(stage, `could not inspect the physical path (${error.message}).`);
  }
  if (metadata.isSymbolicLink() || !metadata.isDirectory()) {
    throw safetyError(stage, 'the physical path is not an ordinary directory.');
  }
  return physicalPath;
}

function expectedRuntimePath(projectRoot) {
  const runtimeRoot = resolve(projectRoot, '.e2e');
  if (dirname(runtimeRoot) !== projectRoot || relative(projectRoot, runtimeRoot) !== '.e2e') {
    throw safetyError('runtime target validation', 'the runtime target is not the direct project-owned .e2e child.');
  }
  return runtimeRoot;
}

function inspectDescendants(directory) {
  let entries;
  try {
    entries = readdirSync(directory, { withFileTypes: true });
  } catch (error) {
    throw safetyError('runtime descendant inspection', `could not read ${directory} (${error.message}).`);
  }

  for (const entry of entries) {
    const entryPath = resolve(directory, entry.name);
    let metadata;
    try {
      metadata = lstatSync(entryPath);
    } catch (error) {
      throw safetyError('runtime descendant inspection', `could not inspect ${entryPath} (${error.message}).`);
    }
    if (metadata.isSymbolicLink()) {
      throw safetyError('runtime descendant inspection', `refusing link or junction at ${entryPath}.`);
    }
    if (metadata.isDirectory()) {
      inspectDescendants(entryPath);
    }
  }
}

export function repositoryRootFromBootstrap(scriptDirectory) {
  return physicalDirectory(resolve(scriptDirectory, '../..'), 'repository root validation');
}

export function inspectRuntimeTarget(projectRoot, candidate) {
  const physicalProjectRoot = physicalDirectory(projectRoot, 'repository root validation');
  const expectedTarget = expectedRuntimePath(physicalProjectRoot);
  const resolvedCandidate = resolve(candidate ?? expectedTarget);
  if (!samePath(resolvedCandidate, expectedTarget)) {
    throw safetyError('runtime target validation', 'the runtime target differs from the expected direct .e2e child.');
  }

  let metadata;
  try {
    metadata = lstatSync(expectedTarget);
  } catch (error) {
    if (error && error.code === 'ENOENT') {
      return { exists: false, projectRoot: physicalProjectRoot, runtimeRoot: expectedTarget };
    }
    throw safetyError('runtime target inspection', `could not inspect ${expectedTarget} (${error.message}).`);
  }

  if (metadata.isSymbolicLink()) {
    throw safetyError('runtime target inspection', 'refusing a symbolic link or Windows junction.');
  }
  if (metadata.isFile()) {
    throw safetyError('runtime target inspection', 'refusing a regular file.');
  }
  if (!metadata.isDirectory()) {
    throw safetyError('runtime target inspection', 'refusing an unexpected filesystem object type.');
  }

  let physicalTarget;
  try {
    physicalTarget = realpathSync.native(expectedTarget);
  } catch (error) {
    throw safetyError('runtime target inspection', `could not resolve ${expectedTarget} (${error.message}).`);
  }
  if (!samePath(physicalTarget, expectedTarget)) {
    throw safetyError('runtime target inspection', 'the physical runtime path differs from the expected target.');
  }

  inspectDescendants(expectedTarget);
  return { exists: true, projectRoot: physicalProjectRoot, runtimeRoot: expectedTarget };
}

export function prepareRuntimeDirectory(projectRoot) {
  const inspection = inspectRuntimeTarget(projectRoot);
  if (inspection.exists) {
    try {
      rmSync(inspection.runtimeRoot, { recursive: true, force: false });
    } catch (error) {
      throw safetyError('runtime cleanup', `could not remove the validated runtime directory (${error.message}).`);
    }
  }

  try {
    mkdirSync(inspection.runtimeRoot, { recursive: false });
  } catch (error) {
    throw safetyError('runtime creation', `could not create the runtime directory (${error.message}).`);
  }

  const freshInspection = inspectRuntimeTarget(inspection.projectRoot);
  if (!freshInspection.exists) {
    throw safetyError('runtime creation', 'the runtime directory disappeared after creation.');
  }
  return freshInspection;
}
