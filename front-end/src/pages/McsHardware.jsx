import { useEffect } from 'react'
import { Construction, Wrench } from 'lucide-react'
import AppShell from '../components/layout/AppShell'
import { useMember } from '../context/MemberContext'

export default function McsHardware() {
  const { addToast } = useMember()

  useEffect(() => {
    addToast('MCS Hardware is still under development')
    // Toast once when the member opens this sidebar destination.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <AppShell title="MCS Hardware">
      <div className="protection-page">
        <header className="protection-intro">
          <p>
            MCS Hardware will support members with cooperative hardware and supplies. Full access
            is not available yet.
          </p>
        </header>

        <article className="protection-card simple">
          <div className="protection-card-head">
            <div className="protection-card-icon">
              <Wrench size={20} />
            </div>
            <div className="protection-card-titles">
              <b>MCS Hardware</b>
              <span>Cooperative hardware and member supplies</span>
            </div>
            <span className="protection-status open">Under development</span>
          </div>

          <p className="protection-summary">
            This product is being set up for members. Check back later, or contact MCS support if
            you need hardware-related assistance now.
          </p>

          <div className="protection-actions">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => addToast('MCS Hardware is still under development')}
            >
              <Construction size={15} />
              Open MCS Hardware
            </button>
          </div>
        </article>
      </div>
    </AppShell>
  )
}
