import { afterEach, describe, expect, it } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { InfoButton } from '@/components/InfoButton'
import { INFO } from '@/lib/info'
import { GUIDES } from '@/components/landing/guides'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let root: Root
let host: HTMLDivElement
function mount(ui: React.ReactNode) {
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  act(() => root.render(ui))
}
const button = (label: string) => [...document.querySelectorAll('button')].find((b) => b.getAttribute('aria-label') === label || b.textContent === label) as HTMLButtonElement
const click = (el: Element) => act(() => { (el as HTMLElement).click() })

describe('InfoButton', () => {
  afterEach(() => { act(() => root.unmount()); host.remove() })

  it('opens a panel with what it is, how to use it and an example', () => {
    mount(<InfoButton id="budgets.screen" />)
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    click(button(`About ${INFO['budgets.screen'].title}`))
    const dialog = document.querySelector('[role="dialog"]')!
    expect(dialog).toBeTruthy()
    const text = dialog.textContent ?? ''
    for (const h of ['What it is', 'How to use it', 'Example']) expect(text).toContain(h)
    expect(text).toContain(INFO['budgets.screen'].example)
    expect(document.getElementById(dialog.getAttribute('aria-labelledby')!)?.textContent).toBe(INFO['budgets.screen'].title)
  })

  it('closes on Escape and gives focus back to the (i) button', () => {
    mount(<InfoButton id="budgets.screen" />)
    const opener = button(`About ${INFO['budgets.screen'].title}`)
    click(opener)
    expect(document.querySelector('[role="dialog"]')!.contains(document.activeElement)).toBe(true)
    act(() => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })) })
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(document.activeElement).toBe(opener)
  })

  it('opens the linked guide inside the app', () => {
    mount(<InfoButton id="budgets.screen" />)
    click(button(`About ${INFO['budgets.screen'].title}`))
    click(button('Read the guide'))
    const guide = GUIDES.find((g) => g.id === INFO['budgets.screen'].guide)!
    expect(document.body.textContent).toContain(guide.title)
    expect(document.body.textContent).toContain(guide.steps[0])
  })

  it('offers no guide when the entry has none', () => {
    expect(INFO['budget.thisMonthOnly'].guide).toBeUndefined()
    mount(<InfoButton id="budget.thisMonthOnly" />)
    click(button(`About ${INFO['budget.thisMonthOnly'].title}`))
    expect(button('Read the guide')).toBeUndefined()
  })
})
