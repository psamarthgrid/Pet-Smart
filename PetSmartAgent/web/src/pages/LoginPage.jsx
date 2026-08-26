import { useState } from 'react'
import { api, setToken, setHouseholdId, setEmail } from '../lib/api'
import './LoginPage.css'

export default function LoginPage({ onLogin }) {
  const [isSignUp, setIsSignUp] = useState(false)
  const [email, setEmailVal] = useState('demo@example.com')
  const [password, setPassword] = useState('DemoPass123!')
  const [name, setName] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)

    try {
      let result
      if (isSignUp) {
        result = await api.signup(email, password, name)
        // After signup, log in
        result = await api.login(email, password)
      } else {
        result = await api.login(email, password)
      }

      setToken(result.access_token)
      setHouseholdId(result.household_id)
      setEmail(email)
      onLogin(result.access_token, email)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-container">
      <div className="login-card">
        <h1 className="login-logo">PetSmart</h1>
        <p className="login-tagline">Your Pet Family Agent</p>

        <form onSubmit={handleSubmit} className="login-form">
          <h2>{isSignUp ? 'Sign Up' : 'Login'}</h2>

          <div className="form-group">
            <label htmlFor="email">Email</label>
            <input
              id="email"
              type="email"
              value={email}
              onChange={(e) => setEmailVal(e.target.value)}
              required
              placeholder="you@example.com"
            />
          </div>

          <div className="form-group">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              placeholder="••••••••"
            />
          </div>

          {isSignUp && (
            <div className="form-group">
              <label htmlFor="name">Name (optional)</label>
              <input
                id="name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Your name"
              />
            </div>
          )}

          {error && <div className="error-message">{error}</div>}

          <button type="submit" className="submit-btn" disabled={loading}>
            {loading ? 'Loading...' : isSignUp ? 'Sign Up' : 'Login'}
          </button>
        </form>

        <div className="toggle-auth">
          <p>
            {isSignUp ? 'Already have an account?' : "Don't have an account?"}
            <button
              type="button"
              onClick={() => {
                setIsSignUp(!isSignUp)
                setError('')
              }}
              className="toggle-btn"
            >
              {isSignUp ? 'Login' : 'Sign Up'}
            </button>
          </p>
        </div>

        <div className="demo-note">
          <p>Demo credentials: demo@example.com / DemoPass123!</p>
        </div>
      </div>
    </div>
  )
}
