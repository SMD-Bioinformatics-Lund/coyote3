# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""One missing Overview value supplied against the sample revision shown to the user."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from coyote.config.constants import normalize_platform, normalize_read_mode

_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]


class SampleMetadataCompletion(BaseModel):
    """Fill a sample or specimen field. Purity is a fraction between zero and one."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    expected_version: int = Field(ge=1)
    section: Literal["sample", "case", "control"]
    field: Literal[
        "platform",
        "read_mode",
        "pipeline",
        "pipeline_version",
        "id",
        "clarity_id",
        "clarity_pool_id",
        "sequencing_run",
        "reads",
        "bam",
        "bai",
        "ffpe",
        "purity",
    ]
    value: _Text | int | float | bool | list[_Text]

    @model_validator(mode="after")
    def validate_cell(self) -> "SampleMetadataCompletion":
        """Reject invalid section/field combinations and ambiguous specimen measurements."""
        sample_field = self.field in {"platform", "read_mode", "pipeline", "pipeline_version"}
        if (self.section == "sample") != sample_field:
            raise ValueError("Field is not available in this section")
        value = self.value
        if self.field == "ffpe":
            if type(value) is not bool:
                raise ValueError("FFPE requires a boolean")
        elif self.field == "reads":
            if type(value) is not int or not 0 <= value <= 2**63 - 1:
                raise ValueError("Reads requires a nonnegative 64-bit integer")
        elif self.field == "purity":
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not 0 <= value <= 1
            ):
                raise ValueError("Supply purity as a fraction from zero to one")
        elif self.field == "sequencing_run" and isinstance(value, list):
            if not value:
                raise ValueError("Supply at least one sequencing run")
        elif not isinstance(value, str):
            raise ValueError("Supply a nonempty string")
        elif self.field == "platform":
            self.value = normalize_platform(value) or value
        elif self.field == "read_mode":
            self.value = normalize_read_mode(value) or value
        return self
