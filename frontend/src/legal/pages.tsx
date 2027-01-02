/** The privacy notice and the service agreement: plain pages written when the site is built, like the articles.
 * Every statement here must match what the app does today. When the app changes how it handles data, change
 * this text and its date in the same release. */
import type { ComponentType, ReactNode } from 'react'
import { Breadcrumb, Shell, day } from '@/articles/ArticlePages'
import { SITE, basicTags, breadcrumbLd } from '@/components/landing/seo'
import { CONTACT_EMAIL, LEGAL_UPDATED, OPERATOR, PRIVACY_PATH, TERMS_PATH } from './paths'

export interface LegalPage {
  path: string
  title: string
  description: string
  heading: string
  /** YYYY-MM-DD */
  updated: string
  Page: ComponentType
}

const UPDATED = LEGAL_UPDATED
const mail = <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>

function Legal({ heading, children }: { heading: string; children: ReactNode }) {
  return (
    <Shell>
      <article className="mx-auto max-w-[42rem] px-5 py-12 md:py-16">
        <Breadcrumb trail={[['CountPanda', '/'], [heading, '']]} />
        <h1 className="landing-display text-[2.3rem] leading-[1.1] md:text-5xl">{heading}</h1>
        <p className="mt-5 text-sm text-[#4A5550]">Last updated <time dateTime={UPDATED}>{day(UPDATED)}</time>.</p>
        <div className="article-body mt-8">{children}</div>
      </article>
    </Shell>
  )
}

