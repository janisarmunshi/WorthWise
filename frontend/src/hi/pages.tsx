/** The Hindi pages: ready-made at build time like the articles, with no app script. The calls to action are plain
 * links into the English app (?signup=1 / ?signin=1), so they work without JavaScript and say where people came from. */
import type { ComponentType, ReactNode } from 'react'
import { Logo } from '@/components/brand/Logo'
import { Faq } from '@/components/landing/Faq'
import { publicHref } from '@/components/landing/audiences'
import { SITE, alternateTags, basicTags, breadcrumbLd, faqLd, publicUrl } from '@/components/landing/seo'
import { LegalLinks } from '@/legal/LegalLinks'
import { APP_IN_ENGLISH, HI_BUDGET, HI_HOME, HI_NOMINEE, HINDI_CONTENT, SIGNIN_HREF, SIGNUP_HREF, type HindiContent } from './content'

export interface HindiPage extends HindiContent {
  Page: ComponentType
}

const H2 = ({ children }: { children: ReactNode }) => (
  <h2 className="landing-display max-w-2xl text-3xl text-[#1A1A1A] md:text-[2.6rem] md:leading-tight">{children}</h2>
)

const Button = ({ href, children, light }: { href: string; children: ReactNode; light?: boolean }) => (
  <a href={href} className={`landing-focus inline-block rounded-full px-6 py-3 font-semibold ${light ? 'bg-[#FFB627] text-[#1A1A1A] hover:bg-[#FFC54D]' : 'bg-[#0E8250] text-white hover:bg-[#0B6E43]'}`}>{children}</a>
)

function Shell({ page, children }: { page: HindiContent; children: ReactNode }) {
  const english = publicHref(page.twin ?? '/india')
  return (
    <div className="landing flex min-h-screen flex-col bg-[#F4FBF6] text-[#1A1A1A]">
      <header className="border-b-2 border-[#1A1A1A] bg-white text-[#1A1A1A]">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-4 md:px-8">
          <a href="/hi/" className="landing-focus rounded" aria-label="CountPanda हिन्दी होम"><Logo size="sm" /></a>
          <nav className="flex items-center gap-2 text-sm" aria-label="भाषा और साइन इन">
            <a href={english} hrefLang={page.twin === '/nominee' ? 'en' : 'en-IN'} lang="en" className="landing-focus rounded-full px-2 py-2 text-[#1A1A1A]/75 hover:text-[#1A1A1A]">English</a>
            <a href={SIGNIN_HREF} className="landing-focus rounded-full px-2 py-2 font-medium hover:underline">साइन इन</a>
            <a href={SIGNUP_HREF} className="landing-focus whitespace-nowrap rounded-full bg-[#0E8250] px-3 py-2 font-semibold text-white hover:bg-[#0B6E43]">फ्री अकाउंट</a>
          </nav>
        </div>
      </header>
      <main className="flex-1">{children}</main>
      <footer className="bg-[#1A1A1A] text-sm text-[#F4FBF6]/70">
        <div className="mx-auto max-w-6xl space-y-2 px-5 py-8 md:px-8">
          <p className="flex flex-wrap gap-x-4 gap-y-1">
            {HINDI_CONTENT.map((p) => (
              <a key={p.path} href={`${p.path}/`} className="landing-focus-light rounded text-[#F4FBF6] hover:underline">{p.heading}</a>
            ))}
          </p>
          <p className="flex flex-wrap gap-x-4 gap-y-1">
            <a href="/india/" hrefLang="en-IN" lang="en" className="landing-focus-light rounded text-[#F4FBF6] hover:underline">India (English)</a>
            <a href="/articles/" lang="en" className="landing-focus-light rounded text-[#F4FBF6] hover:underline">Articles</a>
            <a href="/features/" lang="en" className="landing-focus-light rounded text-[#F4FBF6] hover:underline">All features</a>
          </p>
          <p>{APP_IN_ENGLISH} नियम और प्राइवेसी नोटिस अंग्रेज़ी में हैं।</p>
          <div lang="en"><LegalLinks /></div>
        </div>
      </footer>
    </div>
  )
}

