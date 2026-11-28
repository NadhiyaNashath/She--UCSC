import { advicePoints, emphasised } from '../features/safety/utils/adviceText';

describe('route advice laid out as points', () => {
  it('takes each line as a point, without stray marks', () => {
    expect(advicePoints('Take Route 2.\n- You add 3 min.\n\n**Route 1** is quicker.'))
      .toEqual(['Take Route 2.', 'You add 3 min.', 'Route 1 is quicker.']);
  });

  it('splits plain text into sentences, keeping figures whole', () => {
    expect(advicePoints('Route 1 runs 1.1 km near reports. It is quickest.'))
      .toEqual(['Route 1 runs 1.1 km near reports.', 'It is quickest.']);
  });

  it('picks out route names and figures, changing no words', () => {
    const point = 'Route 12 adds 3 minutes and 1.1 km more than Route 1.';
    const parts = emphasised(point, ['Route 1', 'Route 12']);
    expect(parts.map((part) => part.text).join('')).toBe(point);
    expect(parts.filter((part) => part.strong).map((part) => part.text))
      .toEqual(['Route 12', '3 minutes', '1.1 km', 'Route 1']);
  });
});
