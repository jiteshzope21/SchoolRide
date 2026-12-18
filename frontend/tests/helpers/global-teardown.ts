import { execSync } from 'child_process';
import path from 'path';
import { fileURLToPath } from 'url';
import { PW_STATE_FILE } from './global-setup';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export default async function globalTeardown() {
  const rootDir = path.resolve(__dirname, '..', '..', '..');
  const py = path.join(rootDir, 'backend', '.venv', 'Scripts', 'python.exe');
  const script = path.join(rootDir, 'scripts', 'pw_seed_and_cleanup.py');
  execSync(`"${py}" "${script}" cleanup "${PW_STATE_FILE}"`, { cwd: rootDir, stdio: 'inherit' });
}
