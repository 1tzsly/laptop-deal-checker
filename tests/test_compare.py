from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from src.clean.pipeline import CleanResult
from src.compare.adjust import adjustment
from src.compare.matching import MatchLevel, UsedAd, used_market
from src.compare.reference import NewPrice, NewPriceTable, PartsPriceTable, ReferenceDataError
from src.compare.stats import percentile, price_stats
from src.compare.verdict import Report, Verdict, judge
from src.config import NEW_PRICES_CSV, RAM_SSD_CSV, Settings, load_settings
from src.extract.cpu import cpu_family
from src.models import CleanAd, LaptopSpecs, SellerType

KATANA = LaptopSpecs(
    brand="MSI", model="MSI Katana 15", cpu="Intel Core i7-12650H", gpu="RTX 4060",
    ram_gb=16, storage_gb=512, storage_type="ssd", condition="very_good",
)  # fmt: skip


def clean(price: int, specs: LaptopSpecs = KATANA, ad_id: str = "asked", seller: str = "private") -> CleanAd:
    return CleanAd(ad_id, "PC", price, "Rabat", "2026-12-01", SellerType(seller), specs, f"fp-{ad_id}")


@pytest.fixture
def market(parts: PartsPriceTable, settings: Settings) -> list[UsedAd]:
    ads = [clean(p, ad_id=str(p), seller="shop" if p == 9000 else "private") for p in (8000, 8500, 9000, 9500, 10000)]
    return used_market(ads, parts, settings)


NO_NEW_PRICES = NewPriceTable([])


# --- statistics


def test_quartiles_interpolate_between_ranks() -> None:
    stats = price_stats([1, 2, 3, 4])
    assert (stats.count, stats.q1, stats.median, stats.q3, stats.iqr) == (4, 1.75, 2.5, 3.25, 1.5)
    assert price_stats([5]) == price_stats([5])
    assert percentile([10, 20, 30, 40, 50], 0.25) == 20
    with pytest.raises(ValueError, match="empty"):
        percentile([], 0.5)


# --- RAM and storage adjustment


@pytest.mark.parametrize(
    ("ram", "storage", "kind", "ram_dh", "storage_dh"),
    [
        (16, 512, "ssd", 0, 0),
        (32, 512, "ssd", -1200, 0),  # a second 16 GB module, cheaper than a 32 GB one
        (8, 512, "ssd", 600, 0),
        (24, 512, "ssd", -600, 0),
        (16, 1024, "ssd", 0, -500),
        (16, 256, "ssd+hdd", 0, 300),
        (16, 1024, "hdd", 0, 650),  # no SSD: the whole 512 GB drive has to be bought
        ("unknown", 512, "ssd", 0, 0),
        (16, 1024, "unknown", 0, 0),
        (96, 512, "ssd", 0, 0),  # the shops list no such size
    ],
)
def test_adjustment(
    ram: int, storage: int, kind: str, ram_dh: int, storage_dh: int,
    parts: PartsPriceTable, settings: Settings,
) -> None:  # fmt: skip
    specs = replace(KATANA, ram_gb=ram, storage_gb=storage, storage_type=kind)
    change = adjustment(specs, parts, settings)
    assert (change.ram_dh, change.storage_dh) == (ram_dh, storage_dh)


def test_unadjustable_specs_are_explained(parts: PartsPriceTable, settings: Settings) -> None:
    notes = adjustment(LaptopSpecs(), parts, settings).notes
    assert len(notes) == 2


def test_adjustment_is_capped_at_the_shop_upgrade_cost(settings: Settings) -> None:
    # 32 GB kits are overpriced here, but a second 16 GB module costs only 1000.
    pricey = PartsPriceTable({"ram": {16: 1000, 32: 5000}, "ssd": {512: 650}})
    assert adjustment(replace(KATANA, ram_gb=32), pricey, settings).ram_dh == -1000


# --- matching


