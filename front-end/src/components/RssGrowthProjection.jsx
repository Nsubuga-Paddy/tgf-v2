import { useEffect, useMemo, useState } from 'react'
import { TrendingUp } from 'lucide-react'
import { formatUGX } from '../utils/format'
import {
  RSS_PROJECTION_YEARS,
  buildProjectionHorizons,
} from '../utils/rssProjection'

export default function RssGrowthProjection({
  startingBalance = 0,
  annualRate = 12.47,
  suggestedMonthly = 100_000,
  minimumContribution = 100_000,
  disclaimer = '',
}) {
  const [monthly, setMonthly] = useState(String(Math.round(suggestedMonthly || minimumContribution)))

  useEffect(() => {
    setMonthly(String(Math.round(suggestedMonthly || minimumContribution)))
  }, [suggestedMonthly, minimumContribution])

  const monthlyValue = Math.max(0, Number(String(monthly).replace(/,/g, '')) || 0)

  const horizons = useMemo(
    () =>
      buildProjectionHorizons({
        startingBalance,
        monthlyContribution: monthlyValue,
        annualRate,
        yearsList: RSS_PROJECTION_YEARS,
      }),
    [startingBalance, monthlyValue, annualRate],
  )

  return (
    <div className="rss-projection">
      <div className="rss-projection-head">
        <div>
          <h4>
            <TrendingUp size={18} />
            Growth projection
          </h4>
          <p>
            If you keep contributing each month at {Number(annualRate).toFixed(2)}% p.a. daily
            compounding.
          </p>
        </div>
        <label className="rss-projection-input">
          <span>Monthly contribution</span>
          <div className="rss-projection-input-row">
            <span className="rss-projection-prefix">UGX</span>
            <input
              type="text"
              inputMode="numeric"
              value={monthly}
              onChange={(e) => setMonthly(e.target.value.replace(/[^\d]/g, ''))}
              aria-label="Monthly contribution for projection"
            />
          </div>
        </label>
      </div>

      <div className="rss-projection-grid">
        {horizons.map((row) => (
          <article key={row.years} className="rss-projection-card">
            <span className="rss-projection-years">
              In {row.years} year{row.years === 1 ? '' : 's'}
            </span>
            <strong>{formatUGX(row.balance)}</strong>
            <ul>
              <li>
                <span>You add</span>
                <b>{formatUGX(row.totalContributed)}</b>
              </li>
              <li>
                <span>Interest</span>
                <b>{formatUGX(row.interestEarned)}</b>
              </li>
            </ul>
          </article>
        ))}
      </div>

      <p className="rss-projection-note">
        {disclaimer ||
          'Illustrative only. Assumes the current rate stays the same and you contribute every month.'}
      </p>
    </div>
  )
}
