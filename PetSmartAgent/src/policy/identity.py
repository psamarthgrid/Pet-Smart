class IdentityScope:
    """The inner loop's side of 'never skip an identity check' (Pet Family
    Docs/inner-loop/05). Built once per run from whatever the Context stage
    resolved (the household and its actual pets), then checked before every
    tool call in Act — so a planning bug or a hallucinated pet_id can't leak
    another household's data through this run.

    This is a guard against *this run's own mistakes*, not a substitute for
    real authentication/authorization (there's no login system in front of
    any of this yet) — the outer loop owns that boundary once it exists.
    """

    def __init__(self, household_id: str, pet_ids: list[str]):
        self.household_id = household_id
        self.pet_ids = set(pet_ids)

    def check(self, *, household_id: str | None = None, pet_id: str | None = None) -> None:
        if household_id is not None and household_id != self.household_id:
            raise PermissionError(
                f"Refusing tool call for household_id={household_id!r} — this run is scoped to {self.household_id!r}"
            )
        if pet_id is not None and pet_id not in self.pet_ids:
            raise PermissionError(f"Refusing tool call for pet_id={pet_id!r} — not one of this run's household's pets")
