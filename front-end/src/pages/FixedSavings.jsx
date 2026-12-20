import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowDownToLine,
  ArrowUpRight,
  CalendarDays,
  Check,
  CircleHelp,
  Clock3,
  Coins,
  LockKeyhole,
  Plus,
  TrendingUp,
  Wallet,
} from 'lucide-react'
import AppShell from '../components/layout/AppShell'
import { useAuth } from '../context/AuthContext'
import { useMember } from '../context/MemberContext'
import { formatUGX } from '../utils/format'

const dateLabel = (value) => value
  ? new Intl.DateTimeFormat('en-UG', {
    day: 'numeric', month: 'short', year: 'numeric',
  }).format(new Date(`${value}T00:00:00`))
  : '—'

function Status({ status }) {
  const label = status === 'redeemed' ? 'Redeemed' : status === 'matured' ? 'Matured' : 'Growing'
  return (
    <span className={`fs-status ${status === 'matured' ? 'is-matured' : 'is-active'}`}>
      <span />{label}
    </span>
  )
}

export default function FixedSavings() {
  const { authFetch } = useAuth()
  const { member, addToast } = useMember()
  const [portfolio, setPortfolio] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [contributionOpen, setContributionOpen] = useState(false)
  const [confirmContribution, setConfirmContribution] = useState(false)
  const [contributionAmount, setContributionAmount] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const requestKeyRef = useRef('')

  const loadPortfolio = useCallback(() => {
    setLoading(true)
    setError('')
    return authFetch('/api/projects/fixed-savings/')
      .then(setPortfolio)
      .catch((err) => {
        const message = err.message || 'Could not load Fixed Savings.'
        setError(message)
        addToast(message)
      })
      .finally(() => setLoading(false))
  }, [authFetch, addToast])

  useEffect(() => { loadPortfolio() }, [loadPortfolio])

  const summary = portfolio?.summary || {}
  const terms = portfolio?.terms || { minimumToFix: 1_200_000, annualInterestRate: 15, termMonths: 12 }
  const lots = portfolio?.lots || []
  const activity = portfolio?.activity || []
  const unfixed = Number(summary.unfixedBalance || 0)
  const minimum = Number(terms.minimumToFix || 1_200_000)
  const remaining = Math.max(minimum - unfixed, 0)
  const progress = Math.min((unfixed / minimum) * 100, 100)
  const fixedLotCount = lots.filter((lot) => lot.status !== 'redeemed').length
  const maturedCount = Number(summary.maturedLots || 0)
  const hasSavingsData = unfixed > 0 || lots.length > 0
  const explanatoryCopy = `A minimum of ${formatUGX(minimum)} is required to fix savings. Contributions below this amount accumulate and are fixed in full once the balance reaches ${formatUGX(minimum)}. Fixed savings earn ${terms.annualInterestRate}% per year over a ${terms.termMonths}-month term.`

  const totalFixed = Number(summary.totalFixed || 0)
  const projectedInterest = Number(summary.expectedInterest || 0)
  const readyToRedeem = Number(summary.readyToRedeem || 0)
  const mainAvailable = Number(portfolio?.mainAccountAvailable || 0)
  const proposedAmount = Number(contributionAmount || 0)
  const resultingUnfixed = unfixed + proposedAmount
  const recentActivity = useMemo(() => activity.slice(0, 12), [activity])

  const createRequestKey = () => {
    if (window.crypto?.randomUUID) return window.crypto.randomUUID()
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => {
      const random = Math.random() * 16 | 0
      return (char === 'x' ? random : (random & 0x3 | 0x8)).toString(16)
    })
  }

  const reviewContribution = (event) => {
    event.preventDefault()
    if (!Number.isFinite(proposedAmount) || proposedAmount <= 0 || proposedAmount > mainAvailable) return
    setConfirmContribution(true)
  }

  const contributeFromMain = async () => {
    if (!Number.isFinite(proposedAmount) || proposedAmount <= 0 || proposedAmount > mainAvailable) return
    if (!requestKeyRef.current) requestKeyRef.current = createRequestKey()
    setSubmitting(true)
    setNotice('')
    try {
      const result = await authFetch('/api/projects/fixed-savings/contribute-from-main/', {
        method: 'POST',
        body: { amount: contributionAmount, requestKey: requestKeyRef.current },
      })
      requestKeyRef.current = ''
      setContributionOpen(false)
      setConfirmContribution(false)
      setContributionAmount('')
      setNotice(`${result.message} Receipt ${result.receipt}.`)
      addToast('Fixed Savings contribution completed.')
      await loadPortfolio()
    } catch (err) {
      const message = err.message || 'Could not move funds from Main Account.'
      setNotice(message)
      addToast(message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AppShell title="Fixed Savings Account">
      <div className="fs-page">
        <section className="fs-hero">
          <div className="fs-hero-copy">
            <span className="fs-kicker"><LockKeyhole size={14} /> FIXED SAVINGS ACCOUNT</span>
            <h2>Build your savings, one lot at a time.</h2>
            <p>{explanatoryCopy}</p>
          </div>
          <div className="fs-account-box">
            <small>Member account</small>
            <strong>{portfolio?.account?.accountNumber || member.accountNumber || '—'}</strong>
          </div>
        </section>

        {error ? <div className="fs-notice" role="alert">{error}<button type="button" onClick={loadPortfolio}>Retry</button></div> : null}
        {notice ? <div className="fs-notice" role="status">{notice}<button type="button" aria-label="Dismiss" onClick={() => setNotice('')}>×</button></div> : null}

        <section className="fs-stats-grid" aria-label="Fixed savings summary">
          <article className="fs-stat-card">
            <div className="fs-stat-head"><span>Unfixed savings</span><span className="fs-icon info"><Wallet size={18} /></span></div>
            <strong>{hasSavingsData ? formatUGX(unfixed) : '—'}</strong>
            <small>{hasSavingsData ? 'Building toward the minimum to fix' : 'No contributions yet'}</small>
          </article>
          <article className="fs-stat-card">
            <div className="fs-stat-head"><span>Total fixed</span><span className="fs-icon locked"><LockKeyhole size={18} /></span></div>
            <strong>{hasSavingsData ? formatUGX(totalFixed) : '—'}</strong>
            <small>{hasSavingsData ? `${fixedLotCount} active or matured ${fixedLotCount === 1 ? 'lot' : 'lots'}` : 'No fixed lots yet'}</small>
          </article>
          <article className="fs-stat-card">
            <div className="fs-stat-head"><span>Expected interest</span><span className="fs-icon success"><TrendingUp size={18} /></span></div>
            <strong>{hasSavingsData ? formatUGX(projectedInterest) : '—'}</strong>
            <small>{hasSavingsData ? `At full term · ${terms.annualInterestRate}% per year` : 'Shown after a lot is fixed'}</small>
          </article>
          <article className="fs-stat-card">
            <div className="fs-stat-head"><span>Ready to redeem</span><span className="fs-icon warning"><CalendarDays size={18} /></span></div>
            <strong>{hasSavingsData ? formatUGX(readyToRedeem) : '—'}</strong>
            <small>{hasSavingsData ? `${maturedCount} matured ${maturedCount === 1 ? 'lot' : 'lots'}` : 'Shown when a lot matures'}</small>
          </article>
        </section>

        <section className="fs-main-grid">
          <div className="fs-content-column">
            <section className="fs-build-card">
              <div className="fs-build-top">
                <div>
                  <span className="fs-kicker">PROGRESS TO MINIMUM TO FIX</span>
                  {hasSavingsData ? <>
                    <h3>{formatUGX(unfixed)} <span>of {formatUGX(minimum)}</span></h3>
                    <p>{remaining ? `${formatUGX(remaining)} more is needed to reach the minimum.` : 'Your unfixed balance has reached the fixing minimum.'}</p>
                  </> : <p>Make a Main Account contribution or ask MCS to record an external deposit to get started.</p>}
                </div>
                <div className="fs-progress-icon"><Coins size={25} /></div>
              </div>
              {hasSavingsData ? <>
                <div className="fs-progress-track" role="progressbar" aria-label="Progress to fixed savings minimum" aria-valuenow={Math.round(progress)} aria-valuemin={0} aria-valuemax={100}>
                  <div style={{ width: `${progress}%` }} />
                </div>
                <div className="fs-progress-labels"><span>{Math.round(progress)}% complete</span><span>Minimum {formatUGX(minimum)}</span></div>
              </> : null}
              <div className="fs-build-footer">
                <p><Check size={15} /> The full eligible balance becomes one lot when MCS records a confirmed deposit.</p>
                <button type="button" className="btn btn-primary" onClick={() => { setNotice(''); setContributionOpen(true) }} disabled={loading || mainAvailable <= 0}>
                  <Plus size={16} /> Add from Main Account
                </button>
              </div>
            </section>

            <section className="fs-lots-section">
              <div className="fs-section-head">
                <div><h3>Your fixed lots</h3><p>Each lot has its own annual maturity date.</p></div>
                <span className="fs-count">{lots.length} total</span>
              </div>
              {loading ? <p className="fs-empty">Loading your Fixed Savings…</p> : lots.length ? (
                <div className="fs-lot-list">
                  {lots.map((lot) => (
                    <article className="fs-lot-card" key={lot.id}>
                      <div className="fs-lot-top"><span className="fs-lot-id"><LockKeyhole size={14} /> Lot #{lot.id}</span><Status status={lot.status} /></div>
                      <div className="fs-lot-amount">{formatUGX(Number(lot.principal || 0))}<small>Principal</small></div>
                      <div className="fs-lot-metrics">
                        <div><span>Interest at maturity</span><strong>{formatUGX(Number(lot.interest || 0))}</strong></div>
                        <div><span>Total payout</span><strong>{formatUGX(Number(lot.payout || 0))}</strong></div>
                      </div>
                      <div className="fs-lot-dates">
                        <span><CalendarDays size={14} /> Fixed {dateLabel(lot.fixedOn)}</span>
                        <span><Clock3 size={14} /> {lot.status === 'matured' ? 'Matured' : lot.status === 'redeemed' ? 'Redeemed' : 'Matures'} {dateLabel(lot.maturityDate)}</span>
                      </div>
                    </article>
                  ))}
                </div>
              ) : <p className="fs-empty">No fixed savings lots yet. Confirmed deposits will appear here.</p>}
            </section>
          </div>

          <aside className="fs-activity-card">
            <div className="fs-section-head"><div><h3>Recent activity</h3><p>Your latest savings movements.</p></div><ArrowUpRight size={18} /></div>
            {loading ? <p className="fs-empty">Loading activity…</p> : recentActivity.length ? (
              <ul className="fs-activity-list">
                {recentActivity.map((item) => <li key={item.id}>
                  <span className="fs-activity-icon">{item.kind === 'lot' ? <LockKeyhole size={15} /> : <ArrowDownToLine size={15} />}</span>
                  <div className="fs-activity-copy"><strong>{item.title}</strong><small>{dateLabel(item.date)} · {item.detail}</small></div>
                  <b>{formatUGX(Number(item.amount || 0))}</b>
                </li>)}
              </ul>
            ) : <p className="fs-empty">No activity recorded yet.</p>}
            <div className="fs-terms-box"><h4><CircleHelp size={15} /> How fixed savings works</h4><p>Reach {formatUGX(minimum)} to fix the full balance. Each lot matures after {terms.termMonths} months.</p></div>
          </aside>
        </section>

        {contributionOpen ? <div className="fs-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !submitting) { setContributionOpen(false); setConfirmContribution(false) } }}>
          <section className="fs-modal" role="dialog" aria-modal="true" aria-labelledby="fs-contribute-title">
            <button className="fs-modal-close" type="button" aria-label="Close" onClick={() => { setContributionOpen(false); setConfirmContribution(false) }} disabled={submitting}><span aria-hidden="true">×</span></button>
            <span className="fs-modal-icon"><Wallet size={22} /></span>
            {confirmContribution ? <>
              <h3 id="fs-contribute-title">Confirm Fixed Savings transfer</h3>
              <p>Review the details. Your Main Account will be debited only after you confirm below.</p>
              <div className="fs-modal-hint">
                Transfer to Fixed Savings: <strong>{formatUGX(proposedAmount)}</strong><br />
                Main Account balance now: <strong>{formatUGX(mainAvailable)}</strong><br />
                Estimated balance after transfer: <strong>{formatUGX(Math.max(mainAvailable - proposedAmount, 0))}</strong><br />
                {resultingUnfixed >= minimum
                  ? `This will fix the full ${formatUGX(resultingUnfixed)} unfixed balance as one lot.`
                  : `The contribution will remain unfixed and accumulate toward ${formatUGX(minimum)}.`}
              </div>
              {notice ? <p className="fs-notice" role="alert">{notice}</p> : null}
              <div className="fs-modal-actions">
                <button type="button" className="btn btn-outline" onClick={() => { setConfirmContribution(false); setNotice('') }} disabled={submitting}>Back</button>
                <button type="button" className="btn btn-primary" onClick={contributeFromMain} disabled={submitting || proposedAmount <= 0 || proposedAmount > mainAvailable}>
                  {submitting ? 'Transferring…' : 'Confirm and transfer'}
                </button>
              </div>
            </> : <>
              <h3 id="fs-contribute-title">Add from Main Account</h3>
              <p>Review the amount first. The transfer will not be posted until you confirm it on the next step.</p>
              <form onSubmit={reviewContribution}>
                <label htmlFor="fs-main-contribution">Amount (UGX)</label>
                <input
                  id="fs-main-contribution"
                  type="number"
                  min="1"
                  max={mainAvailable}
                  step="1"
                  value={contributionAmount}
                  onChange={(event) => { requestKeyRef.current = ''; setContributionAmount(event.target.value) }}
                  autoFocus
                  required
                />
                <div className="fs-modal-hint">
                  Available Main Account balance: <strong>{formatUGX(mainAvailable)}</strong><br />
                  {resultingUnfixed >= minimum && proposedAmount > 0
                    ? `This will fix the full ${formatUGX(resultingUnfixed)} unfixed balance as one lot.`
                    : `Below ${formatUGX(minimum)}, the contribution stays unfixed and accumulates.`}
                </div>
                <div className="fs-modal-actions">
                  <button type="button" className="btn btn-outline" onClick={() => { setContributionOpen(false); setConfirmContribution(false) }} disabled={submitting}>Cancel</button>
                  <button type="submit" className="btn btn-primary" disabled={submitting || proposedAmount <= 0 || proposedAmount > mainAvailable}>Review transfer</button>
                </div>
              </form>
            </>}
          </section>
        </div> : null}
      </div>
    </AppShell>
  )
}