def test_broken_laptops_do_not_lower_the_price_of_working_ones(
    market: list[UsedAd], parts: PartsPriceTable, settings: Settings
) -> None:
    broken = replace(KATANA, condition="damaged")
    broken_ads = [clean(p, broken, f"broken-{p}") for p in (2000, 2500, 3000, 3500)]
    with_broken = [*market, *used_market(broken_ads, parts, settings)]
    assert judge(clean(7000), with_broken, parts, NO_NEW_PRICES, settings).verdict == Verdict.GOOD_DEAL
    # The same holds one level wider, where the condition is not part of the key.
    other_model = clean(7000, replace(KATANA, model="unknown"))
    report = judge(other_model, with_broken, parts, NO_NEW_PRICES, settings)
    assert (report.match.level, report.match.counts[1]) == (MatchLevel.GPU_CPU, (MatchLevel.GPU_CPU, 5))


def test_new_and_sealed_ads_stay_out_of_the_used_market(
    cleaned: CleanResult, parts: PartsPriceTable, settings: Settings
) -> None:
    ids = {used.ad.id for used in used_market(cleaned.accepted, parts, settings)}
    assert "1201" in {ad.id for ad in cleaned.accepted}
    assert "1201" not in ids
    assert "1002" in ids  # used, sold by a shop


def judged(cleaned: CleanResult, ad_id: str, parts: PartsPriceTable, prices: NewPriceTable, settings: Settings) -> Report:
    ad = next(ad for ad in cleaned.accepted if ad.id == ad_id)
    return judge(ad, used_market(cleaned.accepted, parts, settings), parts, prices, settings)


def test_exact_match_on_the_fixture_pages(
    cleaned: CleanResult, parts: PartsPriceTable, new_prices: NewPriceTable, settings: Settings
) -> None:
    report = judged(cleaned, "1310", parts, new_prices, settings)
    assert report.match.level == MatchLevel.EXACT
    assert sorted(u.adjusted_price for u in report.match.ads) == [8600, 8800, 9000, 9100, 9200]
    assert report.stats is not None
    assert (report.stats.count, report.stats.median) == (5, 9000)
    assert (report.seller_count(SellerType.SHOP), report.seller_count(SellerType.PRIVATE)) == (2, 3)
    assert report.new_price is not None
    assert (report.new_price.median_dh, report.new_price.last_date) == (13500, "2026-12-10")
    assert report.verdict == Verdict.GOOD_DEAL


def test_an_ad_is_not_compared_with_itself(
    cleaned: CleanResult, parts: PartsPriceTable, new_prices: NewPriceTable, settings: Settings
) -> None:
    report = judged(cleaned, "1310", parts, new_prices, settings)
    assert "1310" not in {used.ad.id for used in report.match.ads}


def test_widens_to_gpu_and_cpu_then_gives_up(
    cleaned: CleanResult, parts: PartsPriceTable, settings: Settings
) -> None:
    market = used_market(cleaned.accepted, parts, settings)
    specs = replace(KATANA, model="HP Victus 15", cpu="Intel Core i5-11400H", gpu="RTX 3050")
    wide = judge(clean(6000, specs), market, parts, NO_NEW_PRICES, settings)
    assert wide.match.level == MatchLevel.GPU_CPU
    assert dict(wide.match.counts) == {
        MatchLevel.EXACT: 0, MatchLevel.GPU_CPU: 5, MatchLevel.FAMILY: 5,
    }  # fmt: skip
    assert not wide.rough
    assert wide.stats is not None

    lonely = judge(clean(6000, replace(specs, gpu="RTX 4090")), market, parts, NO_NEW_PRICES, settings)
    assert lonely.verdict == Verdict.NOT_ENOUGH_DATA
    assert lonely.match.level == MatchLevel.NONE


@pytest.mark.parametrize("change", [{"gpu": "unknown"}, {"cpu": "unknown"}, {"cpu": "Intel Core i7"}])
def test_incomplete_chips_are_never_matched(
    change: dict[str, str], parts: PartsPriceTable, settings: Settings
) -> None:
    specs = replace(KATANA, **change)  # type: ignore[arg-type]
    market = used_market([clean(9000, specs, str(i)) for i in range(9)], parts, settings)
    assert judge(clean(9000, specs), market, parts, NO_NEW_PRICES, settings).match.level == MatchLevel.NONE


def test_worn_laptops_do_not_set_the_exact_price_of_sound_ones(
    market: list[UsedAd], parts: PartsPriceTable, settings: Settings
) -> None:
    worn = replace(KATANA, condition="fair")
    report = judge(clean(8000, worn), market, parts, NO_NEW_PRICES, settings)
    assert report.match.level == MatchLevel.GPU_CPU
    assert any("condition" in warning for warning in report.warnings)


