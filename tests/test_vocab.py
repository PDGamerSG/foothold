from foothold import schema, vocab


def test_every_attack_relationship_has_wording_in_every_table():
    for table in (vocab.VIEW_VERB, vocab.SARIF_VERB, vocab.CLI_VERB):
        assert set(schema.ATTACK_RELATIONSHIPS) <= set(table)


def test_every_layer_has_a_position():
    assert set(vocab.LAYER_OF.values()) <= set(vocab.LAYER_ORDER)


def test_unknown_relationship_falls_back_to_readable_text():
    assert vocab.verb(vocab.VIEW_VERB, "SOME_NEW_EDGE") == "some new edge"
