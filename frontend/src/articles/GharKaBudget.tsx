/* Hinglish. The example household and all figures are made up. If you change a figure, change the totals too:
   articles.test.ts checks them. The plan is the same as on /hi/ghar-ka-budget/. */
export const INCOME = 85000
export const BUDGET = [
  { what: 'Kiraya ya home loan EMI', plan: 22000, actual: 22000 },
  { what: 'Raashan, sabzi, doodh', plan: 14000, actual: 15200 },
  { what: 'Bijli, gas, mobile, internet', plan: 4500, actual: 4900 },
  { what: 'School fee aur tuition', plan: 6000, actual: 6000 },
  { what: 'Aana-jaana, petrol', plan: 5000, actual: 5600 },
  { what: 'Dawai aur doctor', plan: 2500, actual: 900 },
  { what: 'Kabhi-kabhi: tyohaar, mehmaan, kapde', plan: 6000, actual: 7500 },
  { what: 'Bachat (salary aate hi alag)', plan: 15000, actual: 15000 },
] as const
export const PLAN_TOTAL = BUDGET.reduce((t, r) => t + r.plan, 0)
export const ACTUAL_TOTAL = BUDGET.reduce((t, r) => t + r.actual, 0)
export const CUSHION = INCOME - PLAN_TOTAL
export const CUSHION_LEFT = INCOME - ACTUAL_TOTAL

const inr = (v: number) => `₹${v.toLocaleString('en-IN')}`

export function GharKaBudget() {
  return (
    <>
      <p>
        Ghar ka budget banane ke liye pichhle do mahine ka kharcha dekhiye, use aath se zyada hisson mein mat baantiye,
        salary aate hi bachat alag kijiye, aur har hafte paanch minute plan aur asli kharche ka milaan kijiye. Bas itna
        hi. Neeche {inr(INCOME)} kamaane wale ghar ka poora example hai, plan bhi aur mahine ke ant ka asli hisab bhi.
      </p>
      <p>
        Budget ka matlab kanjoosi nahi hai. Matlab yeh hai ki 5 tareekh ko hi pata ho ki 30 tareekh tak kitna bachega.
      </p>

      <h2>Pehle pichhle do mahine dekhiye</h2>
      <p>
        Budget kabhi khaali kaagaz par mat banaiye. Bank statement aur UPI history kholiye aur pichhle do mahine ke kharche
        dekhiye. Jo dikhe, wahi sach hai; jo lagta hai, woh aksar kam nikalta hai, khaaskar bahar ka khana aur online
        shopping. Agar hisab pehle se likha hua hai, toh yeh kaam das minute ka hai.
      </p>

      <h2>Hisse: aath se zyada nahi</h2>
      <p>
        Kiraya ya EMI, raashan, bill, school, aana-jaana, dawai, kabhi-kabhi wale kharche, aur bachat. Zyada hisse
        banaayenge toh har entry par sochna padega ki kaunsa hissa hai, aur kuch hafton mein likhna chhoot jaayega.
        Chhote kharche &quot;kabhi-kabhi&quot; mein daal dijiye.
      </p>

      <h2>Example: {inr(INCOME)} ka ghar</h2>
      <p>
        Priya aur Karan dono kaam karte hain; dono ki salary milaakar {inr(INCOME)} haath mein aati hai. Mahine ki
        shuruaat mein unka plan, aur mahine ke ant mein asli kharcha:
      </p>
      <div className="table-scroll"><table>
        <caption>Priya aur Karan ka budget, ek mahina</caption>
        <thead><tr><th scope="col">Hissa</th><th scope="col">Plan</th><th scope="col">Asli</th></tr></thead>
        <tbody>{BUDGET.map((r) => <tr key={r.what}><td>{r.what}</td><td>{inr(r.plan)}</td><td>{inr(r.actual)}</td></tr>)}</tbody>
        <tfoot><tr><td>Kul</td><td>{inr(PLAN_TOTAL)}</td><td>{inr(ACTUAL_TOTAL)}</td></tr></tfoot>
      </table></div>
      <p>
        Plan mein {inr(PLAN_TOTAL)} baante gaye aur {inr(CUSHION)} haath mein chhode gaye, beech ke chhote-mote kharchon ke
        liye. Mahine ke ant mein asli kharcha {inr(ACTUAL_TOTAL)} nikla: raashan, bill, petrol aur ek tyohaar plan se upar
        gaye, dawai kam lagi. Fark {inr(ACTUAL_TOTAL - PLAN_TOTAL)} ka tha, jo usi {inr(CUSHION)} se aaya, aur phir bhi{' '}
        {inr(CUSHION_LEFT)} bache. Budget toota nahi, kyunki usme gunjaish pehle se rakhi gayi thi.
      </p>

      <h2>Bachat pehle, kharcha baad mein</h2>
      <p>
        Salary aate hi bachat ki raqam alag account ya RD mein daal dijiye, aur budget bachi hui raqam se banaiye. Jo
        haath mein nahi hai, woh kharch nahi hota. Priya aur Karan ke {inr(15000)} mahine ki pehli tareekh ko hi alag ho
        jaate hain; isliye &quot;asli&quot; column mein bhi bachat poori hai. Kitna bachaana hai, yeh aapki kamaai aur
        zaroorat par hai; yeh article sirf tareeka batata hai, nivesh ki salah nahi deta.
      </p>

      <h2>Har hafte plan aur asli ka milaan</h2>
      <p>
        Ravivaar ko paanch minute: kis hisse mein kitna gaya, kitna bacha. Mahine ke beech mein dikh jaaye ki raashan
        zyada ja raha hai, toh bachi hui do hafton mein sambhalna aasaan hai. Mahine ke ant mein dikhe toh sirf afsos hota
        hai. Agar hafta choot jaaye, toh agle hafte dekh lijiye; budget ek din mein nahi bigadta.
      </p>

      <h2>Jab EMI ya school fee badhe</h2>
      <p>
        Fixed kharche badalte hain: naya saal, nayi fee; kiraya badha; ek nayi EMI. Usi din plan badal dijiye, agle
        mahine ka intezaar mat kijiye. Kisi doosre hisse se raqam kam kijiye ya gunjaish chhoti kijiye, par plan ko asli
        zindagi ke saath rakhiye, warna woh sirf ek purana kaagaz reh jaata hai.
      </p>

      <h2>Parivaar ke saath share kaise karein</h2>
      <p>
        Ghar ka budget dono ka hai, par har kisi ki personal bachat uski apni ho sakti hai. CountPanda mein ghar ka
        project dono dekhte hain, aur private raqam sirf usi ko dikhti hai jiska account hai. Mahine ka plan app
        pichhle mahinon se khud bhar deta hai; aap raqam badal sakte hain, aur app ka asli andaaza bhi saath mein rehta
        hai taaki baad mein tulna ho sake. Kharcha aap khud likhte hain ya bank ki statement file import karte hain;
        app kabhi bank login nahi maangta. App abhi English mein hai.
      </p>
    </>
  )
}
