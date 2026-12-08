from dynadjustplugin.models import ReferenceFrameName


def test_reference_frame_names_preserve_external_spellings():
    assert ReferenceFrameName.ETRS89_NOR == "ETRS89-NOR"
    assert ReferenceFrameName.WGS84_G730 == "WGS84 (G730)"
    assert ReferenceFrameName.WGS84_G730_ALIAS == "WGS 84 (G730)"
    assert ReferenceFrameName.SIRGAS_1995_ALIAS2 == "SIRGAS 1995"
    assert ReferenceFrameName.WGS84_G730 != ReferenceFrameName.WGS84_G730_ALIAS