function Hero({ page, intro, children }: { page: HindiContent; intro: string; children?: ReactNode }) {
  return (
    <section>
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-14 md:px-8 md:py-20 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:items-center lg:gap-16">
        <div>
          <h1 className="landing-display max-w-xl text-[2.4rem] leading-[1.15] sm:text-5xl">{page.heading}</h1>
          <p className="mt-6 max-w-lg text-lg leading-relaxed text-[#4A5550]">{intro}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button href={SIGNUP_HREF}>फ्री अकाउंट बनाइए</Button>
            <a href="#faq" className="landing-focus rounded-full border-2 border-[#1A1A1A] bg-white px-6 py-3 font-semibold hover:bg-[#1A1A1A]/5">सवाल-जवाब</a>
          </div>
          <p className="mt-5 max-w-lg text-sm text-[#4A5550]">{APP_IN_ENGLISH}</p>
        </div>
        {children}
      </div>
    </section>
  )
}

const Book = ({ caption, rows, total, stamp }: { caption: string; rows: [string, string][]; total: [string, string]; stamp: string }) => (
  <figure className="landing-book px-6 py-6 text-[#1A1A1A] sm:px-8">
    <figcaption className="text-sm text-[#4A5550]">{caption}</figcaption>
    <ul className="mt-2">
      {rows.map(([label, amount]) => (
        <li key={label} className="landing-book-row flex justify-between gap-4 py-3 text-lg"><span>{label}</span><b className="tabular-nums font-semibold">{amount}</b></li>
      ))}
    </ul>
    <p className="landing-display mt-4 flex justify-between gap-4 border-t-2 border-[#1A1A1A] pt-4 text-xl"><span>{total[0]}</span><span className="tabular-nums">{total[1]}</span></p>
    <span className="landing-stamp mt-5">{stamp}</span>
  </figure>
)

const List = ({ items, cols = 2 }: { items: { title: string; text: string }[]; cols?: 2 | 3 }) => (
  <ul className={`mt-10 grid gap-x-10 border-b border-[#1A1A1A]/15 sm:grid-cols-2 ${cols === 3 ? 'lg:grid-cols-3' : ''}`}>
    {items.map((it) => (
      <li key={it.title} className="border-t border-[#1A1A1A]/15 py-5">
        <h3 className="text-lg font-semibold text-[#1A1A1A]">{it.title}</h3>
        <p className="mt-1.5 max-w-prose leading-relaxed">{it.text}</p>
      </li>
    ))}
  </ul>
)

const Section = ({ heading, children, white }: { heading: string; children: ReactNode; white?: boolean }) => (
  <section className={white ? 'bg-[#FFFFFF]' : ''}>
    <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20"><H2>{heading}</H2>{children}</div>
  </section>
)

const Closing = ({ line }: { line: string }) => (
  <section className="bg-[#1A1A1A] text-[#F4FBF6]">
    <div className="mx-auto grid max-w-6xl gap-8 border-t-2 border-[#FFB627] px-5 py-16 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] md:items-end md:px-8">
      <p className="landing-display text-3xl md:text-4xl">{line}</p>
      <div className="flex flex-wrap gap-3 md:justify-end">
        <Button href={SIGNUP_HREF} light>फ्री अकाउंट बनाइए</Button>
        <a href={SIGNIN_HREF} className="landing-focus-light rounded-full border-2 border-[#F4FBF6]/60 px-6 py-3 font-semibold text-[#F4FBF6] hover:bg-[#F4FBF6]/10">साइन इन</a>
      </div>
    </div>
  </section>
)

