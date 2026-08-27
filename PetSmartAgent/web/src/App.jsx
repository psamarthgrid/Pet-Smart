import { useState, useEffect } from 'react'
import { api, getToken, clearToken } from './lib/api'
import Sidebar from './components/Sidebar'
import RightRail from './components/RightRail'
import LoginPage from './pages/LoginPage'
import ChatPage from './pages/ChatPage'
import SkillsPage from './pages/SkillsPage'
import WorkflowsPage from './pages/WorkflowsPage'
import PetsPage from './pages/PetsPage'
import SettingsPage from './pages/SettingsPage'
import './App.css'

export default function App() {
  // Chat is the landing page, and 'login' is deliberately not a page value.
  // It used to be the initial one, which meant a reload with a valid token
  // rendered no page at all: the !token guard below let it through, and
  // nothing matched page === 'login', so the main area came up blank. The
  // guard is the only thing that decides whether login is shown.
  const [page, setPage] = useState('chat')
  const [token, setToken] = useState(getToken())
  const [currentRunId, setCurrentRunId] = useState(null)
  const [pets, setPets] = useState([])
  const [selectedPetId, setSelectedPetId] = useState(null)
  // Bumped whenever something happens that the rail should re-read (a run
  // starts, a skill is taught mid-conversation). Keyed on, so the rail
  // remounts and refetches rather than needing its own polling.
  const [railVersion, setRailVersion] = useState(0)

  // One fetch for the household's pets, shared by the sidebar, the chat
  // header, the Pets page and the Skills page — each used to fetch its own.
  useEffect(() => {
    if (!token) return
    api
      .getHouseholdPets()
      .then((rows) => setPets(Array.isArray(rows) ? rows : []))
      .catch(() => setPets([]))
  }, [token])

  const handleLogin = (newToken) => {
    setToken(newToken)
    setPage('chat')
  }

  const handleLogout = () => {
    clearToken()
    setToken(null)
    setCurrentRunId(null)
    setPets([])
    setPage('chat')
  }

  const openPet = (petId) => {
    setSelectedPetId(petId)
    setPage('pets')
  }

  // Starting a run from outside the chat (a workflow card, the right rail) —
  // kick it off, then land the user in the conversation it created.
  const runGoal = async (goal) => {
    const started = await api.createRun(goal)
    setCurrentRunId(started.run_id)
    setRailVersion((v) => v + 1)
    setPage('chat')
  }

  if (!token) {
    return <LoginPage onLogin={handleLogin} />
  }

  return (
    <div className="app">
      <Sidebar page={page} onNavigate={setPage} pets={pets} onSelectPet={openPet} />

      {page === 'chat' && (
        <>
          <ChatPage
            token={token}
            currentRunId={currentRunId}
            onSelectRun={setCurrentRunId}
            pets={pets}
          />
          <RightRail key={railVersion} onNavigate={setPage} onRunGoal={runGoal} />
        </>
      )}

      {page === 'skills' && <SkillsPage pets={pets} />}
      {page === 'workflows' && <WorkflowsPage onRunGoal={runGoal} />}
      {page === 'pets' && (
        <PetsPage
          pets={pets}
          selectedPetId={selectedPetId}
          onSelectPet={setSelectedPetId}
          onNavigate={setPage}
        />
      )}
      {page === 'settings' && <SettingsPage onLogout={handleLogout} />}
    </div>
  )
}
