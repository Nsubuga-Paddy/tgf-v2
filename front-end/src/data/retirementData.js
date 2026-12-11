/** Shared Retirement Savings Scheme constants and empty portfolio shape. */

export const RSS_MIN_MONTHLY = 100_000
export const RSS_RATE_DISPLAY = '12.47% p.a.'

export const EMPTY_RSS_PORTFOLIO = {
  cashBalance: 0,
  totalContributed: 0,
  totalInterestEarned: 0,
  interestToday: 0,
  interestThisMonth: 0,
  monthlyPledge: 0,
  started: false,
  lastInterestDate: null,
  lastInterestLabel: null,
}

export const RSS_SCHEME_INFO = {
  name: 'MCS Retirement Savings Scheme',
  tagline: 'Your liquidity bank for retirement',
  summary:
    'A disciplined cash pot invested in Treasury Bills. Build liquid savings alongside land and projects so retirement and emergencies do not force you to sell fixed assets.',
  howItWorks: [
    'Contribute at least UGX 100,000 (you may pledge a higher monthly amount).',
    'Funds earn 12.47% p.a., compounded daily (rate ÷ 365).',
    'A contribution starts earning from the next calendar day; interest already in the pot compounds with every top-up.',
    'Your portfolio shows cash balance, total contribution, today’s daily interest, and total interest earned. Open a month to see each day’s credit.',
    'A balance chart tracks month-end growth, and a projection shows where monthly contributions could take the pot in 1, 5, and 10 years.',
    'Interest is credited automatically when you open the scheme (and by the daily job), then locked into your cash balance.',
    'The pot stays liquid for retirement needs and genuine emergencies under MCS rules.',
  ],
  highlights: [
    { label: 'Minimum contribution', amount: 'UGX 100,000' },
    { label: 'Indicative rate', amount: '12.47% p.a. daily' },
    { label: 'Investment', amount: 'Treasury Bills' },
    { label: 'Purpose', amount: 'Liquid retirement cash' },
  ],
}