function HiHome() {
  const problems = [
    { title: '20 तारीख तक पैसा खत्म?', text: 'हर खर्च लिखिए, चाहे कैश हो या UPI; एक एंट्री कुछ सेकंड की है। महीने के अंत में दिखेगा कि पैसा किस काम में और किसके हाथ से गया।' },
    { title: 'लोन की कितनी रकम बाकी है?', text: 'लोन एक बार जोड़िए। हर EMI में ब्याज और मूलधन अलग-अलग दिखता है, और पहले चुकाने पर क्या बदलेगा, वह भी।' },
    { title: 'किसको कितना उधार दिया?', text: 'तारीख, रकम और सबूत के साथ लिखिए। ईमेल से याद दिलाइए; उधार लेने वाले को अपना एक पेज मिलता है जिसमें बकाया दिखता है।' },
    { title: 'क्या परिवार को पता है कि पैसा कहाँ है?', text: 'नॉमिनी बनाइए। कुछ हो जाए तो वे सब देख सकते हैं, बदल नहीं सकते, और वह भी आपके तय किए इंतज़ार के बाद।' },
  ]
  const groups = [
    { title: 'बजट और खर्च', text: 'महीने का प्लान, जिसमें ऐप अंदाज़ा भरता है और आप बदल सकते हैं; खर्च की सीमा जो अगले महीने आगे बढ़ती है; कैटेगरी, व्यक्ति और महीने के हिसाब से रिपोर्ट; बचत के लक्ष्य।' },
    { title: 'खाते और करेंसी', text: 'हर बैंक खाता, कार्ड और कैश अपनी करेंसी में: ₹, AED, $, £ और बाकी। परिवार का एक कुल, उस करेंसी में जिसमें आप सोचते हैं।' },
    { title: 'संपत्ति और लोन', text: 'FD और RD मैच्योरिटी की तारीख के साथ; सोना, मकान और गाड़ी दस्तावेज़ों के साथ; लोन में ब्याज-मूलधन का बँटवारा और प्रीपेमेंट।' },
    { title: 'बिल और सब्सक्रिप्शन', text: 'क्या कब देना है उसका कैलेंडर, सब्सक्रिप्शन की सूची, कार्ड की ड्यू डेट, और सुबह का ईमेल कि आज क्या देना है।' },
    { title: 'प्राइवेसी और नॉमिनी', text: 'परिवार को रोल के साथ जोड़िए; निजी रकम निजी रहे; खाता नंबर जैसे ब्योरे एन्क्रिप्टेड वॉल्ट में; और एक नॉमिनी जो पढ़ सके, बदल न सके।' },
    { title: 'पारिवारिक कारोबार', text: 'हर दुकान या शाखा अपना प्रोजेक्ट, और अकाउंटेंट को रिपोर्ट दिखे पर कैश छूने की अनुमति न हो।' },
  ]
  return (
    <Shell page={HI_HOME}>
      <Hero page={HI_HOME} intro="सैलरी कहाँ गई, EMI कब कटेगी, किसको कितना उधार दिया, FD कब मैच्योर होगी: सब एक जगह। CountPanda परिवारों के लिए बना है और पूरी तरह फ्री है।">
        <Book caption="शर्मा परिवार, इस महीने" stamp="एक उदाहरण"
          rows={[['सैलरी, रोहन', '₹1,20,000'], ['किराया और स्कूल फीस', '₹38,000'], ['होम लोन EMI', '₹24,500'], ['राशन और बिल', '₹21,000'], ['अमित को उधार, 15 तारीख तक', '₹20,000']]}
          total={['महीने के लिए बचा', '₹16,500']} />
      </Hero>
      <Section heading="जैसे घर में सच में पैसा चलता है" white><List items={problems} /></Section>
      <Section heading="परिवार को क्या मिलता है">
        <List items={groups} cols={3} />
        <p className="mt-8 flex flex-wrap gap-x-6 gap-y-2">
          <a href="/hi/ghar-ka-budget/" className="landing-focus rounded text-lg font-semibold underline">घर का बजट कैसे बनाएं</a>
          <a href="/hi/nominee/" className="landing-focus rounded text-lg font-semibold underline">नॉमिनी एक्सेस कैसे काम करता है</a>
          <a href="/features/" lang="en" className="landing-focus rounded text-lg font-semibold underline">सभी फीचर (English)</a>
        </p>
      </Section>
      <Section heading="फ्री है, और फ्री रहेगा" white>
        <List items={[
          { title: 'हमेशा फ्री', text: 'हर फीचर, हर खाते के लिए। कोई पेड प्लान बाद में भी नहीं। परिवार के जितने लोग चाहें, जोड़िए।' },
          { title: 'आपका डेटा कभी बिकता नहीं', text: 'न विज्ञापन, न आपके रिकॉर्ड किसी और को। जब चाहें सब कुछ एक्सपोर्ट करके ले जाइए।' },
          { title: 'जितना ठीक लगे, उतना दीजिए', text: 'जब CountPanda आपके काम आने लगे, तब जो ठीक लगे योगदान दीजिए। हर योगदान इसे बेहतर बनाने में लगता है।' },
          { title: 'बैंक लॉगिन नहीं', text: 'न बैंक का पासवर्ड, न कार्ड, न UPI। एंट्री आप लिखते हैं या स्टेटमेंट फ़ाइल इम्पोर्ट करते हैं।' },
        ]} />
      </Section>
      <Faq heading={HI_HOME.faqHeading} items={HI_HOME.faq} />
      <Closing line="आपका हिसाब, आपका ही रहता है।" />
    </Shell>
  )
}

