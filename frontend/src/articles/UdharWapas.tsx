/* Hinglish. The people and figures are made up; the loan is the same as on /india/money-lent-tracker/ and
   /hi/udhar-ka-hisab/ (guides/examples.ts), and articles.test.ts checks the split of what is left. */
import { LENT, lentOwed } from '@/guides/examples'

export const INSTALMENTS = [10000, 10000, 5000]

const inr = (v: number) => `₹${v.toLocaleString('en-IN')}`

export function UdharWapas() {
  const owed = lentOwed()
  return (
    <>
      <p>
        Udhar diya paisa wapas maangne ka sabse achha tareeka hai: pehle khud saaf likh lijiye ki kab, kitna aur kyun
        diya tha, phir tay tareekh se pehle halke se yaad dilaaiye, aur tareekh nikal jaaye toh dheere-dheere saaf shabdon
        tak jaaiye. Rishta tab bigadta hai jab baat achaanak, gusse mein, ya bina hisab ke hoti hai. Yeh article ek example
        ke saath poora tareeka batata hai.
      </p>
      <p>Yeh dost, rishtedaar ya saath kaam karne wale ko diye paise ke baare mein hai, dukaan ke udhar ke baare mein nahi.</p>

      <h2>Pehle likh lijiye: kab, kitna, kyun</h2>
      <p>
        Maangne se pehle apna hisab pakka kijiye. Aksar jhagda isliye hota hai ki dono ko alag raqam yaad hoti hai. Paanch
        cheezein likhiye: kise diya, kitna, kis tareekh ko, kab tak lautane ki baat hui thi, aur beech mein kitna wapas
        aaya. Jo wapas aaya, woh bhi likhna zaroori hai; warna aap galat raqam maang baithenge aur baat wahin bigad jaayegi.
      </p>

      <h2>Saboot rakhiye</h2>
      <p>
        UPI ya bank transfer ka screenshot, aur woh message jismein unhone lautane ki baat kahi thi. Yeh saboot jhagde ke
        liye nahi, yaaddasht ke liye hai: chhe mahine baad dono ko yaad nahi rehta ki ₹40,000 the ya ₹35,000. Saboot
        entry ke saath ho, toh baat seedhi rehti hai.
      </p>

      <h2>Ek example</h2>
      <p>
        Suresh ne January mein apne dost Amit ko {inr(LENT.amount)} diye, April ke ant tak lautane ki baat hui. Amit ne 10
        February ko {inr(LENT.paid[0].amount)} lautaaye aur 12 March ko {inr(LENT.paid[1].amount)}. Ab baaki hai{' '}
        {inr(LENT.amount)} − {inr(LENT.paid[0].amount)} − {inr(LENT.paid[1].amount)} = {inr(owed)}.
      </p>
      <p>
        Suresh ko yeh {inr(owed)} yaad hain kyunki unhone har baar likha. Agar nahi likha hota, toh shayad woh{' '}
        {inr(LENT.amount - LENT.paid[0].amount)} maangte, aur Amit ko lagta ki unki March wali kisht ka hisab hi nahi hua.
      </p>

      <h2>Yaad dilaane ke chaar kadam</h2>
      <ol>
        <li><strong>Tareekh se pehle, halki si baat.</strong> &quot;Agle hafte 30 April hai, bas yaad dila raha tha.&quot; Isme koi shikayat nahi, sirf jaankari.</li>
        <li><strong>Tareekh ke baad, dostana.</strong> &quot;Tareekh nikal gayi, koi baat nahi. Kab tak ho paayega?&quot; Unhe apni taraf se tareekh bolne dijiye.</li>
        <li><strong>Phir saaf shabdon mein.</strong> Raqam aur tareekh dono likhiye: &quot;{inr(owed)} baaki hain, 15 May tak bhej doge?&quot;</li>
        <li><strong>Aakhri baar.</strong> Shaant, par seedha. Is kadam ke baad aap tay kijiye ki aage kya karna hai.</li>
      </ol>
      <p>
        Har kadam ke beech kuch din ka gap rakhiye. Ek hi din mein teen message bhejna dabaav lagta hai, aur jawab aur
        der se aata hai.
      </p>

      <h2>Kishton mein lautana aasaan hota hai</h2>
      <p>
        Agar ek saath {inr(owed)} lautana mushkil hai, toh kishtein suggest kijiye. Suresh ne Amit se kaha ki{' '}
        {INSTALMENTS.map(inr).join(', ')}, teen mahine mein. Kul wahi {inr(owed)}, par har mahine ka bojh chhota. Aksar
        log dete hain jab raqam chhoti aur tareekh saaf ho.
      </p>

      <h2>Jab paisa wapas na aaye</h2>
      <p>
        Kabhi-kabhi paisa nahi lautta. Tab apne aap se poochhiye: is raqam se zyada keemti yeh rishta hai ya nahi? Agar
        aap chhod dete hain, toh hisab mein bhi use &quot;wapas nahi aaya&quot; likh dijiye, taaki aapki kul raqam sahi
        rahe aur baat mann mein na atki rahe. Yeh article kanooni salah nahi hai; badi raqam ho toh kisi jaankar se baat
        kijiye.
      </p>

      <h2>Rishte ki baat</h2>
      <p>
        Zyaadatar log jaan-boojhkar nahi, bhool se ya sharm se der karte hain. Saaf hisab aur samay par halki yaad dono ke
        liye aasaan hai: unhe pata hai kitna dena hai, aapko maangne mein jhijhak nahi.
      </p>
      <p>
        CountPanda mein aap udhar ko tareekh, raqam aur saboot ke saath likhte hain, har kisht jodte hain, aur chahein toh
        app email se charanon mein yaad dilaata hai: tareekh se pehle ek halki yaad, phir dostana, phir saaf shabd, phir
        aakhri. Shabd aap badal sakte hain. Lene wale ko sirf apna ek page dikhta hai jis par unka naam, aapka naam,
        baaki raqam aur tareekh hoti hai; woh yaad dilaana band karne ko bhi keh sakte hain, aur agli baar bhejne se
        pehle aapko bataya jaata hai. WhatsApp se yaad dilaana abhi uplabdh nahi hai. App abhi English mein hai.
      </p>
    </>
  )
}
