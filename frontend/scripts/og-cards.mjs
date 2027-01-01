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
  features: {
    headline: 'Everything CountPanda does, on one page.', title: 'By area',
    rows: [['Budgets and spending', 'built'], ['Accounts and currencies', 'built'], ['Loans, deposits, money lent', 'built'], ['Sharing and nominee', 'built']], total: ['Still planned', 'marked as such'],
  },
  hi: {
    lang: 'hi', headline: 'परिवार के खर्च, बजट और पैसों का हिसाब एक जगह।', title: 'शर्मा परिवार, इस महीने',
    rows: [['सैलरी, रोहन', '₹1,20,000'], ['किराया और स्कूल फीस', '₹38,000'], ['होम लोन EMI', '₹24,500'], ['अमित को उधार', '₹20,000']], total: ['महीने के लिए बचा', '₹16,500'],
  },
  'hi-ghar-ka-budget': {
    lang: 'hi', headline: 'घर का बजट कैसे बनाएं: आसान तरीका और उदाहरण।', title: '₹85,000 महीने का घर',
    rows: [['किराया या EMI', '₹22,000'], ['राशन, सब्ज़ी, दूध', '₹14,000'], ['स्कूल फीस', '₹6,000'], ['बचत, पहले अलग', '₹15,000']], total: ['हाथ में बचा', '₹10,000'],
  },
  'hi-nominee': {
    lang: 'hi', headline: 'आपके परिवार को पता रहेगा कि पैसा कहाँ है।', title: 'नॉमिनी: सारा',
    rows: [['जब तक न माँगे', 'कुछ नहीं दिखता'], ['वह माँगती है', 'मुझे ईमेल आता है'], ['मैं मना कर सकती हूँ', 'खुलने से पहले'], ['इंतज़ार', '14 दिन, मेरी पसंद']], total: ['इंतज़ार के बाद', 'सिर्फ़ पढ़ना'],
  },
  'india-nri-family-finance': {
    headline: 'NRI family finance: money in India and abroad, one total.', title: 'Arjun and Meera, in ₹',
    rows: [['AED 35,000', '₹8,05,000'], ['$8,000', '₹6,72,000'], ['Rupee accounts', '₹5,60,000'], ['Home loan', '−₹18,00,000']], total: ['One total', '₹2,37,000'],
  },
  'india-loan-emi-tracker': {
    headline: 'See how much of your loan is left, EMI by EMI.', title: '₹30 lakh at 8.5%, 20 years',
    rows: [['EMI', '₹26,035'], ['First EMI: interest', '₹21,250'], ['First EMI: principal', '₹4,785'], ['Owed after 12 EMIs', '₹29,40,293']], total: ['Prepay ₹2 lakh', '34 months sooner'],
  },
  'india-money-lent-tracker': {
    headline: 'Keep track of money lent to friends and family.', title: 'Lent to Amit',
    rows: [['Lent in January', '₹40,000'], ['Paid back, 10 Feb', '₹10,000'], ['Paid back, 12 Mar', '₹5,000']], total: ['Still owed', '₹25,000'],
  },
  'hi-ghar-kharch-ka-hisab': {
    lang: 'hi', headline: 'घर खर्च का हिसाब कैसे रखें।', title: 'एक महीने का घर खर्च',
    rows: [['राशन और किराना', '₹11,400'], ['सब्ज़ी, फल, दूध', '₹5,600'], ['आना-जाना, पेट्रोल', '₹4,800'], ['बाकी सब', '₹13,200']], total: ['कुल खर्च', '₹35,000'],
  },
  'hi-udhar-ka-hisab': {
    lang: 'hi', headline: 'किसको कितना उधार दिया, सब याद रहेगा।', title: 'अमित को उधार',
    rows: [['उधार दिया', '₹40,000'], ['लौटाया, 10 फ़रवरी', '₹10,000'], ['लौटाया, 12 मार्च', '₹5,000']], total: ['अभी बाकी', '₹25,000'],
  },
  'hi-loan-emi-ka-hisab': {
    lang: 'hi', headline: 'लोन कितना बाकी है, हर EMI के साथ।', title: '₹30 लाख, 8.5%, 20 साल',
    rows: [['EMI', '₹26,035'], ['पहली EMI: ब्याज', '₹21,250'], ['पहली EMI: मूलधन', '₹4,785'], ['12 EMI के बाद बाकी', '₹29,40,293']], total: ['₹2 लाख पहले चुकाए', '34 महीने जल्दी'],
  },
  'salary-ka-hisab-kaise-rakhe': {
    headline: 'Salary ka hisab: 20 tareekh tak paisa kyun khatam hota hai.', title: 'Neha aur Rohan',
    rows: [['Salary', '₹62,000'], ['Fixed kharche', '₹36,700'], ['Mahine ke liye', '₹25,300'], ['Roz ke liye', '₹843']], total: ['20 tareekh ko bache', '₹1,200'],
  },
  'ghar-ka-budget-kaise-banaye': {
    headline: 'Ghar ka budget kaise banaye, ek example ke saath.', title: 'Priya aur Karan',
    rows: [['Kamaai', '₹85,000'], ['Plan', '₹75,000'], ['Asli kharcha', '₹77,100'], ['Gunjaish', '₹10,000']], total: ['Phir bhi bache', '₹7,900'],
  },
  'udhar-diya-paisa-wapas-kaise-mange': {
    headline: 'Udhar diya paisa wapas kaise mange, rishta bachaakar.', title: 'Suresh aur Amit',
    rows: [['Udhar diya', '₹40,000'], ['Wapas aaya', '₹15,000'], ['Kishtein', '3']], total: ['Baaki', '₹25,000'],
  },
  'family-ko-paise-ki-jankari': {
    headline: 'Family ko paise ki jankari: ek checklist.', title: 'Vikram ki list',
    rows: [['Bank aur FD', '₹8,20,000'], ['Sona aur plot', '₹20,40,000'], ['Car loan', 'dena ₹2,10,000'], ['Insurance', 'cover, joda nahi']], total: ['Kisse baat karein', 'list mein'],
  },
  'self-hosting': {
    headline: 'CountPanda on your own server, kept up to date for you.', title: 'Your server',
    rows: [['Your records', 'stay with you'], ['Features', 'every one'], ['Set-up', 'one-time fee']], total: ['Upgrades', 'no extra cost'],
  },
}

