import { execSync } from 'child_process';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const PW_STATE_FILE = path.resolve(__dirname, '..', '..', 'test-results', 'pw_state.json');

export default async function globalSetup() {
  const rootDir = path.resolve(__dirname, '..', '..', '..');
  const fs = await import('fs');
  fs.mkdirSync(path.dirname(PW_STATE_FILE), { recursive: true });
  const py = path.join(rootDir, 'backend', '.venv', 'Scripts', 'python.exe');
  const script = path.join(rootDir, 'scripts', 'pw_seed_and_cleanup.py');
  execSync(`"${py}" "${script}" seed "${PW_STATE_FILE}"`, { cwd: rootDir, stdio: 'inherit' });
}
