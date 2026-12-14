import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  Bell,
  ChevronDown,
  Clock3,
  Compass,
  HandCoins,
  HelpCircle,
  Home,
  LayoutGrid,
  LockKeyhole,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Shield,
  Sun,
  User,
  Wrench,
  X,
} from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { useMember } from '../../context/MemberContext'
import { useTheme } from '../../context/ThemeContext'
import { formatNotifTime } from '../../utils/notificationTime'
import mcsLogo from '../../../mcs-logo2.png'

const NAV = [
  { id: 'home', label: 'Home', icon: Home, to: '/' },
  { id: 'projects', label: 'My Projects', icon: LayoutGrid, hash: 'projects' },
  { id: 'retirement', label: 'Retirement Savings', icon: Clock3, to: '/retirement' },
  { id: 'fixed-savings', label: 'Fixed Savings', icon: LockKeyhole, to: '/projects/fixed-savings' },
  { id: 'bereavement', label: 'Bereavement Fund', icon: Shield, to: '/bereavement' },
  { id: 'hardware', label: 'MCS Hardware', icon: Wrench, to: '/hardware' },
  { id: 'loans', label: 'Member Loans', icon: HandCoins, to: '/loans' },
  { id: 'discover', label: 'Other Projects', icon: Compass, hash: 'discover' },
]

function formatUnreadBadge(count) {
  const n = Number(count || 0)
  if (n <= 0) return ''
  return n > 99 ? '99+' : String(n)
}

