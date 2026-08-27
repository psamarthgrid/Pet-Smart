import { PawPrint, MessageCircle, Sparkles, Workflow, Settings, Dog, Cat } from 'lucide-react'
import { petTintIndex, isCat } from '../lib/pets'
import './Sidebar.css'

// Ported from the requirement document's mock (#ch13b, "On the web") — the
// five nav rows, their icons, and their order are the mock's, not a
// rearrangement of the old tab bar. History, Policy and Audit aren't missing:
// History is the conversation list inside Chat, and Policy and Audit are tabs
// inside Settings.
const NAV = [
  { key: 'chat', label: 'Chat', Icon: MessageCircle },
  { key: 'skills', label: 'Skills', Icon: Sparkles },
  { key: 'workflows', label: 'Workflows', Icon: Workflow },
  { key: 'pets', label: 'Pets', Icon: PawPrint },
  { key: 'settings', label: 'Settings', Icon: Settings }
]

export default function Sidebar({ page, onNavigate, pets, onSelectPet }) {
  return (
    <nav className="sidebar">
      <div className="sidebar-brand">
        <span className="sidebar-logo">
          <PawPrint size={19} />
        </span>
        <span className="sidebar-wordmark">Pet Family</span>
      </div>

      {NAV.map(({ key, label, Icon }) => (
        <button
          key={key}
          className={`sidebar-nav-item ${page === key ? 'active' : ''}`}
          onClick={() => onNavigate(key)}
          aria-current={page === key ? 'page' : undefined}
        >
          <Icon size={19} />
          <span className="nav-label">{label}</span>
        </button>
      ))}

      {/* Real pets from the household, not the mock's three hardcoded names.
          An empty household simply renders no block rather than an empty
          heading. */}
      {pets.length > 0 && (
        <div className="sidebar-pets">
          <div className="sidebar-pets-title">Your pets</div>
          <div className="sidebar-pets-row">
            {pets.map((pet, i) => (
              <button
                key={pet.pet_id}
                className="pet-chip"
                onClick={() => onSelectPet(pet.pet_id)}
                title={`Open ${pet.name}'s profile`}
              >
                <span className={`pet-avatar tint-${petTintIndex(i)}`}>
                  {isCat(pet) ? <Cat size={22} /> : <Dog size={22} />}
                </span>
                <span className="pet-chip-name">{pet.name}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </nav>
  )
}
