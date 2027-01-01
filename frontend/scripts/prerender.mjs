// After `vite build`: write each public page as a ready-made file, plus sitemap.xml and robots.txt.
import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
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
// the Devanagari font, loaded only by the Hindi pages (see hindiHead): two weights, the Devanagari range only
const fontsDir = join(dist, 'fonts')
mkdirSync(fontsDir, { recursive: true })
const fontSrc = join(root, 'node_modules', '@fontsource', 'noto-sans-devanagari', 'files')
const RANGE = 'U+0900-097F,U+1CD0-1CF9,U+200C-200D,U+20A8,U+20B9,U+25CC,U+A830-A839,U+A8E0-A8FF'
let fontCss = ''
for (const w of [400, 700]) {
  const name = `noto-sans-devanagari-${w}.woff2`
  copyFileSync(join(fontSrc, `noto-sans-devanagari-devanagari-${w}-normal.woff2`), join(fontsDir, name))
  fontCss += `@font-face{font-family:'Noto Sans Devanagari';font-style:normal;font-weight:${w};font-display:swap;src:url(/fonts/${name}) format('woff2');unicode-range:${RANGE}}\n`
}
writeFileSync(join(fontsDir, 'devanagari.css'), fontCss)
writeFileSync(join(dist, 'sitemap.xml'), sitemapXml())
writeFileSync(join(dist, 'robots.txt'), robotsTxt())
rmSync(out, { recursive: true, force: true })
