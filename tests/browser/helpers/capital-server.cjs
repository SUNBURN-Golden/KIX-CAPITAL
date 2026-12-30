const {execFileSync, spawn} = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {createInterface} = require('node:readline');

const root = path.resolve(__dirname, '../../..');

async function getJson(base, pathname) {
  const response = await fetch(base + pathname, {
    redirect: 'error', signal: AbortSignal.timeout(8000), headers: {Connection: 'close'},
  });
  return {status: response.status, body: await response.json()};
}

// A restart must bind the original port. Never probe it until this child has
// reported a successful bind, even if another Capital process responds there.
async function startServer({port = 0, workspace, args = [], command = ['-m', 'capital.server']} = {}) {
  const child = spawn('python3', [
    ...command, '--port', String(port), ...(workspace ? ['--workspace', workspace] : []), ...args,
  ], {cwd: root, stdio: ['ignore', 'pipe', 'pipe']});
  let stderr = '', spawnError;
  child.stderr.setEncoding('utf8').on('data', data => { stderr += data; });
  child.once('error', error => { spawnError = error; });
  const closed = new Promise(resolve => child.once('close', (code, signal) => {
    resolve(spawnError || Error(`Capital fixture exited (${signal || code})\n${stderr}`));
  }));
  async function stop() {
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGTERM');
    await closed;
  }

  const lines = createInterface({input: child.stdout});
  let timer;
  try {
    const address = new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(Error('Capital fixture startup timed out')), 8000);
      lines.on('line', line => {
        const match = /^KIX Capital simulation: (http:\/\/127\.0\.0\.1:([1-9]\d*))$/.exec(line);
        if (match) resolve({base: match[1], port: Number(match[2])});
      });
    });
    const bound = await Promise.race([address, closed.then(error => { throw error; })]);
    if (port && bound.port !== port) throw Error('Capital fixture bound an unexpected port');
    const {status, body: state} = await getJson(bound.base, '/api/state');
    const expectedPath = workspace ? path.join(fs.realpathSync(workspace), 'workspace.json') : null;
    if (status !== 200 || !state?.instance_id || state.workspace?.status !== 'ACTIVE' ||
        state.workspace.kind !== (workspace ? 'LOCAL_FILE_WORKSPACE' : 'MEMORY') ||
        state.workspace.path !== expectedPath) {
      throw Error('Capital fixture returned an unexpected workspace');
    }
    if (child.exitCode !== null || child.signalCode !== null) throw await closed;
    return {...bound, state, stop};
  } catch (error) {
    await stop();
    throw error;
  } finally {
    clearTimeout(timer);
    lines.close();
  }
}

async function startDesk({port = 0, seed = true} = {}) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'kix-capital-desk-'));
  const workspace = path.join(directory, 'workspace');
  const cleanup = () => fs.rmSync(directory, {recursive: true, force: true});
  try {
    if (seed) execFileSync('python3', ['scripts/seed_demo.py', '--workspace', workspace], {cwd: root});
    const server = await startServer({port, workspace});
    return {...server, async stop() { await server.stop(); cleanup(); }};
  } catch (error) {
    cleanup();
    throw error;
  }
}

async function withDesk(run, options) {
  let server = await startDesk(options);
  async function restart() {
    await server.stop();
    server = await startDesk({...options, port: server.port});
    return server.state;
  }
  try {
    return await run(server.base, server.state, restart);
  } finally {
    await server.stop();
  }
}

module.exports = {getJson, startServer, startDesk, withDesk};