function Privacy() {
  return (
    <Legal heading="Privacy notice">
      <p>
        CountPanda is run by {OPERATOR} (Gujarat, India), a registered MSME. This notice
        says what we keep about you, why, who else can see it, and how to have it removed. Questions and requests: {mail}.
      </p>

      <h2>What we keep</h2>
      <ul>
        <li><strong>Your sign-in details.</strong> You sign in through authYantra, MarketYantra&apos;s own sign-in service. It keeps your email address, name, username and password (stored only as a one-way hash that nobody can read), your two-step sign-in settings (encrypted), and a record of your sign-ins with the IP address and browser used.</li>
        <li><strong>Your profile in CountPanda.</strong> Your email address, name, picture and phone number if your sign-in shares them, your currency, language and time zone settings, when you last visited, and how you found us (a referral code or the page you signed up from); and your WhatsApp number and when you agreed to WhatsApp notifications, if you add them.</li>
        <li><strong>What you enter.</strong> Entries, accounts, budgets, plans, to-dos and payees; bank and card details, which are the bank name and the last 4 digits only (we never keep a full account or card number); files you attach, up to 10 MB each; vault items; the lines you import from a bank or card statement (the statement file itself is not kept); a credit card&apos;s statement password, if you choose to save it; statement layouts you teach (the label words a statement prints beside its totals, never its amounts); the name, phone and email of people you record lending to; the email addresses of members you invite and of nominees you choose.</li>
        <li><strong>People who owe you.</strong> For an account you choose to send reminders from: the person&apos;s name, email and WhatsApp number, whether they agreed to WhatsApp, and when they asked to stop. Every reminder carries a link the person can use to stop them.</li>
        <li><strong>Notifications sent.</strong> A record of each to-do alert, subscription alert and automatic reminder to someone who owes you: what it was about, when, and the email address or number it went to, never the message itself. Kept for 13 months.</li>
        <li><strong>Your in-app messages.</strong> The alerts shown in your bell, which of them and which messages from CountPanda you have read, and whether you switched off offers. This is kept for you alone: nobody else in your organisation sees it. Your time zone is used so alerts arrive at 9 am where you are; if you have not chosen one, the app saves your browser&apos;s, and you can change it in your Profile.</li>
        <li><strong>Zakat Manager, only if you switch it on.</strong> Your Zakat settings and anniversary, and the Zakat details you add to your assets (how each is used, your share, weight and purity), with a history of your changes. Only you can see them: family members, nominees and the CountPanda administrator&apos;s read-only support view cannot, and they are not in the family backup. Switching off hides them; you can delete them at any time with Delete my Zakat data in your Profile.</li>
      </ul>

      <h2>Why we use it</h2>
      <p>
        Only to run CountPanda for you: to show your books to you and the people you share them with, to send the emails
        you can turn on or off (the morning reminder, to-do alerts the day before a to-do is due, subscription alerts the day before a subscription is charged, nominee emails, and reminders to people who owe you (rent, customers, loans), only for accounts you switch on, which go out in your name
        with replies coming back to you), to show your alerts and our messages in the bell (service notices such as planned
        downtime always show; you can switch off offers at any time), to keep the activity log of changes, and to keep the service secure. There are
        no ads. We do not sell your data, share it for marketing, build profiles of you, or feed it to AI.
      </p>

      <h2>Who else can see it</h2>
      <ul>
        <li><strong>People you share with.</strong> Members of your organisation see what their role and project access allow, and nominees see what you chose, read only. Private amounts are hidden from anyone you have not allowed to see them. Your Zakat Manager records are never shown to anyone else.</li>
        <li><strong>The CountPanda administrator.</strong> To fix a problem, the administrator can open an organisation&apos;s books read-only: they can&apos;t change anything, export the organisation&apos;s data or download an account&apos;s ledger. They can open its reports and attached receipts. Each opening is recorded in the log.</li>
        <li><strong>Statement layouts you offer.</strong> If you offer a statement layout to everyone, the CountPanda administrator sees its name, bank and label words; once shared, every CountPanda user can pick it. A layout never holds amounts from your statements.</li>
        <li><strong>authYantra.</strong> Messages from CountPanda to everyone (service notices and offers) are written in authYantra&apos;s console and sent to CountPanda, which shows them in your bell. authYantra sends general messages but never sees who read them.</li>
        <li><strong>Our mail server.</strong> Emails go out through our own mail server, mail.marketyantra.com.</li>
        <li><strong>WhatsApp (Meta).</strong> If you turn on WhatsApp notifications, or WhatsApp reminders to someone who owes you, Meta delivers them and receives the number each one goes to and the message.</li>
        <li><strong>Rate and price services.</strong> To show exchange rates and fund or coin prices, the server asks public services (open.er-api.com, AMFI and CoinGecko) for codes such as a currency or fund code. Nothing about you is sent.</li>
        <li><strong>Our hosting provider</strong> runs the server your data is stored on.</li>
        <li><strong>Authorities</strong>, when the law requires us to share something.</li>
      </ul>

      <h2>How it is protected</h2>
      <p>
        Sign-in can use a second step. Private amounts, vault values and statement passwords are encrypted with a key kept for your organisation;
        statement passwords are never shown again, are left out of exports and are used only to open a locked statement you import.
        Everything else, such as entries, notes and attached files, is kept on a server behind access controls but is not
        separately encrypted. No system is perfectly secure; please read the disclaimer in the <a href={`${TERMS_PATH}/`}>Terms of service</a>.
      </p>

      <h2>Your browser</h2>
      <p>
        CountPanda sets no cookies. It uses your browser&apos;s own storage to keep you signed in and to remember
        settings such as the theme and your last project.
      </p>
      <p>
        To see which pages are used, we count visits with Umami, open-source software running on CountPanda&apos;s own
        server. For each page you open it records the page&apos;s address (nothing after a ? or #), the site you came
        from, your browser, device type, screen size and language, and your country when it can be worked out. It sets
        no cookies and keeps no IP address, nothing is shared with anyone else, and no ads or advertising companies are
        involved. If your browser asks sites not to track you (Do Not Track), nothing is counted. Zakat pages are not
        counted by the visit counter, and a page you open after one does not name it as where you came from.
      </p>

      <h2>How long we keep it, and deleting it</h2>
      <p>
        We keep your data while your account is open. You can delete your account in Profile; it needs a recent sign-in,
        and it is not possible while you own an organisation that other people use (hand it over or remove them first).
      </p>
      <ul>
        <li>Organisations where you were the only member are erased, with their files.</li>
        <li>In books you shared, your name, email and phone are removed, but entries you made stay, because they are part of other people&apos;s records.</li>
        <li>Your sign-in account is closed, and its details are anonymised after 7 days.</li>
        <li>Your Zakat Manager records are deleted in every organisation. Delete my Zakat data deletes them sooner; it keeps one line saying that you did, with nothing else in it. If you leave an organisation or are removed from it, your Zakat records there are deleted.</li>
        <li>A copy of the database and attached files is made every night on the same server. Nightly copies are kept for 14 days and one copy a month for 6 months, so deleted data can remain in them until they are removed.</li>
        <li>Copies of the database we take before updating the service can still hold deleted data until those copies are removed.</li>
      </ul>
      <p>Owners and admins can export an organisation&apos;s data at any time from the app.</p>

      <h2>Your rights</h2>
      <p>
        Under India&apos;s Digital Personal Data Protection Act, 2023, you can ask us for a summary of the personal data we
        keep about you, ask us to correct or complete it, ask us to erase it, name someone to act for you if you cannot,
        and raise a complaint. Write to {mail}; we will reply within 30 days. If you are not satisfied with our answer, you
        can complain to the Data Protection Board of India.
      </p>

      <h2>Age</h2>
      <p>CountPanda is for people aged 18 or over.</p>

      <h2>Changes</h2>
      <p>When we change this notice we update the date at the top, and we say so on the site for important changes.</p>
    </Legal>
  )
}

function Terms() {
  return (
    <Legal heading="Terms of service">
      <p>
        These terms are an agreement between you and {OPERATOR} (Gujarat, India), a registered MSME that runs CountPanda.
        By creating an account or using CountPanda you agree to them and to the{' '}
        <a href={`${PRIVACY_PATH}/`}>Privacy notice</a>.
      </p>

      <h2>1. The service</h2>
      <p>
        CountPanda is a free tool for keeping your own money records. It is not a bank, does not hold or move money, and
        does not give financial, tax or legal advice. Its figures are only as good as what is entered. Estimates such as
        minimum card payments, plans, projections and exchange rates are approximations.
      </p>

      <h2>2. Your account</h2>
      <p>
        Keep your sign-in safe and turn on two-step sign-in. You are responsible for who you invite and what access you
        give them, and for what happens under your sign-in. We will never ask for your password by email, phone or message.
      </p>

      <h2>3. Your data</h2>
      <p>
        What you enter stays yours. You allow us to store and process it only to run CountPanda for you, as the Privacy
        notice explains. Keep your own exports of anything important.
      </p>

      <h2>4. Fair use</h2>
      <p>
        Do not use CountPanda for anything unlawful, to store other people&apos;s data without the right to, or to attack,
        overload or probe the service.
      </p>

      <section aria-labelledby="disclaimer" className="border-l-4 border-[#FFB627] bg-white px-5 py-4">
        <h2 id="disclaimer" className="!mt-0">5. Disclaimer: CountPanda may have bugs</h2>
        <p>
          CountPanda is provided as is and as available, without any warranty. It may have bugs, errors and interruptions.
          Check important figures against your bank statements and keep your own records. To the fullest extent the law
          allows, {OPERATOR} is not responsible for any financial loss, lost data or other harm caused by:
        </p>
        <ul>
          <li>bugs, errors or wrong calculations in CountPanda;</li>
          <li>a cyberattack, hacking, malware or a data breach;</li>
          <li>impersonation or phishing, such as fake emails, websites, messages or calls pretending to be CountPanda or someone you know;</li>
          <li>someone else using your sign-in, device or email;</li>
          <li>decisions you make based on what CountPanda shows;</li>
          <li>outages, data loss, or anything else outside our reasonable control.</li>
        </ul>
      </section>

      <h2>6. Limit of liability</h2>
      <p>
        CountPanda is free. To the fullest extent the law allows, we are not liable for any indirect, incidental or
        financial loss arising from its use. Nothing in these terms limits liability that the law does not allow to be limited.
      </p>

      <h2>7. Ending</h2>
      <p>
        You can stop using CountPanda and delete your account at any time. We may suspend an account that breaks these
        terms. If we stop running CountPanda, we will give 30 days&apos; notice so you can export your data.
      </p>

      <h2>8. Changes</h2>
      <p>We may update these terms; the date at the top shows the latest version. Using CountPanda after a change means you accept it.</p>

      <h2>9. Law and courts</h2>
      <p>These terms are governed by the laws of India. Disputes go to the courts in Vadodara, Gujarat.</p>

      <h2>10. Contact</h2>
      <p>{mail}</p>
    </Legal>
  )
}

export const LEGAL_PAGES: LegalPage[] = [
  {
    path: PRIVACY_PATH, title: 'Privacy notice | CountPanda', heading: 'Privacy notice', updated: UPDATED, Page: Privacy,
    description: 'What CountPanda keeps about you, why, who can see it, and how to have it removed. No ads, no third-party trackers, no data sold.',
  },
  {
    path: TERMS_PATH, title: 'Terms of service | CountPanda', heading: 'Terms of service', updated: UPDATED, Page: Terms,
    description: 'The agreement for using CountPanda, including the disclaimer that it may have bugs and the limits of our responsibility.',
  },
]

export const legalHead = (p: LegalPage): string => [
  ...basicTags({ title: p.title, description: p.description, url: `${SITE}${p.path}/`, image: 'home', type: 'website' }),
  breadcrumbLd([['CountPanda', `${SITE}/`], [p.heading, `${SITE}${p.path}/`]]),
].join('\n    ')
