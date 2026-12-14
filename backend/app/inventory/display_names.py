"""Shared transaction-level alias validation and persistence for asset names.

The Operations API and the Assistant action executor both call
``save_display_name`` inside the persistence transaction they already own.
The cached catalog supplies the current identity and editability decision;
the repository writes the alias and increments its revision atomically. A
``None`` result means the UUID has no current inventory entry, ``False`` means
the entry is not eligible for editing or its revision is stale, and a returned
``DisplayName`` is the accepted value plus the next revision. Validation
exceptions are raised by the Pydantic request model before the write.
"""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DisplayName(BaseModel):
    """Validated alias update submitted by an operator or approved action.

    ``alias`` is a printable label of at most 80 characters, or ``None`` to
    clear the override. ``revision`` is the caller's nonnegative current
    version and prevents overwriting a newer edit.
    """

    model_config = ConfigDict(extra="forbid", strict=True)
    alias: str | None = Field(max_length=80)
    revision: int = Field(ge=0, lt=2**53)

    @field_validator("alias")
    @classmethod
    def printable(cls, value):
        """Trim a usable alias; reject blank or non-printable text."""
        if value is None:
            return None
        if not value.strip() or not value.isprintable():
            raise ValueError("Invalid display name")
        return value.strip()


def save_display_name(repo, catalog, asset_id, update: DisplayName):
    """Apply an alias only to the same editable identity at the expected revision.

    The caller must own an open repository transaction; this helper does not
    begin, commit, or roll back one. ``None`` means the asset ID is absent from
    the transaction's cached catalog. ``False`` means the current entry is
    not editable (for example, identity evidence is ambiguous or address-only)
    or ``update.revision`` no longer matches the current revision. Both are
    conflict outcomes and cause the Operations endpoint to return HTTP 409;
    the Assistant reports the same conflict through a failed proposal. A
    returned ``DisplayName`` means the repository write was issued, preserving
    the supplied alias (including ``None`` for reset), at revision + 1.

    ``repo.set_display_name`` stores the alias and increments its revision.
    This function deliberately does not catch repository failures: the owning
    transaction/API layer handles rollback and persistence errors.
    """
    entry = repo.cached(catalog).get(asset_id)
    if not entry:
        return None
    if not entry.preview["editable"] or update.revision != entry.preview["revision"]:
        return False
    repo.set_display_name(entry.subject, update.alias, update.revision)
    return DisplayName(alias=update.alias, revision=update.revision + 1)
