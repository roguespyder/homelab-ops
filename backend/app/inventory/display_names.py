"""Transaction-level display metadata edits shared by inventory and the Assistant."""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DisplayName(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    alias: str | None = Field(max_length=80)
    revision: int = Field(ge=0, lt=2**53)

    @field_validator("alias")
    @classmethod
    def printable(cls, value):
        if value is None:
            return None
        if not value.strip() or not value.isprintable():
            raise ValueError("Invalid display name")
        return value.strip()


def save_display_name(repo, catalog, asset_id, update: DisplayName):
    """Compare and write under the caller's transaction."""
    entry = repo.cached(catalog).get(asset_id)
    if not entry:
        return None
    if not entry.preview["editable"] or update.revision != entry.preview["revision"]:
        return False
    repo.set_display_name(entry.subject, update.alias, update.revision)
    return DisplayName(alias=update.alias, revision=update.revision + 1)
