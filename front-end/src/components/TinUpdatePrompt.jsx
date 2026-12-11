import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { ArrowRight, BadgeCheck, X } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useMember } from '../context/MemberContext'

export default function TinUpdatePrompt() {
  const { isAuthenticated } = useAuth()
  const { profile } = useMember()
  const navigate = useNavigate()
  const [dismissed, setDismissed] = useState(false)

  useEffect(() => {
    if (isAuthenticated) setDismissed(false)
  }, [isAuthenticated])

  const hasTin = Boolean(String(profile?.tinNumber || '').trim())
  if (
    !isAuthenticated ||
    !profile ||
    profile.isVerified === false ||
    hasTin ||
    dismissed
  ) return null

  const goToTinField = () => {
    setDismissed(true)
    navigate('/profile?focus=tin-number')
  }

  return createPortal(
    <div className="modal-overlay tin-reminder-overlay" role="presentation">
      <section
        className="modal tin-reminder-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="tin-reminder-title"
        aria-describedby="tin-reminder-description"
      >
        <div className="tin-reminder-icon" aria-hidden="true">
          <BadgeCheck size={25} />
        </div>
        <button
          type="button"
          className="modal-close tin-reminder-close"
          aria-label="Remind me later"
          onClick={() => setDismissed(true)}
        >
          <X size={18} />
        </button>
        <p className="tin-reminder-eyebrow">Complete your profile</p>
        <h2 id="tin-reminder-title">Add your TIN number</h2>
        <p id="tin-reminder-description">
          Please add your Tax Identification Number to your member profile. You can update it
          securely in your personal information.
        </p>
        <div className="tin-reminder-actions">
          <button type="button" className="btn btn-primary" onClick={goToTinField}>
            Update TIN in profile
            <ArrowRight size={16} />
          </button>
          <button type="button" className="tin-reminder-later" onClick={() => setDismissed(true)}>
            Remind me later
          </button>
        </div>
      </section>
    </div>,
    document.body,
  )
}
