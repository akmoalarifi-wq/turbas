"""Sanity checks on the starting catalog, so a bad edit can't ship."""
import re

from app import catalog_data as D


def test_vehicle_catalog():
    ar = [b[0] for b in D.VEHICLES]
    en = [b[1] for b in D.VEHICLES]
    assert len(ar) == len(set(ar)) and len(en) == len(set(en)), "duplicate make"
    assert len(D.VEHICLES) >= 34
    for b_ar, b_en, models in D.VEHICLES:
        assert models, b_en
        names = [m[1] for m in models]
        assert len(names) == len(set(names)), f"duplicate model in {b_en}"
        for m_ar, m_en, gens in models:
            assert m_ar.strip() and m_en.strip()
            prev_end = None
            for y1, y2 in gens:
                assert 1990 <= y1 <= y2 <= 2027, (b_en, m_en, y1, y2)
                if prev_end is not None:
                    assert y1 > prev_end, f"overlap in {b_en} {m_en}"  # a gap is fine: some models paused
                prev_end = y2


def test_categories_and_services():
    roots = [c[0] for c in D.CATEGORIES]
    leaves = [l[0] for c in D.CATEGORIES for l in c[3]]
    slugs = roots + leaves
    assert len(slugs) == len(set(slugs)), "duplicate category slug"
    names = [s[1] for s in D.SERVICES]
    assert len(names) == len(set(names)), "duplicate service"
    for leaf, *_ in D.SERVICES:
        assert leaf in leaves, f"service under unknown category {leaf}"
    used = {s[0] for s in D.SERVICES}
    assert set(leaves) <= used, f"empty categories: {set(leaves) - used}"
    for name, _ in D.DEFAULT_REWARDS:
        assert name in names


def test_reference_lists():
    for lst in (D.TIRE_BRANDS, D.BATTERY_BRANDS, D.OIL_BRANDS, D.OIL_VISCOSITIES, D.TIRE_SIZES, D.BATTERY_AH):
        assert len(lst) == len(set(lst))
    assert all(re.fullmatch(r"\d{3}/\d{2}R\d{2}", t) for t in D.TIRE_SIZES)
    assert all(re.fullmatch(r"\d{1,2}W-\d{1,2}", v) for v in D.OIL_VISCOSITIES)
    assert D.BATTERY_AH == sorted(D.BATTERY_AH)
