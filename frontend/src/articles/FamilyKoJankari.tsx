/* Hinglish. The family and all figures are made up. If you change a figure, change the totals too:
   articles.test.ts checks them. Insurance cover is listed but not added: it is not money the family owns today. */
export const VIKRAM = [
  { what: 'Savings account, Nagpur', kind: 'own', amount: 320000 },
  { what: 'FD, do bank mein', kind: 'own', amount: 500000 },
  { what: 'Sona (andaaza)', kind: 'own', amount: 240000 },
  { what: 'Plot, gaon ke paas', kind: 'own', amount: 1800000 },
  { what: 'Car loan', kind: 'owe', amount: 210000 },
  { what: 'Term insurance (cover)', kind: 'cover', amount: 10000000 },
] as const
export const OWNS = VIKRAM.filter((r) => r.kind === 'own').reduce((t, r) => t + r.amount, 0)
export const OWES = VIKRAM.filter((r) => r.kind === 'owe').reduce((t, r) => t + r.amount, 0)

const inr = (v: number) => `₹${v.toLocaleString('en-IN')}`
const label = { own: 'Hai', owe: 'Dena hai', cover: 'Cover, jodein nahi' } as const

export function FamilyKoJankari() {
  return (
    <>
      <p>
        Parivaar ko paise ki jaankari dene ke liye ek list banaiye jismein har account, FD, insurance, loan, udhar aur
        property ho: kahan hai, kiske naam par hai, aur zaroorat padne par kisse baat karni hai. List mein password nahi,
        sirf yeh likhiye ki cheez kahan hai. Phir tay kijiye ki kise kitna batana hai, aur saal mein ek baar list update
        kijiye. Neeche ek checklist aur ek example hai.
      </p>

      <h2>Kyun zaroori hai</h2>
      <p>
        Ek kahani, jo kaalpanik hai par bahut gharon mein hoti hai: Vikram ke jaane ke baad unki patni Sunita ko teen bank
        ki passbook mili, ek FD ka purana receipt, aur ek insurance policy jiska premium pichhle saal se nahi bhara gaya
        tha. Kaunsa account chalu hai, FD kis bank mein renew hui, car loan kitna baaki hai: yeh sab samajhne mein unhe
        chhe mahine lage. Paisa kahin gaya nahi tha. Bas kisi ko pata nahi tha ki kahan hai.
      </p>

      <h2>Checklist: kya likhna hai</h2>
      <ul>
        <li><strong>Bank account:</strong> bank, branch, account ka prakaar, kiske naam par, aur kaun nominee hai.</li>
        <li><strong>FD aur RD:</strong> bank, raqam, maturity ki tareekh, aur maturity par kya hona hai.</li>
        <li><strong>Insurance:</strong> company, policy number, cover, premium kab bharna hai, aur nominee.</li>
        <li><strong>Loan:</strong> kiska loan, kitna baaki, EMI kis account se kat-ti hai.</li>
        <li><strong>Udhar:</strong> kise diya, kitna, kab tak wapas aana hai; aur aapne kisse liya hai.</li>
        <li><strong>Property aur sona:</strong> kahan hai, kaagaz kahan rakhe hain, kiske naam par.</li>
        <li><strong>Documents:</strong> will, property ke kaagaz, policy documents kahan rakhe hain.</li>
        <li><strong>Kisse baat karein:</strong> CA, bank ka contact, insurance agent, ya koi bharosemand rishtedaar.</li>
      </ul>
      <p>
        Password, PIN aur OTP list mein kabhi mat likhiye. Likhiye sirf yeh ki account kahan hai aur kaagaz kahan hain.
      </p>

      <h2>Ek example: Vikram ki list</h2>
      <div className="table-scroll"><table>
        <caption>Vikram ki list, ek nazar mein</caption>
        <thead><tr><th scope="col">Kya</th><th scope="col" className="text-cell">Prakaar</th><th scope="col">Raqam</th></tr></thead>
        <tbody>{VIKRAM.map((r) => <tr key={r.what}><td>{r.what}</td><td className="text-cell">{label[r.kind]}</td><td>{inr(r.amount)}</td></tr>)}</tbody>
        <tfoot>
          <tr><td>Kul jo hai</td><td className="text-cell"></td><td>{inr(OWNS)}</td></tr>
          <tr><td>Kul jo dena hai</td><td className="text-cell"></td><td>{inr(OWES)}</td></tr>
        </tfoot>
      </table></div>
      <p>
        Term insurance ka cover list mein hai, par kul raqam mein joda nahi gaya: woh aaj parivaar ke paas maujood paisa
        nahi hai, par parivaar ko pata hona chahiye ki woh hai, aur premium kab bharna hai. Vikram ke paas kul{' '}
        {inr(OWNS)} hain aur {inr(OWES)} dena hai. Yahi do number Sunita ko sabse pehle chahiye the.
      </p>

      <h2>Kise batayein, aur kitna</h2>
      <p>
        Har kisi ko sab kuch jaanna zaroori nahi. Jeevansaathi ko poori list; bade bachche ko yeh ki list kahan hai aur kisse
        baat karni hai; kisi bharosemand dost ya rishtedaar ko sirf yeh ki zaroorat padne par kahan dekhna hai. Kaun kya
        dekhe, yeh aap tay kijiye, aur yeh baat ek baar aaraam se kar lijiye, kisi mushkil ghadi ka intezaar kiye bina.
      </p>

      <h2>CountPanda mein nominee access kaise kaam karta hai</h2>
      <p>
        CountPanda mein aap ek nominee chun sakte hain. Jab tak nominee access na maange aur aapki chuni hui intezaar ki
        avadhi (1, 7, 14 ya 30 din) poori na ho, use kuch nahi dikhta. Maangne par aapko email aata hai aur aap mana kar
        sakte hain. Avadhi ke baad nominee sab kuch dekh sakta hai, par badal kuch nahi sakta, aur vault ka har document
        kholne ka record banta hai.
      </p>
      <p>
        Dhyaan rahe: yeh will nahi hai, aur bank ya insurance ka nomination bhi nahi. Nominee ko sirf yeh dikhta hai ki
        kya kahan hai. Paisa kise milega, yeh will aur bank ya insurance ka nomination tay karte hain; woh alag se zaroori
        hain. Yeh article kanooni salah nahi hai.
      </p>

      <h2>Saal mein ek baar update</h2>
      <p>
        Ek tareekh tay kijiye, jaise aapka janmdin ya naye saal ka pehla hafta. Us din list kholiye: koi naya account,
        koi FD jo mature hui, koi loan jo khatam hua, koi nayi policy. Das minute ka kaam hai, aur parivaar ke liye sabse
        bada tohfa.
      </p>
      <p>
        CountPanda mein yeh list alag se banaani nahi padti: aapke account, FD, loan, udhar aur property pehle se wahin
        hote hain, documents ke saath, aur nominee ko wahi dikhta hai. App abhi English mein hai.
      </p>
    </>
  )
}
