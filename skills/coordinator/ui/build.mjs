import { build } from 'esbuild'
import { readFile, writeFile } from 'node:fs/promises'

const target = new URL('../scripts/inbox.js', import.meta.url)
const { outputFiles, metafile } = await build({
  entryPoints: ['main.tsx'],
  bundle: true,
  minify: true,
  write: false,
  metafile: true,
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
const dependencies = new Set(
  Object.entries(Object.values(metafile.outputs)[0].inputs)
    .filter(([file, info]) => file.startsWith('node_modules/') && info.bytesInOutput)
    .map(([file]) => file.split('/')[1])
)
const notices = new Map()
for (const name of [...dependencies].sort()) {
  if (['react', 'react-dom', 'scheduler', '@lobehub'].includes(name)) continue
  const dir = 'node_modules/' + name + '/'
  const text = await readFile(dir + 'LICENSE', 'utf8').catch(() => readFile(dir + 'license', 'utf8'))
  const license = text.trimEnd()
  notices.set(license, [...(notices.get(license) ?? []), name])
}
const graphNotices = [...notices].map(([text, names]) => names.join(', ') + '\n\n' + text).join('\n\n') + '\n'
const noticeFile = new URL('../licenses/graph.txt', import.meta.url)
if (!process.argv.includes('--check')) await writeFile(noticeFile, graphNotices)
else if ((await readFile(noticeFile, 'utf8')) !== graphNotices) throw Error('Stale graph licenses')
licenses.push(graphNotices)
const bundle = outputFiles[0].text + '/*\n' + licenses.map((s) => s.trim()).join('\n\n') + '\n*/\n'
if (!process.argv.includes('--check')) await writeFile(target, bundle)
else if ((await readFile(target, 'utf8')) !== bundle)
  throw Error('Stale inbox.js. Run npm run build in skills/coordinator/ui.')
