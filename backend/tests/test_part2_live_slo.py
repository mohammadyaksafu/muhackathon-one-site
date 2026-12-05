"""R1 for Part II: a live objective change reaches the advanced analysis (no constants)."""


def test_part2_burn_follows_the_live_objective(client, admin):
    base = client.get("/observe/I", headers=admin).json()["tiers"][0]
    try:
        r = client.put("/slo/objective", json={"objective": 0.99}, headers=admin)
        assert r.status_code == 200, r.text
        loose = client.get("/observe/I", headers=admin).json()["tiers"][0]
    finally:
        client.delete("/slo/objective", headers=admin)
    assert loose["error_rate"] == base["error_rate"]
    assert abs(loose["burn"] - base["burn"] / 10) < 0.02 * max(1.0, base["burn"])   # 0.1% -> 1% budget: burn /10
    again = client.get("/observe/I", headers=admin).json()["tiers"][0]
    assert again["burn"] == base["burn"]


def test_part2_tiers_come_from_the_burn_rate_ladder():
    from app import analysis
    assert analysis.tiers() == [(1, 60, 14.4), (2, 360, 6.0), (3, 1440, 3.0), (4, 4320, 1.0)]
