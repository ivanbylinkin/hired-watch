"""Persist a user's editable profile settings — logic from PUT /api/profile.

Field caps (criteria, effort_prompt, searches count) are enforced by the
route's pydantic request model before a SaveProfileCommand is ever built;
this use case just forwards the already-shaped fields dict to the repo, same
as app.save_profile did with db.save_profile.
"""
from ..domain.repositories import ProfileRepo
from ._dto import SaveProfileCommand, SaveProfileResult


class SaveProfile:
    def __init__(self, profiles: ProfileRepo):
        self._profiles = profiles

    def execute(self, cmd: SaveProfileCommand) -> SaveProfileResult:
        self._profiles.save_profile(cmd.user_id, cmd.fields)
        return SaveProfileResult(ok=True)
