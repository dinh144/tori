from tori.catalogue import estimated_weights


def test_reviewed_comparisons_use_sourced_grams_and_round_to_a_whole_gram() -> None:
    estimates = estimated_weights()
    assert {slug: estimate.grams for slug, estimate in estimates.items()} == {
        "giant-escape-disc-2": 12_991,
        "giant-relay-mips": 363,
        "giant-talon-20-lite": 11_990,
        "liv-rev-mips": 317,
    }
    escape = estimates["giant-escape-disc-2"]
    assert escape.source_name == "Trek FX 2 Gen 4"
    assert escape.source_url.host == "www.trekbikes.com"