function HiBudget() {
  const rows: [string, string][] = [
    ['आमदनी (दोनों की सैलरी)', '₹85,000'],
    ['किराया या EMI', '₹22,000'],
    ['राशन, सब्ज़ी, दूध', '₹14,000'],
    ['बिजली, गैस, मोबाइल, इंटरनेट', '₹4,500'],
    ['स्कूल फीस और ट्यूशन', '₹6,000'],
    ['आना-जाना, पेट्रोल', '₹5,000'],
    ['दवा और डॉक्टर', '₹2,500'],
    ['कभी-कभी: त्योहार, मेहमान, कपड़े', '₹6,000'],
    ['बचत (सैलरी आते ही अलग)', '₹15,000'],
  ]
  const steps = [
    { title: 'बजट का मतलब कम खर्च नहीं, पता होना है', text: 'बजट इसलिए नहीं कि हर चीज़ पर रोक लगे। इसलिए कि महीने की 5 तारीख को ही आपको पता हो कि 30 तारीख तक कितना बचेगा।' },
    { title: 'पहले पिछले दो महीने देखिए', text: 'बैंक स्टेटमेंट और UPI का इतिहास खोलिए। जो दिखे, वही सच है; जो लगता है, वह अक्सर कम निकलता है। खासकर बाहर का खाना और ऑनलाइन खरीदारी।' },
    { title: 'आठ से ज़्यादा हिस्से मत बनाइए', text: 'किराया/EMI, राशन, बिल, स्कूल, आना-जाना, दवा, कभी-कभी वाले खर्च, और बचत। ज़्यादा हिस्से बनाएँगे तो लिखना बोझ लगेगा और छूट जाएगा।' },
    { title: 'बचत पहले, खर्च बाद में', text: 'सैलरी आते ही बचत की रकम अलग खाते या RD में डाल दीजिए। बजट बची हुई रकम से बनाइए। जो हाथ में नहीं है, वह खर्च नहीं होता।' },
    { title: 'हर हफ्ते पाँच मिनट का मिलान', text: 'रविवार को देखिए: किस हिस्से में कितना गया, कितना बचा। महीने के बीच में सुधार आसान है, अंत में सिर्फ़ अफ़सोस होता है।' },
    { title: 'कभी-कभी वाले खर्च के लिए जगह रखिए', text: 'त्योहार, शादी, मेहमान, बीमारी: ये हर महीने नहीं आते, पर हर महीने थोड़ा रख लेंगे तो जब आएँगे, बजट नहीं टूटेगा।' },
  ]
  const inApp = [
    { title: 'महीने का प्लान ऐप भर देता है', text: 'पिछले महीनों से CountPanda हर हिस्से का अंदाज़ा खुद भरता है। आप रकम बदलिए; असली अंदाज़ा भी सहेजा रहता है, ताकि बाद में तुलना हो सके।' },
    { title: 'खर्च की सीमा आगे बढ़ती है', text: 'राशन में इस महीने ₹1,000 बचे, तो अगले महीने की सीमा में जुड़ जाते हैं। ज़्यादा खर्च हुआ, तो वह भी दिखता है।' },
    { title: 'घर का फंड साझा, निजी खाता निजी', text: 'दोनों की सैलरी लिखिए, घर का खर्च सबको दिखे, और निजी बचत की रकम सिर्फ़ उसी को जिसका खाता है।' },
    { title: 'रिपोर्ट बताती है कि पैसा कहाँ गया', text: 'कैटेगरी, व्यक्ति और महीने के हिसाब से। कैश और UPI दोनों की एंट्री आप खुद करते हैं, इसलिए रिपोर्ट उतनी ही सच्ची है जितना आपने लिखा।' },
  ]
  return (
    <Shell page={HI_BUDGET}>
      <Hero page={HI_BUDGET} intro="बजट कोई कठिन हिसाब नहीं है: पिछले महीने देखिए, आठ हिस्से बनाइए, बचत पहले अलग कीजिए और हर हफ्ते पाँच मिनट मिलान कीजिए। नीचे ₹85,000 कमाने वाले घर का पूरा उदाहरण है।">
        <Book caption="एक उदाहरण: ₹85,000 महीने का घर" stamp="हाथ में बचा: ₹10,000" rows={rows} total={['कुल बँटवारा', '₹75,000']} />
      </Hero>
      <Section heading="छह बातें, जिनसे बजट चल जाता है" white><List items={steps} /></Section>
      <Section heading="उदाहरण का हिसाब">
        <p className="mt-6 max-w-prose text-lg leading-relaxed">
          आमदनी ₹85,000। किराया या EMI ₹22,000, राशन ₹14,000, बिल ₹4,500, स्कूल ₹6,000, आना-जाना ₹5,000, दवा ₹2,500, कभी-कभी
          वाले खर्च ₹6,000 और बचत ₹15,000: कुल ₹75,000। हाथ में ₹10,000 बचते हैं, जो महीने के बीच के छोटे-मोटे खर्च के लिए हैं।
          अगर महीने के अंत में इसमें से कुछ बच जाए, तो वह बचत में जोड़ दीजिए।
        </p>
        <p className="mt-4 max-w-prose leading-relaxed text-[#4A5550]">ये रकमें सिर्फ़ उदाहरण हैं। आपके शहर और घर के हिसाब से अलग होंगी; तरीका वही रहता है।</p>
      </Section>
      <Section heading="CountPanda में यह कैसे होता है" white>
        <List items={inApp} />
        <p className="mt-8"><a href="/hi/" className="landing-focus rounded text-lg font-semibold underline">CountPanda क्या-क्या करता है</a></p>
      </Section>
      <Faq heading={HI_BUDGET.faqHeading} items={HI_BUDGET.faq} />
      <Closing line="बजट बनाने में पाँच मिनट। फिर हर हफ्ते पाँच मिनट।" />
    </Shell>
  )
}

