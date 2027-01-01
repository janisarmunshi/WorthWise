/* Hinglish. The example household and all figures are made up. If you change a figure, change the totals too:
   articles.test.ts checks them. */
export const SALARY = 62000
export const FIXED = [
  { what: 'Ghar ka kiraya', amount: 15000 },
  { what: 'Bike aur personal loan ki EMI', amount: 14500 },
  { what: 'School fee (har mahine ka hissa)', amount: 4000 },
  { what: 'Bijli, gas, mobile, internet', amount: 3200 },
] as const
export const FIXED_TOTAL = FIXED.reduce((t, f) => t + f.amount, 0)
export const LEFT_FOR_MONTH = SALARY - FIXED_TOTAL
export const PER_DAY = Math.floor(LEFT_FOR_MONTH / 30)
export const DAILY_BY_20 = 15600
export const ODD_BY_20 = 8500
export const LEFT_ON_20 = LEFT_FOR_MONTH - DAILY_BY_20 - ODD_BY_20
export const ODD_LIMIT = 4000

const inr = (v: number) => `₹${v.toLocaleString('en-IN')}`

export function SalaryKaHisab() {
  return (
    <>
      <p>
        Salary 1 tareekh ko aati hai aur 20 tareekh tak khatam ho jaati hai, toh problem aksar kam salary nahi hoti.
        Problem yeh hoti hai ki pata hi nahi chalta paisa kahan gaya. Iska seedha ilaaj hai: salary aate hi fixed
        kharche alag kar dijiye, jo bacha usse 30 din mein baantiye, aur har kharcha usi din likhiye. Baaki ka article
        ek example ke saath yahi samjhata hai.
      </p>
      <p>
        Yeh tareeka un gharon ke liye hai jahan salary ek ya do logon ki aati hai aur kharcha cash, UPI aur card teeno se
        hota hai.
      </p>

      <h2>Pehle teen din mein kya hota hai</h2>
      <p>
        Salary aate hi ek halka sa aaram aata hai. Kiraya gaya, EMI kati, aur phir bhi account mein achhi-khasi raqam
        dikhti hai. Wahi raqam dimaag mein &quot;poore mahine ka paisa&quot; ban jaati hai, jabki asal mein woh roz ke
        kharche, kabhi-kabhi ke kharche aur agle bill, sabka paisa hai. Pehle hafte mein thodi zyada shopping, ek-do baar
        bahar khana, aur koi online order: kuch bhi galat nahi, par 20 tareekh tak yahi chhote kharche mahine ko kha jaate
        hain.
      </p>

      <h2>Ek mahine ka example</h2>
      <p>
        Neha aur Rohan ke ghar mein haath mein aane wali salary {inr(SALARY)} hai. Pehle fixed kharche, jo har mahine
        lagbhag utne hi hote hain:
      </p>
      <div className="table-scroll"><table>
        <caption>Neha aur Rohan ke fixed kharche</caption>
        <thead><tr><th scope="col">Kharcha</th><th scope="col">Har mahine</th></tr></thead>
        <tbody>{FIXED.map((f) => <tr key={f.what}><td>{f.what}</td><td>{inr(f.amount)}</td></tr>)}</tbody>
        <tfoot>
          <tr><td>Fixed kharche, kul</td><td>{inr(FIXED_TOTAL)}</td></tr>
          <tr><td>Mahine ke liye bacha</td><td>{inr(LEFT_FOR_MONTH)}</td></tr>
        </tfoot>
      </table></div>
      <p>
        Matlab roz ke liye lagbhag {inr(PER_DAY)} hain: raashan, sabzi, doodh, petrol, bahar ka khana, sab isi mein. Jab
        tak yeh number saamne nahi tha, {inr(LEFT_FOR_MONTH)} bahut lagte the. Is ghar mein pichhle mahine 20 tareekh
        tak roz ke kharchon mein {inr(DAILY_BY_20)} gaye aur kabhi-kabhi wale kharchon mein (ek shaadi ka gift, bike ki
        repair, do online order) {inr(ODD_BY_20)}. Aakhri 10 din ke liye bache sirf {inr(LEFT_ON_20)}.
      </p>

      <h2>Teen bucket: fixed, roz ka, kabhi-kabhi</h2>
      <ul>
        <li><strong>Fixed:</strong> kiraya, EMI, school fee, bill. Salary aate hi inka paisa alag samjhiye; yeh aapka hai hi nahi.</li>
        <li><strong>Roz ka:</strong> raashan, sabzi, doodh, petrol, auto. Yahi woh {inr(PER_DAY)} roz wala hissa hai.</li>
        <li><strong>Kabhi-kabhi:</strong> gift, repair, doctor, tyohaar, online shopping. Yeh har mahine alag dikhta hai, isliye isko ek limit chahiye.</li>
      </ul>
      <p>
        Neha aur Rohan ne kabhi-kabhi wale kharchon ki limit {inr(ODD_LIMIT)} rakhi. Limit ka matlab mana karna nahi hai;
        matlab yeh ki jab {inr(ODD_LIMIT)} ho jaayein, toh agla kharcha roz ke paison se aayega, aur yeh pehle se pata
        rahega.
      </p>

      <h2>Hisab rakhne ka sabse aasaan tareeka</h2>
      <ol>
        <li><strong>Usi din likhiye.</strong> Raat ko sone se pehle do minute. Agle din yaad nahi rehta ki ₹400 kahan gaye.</li>
        <li><strong>UPI bhi likhiye.</strong> UPI se diye chhote paise sabse jaldi bhoolte hain, aur wahi sabse zyada jud jaate hain.</li>
        <li><strong>Cash ko ek account maaniye.</strong> ATM se jo nikala, woh cash account mein aaya; jo kharch hua, woh wahan se gaya.</li>
        <li><strong>Hafte mein ek baar dekhiye.</strong> Ravivaar ko paanch minute: roz wale hisse mein kitna gaya, kabhi-kabhi wale mein kitna.</li>
      </ol>

      <h2>Jab do log kamaate hain</h2>
      <p>
        Agar dono kamaate hain, toh tay kijiye ki ghar ke kharchon mein kaun kitna dega, aur baaki paisa har kisi ka
        apna. Ghar ka hisab dono dekhein, par har vyakti ki personal bachat sirf usi ko dikhe: isse jhagda kam hota hai
        aur hisab zyada imaandaar rehta hai. CountPanda mein ghar ka project dono ke saath share hota hai, aur private
        raqam private rehti hai.
      </p>

      <h2>Agle mahine kya badlega</h2>
      <p>
        Pehle mahine mein koi jaadu nahi hota. Fark doosre mahine se dikhta hai, kyunki ab aapke paas pichhle mahine ki
        asli list hai, andaaza nahi. Neha aur Rohan ko pata chala ki bahar ka khana &quot;kabhi-kabhi&quot; nahi, har
        hafte ho raha tha. Unhone use band nahi kiya; bas ek number tay kiya. 20 tareekh wali tension wahin se kam
        hone lagi.
      </p>
      <p>
        CountPanda yahi kaam aasaan karta hai: fixed kharche har mahine apne aap likhe jaate hain, baaki ek entry kuch
        second ki hai, aur mahine ke ant mein report batati hai ki paisa kis kaam mein aur kiske haath se gaya. Woh kabhi
        bank login ya UPI nahi maangta; entry aap khud karte hain ya bank ki statement file import karte hain. App abhi
        English mein hai.
      </p>
    </>
  )
}
