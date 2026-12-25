import { describe, expect, it, vi } from 'vitest'
import { captureInstallPrompt, hasInstallPrompt, iosHintDismissed, isIosSafari, rememberIosHintDismissed } from '@/lib/install'

const IPHONE_SAFARI = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1'
const IPHONE_CHROME = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0 Mobile/15E148 Safari/604.1'
const MAC_SAFARI = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15'
const ANDROID_CHROME = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36'

const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) } }

describe('install prompt', () => {
  it('knows iPhone Safari, where only the Share menu can install', () => {
    expect(isIosSafari(IPHONE_SAFARI)).toBe(true)
    expect(isIosSafari(IPHONE_CHROME)).toBe(false)
    expect(isIosSafari(MAC_SAFARI)).toBe(false)
    expect(isIosSafari(ANDROID_CHROME)).toBe(false)
  })
  it('knows an iPad, whose Safari says it is a Mac but has a touch screen', () => {
    expect(isIosSafari(MAC_SAFARI, 5)).toBe(true)
    expect(isIosSafari(MAC_SAFARI, 0)).toBe(false)
  })
  it('remembers that the iPhone hint was closed', () => {
    const s = mem()
    expect(iosHintDismissed(s)).toBe(false)
    rememberIosHintDismissed(s)
    expect(s.getItem('ww-ios-hint-dismissed')).toBe('1')
    expect(iosHintDismissed(s)).toBe(true)
    expect(iosHintDismissed({ getItem: () => { throw new Error('blocked') } })).toBe(false)
  })
  it('holds the browser install prompt instead of letting it show at once', () => {
    const win = new EventTarget() as unknown as Window
    captureInstallPrompt(win)
    const e = new Event('beforeinstallprompt', { cancelable: true })
    const spy = vi.spyOn(e, 'preventDefault')
    win.dispatchEvent(e)
    expect(spy).toHaveBeenCalled()
    expect(hasInstallPrompt()).toBe(true)
  })
})
