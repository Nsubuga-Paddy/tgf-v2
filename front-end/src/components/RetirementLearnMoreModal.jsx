import { createPortal } from 'react-dom'
import { Clock3, Landmark, Shield, X } from 'lucide-react'
import { useEffect } from 'react'
import { RSS_SCHEME_INFO } from '../data/retirementData'

export default function RetirementLearnMoreModal({ open, onClose }) {
  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = prev
    }
  }, [open, onClose])

  if (!open) return null

  return createPortal(
    <div className="modal-overlay" onClick={onClose} role="presentation">
      <div
        className="modal modal-wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="retirement-learn-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-head">
          <div className="modal-head-icon equity">
            <Clock3 size={20} />
          </div>
          <div className="modal-head-text">
            <b id="retirement-learn-title">{RSS_SCHEME_INFO.name}</b>
            <span>{RSS_SCHEME_INFO.tagline}</span>
          </div>
          <button type="button" className="modal-close" aria-label="Close" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <div className="modal-body protection-modal-body">
          <p className="protection-modal-lead">{RSS_SCHEME_INFO.summary}</p>

          <div className="protection-modal-grid">
            <section>
              <h4>
                <Landmark size={14} />
                How it works
              </h4>
              <ul>
                {RSS_SCHEME_INFO.howItWorks.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </section>

            <section>
              <h4>
                <Shield size={14} />
                Scheme details
              </h4>
              <ul className="benefit-amounts">
                {RSS_SCHEME_INFO.highlights.map((item) => (
                  <li key={item.label}>
                    <span>{item.label}</span>
                    <b>{item.amount}</b>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </div>

        <div className="modal-foot">
          <button type="button" className="btn btn-primary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
