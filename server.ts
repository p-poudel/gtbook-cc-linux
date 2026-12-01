import express from 'express';
import fs from 'fs';
import http from 'http';
import path from 'path';
import zlib from 'zlib';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const LINUX_APP_DIR = path.resolve(__dirname, 'linux_app');

interface FileEntry {
  path: string;
  size: number;
  category: string;
}

function collectFiles(dir: string, base: string, out: FileEntry[] = []): FileEntry[] {
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === '__pycache__' || entry.name.startsWith('.pytest')) continue;
    const full = path.join(dir, entry.name);
    const rel = path.relative(base, full).replace(/\\/g, '/');
    if (entry.isDirectory()) {
      collectFiles(full, base, out);
    } else if (entry.isFile()) {
      const stat = fs.statSync(full);
      const top = rel.includes('/') ? rel.split('/')[0] : 'root';
      out.push({ path: rel, size: stat.size, category: top });
    }
  }
  return out.sort((a, b) => a.path.localeCompare(b.path));
}

function buildTarHeader(name: string, size: number, mode: number): Buffer {
  const header = Buffer.alloc(512, 0);
  const safeName = name.slice(0, 99);
  header.write(safeName, 0, 'utf8');
  header.write(mode.toString(8).padStart(7, '0') + '\0', 100, 'ascii');
  header.write('0000000\0', 108, 'ascii');
  header.write('0000000\0', 116, 'ascii');
  header.write(size.toString(8).padStart(11, '0') + '\0', 124, 'ascii');
  const mtime = Math.floor(Date.now() / 1000).toString(8).padStart(11, '0') + '\0';
  header.write(mtime, 136, 'ascii');
  header.fill(0x20, 148, 156); // checksum placeholder spaces
  header.write('0', 156, 'ascii');
  header.write('ustar\0', 257, 'ascii');
  header.write('00', 263, 'ascii');

  let sum = 0;
  for (let i = 0; i < 512; i++) sum += header[i];
  header.write(sum.toString(8).padStart(6, '0') + '\0 ', 148, 'ascii');
  return header;
}

function createTarGz(files: FileEntry[], baseDir: string): Buffer {
  const chunks: Buffer[] = [];
  for (const file of files) {
    const abs = path.resolve(baseDir, file.path);
    if (!abs.startsWith(baseDir + path.sep)) continue;
    const content = fs.readFileSync(abs);
    const mode = file.path.endsWith('.sh') ? 0o755 : 0o644;
    chunks.push(buildTarHeader(`gtbook-cc-linux/${file.path}`, content.length, mode));
    chunks.push(content);
    const rem = content.length % 512;
    if (rem !== 0) {
      chunks.push(Buffer.alloc(512 - rem, 0));
    }
  }
  chunks.push(Buffer.alloc(1024, 0));
  return zlib.gzipSync(Buffer.concat(chunks));
}

async function startServer() {
  const app = express();
  const httpServer = http.createServer(app);
  app.use(express.json());

  app.get('/api/project/tree', (_req, res) => {
    const files = collectFiles(LINUX_APP_DIR, LINUX_APP_DIR);
    res.json({ files });
  });

  app.get('/api/project/file', (req, res) => {
    const rel = typeof req.query.path === 'string' ? req.query.path : '';
    if (!rel) {
      res.status(400).json({ error: 'Missing path parameter' });
      return;
    }
    const resolved = path.resolve(LINUX_APP_DIR, rel);
    if (!resolved.startsWith(LINUX_APP_DIR + path.sep) || !fs.existsSync(resolved)) {
      res.status(404).json({ error: 'File not found' });
      return;
    }
    const content = fs.readFileSync(resolved, 'utf8');
    res.json({ path: rel, content });
  });

  app.get('/api/project/download', (_req, res) => {
    const files = collectFiles(LINUX_APP_DIR, LINUX_APP_DIR);
    const tgz = createTarGz(files, LINUX_APP_DIR);
    res.setHeader('Content-Type', 'application/gzip');
    res.setHeader('Content-Disposition', 'attachment; filename="gtbook-cc-linux.tar.gz"');
    res.send(tgz);
  });

  if (process.env.NODE_ENV === 'production') {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('/{*splat}', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  } else {
    const disableHmr = process.env.DISABLE_HMR === 'true';
    const isHttpsApp = (process.env.APP_URL || '').startsWith('https://');
    if (disableHmr) {
      app.get('/@vite/client', (_req, res) => {
        res.setHeader('Content-Type', 'application/javascript; charset=utf-8');
        res.send(`
const sheetsMap = new Map();
export function updateStyle(id, content) {
  let style = sheetsMap.get(id);
  if (!style) {
    style = document.createElement('style');
    style.setAttribute('type', 'text/css');
    style.setAttribute('data-vite-dev-id', id);
    style.textContent = content;
    document.head.appendChild(style);
  } else if (style.textContent !== content) {
    style.textContent = content;
  }
  sheetsMap.set(id, style);
}
export function removeStyle(id) {
  const style = sheetsMap.get(id);
  if (style) {
    style.remove();
    sheetsMap.delete(id);
  }
}
export function createHotContext() {
  return {
    data: {},
    accept() {},
    acceptExports() {},
    dispose() {},
    prune() {},
    decline() {},
    invalidate() {},
    on() {},
    off() {},
    send() {},
  };
}
export function injectQuery(url, queryToInject) {
  if (url[0] !== '.' && url[0] !== '/') return url;
  const pathname = url.replace(/[?#].*$/, '');
  const parsed = new URL(url, 'http://vite.dev');
  return pathname + '?' + queryToInject + (parsed.search ? '&' + parsed.search.slice(1) : '') + (parsed.hash || '');
}
export class ErrorOverlay extends HTMLElement {}
`);
      });
    }
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: {
        middlewareMode: true,
        ws: disableHmr ? false : undefined,
        hmr: disableHmr
          ? false
          : isHttpsApp
            ? { server: httpServer, clientPort: 443, protocol: 'wss' }
            : { server: httpServer },
      },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  }

  httpServer.listen(3000, '0.0.0.0', () => {
    console.log('GT Book Control Center Studio running on http://0.0.0.0:3000');
  });
}

startServer();
