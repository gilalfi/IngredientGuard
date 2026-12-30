import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import Home from '../../src/routes/+page.svelte';
import { PRESET_CHIPS } from '../../src/lib/components/PresetChips.svelte';
import { SAMPLE_REPORT } from '../fixtures/report';
import { locale } from '../../src/lib/i18n';

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
  locale.set('en');
});

function recordingFetch(response: Response): { fn: typeof fetch; last: () => RequestInit | undefined } {
  let last: RequestInit | undefined;
  const fn = vi.fn(((_url: RequestInfo | URL, init?: RequestInit) => {
    last = init;
    return Promise.resolve(response.clone());
  }) as unknown as typeof fetch);
  globalThis.fetch = fn;
  return { fn, last: () => last };
}

describe('Home page flow', () => {
  it('submit sends locale="auto" even when UI is in English', async () => {
    const response = new Response(JSON.stringify(SAMPLE_REPORT), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
    const { last } = recordingFetch(response);
    render(Home);
    await fireEvent.input(screen.getByTestId('analyze-input'), {
      target: { value: 'sugar, salt' },
    });
    await fireEvent.submit(screen.getByTestId('analyze-form'));
    await waitFor(() => expect(last()).toBeDefined());
    const body = JSON.parse(String(last()!.body));
    expect(body.locale).toBe('auto');
  });

  it('preset chip click populates the textarea with the chip\'s text', async () => {
    recordingFetch(new Response(JSON.stringify(SAMPLE_REPORT), { status: 200 }));
    render(Home);
    const chips = screen.getAllByTestId('preset-chip');
    expect(chips).toHaveLength(5);
    await fireEvent.click(chips[2]); // diet-cola preset
    const textarea = screen.getByTestId('analyze-input') as HTMLTextAreaElement;
    expect(textarea.value).toBe(PRESET_CHIPS[2].text);
  });

  it('profile controls flow through to the analyze request body', async () => {
    const { last } = recordingFetch(
      new Response(JSON.stringify(SAMPLE_REPORT), { status: 200 }),
    );
    render(Home);
    // Flip strictness to strict + disable sugar flagging + enable dairy-free.
    await fireEvent.change(screen.getByTestId('profile-strictness'), {
      target: { value: 'strict' },
    });
    await fireEvent.click(screen.getByTestId('profile-flag-added-sugars'));
    await fireEvent.click(screen.getByTestId('profile-dairy-free'));

    await fireEvent.input(screen.getByTestId('analyze-input'), { target: { value: 'sugar' } });
    await fireEvent.submit(screen.getByTestId('analyze-form'));
    await waitFor(() => expect(last()).toBeDefined());
    const body = JSON.parse(String(last()!.body));
    expect(body.profile).toEqual({
      strictness: 'strict',
      flagAddedSugars: false,
      dairyFreeFocus: true,
    });
  });
});
