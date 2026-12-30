import { build } from 'esbuild'
import { readFile, writeFile } from 'node:fs/promises'

const target = new URL('../scripts/inbox.js', import.meta.url)
const { outputFiles } = await build({
  entryPoints: ['main.tsx'],
  bundle: true,
  minify: true,
  write: false,
  globalName: 'Coordinator',
  loader: { '.svg': 'text' },
  target: 'es2022',
  legalComments: 'eof',
  define: { 'process.env.NODE_ENV': '"production"' },
  banner: { js: '// Generated from coordinator/ui by npm run build. See THIRD_PARTY_NOTICES.md.' },
})
const licenses = await Promise.all(
  ['react', 'lobe-icons'].map((name) =>
    readFile(new URL('../licenses/' + name + '.txt', import.meta.url), 'utf8')
  )
)
const bundle = outputFiles[0].text + '/*\n' + licenses.map((s) => s.trim()).join('\n\n') + '\n*/\n'
if (!process.argv.includes('--check')) await writeFile(target, bundle)
else if ((await readFile(target, 'utf8')) !== bundle)
  throw Error('Stale inbox.js. Run npm run build in skills/coordinator/ui.')
