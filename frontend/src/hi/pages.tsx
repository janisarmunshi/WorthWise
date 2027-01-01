/** The Hindi pages: ready-made at build time like the articles, with no app script. The calls to action are plain
 * links into the English app (?signup=1 / ?signin=1), so they work without JavaScript and say where people came from. */
import type { ComponentType, ReactNode } from 'react'
import { Faq } from '@/components/landing/Faq'
import { publicHref } from '@/components/landing/audiences'
import { GuidePage } from '@/guides/GuidePage'
import { guideHead } from '@/guides/head'
import { Book, Closing, Hero as KitHero, List, Section, Shell as KitShell, type GuideUi } from '@/guides/kit'
import type { GuideContent } from '@/guides/types'
import { APP_IN_ENGLISH, HI_BUDGET, HI_HOME, HI_KHARCH, HI_LOAN, HI_NOMINEE, HI_UDHAR, HINDI_CONTENT, SIGNIN_HREF, SIGNUP_HREF, type HindiContent } from './content'

export interface HindiPage extends HindiContent {
  Page: ComponentType
}

/** The Hindi words of the shared guide pieces. */
export function hindiUi(page: HindiContent): GuideUi {
  const english = page.twin ?? '/india'
  return {
    home: { href: '/hi/', label: 'CountPanda हिन्दी होम' },
    navLabel: 'भाषा और साइन इन',
    other: { href: publicHref(english), label: 'English', lang: 'en', hrefLang: english === '/nominee' ? 'en' : 'en-IN' },
    signin: { href: SIGNIN_HREF, label: 'साइन इन' },
    signup: { href: SIGNUP_HREF, label: 'फ्री अकाउंट बनाइए', short: 'फ्री अकाउंट' },
    faqButton: 'सवाल-जवाब',
    note: APP_IN_ENGLISH,
    crumbs: page.path === '/hi' ? undefined : [['CountPanda', '/'], ['हिन्दी', '/hi/'], [page.heading, '']],
    footer: [
      HINDI_CONTENT.map((p) => ({ href: `${p.path}/`, label: p.heading })),
      [
        { href: '/india/', label: 'India (English)', lang: 'en', hrefLang: 'en-IN' },
        { href: '/articles/', label: 'Articles', lang: 'en' },
        { href: '/features/', label: 'All features', lang: 'en' },
      ],
    ],
    footerNote: `${APP_IN_ENGLISH} नियम और प्राइवेसी नोटिस अंग्रेज़ी में हैं।`,
  }
}

const Shell = ({ page, children }: { page: HindiContent; children: ReactNode }) => <KitShell ui={hindiUi(page)}>{children}</KitShell>
const Hero = ({ page, intro, children }: { page: HindiContent; intro: string; children?: ReactNode }) => <KitHero heading={page.heading} intro={intro}>{children}</KitHero>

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

const fromData = (p: GuideContent): HindiPage => ({ ...p, Page: () => <GuidePage page={p} ui={hindiUi(p)} /> })

export const HINDI_PAGES: HindiPage[] = [
  { ...HI_HOME, Page: HiHome },
  { ...HI_BUDGET, Page: HiBudget },
  { ...HI_NOMINEE, Page: HiNominee },
  fromData(HI_KHARCH),
  fromData(HI_UDHAR),
  fromData(HI_LOAN),
]

/** The head of a Hindi page (see guideHead). */
export const hindiHead = guideHead
