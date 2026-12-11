import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  ChevronDown,
  ChevronRight,
  CircleDollarSign,
  Info,
  Plus,
  Receipt,
  Vault,
} from 'lucide-react'
import AppShell from '../components/layout/AppShell'
import MainAccountProjectsModal from '../components/MainAccountProjectsModal'
import RetirementLearnMoreModal from '../components/RetirementLearnMoreModal'
import RssBalanceChart from '../components/RssBalanceChart'
import RssGrowthProjection from '../components/RssGrowthProjection'
import { useAuth } from '../context/AuthContext'
import { useMember } from '../context/MemberContext'
import {
  EMPTY_RSS_PORTFOLIO,
  RSS_MIN_MONTHLY,
  RSS_RATE_DISPLAY,
} from '../data/retirementData'
import { formatUGX } from '../utils/format'

function MonthStatus({ status }) {
  if (status === 'paid') return <span className="rss-pill paid">Paid</span>
  if (status === 'partial') return <span className="rss-pill partial">Partial</span>
  if (status === 'missed') return <span className="rss-pill missed">Missed</span>
  if (status === 'due') return <span className="rss-pill due">Due</span>
  return <span className="rss-pill muted">—</span>
}

export default function RetirementSavings() {
  const { authFetch } = useAuth()
  const { member, mainAccount, addToast } = useMember()
  const [infoOpen, setInfoOpen] = useState(false)
  const [contributeOpen, setContributeOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [accountNumber, setAccountNumber] = useState(member.accountNumber || '—')
  const [portfolio, setPortfolio] = useState(EMPTY_RSS_PORTFOLIO)
  const [months, setMonths] = useState([])
  const [balanceChart, setBalanceChart] = useState([])
  const [projection, setProjection] = useState(null)
  const [activity, setActivity] = useState([])
  const [rateDisplay, setRateDisplay] = useState(RSS_RATE_DISPLAY)
  const [annualRate, setAnnualRate] = useState(12.47)
  const [minContribution, setMinContribution] = useState(RSS_MIN_MONTHLY)
  const [expandedMonthId, setExpandedMonthId] = useState(null)
  const loadRequestRef = useRef(null)

  const applyPayload = useCallback(
    (payload) => {
      setAccountNumber(payload.account?.accountNumber || '—')
      setPortfolio({
        ...EMPTY_RSS_PORTFOLIO,
        cashBalance: Number(payload.portfolio?.cashBalance || 0),
        totalContributed: Number(payload.portfolio?.totalContributed || 0),
        totalInterestEarned: Number(payload.portfolio?.totalInterestEarned || 0),
        interestToday: Number(payload.portfolio?.interestToday || 0),
        interestThisMonth: Number(payload.portfolio?.interestThisMonth || 0),
        monthlyPledge: Number(payload.portfolio?.monthlyPledge || 0),
        started: Boolean(payload.portfolio?.started),
        lastInterestDate: payload.portfolio?.lastInterestDate || null,
        lastInterestLabel: payload.portfolio?.lastInterestLabel || null,
      })
      setMonths(payload.months || [])
      setBalanceChart(payload.balanceChart || [])
      setProjection(payload.projection || null)
      setActivity(payload.activity || [])
      if (payload.meta?.rateDisplay) setRateDisplay(payload.meta.rateDisplay)
      if (payload.meta?.annualRate != null) setAnnualRate(Number(payload.meta.annualRate))
      if (payload.meta?.minimumContribution) {
        setMinContribution(Number(payload.meta.minimumContribution))
      }
    },
    [],
  )

  const loadRss = useCallback(() => {
    if (loadRequestRef.current) return loadRequestRef.current

    setLoading(true)
    setError('')
    const request = authFetch('/api/projects/rss/')
      .then((payload) => applyPayload(payload))
      .catch((err) => {
        const message = err.message || 'Could not load Retirement Savings.'
        setError(message)
        addToast(message)
      })
      .finally(() => {
        setLoading(false)
        if (loadRequestRef.current === request) loadRequestRef.current = null
      })
    loadRequestRef.current = request
    return request
  }, [authFetch, addToast, applyPayload])

  useEffect(() => {
    loadRss()
  }, [loadRss])

  const active = Boolean(portfolio.started) || months.length > 0

  const toggleMonth = (monthId) => {
    setExpandedMonthId((current) => (current === monthId ? null : monthId))
  }

  return (
    <AppShell title="Retirement Savings">
      <div className="rss-page">
        <section className="rss-hero gwc-hero">
          <div>
            <div className="rss-hero-title-row">
              <h2>Retirement Savings Scheme</h2>
              <button
                type="button"
                className="rss-info-btn"
                aria-label="About this scheme"
                title="About this scheme"
                onClick={() => setInfoOpen(true)}
              >
                <Info size={16} />
              </button>
            </div>
            <p>
              Liquid cash pot · {rateDisplay} daily compounding · Treasury Bills · Min{' '}
              {formatUGX(minContribution)}
            </p>
          </div>
          <div className="gwc-account-box">
            <small>Account</small>
            <strong>{accountNumber}</strong>
          </div>
        </section>

        {loading ? <p className="gwc-status-line">Loading your retirement pot…</p> : null}
        {error && !loading ? <p className="gwc-status-line danger-text">{error}</p> : null}

        <section className="gwc-panel">
          <div className="gwc-panel-head">
            <div>
              <h3>
                <Vault size={18} />
                Retirement cash pot
              </h3>
              <p>Contributions, daily interest, and cash balance.</p>
            </div>
          </div>

          <div className="gwc-panel-body">
            <div className="gwc-portfolio-hero">
              <div className="gwc-portfolio-copy">
                <h4>Portfolio snapshot</h4>
                <p>
                  {active
                    ? portfolio.lastInterestLabel
                      ? `Interest last credited ${portfolio.lastInterestLabel}.`
                      : 'Your retirement pot at a glance.'
                    : 'Start contributing to open your retirement pot.'}
                </p>
              </div>
              <div className="gwc-portfolio-stats">
                <div className="gwc-ph-stat">
                  <span className="gwc-ph-label">Cash balance</span>
                  <span className="gwc-ph-value">{formatUGX(portfolio.cashBalance)}</span>
                </div>
                <div className="gwc-ph-stat">
                  <span className="gwc-ph-label">Total contribution</span>
                  <span className="gwc-ph-value">{formatUGX(portfolio.totalContributed)}</span>
                </div>
                <div className="gwc-ph-stat">
                  <span className="gwc-ph-label">Daily interest</span>
                  <span className="gwc-ph-value">{formatUGX(portfolio.interestToday)}</span>
                </div>
                <div className="gwc-ph-stat">
                  <span className="gwc-ph-label">Total interest earned</span>
                  <span className="gwc-ph-value">{formatUGX(portfolio.totalInterestEarned)}</span>
                </div>
              </div>
            </div>

            {active ? (
              <>
                <div className="gwc-divider" />
                <div className="rss-insights">
                  <RssBalanceChart points={balanceChart} />
                  <RssGrowthProjection
                    startingBalance={portfolio.cashBalance}
                    annualRate={annualRate}
                    suggestedMonthly={
                      projection?.monthlyContribution ||
                      portfolio.monthlyPledge ||
                      minContribution
                    }
                    minimumContribution={minContribution}
                    disclaimer={projection?.disclaimer || ''}
                  />
                </div>
              </>
            ) : null}

            <div className="gwc-divider" />

            <div className="gwc-fd-shell">
              <div>
                <div className="gwc-fd-block-title">
                  <h4>
                    <Receipt size={18} />
                    Monthly statement
                  </h4>
                  <span className="gwc-fd-count">
                    {months.length} month{months.length === 1 ? '' : 's'}
                  </span>
                </div>
                {active && months.length > 0 ? (
                  <p className="rss-statement-hint">Tap a month to see each day’s interest credit.</p>
                ) : null}

                {active && months.length > 0 ? (
                  <div className="rss-table-wrap gwc-table-wrap">
                    <table className="rss-table gwc-ledger-table">
                      <thead>
                        <tr>
                          <th>Month</th>
                          <th>Contribution</th>
                          <th>Interest</th>
                          <th>Balance after</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {months.map((row) => {
                          const expanded = expandedMonthId === row.id
                          const days = row.days || []
                          return (
                            <Fragment key={row.id}>
                              <tr
                                className={`rss-month-row${expanded ? ' is-open' : ''}${
                                  days.length ? ' is-expandable' : ''
                                }`}
                                onClick={() => days.length && toggleMonth(row.id)}
                                onKeyDown={(e) => {
                                  if (!days.length) return
                                  if (e.key === 'Enter' || e.key === ' ') {
                                    e.preventDefault()
                                    toggleMonth(row.id)
                                  }
                                }}
                                tabIndex={days.length ? 0 : undefined}
                                aria-expanded={days.length ? expanded : undefined}
                              >
                                <td>
                                  <span className="rss-month-label">
                                    {days.length ? (
                                      expanded ? (
                                        <ChevronDown size={14} />
                                      ) : (
                                        <ChevronRight size={14} />
                                      )
                                    ) : (
                                      <span className="rss-month-spacer" />
                                    )}
                                    {row.label}
                                  </span>
                                </td>
                                <td>{formatUGX(row.contribution)}</td>
                                <td>{formatUGX(row.interest)}</td>
                                <td>
                                  <b>{formatUGX(row.balanceAfter)}</b>
                                </td>
                                <td>
                                  <MonthStatus status={row.status} />
                                </td>
                              </tr>
                              {expanded && days.length > 0 ? (
                                <tr className="rss-day-detail-row">
                                  <td colSpan={5}>
                                    <div className="rss-day-detail">
                                      <table className="rss-day-table">
                                        <thead>
                                          <tr>
                                            <th>Date</th>
                                            <th>Daily interest</th>
                                          </tr>
                                        </thead>
                                        <tbody>
                                          {days.map((day) => (
                                            <tr key={day.date}>
                                              <td>{day.label}</td>
                                              <td>{formatUGX(day.interest)}</td>
                                            </tr>
                                          ))}
                                        </tbody>
                                      </table>
                                    </div>
                                  </td>
                                </tr>
                              ) : null}
                            </Fragment>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="rss-empty">
                    <CircleDollarSign size={28} />
                    <div>
                      <b>No contributions yet</b>
                      <p>
                        When you start the scheme, each month will show contribution, interest
                        credited, and your cash balance.
                      </p>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => setContributeOpen(true)}
                        disabled={Boolean(error)}
                      >
                        <Plus size={14} />
                        Start saving
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <aside className="gwc-aside">
                <h4>
                  <Activity size={16} />
                  Activity
                </h4>
                <p className="gwc-aside-intro">
                  Contributions and weekly interest summaries.
                </p>
                <ul className="gwc-activity-list">
                  {!active || activity.length === 0 ? (
                    <li className="gwc-activity-empty">No activity yet.</li>
                  ) : (
                    activity.map((item) => (
                      <li key={item.id} className="gwc-activity-item">
                        <div className="gwc-activity-main">
                          <div className="gwc-activity-title">{item.title}</div>
                          <div className="gwc-activity-detail">{item.date}</div>
                        </div>
                        <div className="gwc-activity-meta">
                          <span className="gwc-activity-credit">
                            +{Math.round(item.amount).toLocaleString('en-UG')}
                          </span>
                          <div className="gwc-activity-unit">UGX</div>
                        </div>
                      </li>
                    ))
                  )}
                </ul>

                <div className="gwc-aside-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => setContributeOpen(true)}
                    disabled={Boolean(error)}
                  >
                    <Plus size={15} />
                    {active ? 'Add contribution' : 'Start saving'}
                  </button>
                  {mainAccount ? (
                    <p className="rss-aside-hint">
                      Main Account available: <b>{formatUGX(mainAccount.available || 0)}</b>
                    </p>
                  ) : null}
                </div>
              </aside>
            </div>
          </div>
        </section>
      </div>

      <RetirementLearnMoreModal open={infoOpen} onClose={() => setInfoOpen(false)} />
      <MainAccountProjectsModal
        open={contributeOpen}
        onClose={() => setContributeOpen(false)}
        available={mainAccount.available}
        initialDestination="retirement"
        onSuccess={async (payload) => {
          if (payload?.dashboard) {
            applyPayload(payload.dashboard)
            return
          }
          await loadRss()
        }}
      />
    </AppShell>
  )
}
