import { fireEvent, screen } from '@testing-library/react-native';
import { Animated } from 'react-native';

import { SlidingText } from '../features/safety/components/SlidingText';
import { renderWithProviders } from './renderWithProviders';

// Layout is not computed in tests, so the widths are given as the device would.
async function show(room: number, textWidth: number) {
  const rendered = await renderWithProviders(<SlidingText>Late night (now)</SlidingText>);
  const box = screen.getByTestId('sliding-text');
  await fireEvent(box, 'layout', { nativeEvent: { layout: { width: room } } });
  await fireEvent(box, 'contentSizeChange', textWidth, 20);
  return rendered;
}

describe('text in a small control', () => {
  const start = jest.fn();
  const stop = jest.fn();

  beforeEach(() => {
    jest.spyOn(Animated, 'loop').mockReturnValue({ start, stop, reset: jest.fn() });
  });
  afterEach(() => { jest.restoreAllMocks(); start.mockClear(); stop.mockClear(); });

  it('stays still while it fits', async () => {
    const { queryClient } = await show(100, 100);
    expect(screen.getByText('Late night (now)')).toBeTruthy();
    expect(start).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('slides on one line when it is wider than its room, and stops when removed', async () => {
    const { queryClient, unmount } = await show(60, 110);
    expect(screen.getByText('Late night (now)').props.numberOfLines).toBe(1);
    expect(start).toHaveBeenCalledTimes(1);
    await unmount();
    expect(stop).toHaveBeenCalled();
    queryClient.clear();
  });
});
