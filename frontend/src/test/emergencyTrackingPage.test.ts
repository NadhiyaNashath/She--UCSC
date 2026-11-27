// Exercise the backend-served recipient JavaScript without native modules or real map requests.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { setImmediate } from 'node:timers';
import { runInNewContext } from 'node:vm';

const TOKEN = 'A'.repeat(43);
const html = readFileSync(resolve(__dirname, '../../../project/app/modules/sos/tracking.html'), 'utf8');
const script = html.match(/<script nonce="__NONCE__">([\s\S]+?)<\/script>/)![1];
const now = Date.now();
const view = { share_id: TOKEN, position: { latitude: 6.9, longitude: 79.8 }, accuracy_m: 12,
  updated_at: new Date(now).toISOString(), expires_at: new Date(now + 1_800_000).toISOString() };

class Element {
  textContent = '';
  hidden = true;
  src = '';
  href = '';
  removeAttribute(name: string) {
    if (name === 'src') this.src = '';
    if (name === 'href') this.href = '';
  }
}
function response(body: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
}
const flush = () => new Promise<void>((done) => { setImmediate(done); });

function page(fetch: jest.Mock) {
  const elements: Record<string, Element> = {};
  const timers: { callback: () => unknown; delay: number }[] = [];
  const events: Record<string, () => void> = {};
  const get = (id: string) => elements[id] ??= new Element();
  runInNewContext(script, {
    window: { location: { pathname: `/prefix/track/emergency/${TOKEN}`,
      href: `https://api.example.invalid/prefix/track/emergency/${TOKEN}` },
    addEventListener: (name: string, callback: () => void) => { events[name] = callback; } },
    document: { getElementById: get }, fetch, AbortController, URL, URLSearchParams, Date,
    setTimeout: (callback: () => unknown, delay: number) => { timers.push({ callback, delay }); return timers.length; },
    clearTimeout: jest.fn(),
  });
  return { get, events, poll: () => timers.filter((timer) => timer.delay === 5000).at(-1)!.callback() };
}

afterEach(() => { jest.restoreAllMocks(); });

it('loads a public same-origin fix, preserves deployment prefixes and shows accuracy and map', async () => {
  const fetch = jest.fn().mockResolvedValue(response(view));
  const tracker = page(fetch);
  await flush();
  expect(String(fetch.mock.calls[0][0])).toBe(`https://api.example.invalid/prefix/emergency-location-shares/${TOKEN}`);
  expect(fetch.mock.calls[0][1]).toMatchObject({ cache: 'no-store', credentials: 'omit', redirect: 'error' });
  expect(tracker.get('details').hidden).toBe(false);
  expect(tracker.get('position').textContent).toBe('6.900000, 79.800000');
  expect(tracker.get('accuracy').textContent).toContain('12 metres');
  expect(tracker.get('status').textContent).toContain('recently');
  expect(tracker.get('map').src).toContain('https://www.openstreetmap.org/export/embed.html');
  expect(tracker.get('map').src).not.toContain(TOKEN);
});

it('marks an old fix as paused and preserves its last-update timestamp', async () => {
  const tracker = page(jest.fn().mockResolvedValue(response({ ...view,
    updated_at: new Date(now - 31_000).toISOString() })));
  await flush();
  expect(tracker.get('status').textContent).toContain('Updates paused');
  expect(tracker.get('updated').textContent).toBeTruthy();
});

it('removes the old position and map after revocation', async () => {
  const fetch = jest.fn().mockResolvedValueOnce(response(view)).mockResolvedValueOnce(response({}, 404));
  const tracker = page(fetch);
  await flush();
  await tracker.poll();
  expect(tracker.get('details').hidden).toBe(true);
  expect(tracker.get('position').textContent).toBe('');
  expect(tracker.get('map').src).toBe('');
  expect(tracker.get('status').textContent).toContain('ended');
});

it('retains a clearly labelled last fix during a connection failure', async () => {
  const fetch = jest.fn().mockResolvedValueOnce(response(view)).mockRejectedValueOnce(new Error('offline'));
  const tracker = page(fetch);
  await flush();
  await tracker.poll();
  expect(tracker.get('details').hidden).toBe(false);
  expect(tracker.get('status').textContent).toContain('Connection interrupted');
});

it('clears the fix at expiry without another request', async () => {
  const fetch = jest.fn().mockResolvedValue(response(view));
  const tracker = page(fetch);
  await flush();
  jest.spyOn(Date, 'now').mockReturnValue(Date.parse(view.expires_at) + 1);
  await tracker.poll();
  expect(tracker.get('details').hidden).toBe(true);
  expect(fetch).toHaveBeenCalledTimes(1);
});

it('stops polling when the recipient closes the page', async () => {
  const fetch = jest.fn().mockResolvedValue(response(view));
  const tracker = page(fetch);
  await flush();
  tracker.events.pagehide();
  await tracker.poll();
  expect(fetch).toHaveBeenCalledTimes(1);
});
