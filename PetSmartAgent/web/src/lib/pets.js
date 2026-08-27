// Shared pet presentation helpers. The sidebar's avatar chips and the Pets
// page's switcher render the same pet the same way, so the tint and icon
// choice live here rather than being decided twice.

// The mock cycles three tints across the household's pets (#ch13b's "Your
// pets" block: Bella warm-yellow, Max warm-red, Cleo sage). Indexing keeps a
// given pet the same color everywhere it appears, which is what makes the
// chips readable as identity rather than decoration.
const TINTS = 3

export function petTintIndex(index) {
  return (index % TINTS) + 1
}

/** Cats get the cat glyph, everything else the dog glyph — the mock only ever
 * shows those two. `species` is free text in public.pets, so match loosely
 * rather than on an exact enum that isn't one. */
export function isCat(pet) {
  return /cat|feline/i.test(pet?.species || '')
}

/** "Beagle · 4 yrs · 12.5 kg", skipping whatever isn't on file yet. A pet with
 * an empty profile shows nothing rather than a row of dashes. */
export function petSubtitle(pet) {
  if (!pet) return ''
  const bits = []
  if (pet.breed) bits.push(pet.breed)
  const age = petAge(pet.dob)
  if (age) bits.push(age)
  if (pet.weight_kg) bits.push(`${pet.weight_kg} kg`)
  return bits.join(' · ')
}

export function petAge(dob) {
  if (!dob) return ''
  const born = new Date(dob)
  if (Number.isNaN(born.getTime())) return ''
  const months = Math.floor((Date.now() - born.getTime()) / (1000 * 60 * 60 * 24 * 30.44))
  if (months < 1) return 'newborn'
  if (months < 24) return `${months} mo`
  return `${Math.floor(months / 12)} yrs`
}