export default function AppShell({ children, title = 'Home' }) {
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 960 : true,
  )
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth < 960 : false,
  )
  const [profileOpen, setProfileOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [notifications, setNotifications] = useState([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [notifLoading, setNotifLoading] = useState(false)
  const profileRef = useRef(null)
  const notifRef = useRef(null)
  const { member, toast } = useMember()
  const { logout, authFetch, isAuthenticated } = useAuth()
  const { isDark, toggleTheme } = useTheme()
  const location = useLocation()
  const navigate = useNavigate()

  const activeId = location.pathname.startsWith('/help')
    ? 'help'
    : location.pathname.startsWith('/retirement')
      ? 'retirement'
      : location.pathname.startsWith('/bereavement')
        ? 'bereavement'
        : location.pathname.startsWith('/hardware')
          ? 'hardware'
          : location.pathname.startsWith('/loans')
            ? 'loans'
            : location.pathname.startsWith('/projects/fixed-savings')
              ? 'fixed-savings'
            : location.pathname.startsWith('/projects/')
              ? 'projects'
              : location.pathname.startsWith('/profile')
                ? 'profile'
                : location.pathname.startsWith('/notifications')
                  ? 'notifications'
                  : location.hash.replace('#', '') || 'home'

  const loadNotifications = useCallback(async () => {
    if (!isAuthenticated || !authFetch) return
    setNotifLoading(true)
    try {
      const payload = await authFetch('/api/notifications/')
      setNotifications(payload.notifications || [])
      setUnreadCount(Number(payload.unreadCount || 0))
    } catch {
      // Keep prior list if refresh fails.
    } finally {
      setNotifLoading(false)
    }
  }, [authFetch, isAuthenticated])

  useEffect(() => {
    loadNotifications()
    const timer = window.setInterval(loadNotifications, 60000)
    return () => window.clearInterval(timer)
  }, [loadNotifications])

  useEffect(() => {
    const onResize = () => {
      const mobile = window.innerWidth < 960
      setIsMobile(mobile)
      setSidebarOpen(!mobile)
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  useEffect(() => {
    const onClick = (e) => {
      if (profileRef.current && !profileRef.current.contains(e.target)) {
        setProfileOpen(false)
      }
      if (notifRef.current && !notifRef.current.contains(e.target)) {
        setNotifOpen(false)
      }
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setProfileOpen(false)
        setNotifOpen(false)
      }
    }
    document.addEventListener('mousedown', onClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [])

  useEffect(() => {
    if (location.pathname !== '/') return
    const id = location.hash.replace('#', '')
    if (!id) return
    const el = document.getElementById(id)
    if (el) {
      window.setTimeout(() => el.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
    }
  }, [location.pathname, location.hash])

  const toggleSidebar = () => setSidebarOpen((v) => !v)

  const go = (item) => {
    if (isMobile) setSidebarOpen(false)

    if (item.to) {
      navigate(item.to)
      return
    }

    if (item.hash) {
      if (location.pathname !== '/') {
        navigate({ pathname: '/', hash: item.hash })
      } else {
        navigate({ pathname: '/', hash: item.hash })
        document.getElementById(item.hash)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }
    }
  }

  const openNotification = (item) => {
    setNotifOpen(false)
    navigate(`/notifications/${item.id}`)
  }

  const markAllRead = async () => {
    try {
      const payload = await authFetch('/api/notifications/read-all/', {
        method: 'POST',
        body: { limit: 50 },
      })
      setNotifications(payload.notifications || [])
      setUnreadCount(Number(payload.unreadCount || 0))
    } catch {
      // ignore
    }
  }

  const sidebarVisible = sidebarOpen
  const pageTitle = location.pathname.startsWith('/retirement')
    ? 'Retirement Savings'
    : location.pathname.startsWith('/bereavement')
      ? 'Bereavement Fund'
      : location.pathname.startsWith('/hardware')
        ? 'MCS Hardware'
        : location.pathname.startsWith('/loans')
          ? 'Member Loans'
        : location.pathname.startsWith('/projects/fixed-savings')
          ? 'Fixed Savings Account'
          : location.pathname.startsWith('/projects/52wsc')
            ? '52 Weeks Saving Challenge'
            : location.pathname.startsWith('/projects/gwc')
              ? 'Generational Wealth Creation'
              : location.pathname.startsWith('/projects/cgf/investment')
                ? 'Investment Packages'
                : location.pathname.startsWith('/projects/cgf/transactions')
                  ? 'Transactions'
                  : location.pathname.startsWith('/projects/cgf')
                    ? 'Commercial Goat Farming'
                    : location.pathname.startsWith('/projects/rep')
                      ? 'Real Estate Projects'
                      : location.pathname.startsWith('/profile')
                        ? 'My Profile'
                        : location.pathname.startsWith('/notifications')
                          ? 'Notifications'
                          : location.pathname.startsWith('/help')
                            ? 'Help Center'
                            : title

  const pageSubtitle = location.pathname.startsWith('/retirement')
    ? 'Liquidity bank · contributions and monthly interest'
    : location.pathname.startsWith('/bereavement')
      ? 'Funeral support for members and families'
      : location.pathname.startsWith('/hardware')
        ? 'Cooperative hardware and member supplies'
        : location.pathname.startsWith('/loans')
          ? 'Eligibility, active loans, and repayments'
        : location.pathname.startsWith('/projects/fixed-savings')
          ? 'Build UGX 1.2M savings lots · 15% annual interest'
    : location.pathname.startsWith('/projects/52wsc')
      ? 'Track personal 52WSC savings, targets, fixed savings, and history'
    : location.pathname.startsWith('/projects/gwc')
      ? '25% annualized interest · fixed deposits and maturity payouts'
    : location.pathname.startsWith('/projects/cgf/investment')
      ? 'Packages, breeding timeline, and your current investments'
    : location.pathname.startsWith('/projects/cgf/transactions')
      ? 'Payments, receipts, and estimated returns'
    : location.pathname.startsWith('/projects/cgf')
      ? 'Goat holdings, packages, and farm cycle progress'
    : location.pathname.startsWith('/projects/rep')
      ? 'Cooperative property projects, contributions, and performance'
    : location.pathname.startsWith('/profile')
      ? 'Your member details, bank info, and action requests'
    : location.pathname.startsWith('/notifications')
      ? 'Investor notices and account updates'
    : location.pathname.startsWith('/help')
      ? 'Video tutorials for MCS projects and account setup'
      : 'Your personal cooperative portfolio'

  const unreadBadge = formatUnreadBadge(unreadCount)

  useEffect(() => {
    if (location.pathname.startsWith('/notifications')) {
      loadNotifications()
    }
  }, [location.pathname, loadNotifications])

  useLayoutEffect(() => {
    window.scrollTo(0, 0)
    document.documentElement.scrollTop = 0
    document.body.scrollTop = 0
    const main = document.querySelector('main.content')
    if (main) main.scrollTop = 0
  }, [location.pathname])

  return (
    <div className={`shell ${sidebarVisible ? 'sidebar-open' : 'sidebar-collapsed'}`}>
      <header className="navbar">
        <div className="navbar-left">
          <button
            type="button"
            className="nav-icon-btn"
            aria-label={sidebarVisible ? 'Hide sidebar' : 'Show sidebar'}
            onClick={toggleSidebar}
          >
            {isMobile ? (
              sidebarVisible ? <X size={18} /> : <Menu size={18} />
            ) : sidebarVisible ? (
              <PanelLeftClose size={18} />
            ) : (
              <PanelLeftOpen size={18} />
            )}
          </button>

          <div className="navbar-brand">
            <img src={mcsLogo} alt="MCS logo" />
            <div className="navbar-brand-text">
              <strong>MCS Portal</strong>
              <span>Member dashboard</span>
            </div>
          </div>
        </div>

        <div className="navbar-right">
          <button
            type="button"
            className="nav-icon-btn"
            aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
            title={isDark ? 'Light mode' : 'Dark mode'}
            onClick={toggleTheme}
          >
            {isDark ? <Sun size={18} /> : <Moon size={18} />}
          </button>

          <button
            type="button"
            className={`nav-icon-btn ${activeId === 'help' ? 'active' : ''}`}
            aria-label="Help Center"
            title="Help Center"
            aria-current={activeId === 'help' ? 'page' : undefined}
            onClick={() => navigate('/help')}
          >
            <HelpCircle size={18} />
          </button>

          <div className="notif-menu" ref={notifRef}>
            <button
              type="button"
              className={`nav-icon-btn notif-bell-btn ${unreadCount > 0 ? 'has-unread' : ''} ${notifOpen ? 'active' : ''}`}
              aria-label={unreadCount > 0 ? `Notifications (${unreadCount} unread)` : 'Notifications'}
              title="Notifications"
              aria-expanded={notifOpen}
              onClick={() => {
                setProfileOpen(false)
                setNotifOpen((v) => !v)
                if (!notifOpen) loadNotifications()
              }}
            >
              <Bell size={18} />
              {unreadBadge ? <span className="notif-count-badge">{unreadBadge}</span> : null}
            </button>

            {notifOpen ? (
              <div className="notif-dropdown" role="dialog" aria-label="Notifications">
                <div className="notif-dropdown-head">
                  <div>
                    <b>Notifications</b>
                    <span>
                      {unreadCount > 0
                        ? `${unreadCount} unread`
                        : notifLoading
                          ? 'Loading…'
                          : 'All caught up'}
                    </span>
                  </div>
                  {unreadCount > 0 ? (
                    <button type="button" className="notif-mark-all" onClick={markAllRead}>
                      Mark all read
                    </button>
                  ) : null}
                </div>
                <ul className="notif-list">
                  {notifications.length === 0 ? (
                    <li className="notif-empty">No notifications yet.</li>
                  ) : (
                    notifications.map((item) => (
                      <li key={item.id}>
                        <button
                          type="button"
                          className={`notif-item ${item.isRead ? '' : 'unread'}`}
                          onClick={() => openNotification(item)}
                        >
                          <b>{item.title}</b>
                          <span className="notif-item-preview">
                            {(item.body || '').slice(0, 110)}
                            {(item.body || '').length > 110 ? '…' : ''}
                          </span>
                          <small>{formatNotifTime(item.createdAt)}</small>
                        </button>
                      </li>
                    ))
                  )}
                </ul>
                <div className="notif-dropdown-foot">
                  <button
                    type="button"
                    className="notif-view-all"
                    onClick={() => {
                      setNotifOpen(false)
                      navigate('/notifications')
                    }}
                  >
                    View all notifications
                  </button>
                </div>
              </div>
            ) : null}
          </div>

          <div className="profile-menu" ref={profileRef}>
            <button
              type="button"
              className={`profile-trigger ${profileOpen ? 'open' : ''}`}
              aria-haspopup="menu"
              aria-expanded={profileOpen}
              onClick={() => {
                setNotifOpen(false)
                setProfileOpen((v) => !v)
              }}
            >
              <span className="avatar sm">{member.initials}</span>
              <span className="profile-meta">
                <b>{member.firstName}</b>
                <small>Verified</small>
              </span>
              <ChevronDown size={16} className="caret" />
            </button>

            {profileOpen ? (
              <div className="profile-dropdown" role="menu">
                <div className="profile-dropdown-head">
                  <span className="avatar">{member.initials}</span>
                  <div>
                    <b>{member.fullName}</b>
                    <span>{member.accountNumber}</span>
                  </div>
                </div>
                <button
                  type="button"
                  className="dropdown-item"
                  role="menuitem"
                  onClick={() => {
                    setProfileOpen(false)
                    navigate('/profile')
                  }}
                >
                  <User size={16} />
                  My profile
                </button>
                <button type="button" className="dropdown-item" role="menuitem">
                  <Settings size={16} />
                  Account settings
                </button>
                <div className="dropdown-divider" />
                <button
                  type="button"
                  className="dropdown-item danger"
                  role="menuitem"
                  onClick={async () => {
                    setProfileOpen(false)
                    await logout()
                    navigate('/login')
                  }}
                >
                  <LogOut size={16} />
                  Log out
                </button>
              </div>
            ) : null}
          </div>
        </div>
      </header>

      <div
        className={`backdrop ${isMobile && sidebarVisible ? 'show' : ''}`}
        onClick={() => setSidebarOpen(false)}
        aria-hidden={!isMobile || !sidebarVisible}
      />

      <aside
        className={`sidebar ${sidebarVisible ? 'open' : ''}`}
        aria-label="Member navigation"
        aria-hidden={!sidebarVisible}
      >
        <nav className="sidebar-nav">
          {NAV.map((item) => {
            const Icon = item.icon
            const isActive = item.to
              ? activeId === item.id
              : item.hash
                ? activeId === item.hash
                : false
            return (
              <button
                key={item.id}
                type="button"
                className={`nav-item ${isActive ? 'active' : ''}`}
                onClick={() => go(item)}
              >
                <Icon size={18} />
                <span>{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="sidebar-foot">
          <div className="sidebar-user">
            <div className="avatar">{member.initials}</div>
            <div>
              <b>{member.fullName}</b>
              <span>{member.accountNumber}</span>
            </div>
          </div>
        </div>
      </aside>

      <div className="workspace">
        <div className="page-banner">
          <h1>{pageTitle}</h1>
          <p>{pageSubtitle}</p>
        </div>
        <main className="content">{children}</main>
      </div>

      {toast ? <div className="toast">{toast}</div> : null}
    </div>
  )
}
