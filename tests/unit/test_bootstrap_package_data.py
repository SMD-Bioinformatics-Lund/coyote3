"""Check that the application owns installation data separately from the SDK."""

import json

from coyote_demo.resources import DEMO_CENTER


def test_demo_rules_have_current_facts_valid_hashes_and_passing_embedded_cases():
    """Both demo analytes exercise language-based reporting without obsolete bindings."""
    from coyote.application.reporting.clinical_rules.validation import (
        content_hash,
        validate_rule_set,
    )
    from coyote.contracts.schemas.clinical_rules import ClinicalRuleSetDoc

    path = DEMO_CENTER / "clinical_rule_sets.json"
    for raw in json.loads(path.read_text()):
        document = ClinicalRuleSetDoc.model_validate(raw)
        assert document.test_cases
        assert document.content_hash == content_hash(document)
        assert validate_rule_set(document).valid
        assert "clinical_rule_set_id" not in json.dumps(raw)
