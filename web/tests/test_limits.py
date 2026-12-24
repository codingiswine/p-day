from pday.limits import daily_cap, hit_limit


def test_hit_limit_per_key():
    over = hit_limit(3, 60)
    assert [over("a") for _ in range(4)] == [False, False, False, True]
    assert over("b") is False


def test_daily_cap():
    take = daily_cap(2)
    assert [take(), take(), take()] == [True, True, False]
