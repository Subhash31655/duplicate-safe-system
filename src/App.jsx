import Dashboard from './Dashboard'
import { useState, useEffect } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { apiClient, setCsrfToken, setUnauthorizedHandler } from './api/client'
import './App.css'

function App() {
  const [isSignUp, setIsSignUp] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [user, setUser] = useState(null)
  const [checkingSession, setCheckingSession] = useState(true)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(false)
  const [authError, setAuthError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmNewPassword, setConfirmNewPassword] = useState('')
  const [passwordChangeError, setPasswordChangeError] = useState('')

  const navigate = useNavigate()
  const location = useLocation()

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null)
      navigate('/', { replace: true })
    })

    return () => {
      setUnauthorizedHandler(null)
    }
  }, [navigate])

  useEffect(() => {
    let cancelled = false

    apiClient
      .getCurrentUser()
      .then((data) => {
        if (!cancelled) {
          setUser(data.user)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setCsrfToken(null)
          setUser(null)
        }
      })
      .finally(() => {
        if (!cancelled) {
          setCheckingSession(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [])

  async function handleLogout() {
    try {
      await apiClient.logout()
    } catch {
      setCsrfToken(null)
    } finally {
      setUser(null)
      setIsSignUp(false)
      setShowPassword(false)
      setAuthError('')
      setPassword('')
      setConfirmPassword('')
      setCurrentPassword('')
      setNewPassword('')
      setConfirmNewPassword('')
      navigate('/', { replace: true })
    }
  }

  async function handleAuthSubmit(e) {
    e.preventDefault()
    setAuthError('')

    const trimmedEmail = email.trim()
    if (isSignUp) {
      if (!fullName.trim()) {
        setAuthError('Please enter your full name.')
        return
      }
      if (password.length < 6) {
        setAuthError('Password must be at least 6 characters.')
        return
      }
      if (password !== confirmPassword) {
        setAuthError('Passwords do not match.')
        return
      }
    }

    setSubmitting(true)
    try {
      const data = isSignUp
        ? await apiClient.register({
            full_name: fullName.trim(),
            email: trimmedEmail,
            password
          })
        : await apiClient.login({
            email: trimmedEmail,
            password,
            remember_me: rememberMe
          })

      setUser(data.user)
      setPassword('')
      setConfirmPassword('')

      if (
        !data.user?.must_change_password &&
        (location.pathname === '/' ||
          location.pathname === '/login' ||
          location.pathname === '/signup')
      ) {
        navigate('/dashboard')
      }
    } catch (err) {
      setAuthError(
        err.message === 'Failed to fetch'
          ? 'Cannot connect to the backend. Please check that FastAPI is running.'
          : err.message
      )
    } finally {
      setSubmitting(false)
    }
  }

  async function handlePasswordChangeSubmit(e) {
    e.preventDefault()
    setPasswordChangeError('')

    if (newPassword.length < 6) {
      setPasswordChangeError('New password must be at least 6 characters.')
      return
    }
    if (newPassword !== confirmNewPassword) {
      setPasswordChangeError('New passwords do not match.')
      return
    }

    setSubmitting(true)
    try {
      const data = await apiClient.changePassword({
        current_password: currentPassword,
        new_password: newPassword
      })
      setUser(data.user)
      setCurrentPassword('')
      setNewPassword('')
      setConfirmNewPassword('')
      if (
        location.pathname === '/' ||
        location.pathname === '/login' ||
        location.pathname === '/signup'
      ) {
        navigate('/dashboard')
      }
    } catch (err) {
      setPasswordChangeError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  if (checkingSession) {
    return (
      <div className="auth-page">
        <header className="auth-header">
          <a href="/" className="brand" onClick={(e) => e.preventDefault()}>
            <span className="brand-icon">▤</span>
            <span>
              Duplicate<span className="brand-blue">Safe</span>
            </span>
          </a>
        </header>
        <main className="auth-main">
          <section className="auth-card">
            <div className="auth-heading">
              <h1>DuplicateSafe</h1>
              <p>Restoring your session...</p>
            </div>
          </section>
        </main>
      </div>
    )
  }

  if (user?.must_change_password) {
    return (
      <div className="auth-page">
        <header className="auth-header">
          <a href="/" className="brand" onClick={(e) => e.preventDefault()}>
            <span className="brand-icon">▤</span>
            <span>
              Duplicate<span className="brand-blue">Safe</span>
            </span>
          </a>

          <div className="header-link">
            <span>{user.email}</span>
            <button
              type="button"
              className="text-button"
              onClick={handleLogout}
            >
              Sign Out
            </button>
          </div>
        </header>

        <main className="auth-main">
          <section className="auth-card">
            <div className="auth-heading">
              <h1>Change Password</h1>
              <p>
                Update your temporary administrator password to continue.
              </p>
            </div>

            <form className="auth-form" onSubmit={handlePasswordChangeSubmit}>
              <div className="form-group">
                <label htmlFor="currentPassword">Current Password</label>
                <input
                  id="currentPassword"
                  type="password"
                  placeholder="Enter temporary password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  required
                />
              </div>

              <div className="form-group">
                <label htmlFor="newPassword">New Password</label>
                <input
                  id="newPassword"
                  type="password"
                  placeholder="Enter new password"
                  minLength={6}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  required
                />
              </div>

              <div className="form-group">
                <label htmlFor="confirmNewPassword">Confirm New Password</label>
                <input
                  id="confirmNewPassword"
                  type="password"
                  placeholder="Confirm new password"
                  minLength={6}
                  value={confirmNewPassword}
                  onChange={(e) => setConfirmNewPassword(e.target.value)}
                  required
                />
              </div>

              {passwordChangeError && (
                <p style={{ color: '#dc2626', fontSize: '14px', fontWeight: 500 }}>
                  {passwordChangeError}
                </p>
              )}

              <button
                type="submit"
                className="submit-button"
                disabled={submitting}
              >
                {submitting ? 'Updating Password...' : 'Update Password'}
              </button>
            </form>
          </section>
        </main>

        <footer className="auth-footer">
          © 2026 DuplicateSafe. All rights reserved.
        </footer>
      </div>
    )
  }

  if (user) {
    return <Dashboard user={user} onLogout={handleLogout} />
  }

  return (
    <div className="auth-page">
      {/* Header */}
      <header className="auth-header">
        <a
          href="/"
          className="brand"
          onClick={(e) => {
            e.preventDefault()
            navigate('/')
          }}
        >
          <span className="brand-icon">▤</span>
          <span>
            Duplicate<span className="brand-blue">Safe</span>
          </span>
        </a>

        <div className="header-link">
          {isSignUp
            ? 'Already have an account?'
            : "Don't have an account?"}

          <button
            className="text-button"
            onClick={() => {
              setIsSignUp(!isSignUp)
              setShowPassword(false)
              setAuthError('')
            }}
          >
            {isSignUp ? 'Sign In' : 'Sign Up'}
          </button>
        </div>
      </header>

      {/* Authentication Card */}
      <main className="auth-main">
        <section className="auth-card">
          <div className="auth-heading">
            <h1>{isSignUp ? 'Create Account' : 'Welcome Back'}</h1>
            <p>
              {isSignUp
                ? 'Create your account to get started'
                : 'Sign in to access your account'}
            </p>
          </div>
          <form className="auth-form" onSubmit={handleAuthSubmit}>
            {isSignUp && (
              <div className="form-group">
                <label htmlFor="name">Full Name</label>
                <input
                  id="name"
                  type="text"
                  placeholder="Enter your full name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                />
              </div>
            )}

            <div className="form-group">
              <label htmlFor="email">Email Address</label>
              <input
                id="email"
                type="email"
                placeholder="Enter your email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>

            <div className="form-group">
              <label htmlFor="password">Password</label>

              <div className="password-field">
                <input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  placeholder="Enter your password"
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />

                <button
                  type="button"
                  className="password-toggle"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={
                    showPassword ? 'Hide password' : 'Show password'
                  }
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
            </div>

            {isSignUp ? (
              <div className="form-group">
                <label htmlFor="confirmPassword">
                  Confirm Password
                </label>
                <input
                  id="confirmPassword"
                  type="password"
                  placeholder="Confirm your password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  required
                />
              </div>
            ) : (
              <div className="form-options">
                <label className="remember-me">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                  />
                  Remember me
                </label>

                <button
                  type="button"
                  className="text-button"
                  onClick={() =>
                    alert('Password recovery will be added later.')
                  }
                >
                  Forgot password?
                </button>
              </div>
            )}

            {authError && (
              <p style={{ color: '#dc2626', fontSize: '14px', fontWeight: 500 }}>
                {authError}
              </p>
            )}

            <button
              type="submit"
              className="submit-button"
              disabled={submitting}
            >
              {submitting
                ? isSignUp
                  ? 'Creating Account...'
                  : 'Signing In...'
                : isSignUp
                  ? 'Create Account'
                  : 'Sign In'}
            </button>
          </form>

          <div className="divider">
            <span></span>
            <p>or continue with</p>
            <span></span>
          </div>

          <div className="social-buttons">
            <button
              type="button"
              onClick={() => alert('Google login will be added later.')}
            >
              Google
            </button>

            <button
              type="button"
              onClick={() => alert('Microsoft login will be added later.')}
            >
              Microsoft
            </button>

            <button
              type="button"
              onClick={() => alert('GitHub login will be added later.')}
            >
              GitHub
            </button>
          </div>

          <p className="security-note">
            ♢ Your data is secure with us.
          </p>
        </section>
      </main>

      {/* Footer */}
      <footer className="auth-footer">
        © 2026 DuplicateSafe. All rights reserved.
      </footer>
    </div>
  )
}

export default App