"""Keep strict invoice validation while adapting the Developer API wire schema."""
import pytest

from hisaab_agent.documents import Invoice, invoice_response_config

def test_provider_schema_selection():
    types = pytest.importorskip('google.genai.types')
    dev = invoice_response_config(types, 'developer')
    assert dev.response_schema is None
    assert dev.response_json_schema['additionalProperties'] is False
    assert 'lines' in dev.response_json_schema['properties']
    vertex = invoice_response_config(types, 'vertex')
    assert vertex.response_json_schema is None
    assert vertex.response_schema is not None

def test_invoice_validation_still_rejects_unknown_fields():
    with pytest.raises(ValueError):
        Invoice.model_validate({'lines': [], 'uncertainties': [], 'unexpected': True})
