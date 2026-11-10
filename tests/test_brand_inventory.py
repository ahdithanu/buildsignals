from app.schemas.brand import BrandDefinition
from app.services.brand_intelligence import load_brand_catalog
from scripts.brand_inventory import summarize


def test_inventory_counts_filings_not_alias_hits_or_stores():
    brand = BrandDefinition(key="walmart", name="Walmart", aliases=[{"alias": "Walmart"}, {"alias": "Wal-Mart"}])
    row = {"project_name": "Walmart", "description": "Walmart remodel", "address": "1 Main St",
           "city": "Mesa", "state": "AZ", "source_key": "test", "latitude": 33, "longitude": -112}
    result = summarize([row, row], [brand])
    assert result["unique_filings_with_mentions"] == 2
    assert result["rows"][0]["filing_records"] == 2
    assert result["rows"][0]["distinct_address_keys"] == 1


def test_target_generic_words_do_not_count_as_brand():
    brand = BrandDefinition(key="target", name="Target", aliases=[{
        "alias": "Target", "requires_context": True, "minimum_field_matches": 2,
        "context_terms": ["store", "retail"],
    }])
    assert summarize([{"description": "target completion date"}], [brand])["brands_found"] == 0
    assert summarize([{"project_name": "Target", "description": "Target retail remodel"}], [brand])["brands_found"] == 1


def test_bjs_wholesale_fueling_is_recognized_without_matching_restaurant():
    brand = next(b for b in load_brand_catalog() if b.key == "bjs_wholesale")
    rows = [{"project_name": "BJ's Wholesale and Fueling"},
            {"project_name": "BJs Wholesale and Fueling"},
            {"project_name": "BJ's Restaurant & Brewhouse"}]
    report = summarize(rows, [brand])
    assert report["brands_found"] == 1
    assert report["unique_filings_with_mentions"] == 2
