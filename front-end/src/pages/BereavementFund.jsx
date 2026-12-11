import { useState } from 'react'
import { FileText, Info, Shield } from 'lucide-react'
import AppShell from '../components/layout/AppShell'
import BereavementLearnMoreModal from '../components/BereavementLearnMoreModal'
import { useMember } from '../context/MemberContext'
import { PROTECTION_BENEFITS } from '../data/protectionBenefits'

const benefit = PROTECTION_BENEFITS.find((item) => item.id === 'bereavement')

export default function BereavementFund() {
  const [learnOpen, setLearnOpen] = useState(false)
  const { bereavementSubscribed, addToast } = useMember()
  const subscribed = Boolean(bereavementSubscribed)

  return (
    <AppShell title="Bereavement Fund">
      <div className="protection-page">
        <header className="protection-intro">
          <p>
            Funeral support for MCS members and their families. This cover is separate from your
            investment projects and retirement cash pot.
          </p>
        </header>

        <article className={`protection-card simple ${subscribed ? 'subscribed' : ''}`}>
          <div className="protection-card-head">
            <div className="protection-card-icon">
              <Shield size={20} />
            </div>
            <div className="protection-card-titles">
              <b>{benefit.name}</b>
              <span>{benefit.tagline}</span>
            </div>
            <span className={`protection-status ${subscribed ? 'active' : 'open'}`}>
              {subscribed ? 'Subscribed' : 'Open to join'}
            </span>
          </div>

          <p className="protection-summary">
            {subscribed ? benefit.enrolledSummary : benefit.summary}
          </p>

          {subscribed ? (
            <div className="protection-enrolled-meta">
              {benefit.enrolledMeta.map((row) => (
                <div key={row.label} className="enrolled-meta-row">
                  <span>{row.label}</span>
                  <b>{row.value}</b>
                </div>
              ))}
            </div>
          ) : (
            <div className="protection-premium">
              <div>
                <small>{benefit.premiumLabel}</small>
                <strong>{benefit.premium}</strong>
              </div>
              <span>{benefit.premiumPeriod}</span>
            </div>
          )}

          <div className="protection-actions">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => addToast('MCS Bereavement Fund is still under development')}
            >
              <Shield size={15} />
              {subscribed ? benefit.enrolledPrimary : benefit.ctaPrimary}
            </button>
            <button type="button" className="btn btn-outline" onClick={() => setLearnOpen(true)}>
              {subscribed ? <FileText size={15} /> : <Info size={15} />}
              {subscribed ? benefit.enrolledSecondary : benefit.ctaSecondary}
            </button>
          </div>
        </article>
      </div>

      <BereavementLearnMoreModal open={learnOpen} onClose={() => setLearnOpen(false)} />
    </AppShell>
  )
}