def family_market(parts: PartsPriceTable, settings: Settings, cpus: list[str]) -> list[UsedAd]:
    ads = [
        clean(8000 + 500 * n, replace(KATANA, model="unknown", cpu=cpu), str(n))
        for n, cpu in enumerate(cpus)
    ]
    return used_market(ads, parts, settings)


SAME_FAMILY = [
    "Intel Core i7-12700H", "Intel Core i7-12700H", "Intel Core i7-12800H",
    "Intel Core i7-1255U", "Intel Core i7 gen 12",
]  # fmt: skip


def test_falls_back_to_the_cpu_family_and_calls_it_rough(
    parts: PartsPriceTable, settings: Settings
) -> None:
    market = family_market(parts, settings, SAME_FAMILY)
    report = judge(clean(8000), market, parts, NO_NEW_PRICES, settings)
    assert report.match.level == MatchLevel.FAMILY
    assert report.match.counts[-1] == (MatchLevel.FAMILY, 5)
    assert (report.verdict, report.rough) == (Verdict.GOOD_DEAL, True)
    assert any(w.startswith("Rough verdict") for w in report.warnings)


def test_four_family_ads_are_still_not_enough(parts: PartsPriceTable, settings: Settings) -> None:
    others = ["Intel Core i7-11800H", "Intel Core i5-12500H", "Intel Core i7", "AMD Ryzen 7 7735HS"]
    market = family_market(parts, settings, SAME_FAMILY[:4] + others)
    report = judge(clean(8000), market, parts, NO_NEW_PRICES, settings)
    assert (report.match.level, report.verdict, report.rough) == (
        MatchLevel.NONE, Verdict.NOT_ENOUGH_DATA, False,
    )  # fmt: skip


@pytest.mark.parametrize(("price", "new"), [(9000, 9000), (9000, 10000)])
def test_a_verdict_set_by_the_new_price_is_not_rough(
    price: int, new: int, parts: PartsPriceTable, settings: Settings
) -> None:
    market = family_market(parts, settings, SAME_FAMILY)
    assert not judge(clean(price), market, parts, new_at(new), settings).rough


@pytest.mark.parametrize(
    ("cpu", "family"),
    [
        ("Intel Core i7-12650H", "Intel Core i7 gen 12"),
        ("Intel Core i7-9750H", "Intel Core i7 gen 9"),
        ("Intel Core i5-1135G7", "Intel Core i5 gen 11"),
        ("Intel Core i7 gen 13", "Intel Core i7 gen 13"),
        ("Intel Core i7", None),
        ("Intel Core Ultra 7 155H", "Intel Core Ultra 7 series 1"),
        ("Intel Core 7 240H", "Intel Core 7 series 2"),
        ("AMD Ryzen 7 7735HS", "AMD Ryzen 7 7000 series"),
        ("AMD Ryzen 7 260", "AMD Ryzen 7 200 series"),
        ("AMD Ryzen AI 9 HX 375", "AMD Ryzen AI 9 300 series"),
        ("AMD Ryzen 7", None),
        ("unknown", None),
    ],
)
def test_cpu_family(cpu: str, family: str | None) -> None:
    assert cpu_family(cpu) == family


# --- verdicts (market: 8000 8500 9000 9500 10000, so Q1 = 8500 and Q3 = 9500)


@pytest.mark.parametrize(
    ("price", "verdict"),
    [(8499, Verdict.GOOD_DEAL), (8500, Verdict.FAIR), (9500, Verdict.FAIR), (9501, Verdict.OVERPRICED)],
)
def test_quartile_boundaries(
    price: int, verdict: Verdict, market: list[UsedAd], parts: PartsPriceTable, settings: Settings
) -> None:
    assert judge(clean(price), market, parts, NO_NEW_PRICES, settings).verdict == verdict


def test_extra_ram_is_credited_before_judging(
    market: list[UsedAd], parts: PartsPriceTable, settings: Settings
) -> None:
    report = judge(clean(9600, replace(KATANA, ram_gb=32)), market, parts, NO_NEW_PRICES, settings)
    assert (report.adjusted_price, report.verdict) == (8400, Verdict.GOOD_DEAL)


def new_at(price: int) -> NewPriceTable:
    return NewPriceTable([NewPrice(KATANA.model, KATANA.cpu, KATANA.gpu, price, "Shop", "2026-12-01")])


