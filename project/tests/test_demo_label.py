from app.modules.legal_info.schemas import LegalPassage

def test_demo_field_default_false():
    p = LegalPassage(
        source_id="00000000-0000-0000-0000-000000000000",
        chunk_id="00000000-0000-0000-0000-000000000000",
        title="Some law",
        citation="Some citation",
        source_url="https://example.com",
        language="en",
        version="v1",
        verified_at="2026-11-28T00:00:00+00:00",
        passage="text",
        relevance_score=0.5,
    )
    assert p.demo is False
