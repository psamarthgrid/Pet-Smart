import { useState, useEffect } from 'react'
import { getToken, clearToken, getEmail } from './lib/api'
import LoginPage from './pages/LoginPage'
import ChatPage from './pages/ChatPage'
import HistoryPage from './pages/HistoryPage'
import PolicyPage from './pages/PolicyPage'
import SkillsPage from './pages/SkillsPage'
import AuditPage from './pages/AuditPage'
import './App.css'

export default function App() {
  const [page, setPage] = useState('login')
  const [token, setToken] = useState(getToken())
  const [email, setEmail] = useState(getEmail())
  const [currentRunId, setCurrentRunId] = useState(null)

  useEffect(() => {
    if (!token) {
      setPage('login')
    }
  }, [token])

  const handleLogin = (newToken, newEmail) => {
    setToken(newToken)
    setEmail(newEmail)
    setPage('chat')
  }

  const handleLogout = () => {
    clearToken()
    setToken(null)
    setEmail(null)
    setCurrentRunId(null)
    setPage('login')
  }

  if (!token) {
    return <LoginPage onLogin={handleLogin} />
  }

  return (
    <div className="app">
      <header className="app-header">
        <div className="header-left">
          <h1 className="logo">PetSmart</h1>
          <nav className="nav">
            <button
              className={`nav-btn ${page === 'chat' ? 'active' : ''}`}
              onClick={() => setPage('chat')}
            >
              Chat
            </button>
            <button
              className={`nav-btn ${page === 'history' ? 'active' : ''}`}
              onClick={() => setPage('history')}
            >
              History
            </button>
            <button
              className={`nav-btn ${page === 'policy' ? 'active' : ''}`}
              onClick={() => setPage('policy')}
            >
              Policy
            </button>
            <button
              className={`nav-btn ${page === 'skills' ? 'active' : ''}`}
              onClick={() => setPage('skills')}
            >
              Skills
            </button>
            <button
              className={`nav-btn ${page === 'audit' ? 'active' : ''}`}
              onClick={() => setPage('audit')}
            >
              Audit
            </button>
          </nav>
        </div>
        <div className="header-right">
          <span className="email">{email}</span>
          <button className="logout-btn" onClick={handleLogout}>
            Logout
          </button>
        </div>
      </header>

      <main className="app-main">
        {page === 'chat' && (
          <ChatPage token={token} currentRunId={currentRunId} onSelectRun={setCurrentRunId} />
        )}
        {page === 'history' && <HistoryPage token={token} onSelectRun={(id) => { setCurrentRunId(id); setPage('chat') }} />}
        {page === 'policy' && <PolicyPage />}
        {page === 'skills' && <SkillsPage />}
        {page === 'audit' && <AuditPage />}
      </main>
    </div>
  )
}