function HiNominee() {
  const steps = [
    { title: 'नॉमिनी का नाम लिखिए', text: 'घर के लिए एक व्यक्ति चुनिए; चाहें तो हर प्रोजेक्ट के लिए अलग। उसे एक ईमेल जाता है कि आपने उसे नॉमिनी बनाया है।' },
    { title: 'जब तक वह न माँगे, कुछ नहीं दिखता', text: 'आज, कल, या अगले साल: नॉमिनी को आपका कोई खाता या रकम नहीं दिखती। वह सिर्फ़ जानता है कि वह नॉमिनी है।' },
    { title: 'वह एक्सेस माँगता है, आपको ईमेल आता है', text: 'कुछ होने पर नॉमिनी एक्सेस माँगता है। उसी समय आपको (और घर के बाकी मालिकों को) ईमेल जाता है।' },
    { title: 'आप मना कर सकते हैं', text: 'अगर आप ठीक हैं, तो एक क्लिक में मना कीजिए। माँग खत्म, कुछ नहीं खुलता।' },
    { title: 'इंतज़ार के बाद, सिर्फ़ पढ़ने की अनुमति', text: 'आपके चुने 1, 7, 14 या 30 दिन बीत जाएँ और आपने मना न किया हो, तो नॉमिनी सब देख सकता है, पर बदल कुछ नहीं सकता।' },
  ]
  const facts = [
    { title: 'अगर आप साइन इन ही न कर पाएँ', text: 'चाहें तो यह भी चालू कीजिए: 30, 60, 90 या 180 दिन तक आपने साइन इन नहीं किया, तो माँग अपने आप शुरू हो जाती है। फिर भी ऊपर वाली इंतज़ार की अवधि लागू होती है, और आपका एक साइन इन इसे रद्द कर देता है।' },
    { title: 'यह वसीयत नहीं है', text: 'नॉमिनी को सिर्फ़ यह दिखता है कि क्या कहाँ है। पैसा किसे मिलेगा, यह वसीयत और बैंक या बीमा का नॉमिनेशन तय करते हैं। वे अलग से ज़रूरी हैं।' },
    { title: 'वॉल्ट खोलने का रिकॉर्ड बनता है', text: 'खाता नंबर या दस्तावेज़ जैसी चीज़ें वॉल्ट में रहती हैं। नॉमिनी उन्हें खोले, तो हर बार उसका रिकॉर्ड बनता है।' },
    { title: 'हर प्रोजेक्ट का अलग नॉमिनी', text: 'घर के लिए बहन, दुकान के लिए भाई। हर नॉमिनी को सिर्फ़ उसी प्रोजेक्ट की जानकारी मिलती है।' },
  ]
  return (
    <Shell page={HI_NOMINEE}>
      <Hero page={HI_NOMINEE} intro="अपने हिसाब के लिए एक नॉमिनी चुनिए। आपको कुछ हो जाए, तो वह हर खाता देख सकता है, सिर्फ़ पढ़ने के लिए, और वह भी आपके तय किए इंतज़ार के बाद। तब तक उसे कुछ नहीं दिखता।">
        <Book caption="आयशा, सारा को नॉमिनी बनाते हुए" stamp="नॉमिनी: सारा"
          rows={[['जब तक वह न माँगे', 'कुछ नहीं दिखता'], ['वह माँगती है', 'मुझे ईमेल आता है'], ['मैं ठीक हूँ', 'मैं मना कर देती हूँ'], ['इंतज़ार की अवधि', '14 दिन, मेरी पसंद']]}
          total={['इंतज़ार के बाद', 'सिर्फ़ पढ़ना']} />
      </Hero>
      <Section heading="नॉमिनी एक्सेस ऐसे काम करता है" white>
        <ol className="landing-steps mt-10 grid gap-8 md:grid-cols-5 md:gap-6">
          {steps.map((s, i) => (
            <li key={s.title} className="landing-step relative pl-14 md:pl-0 md:pt-16">
              <span className="landing-display absolute left-0 top-0 flex h-10 w-10 items-center justify-center rounded-full border-2 border-[#1A1A1A] bg-[#FFB627] text-lg text-[#1A1A1A]" aria-hidden="true">{i + 1}</span>
              <h3 className="text-lg font-semibold text-[#1A1A1A]">{s.title}</h3>
              <p className="mt-2 leading-relaxed">{s.text}</p>
            </li>
          ))}
        </ol>
      </Section>
      <Section heading="जानने लायक बातें"><List items={facts} /></Section>
      <Faq heading={HI_NOMINEE.faqHeading} items={HI_NOMINEE.faq} />
      <Closing line="आपके बाद भी आपका परिवार अंधेरे में नहीं रहेगा।" />
    </Shell>
  )
}

export const HINDI_PAGES: HindiPage[] = [
  { ...HI_HOME, Page: HiHome },
  { ...HI_BUDGET, Page: HiBudget },
  { ...HI_NOMINEE, Page: HiNominee },
]

/** The head of a Hindi page: its own canonical, the language pairing with its English twin, the Devanagari font
 * sheet (loaded only here), the trail, and the visible questions as a FAQ description. */
export const hindiHead = (p: HindiContent): string => {
  const url = publicUrl(p.path)
  const trail: [string, string][] = p.path === '/hi' ? [['CountPanda', `${SITE}/`], [p.heading, url]] : [['CountPanda', `${SITE}/`], ['हिन्दी', `${SITE}/hi/`], [p.heading, url]]
  return [
    ...basicTags({ title: p.title, description: p.description, url, image: p.picture, type: 'website', lang: p.lang }),
    ...alternateTags(p.path),
    '<link rel="stylesheet" href="/fonts/devanagari.css" />',
    breadcrumbLd(trail),
    faqLd(p.faq),
  ].join('\n    ')
}