const row = ([a, b], cls = '') => `<div class="row ${cls}"><span>${a}</span><b>${b}</b></div>`
const fontUrl = (pkg, file) => pathToFileURL(join(root, 'node_modules', '@fontsource-variable', pkg, 'files', file)).href
const devanagariUrl = (w) => pathToFileURL(join(root, 'node_modules', '@fontsource', 'noto-sans-devanagari', 'files', `noto-sans-devanagari-devanagari-${w}-normal.woff2`)).href
const brandUrl = (file) => pathToFileURL(join(root, 'src', 'assets', 'brand', file)).href
const BRAND = `<img class="mark" src="${brandUrl('mark.png')}" alt=""><img class="word" src="${brandUrl('wordmark.png')}" alt="CountPanda">`
const html = (c) => `<!doctype html><html lang="${c.lang ?? 'en'}"><meta charset="utf-8">
<style>
@font-face{font-family:Devanagari;src:url(${devanagariUrl(400)}) format('woff2');font-weight:400}
@font-face{font-family:Devanagari;src:url(${devanagariUrl(700)}) format('woff2');font-weight:700}
[lang=hi] h1,[lang=hi] .book h2,[lang=hi] .total b{font-family:Devanagari,sans-serif;font-weight:700;letter-spacing:0}[lang=hi] h1{font-size:58px;line-height:1.18}[lang=hi] body,[lang=hi] .row{font-family:Devanagari,sans-serif}
@font-face{font-family:Bricolage;src:url(${fontUrl('bricolage-grotesque', 'bricolage-grotesque-latin-wght-normal.woff2')}) format('woff2');font-weight:200 800}
@font-face{font-family:Figtree;src:url(${fontUrl('figtree', 'figtree-latin-wght-normal.woff2')}) format('woff2');font-weight:300 900}
@font-face{font-family:Bricolage;src:url(${fontUrl('bricolage-grotesque', 'bricolage-grotesque-latin-ext-wght-normal.woff2')}) format('woff2');font-weight:200 800;unicode-range:U+0100-02BA,U+20A0-20C0}
@font-face{font-family:Figtree;src:url(${fontUrl('figtree', 'figtree-latin-ext-wght-normal.woff2')}) format('woff2');font-weight:300 900;unicode-range:U+0100-02BA,U+20A0-20C0}
*{box-sizing:border-box;margin:0}body{position:relative;width:1200px;height:630px;overflow:hidden;background:#F4FBF6;color:#1A1A1A;font-family:Figtree,sans-serif;display:grid;grid-template-columns:590px 470px;gap:40px;padding:0 50px;align-items:center}
.blob{position:absolute;border-radius:50%}.b1{width:420px;height:420px;right:-120px;top:-140px;background:rgba(255,182,39,.28)}.b2{width:260px;height:260px;left:470px;bottom:-130px;background:rgba(255,107,94,.16)}
.brand{display:flex;align-items:center;gap:14px}.brand .mark{width:64px;height:64px}.brand .word{height:38px;width:auto}
h1{font:800 64px/1.04 Bricolage,sans-serif;letter-spacing:-.03em;margin:36px 0 30px;text-wrap:balance}p{font-size:25px;color:#4A5550}
.book{position:relative;background:#fff;border:3px solid #1A1A1A;border-radius:28px;padding:28px 30px 24px;box-shadow:0 14px 0 -3px #FFB627,0 14px 0 0 #1A1A1A}.book h2{font:800 30px Bricolage,sans-serif;letter-spacing:-.02em;padding-bottom:12px;border-bottom:2px solid #1A1A1A}
.row{display:flex;justify-content:space-between;gap:16px;font-size:23px;padding:13px 0;border-bottom:1px solid #D5E5DB;white-space:nowrap}.row b{font-weight:600;font-variant-numeric:tabular-nums}
.total{border:0;font-size:29px;padding:18px 0 0}.total b{font-family:Bricolage,sans-serif;font-weight:800;color:#0E8250}
</style>
<span class="blob b1"></span><span class="blob b2"></span>
<div style="position:relative"><div class="brand">${BRAND}</div>
<h1>${c.headline}</h1><p>countpanda.com</p></div>
<div class="book"><h2>${c.title}</h2>${c.rows.map((r) => row(r)).join('')}${row(c.total, 'total')}</div>`

const out = join(root, 'public', 'og')
mkdirSync(out, { recursive: true })
const tmp = mkdtempSync(join(tmpdir(), 'ww-og-'))
try {
  // OG_ONLY=hi,features draws only those; without it every picture is drawn again
  const only = process.env.OG_ONLY?.split(',')
  for (const [name, card] of Object.entries(cards).filter(([n]) => !only || only.includes(n))) {
    const file = join(tmp, `${name}.html`)
    writeFileSync(file, html(card))
    execFileSync(browser, ['--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1', `--user-data-dir=${join(tmp, 'profile')}`, '--window-size=1200,630', '--virtual-time-budget=6000', `--screenshot=${join(out, `${name}.png`)}`, pathToFileURL(file).href], { stdio: 'ignore', timeout: 40000 })
  }
} finally {
  await vite.close()
  rmSync(tmp, { recursive: true, force: true, maxRetries: 5 })
}