@pytest.mark.parametrize(
    ("price", "new", "verdict"),
    [
        (8000, 8000, Verdict.OVERPRICED),  # good deal among used ads, but no cheaper than new
        (8000, 7000, Verdict.OVERPRICED),
        (8000, 9000, Verdict.POOR_VALUE),
        (8000, 10000, Verdict.GOOD_DEAL),  # exactly 20% below is enough
        (9000, 11000, Verdict.POOR_VALUE),
        (9900, 11000, Verdict.OVERPRICED),  # the harsher verdict stands
    ],
)
def test_new_price_overrides(
    price: int, new: int, verdict: Verdict,
    market: list[UsedAd], parts: PartsPriceTable, settings: Settings,
) -> None:  # fmt: skip
    report = judge(clean(price), market, parts, new_at(new), settings)
    assert report.verdict == verdict
    warned = any(w.startswith("Poor value") for w in report.warnings)
    assert warned == (price < new and price > 0.8 * new)


@pytest.mark.parametrize(
    ("price", "verdict"),
    [(12000, Verdict.OVERPRICED), (9000, Verdict.POOR_VALUE), (5000, Verdict.NOT_ENOUGH_DATA)],
)
def test_new_price_is_checked_without_used_ads(
    price: int, verdict: Verdict, parts: PartsPriceTable, settings: Settings
) -> None:
    assert judge(clean(price), [], parts, new_at(10000), settings).verdict == verdict


def test_poor_value_threshold_is_configurable(parts: PartsPriceTable) -> None:
    lenient = Settings(poor_value_threshold=0.05)
    assert judge(clean(9000), [], parts, new_at(10000), lenient).verdict == Verdict.NOT_ENOUGH_DATA


def test_a_new_laptop_is_judged_against_shop_prices_only(
    market: list[UsedAd], parts: PartsPriceTable, settings: Settings
) -> None:
    sealed = replace(KATANA, condition="new")
    assert judge(clean(13000, sealed), market, parts, new_at(13000), settings).verdict == Verdict.FAIR
    assert judge(clean(13500, sealed), market, parts, new_at(13000), settings).verdict == Verdict.OVERPRICED
    assert judge(clean(9000, sealed), market, parts, NO_NEW_PRICES, settings).verdict == Verdict.NOT_ENOUGH_DATA


# --- reference files


def test_new_price_needs_the_same_gpu_and_prefers_the_same_cpu() -> None:
    def offer(cpu: str, gpu: str, price: int) -> NewPrice:
        return NewPrice("MSI Katana 15", cpu, gpu, price, "Shop", "2026-12-01")

    table = NewPriceTable(
        [offer("Intel Core i7-12650H", "RTX 4060", 13000), offer("Intel Core i9-13900H", "RTX 4060", 16000),
         offer("Intel Core i7-12650H", "RTX 4070", 18000)]
    )  # fmt: skip
    same = table.find(KATANA)
    assert same is not None
    assert (same.median_dh, same.same_cpu) == (13000, True)
    other = table.find(replace(KATANA, cpu="unknown"))
    assert other is not None
    assert (other.median_dh, other.same_cpu) == (14500, False)
    assert table.find(replace(KATANA, gpu="RTX 4050")) is None
    assert table.find(replace(KATANA, gpu="unknown")) is None


def test_shipped_files_load_and_are_marked_as_samples() -> None:
    assert PartsPriceTable.load(RAM_SSD_CSV).is_sample
    found = NewPriceTable.load(NEW_PRICES_CSV).find(replace(KATANA, model="MSI Cyborg 15", cpu="unknown"))
    assert found is not None
    assert found.is_sample
    assert load_settings() == Settings()


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("component,capacity_gb\nram,8\n", "missing columns"),
        ("component,capacity_gb,price_dh,shop,date\nram,8,abc,A,2026-01-01\n", ":2: price_dh"),
        ("component,capacity_gb,price_dh,shop,date\ngpu,8,100,A,2026-01-01\n", "must be 'ram' or 'ssd'"),
    ],
)
def test_bad_reference_rows_are_named(content: str, message: str, tmp_path: Path) -> None:
    path = tmp_path / "parts.csv"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ReferenceDataError, match=message):
        PartsPriceTable.load(path)
