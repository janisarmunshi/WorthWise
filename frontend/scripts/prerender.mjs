// After `vite build`: write each public page as a ready-made file, plus sitemap.xml and robots.txt.
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { build } from 'vite'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const dist = join(root, 'dist')
const out = join(root, 'node_modules', '.prerender')

await build({ root, logLevel: 'warn', build: { ssr: 'src/prerender.tsx', outDir: out, emptyOutDir: true, copyPublicDir: false } })
const { pages, articles, robotsTxt, sitemapXml } = await import(pathToFileURL(join(out, 'prerender.js')).href)

const swap = (html, find, put) => {
  if (html.split(find).length !== 2) throw new Error(`expected exactly one ${find} in dist/index.html`)
  return html.split(find).join(put)
}
let shell = readFileSync(join(dist, 'index.html'), 'utf8')
const title = shell.match(/<title>.*?<\/title>/s)[0]
const htmlTag = shell.match(/<html lang="[^"]*">/)[0]
const description = shell.match(/<meta name="description"[^>]*>/)[0]
shell = swap(shell, description, '')
const appScript = shell.match(/<script type="module"[^>]*><\/script>/)[0]

for (const p of [...pages(), ...articles()]) {
  const notFound = p.path === '/404'
  let html = swap(swap(swap(shell, title, p.head), '<div id="root"></div>', `<div id="root">${p.body}</div>`), appScript, p.app ? appScript : '')
  html = swap(html, htmlTag, `<html lang="${p.lang}">`)
  for (const [what, re] of [['h1', /<h1[ >]/g], ['title', /<title>/g], ['canonical', /rel="canonical"/g], ['description', /name="description"/g]]) {
    const n = (html.match(re) ?? []).length
    if (n !== (what === 'canonical' && notFound ? 0 : 1)) throw new Error(`${p.path}: ${n} ${what}, expected 1`)
  }
  if (!existsSync(join(dist, 'og', `${p.picture}.png`))) throw new Error(`${p.path}: no preview picture`)
  if (notFound) {
    writeFileSync(join(dist, '404.html'), html)
    console.log(`ready-made 404.html (${Math.round(html.length / 1024)} kB)`)
    continue
  }
  const dir = join(dist, p.path)
  mkdirSync(dir, { recursive: true })
  writeFileSync(join(dir, 'index.html'), html)
  console.log(`ready-made ${p.path} (${Math.round(html.length / 1024)} kB)`)
}
writeFileSync(join(dist, 'sitemap.xml'), sitemapXml())
writeFileSync(join(dist, 'robots.txt'), robotsTxt())
rmSync(out, { recursive: true, force: true })
