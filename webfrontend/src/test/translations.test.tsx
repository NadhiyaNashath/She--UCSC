import { act, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { createDateFormats } from '../features/authority/dateFormats'
import i18n from '../i18n'
import { OFFICER_ID, fakeAuth, fakeSession, resetFakeAuth } from './fakeSupabase'
import { renderApp } from './renderApp'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))
vi.mock('../features/authority/components/HotspotMapCanvas', () => ({
  default: ({ label }: { label: string }) => <div role="region" aria-label={label} />,
}))

type Tree = { [key: string]: string | Tree }
const files = import.meta.glob<Tree>('../i18n/locales/*/*.json', { eager: true, import: 'default' })

const flatten = (tree: object, prefix = ''): [string, string][] => Object.entries(tree).flatMap(([key, value]) =>
  (typeof value === 'string' ? [[prefix + key, value] as [string, string]] : flatten(value as object, `${prefix}${key}.`)))
const placeholders = (text: string) => [...text.matchAll(/\{\{\s*\w+\s*\}\}/g)].map(([match]) => match).sort()

describe('translation files', () => {
  const english = Object.keys(files).filter((path) => path.includes('/en/'))

  it.each(english.flatMap((path) => ['si', 'ta'].map((language) => [language, path.split('/').pop()!, path] as const)))(
    '%s has every string in %s, with the same placeholders',
    (language, _file, path) => {
      const other = files[path.replace('/en/', `/${language}/`)]
      expect(other, 'translation file').toBeDefined()
      const source = new Map(flatten(files[path]))
      const target = new Map(flatten(other))
      expect([...target.keys()].sort()).toEqual([...source.keys()].sort())
      for (const [key, text] of source) {
        expect(target.get(key)?.trim(), key).toBeTruthy()
        expect(placeholders(target.get(key)!), key).toEqual(placeholders(text))
      }
    },
  )
})

const me = { id: OFFICER_ID, email: 'officer@example.invalid', role: 'officer', country: 'LK' }
const districts = {
  colombo: ['කොළඹ', 'கொழும்பு'], kandy: ['මහනුවර', 'கண்டி'], galle: ['ගාල්ල', 'காலி'], jaffna: ['යාපනය', 'யாழ்ப்பாணம்'],
  gampaha: ['ගම්පහ', 'கம்பஹா'], kurunegala: ['කුරුණෑගල', 'குருநாகல்'], batticaloa: ['මඩකලපුව', 'மட்டக்களப்பு'],
}
const country = {
  code: 'lk', name: 'Sri Lanka',
  map_region: { bounding_box: { south: 5.8, west: 79.5, north: 9.9, east: 82 }, default_centre: { lat: 7.87, lng: 80.77 }, default_zoom: 7 },
  districts: Object.fromEntries(Object.entries(districts).map(([id, [si, ta]]) => [id, { names: { si, ta } }])),
}

// Brand and technical names, record IDs and the officer's own details are not translated.
const untranslated = [
  /SafeStep|Safe|Step/g, /SAMPLE-(ACT-)?\d+/g, /sample-cell-[a-z]+-\d+/g, /\bAI\b|\bSOS\b/g, /[\w.]+@[\w.]+/g,
  /Sample Reporter|English|GMT/g,
]

// Every word on screen, and every label a screen reader would announce, that is still in Latin letters.
function englishLeft(): string[] {
  const labels = [...document.body.querySelectorAll('[aria-label], [title]')]
    .map((element) => `${element.getAttribute('aria-label') ?? ''} ${element.getAttribute('title') ?? ''}`)
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  const texts: string[] = [...labels]
  while (walker.nextNode()) texts.push(walker.currentNode.textContent ?? '')
  return texts.flatMap((text) => untranslated.reduce((rest, pattern) => rest.replace(pattern, ''), text).match(/[A-Za-z]{2,}/g) ?? [])
}

describe.each(['si', 'ta'])('console in %s', (language) => {
  beforeEach(async () => {
    resetFakeAuth()
    fakeAuth.session = fakeSession('officer')
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(url.endsWith('/auth/me') ? me : country), { status: 200 })))
    await i18n.changeLanguage(language)
  })
  afterEach(async () => { vi.unstubAllGlobals(); await i18n.changeLanguage('en') })

  const loaded = async (selector: string) => {
    await vi.waitFor(() => { expect(document.querySelector(selector)).not.toBeNull() })
    await vi.waitFor(() => { expect(document.querySelector('[role="status"] .animate-spin')).toBeNull() })
  }

  it.each([
    ['queue', '/console/cases', 'li a'],
    ['case with shared identity', '/console/cases/SAMPLE-1047', 'article textarea'],
    ['decided case', '/console/cases/SAMPLE-1024', 'article li'],
    ['map', '/console/map', 'section li button'],
    ['province', '/console/map?region=western', 'section li button'],
    ['pin', '/console/map?region=western&pin=sample-cell-colombo-02', 'section li button'],
    ['area', '/console/map?region=western&area=western/hotspot-1', 'section h4'],
    ['case on the map', '/console/map?region=western&pin=sample-cell-colombo-02&case=SAMPLE-1031', 'article textarea'],
    ['case whose analysis failed', '/console/cases/SAMPLE-1055', 'article textarea'],
    ['case outside the area', '/console/cases/SAMPLE-1060', 'article dl'],
    ['action log', '/console/actions', 'tbody tr'],
  ])('shows no English on the %s page', async (_name, path, ready) => {
    renderApp(path)
    await loaded(ready)
    await vi.waitFor(() => { expect(englishLeft()).toEqual([]) })
  })
})

describe('dates', () => {
  const moment = new Date('2026-11-24T14:12:00Z')

  it('are written in numbers when the browser has no data for the language', () => {
    const spy = vi.spyOn(Intl.DateTimeFormat, 'supportedLocalesOf').mockReturnValue([])
    const formats = createDateFormats('si')
    expect(formats.dateTime(moment)).toMatch(/^2026-11-2[45] \d{2}:\d{2} GMT([+-]\d{1,2}(:\d{2})?)?$/)
    expect(formats.calendarDate(moment)).toBe('2026-11-24')
    spy.mockRestore()
  })

  it('have no English clock or zone code in Tamil', () => {
    expect(createDateFormats('ta').dateTime(moment)).not.toMatch(/AM|PM|IST/)
  })
})

describe('changing language', () => {
  beforeEach(() => { resetFakeAuth() })
  afterEach(async () => { await i18n.changeLanguage('en') })

  it('updates a login error that is already on screen', async () => {
    renderApp('/login')
    fireEvent.click(await screen.findByRole('button', { name: 'Log in' }))
    expect(screen.getByText('Please enter your password.')).toBeInTheDocument()
    await act(async () => { await i18n.changeLanguage('ta') })
    expect(screen.queryByText('Please enter your password.')).not.toBeInTheDocument()
    expect(within(document.body).getByText('தயவுசெய்து உங்கள் கடவுச்சொல்லை உள்ளிடவும்.')).toBeInTheDocument()
  })
})
