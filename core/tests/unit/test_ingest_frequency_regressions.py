"""Regression coverage for numeric VEP field normalization."""

import pytest
from coyote.application.ingest.json_resources import read_ingest_json
from coyote.application.ingest.parsers import _emulate_perl, _max_gnomad, _pick_af_fields
from coyote.contracts.schemas.dna import VariantsDoc
from coyote.domain.dna.variant_identity import build_simple_id_hash_from_simple_id
from coyote.domain.filter_profiles import GermlineSnvFiltersDoc, SnvFiltersDoc
from pydantic import ValidationError


def test_utf8_bom_json_resource_is_readable(tmp_path):
    """UTF-8 byte order marks do not invalidate otherwise valid JSON resources."""
    source = tmp_path / "synthetic.json"
    source.write_text('{"value": 0}', encoding="utf-8-sig")
    assert read_ingest_json(str(source), "Synthetic") == {"value": 0}


def test_gnomad_maximum_compares_numbers_not_text():
    """Scientific notation must be ordered numerically."""
    assert _max_gnomad("9e-5&0.1") == 0.1


def test_mixed_annotation_values_are_not_partially_coerced():
    """A mixed text annotation is preserved rather than raising during ingest."""
    payload = {"INFO": {"CSQ": [{"SCORE": "0.1&."}]}}
    assert _emulate_perl(payload)["INFO"]["CSQ"][0]["SCORE"] == "0.1&."


def test_numeric_annotation_maximum_still_accepts_integer_and_exponent_tokens():
    """Preserve established normalization of mixed numeric representations."""
    payload = {"INFO": {"CSQ": [{"SCORE": "0.1&1&9e-2"}]}}
    assert _emulate_perl(payload)["INFO"]["CSQ"][0]["SCORE"] == 1.0


def test_measured_zero_population_frequency_survives_normalization():
    """An explicitly measured zero does not become an absent frequency."""
    payload = {"ALT": "G", "INFO": {"CSQ": [{"gnomAD_AF": "0.0", "MAX_AF": "0.0"}]}}
    result = _pick_af_fields(_emulate_perl(payload))
    assert result["gnomad_frequency"] == 0.0
    assert result["gnomad_max"] == 0.0


def test_alt_specific_frequency_preserves_zero_and_absent_evidence():
    row = {"gnomAD_AF": ".", "gnomADg_AF": "9e-5&0.1", "ExAC_MAF": "G:0", "GMAF": "T:0.3"}
    assert _pick_af_fields({"ALT": "G", "INFO": {"CSQ": [row]}}) == {
        "gnomad_frequency": 0.1,
        "gnomad_max": None,
        "exac_frequency": 0.0,
        "thousandG_frequency": None,
    }


@pytest.mark.parametrize(
    "value, expected",
    [(".", None), (" ", None), (float("nan"), None), ("0", 0.0), ("9e-5", 0.00009)],
)
def test_variant_persisted_numeric_fields(value, expected):
    names = ("QUAL", "gnomad_frequency", "gnomad_max", "exac_frequency", "thousandG_frequency")
    record = dict(
        SAMPLE_ID="sample",
        CHROM="1",
        POS=4,
        REF="A",
        ALT="G",
        ID=".",
        simple_id="1_4_A_G",
        simple_id_hash=build_simple_id_hash_from_simple_id("1_4_A_G"),
        INFO={"selected_CSQ": {}, "selected_CSQ_criteria": "synthetic"},
    )
    variant = VariantsDoc.model_validate({**record, **dict.fromkeys(names, value)})
    assert all(getattr(variant, name) == expected for name in names)
    with pytest.raises(ValidationError):
        VariantsDoc.model_validate({**record, "QUAL": "invalid"})


def test_control_and_population_filter_cutoffs_preserve_legacy_units():
    somatic = SnvFiltersDoc(max_control_freq=1, max_popfreq=2.5)
    assert (somatic.max_control_freq, somatic.max_popfreq) == (1, 2.5)
    assert GermlineSnvFiltersDoc(max_popfreq=1).max_popfreq == 1
    for invalid in (-1, float("inf"), float("nan")):
        with pytest.raises(ValidationError):
            SnvFiltersDoc(max_control_freq=invalid)
