// Draws public/og/*.png, the 1200x630 pictures shown when a public page is shared. Run by hand after changing
// a headline or the sample families: node scripts/og-cards.mjs (needs Microsoft Edge or Chrome; fonts come from node_modules).
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { createServer } from 'vite'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const browser = [process.env.BROWSER_EXE, 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome', '/usr/bin/chromium'].find((p) => p && existsSync(p))
if (!browser) throw new Error('no browser found; set BROWSER_EXE')

const vite = await createServer({ root, logLevel: 'error', server: { middlewareMode: true }, appType: 'custom' })
const { COUNTRY_SETS } = await vite.ssrLoadModule('/src/components/landing/countries.ts')
const { passbookView, formatMoney } = await vite.ssrLoadModule('/src/components/landing/passbook.ts')

const book = (c) => {
  const set = COUNTRY_SETS[c]
  const page = passbookView(set, 'you')
  return { title: `The ${set.family} family`, rows: page.lines.map((l) => [l.label, formatMoney(l.amount, l.currency)]), total: ['One total', formatMoney(page.total, page.currency)] }
}
const gh = COUNTRY_SETS.gh
const cards = {
  home: { headline: 'Family money in every currency. One clear total.', ...book('gh') },
  ghana: { headline: gh.headline, ...book('gh') },
  nigeria: { headline: COUNTRY_SETS.ng.headline, ...book('ng') },
  india: { headline: COUNTRY_SETS.in.headline, ...book('in') },
  nominee: {
    headline: 'Your family will know where the money is.', title: `Your nominee: ${gh.nominee}`,
    rows: [['Until she asks', 'sees nothing'], ['She asks', 'you are told'], ['You can refuse', 'before it opens'], ['Waiting period', 'you choose']], total: ['After the wait', 'read only'],
  },
  'family-business': {
    headline: 'Shared books, with the right access for each person.', title: gh.business.shop,
    rows: [[`${gh.business.owner}, owner`, 'everything'], [`${gh.business.staff}, staff`, 'enters sales'], [`${gh.business.accountant}, accountant`, 'reports, not cash']], total: ['Each branch', 'its own project'],
  },
  'sending-money-home-to-build-a-house-in-ghana': {
    headline: 'Building a house in Ghana from abroad: keep track of every cedi.', title: 'The house, March',
    rows: [['Sent', '£4,500'], ['Arrived', 'GH₵87,800'], ['Spent', 'GH₵78,000']], total: ['Should be left', 'GH₵9,800'],
  },
  'naira-and-dollar-accounts-one-total': {
    headline: 'Naira and dollar accounts: one honest total.', title: 'Same money, new rate',
    rows: [['At ₦1,500 to $1', '₦10,500,000'], ['At ₦1,800 to $1', '₦11,700,000'], ['In dollars, before', '$7,000'], ['In dollars, after', '$6,500']], total: ['Saved or spent', 'nothing'],
  },
  'susu-and-ajo-records-everyone-trusts': {
    headline: 'Susu and ajo records everyone trusts.', title: 'March, six members',
    rows: [['Each pays', 'GH₵500'], ['The pot', 'GH₵3,000'], ['Collected', 'GH₵2,800'], ['Yaw still owes', 'GH₵200']], total: ['Written down', 'the same day'],
  },
  'separate-books-for-a-family-business': {
    headline: 'Shop, warehouse, family: separate books.', title: 'One month',
    rows: [['Shop profit', 'GH₵18,000'], ['Warehouse costs', 'GH₵6,000'], ['Business profit', 'GH₵12,000'], ['Taken home', 'GH₵8,000']], total: ['Left in the business', 'GH₵4,000'],
  },
  'fd-and-rd-maturity-dates': {
    headline: 'FD and RD maturity dates: never miss one.', title: 'Deposits, soonest first',
    rows: [['10 Feb 2027', '₹2,00,000'], ['2 Apr 2027', '₹5,00,000'], ['1 Jul 2027', '₹2,40,000'], ['18 Sep 2027', '₹3,00,000']], total: ['Reminders', 'a month before'],
  },
  'what-your-family-should-know-about-your-money': {
    headline: 'What your family should know about your money.', title: 'Ravi\'s list',
    rows: [['Flat in Pune', '₹60,00,000'], ['Bank and deposits', '₹8,00,000'], ['Mutual funds', '₹8,00,000'], ['Home loan', 'owes ₹20,00,000']], total: ['Who to call', 'on the list'],
  },
  'one-net-worth-four-currencies': {
    headline: 'One net worth, four currencies.', title: 'Kofi and Ngozi, in pounds',
    rows: [['£6,000', '£6,000'], ['$2,500', '£2,000'], ['GH₵60,000', '£3,000'], ['₦4,000,000', '£2,000']], total: ['Net worth', '£13,000'],
  },
  'share-a-family-budget-without-sharing-everything': {
    headline: 'Sharing a family budget without sharing everything.', title: 'Home, one month',
    rows: [['Daniel puts in', '£1,680'], ['Grace puts in', '£1,120'], ['Spent', '£2,820']], total: ['Everything else', 'stays private'],
  },
  'self-hosting': {
    headline: 'CountPanda on your own server, kept up to date for you.', title: 'Your server',
    rows: [['Your records', 'stay with you'], ['Features', 'every one'], ['Set-up', 'one-time fee']], total: ['Upgrades', 'no extra cost'],
  },
}

const row = ([a, b], cls = '') => `<div class="row ${cls}"><span>${a}</span><b>${b}</b></div>`
const fontUrl = (pkg, file) => pathToFileURL(join(root, 'node_modules', '@fontsource-variable', pkg, 'files', file)).href
const PANDA = '<svg viewBox="0 0 32 32"><circle cx="7" cy="8" r="5" fill="#1A1A1A"/><circle cx="25" cy="8" r="5" fill="#1A1A1A"/><circle cx="16" cy="18" r="12.5" fill="#fff" stroke="#1A1A1A" stroke-width="2"/><ellipse cx="11.2" cy="16.6" rx="3.5" ry="4.4" transform="rotate(-18 11.2 16.6)" fill="#1A1A1A"/><ellipse cx="20.8" cy="16.6" rx="3.5" ry="4.4" transform="rotate(18 20.8 16.6)" fill="#1A1A1A"/><ellipse cx="11.4" cy="16.4" rx="1.3" ry="1.9" fill="none" stroke="#fff" stroke-width="1.1"/><ellipse cx="20.6" cy="16.4" rx="1.3" ry="1.9" fill="none" stroke="#fff" stroke-width="1.1"/><ellipse cx="16" cy="23.4" rx="2.3" ry="1.6" fill="#19B36B"/></svg>'
const html = (c) => `<!doctype html><meta charset="utf-8">
<style>
@font-face{font-family:Bricolage;src:url(${fontUrl('bricolage-grotesque', 'bricolage-grotesque-latin-wght-normal.woff2')}) format('woff2');font-weight:200 800}
@font-face{font-family:Figtree;src:url(${fontUrl('figtree', 'figtree-latin-wght-normal.woff2')}) format('woff2');font-weight:300 900}
@font-face{font-family:Bricolage;src:url(${fontUrl('bricolage-grotesque', 'bricolage-grotesque-latin-ext-wght-normal.woff2')}) format('woff2');font-weight:200 800;unicode-range:U+0100-02BA,U+20A0-20C0}
@font-face{font-family:Figtree;src:url(${fontUrl('figtree', 'figtree-latin-ext-wght-normal.woff2')}) format('woff2');font-weight:300 900;unicode-range:U+0100-02BA,U+20A0-20C0}
*{box-sizing:border-box;margin:0}body{position:relative;width:1200px;height:630px;overflow:hidden;background:#F4FBF6;color:#1A1A1A;font-family:Figtree,sans-serif;display:grid;grid-template-columns:590px 470px;gap:40px;padding:0 50px;align-items:center}
.blob{position:absolute;border-radius:50%}.b1{width:420px;height:420px;right:-120px;top:-140px;background:rgba(255,182,39,.28)}.b2{width:260px;height:260px;left:470px;bottom:-130px;background:rgba(255,107,94,.16)}
.brand{display:flex;align-items:center;gap:14px;font:800 36px Bricolage,sans-serif;letter-spacing:-.02em}.brand svg{width:56px;height:56px}
h1{font:800 64px/1.04 Bricolage,sans-serif;letter-spacing:-.03em;margin:36px 0 30px;text-wrap:balance}p{font-size:25px;color:#4A5550}
.book{position:relative;background:#fff;border:3px solid #1A1A1A;border-radius:28px;padding:28px 30px 24px;box-shadow:0 14px 0 -3px #FFB627,0 14px 0 0 #1A1A1A}.book h2{font:800 30px Bricolage,sans-serif;letter-spacing:-.02em;padding-bottom:12px;border-bottom:2px solid #1A1A1A}
.row{display:flex;justify-content:space-between;gap:16px;font-size:23px;padding:13px 0;border-bottom:1px solid #D5E5DB;white-space:nowrap}.row b{font-weight:600;font-variant-numeric:tabular-nums}
.total{border:0;font-size:29px;padding:18px 0 0}.total b{font-family:Bricolage,sans-serif;font-weight:800;color:#0E8250}
</style>
<span class="blob b1"></span><span class="blob b2"></span>
<div style="position:relative"><div class="brand">${PANDA}CountPanda</div>
<h1>${c.headline}</h1><p>countpanda.com</p></div>
<div class="book"><h2>${c.title}</h2>${c.rows.map((r) => row(r)).join('')}${row(c.total, 'total')}</div>`

const out = join(root, 'public', 'og')
mkdirSync(out, { recursive: true })
const tmp = mkdtempSync(join(tmpdir(), 'ww-og-'))
try {
  for (const [name, card] of Object.entries(cards)) {
    const file = join(tmp, `${name}.html`)
    writeFileSync(file, html(card))
    execFileSync(browser, ['--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1', `--user-data-dir=${join(tmp, 'profile')}`, '--window-size=1200,630', '--virtual-time-budget=6000', `--screenshot=${join(out, `${name}.png`)}`, pathToFileURL(file).href], { stdio: 'ignore', timeout: 40000 })
  }
} finally {
  await vite.close()
  rmSync(tmp, { recursive: true, force: true, maxRetries: 5 })
}
